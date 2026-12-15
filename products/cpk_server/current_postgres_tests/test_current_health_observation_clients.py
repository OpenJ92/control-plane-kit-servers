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


class CurrentRelayBindingTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_declaration_on_another_configured_receiver_cannot_redirect_a_signed_read(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        import control_plane_kit_core as core
        from control_plane_kit_operations.current_health_observations import CurrentHealthObservationTransportError
        from control_plane_kit_operations.products import InlineDescriptorSource, RegisteredProduct
        from control_plane_kit_servers_cpk_server.current_health_observation import CurrentHealthObservationDispatcher
        from receiver_acceptance_material import AuthoredMaterial

        material = AuthoredMaterial()
        receiver, other, gateway = (material.configurations[name] for name in ("api", "api-y", "gateway"))
        self.assertNotEqual(receiver.target, other.target)
        self.assertEqual(receiver.declaration, other.declaration)
        graph = material.b  # Both receivers have valid, routable bindings in this single graph.
        gateway_product = material.documents["gateway"]
        grant_key = Mock()
        grant_key.issuer = "cpk-server"
        grant_key.gateway_target = gateway.target
        proposal = SimpleNamespace(
            observation_id="one-observation", actor_subject="reader",
            request=core.ReceiverHealthReadRequest(receiver.target, core.NodeControlAuthorityContext("current", "a"),
                core.NodeHealthReadKind.READINESS, receiver.declaration.identity(), "one-observation"),
            configured=other, gateway_configured=gateway, gateway_node=graph.nodes["gateway"],
            gateway_product=RegisteredProduct("gateway-product", "workspace-a",
                core.ProductReference.from_document(gateway_product), gateway_product,
                InlineDescriptorSource(), "operator", "2026-12-14T00:00:00Z"),
            gateway_transit_provider_socket_name="control", ingress=graph.public_ingresses[0],
            transit_grant=grant_key, workload_grant=grant_key,
            transit_authority=Mock(), workload_authority=Mock())
        signer, client, invocations = Mock(), Mock(), Mock(control_error=RuntimeError)
        dispatcher = CurrentHealthObservationDispatcher(signer, client)
        with self.assertRaises(CurrentHealthObservationTransportError) as caught:
            await dispatcher.dispatch(proposal, invocations=invocations)
        self.assertEqual(caught.exception.reason, "gateway-unavailable")
        signer.sign_observation.assert_not_called()
        client.dispatch.assert_not_called()
        invocations.admit.assert_not_called()
