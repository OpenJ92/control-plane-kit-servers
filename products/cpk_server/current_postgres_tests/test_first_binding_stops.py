"""The Run Graph must explain a stopped first binding to a fresh MCP client.

Real PostgreSQL and Operations execution. Only the external product and health
ports are test doubles. The provider and Cloudflare proofs belong to #471.
"""
from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from control_plane_kit_core.delegation_keys import DelegationKeyPurpose
from control_plane_kit_core.node_control import NodeHealthReadKind
from control_plane_kit_core.node_health_read_results import NodeHealthReadOutcome
from control_plane_kit_core.operations import ControlPlaneServiceRole
from control_plane_kit_core.planning import ManagementBootstrapStage, ObserveNodeHealth, ReconcileNode, WaitForHealthy
from control_plane_kit_core.runtime_effects import FirstBindingPredecessor, RuntimeEffectFailure, RuntimeEffectResult
from control_plane_kit_core.topology import ManagementEdge, render_management_routes, validate_graph
from control_plane_kit_core.verification import (
    HttpVerificationEvidence, VerificationCapability, VerificationCompleted, VerificationIdentity, VerificationOutcome,
)
from control_plane_kit_operations.cpk_server import CpkServerApplicationError
from control_plane_kit_operations.coordinator import ExecutionCoordinatorConflict
from control_plane_kit_operations.workflows import InvalidOperationCommand
from control_plane_kit_operations.postgres import PostgresUnitOfWork
from tests import test_managed_application_chain as chain
from tests import test_managed_declaration_update_admission as admission
from tests import test_managed_declaration_update_execution as execution
from tests import test_postgres_accepted_installation_sources as sources
import test_run_graph_clients as readers
from test_standard_mcp import StandardMcpFixture


def routed(graph, members):
    edges = tuple(ManagementEdge("self" if name == "gateway" else name,
        "gateway", name, "http", NodeHealthReadKind.READINESS) for name in members)
    graph = replace(graph, management_edges=edges)
    content = admission.ROUTES.encode_bytes(render_management_routes(graph, "gateway")).decode()
    gateway = graph.node("gateway")
    return graph.update_node(replace(gateway, configuration_artifacts=tuple(
        replace(item, content=content, source_digest=None) if item.artifact_id == "gateway-health-targets" else item
        for item in gateway.configuration_artifacts)))


class FirstBindingStopClients(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    specimen = readers.RunGraphPostgresClientTests.specimen
    serve = readers.RunGraphPostgresClientTests.serve
    read_both = readers.RunGraphPostgresClientTests.read_both

    async def prepare(self):
        # Keep the two-ingress setup and the existing advancement refusal check together.
        class Scenario(sources.PostgresTwoIngressAcceptanceTests):
            register_public = execution.ManagedDeclarationUpdateExecutionTests.register_public
            advancement_payload = execution.ManagedDeclarationUpdateExecutionTests.advancement_payload

        f = self.specimen(Scenario())
        f.configure_fileless_creation()
        old, new, products = admission.FirstReceiverAdmissionTests().pair()
        prior, successor = (p.descriptor_document for p in products[-2:])
        f.documents["api"] = prior
        members = ("gateway", "connector", "application-connector")
        f.graph = routed(f.graph.update_node(old.node("api")), members)
        desired = routed(f.graph.update_node(new.node("api")), (*members, "api"))
        validate_graph(f.graph).require_valid()
        validate_graph(desired).require_valid()
        self.assertEqual(f.graph.node("api").configuration_artifacts, ())
        self.assertEqual(len(desired.node("api").configuration_artifacts), 1)

        # The ordinary predecessor advertises two HTTP probes before it has
        # a management receiver. Keep the original fileless start receipt.
        original = f.origin_result

        def observe_origin(context, request):
            result = original(context, request)
            if type(request.operation) is WaitForHealthy:
                return replace(result, observations=tuple(VerificationCompleted(
                    VerificationIdentity("api", request.source.desired_graph_id, check.check_id),
                    VerificationCapability.HTTP, VerificationOutcome.PASSED, 1, HttpVerificationEvidence(200, 0))
                    for check in prior.product.runtime_contract.verification.checks))
            return result

        f.origin_result = observe_origin

        async def complete_initial():
            await f.prepare_worker_connector_read()
            for _ in range(len(f.plan.activities) + 1):
                step = await f.execute_one()
                if step["coordinator_status"] == "completed":
                    break
                self.assertEqual(step["coordinator_status"], "progressed")
            self.assertEqual(step["run_status"], "succeeded")
            plan = f.plan_descriptor
            await f.invoke("command.graph.advance-current", ControlPlaneServiceRole.LIFECYCLE,
                path={"workspace_id": "workspace-a", "run_id": f.run_id}, principal=f.worker,
                payload={"plan_id": f.plan_id, "expected_current_graph_id": f.workspace["current_graph_id"],
                    "expected_current_realized_projection_id": f.workspace["current_realized_projection_id"],
                    "desired_graph_id": plan["desired_graph_id"],
                    "desired_realized_projection_id": plan["desired_realized_projection_id"],
                    "expected_desired_graph_revision": plan["desired_graph_revision"],
                    "claim_generation": f.generation, "idempotency_key": "publish-before-binding"})
            f.runtime.containers["api"] = "c" * 64  # configure_fileless_creation's receipt
            f.health = chain.RecordingManagedHealth(f)
            f.health.responses = []

        async def desired_update():
            _, config = admission.selected_wrapper(desired.node("api"))
            static, = (family for family in config.verifiers
                if family.purpose is DelegationKeyPurpose.WORKLOAD_NODE_CONTROL_SURFACE_READ)
            f.register_public(static.purpose,
                static.public_keys[0], active=True)
            await f.invoke("command.product.import", ControlPlaneServiceRole.PLANNING,
                path={"workspace_id": "workspace-a"}, payload={"descriptor_document": json.loads(successor.content),
                    "imported_at": chain.now(), "idempotency_key": "receiver-product"})
            f.documents["successor"] = successor
            return desired

        f.complete_initial = complete_initial
        f.desired_update = desired_update
        f.expected_derivation_profile = lambda: admission.INGRESS
        await execution.ManagedDeclarationUpdateExecutionTests.prepare_content(f)
        self.assertEqual(len(f.record.plan.activities), 6)
        self.assertEqual([item.operation.target.node_id for item in f.record.plan.activities
            if type(item.operation) is ReconcileNode], ["api", "gateway"])
        return f

    async def check_stop(self, fault, prefix):
        f = await self.prepare()
        runtime = f.runtime.execute_with_authority
        signed = f.health.observe_signed
        dispatched = []

        def replace_node(request, authority, **options):
            self.assertIsInstance(request.configuration_predecessor, FirstBindingPredecessor)
            node = request.operation.target.node_id
            dispatched.append(node)
            if node == "gateway" and fault == "gateway":
                return RuntimeEffectResult.failed(request.effect_id, RuntimeEffectFailure(
                    "replacement-refused", "The gateway replacement was refused."))
            return runtime(request, authority, **options)

        async def observe(realization, request, authority):
            result = await signed(realization, request, authority)
            op = request.operation
            if ((fault == "gateway-readiness" and
                    getattr(op, "stage", None) is ManagementBootstrapStage.GATEWAY_INGRESS_READY)
                    or (fault == "member-readiness" and type(op) is ObserveNodeHealth and op.node_id == "api")):
                result = replace(result, outcome=NodeHealthReadOutcome.UNHEALTHY)
                f.health.signed_reads[-1] = (request, authority.preparation, result)
            return result

        f.runtime.execute_with_authority = replace_node
        f.health.observe_signed = observe

        async def step(index):
            return await f.invoke("command.deployment.execute", ControlPlaneServiceRole.EXECUTION,
                path={"workspace_id": "workspace-a", "run_id": f.update_run}, principal=f.worker,
                payload={"claim_generation": f.update_generation,
                    "idempotency_key": f"stop-{index}", "max_effects": 1})

        for index in range(prefix):
            self.assertEqual((await step(index))["coordinator_status"], "progressed")
        stale = fault == "stale"
        if stale:
            execution.ManagedDeclarationUpdateExecutionTests.drift_public_snapshot(f)
            with self.assertRaises((CpkServerApplicationError, InvalidOperationCommand, ExecutionCoordinatorConflict)):
                await step(prefix)
            self.assertEqual(dispatched, ["api"][:prefix])
        else:
            self.assertEqual((await step(prefix))["coordinator_status"], "failed")
            self.assertEqual(dispatched, ["api", "gateway"])
        installs = tuple(f.runtime.calls[len(f.origin_calls):])
        self.assertEqual(len(installs), min(prefix, 2))
        records = f.mutation_records(installs)
        for request, (_, _, stored) in zip(installs, records, strict=True):
            receipt = stored.outcome.result.evidence["configuration_installation_receipt"]
            correlation = chain.configuration_invocation_correlation_for_request(request)
            self.assertEqual(receipt["disposition"], "replaced")
            self.assertEqual(receipt["request_fingerprint"], correlation.request_fingerprint)
            self.assertEqual(receipt["selection_fingerprint"],
                chain.configuration_invocation_selection_fingerprint(correlation.selection))
            self.assertEqual(receipt["prior_realization_fingerprint"],
                request.configuration_predecessor.current_realization_fingerprint)
            self.assertEqual(receipt["current_realization_fingerprint"],
                f.runtime.containers[request.operation.target.node_id])
        await execution.ManagedDeclarationUpdateExecutionTests.assert_not_advanced(f, "reject-" + fault)
        with f.unit_of_work() as uow:
            ws = uow.stores.workspaces.get("workspace-a")
        self.assertEqual((ws.current_graph_id, ws.current_realized_projection_id),
            (f.before_update.current_graph_id, f.before_update.current_realized_projection_id))
        self.assertEqual((ws.desired_graph_id, ws.desired_realized_projection_id),
            (f.update_plan["desired_graph_id"], f.update_plan["desired_realized_projection_id"]))
        self.serve("workspace-a", lambda: PostgresUnitOfWork(f.tracker._connect))
        before = f.durable_snapshot(), f.effects()
        view = await self.read_both(SimpleNamespace(workspace_id="workspace-a",
            command=SimpleNamespace(run_id=f.update_run)))
        ids = [a.activity_id.value for a in f.record.plan.activities]
        expected = dict.fromkeys(ids[:prefix], "succeeded")
        if not stale:
            expected[ids[prefix]] = "failed"
        self.assertEqual(len(view["attempts"]), len(expected))
        self.assertEqual({a["activity_id"]: a["status"] for a in view["attempts"]}, expected)
        self.assertEqual((f.durable_snapshot(), f.effects()), before)
        self.assertEqual(f.mutation_records(installs), records)

    async def test_stale_key_before_member(self):
        await self.check_stop("stale", 0)

    async def test_stale_key_before_gateway(self):
        await self.check_stop("stale", 1)

    async def test_gateway_refused_after_member(self):
        await self.check_stop("gateway", 1)

    async def test_signed_gateway_unhealthy(self):
        await self.check_stop("gateway-readiness", 4)

    async def test_signed_member_unhealthy(self):
        await self.check_stop("member-readiness", 5)
