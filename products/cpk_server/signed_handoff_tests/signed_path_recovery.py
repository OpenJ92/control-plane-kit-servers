"""Exercise #2207 on one compiled plan via the HTTP host and fresh MCP sessions."""
import asyncio
from contextlib import asynccontextmanager, ExitStack
from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

import httpx2
from control_plane_kit_core.identity import AuthenticatedPrincipal
from control_plane_kit_core.operations import EffectAttemptIdentity, RunId
from control_plane_kit_core.planning import ManagementBootstrapStage
from control_plane_kit_operations import ManagedHealthAdapterRegistration
from control_plane_kit_operations.ingress_authorities import IngressAuthorityProviderKind
from control_plane_kit_operations.ingress_realization import IngressProviderRegistration
from control_plane_kit_operations.postgres import PostgresUnitOfWork
from tests.test_managed_application_chain import ForbiddenRecovery, now

from signed_path_services import PathServices
from test_execution_lease_renewal_clients import PREVIEW, CONFIRM
from test_run_graph_clients import RunGraphPostgresClientTests
from test_standard_mcp import FixtureReplyLost, host_fixture


class Delivery(httpx2.ASGITransport):
    """Discard the first successful successor reply after the app has returned."""
    lost = None

    async def handle_async_request(self, request):
        response = await super().handle_async_request(request)
        if request.url.path.endswith("/reobserve-health") and response.status_code == 200 and self.lost is None:
            await response.aread()
            self.lost = response.json()
            await response.aclose()
            raise FixtureReplyLost("lost worker acknowledgement", request=request)
        return response


@asynccontextmanager
async def host(f, *, drop=False):
    client = RunGraphPostgresClientTests("test_replacement_stop_is_reachable_by_run_id_then_by_activity")
    server = host_fixture.CpkHttpHostTests("test_every_operator_contract_reaches_unchanged_auth_boundary")
    server.mcp_profile = "standard"
    server.setUp()
    try:
        from control_plane_kit_servers_cpk_server.operations_application import (
            OperationsApplicationFactory, OperationsEffectPorts, OperationsIdFactories,
            WorkspaceAuthorityConfiguration,
        )
        subjects = {b"valid-token": f.operator.principal.identity, b"supervisor": f.approver.principal.identity,
                    b"worker-a": f.member, b"worker-b": f.successor}
        authenticate = server.verifier.authenticate

        def verify(token):
            if token in subjects:
                return AuthenticatedPrincipal(subjects[token])
            return authenticate(token)

        server.verifier.authenticate = verify
        policy = replace(f.admin_policy, known_identities=(*f.admin_policy.known_identities,
            f.operator.principal.identity, f.approver.principal.identity, f.successor))
        authority = WorkspaceAuthorityConfiguration(policy, f.capabilities)
        ports = OperationsEffectPorts(None, {IngressAuthorityProviderKind.CLOUDFLARE:
            IngressProviderRegistration(f.ingress, "cpk.ingress-invocations.v1")},
            ManagedHealthAdapterRegistration(f.bridge(), "cpk.semantic-invocations.v1"),
            f.registry, ForbiddenRecovery(), disabled_runtime_adapter=f.runtime)
        # The prefix tracker lacks run_graph_snapshot. Keep the database, open a fresh host transaction.
        factory = OperationsApplicationFactory(lambda: PostgresUnitOfWork(f.tracker._connect), ports,
            OperationsIdFactories(*(lambda: uuid4().hex for _ in range(5))), clock=now,
            workspace_authority=authority)
        with patch.object(server.server, "_operations_application", return_value=factory()):
            app = server.server.create_app(server.config, server.verifier, control=server.authority.config)
        transport = Delivery(app=app) if drop else httpx2.ASGITransport(app=app)
        async with app.router.lifespan_context(app), httpx2.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8080",
                headers={"Authorization": "Bearer valid-token"}) as http:
            client.http = http
            yield client, transport
    finally:
        server.tearDown()


async def post(client, path, payload, token="worker-b", *, status=200):
    response = await client.http.post(path, json=payload, headers={"Authorization": "Bearer " + token})
    if response.status_code != status:
        raise AssertionError(f"{path.rsplit('/', 1)[-1]} returned HTTP {response.status_code}, expected {status}")
    if status == 200:
        return response.json()


def current_pair(f):
    with f.unit_of_work() as uow:
        workspace = uow.stores.workspaces.get("workspace-a")
        return workspace.current_graph_id, workspace.current_realized_projection_id


def deliveries(f):
    return (tuple(f.runtime.calls), tuple(f.ingress.calls), tuple(f.health.native_reads),
            tuple(f.signings), tuple(f.transport.calls), tuple(f.received))


def gateway_verdict(f, activity_id, number):
    identity = EffectAttemptIdentity(RunId(f.run_id), activity_id, number)
    with f.unit_of_work() as uow:
        attempt = uow.stores.effect_attempts.get(identity)
        record = uow.stores.effect_outcomes.get(identity, attempt.latest_transition_event.event_id)
        reply = record.outcome.result.evidence["health"]
        f.assertEqual(reply["kind"], "readiness")
        return reply["outcome"]


def verify_signed_attempt(f, graph, number):
    calls = [i for i in graph["invocations"] if i["attempt"] == number]
    f.assertCountEqual([i["kind"] for i in calls], ["secret-resolution"] * 2 + ["signed-health-transport"])
    f.assertTrue(all(i["outcome"] == "returned" for i in calls))


async def renew(f, client):
    changed = f.connection.execute("UPDATE cpk_execution_requests SET lease_expires_at=clock_timestamp() "
                                   "WHERE request_id=%s", (f.request_id,))
    f.assertEqual(changed.rowcount, 1)
    coords = dict(workspace_id="workspace-a", run_id=f.run_id)
    async with client.client() as mcp:
        proposal = await mcp.call_tool(PREVIEW, coords)
        f.assertFalse(proposal.is_error)
        value = proposal.structured_content
        f.assertTrue(value["eligible"])
        f.assertGreater(value["ready_count"], 0)
        args = dict(**coords, proposal_fingerprint=value["proposal_fingerprint"], idempotency_key="after-path")
        confirmation = await mcp.call_tool(CONFIRM, args)
        f.assertFalse(confirmation.is_error)
        return confirmation.structured_content["generation"]


def check_qualification(f, bridge, inputs):
    """Use the exact plan supplied by Operations. No fresh discovery is permitted."""
    from control_plane_kit_operations.managed_runtime_assignments import managed_runtime_assignment_id
    from control_plane_kit_core.planning import ObserveManagementBootstrap, ObserveNodeHealth

    target, = inputs["selections"]
    expected = tuple(a.activity_id for a in inputs["plan"].activities
        if type(a.operation) in (ObserveManagementBootstrap, ObserveNodeHealth))
    f.assertGreater(len(expected), 1)
    other = replace(target, runtime_id="other", assignment_id=managed_runtime_assignment_id(
        target.installation_id, target.workspace_id, "other", target.authority_ref))
    with patch.object(type(bridge.provider_clients), "select",
            side_effect=AssertionError("qualification attempted discovery")) as discover:
        f.assertEqual(bridge.qualify_selected(**inputs), expected)
        f.assertIsNone(replace(bridge, native=None).qualify_selected(**inputs))
        for invalid in ((), (target, target), (other,), (target, other),
                (replace(target, registration_id="other"),), (replace(target, capability_id="uninstalled"),)):
            f.assertIsNone(bridge.qualify_selected(**dict(inputs, selections=invalid)))
        discover.assert_not_called()


async def exercise(f):
    _, original, marker = await f.signed_return()
    unresolved = f.actual_final(original)
    first = deliveries(f)
    f.assertEqual(len(f.ingress.create_allocation_names), 1)
    f.assertEqual(len(f.ingress.create_custody_grants), 1)
    f.assertEqual(len(f.health.native_reads), 1)
    gateway = ("gateway", "GET", "/__control/health/readiness", True, 200)
    f.assertEqual(f.received, [gateway])
    base = "/workspaces/workspace-a"
    path = base + "/runs/" + f.run_id
    recovery = base + "/health-reobservations/"
    locator = dict(run_id=f.run_id, activity_id=marker.activity_id, attempt=marker.attempt,
                   dispatch_id=marker.invocation_id)
    current = current_pair(f)
    readiness, = (a.activity_id.value for a in f.plan.activities if
                  getattr(a.operation, "stage", None) is ManagementBootstrapStage.GATEWAY_INGRESS_READY)
    async with host(f, drop=True) as (client, transport):
        before = await client.read_both(marker)
        initial = await client.read_both(marker, focus=True)
        verify_signed_attempt(f, initial, 1)
        old, = initial["attempts"]
        f.assertEqual((old["status"], old["outcome"]), ("started", None))
        request = dict(**locator, next_worker_id=f.successor.subject_id)
        await post(client, recovery+"preview", request, "worker-b", status=403)
        proposal = await post(client, recovery+"preview", request, "valid-token")
        f.assertEqual(proposal["status"], "approval-required")
        approve = dict(**locator, next_worker_identity=f.successor.descriptor(),
                       proposal_fingerprint=proposal["proposal_fingerprint"], idempotency_key="approve-path")
        await post(client, recovery+"approve", approve, "valid-token", status=403)
        receipt = await post(client, recovery+"approve", approve, "supervisor")
        f.assertEqual(await post(client, recovery+"approve", approve, "supervisor"), receipt)
        f.assertEqual(receipt["next_generation"], f.generation + 1)
        authorized = dict(authorization_id=receipt["authorization_id"], claim_generation=receipt["next_generation"])
        await post(client, path+"/reobserve-health", {**authorized, "claim_generation": f.generation}, status=403)
        f.assertEqual(deliveries(f), first)
        # A valid unhealthy reply establishes the path, never gateway readiness.
        from control_plane_kit_servers_cpk_server.managed_health import ManagedHealthBridge
        qualify = getattr(ManagedHealthBridge, "qualify_selected", None)
        f.assertTrue(callable(qualify), "signed recovery needs database-free plan qualification")
        qualifications = []
        def record(bridge, **inputs):
            result = qualify(bridge, **inputs)
            qualifications.append((bridge, inputs, result is not None))
            return result

        f.gateway.state.gateway_local_health.configured = False
        try:
            with patch.object(ManagedHealthBridge, "qualify_selected", record), f.assertRaises(FixtureReplyLost):
                await post(client, path+"/reobserve-health", authorized)
        finally:
            f.gateway.state.gateway_local_health.configured = True
            print("Signed recovery qualification:", [ok for _, _, ok in qualifications],
                "delivery deltas:", tuple(len(now) - len(old) for now, old in zip(deliveries(f), first)), flush=True)
        f.assertEqual(len(qualifications), 1)
        bridge, inputs, supported = qualifications[0]
        f.assertTrue(supported)
        check_qualification(f, bridge, inputs)
        f.assertEqual(transport.lost["coordinator_status"], "progressed")
        f.assertEqual(f.received, [gateway] * 2)
        f.assertEqual(f.transport.calls, ["/cpk/health/readiness"] * 2)
        f.assertCountEqual(f.signings, [(worker.subject_id, role)
            for worker in (f.member, f.successor) for role in ("transit", "workload")])
        recorded = deliveries(f)
        f.assertEqual(recorded[:3], first[:3])
        after = await client.read_both(marker, focus=True)
        verify_signed_attempt(f, after, 2)
        f.assertEqual(gateway_verdict(f, marker.activity_id, 2), "unhealthy")
        f.assertEqual([(a["attempt"], a["status"], a["worker_id"]) for a in after["attempts"]],
                      [(1, "started", f.member.subject_id), (2, "succeeded", f.successor.subject_id)])
        f.assertEqual(after["attempts"][0]["original_event_id"], old["original_event_id"])
        f.assertEqual(f.actual_final(original), unresolved)

    async with host(f) as (fresh, _):
        f.assertEqual(await fresh.read_both(marker, focus=True), after)
        f.assertEqual(await post(fresh, path+"/reobserve-health", authorized), transport.lost)
        graph = await fresh.read_both(marker)
        pending, = (a for a in graph["activities"] if a["activity_id"] == readiness)
        f.assertNotEqual(pending["schedule_state"], "succeeded")
        f.assertEqual(current_pair(f), current)
        generation = await renew(f, fresh)
        f.assertEqual(generation, receipt["next_generation"] + 1)
        f.assertEqual(deliveries(f), recorded)
        for index in range(len(f.plan.activities) + 1):
            result = await post(fresh, path+"/execute", dict(claim_generation=generation,
                max_effects=1, idempotency_key=f"normal-{index}"))
            if result["coordinator_status"] == "completed":
                break
            f.assertEqual(result["coordinator_status"], "progressed")
        f.assertEqual((result["coordinator_status"], result["run_status"]), ("completed", "succeeded"))
        f.assertEqual(f.received, [gateway] * 3 + [("api", "GET", "/__control/health/liveness", True, 200)])
        f.assertEqual(f.transport.calls, ["/cpk/health/readiness"] * 3 + ["/cpk/health/liveness"])
        final = await fresh.read_both(marker)
        f.assertEqual(gateway_verdict(f, readiness, 1), "healthy")
        f.assertTrue(all(a["schedule_state"] == "succeeded" for a in final["activities"]))
        done = {a["activity_id"] for a in before["activities"] if a["schedule_state"] == "succeeded"}
        f.assertTrue(done)
        for name in ("attempts", "invocations"):
            f.assertEqual([row for row in before[name] if row["activity_id"] in done],
                          [row for row in final[name] if row["activity_id"] in done])
        f.assertEqual(tuple(f.ingress.calls), first[1])
        f.assertEqual(tuple(f.health.native_reads), first[2])
        f.assertEqual(f.actual_final(original), unresolved)
        f.assertEqual(current_pair(f), current)
        plan = f.plan_descriptor
        target = plan["desired_graph_id"], plan["desired_realized_projection_id"]
        f.assertNotEqual(current, target)
        advanced = await post(fresh, path+"/advance-current-graph", dict(plan_id=f.plan_id,
            expected_current_graph_id=current[0], expected_current_realized_projection_id=current[1],
            desired_graph_id=target[0], desired_realized_projection_id=target[1],
            expected_desired_graph_revision=plan["desired_graph_revision"],
            claim_generation=generation, idempotency_key="advance"))
        f.assertEqual(advanced["to_graph_id"], target[0])
        f.assertEqual(current_pair(f), target)
        print(f"Signed PATH: {len(done)} prior activities preserved, one successor read, zero replay sends, "
              f"renewed lease, {len(final['activities'])} activities succeeded, Current verified", flush=True)


def demonstrate(case):
    fixture = PathServices()
    case.addCleanup(fixture.doCleanups)
    fixture.setUp()
    case.addCleanup(fixture.tearDown)
    with ExitStack() as stack:
        fixture.listen(stack)
        asyncio.run(exercise(fixture))
