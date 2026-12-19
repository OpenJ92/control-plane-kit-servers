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
import control_plane_kit_operations as ops
from control_plane_kit_operations.cpk_server import CpkServerExecutionCommandFailure
from control_plane_kit_operations.execution_invocations import ExecutionInvocationKind
from tests.test_postgres_coordinator_permissions import _CurrentCoordinatorPermission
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


class RegisteredOrigins:
    """Use the real worker and dispatch journal for each original installation."""

    register_public = execution.ManagedDeclarationUpdateExecutionTests.register_public
    advancement_payload = execution.ManagedDeclarationUpdateExecutionTests.advancement_payload

    def register_prerequisites(self):
        super().register_prerequisites()
        _CurrentCoordinatorPermission.configure_permissions(self, self.worker.identity, installation="binding-test")
        with self.unit_of_work() as uow:
            authorities = uow.stores.runtime_authorities
            runtime = authorities.get_active_for_update("workspace-a", self.graph.runtimes["docker"].authority_ref)
            management, public = self.graph.public_ingresses
            ingresses = uow.stores.ingress_authorities
            ingresses.register(workspace_id="workspace-a", authority_ref=public.authority_ref,
                authority=ingresses.get("workspace-a", management.authority_ref).authority,
                admitted_by="operator-a", admitted_at=chain.now())
            uow.commit()
        self.registration_id = runtime.registration_id
        assignments = ops.ManagedRuntimeAssignmentCommandService(self.unit_of_work,
            administration_policy=self.admin_policy, capability_policy=self.capabilities,
            clock=chain.now, id_factory=self.ids["session"])
        assignments.grant(ops.GrantManagedRuntimeAccess(self.admin_context, "workspace-a", "docker",
            runtime.authority_ref, runtime.registration_id, "local-docker", 0,
            ops.IdempotencyKey("binding-management")))

    def registered_worker(self):
        app = self.application(permission_policy=self.policy, runtime_registration=chain.RuntimeAdapterRegistration(
            self.runtime, exact_version_execute_with_authority=True, invocation_profile="cpk.semantic-invocations.v1"))
        return replace(app, authority_mode="dynamic", workspace_context_resolver=
            ops.WorkspaceContextResolver(self.unit_of_work, installation_id=self.installation))

    def next_operation(self, plan, run_id):
        with self.unit_of_work() as uow:
            events = uow.stores.execution.events_for_run(run_id)
        journal = chain.project_activity_journal(plan, chain.activity_journal_events(events))
        ready = chain.derive_schedule(plan, journal.state).ready
        return ready[0].operation if ready else None

    async def execute_origins(self, publish_key):
        registered = self.registered_worker()
        for index in range(len(self.plan.activities) + 1):
            start = type(self.next_operation(self.plan, self.run_id)) is chain.StartNode
            step = await self.invoke("command.deployment.execute", ControlPlaneServiceRole.EXECUTION,
                path={"workspace_id": "workspace-a", "run_id": self.run_id}, principal=self.worker,
                app=registered if start else self.app, payload={"claim_generation": self.generation,
                    "idempotency_key": f"{publish_key}-{index}", "max_effects": 1})
            if step["coordinator_status"] == "completed":
                break
            self.assertEqual(step["coordinator_status"], "progressed", step)
        self.assertEqual(step["run_status"], "succeeded")
        plan = self.plan_descriptor
        await self.invoke("command.graph.advance-current", ControlPlaneServiceRole.LIFECYCLE,
            path={"workspace_id": "workspace-a", "run_id": self.run_id}, principal=self.worker,
            payload={"plan_id": self.plan_id, "expected_current_graph_id": self.workspace["current_graph_id"],
                "expected_current_realized_projection_id": self.workspace["current_realized_projection_id"],
                "desired_graph_id": plan["desired_graph_id"],
                "desired_realized_projection_id": plan["desired_realized_projection_id"],
                "expected_desired_graph_revision": plan["desired_graph_revision"],
                "claim_generation": self.generation, "idempotency_key": publish_key})

    async def accept_retained_workload(self):
        # Reserve the managed fixture's receiver revision IDs for the following bootstrap.
        runtime = replace(self.graph.runtimes["docker"], children=("api",), management=None)
        base = replace(self.graph, public_ingresses=(), management_edges=(), runtimes={"docker": runtime},
            nodes={"api": self.graph.node("api")})
        self.ids["desired"] = chain.GeneratedIds("fileless-desired")
        ordinary = self.application()
        self.ids["desired"] = chain.GeneratedIds("chain-desired")
        prepared = await self.invoke("command.deployment.prepare", ControlPlaneServiceRole.PLANNING,
            app=ordinary, path={"workspace_id": "workspace-a"}, payload={
                "desired_graph": chain.DEFAULT_GRAPH_CODEC.encode(base),
                "expected_current": {"authored_graph_id": self.workspace["current_graph_id"],
                    "realized_projection_id": self.workspace["current_realized_projection_id"]},
                "expected_desired": None, "expected_desired_graph_revision": self.workspace["desired_graph_revision"],
                "title": "Ordinary API", "idempotency_key": "prepare-api"})
        self.plan_id = prepared["plan_id"]
        detail = await self.invoke("read.plan-detail", ControlPlaneServiceRole.READS,
            path={"workspace_id": "workspace-a", "plan_id": self.plan_id})
        self.plan_descriptor = detail["plan"]
        with self.unit_of_work() as uow:
            self.plan = uow.stores.activity_history.get_plan(self.plan_id).plan
        approval = prepared["approval_request_id"]
        session = self.plan_descriptor["session_id"]
        await self.invoke("command.approval.decide", ControlPlaneServiceRole.APPROVAL,
            path={"workspace_id": "workspace-a", "approval_id": approval},
            payload={"session_id": session, "decision": "approved", "idempotency_key": "approve-api"},
            principal=chain.operator_principal(subject_id="manager-a", scopes=(chain.PolicyScope.PLAN_APPROVE,)))
        admitted = await self.invoke("command.deployment.admit", ControlPlaneServiceRole.ADMISSION,
            path={"workspace_id": "workspace-a", "plan_id": self.plan_id}, payload={"session_id": session,
                "approval_request_id": approval, "readiness": [], "idempotency_key": "admit-api"})
        claimed = await self.invoke("command.run.claim", ControlPlaneServiceRole.LIFECYCLE,
            path={"workspace_id": "workspace-a", "run_id": admitted["execution_request_id"]}, principal=self.worker,
            payload={"lease_duration_seconds": 1800, "idempotency_key": "claim-api"})
        self.run_id, self.generation = claimed["run_id"], claimed["claim_generation"]
        await self.invoke("command.run.start", ControlPlaneServiceRole.EXECUTION,
            path={"workspace_id": "workspace-a", "run_id": self.run_id}, principal=self.worker,
            payload={"claim_generation": self.generation, "idempotency_key": "start-api"})
        await self.execute_origins("publish-api")
        with self.unit_of_work() as uow:
            ws = uow.stores.workspaces.get("workspace-a")
        self.workspace.update(current_graph_id=ws.current_graph_id,
            current_realized_projection_id=ws.current_realized_projection_id,
            desired_graph_revision=ws.desired_graph_revision)
        return {"authored_graph_id": ws.desired_graph_id, "realized_projection_id": ws.desired_realized_projection_id}

    def checked_dispatch(self, request):
        identity = chain.EffectAttemptIdentity(request.source.run_id, request.activity_id.value, 1)
        with self.unit_of_work() as uow:
            attempt = uow.stores.effect_attempts.get(identity)
            intent = uow.stores.effect_attempt_intents.get(identity)
            outcome = uow.stores.effect_outcomes.get(identity, attempt.latest_transition_event.event_id)
            dispatch = uow.stores.execution.original_final_invocation(identity,
                original_event_id=request.effect_id, request_fingerprint=intent.request_fingerprint,
                kind=ExecutionInvocationKind.PREPARED_RUNTIME_DISPATCH)
        self.assertIsNotNone(dispatch)
        self.assertEqual((dispatch.disposition.value, dispatch.outcome.value, dispatch.runtime_registration_id),
            ("admitted", "returned", self.registration_id))
        return attempt.state.status.value, intent.request_fingerprint, outcome.outcome.result

    def check_origin(self, request, key):
        status, fingerprint, result = self.checked_dispatch(request)
        self.assertEqual(status, "succeeded")
        receipt = result.evidence[key]
        self.assertEqual(receipt["request_fingerprint"], fingerprint)
        self.assertEqual(receipt["current_realization_fingerprint"], self.runtime.containers[request.operation.target.node_id])


class FirstBindingStopClients(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    specimen = readers.RunGraphPostgresClientTests.specimen
    serve = readers.RunGraphPostgresClientTests.serve
    read_both = readers.RunGraphPostgresClientTests.read_both

    async def prepare(self):
        # Keep the two-ingress setup and the existing advancement refusal check together.
        class Scenario(RegisteredOrigins, sources.PostgresTwoIngressAcceptanceTests):
            pass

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

        runtime = f.runtime.execute_with_authority
        starts = {}

        def dispatch(request, authority, *, invocations=None):
            if f.plan_descriptor["desired_graph_id"] != f.authored_revision:
                if type(request.operation) is chain.StartNode:
                    permit = invocations.admit("prepared-runtime-dispatch")
                    result = observe_origin(None, request)
                    invocations.record_outcome(permit, "returned")
                    starts["api"] = request
                    f.runtime.containers["api"] = result.evidence["node_installation_receipt"]["current_realization_fingerprint"]
                    return result
                return observe_origin(None, request)
            result = runtime(request, authority, invocations=invocations)
            if type(request.operation) is chain.StartNode and request.operation.target.node_id == "gateway":
                starts["gateway"] = request
                correlation = chain.configuration_invocation_correlation_for_request(request)
                receipt = chain.ConfigurationInstallationReceipt(correlation.request_fingerprint,
                    chain.configuration_invocation_selection_fingerprint(correlation.selection),
                    chain.ConfigurationInstallationDisposition.CREATED, None, f.runtime.containers["gateway"])
                return replace(result, evidence={**result.evidence, "configuration_installation_receipt": receipt.descriptor()})
            return result

        async def complete_initial():
            f.runtime.execute_with_authority = dispatch
            await f.prepare_and_start()
            await f.execute_origins("publish-before-binding")
            f.runtime.execute_with_authority = runtime
            f.check_origin(starts["api"], "node_installation_receipt")
            f.check_origin(starts["gateway"], "configuration_installation_receipt")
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

        def replace_node(request, authority, *, invocations):
            self.assertIsInstance(request.configuration_predecessor, FirstBindingPredecessor)
            node = request.operation.target.node_id
            dispatched.append(request)
            if node == "gateway" and fault == "gateway":
                for grant in request.secret_resolution_grants:
                    lookup = invocations.admit("secret-resolution", authorization_id=grant.authorization_id)
                    invocations.record_outcome(lookup, "returned")
                permit = invocations.admit("prepared-runtime-dispatch")
                result = RuntimeEffectResult.failed(request.effect_id, RuntimeEffectFailure(
                    "replacement-refused", "The gateway replacement was refused."))
                invocations.record_outcome(permit, "returned")
                return result
            return runtime(request, authority, invocations=invocations)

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

        registered = f.registered_worker()

        async def step(index):
            op = f.next_operation(f.record.plan, f.update_run)
            return await f.invoke("command.deployment.execute", ControlPlaneServiceRole.EXECUTION,
                app=registered if type(op) is ReconcileNode else f.app,
                path={"workspace_id": "workspace-a", "run_id": f.update_run}, principal=f.worker,
                payload={"claim_generation": f.update_generation,
                    "idempotency_key": f"stop-{index}", "max_effects": 1})

        for index in range(prefix):
            self.assertEqual((await step(index))["coordinator_status"], "progressed")
        stale = fault == "stale"
        if stale:
            execution.ManagedDeclarationUpdateExecutionTests.drift_public_snapshot(f)
            with self.assertRaises(CpkServerExecutionCommandFailure) as refused:
                await step(prefix)
            diagnostic = refused.exception.descriptor()["error"]["diagnostic"]
            self.assertEqual((diagnostic["run_id"], diagnostic["category"]), (f.update_run, "material-unavailable"))
            self.assertEqual([r.operation.target.node_id for r in dispatched], ["api"][:prefix])
        else:
            self.assertEqual((await step(prefix))["coordinator_status"], "failed")
            self.assertEqual([r.operation.target.node_id for r in dispatched], ["api", "gateway"])
            if fault == "gateway":
                status, _, result = f.checked_dispatch(dispatched[-1])
                self.assertEqual((status, result.failure.code), ("failed", "replacement-refused"))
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
