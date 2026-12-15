"""Installed MCP and HTTP boundaries for one Current observation and its receipt."""
import unittest

from test_standard_mcp import StandardMcpFixture
from tests.current_health_observation_fixture import CurrentHealthObservationFixture, prepare_current_health_graph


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
            for field in ("node_id", "provider_socket_name", "idempotency_key"):
                self.assertEqual(command.input_schema["properties"][field]["maxLength"], 200)
            self.assertEqual(read.input_schema["properties"]["observation_id"]["maxLength"], 200)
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


class CurrentObservationPostgresClientTests(StandardMcpFixture, CurrentHealthObservationFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.initialize_workspace()

    async def test_one_signed_gateway_read_is_recoverable_from_a_fresh_client(self):
        from contextlib import asynccontextmanager
        import time
        from unittest.mock import patch
        from uuid import uuid4
        import httpx
        import httpx2
        from fastapi import FastAPI
        from control_plane_kit_core import NodeHealthReadOutcome, ReceiverManagementRoutesCodec
        from control_plane_kit_interpreters.probes.health_signing import Ed25519HealthCredentialPairSigner
        from control_plane_kit_interpreters.probes.health_transport import SignedGatewayHealthClient
        from control_plane_kit_server_sdk.fastapi import install_cpk_wrapper
        from control_plane_kit_servers_cpk_local_gateway.health_relay import GatewayHealthRelay
        from control_plane_kit_servers_cpk_local_gateway.health_transit_verification import gateway_health_transit_verifier_from_artifact
        from control_plane_kit_servers_cpk_local_gateway.server import create_app as create_gateway
        from control_plane_kit_servers_cpk_server.current_health_observation import CurrentHealthObservationDispatcher
        from control_plane_kit_servers_cpk_server.operations_application import (
            OperationsApplicationFactory, OperationsEffectPorts, OperationsIdFactories, WorkspaceAuthorityConfiguration)
        from receiver_acceptance_material import AuthoredMaterial
        from receiver_acceptance_ports import InstalledTransport, KeyMaterialSubstitute, PublicAddressSubstitute

        material = AuthoredMaterial()
        operator = self.host.verifier.authenticate(b"valid-token").identity
        prepare_current_health_graph(self, graph=material.a, documents=material.documents,
            public_keys=material.public, decoders=material.decoders, identity=operator)
        workload = FastAPI()
        install_cpk_wrapper(workload, configuration=material.configurations["api"],
                            readiness=lambda: NodeHealthReadOutcome.HEALTHY)
        workload_http = InstalledTransport({"api": workload})
        artifacts = {a.artifact_id: a for a in material.a.nodes["gateway"].configuration_artifacts}
        routes = ReceiverManagementRoutesCodec().decode_bytes(artifacts["gateway-health-targets"].content.encode())
        clock = lambda: int(time.time())
        gateway = create_gateway(control_configuration=material.configurations["gateway"],
            health_relay=GatewayHealthRelay(routes, gateway_health_transit_verifier_from_artifact(
                artifacts["gateway-health-transit"]), clock=clock, transport=workload_http))
        keys = KeyMaterialSubstitute(material)
        dispatcher = CurrentHealthObservationDispatcher(Ed25519HealthCredentialPairSigner(keys, clock),
            SignedGatewayHealthClient(clock, public_resolver=PublicAddressSubstitute(),
                                      transport=httpx.ASGITransport(app=gateway)))

        @asynccontextmanager
        async def client_host(sender):
            ids = OperationsIdFactories(*(lambda: uuid4().hex for _ in range(5)))
            ports = OperationsEffectPorts(None, None, None, material.decoders, self.fail,
                disabled_runtime_adapter=self.fail, current_health_dispatcher=sender)
            factory = OperationsApplicationFactory(self.unit_of_work, ports, ids,
                workspace_authority=WorkspaceAuthorityConfiguration(self.administration_policy, self.capability_policy))
            with patch.object(self.host.server, "_operations_application", return_value=factory()):
                app = self.host.server.create_app(self.host.config, self.host.verifier, control=self.host.authority.config)
            async with app.router.lifespan_context(app), httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
                    base_url="http://127.0.0.1:8080", headers={"Authorization": "Bearer valid-token"}) as http:
                async with self.client(http=http) as native:
                    yield http, native

        async with gateway.router.lifespan_context(gateway), workload.router.lifespan_context(workload):
            async with client_host(dispatcher) as (_, native):
                first = await native.call_tool(REQUEST, INPUT)
                self.assertFalse(first.is_error, first.structured_content)
                receipt = first.structured_content
                self.assertEqual((receipt["node_id"], receipt["health_kind"], receipt["outcome"]),
                                 ("api", "readiness", "healthy"))
                self.assertEqual(receipt["status"], "observed")
                self.assertTrue(receipt["completed_at"])
                self.assertTrue(receipt["current_graph_id"])
                self.assertTrue(receipt["current_projection_id"])
                self.assertGreater(receipt["current_revision"], 0)
            async with client_host(None) as (http, fresh):
                repeat = await fresh.call_tool(REQUEST, INPUT)
                self.assertFalse(repeat.is_error, repeat.structured_content)
                self.assertEqual(repeat.structured_content, receipt)
                coords = {"workspace_id": INPUT["workspace_id"], "observation_id": receipt["observation_id"]}
                read = await fresh.call_tool(RECEIPT, coords)
                self.assertFalse(read.is_error, read.structured_content)
                self.assertEqual(read.structured_content, receipt)
                observed = await http.get(f"/workspaces/{coords['workspace_id']}/health-observations/{coords['observation_id']}")
                self.assertEqual((observed.status_code, observed.json()), (200, receipt))
        self.assertEqual(len(workload_http.calls), 1)
        self.assertEqual(len(keys.calls), 2)
