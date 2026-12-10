"""Workspace renewal over the installed SDK transport and its shared HTTP owner."""
import unittest

from test_standard_mcp import StandardMcpFixture


PREVIEW = "preview_execution_lease_renewal"
CONFIRM = "confirm_execution_lease_renewal"
RECEIPT = "get_execution_lease_renewal_receipt"
COORDINATES = {"workspace_id": "workspace-a", "run_id": "run-a"}


class RenewalTransportTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    async def test_standard_client_discovers_the_three_operations_and_their_authority(self):
        async with self.client() as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertTrue({PREVIEW, CONFIRM, RECEIPT} <= tools.keys(),
                            "the renewal walkthrough is absent from the standard MCP catalogue")
            self.assertTrue(tools[PREVIEW].annotations.read_only_hint)
            self.assertTrue(tools[RECEIPT].annotations.read_only_hint)
            self.assertFalse(tools[CONFIRM].annotations.read_only_hint)
            self.assertIn("recovery:renew-claim", tools[CONFIRM].description)
            self.assertEqual(set(tools[CONFIRM].input_schema["required"]),
                             {*COORDINATES, "proposal_fingerprint", "idempotency_key"})
            self.assertEqual(set(tools[RECEIPT].input_schema["required"]),
                             {*COORDINATES, "action_id"})

    async def test_malformed_arguments_never_reach_the_owner(self):
        confirmation = {**COORDINATES, "proposal_fingerprint": "a" * 64,
                        "idempotency_key": "renew-this-boundary"}
        async with self.client() as client:
            for tool, arguments in (
                (PREVIEW, {**COORDINATES, "worker_id": "other-worker"}),
                (RECEIPT, {**COORDINATES, "action_id": ""}),
                (CONFIRM, {**confirmation, "scopes": ["recovery:renew-claim"]}),
                (CONFIRM, {**confirmation, "lease_duration_seconds": 999}),
                (CONFIRM, {**confirmation, "idempotency_key": "x" * 201}),
                (CONFIRM, {**confirmation, "proposal_fingerprint": "private-canary"}),
            ):
                with self.subTest(tool=tool, fields=tuple(arguments)):
                    result = await client.call_tool(tool, arguments)
                    self.assertTrue(result.is_error)
                    self.assertEqual(result.structured_content["error"]["status"], 400)
                    self.assertNotIn("private-canary", str(result.content))
        self.assertFalse(any(service.requests for service in self.host.services.values()))


class RestrictedRenewalTransportTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    mcp_profile = "grandparent-read-only-v1"

    async def test_restricted_client_cannot_invoke_renewal_by_name(self):
        async with self.client() as client:
            self.assertTrue({PREVIEW, CONFIRM, RECEIPT}.isdisjoint(
                tool.name for tool in (await client.list_tools()).tools))
            for name in (PREVIEW, CONFIRM, RECEIPT):
                result = await client.call_tool(name, {})
                self.assertEqual(result.structured_content["error"]["status"], 404)
        self.assertFalse(any(service.requests for service in self.host.services.values()))

    async def test_legacy_endpoint_enforces_the_same_restricted_catalogue(self):
        for method, name in (
            ("tools/call", CONFIRM), ("tools/call", "command.execution-lease-renewal.confirm"),
            ("resources/read", RECEIPT),
        ):
            response = await self.http.post(
                "/mcp/legacy",
                headers={"MCP-Method": method, "MCP-Protocol-Version": "2025-06-18"},
                json={"jsonrpc": "2.0", "id": 1, "method": method,
                      "params": {"name": name, "arguments": COORDINATES}},
            )
            self.assertEqual(response.status_code, 404)
        self.assertFalse(any(service.requests for service in self.host.services.values()))
