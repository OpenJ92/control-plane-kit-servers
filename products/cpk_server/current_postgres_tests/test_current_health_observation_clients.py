"""Installed MCP and HTTP boundaries for one Current observation and its receipt."""
import unittest

from test_standard_mcp import StandardMcpFixture


REQUEST = "request_current_health_observation"
RECEIPT = "get_current_health_observation"
INPUT = {
    "workspace_id": "workspace-a",
    "node_id": "api",
    "provider_socket_name": "http",
    "health_kind": "readiness",
    "idempotency_key": "one-fresh-observation",
}


class CurrentObservationTransportTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    async def test_discovery_distinguishes_the_one_shot_command_from_the_receipt_read(self):
        async with self.client() as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertTrue({REQUEST, RECEIPT} <= tools.keys(), "Current health tools are absent")
            command, read = tools[REQUEST], tools[RECEIPT]
            self.assertFalse(command.annotations.read_only_hint)
            self.assertTrue(command.annotations.open_world_hint)
            self.assertTrue(command.annotations.idempotent_hint)
            self.assertTrue(read.annotations.read_only_hint)
            self.assertEqual(set(command.input_schema["required"]), set(INPUT))
            self.assertEqual(set(read.input_schema["required"]), {"workspace_id", "observation_id"})
            self.assertIn("node-control:execute", command.description)
            for fields in ({"url": "https://example.invalid"}, {"run_id": "stale-run"},
                           {"health_kind": "custom"}, {"idempotency_key": ""}):
                result = await client.call_tool(REQUEST, {**INPUT, **fields})
                self.assertTrue(result.is_error)
                self.assertEqual(result.structured_content["error"]["status"], 400)
        self.assertFalse(any(service.requests for service in self.host.services.values()))

    async def test_duplicate_command_fields_and_filtering_the_receipt_are_refused(self):
        base = "/workspaces/workspace-a/health-observations"
        response = await self.http.post(base, content=b'{"node_id":"first","node_id":"second"}')
        self.assertEqual(response.status_code, 400)
        self.assertEqual((await self.http.get(base + "/observation-a?fresh=true")).status_code, 400)
        self.assertFalse(any(service.requests for service in self.host.services.values()))


class RestrictedCurrentObservationTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    mcp_profile = "grandparent-read-only-v1"

    async def test_saved_state_profile_does_not_offer_or_trigger_an_observation(self):
        async with self.client() as client:
            self.assertTrue({REQUEST, RECEIPT}.isdisjoint(tool.name for tool in (await client.list_tools()).tools))
            self.assertTrue((await client.call_tool(REQUEST, INPUT)).is_error)
        self.assertFalse(any(service.requests for service in self.host.services.values()))
