"""Author a first receiver through MCP without selecting or executing the draft."""
import unittest

from control_plane_kit_core.operations import ControlPlaneServiceRole
from control_plane_kit_core.policies import PolicyScope
from control_plane_kit_core.topology import DEFAULT_GRAPH_CODEC
from control_plane_kit_operations.cpk_server import CpkServerPlanningService, CpkServerReadService
from tests import test_managed_declaration_update_admission as admission
from tests.draft_catalogue_fixture import principal
from test_standard_mcp import StandardMcpFixture


class ManagementEdgeClientTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    async def test_legacy_client_receives_revision(self):
        await self.author_revision("legacy", lose_reply=False)

    async def test_fresh_client_recovers_revision_after_lost_reply(self):
        await self.author_revision("auto", lose_reply=True)

    async def author_revision(self, mode, *, lose_reply):
        fixture = admission.FirstReceiverDraftTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        current, desired, products = admission.FirstReceiverAdmissionTests().pair()
        fixture.register_products(products)
        pins = fixture.pins()
        self.host.services.update({
            ControlPlaneServiceRole.READS: CpkServerReadService(fixture.unit_of_work),
            ControlPlaneServiceRole.PLANNING: CpkServerPlanningService(None,
                desired_topology_drafts=fixture.catalogue()),
        })
        actor = principal()
        authenticate = self.host.verifier.authenticate
        self.host.verifier.authenticate = lambda token: actor if token == b"valid-token" else authenticate(token)
        base = {"workspace_id": "workspace-a", "session_id": fixture.sessions["workspace-a"],
                "receiver_lifecycle": pins.descriptor()}
        original = DEFAULT_GRAPH_CODEC.encode(current)
        self.assertNotIn("management_edges", original)
        async with self.client(mode) as writer:
            created = await writer.call_tool("create_desired_topology_draft", {
                **base, "graph": original, "title": "First receiver", "idempotency_key": "create"})
            self.assertFalse(created.is_error, created.structured_content.get("error"))
            draft = created.structured_content
            self.assertEqual(draft["revision"], 1)
            graph = DEFAULT_GRAPH_CODEC.encode(desired)
            revise = {**base, "draft_id": draft["draft_id"], "graph": graph,
                      "expected_head_revision": 1, "idempotency_key": "add-receiver"}
            tool = "revise_desired_topology_draft"
            if not lose_reply:
                reply = await writer.call_tool(tool, revise)
                self.assertFalse(reply.is_error, reply.structured_content.get("error"))
        if lose_reply:
            self.mode = mode
            transport = await self.assert_transport_loss(tool, revise)
            self.assertEqual(transport.sends, 1)

        coordinates = {"workspace_id": "workspace-a", "draft_id": draft["draft_id"], "revision": 2}
        async with self.client(mode) as fresh:
            read = await fresh.call_tool("get_desired_topology_draft_revision", coordinates)
            self.assertFalse(read.is_error, read.structured_content.get("error"))
            detail = read.structured_content
            self.assertEqual({key: detail[key] for key in coordinates}, coordinates)
            self.assertNotEqual(detail["graph_id"], draft["graph_id"])
            if not lose_reply:
                self.assertEqual(reply.structured_content, {**coordinates, "graph_id": detail["graph_id"]})
            self.assertEqual(detail["graph_descriptor"]["management_edges"], {
                "self": {"gateway": "gateway", "member": "gateway", "socket": "http", "check": "readiness"},
                "api": {"gateway": "gateway", "member": "api", "socket": "http", "check": "readiness"},
            })
            with fixture.unit_of_work() as uow:
                for receipt, expected in ((draft, original), (detail, graph)):
                    saved = uow.stores.graphs.get(receipt["graph_id"])
                    self.assertTrue(saved.graph_descriptor == expected, "stored graph differs from authored graph")
            before = fixture.admission_truth()
            stale = await fresh.call_tool(tool, {**revise, "idempotency_key": "stale"})
            self.assertEqual(stale.structured_content["error"]["status"], 409)
            actor = principal(scopes=(PolicyScope.INSTANCE_WORKSPACE_READ,))
            denied = await fresh.call_tool(tool, {**revise, "expected_head_revision": 2,
                                                 "idempotency_key": "revoked"})
            self.assertEqual(denied.structured_content["error"]["status"], 403)
            self.assertTrue(fixture.admission_truth() == before, "refused edit changed durable draft state")
        self.assertEqual(fixture.pins(), pins)
