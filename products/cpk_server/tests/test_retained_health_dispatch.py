"""Worker selection for a retained CPK image on the synthetic managed child."""
from dataclasses import replace
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock

import control_plane_kit_core as core
from control_plane_kit_core.planning import ReconcileNode, WaitForHealthy
from control_plane_kit_core.products import ProductDescriptorCodec, ProductReference
from control_plane_kit_core.topology import validate_graph
from control_plane_kit_core.types import RuntimeKind
from control_plane_kit_operations.graph_authoring import product_reference_in_node
from control_plane_kit_operations.http_sample_execution import HttpSampleExecutionSupport
from control_plane_kit_operations.products import InlineDescriptorSource, RegisteredProduct
from control_plane_kit_operations.runtime_adapter_registration import RuntimeAdapterRegistration
from control_plane_kit_operations.runtime_authorities import LocalDockerSocketAuthority, RegisteredRuntimeAuthority
from control_plane_kit_operations.runtime_management_targets import is_native_connection_operation
from child_graph_fixture import synthetic_child


class RetainedHealthDispatchTests(TestCase):
    def test_selector_accepts_only_exact_declared_check_plan_with_installed_sample(self):
        self._verify_replacement(configuration_change=False)

    def test_configuration_replacement_uses_only_supported_declared_checks(self):
        self._verify_replacement(configuration_change=True)

    def _verify_replacement(self, *, configuration_change):
        from control_plane_kit_core.configuration import ConfigurationArtifact, ConfigurationMediaType
        from control_plane_kit_core.environment import PublicStaticEnvironmentBinding
        # Earlier import-isolation tests reload the server modules. Compose the
        # worker with the classes in use when this test actually runs.
        from control_plane_kit_interpreters.docker.runtime import DockerRuntimeInterpreter
        from control_plane_kit_interpreters.docker.sdk import DockerSdkClient
        from control_plane_kit_servers_cpk_server.http_sample_composition import (
            compose_http_sample_runtime, gateway_http_sample_binding,
        )
        from control_plane_kit_servers_cpk_server.managed_health import ManagedHealthBootstrap
        from control_plane_kit_servers_cpk_server.managed_health_placement import (
            DockerRuntimeClientBinding, DockerRuntimeClientSelector,
        )
        from control_plane_kit_servers_cpk_server.managed_native_connection import DockerManagedNativeConnection
        from control_plane_kit_servers_cpk_server.managed_verification_composition import native_verification_executors

        workspace, current, documents, _ = synthetic_child(cpk_http_samples=True)
        runtime, = current.runtimes.values()
        gateway = documents[product_reference_in_node(current.node(runtime.management.gateway_node_id))]
        ingress, = (item for item in current.public_ingresses if item.ingress_id == runtime.management.management_ingress_id)
        connector = documents[product_reference_in_node(current.node(ingress.connector_node_id))]
        cpk, = (node for node in current.nodes.values() if node.node_id.endswith("-cpk"))
        product = documents[product_reference_in_node(cpk)].product
        if configuration_change:
            settings = ConfigurationArtifact("settings", "/etc/cpk/settings.json", ConfigurationMediaType.JSON, "{}")
            desired = current.update_node(replace(cpk,
                configuration_artifacts=(*cpk.configuration_artifacts, settings),
                public_environment=(*cpk.public_environment, PublicStaticEnvironmentBinding("SETTINGS_FILE", settings.target_path))))
            compiler = getattr(core, "compile_retained_configuration_declared_checks_activity_plan", None)
        else:
            successor = ProductDescriptorCodec().encode_document(replace(product,
                identity=replace(product.identity, contract_revision=product.identity.contract_revision + 1),
                image=replace(product.image, digest="sha256:" + "e" * 64)))
            documents[ProductReference.from_document(successor)] = successor
            desired = current.update_node(replace(cpk, metadata={**cpk.metadata,
                "product_identity": successor.product.identity.key, "product_descriptor_digest": successor.content_digest,
                "oci_image": successor.product.image.execution_reference}))
            compiler = core.compile_retained_image_declared_checks_activity_plan
        pair = validate_graph(current), validate_graph(desired)
        plan = (compiler or core.compile_graph_activity_plan)(*pair)
        resolver = Mock()
        provider = Mock()
        sdk = DockerSdkClient(client=provider, connect_on_init=False)
        clients = DockerRuntimeClientSelector((DockerRuntimeClientBinding(workspace, runtime.runtime_id, runtime.authority_ref, sdk),))
        samples = HttpSampleExecutionSupport(gateway_http_sample_binding(gateway), "control")
        adapter = compose_http_sample_runtime(DockerRuntimeInterpreter(client=sdk), support=samples,
            resolver=resolver, public_resolver=None, clock=lambda: 0)
        registration = RuntimeAdapterRegistration(adapter, invocation_profile="cpk.semantic-invocations.v1",
            ordinary_verification_invocations=True, http_sample_support=samples)
        if compiler is None or (configuration_change and not hasattr(core, "match_retained_replacement_checks")):
            # The default distribution predates the configuration-update profile.
            self.assertEqual(native_verification_executors(registration, plan, pair), {})
            self.assertEqual(provider.mock_calls, [])
            self.assertEqual(resolver.mock_calls, [])
            return
        self.assertTrue(plan.ready_for_execution)
        self.assertEqual(len(current.nodes), 8)
        self.assertEqual(len(plan.activities), 6)
        self.assertCountEqual([type(a.operation) for a in plan.activities], [
            core.ObserveManagementBootstrap, core.ObserveManagementBootstrap, core.ObserveManagementBootstrap,
            ReconcileNode, core.ObserveNodeHealth, WaitForHealthy])

        self.assertEqual(native_verification_executors(registration, plan, pair),
            {"http_sample_executor": adapter.http_sample_executor})
        native = DockerManagedNativeConnection(clients, connector, lambda: datetime.now(timezone.utc),
            http_sample_registration=registration)
        bridge = replace(ManagedHealthBootstrap((gateway,), clients, native=native).build(resolver),
            http_sample_registration=registration)
        inputs = dict(plan=plan, current=current, desired=desired, registered_products=tuple(
            RegisteredProduct.from_document(workspace_id=workspace, descriptor_document=doc, source=InlineDescriptorSource(),
                imported_by="operator", imported_at="2026-11-28T00:00:00Z") for doc in documents.values()),
            runtime_authorities=(RegisteredRuntimeAuthority("registration", workspace, runtime.authority_ref, RuntimeKind.DOCKER,
                LocalDockerSocketAuthority(), "operator", "2026-11-28T00:00:00Z"),))
        self.assertEqual(native.qualify(**inputs), tuple(a.activity_id for a in plan.activities
            if is_native_connection_operation(a.operation)))
        self.assertEqual(bridge.select(**inputs), tuple(a.activity_id for a in plan.activities
            if isinstance(a.operation, (core.ObserveManagementBootstrap, core.ObserveNodeHealth))))
        self.assertIsNone(replace(bridge, http_sample_registration=None).select(**inputs))
        self.assertIsNone(bridge.select(**{**inputs, "runtime_authorities": ()}))
        self.assertIsNone(bridge.select(**{**inputs, "plan": replace(plan, activities=plan.activities[:-1])}))
        self.assertEqual(resolver.mock_calls, [])
        self.assertEqual(provider.mock_calls, [])
