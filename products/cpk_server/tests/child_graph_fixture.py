"""Public test inputs built by the maintained installation composer with synthetic coordinates."""
import json
from dataclasses import replace
from pathlib import Path

from control_plane_kit_core.products import ProductReference
from control_plane_kit_core.secret_selections import SecretVersionSelection, secret_selections_from_descriptor
from control_plane_kit_core.secrets import SecretReference
from control_plane_kit_core.topology import DEFAULT_GRAPH_CODEC, DeploymentGraph, compile_topology
from control_plane_kit_core.topology.secret_selection import carry_forward_secret_selections
import test_installation_management as installation_fixture


def _sample_topology(fixture, child):
    from control_plane_kit_core.products import ProductInstanceConfiguration, instantiate_product
    from control_plane_kit_servers_cpk_local_gateway.http_sample_configuration import (
        GatewayHttpSampleTrust, gateway_http_sample_declared_runtime_contract, gateway_http_sample_trust_artifact,
    )
    from control_plane_kit_servers_cpk_server.control_configuration import (
        CpkSourceVariant, cpk_http_sample_configuration_artifact, cpk_source_runtime_contract,
    )
    from scripts.http_sample_fixture import SampleAuthority

    product = child.cpk_product.product
    control = fixture.receiver(fixture.graph(child).node(child.cpk_node_id))
    samples = SampleAuthority(control, product.runtime_contract, all_checks=True)
    wrapper, = product.runtime_contract.configuration_artifacts
    contract = cpk_source_runtime_contract(CpkSourceVariant.DOCKER_CLOUDFLARE, wrapper,
        sample_artifact=cpk_http_sample_configuration_artifact(control, samples.configuration))
    child = replace(child, cpk_product=fixture.codec.encode_document(replace(product, runtime_contract=contract)))
    topology = fixture.api.compose_docker_cpk_installation(child)

    gateway = replace(fixture.gateway.product, runtime_contract=gateway_http_sample_declared_runtime_contract())
    artifact = gateway_http_sample_trust_artifact(GatewayHttpSampleTrust(
        fixture.gateway_control.target, "fixture-gateway-sample", (fixture.keys["transit"],)))
    blocks = []
    for block in topology.root.children:
        if getattr(block, "block_id", None) == fixture.gateway_id:
            artifacts = block.implementation.configuration.configuration_artifacts
            block = instantiate_product(gateway, block.block_id, ProductInstanceConfiguration(
                public_environment=gateway.runtime_contract.public_environment,
                configuration_artifacts=(*artifacts, artifact)))
        blocks.append(block)
    return replace(topology, root=replace(topology.root, children=tuple(blocks)))


def synthetic_child(transform_versions=tuple, *, cpk_http_samples=False):
    fixture = installation_fixture.InstallationManagementTests("test_complete_graph_routes_exact_actual_receivers_and_preserves_documents")
    fixture.setUp()
    try:
        child = fixture.installation(website=fixture.managed_website(), workspace_grants=(),
            control_auth=fixture.api.MultiPrincipalControlAuth(SecretReference("secret://fixture/principals")),
            workspace_authority=fixture.api.SuppliedChildWorkspaceAuthority(SecretReference("secret://fixture/policy")))
        topology = _sample_topology(fixture, child) if cpk_http_samples else fixture.api.compose_docker_cpk_installation(child)
        graph = compile_topology(topology)
        docs = {ProductReference.from_document(block.implementation.document): block.implementation.document
                for block in topology.root.children if hasattr(block, "implementation")}
        identities = {(use.reference.reference_id, use.intent.value): (use.reference, use.intent)
                      for node in graph.nodes.values() for use in node.secret_selections}
        uses = sorted(identities)
        versions = tuple(SecretVersionSelection(*identities[key], "fixture-version-" + str(i))
                         for i, key in enumerate(uses))
        choices = {node: secret_selections_from_descriptor(entries)
                   for node, entries in fixture.api.installation_secret_version_choices(
                       child, transform_versions(versions)).items()}
        desired = carry_forward_secret_selections(DeploymentGraph(graph.name), graph, choices,
            product_documents=tuple(docs.values()))
        return child.workspace_id, desired, docs, uses
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    # Only ordinary input documents cross into the selected authoring test image.
    workspace, graph, docs, _ = synthetic_child()
    bundle = {"workspace": workspace, "graph": DEFAULT_GRAPH_CODEC.encode(graph),
              "products": [json.loads(doc.content) for doc in docs.values()]}
    Path("/tmp/cpk-synthetic-child.json").write_text(json.dumps(bundle), encoding="utf-8")
