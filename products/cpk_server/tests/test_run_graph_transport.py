"""Fresh SDK and HTTP clients against the product build with Run Graph inspection."""
import unittest

from jsonschema import Draft202012Validator
from control_plane_kit_core.operations import ControlPlaneServiceRole
from test_standard_mcp import StandardMcpFixture


TOOL = "get_run_graph"
COORDS = {"workspace_id": "workspace-a", "run_id": "run-a"}
PATH = "/workspaces/workspace-a/runs/run-a/graph"


class RunGraphTransportTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    async def test_fresh_clients_discover_summary_and_optional_activity_focus(self):
        service = self.host.services[ControlPlaneServiceRole.READS]
        for mode, focus in (("auto", None), ("legacy", "verify:6")):
            async with self.client(mode) as client:
                tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                self.assertIn(TOOL, tools, "Run Graph inspection is missing from standard MCP discovery")
                tool = tools[TOOL]
                self.assertTrue(tool.annotations.read_only_hint)
                self.assertFalse(tool.annotations.destructive_hint)
                self.assertFalse(tool.annotations.open_world_hint)
                schema = Draft202012Validator(tool.input_schema)
                self.assertTrue(schema.is_valid(COORDS))
                self.assertTrue(schema.is_valid({**COORDS, "activity_id": "verify:6"}))
                for extra in ({"activity_id": None}, {"activity_id": ""}, {"retry": True}):
                    self.assertFalse(schema.is_valid({**COORDS, **extra}))
                query = {"activity_id": focus} if focus is not None else {}
                http = await self.http.get(PATH, params=query)
                self.assertEqual(http.status_code, 200)
                reply = await client.call_tool(TOOL, {**COORDS, **query})
                self.assertFalse(reply.is_error, reply.structured_content)
                http_read, mcp_read = service.requests[-2:]
                self.assertEqual(http_read.route_id, "read.run-graph")
                self.assertEqual(mcp_read.route_id, http_read.route_id)
                self.assertEqual({**http_read.path_parameters, **http_read.payload}, {**COORDS, **query})
                self.assertEqual(mcp_read.payload, {**COORDS, **query})
                self.assertEqual(http_read.principal, mcp_read.principal)

    async def test_malformed_focus_and_unrelated_fields_are_refused_before_dispatch(self):
        reads = self.host.services[ControlPlaneServiceRole.READS]
        async with self.client() as client:
            for query in ("activity_id=verify&activity_id=other", "activity_id=%FF", "limit=1"):
                self.assertEqual((await self.http.get(PATH + "?" + query)).status_code, 400)
            for change in ({"activity_id": None}, {"activity_id": 6}, {"limit": 1}, {"retry": True}):
                result = await client.call_tool(TOOL, {**COORDS, **change})
                self.assertTrue(result.is_error)
                self.assertEqual(result.structured_content["error"]["status"], 400)
        self.assertEqual(reads.requests, [])

    async def test_oversized_graph_has_the_same_bounded_refusal_on_http_and_mcp(self):
        self.host.services[ControlPlaneServiceRole.READS].handle = lambda request: {
            "activities": ["private-canary" + "x" * 1_048_576]
        }
        http = await self.http.get(PATH)
        self.assertEqual(http.status_code, 503)
        async with self.client() as client:
            reply = await client.call_tool(TOOL, COORDS)
            self.assertTrue(reply.is_error)
            self.assertEqual(reply.structured_content, http.json())
            self.assertNotIn("private-canary", str(reply.content))
