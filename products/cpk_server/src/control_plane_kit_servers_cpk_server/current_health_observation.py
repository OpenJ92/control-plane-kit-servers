"""Compose a standalone Current observation with the existing protected gateway transport."""
from dataclasses import dataclass

from control_plane_kit_core.node_control import NodeControlGraphReference, NodeControlGraphReferenceRole
from control_plane_kit_core.planning import PlanGraphSide
from control_plane_kit_core.runtime_management import GatewayTransitProtocol
from control_plane_kit_interpreters.invocations import control_errors, invoke_async
from control_plane_kit_interpreters.probes.health_signing import (
    Ed25519HealthCredentialPairSigner, HealthCredentialSigningError, HealthSigningContext, HealthSigningKey,
)
from control_plane_kit_interpreters.probes.health_transport import (
    GatewayHealthTransportCode, SelectedManagementGateway, SignedGatewayHealthClient,
)
from control_plane_kit_operations.current_health_observations import CurrentHealthObservationTransportError
from control_plane_kit_operations.health_receiver_trust import HealthReceiverSelection
from control_plane_kit_servers_cpk_local_gateway.health_relay_configuration import (
    ARTIFACT_ID as TARGETS_ARTIFACT_ID, CONFIGURATION_PATH as TARGETS_PATH,
)
from .health_receiver_adapters import select_gateway_health_route_binding


def _destination(proposal):
    """Select the relay's configured target ID, which can differ from the node ID."""
    node, product = proposal.gateway_node, proposal.gateway_product
    pin = proposal.request.authority_context
    if (proposal.configured.target != proposal.request.target
            or proposal.configured.declaration.identity() != proposal.request.declaration_identity
            or proposal.gateway_configured.target != proposal.transit_grant.gateway_target
            or node.node_id != proposal.gateway_configured.target.node_id.value
            or node.runtime_id != proposal.request.target.runtime_id.value
            or proposal.ingress.target.node_id != node.node_id
            or proposal.ingress.target.provider_socket != proposal.gateway_transit_provider_socket_name):
        raise ValueError("Current receiver and relay disagree")
    artifacts = tuple(artifact for artifact in node.configuration_artifacts
                      if artifact.artifact_id == TARGETS_ARTIFACT_ID and artifact.target_path == TARGETS_PATH)
    if len(artifacts) != 1:
        raise ValueError("gateway targets are unavailable")
    selection = HealthReceiverSelection(proposal.request.target.workspace_id.value, pin.authored_graph_id,
        pin.realized_projection_id, PlanGraphSide.BASE_GRAPH, node.node_id, node.runtime_id,
        proposal.gateway_transit_provider_socket_name, product.reference, product.descriptor_document, artifacts[0])
    binding = select_gateway_health_route_binding(targets=selection, configured=proposal.configured,
        gateway_configured=proposal.gateway_configured)
    return SelectedManagementGateway(proposal.ingress,
        NodeControlGraphReference(NodeControlGraphReferenceRole.NODE, node.node_id),
        proposal.gateway_transit_provider_socket_name, proposal.request.target.runtime_id, binding.target_id,
        GatewayTransitProtocol.RECEIVER_HEALTH_READ_V2)


_TRANSPORT_FAILURES = {
    GatewayHealthTransportCode.INVALID_CONTEXT: "signing-unavailable",
    GatewayHealthTransportCode.DESTINATION_REJECTED: "gateway-unavailable",
    GatewayHealthTransportCode.GATEWAY_REJECTED: "gateway-unavailable",
    GatewayHealthTransportCode.TIMED_OUT: "deadline-expired",
    GatewayHealthTransportCode.TRANSPORT_FAILED: "transport-failed",
    GatewayHealthTransportCode.MALFORMED_RESPONSE: "malformed-response",
    GatewayHealthTransportCode.OVERSIZED_RESPONSE: "malformed-response",
}


@dataclass(frozen=True, slots=True, repr=False)
class CurrentHealthObservationDispatcher:
    signer: Ed25519HealthCredentialPairSigner
    client: SignedGatewayHealthClient

    async def dispatch(self, proposal, *, invocations):
        controls = control_errors(invocations, required=True)
        try:
            destination = _destination(proposal)
        except (TypeError, ValueError, KeyError, AttributeError):
            raise CurrentHealthObservationTransportError("gateway-unavailable") from None
        context = HealthSigningContext(proposal.request, proposal.observation_id,
            proposal.gateway_configured.target, proposal.configured.declaration,
            proposal.transit_grant.issuer, proposal.workload_grant.issuer)
        grants = dict(transit_grant=proposal.transit_grant, workload_grant=proposal.workload_grant)
        try:
            pair = self.signer.sign_observation(context, observation_id=proposal.observation_id,
                actor_subject=proposal.actor_subject,
                transit_key=HealthSigningKey(proposal.transit_authority.public_key,
                                             proposal.transit_authority.resolution_grant),
                workload_key=HealthSigningKey(proposal.workload_authority.public_key,
                                              proposal.workload_authority.resolution_grant),
                invocations=invocations, **grants)
        except controls:
            raise
        except HealthCredentialSigningError:
            raise CurrentHealthObservationTransportError("signing-unavailable") from None
        observed = await invoke_async(invocations, "signed-health-transport",
            lambda: self.client.dispatch(context, pair, destination, **grants))
        if observed.code is GatewayHealthTransportCode.RECEIVED:
            return observed.result
        raise CurrentHealthObservationTransportError(_TRANSPORT_FAILURES[observed.code])
