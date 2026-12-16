"""Current Hello/gateway artifact checks in the existing owned Docker fixture.

The same socket checks accept source IDs or genuine cached published digests.
No registry login/pull, CPK orchestration, provider mutation or synthetic health.
"""
from dataclasses import replace
from datetime import datetime
from ipaddress import IPv4Address
import json
from pathlib import Path
import socket
import time
from types import SimpleNamespace
from uuid import uuid4

import docker
import httpx
import control_plane_kit_core as core
from control_plane_kit_interpreters.docker import DockerSdkConfigurationMount
from control_plane_kit_interpreters.docker.sdk import matches_image_reference
from products.cpk_server.tests.docker_image_update_identity import (
    FIXED, fixed_manifest_bytes, qualify_fixed_image,
)
from control_plane_kit_servers_hello_server.configuration import (
    hello_control_configuration_artifact, hello_control_declaration, hello_source_runtime_contract,
)
from control_plane_kit_servers_cpk_local_gateway import control_configuration as gateway_control
from control_plane_kit_servers_cpk_local_gateway.health_relay_configuration import gateway_health_source_runtime_contract
from control_plane_kit_core.wrapper_configuration import NodeControlVerificationConfiguration
from gateway_control_fixtures import fixture, credential
from health_relay_fixtures import World


ATTRIBUTION = b"<p>Served by Control Plane Kit Hello.</p>"


def _transport_error_category(error):
    """Fixed diagnostic vocabulary; never render transport messages/requests."""
    for kind, category in (
        (httpx.ConnectTimeout, "connect-timeout"), (httpx.ReadTimeout, "read-timeout"),
        (httpx.ConnectError, "connect-error"), (httpx.ReadError, "read-error"),
        (httpx.ProtocolError, "protocol-error"),
    ):
        if isinstance(error, kind):
            return category
    return "transport-error"


def _gateway_cutoff_observations(process, network_id, alias_sample_end):
    """Sample once after the polling window; expose only outcomes and relative times."""
    def sample(probe):
        start_ms = round((time.monotonic() - alias_sample_end) * 1000)
        try:
            value = probe()
        except Exception:
            # A Docker/DNS/HTTP diagnostic must never mask the original failure.
            value = "unavailable"
        return {"value": value, "start_ms": start_ms,
                "end_ms": round((time.monotonic() - alias_sample_end) * 1000)}

    def listener():
        result = process.exec_run(["python", "-I", "-B", "-c", """
from pathlib import Path
tables = [path for path in map(Path, ('/proc/net/tcp', '/proc/net/tcp6')) if path.exists()]
if not tables:
    raise RuntimeError()
for table in tables:
    with table.open() as rows:
        next(rows)
        if any(fields[1].endswith(':1F40') and fields[3] == '0A' for fields in map(str.split, rows)):
            print('listening')
            break
else:
    print('absent')
"""])
        if result.exit_code == 0 and result.output.strip() in (b"listening", b"absent"):
            return result.output.strip().decode("ascii")
        return "unavailable"

    # Use only the gateway's Docker-reported IPv4 on this exact test network.
    def gateway_ip():
        process.reload()
        endpoint, = (entry for entry in process.attrs["NetworkSettings"]["Networks"].values()
                     if entry["NetworkID"] == network_id)
        return IPv4Address(endpoint["IPAddress"])

    try:
        address = gateway_ip()
    except Exception:
        address = None

    def alias():
        answers = {answer[4][0] for answer in socket.getaddrinfo(
            "wrapped-gateway", 8000, socket.AF_INET, socket.SOCK_STREAM)}
        if address is None:
            return "address-unavailable"
        return "exact" if answers == {str(address)} else "different"

    def direct():
        if address is None:
            return "address-unavailable"
        try:
            with httpx.stream("GET", f"http://{address}:8000/__control/capabilities",
                              timeout=5, trust_env=False, follow_redirects=False) as response:
                return str(response.status_code)
        except httpx.TransportError as error:
            return _transport_error_category(error)

    return {"listener_8000": sample(listener), "alias_ipv4": sample(alias),
            "direct_http": sample(direct)}


def _require_hello_provenance(installed, *, mode):
    """Source builds follow canonical inputs; the published family stays fixed."""
    assert mode in ("source-built", "published-digest")
    if mode == "source-built":
        upstreams = json.loads((Path(__file__).resolve().parents[3] /
            "coordinates/server-products.json").read_text())["upstreams"]
        core_commit = upstreams["control_plane_kit_core_commit"]
        sdk_commit = upstreams["control_plane_kit_server_sdk_commit"]
    else:
        core_commit = "9861e536e79314005499ae07379f627bfb1599a2"
        sdk_commit = "d4e7c4d91c054f139e2971774ae5e37fc741262d"
    assert installed == {
        "control-plane-kit-core": f"https://github.com/OpenJ92/control-plane-kit/archive/{core_commit}.zip",
        "control-plane-kit-server-sdk": f"https://github.com/OpenJ92/control-plane-kit-server-sdk/archive/{sdk_commit}.zip",
    }, "Hello installed provenance differs from its artifact mode"


def _read(method, origin, path, *, token=None, body=None, timeout=5):
    headers = {} if token is None else {"Authorization": "Bearer " + token}
    with httpx.stream(method, origin + path, headers=headers, json=body,
                      timeout=timeout, trust_env=False, follow_redirects=False) as response:
        content = bytearray()
        for chunk in response.iter_bytes(chunk_size=4096):
            assert len(content) + len(chunk) <= 65536, "artifact response exceeds bound"
            content.extend(chunk)
        return response.status_code, bytes(content)


def _listener_status(origin, timeout=5):
    try:
        return str(_read("GET", origin, "/__control/capabilities", timeout=timeout)[0])
    except httpx.TransportError as error:
        return "transport-unavailable/" + _transport_error_category(error)


def _wait_for_gateway_listener(process, network_id):
    started = time.monotonic()
    deadline = started + 30
    polls = 0
    status = "not-observed"
    last_sample_end = None
    while time.monotonic() < deadline:
        process.reload()
        assert process.status == "running", "artifact exited before serving"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        polls += 1
        status = _listener_status("http://wrapped-gateway:8000", min(5, remaining))
        last_sample_end = time.monotonic()
        if last_sample_end >= deadline:
            break
        if status == "401":
            return {"poll": polls, "elapsed_ms": round((last_sample_end - started) * 1000)}
        time.sleep(min(0.2, deadline - last_sample_end))

    cutoff = time.monotonic()
    failure = f"artifact listener did not become available: role=gateway readiness={status}"
    failure += f" polls={polls} elapsed_ms={round((cutoff - started) * 1000)}"
    if last_sample_end is None:
        label, anchor = "after_poll_deadline", cutoff
    else:
        label, anchor = "after_last_alias_sample", last_sample_end
    observations = _gateway_cutoff_observations(process, network_id, anchor)
    raise AssertionError(failure + " " + label + "=" + json.dumps(observations, separators=(",", ":")))


def _report_malformed_exit(process, role, began, elapsed, wait_end, status, error):
    timing = dict(role=role, wait_ms=round(elapsed * 1000), timeout_s=20,
                  returned_status=status, wait_error=error)
    try:
        process.reload()
        state = process.attrs["State"]
        timing["first_observed_state"] = state["Status"]
        # Following a failed wait, observe a possible late exit before fixture cleanup.
        # These observations cannot turn a failed wait into a passing test.
        cutoff = time.monotonic() + 15
        while error and state["Running"] and time.monotonic() < cutoff:
            time.sleep(0.25)
            process.reload()
            state = process.attrs["State"]
        timing["last_observed_state"] = state["Status"]
        started = datetime.fromisoformat(state["StartedAt"]).timestamp()
        if state["Status"] == "exited":
            finished = datetime.fromisoformat(state["FinishedAt"]).timestamp()
            timing.update(exit_code=state["ExitCode"], start_to_exit_ms=round((finished - started) * 1000),
                          wait_start_to_exit_ms=round((finished - began) * 1000),
                          exit_to_wait_end_ms=round((wait_end - finished) * 1000))
        for line in process.logs(timestamps=True, tail=20).splitlines():
            stamp, _, message = line.partition(b" ")
            if (message.strip() == b"gateway startup configuration is invalid"
                    or message.startswith(b"hello-server configuration error:")):
                rejected = datetime.fromisoformat(stamp.decode("ascii")).timestamp()
                timing["start_to_rejection_ms"] = round((rejected - started) * 1000)
                break
    except Exception as exc:
        timing["observation_error"] = type(exc).__name__
    print(json.dumps({"malformed_config_exit": timing}), flush=True)


def _wait_for_malformed_exit(process, role):
    began = time.time()
    tick = time.monotonic()
    status = error = None
    try:
        status = process.wait(timeout=20)["StatusCode"]
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        _report_malformed_exit(process, role, began, time.monotonic() - tick, time.time(), status, error)
    assert status != 0, "artifact accepted malformed configuration"


def _controls(origin, value, sensitive):
    static_token = None
    for static, kind, path in (
            (True, core.NodeHealthReadKind.READINESS, "/__control/capabilities"),
            *((False, kind, "/__control/health/" + kind.value)
              for kind in value.config.declaration.surface.health_reads)):
        now = int(time.time())
        request, token = credential(value, static=static, kind=kind, issued=now - 1, expires=now + 60)
        sensitive.append(token)
        status, body = _read("GET", origin, path, token=token)
        assert status == 200, "artifact protected read failed"
        if static:
            static_token = token
            expected = core.ReceiverControlSurfaceReadResultCodec(request, value.config.declaration).capabilities_result()
            assert body == expected.canonical_bytes(), "artifact capabilities differ"
        else:
            result = core.ReceiverHealthReadResultCodec(request, value.config.declaration).decode(json.loads(body))
            assert result.outcome is core.NodeHealthReadOutcome.HEALTHY
            assert _read("GET", origin, path, token=static_token)[0] == 401
        assert _read("GET", origin, path)[0] == 401, "artifact accepted missing credential"
    assert _read("GET", origin, "/__control/health/readiness", token=static_token)[0] == 401
    wrong = replace(value.config.target, receiver_id="f" * 32)
    _, denied = credential(value, request_changes={"target": wrong}, issued=now - 1, expires=now + 60)
    sensitive.append(denied)
    assert _read("GET", origin, "/__control/health/readiness", token=denied)[0] == 401
    if core.NodeHealthReadKind.LIVENESS not in value.config.declaration.surface.health_reads:
        _, undeclared = credential(value, kind=core.NodeHealthReadKind.LIVENESS,
            issued=now - 1, expires=now + 60)
        sensitive.append(undeclared)
        assert _read("GET", origin, "/__control/health/liveness", token=undeclared)[0] == 401


def _authored_gateway(gateway, contract):
    """Round-trip a real edge and use only the projection reconstructed from it."""
    from control_plane_kit_core.topology import DEFAULT_GRAPH_CODEC, ManagementEdge, render_management_routes
    from control_plane_kit_servers_cpk_local_gateway.health_relay_configuration import (
        gateway_health_relay_configuration_artifact,
    )
    from gateway_control_fixtures import topology

    _, original = topology(gateway, contract)
    graph = original.require_valid()
    source = gateway.config.target.node_id.value
    target = gateway.world.target
    edge = ManagementEdge("hello-ready", source, target.node_id.value,
                          target.provider_socket_name.value, core.NodeHealthReadKind.READINESS)
    authored = replace(graph, management_edges=(edge,))
    trust, legacy, control = gateway.artifacts
    routes = gateway_health_relay_configuration_artifact(render_management_routes(authored, source))
    assert routes.content_digest != legacy.content_digest
    node = authored.node(source)
    authored = authored.update_node(replace(node, configuration_artifacts=tuple(
        routes if item.artifact_id == routes.artifact_id else item for item in node.configuration_artifacts)))
    saved = DEFAULT_GRAPH_CODEC.decode(DEFAULT_GRAPH_CODEC.encode(authored))
    assert saved.management_edges == (edge,)
    rendered = render_management_routes(saved, source)
    binding, = rendered.targets
    assert binding.target_id == edge.edge_id and binding.target == target
    assert binding.declaration == gateway.world.declaration
    installed = gateway_health_relay_configuration_artifact(rendered)
    assert installed == routes
    return (trust, installed, control), binding.target_id


def exercise_wrapper_artifacts(*, engine, sdk, resources, labels, network_id,
                               hello_reference, gateway_reference, mode, expected_attribution, expected_source=None,
                               hello_health_reads=(core.NodeHealthReadKind.LIVENESS, core.NodeHealthReadKind.READINESS),
                               expected_execution_ids=None, authored_edge=False):
    """Caller owns the existing exact cleanup ledger, daemon and internal network."""
    assert mode in ("source-built", "published-digest")
    assert hello_health_reads in ((core.NodeHealthReadKind.READINESS,),
        (core.NodeHealthReadKind.LIVENESS, core.NodeHealthReadKind.READINESS))
    images = {}
    for name, reference in (("hello", hello_reference), ("gateway", gateway_reference)):
        # Read only: missing/evicted cache is a failed prerequisite, never a pull.
        observed = sdk.inspect_image(reference)
        assert observed is not None, "artifact image is absent from selected daemon"
        raw = engine.images.get(reference)
        assert raw.id == observed.image_id and raw.attrs["Os"] == "linux"
        if mode == "published-digest":
            product = "hello-server" if name == "hello" else "cpk-local-gateway"
            assert reference.startswith("ghcr.io/openj92/control-plane-kit-servers/" + product + "@sha256:")
            assert matches_image_reference(reference, observed.repo_digests)
            assert raw.attrs["Architecture"] == "amd64", "published tuple platform differs"
            fixed_role = next((role for role, selected in FIXED.items()
                               if selected["reference"] == reference), None)
            if fixed_role is not None:
                qualify_fixed_image(fixed_role, reference=reference,
                    manifest_bytes=fixed_manifest_bytes(fixed_role), image_attrs=raw.attrs,
                    interpreter_image_id=observed.image_id)
        else:
            assert reference == observed.image_id
            assert raw.labels.get("org.openj92.cpk.test-run") == labels["org.openj92.cpk.test-run"]
        assert observed.configured_user in ({"hello", "10002"} if name == "hello" else {"gateway", "10005"})
        if name == "hello" and expected_source is not None:
            assert raw.labels.get("org.opencontainers.image.revision") == expected_source
        if expected_execution_ids is not None:
            assert set(expected_execution_ids) == {"hello", "gateway"}
            assert observed.image_id == expected_execution_ids[name], "admitted image identity changed"
        images[name] = (observed.image_id, raw.attrs["Architecture"])

    world = World()
    world.target = replace(world.target, provider_socket_name=core.NodeControlGraphReference(
        core.NodeControlGraphReferenceRole.PROVIDER_SOCKET, "internal"))
    default = hello_control_declaration()
    world.declaration = replace(default, surface=replace(default.surface, health_reads=hello_health_reads))
    hello_config = core.ReceiverNodeControlConfiguration(world.target, world.declaration, (
        NodeControlVerificationConfiguration(core.DelegationKeyPurpose.WORKLOAD_NODE_CONTROL_SURFACE_READ,
            "surface-issuer", (world.static_key,)),
        NodeControlVerificationConfiguration(core.DelegationKeyPurpose.WORKLOAD_NODE_HEALTH_READ,
            "workload-issuer", (world.key,))))
    hello_artifact = hello_control_configuration_artifact(hello_config)
    world.contract = hello_source_runtime_contract(hello_artifact)
    hello = SimpleNamespace(config=hello_config, world=world)
    gateway = fixture(gateway_control, world)
    gateway_contract = gateway_health_source_runtime_contract(*gateway.artifacts)
    route_id = "database-management"
    if authored_edge:
        gateway.artifacts, route_id = _authored_gateway(gateway, gateway_contract)
        gateway_contract = gateway_health_source_runtime_contract(*gateway.artifacts)
    sensitive, containers = [], []

    def launch(name, artifacts, environment, alias):
        mounts = []
        for artifact in artifacts:
            volume = engine.volumes.create(name="cpk-wrapper-public-" + uuid4().hex, labels=labels)
            resources.append((engine.volumes, volume.name))
            sdk.materialize_configuration_artifact(volume.name, artifact)
            assert sdk.configuration_artifact_digest(volume.name) == artifact.content_digest
            mounts.append(dict(DockerSdkConfigurationMount(artifact, volume.name).docker_mount()))
        container = engine.containers.create(images[name][0], name="cpk-wrapper-" + uuid4().hex,
            labels=labels, environment=environment, mounts=mounts, network=network_id,
            networking_config={network_id: engine.api.create_endpoint_config(aliases=[alias])},
            cap_drop=["ALL"], security_opt=["no-new-privileges"],
            log_config=docker.types.LogConfig(type="json-file", config={"max-size": "1m", "max-file": "1"}))
        resources.append((engine.containers, container.id))
        containers.append(container)
        container.start()
        container.reload()
        assert container.attrs["Image"] == images[name][0]
        assert not container.attrs["HostConfig"]["PortBindings"]
        actual = {item["Destination"]: item for item in container.attrs["Mounts"]}
        for mount in mounts:
            assert actual[mount["Target"]]["Name"] == mount["Source"]
            assert actual[mount["Target"]]["RW"] is False
        return container

    def environment(contract):
        return {item.name: item.value for item in contract.public_environment}

    try:
        hello_process = launch("hello", (hello_artifact,), environment(world.contract), "wrapped-db")
        gateway_process = launch("gateway", gateway.artifacts, environment(gateway_contract), "wrapped-gateway")
        listener_polls = {}
        started = time.monotonic()
        for poll in range(1, 31):
            hello_process.reload()
            assert hello_process.status == "running", "artifact exited before serving"
            readiness = _listener_status("http://wrapped-db:8000")
            last_sample_end = time.monotonic()
            if readiness == "401":
                listener_polls["hello"] = {"poll": poll, "elapsed_ms": round((last_sample_end - started) * 1000)}
                break
            time.sleep(0.2)
        else:
            failure = "artifact listener did not become available: role=hello readiness=" + readiness
            raise AssertionError(failure + f" polls={poll} elapsed_ms={round((last_sample_end - started) * 1000)}")
        listener_polls["gateway"] = _wait_for_gateway_listener(gateway_process, network_id)
        status, body = _read("GET", "http://wrapped-db:8000", "/")
        assert status == 200 and b"<h1>Hello, world!</h1>" in body
        assert (ATTRIBUTION in body) is expected_attribution, "artifact business response differs"
        _controls("http://wrapped-db:8000", hello, sensitive)
        _controls("http://wrapped-gateway:8000", gateway, sensitive)
        now = int(time.time())
        if world.declaration != default:
            _, prior = credential(hello, request_changes={"declaration_identity": default.identity()},
                issued=now - 1, expires=now + 60)
            sensitive.append(prior)
            assert _read("GET", "http://wrapped-db:8000", "/__control/health/readiness", token=prior)[0] == 401
        request, workload_token = credential(hello, issued=now - 1, expires=now + 60)
        transit = world.transit.token(world.transit.grant(request, issued_at=now - 1,
            not_before=now - 1, expires_at=now + 60)).decode()
        sensitive.extend((workload_token, transit))
        envelope = {"profile": "cpk-gateway-health-relay-request.v2", "target_id": route_id,
            "attempt_id": "attempt-a", "request": request.descriptor(), "workload_credential": workload_token}
        status, body = _read("POST", "http://wrapped-gateway:8000", "/cpk/health/readiness",
            token=transit, body=envelope)
        assert status == 200, "artifact signed gateway transit failed"
        result = core.ReceiverHealthReadResultCodec(request, world.declaration).decode(json.loads(body))
        assert result.outcome is core.NodeHealthReadOutcome.HEALTHY
        assert _read("POST", "http://wrapped-gateway:8000", "/cpk/health/readiness",
            token=workload_token, body=envelope)[0] == 401
        assert _read("POST", "http://wrapped-gateway:8000", "/cpk/health/readiness",
            token=transit, body={**envelope, "target_id": "not-installed"})[0] == 403
        if authored_edge:
            # The identical credentials must fail on the old fixture alias.
            assert _read("POST", "http://wrapped-gateway:8000", "/cpk/health/readiness",
                token=transit, body={**envelope, "target_id": "database-management"})[0] == 403
            routes = gateway.artifacts[1]
            gateway_process.reload()
            mount, = (item for item in gateway_process.attrs["Mounts"] if item["Destination"] == routes.target_path)
            assert not mount["RW"] and sdk.configuration_artifact_digest(mount["Name"]) == routes.content_digest
            print(json.dumps({"management_edge": route_id, "routes_digest": routes.content_digest,
                              "readiness": result.outcome.value, "http": status, "wrong_credential": 401,
                              "removed_alias": 403, "read_only_mount": True}), flush=True)
        for name in ("hello", "gateway"):
            refused = launch(name, (), {}, "unconfigured-" + uuid4().hex)
            assert refused.wait(timeout=20)["StatusCode"] != 0, "artifact accepted absent configuration"
            artifacts = (hello_artifact,) if name == "hello" else gateway.artifacts
            malformed = (*artifacts[:-1], replace(artifacts[-1], content="{}", source_digest=None))
            refused = launch(name, malformed, {}, "malformed-" + uuid4().hex)
            _wait_for_malformed_exit(refused, name)
        for process, uid in ((hello_process, 10002), (gateway_process, 10005)):
            observed = process.exec_run(["python", "-B", "-c", "import os; print(os.getuid())"])
            assert observed.exit_code == 0 and observed.output.strip() == str(uid).encode()
        installed_provenance = None
        if mode == "source-built" or expected_source is not None:
            provenance = hello_process.exec_run(["python", "-B", "-c",
                "import importlib.metadata as m,json; print(json.dumps({n:json.loads(m.distribution(n).read_text('direct_url.json'))['url'] for n in ('control-plane-kit-core','control-plane-kit-server-sdk')},sort_keys=True))"])
            assert provenance.exit_code == 0
            installed_provenance = json.loads(provenance.output)
            _require_hello_provenance(installed_provenance, mode=mode)
        for container in containers:
            output = container.logs(tail=100)
            assert len(output) <= 1024 * 1024
            assert not any(value.encode() in output for value in sensitive), "artifact logged credentials"
        observation = {"wrapper_artifacts": "passed", "mode": mode,
            "hello_reference": hello_reference, "gateway_reference": gateway_reference,
            "listener_polls": listener_polls,
            "engine_id": engine.info().get("ID"),
            "hello_image_id": images["hello"][0], "gateway_image_id": images["gateway"][0],
            "hello_platform": "linux/" + images["hello"][1], "gateway_platform": "linux/" + images["gateway"][1],
            "hello_health_reads": [kind.value for kind in hello_health_reads],
            "hello_configuration_digest": hello_artifact.content_digest,
            "hello_attribution": expected_attribution, "signed_v2_sockets": True,
            "hello_source_revision": engine.images.get(hello_reference).labels.get("org.opencontainers.image.revision"),
            "hello_runtime_uid": 10002, "hello_installed_provenance": installed_provenance}
        print(json.dumps(observation), flush=True)
        return observation
    finally:
        # Retire aliases before another pair; the outer ledger verifies exact absence
        # and removes all recorded public volumes even if this cleanup is interrupted.
        for container in reversed(containers):
            container.reload()
            assert container.labels.get("org.openj92.cpk.test-run") == labels["org.openj92.cpk.test-run"]
            container.remove(force=True)
