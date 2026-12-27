"""Source-live qualification with a disposable database, SDK receiver and qualified gateway."""
import asyncio
from contextlib import asynccontextmanager, contextmanager, AsyncExitStack, ExitStack
from dataclasses import replace
from functools import wraps
from inspect import currentframe, iscoroutinefunction
import socket
from threading import Thread
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, Request
import httpx
import uvicorn

from control_plane_kit_core.delegation_keys import DelegationKeyAlgorithm, DelegationPublicKey
from control_plane_kit_core.identity import AuthenticatedPrincipal, WorkspaceGrant
from control_plane_kit_core.operations import ControlPlaneServiceRole
from control_plane_kit_operations.cpk_server import CpkServerExecutionService
from control_plane_kit_core.http_verification_sample_installation import (
    HttpVerificationSampleReceiverBinding, HttpVerificationSampleReceiverConfigurationCodec,
)
from control_plane_kit_core.receiver_configuration import ReceiverNodeControlConfigurationCodec
from control_plane_kit_core.receiver_management_routes import ReceiverManagementRoutesCodec
from control_plane_kit_core.topology import DEFAULT_GRAPH_CODEC
from control_plane_kit_core.verification import HttpCheck
from control_plane_kit_core.secrets import SecretResolved, SecretValue
from control_plane_kit_interpreters.docker import DockerRuntimeInterpreter
from control_plane_kit_interpreters.docker.sdk import DockerSdkClient
from control_plane_kit_interpreters.probes.http_sample_check import HttpSampleCheckExecutor
from control_plane_kit_interpreters.probes.http_sample_transport import SignedGatewayHttpSampleClient
from control_plane_kit_server_sdk.fastapi import install_cpk_wrapper
from control_plane_kit_servers_cpk_local_gateway.http_sample_relay import GatewayHttpSampleRelay, GatewayHttpSampleTrust
from control_plane_kit_servers_cpk_local_gateway.server import create_app
from tests.test_postgres_ordinary_handoff_continuation import _OrdinaryHandoffContinuationFixture
import test_run_graph_clients as graph_clients


@contextmanager
def listen(app, *, address="127.0.0.1", port=0):
    """An actual socket for each product; suppress credential-bearing access logs."""
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((address, port))
        port = sock.getsockname()[1]
        config = uvicorn.Config(app, access_log=False, log_level="error", lifespan="on")
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 8
            while thread.is_alive() and not server.started and time.monotonic() < deadline:
                time.sleep(0.02)
            if not server.started:
                raise AssertionError("disposable service did not start")
            yield port
        finally:
            server.should_exit = True
            thread.join(5)
            if thread.is_alive():
                raise AssertionError("disposable server did not shut down")


class LocalIngress(httpx.AsyncHTTPTransport):
    """Map only the authorized test ingress to a real, unpublished gateway listener."""
    def __init__(self, port, hostname):
        super().__init__(trust_env=False, retries=0)
        self.port, self.hostname, self.calls = port, hostname, []

    async def resolve(self, hostname):
        if hostname != self.hostname:
            raise AssertionError("unexpected named ingress")
        return ("8.8.8.8",)

    async def handle_async_request(self, request):
        if (request.method != "POST" or request.url != httpx.URL("https://8.8.8.8/cpk/verification/http")
                or request.extensions["sni_hostname"] != self.hostname
                or request.headers["host"].split(":")[0] != self.hostname):
            raise AssertionError("unexpected ingress coordinate")
        self.calls.append(request.url.path)
        request.url = httpx.URL(f"http://127.0.0.1:{self.port}/cpk/verification/http")
        return await super().handle_async_request(request)


class ServiceFixture(_OrdinaryHandoffContinuationFixture, unittest.TestCase):
    def sample_key(self, family, *, key_id=None):
        if not hasattr(self, "_keys"):
            self._keys = {name: Ed25519PrivateKey.generate() for name in ("transit", "workload")}
        pem = self._keys[family].public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
        return DelegationPublicKey(key_id, DelegationKeyAlgorithm.ED25519, pem)

    def resolve(self, grant):
        family = {f"secret://sample-secrets/keys/{role}": role for role in self._keys}[grant.reference.reference_id]
        self.assertEqual((grant.actor_subject, grant.workspace_id, grant.run_id, grant.activity_id),
                         (getattr(self, "signing_actor", self.b).subject_id, self.workspace, self.run_id, self.marker.activity_id))
        self.resolutions.append(family)
        pem = self._keys[family].private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        return SecretResolved(grant.reference, SecretValue(pem))

    def services(self, desired):
        def artifact(node_id, artifact_id):
            chosen, = (item for item in desired.node(node_id).configuration_artifacts
                       if item.artifact_id == artifact_id)
            return chosen

        contract = self.receiver_documents["workload"].product.runtime_contract
        control = ReceiverNodeControlConfigurationCodec().decode_bytes(artifact("api", "test-workload").content.encode())
        samples = HttpVerificationSampleReceiverConfigurationCodec().decode_canonical_bytes(
            artifact("api", "http-samples").content.encode())
        routes = ReceiverManagementRoutesCodec().decode_bytes(artifact("gateway", "gateway-health-targets").content.encode())
        support, _ = self.sample_support()
        selected = support.gateway_binding.decoder.decode(artifact("gateway", support.gateway_binding.slot.artifact_id))
        trust = GatewayHttpSampleTrust(selected.target, selected.issuer, selected.public_keys)
        binding = HttpVerificationSampleReceiverBinding(samples, control, contract.verification,
                                                        contract.sockets.providers, contract.provider_ports)
        self.receiver_calls, self.ready_calls, self.resolutions = [], [], []
        receiver = FastAPI()

        @receiver.middleware("http")
        async def count_receiver_call(request, call_next):
            response = await call_next(request)
            if request.url.path == "/__control/verification/http":
                self.receiver_calls.append((request.method, "authorization" in request.headers, response.status_code))
            return response

        @receiver.get("/live")
        @receiver.get("/ready")
        async def ready(request: Request):
            self.ready_calls.append((request.url.path, "authorization" in request.headers))
            return {"ready": True}

        install_cpk_wrapper(receiver, configuration=control, http_verification_binding=binding)
        gateway = create_app(http_sample_relay=GatewayHttpSampleRelay(routes, trust, clock=time.time))
        return gateway, receiver

    def signed_registration(self, ingress):
        # Each disposable host unloads its server modules during cleanup.
        from control_plane_kit_servers_cpk_server.http_sample_composition import HttpSampleRuntimeAdapter

        support, registration = self.sample_support()
        signed_client = SignedGatewayHttpSampleClient(time.time, public_resolver=ingress, transport=ingress)
        executor = HttpSampleCheckExecutor(self, signed_client, time.time, support)
        # The signed probe uses HTTP. Give the interpreter an inert provider
        # so any accidental call to the Docker daemon fails inside the test.
        sdk = DockerSdkClient(client=object(), connect_on_init=False)
        native = DockerRuntimeInterpreter(client=sdk, http_sample_executor=executor, require_invocations=True)
        return replace(registration, adapter=HttpSampleRuntimeAdapter(native, support))


@asynccontextmanager
async def public_host(fixture, registration):
    # The existing #460 client fixture starts and stops an independent CPK app
    # and its MCP lifespan. Each call gets a new host, coordinator, and clients.
    client = graph_clients.RunGraphPostgresClientTests("test_replacement_stop_is_reachable_by_run_id_then_by_activity")
    async with AsyncExitStack() as resources:
        client.addCleanup = resources.callback
        client.addAsyncCleanup = resources.push_async_callback
        await client.asyncSetUp()
        client.serve(fixture.workspace, fixture.unit_of_work)
        client.host.services[ControlPlaneServiceRole.EXECUTION] = CpkServerExecutionService(fixture.coordinator(registration))
        authenticate_reader = client.host.verifier.authenticate

        def authenticate(token):
            if token == b"disposable-worker-b":
                granted = fixture.resolver.resolve(AuthenticatedPrincipal(fixture.b), fixture.workspace)
                return AuthenticatedPrincipal(fixture.b, (WorkspaceGrant(fixture.workspace, granted.granted_scopes),))
            return authenticate_reader(token)

        client.host.verifier.authenticate = authenticate
        yield client


async def post_worker_command(client, fixture, receipt, *, expected_status=200):
    path = f"/workspaces/{fixture.workspace}/runs/{fixture.run_id}/prepared-replacement-handoffs/execute"
    started_at = time.monotonic()
    response = await client.http.post(path, json={"dispatch_id": fixture.marker.invocation_id,
        "handoff_id": receipt["handoff_id"], "claim_generation": receipt["next_generation"]},
        headers={"Authorization": "Bearer disposable-worker-b"})
    print(f"worker HTTP {response.status_code} after {time.monotonic() - started_at:.2f}s; "
          f"signing roles {fixture.resolutions}, receiver responses {fixture.receiver_calls}, "
          f"application probes {fixture.ready_calls}", flush=True)
    fixture.assertEqual(response.status_code, expected_status, response.text[:400])
    return response.json()


@contextmanager
def sample_timeline():
    """Time real calls on the first worker request, retaining only stage names and outcomes."""
    from control_plane_kit_servers_cpk_server.http_sample_composition import (
        _SampleCheckInvocations, _SampleRuntimeInvocations,
    )

    from control_plane_kit_interpreters.probes import http_sample_check

    started = time.monotonic()
    events = []

    def note(stage, detail):
        events.append((time.monotonic() - started, stage, detail))

    @contextmanager
    def span(stage):
        note(stage, "enter")
        try:
            yield
        except Exception as error:
            tb = error.__traceback__
            while tb.tb_next:
                tb = tb.tb_next
            note(stage, f"{type(error).__name__} at {tb.tb_frame.f_code.co_name}:{tb.tb_lineno}")
            raise
        else:
            note(stage, "return")

    def observe(owner, name):
        original = getattr(owner, name)
        stage = f"{owner.__name__}.{name}"

        @wraps(original)
        def timed(*args, **kwargs):
            label = stage
            if name == "admit":
                label += f" {args[1]}"
            if owner is HttpSampleCheckExecutor and name == "execute":
                policy = args[2].policy
                note(stage, f"timeout={policy.timeout_seconds}s attempts={policy.maximum_attempts} interval={policy.interval_seconds}s")
            with span(label):
                return original(*args, **kwargs)

        @wraps(original)
        async def timed_async(*args, **kwargs):
            with span(stage):
                result = await original(*args, **kwargs)
                if owner is SignedGatewayHttpSampleClient:
                    note(stage, result.code.value)
                return result
        return patch.object(owner, name, timed_async if iscoroutinefunction(original) else timed)

    require = http_sample_check._require

    def observed_require(condition):
        if condition is not True:
            caller = currentframe().f_back
            note("check guard", f"{caller.f_code.co_name}:{caller.f_lineno}")
        return require(condition)

    try:
        with ExitStack() as observers:
            observers.enter_context(patch.object(http_sample_check, "_require", observed_require))
            for owner, names in (
                (HttpSampleCheckExecutor, ("acquire", "execute", "_context", "_resolve", "_grants", "_samples")),
                (_SampleCheckInvocations, ("prepare_http_sample", "admit", "record_outcome")),
                (_SampleRuntimeInvocations, ("admit", "record_outcome")),
                (SignedGatewayHttpSampleClient, ("dispatch",)),
                (LocalIngress, ("resolve", "handle_async_request")),
            ):
                for name in names:
                    observers.enter_context(observe(owner, name))
            yield
    finally:
        note("worker request", "end")
        for elapsed, stage, event in events:
            print(f"sample trace +{elapsed:.4f}s {stage} {event}", flush=True)


class SignedHandoffServiceTests(unittest.TestCase):
    def test_signed_management_path_recovery_and_continuation(self):
        from signed_path_recovery import demonstrate
        demonstrate(self)

    async def exercise(self, fixture, ingress):
        fixture.expire_claim()
        receipt = fixture.approval(fixture.b, fixture.preview(fixture.b))
        original = fixture.historical()
        registration = fixture.signed_registration(ingress)
        async with public_host(fixture, registration) as first:
            before = await first.read_both(fixture.marker)
            original_graph = await first.read_both(fixture.marker, focus=True)
            self.assertEqual((fixture.ready_calls, fixture.receiver_calls, ingress.calls), ([], [], []))
            with sample_timeline():
                first_result = await post_worker_command(first, fixture, receipt)
            recorded = await first.read_both(fixture.marker, focus=True)
            for call in recorded["invocations"]:
                print(f"saved invocation {call['kind']} {call['disposition']} {call['outcome']}", flush=True)
        async with public_host(fixture, registration) as restarted:
            after = await restarted.read_both(fixture.marker)
            focus = await restarted.read_both(fixture.marker, focus=True)
            self.assertEqual(focus, recorded)
            print(f"Fresh MCP read matched the saved activity after restart: {focus['activities'][0]['schedule_state']}", flush=True)
            replay = await post_worker_command(restarted, fixture, receipt)
            self.assertEqual(replay, first_result)
            self.assertEqual(await restarted.read_both(fixture.marker, focus=True), focus)

        self.assertEqual(ingress.calls, ["/cpk/verification/http"])
        self.assertEqual(fixture.receiver_calls, [("GET", True, 200)])
        self.assertEqual(fixture.ready_calls, [("/ready", False)])
        self.assertCountEqual(fixture.resolutions, ["transit", "workload"])
        self.assertEqual(before["run_id"], after["run_id"])
        self.assertEqual(original_graph["activities"][0]["schedule_state"], "running")
        self.assertEqual(focus["activities"][0]["schedule_state"], "succeeded")
        prior_attempt, = original_graph["attempts"]
        attempt, = focus["attempts"]
        for field in ("activity_id", "attempt", "original_event_id", "worker_id", "claim_generation"):
            self.assertEqual(attempt[field], prior_attempt[field])
        self.assertEqual(attempt["attempt"], fixture.marker.attempt)
        self.assertEqual(attempt["outcome"]["status"], "succeeded")
        self.assertEqual(attempt["status"], "succeeded")
        self.assertEqual(attempt["worker_id"], fixture.worker.subject_id)
        commands = {item["command_id"]: item for item in focus["commands"]}
        self.assertCountEqual([call["kind"] for call in focus["invocations"]], [
            "ordinary-verification-acquisition", "ordinary-verification-check", "secret-resolution", "secret-resolution"])
        for call in focus["invocations"]:
            self.assertEqual((call["activity_id"], call["attempt"], call["outcome"]),
                             (fixture.marker.activity_id, fixture.marker.attempt, "returned"))
            who = fixture.b.subject_id
            if call["kind"] == "ordinary-verification-acquisition":
                self.assertEqual(call["invocation_id"], fixture.marker.invocation_id)
                who = fixture.worker.subject_id
            self.assertEqual(commands[call["command_id"]]["worker_id"], who)
        self.assert_recorded_health_evidence(fixture)
        successful = {row["activity_id"]: row["operation"] for row in before["activities"]
                      if row["schedule_state"] == "succeeded"}
        self.assertTrue(successful)
        self.assertEqual(successful, {row["activity_id"]: row["operation"] for row in after["activities"]
            if row["schedule_state"] == "succeeded" and row["activity_id"] != fixture.marker.activity_id})
        with fixture.unit_of_work() as uow:
            rows = uow.stores.execution.ordinary_verification_invocations(fixture.marker, fixture.old_port.profile)
            check, = (row for row in rows if row.kind.value == "ordinary-verification-check")
            self.assertEqual(check.verification_verdict.identity.check_id, "ready")
            self.assertEqual(check.verification_verdict.evidence.status_code, 200)
            self.assertEqual(check.verification_verdict.outcome.value, "passed")
            self.assertEqual(uow.stores.execution.events_for_run(fixture.run_id)[:len(original[3])], original[3])
        print(f"Compiled bootstrap prefix ({len(successful)}): {list(successful.items())}; "
              f"verified {fixture.marker.activity_id}, original attempt {attempt['attempt']}, "
              f"worker {fixture.b.subject_id}; replay produced zero additional receiver calls.", flush=True)

    async def interrupted_recording(self, fixture, ingress):
        from control_plane_kit_operations.execution_invocations import ExecutionInvocationConflict
        from control_plane_kit_servers_cpk_server.http_sample_composition import _SampleCheckInvocations
        fixture.expire_claim()
        approval = fixture.approval(fixture.b, fixture.preview(fixture.b))
        registration = fixture.signed_registration(ingress)
        original_recorder = _SampleCheckInvocations.record_verification_verdict
        committed_verdicts = []

        def lose_reply(port):
            persist = original_recorder.__get__(port)
            def record_then_interrupt(permit, verdict):
                persist(permit, verdict)
                committed_verdicts.append(verdict)
                raise ExecutionInvocationConflict()
            return record_then_interrupt
        async with public_host(fixture, registration) as first:
            with patch.object(_SampleCheckInvocations, "record_verification_verdict", property(lose_reply)):
                await post_worker_command(first, fixture, approval, expected_status=409)
            verdict, = committed_verdicts
            with fixture.unit_of_work() as uow:
                rows = uow.stores.execution.ordinary_verification_invocations(fixture.marker, fixture.old_port.profile)
                check, = (row for row in rows if row.kind.value == "ordinary-verification-check")
                self.assertEqual(check.verification_verdict, verdict)
            self.assertEqual(fixture.receiver_calls, [("GET", True, 200)])
            stopped = await first.read_both(fixture.marker, focus=True)
            self.assertEqual(stopped["attempts"][0]["status"], "started")
        async with public_host(fixture, registration) as restarted:
            await post_worker_command(restarted, fixture, approval)
            finished = await restarted.read_both(fixture.marker, focus=True)
        before, = stopped["attempts"]
        after, = finished["attempts"]
        for field in ("activity_id", "attempt", "original_event_id", "worker_id", "claim_generation"):
            self.assertEqual(after[field], before[field])
        self.assertEqual(after["status"], "succeeded")
        self.assert_recorded_health_evidence(fixture)
        self.assertEqual(ingress.calls, ["/cpk/verification/http"])
        self.assertEqual(fixture.receiver_calls, [("GET", True, 200)])
        self.assertEqual(fixture.ready_calls, [("/ready", False)])
        self.assertCountEqual(fixture.resolutions, ["transit", "workload"])

    def assert_recorded_health_evidence(self, fixture):
        identity = fixture.old_port.started.attempt.state.identity
        with fixture.unit_of_work() as uow:
            attempt = uow.stores.effect_attempts.get(identity)
            outcome = uow.stores.effect_outcomes.get(identity, attempt.latest_transition_event.event_id)
            result = outcome.outcome.result
            verdict, = result.observations
            self.assertEqual(dict(result.evidence), {"action": "verified-healthy", "node_id": verdict.identity.node_id})

    def test_one_signed_check_on_original_attempt_and_fresh_mcp_read(self):
        self.with_services(self.exercise)

    def test_restart_finishes_recording_after_lost_verdict_acknowledgement(self):
        self.with_services(self.interrupted_recording)

    def test_fresh_signed_live_and_ready_preserve_predecessor(self):
        from signed_health_reobservation import exercise_fresh_observation

        class TwoCheckFixture(ServiceFixture):
            sample_checks = tuple(HttpCheck(check_id=name, provider_socket="http", path="/"+name)
                                  for name in ("live", "ready"))

        self.with_services(exercise_fresh_observation, fixture_type=TwoCheckFixture)

    def with_services(self, exercise, *, fixture_type=ServiceFixture):
        fixture = fixture_type()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        desired = DEFAULT_GRAPH_CODEC.decode(fixture.projections["health-desired"].graph_descriptor)
        ingress, = desired.public_ingresses
        gateway, receiver = fixture.services(desired)
        with ExitStack() as stack:
            stack.enter_context(listen(receiver, address="0.0.0.0", port=8000))
            port = stack.enter_context(listen(gateway))
            asyncio.run(exercise(fixture, LocalIngress(port, ingress.hostname)))
