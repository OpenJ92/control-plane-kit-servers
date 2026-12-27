"""Disposable, graph-selected SDK endpoints for the #473 recovery qualification."""
from dataclasses import replace
import time
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
import httpx

import control_plane_kit_core as core
from control_plane_kit_core.products import ProductDescriptorCodec, ProductReference
from control_plane_kit_core.secrets import SecretResolved, SecretValue
from control_plane_kit_core.topology import ManagementEdge, render_management_routes, validate_graph
from control_plane_kit_core.topology.graph import LiteralAddress
from control_plane_kit_interpreters.docker import DockerUnixSocketClientConfig
from control_plane_kit_interpreters.probes.health_transport import SignedGatewayHealthClient
from control_plane_kit_server_sdk.fastapi import install_cpk_wrapper
from control_plane_kit_servers_cpk_local_gateway.control_configuration import (
    gateway_control_configuration_artifact, gateway_control_declaration,
)
from control_plane_kit_servers_cpk_local_gateway.health_relay import GatewayHealthRelay
from control_plane_kit_servers_cpk_local_gateway.health_relay_configuration import (
    gateway_health_relay_configuration_artifact,
)
from control_plane_kit_servers_cpk_local_gateway.health_transit_configuration import (
    GatewayHealthTransitConfiguration, gateway_health_transit_configuration_artifact,
)
from control_plane_kit_servers_cpk_local_gateway.health_transit_verification import (
    Ed25519GatewayHealthTransitVerifier,
)
from control_plane_kit_servers_cpk_local_gateway.server import GatewayConfiguration, create_app
from tests import health_receiver_trust_fixture as trust, postgres_health_effect_start_fixture as seed
from tests.test_postgres_workspace_lease_renewal import PostgresSignedRenewalTests
from test_signed_handoff_service import LocalIngress, listen


def clock():
    return int(time.time())


class HealthIngress(LocalIngress):
    """Keep the production hostname and path checks. Only the final hop is loopback."""
    async def handle_async_request(self, request):
        path = request.url.path
        if (request.method != "POST" or path not in ("/cpk/health/readiness", "/cpk/health/liveness")
                or request.url != httpx.URL("https://8.8.8.8" + path)
                or request.extensions["sni_hostname"] != self.hostname
                or request.headers["host"].split(":")[0] != self.hostname
                or "authorization" not in request.headers):
            raise AssertionError("unexpected management ingress")
        self.calls.append(path)
        request.url = httpx.URL(f"http://127.0.0.1:{self.port}{path}")
        return await httpx.AsyncHTTPTransport.handle_async_request(self, request)


class SettledConnector:
    """The recording provider already observed this connector. It cannot run again."""
    def __init__(self, providers, observation):
        self.provider_clients = providers
        self.activity_id = observation.activity_id

    def qualify(self, *, plan, **kwargs):
        return (plan.activity(self.activity_id).activity_id,)

    select = qualify

    async def observe_connection(self, *args, **kwargs):
        raise AssertionError("unexpected connector repeat")


class PathServices(PostgresSignedRenewalTests):
    def authored_graph(self):
        from control_plane_kit_servers_cpk_server.health_receiver_adapters import health_receiver_decoders

        self.private = {role: Ed25519PrivateKey.generate() for role in ("transit", "workload")}
        self.public = {role: key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
            for role, key in self.private.items()}
        with patch.dict(trust.PEMS, self.public):
            graph, documents, _ = super().authored_graph()
            self.transit = GatewayHealthTransitConfiguration(self.targets["gateway"], "cpk-server",
                core.DelegationKeyPurpose.GATEWAY_NODE_HEALTH_READ_TRANSIT, (trust.public_key("transit"),))
        gateway = graph.node("gateway")
        control = replace(self.configurations["gateway"], declaration=gateway_control_declaration())
        self.configurations["gateway"] = control
        own = gateway_control_configuration_artifact(control)
        environment = tuple(replace(binding, value=own.target_path) for binding in gateway.public_environment)
        files = (gateway_health_transit_configuration_artifact(self.transit), own)
        gateway = replace(gateway, public_environment=environment, configuration_artifacts=files,
            block_spec=replace(gateway.block_spec, control_surfaces=(control.declaration.surface,)),
            endpoints={**gateway.endpoints, "control": replace(gateway.endpoints["control"],
                address=LiteralAddress("http://gateway:8001"))})
        graph = replace(graph, nodes={**graph.nodes, "gateway": gateway}, management_edges=(
            ManagementEdge("gateway-self", "gateway", "gateway", "control", core.NodeHealthReadKind.READINESS),
            ManagementEdge("api-health", "gateway", "api", "http", core.NodeHealthReadKind.LIVENESS)))
        self.routes = render_management_routes(graph, "gateway")
        files += (gateway_health_relay_configuration_artifact(self.routes),)
        product = documents["gateway"].product
        contract = replace(product.runtime_contract, configuration_artifacts=files,
            public_environment=environment, control_surfaces=gateway.block_spec.control_surfaces)
        document = ProductDescriptorCodec().encode_document(replace(product, runtime_contract=contract))
        reference = ProductReference.from_document(document)
        gateway = replace(gateway, configuration_artifacts=files, metadata={**gateway.metadata,
            "product_descriptor_digest": reference.descriptor_sha256.value})
        graph = self.native_before_path_graph(replace(graph, nodes={**graph.nodes, "gateway": gateway}))
        validate_graph(graph).require_valid()
        return graph, {**documents, "gateway": document}, health_receiver_decoders(gateway_documents=(document,))

    def register_prerequisites(self):
        with patch.multiple(seed, PUBLIC_KEY_A=self.public["transit"], PUBLIC_KEY_B=self.public["workload"]):
            super().register_prerequisites()

    def resolve(self, grant):
        role, = (name for name, key in self.keys.items() if key.private_key_reference == grant.reference)
        self.assertEqual((grant.workspace_id, grant.run_id), ("workspace-a", self.run_id))
        self.signings.append((grant.actor_subject, role))
        pem = self.private[role].private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        return SecretResolved(grant.reference, SecretValue(pem))

    def listen(self, stack):
        self.received, self.signings = [], []
        relay = GatewayHealthRelay(self.routes, Ed25519GatewayHealthTransitVerifier(self.transit), clock)
        self.gateway = create_app(GatewayConfiguration({}), health_relay=relay,
            control_configuration=self.configurations["gateway"], clock=clock)
        api = FastAPI()
        install_cpk_wrapper(api, configuration=self.configurations["api"], clock=clock,
            liveness=lambda: core.NodeHealthReadOutcome.HEALTHY)

        def count(app, name):
            @app.middleware("http")
            async def record(request, call_next):
                response = await call_next(request)
                if request.url.path.startswith("/__control/health/"):
                    self.received.append((name, request.method, request.url.path,
                        "authorization" in request.headers, response.status_code))
                return response

        count(api, "api")
        count(self.gateway, "gateway")
        stack.enter_context(listen(api, address="0.0.0.0", port=8000))
        port = stack.enter_context(listen(self.gateway, address="0.0.0.0", port=8001))
        self.transport = HealthIngress(port, self.graph.public_ingresses[0].hostname)

    def bridge(self):
        from control_plane_kit_servers_cpk_server.managed_health import ManagedHealthBootstrap
        from control_plane_kit_servers_cpk_server.managed_health_placement import (
            DockerRuntimeCapabilityBinding, DockerRuntimeClientSelector,
        )
        policy = DockerUnixSocketClientConfig("/nonexistent/disposable.sock", 1)
        providers = DockerRuntimeClientSelector((), capability_policy=self.capabilities,
            capability_bindings=(DockerRuntimeCapabilityBinding(self.capabilities.capabilities[0], policy),),
            unit_of_work_factory=self.unit_of_work)
        observed, = self.health.native_reads
        return ManagedHealthBootstrap((self.documents["gateway"],), providers,
            native=SettledConnector(providers, observed),
            public_client=SignedGatewayHealthClient(clock=clock, public_resolver=self.transport,
                transport=self.transport)).build(self)

    async def invocation_case(self, *, stage):
        owner, command = await super().invocation_case(stage=stage)
        bridge = self.bridge()
        self.health.observe_signed = bridge.observe_signed
        self.health.select = bridge.select
        self.health.qualify_selected = bridge.qualify_selected
        return owner, command
