"""Disposable PostgreSQL proof of the public Run Graph on the current product."""
from dataclasses import replace
from datetime import datetime
import unittest
from urllib.parse import quote

from control_plane_kit_core.policies import PolicyScope
from control_plane_kit_operations.health_receiver_trust import HealthReceiverDecoders
from control_plane_kit_operations.postgres import PostgresUnitOfWork
from tests.draft_catalogue_fixture import principal
from tests import test_managed_selected_update_execution as replacement
from tests import test_run_graph_child08_checkpoints as verification
from test_standard_mcp import StandardMcpFixture


class RunGraphPostgresClientTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    def specimen(self, fixture):
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        return fixture

    def serve(self, workspace_id, unit_of_work):
        from control_plane_kit_servers_cpk_server.operations_application import (
            OperationsApplicationFactory, OperationsEffectPorts, OperationsIdFactories,
        )

        def forbidden_effect(*args, **kwargs):
            self.fail("run inspection used an execution or provider port")

        ports = OperationsEffectPorts(None, None, None, HealthReceiverDecoders(()),
                                     forbidden_effect, disabled_runtime_adapter=forbidden_effect)
        ids = OperationsIdFactories(*(forbidden_effect for _ in range(5)))
        self.host.services.update(OperationsApplicationFactory(unit_of_work, ports, ids)().services)
        self.reader = principal(workspace_id, scopes=(PolicyScope.INSTANCE_WORKSPACE_READ,))
        authenticate = self.host.verifier.authenticate

        def authenticate_reader(token):
            return self.reader if token == b"valid-token" else authenticate(token)

        self.host.verifier.authenticate = authenticate_reader

    async def read_both(self, marker, *, focus=False):
        args = {"workspace_id": marker.workspace_id, "run_id": marker.command.run_id}
        workspace = quote(marker.workspace_id, safe="")
        run = quote(marker.command.run_id, safe="")
        path = f"/workspaces/{workspace}/runs/{run}/graph"
        query = {"activity_id": marker.activity_id} if focus else {}
        http = await self.http.get(path, params=query)
        self.assertEqual(http.status_code, 200, http.text)
        async with self.client() as fresh:
            reply = await fresh.call_tool("get_run_graph", {**args, **query})
            self.assertFalse(reply.is_error, reply.structured_content)
        sdk_view, http_view = dict(reply.structured_content), http.json()
        # Each request observes its own PostgreSQL transaction timestamp.
        for view in (sdk_view, http_view):
            self.assertIsNotNone(datetime.fromisoformat(view.pop("snapshot_at")).utcoffset())
        self.assertEqual(sdk_view, http_view)
        self.assertEqual((sdk_view["workspace_id"], sdk_view["run_id"]),
                         (marker.workspace_id, marker.command.run_id))
        self.assertEqual(sdk_view["activity_id"], query.get("activity_id"))
        return sdk_view

    async def test_replacement_stop_is_reachable_by_run_id_then_by_activity(self):
        fixture = self.specimen(replacement.ManagedSelectedUpdateExecutionTests(
            "test_interrupted_retained_replacement_keeps_its_original_planned_dispatch"))
        marker = await fixture.interrupt_retained_replacement()
        self.serve(marker.workspace_id, lambda: PostgresUnitOfWork(fixture.tracker._connect))
        facts, effects = fixture.durable_snapshot(), fixture.effects()

        summary = await self.read_both(marker)
        focus = await self.read_both(marker, focus=True)
        step, = focus["activities"]
        self.assertIn(step, summary["activities"])
        self.assertEqual((step["activity_id"], step["schedule_state"]), (marker.activity_id, "running"))
        self.assertTrue(step["waiting_dependents"], "the replacement must explain a blocked dependent")
        for child_id in step["waiting_dependents"]:
            child, = (act for act in summary["activities"] if act["activity_id"] == child_id)
            self.assertIn(marker.activity_id, child["unmet_prerequisites"])
        calls = focus["invocations"]
        dispatch, = (call for call in calls if call["kind"] == "prepared-runtime-dispatch")
        self.assertEqual((dispatch["invocation_id"], dispatch["disposition"], dispatch["outcome"]),
                         (marker.invocation_id, "planned", None))
        reads = [call for call in calls if call["kind"] == "secret-resolution"]
        self.assertTrue(reads)
        self.assertTrue(all(call["outcome"] == "returned" for call in reads))
        self.assertEqual((fixture.durable_snapshot(), fixture.effects()), (facts, effects))

    async def test_verification_stop_preserves_disposition_and_rechecks_access_on_each_call(self):
        fixture = self.specimen(verification.RunGraphVerificationEvidenceTests(
            "test_original_acquisition_distinguishes_planned_pending_and_returned"))
        _, port = fixture.sample_port(acquire=False)
        marker = port.marker
        self.serve(marker.workspace_id, fixture.unit_of_work)
        summary = await self.read_both(marker)
        self.assertTrue(any(step["activity_id"] == marker.activity_id and step["schedule_state"] == "running"
                            for step in summary["activities"]))

        async def check(disposition, outcome):
            focus = await self.read_both(marker, focus=True)
            call, = focus["invocations"]
            self.assertEqual((call["kind"], call["invocation_id"], call["disposition"], call["outcome"]),
                             ("ordinary-verification-acquisition", marker.invocation_id, disposition, outcome))
            attempt, = focus["attempts"]
            self.assertIsNone(attempt["outcome"])

        await check("planned", None)
        permit = port.admit("ordinary-verification-acquisition")
        await check("admitted", "pending")
        port.record_outcome(permit, "returned")
        await check("admitted", "returned")

        args = {"workspace_id": marker.workspace_id, "run_id": marker.command.run_id}
        async with self.client() as client:
            first = await client.call_tool("get_run_graph", args)
            self.assertFalse(first.is_error)
            self.reader = replace(self.reader, workspace_grants=())
            denied = await client.call_tool("get_run_graph", args)
            self.assertTrue(denied.is_error)
            self.assertEqual(denied.structured_content["error"]["status"], 403)
            http = await self.http.get(f"/workspaces/{marker.workspace_id}/runs/{marker.command.run_id}/graph")
            self.assertEqual(http.status_code, 403)
            self.assertEqual(denied.structured_content, http.json())
