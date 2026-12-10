"""Workspace renewal over the installed SDK transport and its shared HTTP owner."""
from contextlib import asynccontextmanager
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx2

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
            self.assertEqual(tools[RECEIPT].input_schema["properties"]["action_id"]["maxLength"], 512)
            self.assertEqual(tools[CONFIRM].input_schema["properties"]["idempotency_key"]["maxLength"], 200)

    async def test_http_rejects_ambiguous_confirmation_and_unexpected_query_fields(self):
        path = "/workspaces/workspace-a/runs/run-a/lease-renewal"
        ambiguous = await self.http.post(
            path + "/confirm",
            content=b'{"proposal_fingerprint":"first","proposal_fingerprint":"second","idempotency_key":"key"}',
        )
        self.assertEqual(ambiguous.status_code, 400)
        self.assertEqual((await self.http.get(path + "?limit=1")).status_code, 400)
        self.assertFalse(any(service.requests for service in self.host.services.values()))

    async def test_malformed_arguments_never_reach_the_owner(self):
        confirmation = {**COORDINATES, "proposal_fingerprint": "a" * 64,
                        "idempotency_key": "renew-this-boundary"}
        async with self.client() as client:
            for tool, arguments in (
                (PREVIEW, {**COORDINATES, "worker_id": "other-worker"}),
                (RECEIPT, {**COORDINATES, "action_id": ""}),
                (RECEIPT, {**COORDINATES, "action_id": "x" * 513}),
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

class RenewalPostgresClientTests(StandardMcpFixture, unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def installed_http(self, fixture, policy):
        """Start a fresh host over the same PostgreSQL records for each client."""
        from control_plane_kit_operations.health_receiver_trust import HealthReceiverDecoders
        from control_plane_kit_operations.managed_runtime_assignments import ManagedRuntimeCapabilityPolicy
        from control_plane_kit_servers_cpk_server.operations_application import (
            OperationsApplicationFactory, OperationsEffectPorts, OperationsIdFactories,
            WorkspaceAuthorityConfiguration,
        )

        def no_effect(*args, **kwargs):
            self.fail("renewal reached a runtime provider")

        def new_id():
            return uuid4().hex

        authority = WorkspaceAuthorityConfiguration(
            policy, ManagedRuntimeCapabilityPolicy(policy.installation_id, ()))
        app_factory = OperationsApplicationFactory(
            fixture.unit_of_work,
            OperationsEffectPorts(None, None, None, HealthReceiverDecoders(()),
                                  no_effect, disabled_runtime_adapter=no_effect),
            OperationsIdFactories(*(new_id for _ in range(5))),
            workspace_authority=authority,
        )
        # Only the installation factory is supplied. Both transports authenticate
        # normally; the real dynamic owner resolves every workspace permission.
        with patch.object(self.host.server, "_operations_application", return_value=app_factory()):
            app = self.host.server.create_app(self.host.config, self.host.verifier,
                                              control=self.host.authority.config)
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://127.0.0.1:8080",
                headers={"Authorization": "Bearer valid-token"},
            ) as http:
                yield http

    async def test_fresh_client_can_read_the_one_confirmed_renewal_after_revocation_and_restart(self):
        import control_plane_kit_operations as ops
        from control_plane_kit_core.identity import AuthenticatedPrincipal, PrincipalIdentity, PrincipalKind
        from control_plane_kit_core.policies import PolicyScope
        from tests.test_managed_application_chain import ManagedApplicationFixture, now
        from tests.test_postgres_workspace_lease_renewal import prepare_expired_managed_run

        fixture = ManagedApplicationFixture()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        await prepare_expired_managed_run(fixture)
        workspace = "workspace-a"
        coords = {"workspace_id": workspace, "run_id": fixture.run_id}
        original_history = fixture.history()
        original_effects = fixture.effects()
        operator = self.host.verifier.authenticate(b"valid-token").identity
        admin = PrincipalIdentity("qualification", "admin", PrincipalKind.OPERATOR)
        policy = ops.WorkspaceAdministrationPolicy("qualification", (admin,), (admin, operator))
        setup = policy.authorize(AuthenticatedPrincipal(admin))
        grants = ops.WorkspacePermissionCommandService(
            fixture.unit_of_work, administration_policy=policy, clock=now,
            id_factory=lambda: uuid4().hex)
        grants.initialize(setup, idempotency_key=ops.IdempotencyKey("init"))
        renew = PolicyScope.RECOVERY_RENEW_CLAIM
        grants.grant(ops.GrantWorkspacePermissions(
            setup, workspace, operator, (PolicyScope.INSTANCE_WORKSPACE_READ, renew), 0,
            ops.IdempotencyKey("grant-both")))
        async with self.installed_http(fixture, policy) as http, self.client(http=http) as client:
            preview = await client.call_tool(PREVIEW, coords)
            self.assertFalse(preview.is_error, preview.structured_content)
            proposal = preview.structured_content
            self.assertTrue(proposal["eligible"], proposal)
            self.assertGreater(proposal["ready_count"], 0)
            confirm = {**coords, "proposal_fingerprint": proposal["proposal_fingerprint"],
                       "idempotency_key": "one-renewal"}
            grants.revoke(ops.RevokeWorkspacePermissions(
                setup, workspace, operator, (renew,), 1, ops.IdempotencyKey("revoke")))
            denied = await client.call_tool(CONFIRM, confirm)
            self.assertTrue(denied.is_error)
            self.assertEqual(denied.structured_content["error"]["status"], 403)
            self.assertEqual(fixture.history(), original_history)
            grants.grant(ops.GrantWorkspacePermissions(
                setup, workspace, operator, (renew,), 2, ops.IdempotencyKey("grant-again")))
            decided = await client.call_tool(CONFIRM, confirm)
            self.assertFalse(decided.is_error, decided.structured_content)
            receipt = dict(decided.structured_content)
            self.assertEqual(receipt["generation"], fixture.generation + 1)
        # Destroy the first host and SDK session; only durable storage persists.
        async with self.installed_http(fixture, policy) as http, self.client(http=http) as fresh:
            duplicate = await fresh.call_tool(CONFIRM, confirm)
            self.assertFalse(duplicate.is_error, duplicate.structured_content)
            self.assertEqual(duplicate.structured_content, receipt)
            grants.revoke(ops.RevokeWorkspacePermissions(
                setup, workspace, operator, (renew,), 3, ops.IdempotencyKey("finish")))
            observed = await fresh.call_tool(RECEIPT, {**coords, "action_id": receipt["action_id"]})
            self.assertFalse(observed.is_error, observed.structured_content)
            self.assertEqual(observed.structured_content, receipt)
            path = f"/workspaces/{workspace}/runs/{fixture.run_id}/lease-renewals/{receipt['action_id']}"
            response = await http.get(path)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), receipt)
        self.assertEqual(fixture.history()[:len(original_history)], original_history)
        self.assertEqual(len(fixture.history()) - len(original_history), 2)
        self.assertEqual(fixture.effects(), original_effects)
