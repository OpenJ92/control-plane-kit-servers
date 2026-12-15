"""Runnable FastAPI process for the cpk-server image."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time
from typing import Callable, Mapping, TYPE_CHECKING
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.routing import Route

import psycopg
import uvicorn
from control_plane_kit_core.identity import (
    AuthenticatedPrincipal,
    CredentialVerifier,
    PrincipalAuthorizer,
    PrincipalKind,
    WorkspaceGrant,
)
from control_plane_kit_core.operations.execution import EffectResultKind
from control_plane_kit_core.operations.lifecycle import FailureCategory
from control_plane_kit_core.policies import PolicyScope
from control_plane_kit_core.probe_intents import (
    EndpointContext,
    LiteralEndpointMaterial,
)
from control_plane_kit_core.secrets import SecretReference, SecretResolutionError
from control_plane_kit_core.types import RuntimeKind
from control_plane_kit_operations import (
    ActivityExecutionDispatcher,
    ActivityExecutionOutcome,
    ActivityExecutionAdapter,
    ActivityPlanningCommandService,
    ActivityRealizationContext,
    ApprovalCommandService,
    BoundedEvidence,
    CloudflareOwnedIngressResource,
    CloudflareZoneIngressAuthority,
    CpkServerOperationsApplication,
    CurrentGraphAdvancementCommandService,
    DesiredGraphCommandService,
    DelegationSigningKeyRegistrationService,
    ExecutionAdmissionCommandService,
    ExecutionCoordinator,
    EffectAttemptFoldService,
    EffectAttemptReconciliationService,
    EffectAttemptStartService,
    FailureEvidence,
    GatewayProbeAttemptStatus,
    GatewayProbeCommandService,
    GatewayProbeDispatch,
    GatewayProbeDispatchError,
    GatewayProbeDispatchResult,
    ImagePullAuthorityRegistrationService,
    IngressAuthorityProviderKind,
    IngressAuthorityRegistrationService,
    IngressRealizationAdapter,
    OperationCommandService,
    ProductRegistrationService,
    RuntimeAuthorityRegistrationService,
    RuntimeDispatcherBootstrapConfiguration,
    RuntimeDispatcherBootstrapError,
    RuntimeInterpreterDispatcher,
    RunLifecycleCommandService,
    SecretProviderRegistrationService,
    SecretUseAuthorizationService,
    WorkspaceCommandService,
    cpk_server_services,
)
from control_plane_kit_operations.postgres import PostgresUnitOfWork, install_schema

from control_plane_kit_operations.desired_topology_drafts import DesiredTopologyDraftCommandService

from .control_configuration import (
    CpkControlConfigurationError,
    cpk_control_configuration_artifact, read_cpk_control_configuration, read_cpk_http_sample_binding,
    cpk_http_sample_binding,
)
from .http_host import install_operator_http_routes
from .mcp_adapter import StandardMcpAdapter
from .installation import CHILD_MCP_API_HOSTNAME_ENV, valid_child_mcp_api_hostname
from .request_body import MCP_ENVELOPE_MAX_BYTES, RequestBodyTooLarge, collect_request_body
from control_plane_kit_operations.health_receiver_trust import HealthReceiverDecoders
from .operations_application import (
    OperationsApplicationFactory, OperationsEffectPorts, OperationsIdFactories,
    WorkspaceAuthorityConfiguration,
)
from .managed_health import ManagedHealthBootstrap
from control_plane_kit_core.receiver_configuration import ReceiverNodeControlConfiguration
from control_plane_kit_server_sdk.fastapi import install_cpk_wrapper
from control_plane_kit_server_sdk.wrapper import WrapperSetupError
from .boundary import (
    CpkServerApplicationBoundary,
    CpkServerHttpProcessBoundary,
    CpkServerMcpProcessBoundary,
)
from .authentication import (
    ConfiguredPrincipalAuthorizer,
    StaticDevelopmentCredentialVerifier,
    StaticDevelopmentMultiCredentialVerifier,
    StaticDevelopmentPrincipalCredential,
    static_development_principal,
    _static_operator_identity,
)
from .composition import (
    CpkServerCompositionError,
    CpkServerProcessConfiguration,
    create_cpk_server_composition,
)


_DEFAULT_PUBLIC_DNS_RESOLVER_ENDPOINT = "https://1.1.1.1/dns-query"
_MANAGED_HEALTH_INVALID = "managed health process configuration is invalid"

if TYPE_CHECKING:
    from .managed_health_configuration import ManagedHealthProcessConfiguration


from .provider_policy_configuration import ProviderPolicyAuthorityConfiguration


class BootstrapConfigurationError(ValueError):
    """Raised when required process bootstrap configuration is missing."""


@dataclass(frozen=True, slots=True)
class IngressInterpreterBootstrapConfiguration:
    """Closed process-local ingress interpreter availability."""

    provider_kinds: tuple[IngressAuthorityProviderKind, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.provider_kinds, tuple):
            raise BootstrapConfigurationError(
                "ingress interpreter provider kinds must be a tuple"
            )
        if len(set(self.provider_kinds)) != len(self.provider_kinds):
            raise BootstrapConfigurationError(
                "ingress interpreter providers must be unique"
            )
        if not all(
            isinstance(kind, IngressAuthorityProviderKind)
            for kind in self.provider_kinds
        ):
            raise BootstrapConfigurationError(
                "ingress interpreter providers must be closed provider kinds"
            )

    @property
    def enabled(self) -> bool:
        return bool(self.provider_kinds)

    @classmethod
    def from_process_value(
        cls,
        value: str,
    ) -> "IngressInterpreterBootstrapConfiguration":
        if value == "none":
            return cls(())
        parts = tuple(part.strip() for part in value.split(",") if part.strip())
        if not parts:
            raise BootstrapConfigurationError(
                "CPK_INGRESS_INTERPRETERS must be one of: none, cloudflare"
            )
        providers: list[IngressAuthorityProviderKind] = []
        for part in parts:
            try:
                providers.append(IngressAuthorityProviderKind(part))
            except ValueError as error:
                raise BootstrapConfigurationError(
                    "ingress interpreter bootstrap includes an unknown provider kind"
                ) from error
        return cls(tuple(providers))

    def __str__(self) -> str:
        if not self.provider_kinds:
            return "none"
        return ",".join(kind.value for kind in self.provider_kinds)


@dataclass(frozen=True, slots=True)
class CpkServerBootstrapConfiguration:
    mode: str
    control_auth_verifier: str
    control_auth_static_credential: bytes | None = field(
        repr=False,
        compare=False,
        hash=False,
    )
    port: int
    runtime_dispatcher: RuntimeDispatcherBootstrapConfiguration
    ingress_interpreters: IngressInterpreterBootstrapConfiguration
    product_material_resolver: str
    product_secret_values_json: str | None = field(repr=False)
    material_provider_routes_json: str | None = field(repr=False)
    material_provider_bootstrap_files_json: str | None = field(repr=False)
    store_endpoints: Mapping[str, str]
    public_dns_resolver_endpoint: str = field(repr=False)
    gateway_probe_signer: str = "none"
    gateway_probe_grant_lifetime_seconds: int = 60
    control_auth_static_workspace_grants: tuple[WorkspaceGrant, ...] = ()
    control_auth_static_principals: tuple[
        StaticDevelopmentPrincipalCredential, ...
    ] = field(default=(), repr=False, compare=False, hash=False)
    managed_health: ManagedHealthBootstrap | None = field(default=None, repr=False, compare=False)
    managed_health_process: ManagedHealthProcessConfiguration | None = field(
        default=None, repr=False, compare=False)
    workspace_authority: WorkspaceAuthorityConfiguration | None = None
    provider_policy_authority: ProviderPolicyAuthorityConfiguration | None = field(default=None, repr=False)
    mcp_profile: str = "standard"
    http_sample_support: object | None = field(default=None, repr=False, compare=False)
    managed_verification_support: object | None = field(default=None, repr=False, compare=False)
    child_mcp_api_hostname: str | None = None
    configured_owner_startup: bool = False

    def __post_init__(self) -> None:
        if self.configured_owner_startup:
            policy = self.workspace_authority.administration_policy if self.workspace_authority else None
            identities = tuple(entry.principal.identity for entry in self.control_auth_static_principals)
            if (policy is None or len(policy.administrators) != 1 or self.control_auth_verifier != "static-development"
                    or set(identities) != set(policy.known_identities) or len(set(identities)) != len(identities)
                    or any(entry.principal.workspace_grants for entry in self.control_auth_static_principals)):
                raise BootstrapConfigurationError("configured installation owner and verifier do not match")
        if self.child_mcp_api_hostname is not None and not valid_child_mcp_api_hostname(self.child_mcp_api_hostname):
            raise BootstrapConfigurationError("child MCP API hostname is invalid")

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> "CpkServerBootstrapConfiguration":
        values = dict(os.environ if environ is None else environ)
        profile = values.get("CPK_MCP_PROFILE", "standard")
        if profile not in ("standard", "grandparent-read-only-v1"):
            raise BootstrapConfigurationError("MCP exposure profile is invalid")
        config = replace(cls._from_environment_configuration(values), mcp_profile=profile,
            child_mcp_api_hostname=values.get(CHILD_MCP_API_HOSTNAME_ENV),
            configured_owner_startup=values.get("CPK_WORKSPACE_AUTHORITY") == "configured-owner-v1")
        key = "CPK_MANAGED_VERIFICATION_CONFIGURATION_FILE"
        if key not in values:
            return config
        try:
            # The receiving-only image deliberately retains its older owners.
            # Import the sender cohort only after explicit process opt-in.
            from .managed_verification_configuration import read_managed_verification_configuration
            support = read_managed_verification_configuration(values[key], config)
            return replace(config, http_sample_support=support.http_samples,
                managed_verification_support=support)
        except (OSError, ValueError, TypeError, AttributeError, KeyError,
                OverflowError, RecursionError, ImportError):
            failure = BootstrapConfigurationError("managed verification process configuration is invalid")
        raise failure

    @classmethod
    def _from_environment_configuration(
        cls,
        environ: Mapping[str, str] | None = None,
    ) -> "CpkServerBootstrapConfiguration":
        values = dict(os.environ if environ is None else environ)
        provider_authority = None
        provider_mode = values.get("CPK_PROVIDER_POLICY_AUTHORITY", "disabled")
        provider_path = "CPK_PROVIDER_POLICY_AUTHORITY_CONFIGURATION_FILE"
        if provider_mode != "disabled" or provider_path in values:
            try:
                if provider_mode != "secrets-v1" or provider_path not in values:
                    raise ValueError
                from .provider_policy_configuration import read_provider_policy_authority_configuration
                provider_authority = read_provider_policy_authority_configuration(values[provider_path])
            except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
                provider_failure = BootstrapConfigurationError("provider-policy authority process configuration is invalid")
            else:
                provider_failure = None
            if provider_failure is not None:
                raise provider_failure
        authority = None
        authority_mode = values.get("CPK_WORKSPACE_AUTHORITY", "disabled")
        authority_path = "CPK_WORKSPACE_AUTHORITY_CONFIGURATION_FILE"
        if authority_mode != "disabled" or authority_path in values:
            try:
                if authority_mode not in ("dynamic-v1", "configured-owner-v1") or authority_path not in values:
                    raise ValueError
                from .workspace_authority_configuration import read_workspace_authority_configuration
                authority = read_workspace_authority_configuration(values[authority_path])
            except (ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
                authority_failure = BootstrapConfigurationError("workspace authority process configuration is invalid")
            else:
                authority_failure = None
            if authority_failure is not None:
                raise authority_failure
        mode = values.get("CPK_MANAGED_HEALTH", "disabled")
        path_key = "CPK_MANAGED_HEALTH_CONFIGURATION_FILE"
        if mode == "disabled" and path_key not in values:
            return cls._from_environment(values, workspace_authority=authority,
                provider_policy_authority=provider_authority)
        try:
            if mode not in {"docker-unix-v1", "docker-unix-v2"} or path_key not in values:
                raise ValueError
            from .managed_health_configuration import read_managed_health_process_configuration

            process = read_managed_health_process_configuration(values[path_key])
            if (process.provider_clients is None) != (mode == "docker-unix-v2"):
                raise ValueError
            config = replace(cls._from_environment(values, workspace_authority=authority,
                provider_policy_authority=provider_authority), managed_health_process=process)
            _validate_managed_health_process(config)
            return config
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError,
                RecursionError, ModuleNotFoundError):
            failure = BootstrapConfigurationError(_MANAGED_HEALTH_INVALID)
        raise failure

    @classmethod
    def _from_environment(
        cls,
        environ: Mapping[str, str],
        *,
        workspace_authority: WorkspaceAuthorityConfiguration | None = None,
        provider_policy_authority: ProviderPolicyAuthorityConfiguration | None = None,
    ) -> "CpkServerBootstrapConfiguration":
        if workspace_authority is not None:
            try:
                if type(workspace_authority) is not WorkspaceAuthorityConfiguration:
                    raise ValueError
                workspace_authority.__post_init__()
            except (ValueError, TypeError, AttributeError):
                authority_failure = BootstrapConfigurationError("workspace authority process configuration is invalid")
            else:
                authority_failure = None
            if authority_failure is not None:
                raise authority_failure
        values = dict(os.environ if environ is None else environ)
        if (provider_policy_authority is not None and workspace_authority is not None
                and provider_policy_authority.administration_policy.installation_id
                != workspace_authority.administration_policy.installation_id):
            raise BootstrapConfigurationError("provider-policy installation does not match workspace authority")
        mode = _required(values, "CPK_SERVER_MODE")
        control_auth_verifier = values.get("CPK_CONTROL_AUTH_VERIFIER", "none")
        control_auth_static_credential_text = values.get(
            "CPK_CONTROL_AUTH_STATIC_CREDENTIAL"
        )
        control_auth_static_workspace_grants_text = values.get(
            "CPK_CONTROL_AUTH_STATIC_WORKSPACE_GRANTS_JSON"
        )
        control_auth_static_principals_text = values.get(
            "CPK_CONTROL_AUTH_STATIC_PRINCIPALS_JSON"
        )
        port_text = _required(values, "CPK_PORT")
        try:
            runtime_dispatcher = RuntimeDispatcherBootstrapConfiguration.from_process_value(
                _required(values, "CPK_RUNTIME_INTERPRETERS")
            )
        except RuntimeDispatcherBootstrapError as error:
            raise BootstrapConfigurationError(str(error)) from error
        ingress_interpreters = IngressInterpreterBootstrapConfiguration.from_process_value(
            values.get("CPK_INGRESS_INTERPRETERS", "none")
        )
        product_material_resolver = values.get(
            "CPK_PRODUCT_MATERIAL_RESOLVER",
            "none",
        )
        product_secret_values_json = values.get("CPK_PRODUCT_SECRET_VALUES_JSON")
        material_provider_routes_json = values.get(
            "CPK_MATERIAL_PROVIDER_ROUTES_JSON"
        )
        material_provider_bootstrap_files_json = values.get(
            "CPK_MATERIAL_PROVIDER_BOOTSTRAP_FILES_JSON"
        )
        public_dns_resolver_endpoint = _bounded_ascii(
            values.get(
                "CPK_PUBLIC_DNS_RESOLVER_ENDPOINT",
                _DEFAULT_PUBLIC_DNS_RESOLVER_ENDPOINT,
            ),
            "CPK_PUBLIC_DNS_RESOLVER_ENDPOINT",
            maximum=2_048,
        )
        gateway_probe_signer = values.get("CPK_GATEWAY_PROBE_SIGNER", "none")
        gateway_probe_grant_lifetime_text = values.get(
            "CPK_GATEWAY_PROBE_GRANT_LIFETIME_SECONDS",
            "60",
        )
        store_endpoints = {
            name: _required(values, name)
            for name in (
                "CPK_WORKPLACE_DATABASE_URL",
                "CPK_ACTIVITY_HISTORY_DATABASE_URL",
                "CPK_OBSERVER_STATE_DATABASE_URL",
                "CPK_GRAPH_TOPOLOGY_DATABASE_URL",
            )
        }
        if mode != "execution-capable":
            raise BootstrapConfigurationError("CPK_SERVER_MODE must be execution-capable")
        if control_auth_verifier not in {"none", "static-development"}:
            raise BootstrapConfigurationError(
                "CPK_CONTROL_AUTH_VERIFIER must be one of: none, static-development"
            )
        control_auth_static_credential = None
        control_auth_static_workspace_grants: tuple[WorkspaceGrant, ...] = ()
        control_auth_static_principals: tuple[
            StaticDevelopmentPrincipalCredential, ...
        ] = ()
        if control_auth_verifier == "static-development":
            if control_auth_static_principals_text is not None:
                if (
                    control_auth_static_credential_text is not None
                    or control_auth_static_workspace_grants_text is not None
                ):
                    raise BootstrapConfigurationError(
                        "CPK_CONTROL_AUTH_STATIC_PRINCIPALS_JSON must not be mixed "
                        "with single static credential configuration"
                    )
                control_auth_static_principals = _static_principals(
                    control_auth_static_principals_text,
                    allow_empty_grants=workspace_authority is not None or provider_policy_authority is not None,
                )
            elif not control_auth_static_credential_text:
                raise BootstrapConfigurationError(
                    "CPK_CONTROL_AUTH_VERIFIER=static-development requires "
                    "CPK_CONTROL_AUTH_STATIC_CREDENTIAL"
                )
            else:
                try:
                    control_auth_static_credential = (
                        control_auth_static_credential_text.encode("ascii")
                    )
                except UnicodeEncodeError as error:
                    raise BootstrapConfigurationError(
                        "CPK_CONTROL_AUTH_STATIC_CREDENTIAL must be bounded ASCII"
                    ) from error
                try:
                    StaticDevelopmentCredentialVerifier(control_auth_static_credential)
                except ValueError as error:
                    raise BootstrapConfigurationError(
                        "CPK_CONTROL_AUTH_STATIC_CREDENTIAL must be bounded and nonempty"
                    ) from error
                if not control_auth_static_workspace_grants_text:
                    raise BootstrapConfigurationError(
                        "CPK_CONTROL_AUTH_VERIFIER=static-development requires "
                        "CPK_CONTROL_AUTH_STATIC_WORKSPACE_GRANTS_JSON"
                    )
                control_auth_static_workspace_grants = _static_workspace_grants(
                    control_auth_static_workspace_grants_text,
                    allow_empty=workspace_authority is not None or provider_policy_authority is not None,
                )
        elif control_auth_static_credential_text is not None:
            raise BootstrapConfigurationError(
                "CPK_CONTROL_AUTH_STATIC_CREDENTIAL requires "
                "CPK_CONTROL_AUTH_VERIFIER=static-development"
            )
        elif control_auth_static_workspace_grants_text is not None:
            raise BootstrapConfigurationError(
                "CPK_CONTROL_AUTH_STATIC_WORKSPACE_GRANTS_JSON requires "
                "CPK_CONTROL_AUTH_VERIFIER=static-development"
            )
        elif control_auth_static_principals_text is not None:
            raise BootstrapConfigurationError(
                "CPK_CONTROL_AUTH_STATIC_PRINCIPALS_JSON requires "
                "CPK_CONTROL_AUTH_VERIFIER=static-development"
            )
        try:
            port = int(port_text)
        except ValueError as error:
            raise BootstrapConfigurationError("CPK_PORT must be an integer") from error
        if not 1 <= port <= 65535:
            raise BootstrapConfigurationError("CPK_PORT must be in TCP port range")
        if any(
            name in values
            for name in (
                "CPK_IMAGE_PULL_CREDENTIAL_RESOLVER",
                "DOCKER_CONFIG",
                "CPK_DOCKER_AUTH_CONFIG",
                "CPK_DOCKER_AUTH_CONFIG_JSON",
            )
        ):
            raise BootstrapConfigurationError(
                "legacy Docker credential bootstrap is unavailable"
            )
        if product_material_resolver not in {
            "none",
            "provider",
            "local-development",
        }:
            raise BootstrapConfigurationError(
                "CPK_PRODUCT_MATERIAL_RESOLVER must be one of: "
                "none, provider, local-development"
            )
        if gateway_probe_signer not in {"none", "ed25519"}:
            raise BootstrapConfigurationError(
                "CPK_GATEWAY_PROBE_SIGNER must be one of: none, ed25519"
            )
        if gateway_probe_signer == "ed25519":
            if product_material_resolver != "provider":
                raise BootstrapConfigurationError(
                    "CPK_GATEWAY_PROBE_SIGNER=ed25519 requires provider-backed "
                    "secret resolution"
                )
        try:
            gateway_probe_grant_lifetime_seconds = int(
                gateway_probe_grant_lifetime_text
            )
        except ValueError as error:
            raise BootstrapConfigurationError(
                "CPK_GATEWAY_PROBE_GRANT_LIFETIME_SECONDS must be an integer"
            ) from error
        if not 1 <= gateway_probe_grant_lifetime_seconds <= 300:
            raise BootstrapConfigurationError(
                "CPK_GATEWAY_PROBE_GRANT_LIFETIME_SECONDS must be from 1 through 300"
            )
        if (
            product_material_resolver == "local-development"
            and RuntimeKind.DOCKER not in runtime_dispatcher.runtime_kinds
            and IngressAuthorityProviderKind.CLOUDFLARE
            not in ingress_interpreters.provider_kinds
            and gateway_probe_signer == "none"
        ):
            raise BootstrapConfigurationError(
                "CPK_PRODUCT_MATERIAL_RESOLVER=local-development requires "
                "a Docker runtime interpreter, Cloudflare ingress interpreter, "
                "or gateway probe signer"
            )
        if product_material_resolver == "local-development":
            if product_secret_values_json is None or product_secret_values_json == "":
                raise BootstrapConfigurationError(
                    "CPK_PRODUCT_MATERIAL_RESOLVER=local-development requires "
                    "CPK_PRODUCT_SECRET_VALUES_JSON"
                )
            if (
                material_provider_routes_json is not None
                or material_provider_bootstrap_files_json is not None
            ):
                raise BootstrapConfigurationError(
                    "local-development secret resolution cannot use provider bootstrap"
                )
        elif product_secret_values_json is not None:
            raise BootstrapConfigurationError(
                "CPK_PRODUCT_SECRET_VALUES_JSON requires "
                "CPK_PRODUCT_MATERIAL_RESOLVER=local-development"
            )
        if product_material_resolver == "provider":
            if (
                not material_provider_routes_json
                or not material_provider_bootstrap_files_json
            ):
                raise BootstrapConfigurationError(
                    "provider-backed secret resolution requires endpoint and "
                    "credential-file registries"
                )
            _validated_bootstrap_mapping_json(material_provider_routes_json)
            _validated_bootstrap_mapping_json(
                material_provider_bootstrap_files_json
            )
        elif (
            material_provider_routes_json is not None
            or material_provider_bootstrap_files_json is not None
        ):
            raise BootstrapConfigurationError(
                "secret provider bootstrap requires "
                "CPK_PRODUCT_MATERIAL_RESOLVER=provider"
            )
        if (
            IngressAuthorityProviderKind.CLOUDFLARE
            in ingress_interpreters.provider_kinds
            and product_material_resolver != "provider"
        ):
            raise BootstrapConfigurationError(
                "CPK_INGRESS_INTERPRETERS=cloudflare requires provider-backed "
                "secret resolution"
            )
        return cls(
            mode=mode,
            workspace_authority=workspace_authority,
            provider_policy_authority=provider_policy_authority,
            control_auth_verifier=control_auth_verifier,
            control_auth_static_credential=control_auth_static_credential,
            control_auth_static_principals=control_auth_static_principals,
            port=port,
            runtime_dispatcher=runtime_dispatcher,
            ingress_interpreters=ingress_interpreters,
            product_material_resolver=product_material_resolver,
            product_secret_values_json=product_secret_values_json,
            material_provider_routes_json=material_provider_routes_json,
            material_provider_bootstrap_files_json=(
                material_provider_bootstrap_files_json
            ),
            store_endpoints=store_endpoints,
            public_dns_resolver_endpoint=public_dns_resolver_endpoint,
            gateway_probe_signer=gateway_probe_signer,
            gateway_probe_grant_lifetime_seconds=(
                gateway_probe_grant_lifetime_seconds
            ),
            control_auth_static_workspace_grants=(
                control_auth_static_workspace_grants
            ),
        )

    def process_configuration(self) -> CpkServerProcessConfiguration:
        return CpkServerProcessConfiguration.execution_capable(
            authentication_required=True
        )

    def operations_database_url(self) -> str:
        urls = set(self.store_endpoints.values())
        if len(urls) != 1:
            raise BootstrapConfigurationError(
                "current operations package requires all CPK_*_DATABASE_URL values "
                "to point at one instance database"
            )
        return next(iter(urls))


def create_app(
    config: CpkServerBootstrapConfiguration,
    credential_verifier: CredentialVerifier,
    *, control: ReceiverNodeControlConfiguration,
    clock: Callable[[], int] = lambda: int(time.time()),
    http_verification_binding: HttpVerificationSampleReceiverBinding | None = None,
    http_sample_clock: Callable[[], float] | None = None,
    principal_authorizer: PrincipalAuthorizer | None = None,
) -> FastAPI:
    """Create the hosted cpk-server FastAPI application."""

    _validate_managed_health_process(config)
    cpk_control_configuration_artifact(control)
    if http_verification_binding is not None:
        from control_plane_kit_core.http_verification_sample_installation import HttpVerificationSampleReceiverBinding
        valid = False
        try:
            if (type(http_verification_binding) is not HttpVerificationSampleReceiverBinding
                    or http_verification_binding != cpk_http_sample_binding(control, http_verification_binding.configuration)):
                raise ValueError
            valid = True
        except Exception:
            valid = False
        if not valid:
            raise CpkControlConfigurationError("CPK control configuration is invalid")
    composition = create_cpk_server_composition(config.process_configuration())

    @asynccontextmanager
    async def lifespan(_app):
        async with standard_mcp.lifespan():
            yield

    app = FastAPI(
        title="cpk-server",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.get("/health/live")
    async def live() -> JSONResponse:
        return _json_response(200, {"status": "live"})

    @app.get("/health/ready")
    async def ready() -> JSONResponse:
        return _json_response(
            200,
            {
                "status": "ready",
                "application": "configured",
                "stores": "configured",
                "runtime_interpreters": str(config.runtime_dispatcher),
                "ingress_interpreters": str(config.ingress_interpreters),
                "material_provider": {
                    "none": "disabled",
                    "provider": "configured",
                    "local-development": "development-fixture",
                }[config.product_material_resolver],
            },
        )

    @app.post("/mcp/legacy")
    async def mcp(request: Request) -> JSONResponse:
        try:
            body = await collect_request_body(request.stream(), MCP_ENVELOPE_MAX_BYTES)
        except RequestBodyTooLarge:
            return _json_response(
                413, {"error": {"status": 413, "message": "request body too large"}},
            )
        response = await mcp_boundary.handle_bytes_async(
            headers=request.headers,
            body=body,
        )
        return _json_response(response.status, response.body)

    async def http(request: Request) -> JSONResponse:
        response = await http_boundary.handle_stream_async(
            method=request.method,
            path=request.url.path,
            headers=request.headers,
            body=request.stream(),
            query_string=request.scope["query_string"],
        )
        return _json_response(response.status, response.body)

    install_operator_http_routes(app, composition.http_api, http)
    sample_options = ({} if http_verification_binding is None else
        {"http_verification_binding": http_verification_binding, "http_sample_clock": http_sample_clock})
    install_cpk_wrapper(app, configuration=control, clock=clock, **sample_options)
    # No application/listener escapes before both admitted routes and existing
    # Operations schema/services are ready. Callbacks never perform schema work.
    application = CpkServerApplicationBoundary(
        _operations_application(config, principal_authorizer=principal_authorizer),
        credential_verifier)
    http_boundary = CpkServerHttpProcessBoundary(composition, application)
    standard_mcp = StandardMcpAdapter(composition, application, profile=config.mcp_profile,
        child_api_hostname=config.child_mcp_api_hostname)
    restricted_routes = (frozenset(route.route_id for route in standard_mcp.routes.values())
                         if config.mcp_profile == "grandparent-read-only-v1" else None)
    mcp_boundary = CpkServerMcpProcessBoundary(composition, application, allowed_route_ids=restricted_routes)
    # A literal ASGI route lets the SDK own HTTP methods and the protocol. The
    # existing fallthrough retains strict unknown/slash handling outside it.
    app.router.routes.insert(0, Route("/mcp", endpoint=standard_mcp))
    app.state.http_boundary = http_boundary
    app.state.mcp_boundary = mcp_boundary
    app.state.standard_mcp = standard_mcp
    return app


def main() -> int:
    try:
        sample_configuration_present = "CPK_HTTP_VERIFICATION_SAMPLES_CONFIGURATION_FILE" in os.environ
        if sample_configuration_present:
            control = read_cpk_control_configuration()
            samples = read_cpk_http_sample_binding(control)
        config = CpkServerBootstrapConfiguration.from_environment()
        credential_verifier = _credential_verifier(config)
        if not sample_configuration_present:
            control = read_cpk_control_configuration()
            samples = None
        if config.port != 8080:
            raise BootstrapConfigurationError("CPK_PORT must be 8080")
        app = create_app(config, credential_verifier, control=control,
                         http_verification_binding=samples,
                         principal_authorizer=_configured_principal_authorizer(config))
    except (BootstrapConfigurationError, CpkServerCompositionError, CpkControlConfigurationError, WrapperSetupError) as error:
        print(f"cpk-server bootstrap error: {error}", flush=True)
        return 2
    print(f"cpk-server listening on 0.0.0.0:{config.port}", flush=True)
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=config.port,
        access_log=False,
    )
    return 0


def _credential_verifier(
    config: CpkServerBootstrapConfiguration,
) -> CredentialVerifier:
    if config.control_auth_verifier == "static-development":
        if config.control_auth_static_principals:
            return StaticDevelopmentMultiCredentialVerifier(
                config.control_auth_static_principals
            )
        assert config.control_auth_static_credential is not None
        return StaticDevelopmentCredentialVerifier(
            config.control_auth_static_credential,
            config.control_auth_static_workspace_grants,
        )
    raise BootstrapConfigurationError(
        "no credential verifier is configured for cpk-server"
    )


def _configured_principal_authorizer(config: CpkServerBootstrapConfiguration) -> ConfiguredPrincipalAuthorizer | None:
    """Project startup policies without retaining credentials or the config."""
    if config.workspace_authority is not None:
        # The shared factory supplies the current durable authorizer in dynamic mode.
        return None
    if config.control_auth_verifier != "static-development":
        raise BootstrapConfigurationError("no configured principal authority is available")
    if config.control_auth_static_principals:
        principals = tuple(item.principal for item in config.control_auth_static_principals)
    else:
        principals = (AuthenticatedPrincipal(_static_operator_identity(),
                                             config.control_auth_static_workspace_grants),)
    return ConfiguredPrincipalAuthorizer(principals)


def _validated_bootstrap_mapping_json(value: str) -> dict[str, str]:
    if not isinstance(value, str) or not 1 <= len(value.encode("utf-8")) <= 65_536:
        raise BootstrapConfigurationError(
            "secret provider bootstrap registry is malformed"
        )
    try:
        decoded = json.loads(value, object_pairs_hook=_unique_json_mapping)
    except (TypeError, ValueError):
        raise BootstrapConfigurationError(
            "secret provider bootstrap registry is malformed"
        ) from None
    if (
        not isinstance(decoded, dict)
        or not 1 <= len(decoded) <= 64
        or not all(
            isinstance(key, str)
            and isinstance(item, str)
            and key
            and item
            and len(key.encode("utf-8")) <= 2_048
            and len(item.encode("utf-8")) <= 4_096
            for key, item in decoded.items()
        )
    ):
        raise BootstrapConfigurationError(
            "secret provider bootstrap registry is malformed"
        )
    return decoded


def _unique_json_mapping(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values: dict[str, object] = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("duplicate key")
        values[key] = value
    return values


def _required(values: Mapping[str, str], name: str) -> str:
    value = values.get(name)
    if value is None or value == "":
        raise BootstrapConfigurationError(f"{name} is required")
    return value


def _bounded_ascii(value: str | None, name: str, *, maximum: int = 256) -> str:
    if value is None or not 1 <= len(value) <= maximum:
        raise BootstrapConfigurationError(f"{name} must be bounded ASCII")
    try:
        encoded = value.encode("ascii")
    except UnicodeEncodeError as error:
        raise BootstrapConfigurationError(f"{name} must be bounded ASCII") from error
    if any(byte < 0x21 or byte > 0x7E for byte in encoded):
        raise BootstrapConfigurationError(f"{name} must be bounded ASCII")
    return value


def _static_workspace_grants(value: str, *, allow_empty: bool = False) -> tuple[WorkspaceGrant, ...]:
    if not isinstance(value, str) or not 1 <= len(value) <= 65_536:
        raise BootstrapConfigurationError(
            "CPK_CONTROL_AUTH_STATIC_WORKSPACE_GRANTS_JSON must be bounded JSON"
        )
    try:
        value.encode("ascii")
        raw = json.loads(value)
    except (UnicodeEncodeError, json.JSONDecodeError) as error:
        raise BootstrapConfigurationError(
            "CPK_CONTROL_AUTH_STATIC_WORKSPACE_GRANTS_JSON must be bounded JSON"
        ) from error
    return _static_workspace_grants_from_mapping(raw, allow_empty=allow_empty)


def _static_workspace_grants_from_mapping(raw: object, *, allow_empty: bool = False) -> tuple[WorkspaceGrant, ...]:
    if not isinstance(raw, Mapping) or (not raw and not allow_empty) or len(raw) > 64:
        raise BootstrapConfigurationError(
            "static workspace grants must map exact workspace ids to scopes"
        )
    grants: list[WorkspaceGrant] = []
    for workspace_id, raw_scopes in raw.items():
        if workspace_id == "*":
            raise BootstrapConfigurationError(
                "wildcard workspace grants are forbidden"
            )
        workspace_id = _bounded_ascii(
            workspace_id if isinstance(workspace_id, str) else None,
            "static workspace grant id",
            maximum=128,
        )
        if (
            not isinstance(raw_scopes, list)
            or not raw_scopes
            or len(raw_scopes) > len(PolicyScope)
            or not all(isinstance(scope, str) for scope in raw_scopes)
            or len(set(raw_scopes)) != len(raw_scopes)
        ):
            raise BootstrapConfigurationError(
                "static workspace grant scopes must be unique closed scope names"
            )
        try:
            scopes = tuple(PolicyScope(scope) for scope in raw_scopes)
        except ValueError as error:
            raise BootstrapConfigurationError(
                "static workspace grant includes an unknown policy scope"
            ) from error
        grants.append(WorkspaceGrant(workspace_id, scopes))
    return tuple(sorted(grants, key=lambda grant: grant.workspace_id))


def _static_principals(
    value: str,
    *,
    allow_empty_grants: bool = False,
) -> tuple[StaticDevelopmentPrincipalCredential, ...]:
    if not isinstance(value, str) or not 1 <= len(value) <= 131_072:
        raise BootstrapConfigurationError(
            "CPK_CONTROL_AUTH_STATIC_PRINCIPALS_JSON must be bounded JSON"
        )
    try:
        value.encode("ascii")
        raw = json.loads(value)
    except (UnicodeEncodeError, json.JSONDecodeError) as error:
        raise BootstrapConfigurationError(
            "CPK_CONTROL_AUTH_STATIC_PRINCIPALS_JSON must be bounded JSON"
        ) from error
    if not isinstance(raw, list) or not raw or len(raw) > 16:
        raise BootstrapConfigurationError(
            "CPK_CONTROL_AUTH_STATIC_PRINCIPALS_JSON must list principals"
        )
    principals: list[StaticDevelopmentPrincipalCredential] = []
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise BootstrapConfigurationError("static principal must be an object")
        credential_text = _bounded_ascii(
            item.get("credential") if isinstance(item.get("credential"), str) else None,
            f"static principal {index} credential",
            maximum=4096,
        )
        subject_id = _bounded_ascii(
            item.get("subject_id") if isinstance(item.get("subject_id"), str) else None,
            f"static principal {index} subject_id",
            maximum=128,
        )
        try:
            kind = PrincipalKind(item.get("kind"))
        except ValueError as error:
            raise BootstrapConfigurationError(
                "static principal kind must be operator, service, or worker"
            ) from error
        grants = _static_workspace_grants_from_mapping(item.get("workspace_grants"), allow_empty=allow_empty_grants)
        try:
            principals.append(
                StaticDevelopmentPrincipalCredential(
                    credential_text.encode("ascii"),
                    static_development_principal(
                        subject_id=subject_id,
                        kind=kind,
                        workspace_grants=grants,
                    ),
                )
            )
        except ValueError as error:
            raise BootstrapConfigurationError(
                "static principal must contain valid credential and grants"
            ) from error
    credentials = tuple(principal.credential for principal in principals)
    if len(set(credentials)) != len(credentials):
        raise BootstrapConfigurationError(
            "static principal credentials must be unique"
        )
    return tuple(principals)


def _operations_application(
    config: CpkServerBootstrapConfiguration,
    *, principal_authorizer: PrincipalAuthorizer | None = None,
) -> CpkServerOperationsApplication:
    _validate_managed_health_process(config)
    authority = config.workspace_authority
    provider_authority = config.provider_policy_authority
    if provider_authority is not None:
        invalid = False
        try:
            if type(provider_authority) is not ProviderPolicyAuthorityConfiguration:
                raise ValueError
            provider_authority.__post_init__()
            if (authority is not None and authority.administration_policy.installation_id
                    != provider_authority.administration_policy.installation_id):
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            invalid = True
        if invalid:
            raise BootstrapConfigurationError("provider-policy authority configuration is invalid")
    if authority is not None:
        invalid = False
        try:
            if type(authority) is not WorkspaceAuthorityConfiguration or principal_authorizer is not None:
                raise ValueError
            authority.__post_init__()
        except (ValueError, TypeError, AttributeError):
            invalid = True
        if invalid:
            raise BootstrapConfigurationError("workspace authority configuration is invalid")
    database_url = config.operations_database_url()
    if config.configured_owner_startup is True:
        from .configured_owner import install_or_verify_owner
        try:
            install_or_verify_owner(database_url, authority.administration_policy, clock=_clock, id_factory=_id)
        except Exception:
            failure = BootstrapConfigurationError("configured installation owner is unavailable")
        else:
            failure = None
        if failure is not None:
            raise failure
    else:
        _install_operations_schema(database_url)

    def unit_of_work() -> PostgresUnitOfWork:
        return PostgresUnitOfWork(lambda: psycopg.connect(database_url))

    if authority is not None and config.configured_owner_startup is not True:
        from control_plane_kit_operations.workspace_permissions import (
            WorkspaceAdministrationContext, WorkspacePermissionReadService,
        )
        policy = authority.administration_policy
        unavailable = False
        try:
            WorkspacePermissionReadService(unit_of_work, administration_policy=policy).installation(
                WorkspaceAdministrationContext(policy.administrators[0], policy.installation_id))
        except Exception:
            unavailable = True
        if unavailable:
            raise BootstrapConfigurationError("workspace authority installation is unavailable")

    provider = _secret_provider_composition(config)
    process = config.managed_health_process
    effect_options = ({"unit_of_work_factory": unit_of_work}
        if process is not None and process.provider_clients is None else {})
    return OperationsApplicationFactory(unit_of_work, _operations_effect_ports(config, provider, **effect_options),
        OperationsIdFactories(_id, _lifecycle_id, _start_id, _fold_id, _coordinator_id),
        clock=_clock,
        principal_authorizer=principal_authorizer,
        workspace_authority=authority,
        provider_policy_authority=provider_authority,
        gateway_probe_factory=lambda uow, authorizer: _gateway_probe_service(
            config, uow, authorizer, provider))()


def _operations_effect_ports(config, provider, *, unit_of_work_factory=None):
    _validate_managed_health_process(config)
    dynamic = getattr(config, "workspace_authority", None) is not None
    sample_support = getattr(config, "http_sample_support", None)
    managed_support = getattr(config, "managed_verification_support", None)
    if managed_support is not None and getattr(managed_support, "http_samples", None) is not sample_support:
        raise BootstrapConfigurationError("managed verification composition is invalid")
    if sample_support is not None and (not dynamic or not config.runtime_dispatcher.enabled):
        raise BootstrapConfigurationError("HTTP sample execution composition is invalid")
    runtimes = None
    if config.runtime_dispatcher.enabled:
        if config.runtime_dispatcher.runtime_kinds != (RuntimeKind.DOCKER,):
            raise BootstrapConfigurationError("runtime effects require exactly one Docker provider")
        interpreter = _docker_runtime_interpreter(config, provider)
        if dynamic or provider.metadata_reader is not None:
            from control_plane_kit_operations.runtime_adapter_registration import RuntimeAdapterRegistration
            interpreter = RuntimeAdapterRegistration(interpreter,
                exact_version_execute=provider.metadata_reader is not None,
                exact_version_execute_with_authority=provider.metadata_reader is not None,
                invocation_profile="cpk.semantic-invocations.v1" if dynamic else None,
                ordinary_verification_invocations=dynamic,
                **({"http_sample_support": sample_support} if sample_support is not None else {}),
                **({"managed_verification_support": managed_support} if managed_support is not None else {}))
        runtimes = {RuntimeKind.DOCKER: interpreter}
    ingress = (_ingress_interpreters(config, provider) if config.ingress_interpreters.enabled else None)
    if dynamic and ingress is not None:
        from control_plane_kit_operations.ingress_realization import IngressProviderRegistration
        ingress = {kind: IngressProviderRegistration(adapter, "cpk.ingress-invocations.v1")
            for kind, adapter in ingress.items()}
    health = None
    current_health_dispatcher = None
    decoders = HealthReceiverDecoders(())
    bootstrap = config.managed_health
    process = getattr(config, "managed_health_process", None)
    if process is not None:
        from .managed_native_connection import DockerManagedNativeConnection
        selector = process.provider_clients
        if selector is None:
            from .managed_health_placement import DockerRuntimeClientSelector
            if not callable(unit_of_work_factory):
                raise BootstrapConfigurationError("managed health composition is invalid")
            selector = DockerRuntimeClientSelector((), capability_policy=config.workspace_authority.capability_policy,
                capability_bindings=process.capability_bindings, unit_of_work_factory=unit_of_work_factory)
        bootstrap = ManagedHealthBootstrap(
            gateway_documents=process.gateway_documents,
            provider_clients=selector,
            endpoints=None,
            native=DockerManagedNativeConnection(selector,
                process.native_product_document, clock=lambda: datetime.now(timezone.utc)),
        )
    if bootstrap is not None:
        if type(bootstrap) is not ManagedHealthBootstrap:
            raise BootstrapConfigurationError("managed health composition is invalid")
        if dynamic:
            from .managed_health_placement import DockerRuntimeClientSelector
            selector = bootstrap.provider_clients
            try:
                if (type(selector) is not DockerRuntimeClientSelector
                        or selector.capability_policy is None
                        or selector.capability_policy != config.workspace_authority.capability_policy):
                    raise ValueError
                selector.__post_init__()
            except (ValueError, TypeError, AttributeError):
                raise BootstrapConfigurationError("managed health composition is invalid") from None
        health = bootstrap.build(provider.authorized_resolver)
        if sample_support is not None:
            registration = runtimes[RuntimeKind.DOCKER]
            native = health.native
            if native is not None:
                from .managed_native_connection import DockerManagedNativeConnection
                if type(native) is not DockerManagedNativeConnection:
                    raise BootstrapConfigurationError("HTTP sample execution composition is invalid")
                native = replace(native, http_sample_registration=registration)
            health = replace(health, native=native, http_sample_registration=registration)
        decoders = health.decoders
        if dynamic:
            from control_plane_kit_operations.coordinator import ManagedHealthAdapterRegistration
            from .current_health_observation import CurrentHealthObservationDispatcher
            current_health_dispatcher = CurrentHealthObservationDispatcher(health.reader.signer, health.reader.client)
            health = ManagedHealthAdapterRegistration(health, "cpk.semantic-invocations.v1")
    observer = _runtime_observer(config, secret_provider=provider)
    if dynamic and config.runtime_dispatcher.enabled:
        from control_plane_kit_operations.runtime_adapter_registration import RuntimeAdapterRegistration
        observer = RuntimeAdapterRegistration(observer,
            invocation_profile="cpk.semantic-invocations.v1",
            original_runtime_observation_invocations=True)
    return OperationsEffectPorts(runtimes, ingress, health, decoders,
        observer, _UnsupportedExecutionAdapter(),
        secret_metadata_reader=provider.metadata_reader,
        delegation_key_generator=provider.delegation_key_generator,
        secret_custodian=provider.secret_custodian,
        current_health_dispatcher=current_health_dispatcher)


def _gateway_probe_service(
    config: CpkServerBootstrapConfiguration,
    unit_of_work,
    secret_use_authorizer,
    secret_provider: "_SecretProviderComposition",
):
    if config.gateway_probe_signer == "none":
        return None
    return GatewayProbeCommandService(
        unit_of_work,
        dispatcher=_gateway_probe_dispatcher(
            config,
            secret_provider=secret_provider,
        ),
        secret_use_authorizer=secret_use_authorizer,
        epoch_clock=lambda: int(time.time()),
        clock=_clock,
        id_factory=_id,
        grant_lifetime_seconds=config.gateway_probe_grant_lifetime_seconds,
    )


@dataclass(frozen=True, repr=False)
class _SignedGatewayProbeDispatcher:
    client_factory: object = field(repr=False)
    client_error_type: type[Exception] = field(repr=False)
    security_error_type: type[Exception] = field(repr=False)
    security_result_codes: frozenset[str] = field(repr=False)
    succeeded_code: object = field(repr=False)
    rejected_code: object = field(repr=False)

    def dispatch(self, request: GatewayProbeDispatch) -> GatewayProbeDispatchResult:
        endpoint = request.gateway_endpoint
        if (
            endpoint.context
            not in (EndpointContext.RUNTIME_PRIVATE, EndpointContext.PUBLIC)
            or not isinstance(endpoint.address, LiteralEndpointMaterial)
        ):
            raise GatewayProbeDispatchError(
                "gateway endpoint is not an admitted gateway address"
            )
        parsed = urlsplit(endpoint.address.value)
        if not parsed.scheme or not parsed.netloc:
            raise GatewayProbeDispatchError("gateway endpoint is malformed")
        try:
            client = self.client_factory(
                f"{parsed.scheme}://{parsed.netloc}",
                endpoint.context,
                parsed.hostname,
                request.signing_key_reference,
                request.signing_public_key,
            )
            result = client.dispatch(
                request.grant,
                request.request,
                endpoint,
                request.secret_resolution_grant,
            )
        except self.security_error_type as error:
            security_code = getattr(getattr(error, "code", None), "value", None)
            if security_code not in self.security_result_codes:
                raise GatewayProbeDispatchError(
                    "gateway endpoint security failure is unclassified"
                ) from None
            return GatewayProbeDispatchResult(
                status=GatewayProbeAttemptStatus.FAILED,
                code=f"gateway-endpoint-{security_code}",
                evidence=BoundedEvidence.from_mapping(
                    {
                        "failure_code": security_code,
                        "failure_domain": "endpoint-security",
                    }
                ),
            )
        except self.client_error_type:
            return GatewayProbeDispatchResult(
                status=GatewayProbeAttemptStatus.FAILED,
                code="gateway-client-failed",
                evidence=BoundedEvidence.from_mapping(
                    {"failure_domain": "gateway-client"}
                ),
            )
        if result.code is self.succeeded_code:
            status = GatewayProbeAttemptStatus.SUCCEEDED
        elif result.code is self.rejected_code:
            status = GatewayProbeAttemptStatus.REJECTED
        else:
            status = GatewayProbeAttemptStatus.FAILED
        return GatewayProbeDispatchResult(
            status=status,
            code=result.code.value,
            evidence=BoundedEvidence.from_mapping(result.evidence),
        )

    def __repr__(self) -> str:
        return "_SignedGatewayProbeDispatcher(<redacted>)"


def _gateway_probe_dispatcher(
    config: CpkServerBootstrapConfiguration,
    *,
    secret_provider: "_SecretProviderComposition | None" = None,
    transport=None,
    public_resolver=None,
):
    if config.gateway_probe_signer != "ed25519":
        raise BootstrapConfigurationError("gateway probe signer is disabled")
    provider = secret_provider or _secret_provider_composition(
        config,
        transport=transport,
    )
    if provider.authorized_resolver is None:
        raise BootstrapConfigurationError(
            "gateway probe signer requires provider-backed secret resolution"
        )
    resolver = public_resolver or _public_dns_resolver(config)
    try:
        from control_plane_kit_interpreters.probes import (
            Ed25519GatewayProbeSigner,
            GatewayProbeClientCode,
            GatewayProbeClientError,
            ProbeAddressPolicy,
            ProbeSecurityCode,
            ProbeSecurityError,
            SignedGatewayProbeClient,
        )
    except ModuleNotFoundError as error:
        raise BootstrapConfigurationError(
            "CPK_GATEWAY_PROBE_SIGNER=ed25519 requires "
            "control-plane-kit-interpreters[gateway]"
        ) from error

    def client_factory(
        endpoint_authority: str,
        endpoint_context: EndpointContext,
        endpoint_hostname: str | None,
        signing_key_reference,
        signing_public_key,
    ):
        signer = Ed25519GatewayProbeSigner(
            signing_key_reference,
            signing_public_key,
            provider.authorized_resolver,
        )
        return SignedGatewayProbeClient(
            signer=signer,
            address_policy=ProbeAddressPolicy(
                runtime_private_authorities=frozenset(
                    {endpoint_authority}
                    if endpoint_context is EndpointContext.RUNTIME_PRIVATE
                    else ()
                ),
                public_hosts=frozenset(
                    {endpoint_hostname}
                    if endpoint_context is EndpointContext.PUBLIC
                    and endpoint_hostname is not None
                    else ()
                ),
            ),
            public_resolver=(
                resolver
                if endpoint_context is EndpointContext.PUBLIC
                else None
            ),
            transport=transport,
        )

    return _SignedGatewayProbeDispatcher(
        client_factory=client_factory,
        client_error_type=GatewayProbeClientError,
        security_error_type=ProbeSecurityError,
        security_result_codes=frozenset(
            code.value for code in ProbeSecurityCode
        ),
        succeeded_code=GatewayProbeClientCode.SUCCEEDED,
        rejected_code=GatewayProbeClientCode.REJECTED,
    )


@dataclass(frozen=True, slots=True, repr=False)
class _AsyncPublicDnsResolver:
    """Run only the bounded DNS lookup off-loop; the sender owns dispatch and its deadline."""

    lookup: Callable[[str], tuple[str, ...]]

    async def resolve(self, hostname: str) -> tuple[str, ...]:
        return await asyncio.to_thread(self.lookup, hostname)


def _public_dns_resolver(
    config: CpkServerBootstrapConfiguration,
    *,
    transport=None,
):
    try:
        from control_plane_kit_interpreters.probes import (
            DnsOverHttpsPublicAddressResolver,
            PublicDnsResolutionError,
        )
    except ModuleNotFoundError as error:
        raise BootstrapConfigurationError(
            "public DNS resolution requires "
            "control-plane-kit-interpreters[public-dns]"
        ) from error
    try:
        return DnsOverHttpsPublicAddressResolver(
            config.public_dns_resolver_endpoint,
            transport=transport,
        )
    except PublicDnsResolutionError as error:
        raise BootstrapConfigurationError(
            "public DNS resolver bootstrap is malformed"
        ) from error


class _UnsupportedExecutionAdapter:
    """cpk-server wrapper default: operations exists, runtime effects do not."""

    def execute(self, context: ActivityRealizationContext) -> ActivityExecutionOutcome:
        return ActivityExecutionOutcome(
            EffectResultKind.UNSUPPORTED,
            failure=FailureEvidence(
                FailureCategory.UNSUPPORTED,
                "runtime-adapter-unavailable",
                "cpk-server runtime interpreter dispatch is disabled",
                BoundedEvidence.from_mapping(
                    {"activity_id": context.activity.activity_id.value}
                ),
            ),
        )


class _UnsupportedRuntimeEffectObserver:
    """Closed read-only fallback when runtime observation is disabled."""

    def observe(self, request, authority):
        from control_plane_kit_core.runtime_effect_observation import (
            RuntimeEffectObservationEvidence,
            RuntimeEffectObservationFailure,
            RuntimeEffectObservationRequest,
            RuntimeEffectObserverUnsupported,
        )

        if type(request) is not RuntimeEffectObservationRequest:
            raise TypeError(
                "Runtime observer requires RuntimeEffectObservationRequest"
            )
        return RuntimeEffectObserverUnsupported(
            effect_id=request.effect_id,
            request_fingerprint=request.request_fingerprint,
            evidence=RuntimeEffectObservationEvidence(
                {
                    "operation": "runtime-effect",
                    "postcondition": "unsupported",
                }
            ),
            failure=RuntimeEffectObservationFailure(
                code="runtime.observer-unsupported",
                message="Runtime effect observation is disabled.",
            ),
        )


def _activity_adapter(
    config: CpkServerBootstrapConfiguration,
    unit_of_work,
    secret_use_authorizer,
    secret_provider: "_SecretProviderComposition",
) -> ActivityExecutionAdapter:
    runtime = _runtime_adapter(
        config,
        secret_use_authorizer=secret_use_authorizer,
        secret_provider=secret_provider,
    )
    if not config.ingress_interpreters.enabled:
        return runtime
    ingress = IngressRealizationAdapter(
        unit_of_work,
        interpreters=_ingress_interpreters(config, secret_provider),
        clock=_clock,
        secret_use_authorizer=secret_use_authorizer,
    )
    return ActivityExecutionDispatcher(runtime=runtime, ingress=ingress)


def _runtime_observer(
    config: CpkServerBootstrapConfiguration,
    *,
    secret_provider: "_SecretProviderComposition | None" = None,
):
    if not config.runtime_dispatcher.enabled:
        return _UnsupportedRuntimeEffectObserver()
    provider = secret_provider or _secret_provider_composition(config)
    runtime_kinds = config.runtime_dispatcher.runtime_kinds
    if runtime_kinds == (RuntimeKind.DOCKER,):
        return _docker_runtime_observer(config, provider)
    raise BootstrapConfigurationError(
        "runtime observation requires exactly one Docker runtime provider"
    )


def _runtime_adapter(
    config: CpkServerBootstrapConfiguration,
    *,
    secret_use_authorizer=None,
    secret_provider: "_SecretProviderComposition | None" = None,
) -> _UnsupportedExecutionAdapter | RuntimeInterpreterDispatcher:
    if not config.runtime_dispatcher.enabled:
        return _UnsupportedExecutionAdapter()
    provider = secret_provider or _secret_provider_composition(config)
    interpreters = {}
    for runtime_kind in config.runtime_dispatcher.runtime_kinds:
        if runtime_kind is RuntimeKind.DOCKER:
            interpreters[RuntimeKind.DOCKER] = _docker_runtime_interpreter(
                config,
                provider,
            )
            continue
        raise BootstrapConfigurationError(
            f"no runtime interpreter provider is available for {runtime_kind.value!r}"
        )
    return RuntimeInterpreterDispatcher(
        interpreters,
        secret_use_authorizer=secret_use_authorizer,
    )


def _docker_runtime_observer(
    config: CpkServerBootstrapConfiguration,
    secret_provider: "_SecretProviderComposition | None" = None,
):
    _validate_managed_health_process(config)
    try:
        from control_plane_kit_interpreters.docker import (
            DockerLocalAmbientClientConfig,
            DockerRuntimeEffectObserver,
            DockerSdkClient,
        )
    except ModuleNotFoundError as error:
        raise BootstrapConfigurationError(
            "CPK_RUNTIME_INTERPRETERS=docker requires "
            "control-plane-kit-interpreters[docker]"
        ) from error
    provider = secret_provider or _secret_provider_composition(config)
    invocation_options = ({"require_invocations": True}
        if getattr(config, "workspace_authority", None) is not None else {})
    process = getattr(config, "managed_health_process", None)
    if process is not None:
        return DockerRuntimeEffectObserver(
            local_client_config=process.local_client_config,
            authorized_secret_resolver=provider.authorized_resolver,
            **invocation_options,
        )
    return DockerRuntimeEffectObserver(
        DockerSdkClient.from_authority(
            DockerLocalAmbientClientConfig(),
            connect_on_init=False,
        ),
        authorized_secret_resolver=provider.authorized_resolver,
        **invocation_options,
    )


def _docker_runtime_interpreter(
    config: CpkServerBootstrapConfiguration,
    secret_provider: "_SecretProviderComposition | None" = None,
):
    _validate_managed_health_process(config)
    try:
        from control_plane_kit_interpreters.docker import (
            DockerLocalAmbientClientConfig,
            DockerRuntimeInterpreter,
            DockerSdkClient,
        )
    except ModuleNotFoundError as error:
        raise BootstrapConfigurationError(
            "CPK_RUNTIME_INTERPRETERS=docker requires "
            "control-plane-kit-interpreters[docker]"
        ) from error
    provider = secret_provider or _secret_provider_composition(config)
    invocation_options = ({"require_invocations": True}
        if getattr(config, "workspace_authority", None) is not None else {})
    process = getattr(config, "managed_health_process", None)
    if process is not None:
        interpreter = DockerRuntimeInterpreter(
            local_client_config=process.local_client_config,
            authorized_secret_resolver=provider.authorized_resolver,
            **invocation_options,
        )
    else:
        interpreter = DockerRuntimeInterpreter(
            DockerSdkClient.from_authority(
                DockerLocalAmbientClientConfig(),
                connect_on_init=False,
            ),
            authorized_secret_resolver=provider.authorized_resolver,
            **invocation_options,
        )
    support = getattr(config, "http_sample_support", None)
    managed = getattr(config, "managed_verification_support", None)
    if managed is None and support is None:
        return interpreter
    public_resolver = _AsyncPublicDnsResolver(_public_dns_resolver(config).resolve)
    if managed is not None:
        from .managed_verification_composition import compose_managed_verification_runtime
        return compose_managed_verification_runtime(interpreter, support=managed,
            resolver=provider.authorized_resolver, public_resolver=public_resolver,
            clock_epoch_ms=lambda: time.time_ns() // 1_000_000)
    from .http_sample_composition import compose_http_sample_runtime
    return compose_http_sample_runtime(interpreter, support=support,
        resolver=provider.authorized_resolver, public_resolver=public_resolver, clock=time.time)


def _ingress_interpreters(
    config: CpkServerBootstrapConfiguration,
    secret_provider: "_SecretProviderComposition | None" = None,
):
    provider = secret_provider or _secret_provider_composition(config)
    interpreters = {}
    for provider_kind in config.ingress_interpreters.provider_kinds:
        if provider_kind is IngressAuthorityProviderKind.CLOUDFLARE:
            interpreters[provider_kind] = _cloudflare_ingress_interpreter(
                config,
                provider,
            )
            continue
        raise BootstrapConfigurationError(
            f"no ingress interpreter provider is available for {provider_kind.value!r}"
        )
    return interpreters


def _cloudflare_ingress_interpreter(
    config: CpkServerBootstrapConfiguration,
    secret_provider: "_SecretProviderComposition | None" = None,
):
    try:
        from control_plane_kit_interpreters.cloudflare import (
            CloudflareNamedIngressInterpreter,
            CloudflareOwnedIngressResources,
            CloudflareZoneAuthority,
        )
    except ModuleNotFoundError as error:
        raise BootstrapConfigurationError(
            "CPK_INGRESS_INTERPRETERS=cloudflare requires "
            "control-plane-kit-interpreters[cloudflare]"
        ) from error

    provider = secret_provider or _secret_provider_composition(config)
    if (
        provider.authorized_resolver is None
        or provider.secret_custodian is None
    ):
        raise BootstrapConfigurationError(
            "Cloudflare ingress requires provider-backed secret resolution"
        )

    class CloudflareIngressProvider:
        def __init__(self) -> None:
            self._inner = CloudflareNamedIngressInterpreter(
                authorized_secret_resolver=provider.authorized_resolver,
                secret_custodian=provider.secret_custodian,
                require_invocations=getattr(config, "workspace_authority", None) is not None,
            )

        def create(
            self,
            ingress,
            *,
            authority: CloudflareZoneIngressAuthority,
            allocation_name: str,
            origin_service_url: str,
            secret_resolution_grant,
            secret_custody_grant,
            invocations=None,
        ):
            return self._inner.create(
                ingress,
                authority=self._authority(authority),
                allocation_name=allocation_name,
                origin_service_url=origin_service_url,
                secret_resolution_grant=secret_resolution_grant,
                secret_custody_grant=secret_custody_grant,
                **({"invocations": invocations} if invocations is not None else {}),
            )

        def teardown(
            self,
            *,
            authority: CloudflareZoneIngressAuthority,
            resources: CloudflareOwnedIngressResource,
            secret_resolution_grant,
            secret_custody_grant,
            invocations=None,
        ) -> None:
            return self._inner.teardown(
                authority=self._authority(authority),
                resources=self._resources(resources),
                secret_resolution_grant=secret_resolution_grant,
                secret_custody_grant=secret_custody_grant,
                **({"invocations": invocations} if invocations is not None else {}),
            )

        @staticmethod
        def _authority(authority: CloudflareZoneIngressAuthority):
            return CloudflareZoneAuthority(
                account_id=authority.account_id,
                zone_id=authority.zone_id,
                zone_name=authority.zone_name,
                api_token_ref=authority.api_token_ref,
                allowed_hostname_pattern=authority.allowed_hostname_pattern,
            )

        @staticmethod
        def _resources(resources: CloudflareOwnedIngressResource):
            return CloudflareOwnedIngressResources(
                tunnel_id=resources.tunnel_id,
                dns_record_id=resources.dns_record_id,
                tunnel_name=resources.tunnel_name,
                hostname=resources.hostname,
            )

        def __repr__(self) -> str:
            return "CloudflareIngressProvider(<redacted>)"

    return CloudflareIngressProvider()


@dataclass(frozen=True, repr=False)
class _SecretVersionMetadataBridge:
    """Associate validated provider metadata with an Operations request, without authority."""
    reader: object = field(repr=False)

    def read_version(self, request):
        from control_plane_kit_operations.graph_authoring import (
            GraphAuthoringError, SecretVersionMetadataRequest, SecretVersionMetadata,
        )
        from control_plane_kit_interpreters.secret_provider import SecretProviderVersionMetadata
        try:
            if type(request) is not SecretVersionMetadataRequest:
                raise ValueError
            SecretVersionMetadataRequest.__post_init__(request)
            selection = request.selection
            observed = self.reader.read_version(workspace_id=request.workspace_id,
                endpoint_reference=request.endpoint_reference,
                credential_reference=request.credential_reference, reference=selection.reference,
                version_id=selection.version_id, intent=selection.intent)
            if (type(observed) is not SecretProviderVersionMetadata
                    or observed.reference != selection.reference
                    or observed.version_id != selection.version_id or observed.status != "active"
                    or observed.labels.get("intent") != selection.intent.value):
                raise ValueError
            # Concrete IO checks workspace; its existing observation has no workspace field.
            # These fields are local association, not provider-signed receipt evidence.
            return SecretVersionMetadata(request.correlation_id, request.provider_registration_id,
                request.reference_registration_id, selection, True)
        except Exception:
            raise GraphAuthoringError("secret metadata observation is unavailable") from None

    def __repr__(self):
        return "SecretVersionMetadataBridge(<redacted>)"


@dataclass(frozen=True, repr=False)
class _SecretProviderComposition:
    authorized_resolver: object | None = field(default=None, repr=False)
    secret_custodian: object | None = field(default=None, repr=False)
    bootstrap_registry: object | None = field(default=None, repr=False)
    transport: object | None = field(default=None, repr=False)
    metadata_reader: object | None = field(default=None, repr=False)
    delegation_key_generator: object | None = field(default=None, repr=False)

    def __repr__(self) -> str:
        return (
            "SecretProviderComposition("
            f"configured={self.bootstrap_registry is not None})"
        )


@dataclass(frozen=True, repr=False)
class _LocalDevelopmentAuthorizedSecretResolver:
    values: Mapping[str, str] = field(repr=False)

    def resolve(self, grant):
        from control_plane_kit_core.secrets import (
            SecretMissing,
            SecretResolutionGrant,
            SecretResolved,
            SecretValue,
        )

        if not isinstance(grant, SecretResolutionGrant):
            raise TypeError(
                "local development secret resolution requires SecretResolutionGrant"
            )
        value = self.values.get(grant.reference.reference_id)
        if value is None:
            return SecretMissing(grant.reference)
        return SecretResolved(grant.reference, SecretValue(value))

    def __repr__(self) -> str:
        return "LocalDevelopmentAuthorizedSecretResolver(<redacted>)"


def _provider_bootstrap_registry(config):
    """Pure structural validation; credential files are not opened here."""
    from control_plane_kit_core.secrets import SecretProviderEndpointReference
    from control_plane_kit_interpreters.secret_provider import SecretProviderBootstrapRegistry

    return SecretProviderBootstrapRegistry(
        endpoints={
            SecretProviderEndpointReference(reference_id): endpoint
            for reference_id, endpoint in _validated_bootstrap_mapping_json(
                config.material_provider_routes_json
            ).items()
        },
        credential_files={
            SecretReference(reference_id): Path(path)
            for reference_id, path in _validated_bootstrap_mapping_json(
                config.material_provider_bootstrap_files_json
            ).items()
        },
    )


def _validate_managed_health_process(config):
    process = getattr(config, "managed_health_process", None)
    if process is None:
        return
    try:
        from .managed_health_configuration import ManagedHealthProcessConfiguration

        if (type(process) is not ManagedHealthProcessConfiguration
                or config.managed_health is not None
                or config.mode != "execution-capable"
                or config.runtime_dispatcher.runtime_kinds != (RuntimeKind.DOCKER,)
                or config.product_material_resolver != "provider"
                or config.product_secret_values_json is not None):
            raise ValueError
        process.__post_init__()
        authority = getattr(config, "workspace_authority", None)
        if (process.provider_clients is None) != (authority is not None):
            raise ValueError
        if authority is not None:
            if type(authority) is not WorkspaceAuthorityConfiguration:
                raise ValueError
            authority.__post_init__()
            if set(binding.capability for binding in process.capability_bindings) != set(authority.capability_policy.capabilities):
                raise ValueError
        _provider_bootstrap_registry(config)
        return
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError,
            RecursionError, ModuleNotFoundError):
        failure = BootstrapConfigurationError(_MANAGED_HEALTH_INVALID)
    raise failure


def _secret_provider_composition(
    config: CpkServerBootstrapConfiguration,
    *,
    transport=None,
) -> _SecretProviderComposition:
    if config.product_material_resolver == "none":
        return _SecretProviderComposition()
    if config.product_material_resolver == "local-development":
        if config.product_secret_values_json is None:
            raise AssertionError("local development secret values validated")
        values = _validated_bootstrap_mapping_json(
            config.product_secret_values_json
        )
        try:
            for reference_id in values:
                SecretReference(reference_id)
        except SecretResolutionError:
            raise BootstrapConfigurationError(
                "local development secret registry is malformed"
            ) from None
        return _SecretProviderComposition(
            authorized_resolver=_LocalDevelopmentAuthorizedSecretResolver(
                values
            )
        )
    if config.product_material_resolver != "provider":
        raise AssertionError("product material resolver set validated at bootstrap")
    if (
        config.material_provider_routes_json is None
        or config.material_provider_bootstrap_files_json is None
    ):
        raise AssertionError("provider bootstrap registries validated")
    try:
        from control_plane_kit_interpreters.secret_provider import (
            ControlPlaneKitSecretsCustodian,
            ControlPlaneKitSecretsResolver,
            ControlPlaneKitSecretsMetadataReader,
            SecretProviderBootstrapError,
        )
    except ModuleNotFoundError:
        raise BootstrapConfigurationError(
            "secret provider integration is unavailable"
        ) from None
    try:
        registry = _provider_bootstrap_registry(config)
    except (
        SecretProviderBootstrapError,
        SecretResolutionError,
        TypeError,
        ValueError,
    ):
        raise BootstrapConfigurationError(
            "secret provider bootstrap configuration is unavailable"
        ) from None
    from .delegation_key_generation import _ProviderDelegationKeyGenerator
    custodian = ControlPlaneKitSecretsCustodian(registry, transport=transport)
    return _SecretProviderComposition(
        authorized_resolver=ControlPlaneKitSecretsResolver(
            registry,
            transport=transport,
        ),
        secret_custodian=custodian,
        bootstrap_registry=registry,
        transport=transport,
        metadata_reader=_SecretVersionMetadataBridge(
            ControlPlaneKitSecretsMetadataReader(registry, transport=transport)),
        delegation_key_generator=_ProviderDelegationKeyGenerator(
            registry, policy=custodian.policy, transport=transport),
    )


def _install_operations_schema(database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        install_schema(connection)
        connection.commit()


def _clock() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _lease_expiry_clock() -> str:
    return (
        datetime.now(timezone.utc) + timedelta(minutes=5)
    ).isoformat().replace("+00:00", "Z")


def _id() -> str:
    return str(uuid4())


def _lifecycle_id() -> str:
    return _id()


def _fold_id() -> str:
    return _id()


def _start_id() -> str:
    return _id()


def _coordinator_id() -> str:
    return _id()


def _json_response(status: int, payload: Mapping[str, object]) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=dict(payload),
    )


if __name__ == "__main__":
    raise SystemExit(main())
