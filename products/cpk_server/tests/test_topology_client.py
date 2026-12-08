import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch
from uuid import UUID


ROOT = Path(__file__).resolve().parents[3]
PRODUCT_SRC = ROOT / "products" / "cpk_server" / "src"


class ScriptedTransport:
    def __init__(
        self,
        *,
        lose_prepare_once: bool = False,
        destructive: bool = False,
        progress_once: bool = False,
        attention_status: str | None = None,
    ) -> None:
        self.calls = []
        self.lose_prepare_once = lose_prepare_once
        self.destructive = destructive
        self.progress_once = progress_once
        self.attention_status = attention_status
        self.approved = False
        self.advanced = False

    def call(self, route_id, *, path_parameters, payload, credential_role):
        record = {
            "route_id": route_id,
            "path_parameters": dict(path_parameters),
            "payload": dict(payload),
            "credential_role": credential_role,
        }
        self.calls.append(record)
        if route_id == "read.workspace":
            return {
                "workspace": {
                    "workspace_id": "workspace-a",
                    "current_graph_id": "graph-desired" if self.advanced else "graph-current",
                    "current_realized_projection_id": (
                        "projection-desired" if self.advanced else "projection-current"
                    ),
                    "desired_graph_id": None,
                    "desired_realized_projection_id": None,
                    "desired_graph_revision": 0,
                }
            }
        if route_id == "command.deployment.prepare":
            if self.lose_prepare_once:
                self.lose_prepare_once = False
                from control_plane_kit_servers_cpk_server.client import ClientTransportError

                raise ClientTransportError()
            return {
                "status": "approval-required",
                "workspace_id": "workspace-a",
                "plan_id": "plan-a",
                "approval_request_id": "approval-a",
            }
        if route_id == "read.plan-detail":
            return {
                "plan": {
                    "plan_id": "plan-a",
                    "session_id": "session-a",
                    "base_graph_id": "graph-current",
                    "base_realized_projection_id": "projection-current",
                    "desired_graph_id": "graph-desired",
                    "desired_realized_projection_id": "projection-desired",
                    "desired_graph_revision": 1,
                    "payload": {
                        "activities": [
                            {
                                "activity_id": "activity-a",
                                "operation": {
                                    "kind": (
                                        "delete-node"
                                        if self.destructive
                                        else "create-node"
                                    ),
                                    "target": {
                                        "kind": "node",
                                        "node_id": "hello-a",
                                    },
                                },
                            }
                        ]
                    },
                }
            }
        if route_id == "read.approval-detail":
            return {
                "approval": {
                    "request_id": "approval-a",
                    "session_id": "session-a",
                    "required_scope": (
                        "plan:approve-destructive" if self.destructive else "plan:approve"
                    ),
                    "destructive": self.destructive,
                    "state": "approved" if self.approved else "pending",
                }
            }
        if route_id == "command.approval.decide":
            self.approved = True
            return {"state": "approved", "request_id": "approval-a", "replayed": False}
        if route_id == "command.deployment.admit":
            return {"execution_request_id": "request-a", "replayed": False}
        if route_id == "command.run.claim":
            return {
                "execution_request_id": "request-a",
                "run_id": "run-a",
                "run_status": "claimed",
                "claim_generation": 1,
                "replayed": False,
            }
        if route_id == "command.run.start":
            return {
                "execution_request_id": "request-a",
                "run_id": "run-a",
                "run_status": "running",
                "claim_generation": 1,
                "replayed": False,
            }
        if route_id == "command.deployment.execute":
            if self.attention_status is not None:
                return {
                    "run_id": "run-a",
                    "run_status": "running",
                    "coordinator_status": self.attention_status,
                    "effects_attempted": 1,
                    "activity_id": "activity-a",
                }
            if self.progress_once:
                self.progress_once = False
                return {
                    "run_id": "run-a",
                    "run_status": "running",
                    "coordinator_status": "progressed",
                    "effects_attempted": 1,
                    "activity_id": "activity-a",
                }
            return {
                "run_id": "run-a",
                "run_status": "succeeded",
                "coordinator_status": "completed",
                "effects_attempted": 1,
                "activity_id": None,
            }
        if route_id == "command.graph.advance-current":
            self.advanced = True
            return {
                "from_graph_id": "graph-current",
                "to_graph_id": "graph-desired",
                "from_realized_projection_id": "projection-current",
                "to_realized_projection_id": "projection-desired",
                "desired_graph_revision": 1,
                "replayed": False,
            }
        if route_id == "read.current-graph":
            return {
                "graph_id": "graph-desired" if self.advanced else "graph-current",
                "realized_projection_id": (
                    "projection-desired" if self.advanced else "projection-current"
                ),
            }
        if route_id == "read.plan-runs":
            return {
                "items": [
                    {
                        "run_id": "run-a",
                        "status": "succeeded" if self.advanced else "running",
                    }
                ],
                "next_cursor": None,
            }
        if route_id == "read.run-events":
            return {"items": [], "next_cursor": None}
        raise AssertionError(f"unexpected route: {route_id}")


class LostWorkspaceAfterExecuteTransport(ScriptedTransport):
    def __init__(self) -> None:
        super().__init__()
        self.executed = False
        self.lost = False

    def call(self, route_id, *, path_parameters, payload, credential_role):
        if route_id == "read.workspace" and self.executed and not self.lost:
            self.lost = True
            self.calls.append(
                {
                    "route_id": route_id,
                    "path_parameters": dict(path_parameters),
                    "payload": dict(payload),
                    "credential_role": credential_role,
                }
            )
            from control_plane_kit_servers_cpk_server.client import ClientTransportError

            raise ClientTransportError()
        result = super().call(
            route_id,
            path_parameters=path_parameters,
            payload=payload,
            credential_role=credential_role,
        )
        if (
            route_id == "command.deployment.execute"
            and result.get("coordinator_status") == "completed"
        ):
            self.executed = True
        return result


class LostCurrentAfterAdvanceTransport(ScriptedTransport):
    def __init__(self) -> None:
        super().__init__()
        self.lost = False

    def call(self, route_id, *, path_parameters, payload, credential_role):
        if route_id == "read.current-graph" and self.advanced and not self.lost:
            self.lost = True
            self.calls.append(
                {
                    "route_id": route_id,
                    "path_parameters": dict(path_parameters),
                    "payload": dict(payload),
                    "credential_role": credential_role,
                }
            )
            from control_plane_kit_servers_cpk_server.client import ClientTransportError

            raise ClientTransportError()
        return super().call(
            route_id,
            path_parameters=path_parameters,
            payload=payload,
            credential_role=credential_role,
        )


class DeterministicIds:
    def __init__(self) -> None:
        self.value = 0

    def __call__(self) -> str:
        self.value += 1
        return str(UUID(int=self.value, version=4))


class TopologyClientTests(unittest.TestCase):
    def setUp(self) -> None:
        sys.path.insert(0, str(PRODUCT_SRC))
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.desired_path = self.root / "desired.json"
        self.desired = {
            "workspace_id": "workspace-a",
            "nodes": {
                "hello-a": {
                    "configuration": {"message": "Hello"},
                    "secret_deliveries": [
                        {"reference": "secret://hello/token", "target": "TOKEN"}
                    ],
                }
            },
            "edges": [],
        }
        self.desired_path.write_text(json.dumps(self.desired), encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()
        sys.path.remove(str(PRODUCT_SRC))
        for name in list(sys.modules):
            if name == "control_plane_kit_servers_cpk_server" or name.startswith(
                "control_plane_kit_servers_cpk_server."
            ):
                sys.modules.pop(name, None)

    def profile(
        self,
        *,
        endpoint: str = "https://cpk.example",
        workspace: str = "workspace-a",
        state: str = "state",
    ):
        from control_plane_kit_servers_cpk_server.client import ClientProfile

        credentials = {
            role: self.root / f"{role}.token"
            for role in ("operator", "approver", "worker")
        }
        return ClientProfile(endpoint, workspace, credentials, self.root / state)

    def client(self, transport, *, state: str = "state"):
        from control_plane_kit_servers_cpk_server.client import TopologyClient

        return TopologyClient(
            self.profile(state=state),
            transport=transport,
            identity_factory=DeterministicIds(),
        )

    def test_prepare_preserves_declared_and_removed_node_permission(self) -> None:
        from dataclasses import replace
        from control_plane_kit_core.topology import GraphDescriptorCodec, compile_topology
        from control_plane_kit_servers_cpk_server import installation
        from test_docker_installation import DockerInstallationTests

        desired = replace(DockerInstallationTests().installation(installation), workspace_id="workspace-a")
        graph = compile_topology(installation.compose_docker_cpk_installation(desired))
        for declared in (True, False):
            with self.subTest(declared=declared):
                selected = graph if declared else replace(graph, nodes={
                    key: replace(node, runtime_authority_deliveries=())
                    for key, node in graph.nodes.items()})
                encoded = GraphDescriptorCodec().encode(selected)
                self.desired_path.write_text(json.dumps(encoded))
                transport = ScriptedTransport()
                result = self.client(transport, state=f"permission-{declared}").plan(self.desired_path)
                self.assertEqual(result.status, "planned")
                call = next(value for value in transport.calls
                            if value["route_id"] == "command.deployment.prepare")
                self.assertEqual(call["payload"]["desired_graph"], encoded)
                received = GraphDescriptorCodec().decode(call["payload"]["desired_graph"])
                for node_id, node in received.nodes.items():
                    expected = (desired.runtime_access,) if declared and node_id == desired.cpk_node_id else ()
                    self.assertEqual(node.runtime_authority_deliveries, expected, node_id)
                self.assertEqual(call["credential_role"], "operator")
                self.assertFalse(any(value["route_id"].startswith("command.runtime-authority")
                                     for value in transport.calls))

    def test_public_http_request_identifies_product_without_changing_auth(self) -> None:
        from control_plane_kit_servers_cpk_server.client.transport import PublicHttpTransport

        profile = self.profile()
        profile.credentials["operator"].write_bytes(b"operator-token")
        profile.credentials["operator"].chmod(0o600)
        with patch(
            "control_plane_kit_servers_cpk_server.client.transport.build_opener"
        ) as build_opener:
            opener = build_opener.return_value
            opener.open.return_value = io.BytesIO(b'{"kind":"operator-overview"}')
            result = PublicHttpTransport(profile).call(
                "read.operator-overview",
                path_parameters={"workspace_id": "workspace-a"},
                payload={},
                credential_role="operator",
            )
        opener.open.assert_called_once()
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://cpk.example/workspaces/workspace-a/overview")
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.get_header("Accept"), "application/json")
        self.assertEqual(request.get_header("Authorization"), "Bearer operator-token")
        self.assertEqual(result, {"kind": "operator-overview"})
        self.assertEqual(
            request.get_header("User-agent"), "control-plane-kit-cpk-client/0.1.0"
        )

    def test_completed_apply_revalidates_without_mutation_after_reconstruction(self) -> None:
        from control_plane_kit_servers_cpk_server.client import TopologyClient

        for reconstructed in (False, True):
            with self.subTest(reconstructed=reconstructed):
                transport = ScriptedTransport()
                client = self.client(transport, state=f"completed-{reconstructed}")
                planned = client.plan(self.desired_path)
                completed = client.apply(planned.operation_ref,
                    execute_plan=planned.plan_id, approve_plan=planned.plan_id)
                self.assertEqual(completed.status, "converged")
                def no_identity():
                    raise AssertionError("completed replay generated identity")
                replay_client = (TopologyClient(client.profile, transport=transport,
                    identity_factory=no_identity, receiver_identity_factory=no_identity)
                    if reconstructed else client)
                before = len(transport.calls)
                replay = replay_client.apply(completed.operation_ref, execute_plan=completed.plan_id)
                calls = transport.calls[before:]
                self.assertFalse(any(call["route_id"].startswith("command.") for call in calls))
                self.assertTrue({"read.workspace", "read.plan-detail", "read.approval-detail", "read.plan-runs",
                    "read.run-events", "read.current-graph"}.issubset(
                        {call["route_id"] for call in calls}))
                self.assertEqual(replay.status, "converged")
                self.assertEqual((replay.execution, replay.advancement), ("succeeded", "advanced"))
                self.assertEqual((replay.operation_ref, replay.plan_id, replay.run_id),
                    (completed.operation_ref, completed.plan_id, completed.run_id))

    def test_completed_status_and_apply_refuse_changed_or_unavailable_public_evidence_without_mutation(self) -> None:
        from control_plane_kit_servers_cpk_server.client import ClientTransportError, TopologyClient

        class ChangedEvidenceTransport(ScriptedTransport):
            fault = None

            def call(self, route_id, **arguments):
                result = super().call(route_id, **arguments)
                if self.fault in ("read.workspace", "read.plan-detail", "read.approval-detail") and route_id == self.fault:
                    raise ClientTransportError()
                if route_id == "read.current-graph" and self.fault is not None:
                    if self.fault == "unavailable":
                        raise ClientTransportError()
                    return {**result, self.fault: "different-current-selection"}
                return result

        for fault, action in ((fault, action)
                for fault in ("graph_id", "realized_projection_id", "unavailable",
                    "read.workspace", "read.plan-detail", "read.approval-detail")
                for action in ("status", "apply")):
            with self.subTest(fault=fault, action=action):
                transport = ChangedEvidenceTransport()
                client = self.client(transport, state=f"completed-{fault}-{action}")
                planned = client.plan(self.desired_path)
                completed = client.apply(planned.operation_ref,
                    execute_plan=planned.plan_id, approve_plan=planned.plan_id)
                self.assertEqual(completed.status, "converged")
                transport.fault = fault
                reconstructed = TopologyClient(client.profile, transport=transport)
                before = len(transport.calls)
                replay = (reconstructed.status(completed.operation_ref) if action == "status" else
                    reconstructed.apply(completed.operation_ref, execute_plan=completed.plan_id))
                calls = transport.calls[before:]
                self.assertFalse(any(call["route_id"].startswith("command.") for call in calls))
                self.assertIn(fault if fault.startswith("read.") else "read.current-graph",
                    {call["route_id"] for call in calls})
                self.assertEqual(replay.status, "attention-required")
                self.assertEqual(replay.execution,
                    "unverified" if fault.startswith("read.") else "succeeded")
                self.assertEqual(replay.advancement, "unverified")

    def test_public_chain_uses_each_route_coordinate_and_own_replay_contract(self) -> None:
        transport = ScriptedTransport(progress_once=True)
        client = self.client(transport)

        planned = client.plan(self.desired_path, title="Any supported graph")
        before_apply = tuple(transport.calls)
        completed = client.apply(
            planned.operation_ref,
            execute_plan=planned.plan_id,
            approve_plan=planned.plan_id,
        )

        self.assertEqual(planned.status, "planned")
        self.assertEqual(planned.changes[0]["operation"], "create-node")
        self.assertEqual(
            planned.changes[0]["target"],
            {"kind": "node", "node_id": "hello-a"},
        )
        self.assertFalse(
            any(
                call["route_id"].startswith("command.")
                and call["route_id"] != "command.deployment.prepare"
                for call in before_apply
            )
        )
        self.assertEqual(completed.status, "converged")
        self.assertEqual(completed.execution, "succeeded")
        self.assertEqual(completed.advancement, "advanced")
        prepare = next(
            call for call in transport.calls
            if call["route_id"] == "command.deployment.prepare"
        )
        self.assertEqual(prepare["payload"]["desired_graph"], self.desired)
        claim = next(
            call for call in transport.calls if call["route_id"] == "command.run.claim"
        )
        self.assertEqual(claim["path_parameters"]["run_id"], "request-a")
        self.assertEqual(claim["credential_role"], "worker")
        roles = {
            "command.approval.decide": "approver",
            "command.deployment.admit": "operator",
            "command.run.claim": "worker",
            "command.run.start": "worker",
            "command.deployment.execute": "worker",
            "command.graph.advance-current": "worker",
        }
        for route_id, role in roles.items():
            expected = 2 if route_id == "command.deployment.execute" else 1
            calls = [call for call in transport.calls if call["route_id"] == route_id]
            self.assertEqual(len(calls), expected, route_id)
            self.assertTrue(all(call["credential_role"] == role for call in calls))
            self.assertTrue(all("idempotency_key" in call["payload"] for call in calls))
        execute_keys = [
            call["payload"]["idempotency_key"]
            for call in transport.calls
            if call["route_id"] == "command.deployment.execute"
        ]
        self.assertEqual(len(execute_keys), len(set(execute_keys)))

        destructive_transport = ScriptedTransport(destructive=True)
        destructive_client = self.client(destructive_transport, state="destructive-state")
        destructive_plan = destructive_client.plan(self.desired_path)
        from control_plane_kit_servers_cpk_server.client import (
            ClientInputError,
            ClientTransportError,
        )

        for arguments in (
            {"execute_plan": "plan-b"},
            {"execute_plan": "plan-a", "approve_plan": "plan-a"},
        ):
            with self.subTest(arguments=arguments), self.assertRaises(ClientInputError):
                destructive_client.apply(destructive_plan.operation_ref, **arguments)
        self.assertFalse(
            any(
                call["route_id"] == "command.approval.decide"
                for call in destructive_transport.calls
            )
        )
        self.assertEqual(destructive_plan.changes[0]["operation"], "delete-node")

        class LostApprovalTransport(ScriptedTransport):
            def __init__(self) -> None:
                super().__init__()
                self.lost = False

            def call(self, route_id, *, path_parameters, payload, credential_role):
                if route_id == "command.approval.decide" and not self.lost:
                    self.lost = True
                    self.calls.append(
                        {
                            "route_id": route_id,
                            "path_parameters": dict(path_parameters),
                            "payload": dict(payload),
                            "credential_role": credential_role,
                        }
                    )
                    raise ClientTransportError()
                return super().call(
                    route_id,
                    path_parameters=path_parameters,
                    payload=payload,
                    credential_role=credential_role,
                )

        pending_transport = LostApprovalTransport()
        pending_client = self.client(pending_transport, state="pending-state")
        pending_plan = pending_client.plan(self.desired_path)
        unresolved = pending_client.apply(
            pending_plan.operation_ref,
            execute_plan="plan-a",
            approve_plan="plan-a",
        )
        calls_before_wrong_plan = tuple(pending_transport.calls)
        with self.assertRaises(ClientInputError):
            pending_client.apply(
                pending_plan.operation_ref,
                execute_plan="plan-b",
                approve_plan="plan-b",
            )
        self.assertEqual(unresolved.status, "attention-required")
        self.assertEqual(tuple(pending_transport.calls), calls_before_wrong_plan)

    def _assert_profile_and_cli_contract(self) -> None:
        from control_plane_kit_servers_cpk_server.client import (
            ClientConfigurationError,
            ClientProfile,
            ClientResult,
            load_profile,
        )
        from control_plane_kit_servers_cpk_server.client import cli

        profile_root = self.root / "cpk" / "profiles"
        profile_root.mkdir(parents=True)
        credentials = {}
        for role in ("operator", "approver", "worker"):
            path = self.root / f"{role}.token"
            path.write_text(f"{role}-token", encoding="ascii")
            path.chmod(0o600)
            credentials[role] = str(path)
        profile_path = profile_root / "local.json"
        profile_path.write_text(
            json.dumps(
                {
                    "schema": "cpk.client-profile.v1",
                    "endpoint": "http://127.0.0.1:8080",
                    "workspace_id": "workspace-a",
                    "credentials": credentials,
                    "state_directory": str(self.root / "profile-state"),
                }
            ),
            encoding="utf-8",
        )
        profile_path.chmod(0o600)
        profile = load_profile("local", config_home=self.root)
        metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        result = ClientResult(
            "attention-required",
            "00000000-0000-4000-8000-000000000001",
            "workspace-a",
            execution="unverified",
            advancement="unverified",
            next_public_read="read.workspace",
        )

        class StubClient:
            def __init__(self, _profile: ClientProfile) -> None:
                pass

            def status(self, _operation_ref: str) -> ClientResult:
                return result

        output = io.StringIO()
        with patch.object(cli, "load_profile", return_value=profile), patch.object(
            cli, "TopologyClient", StubClient
        ), contextlib.redirect_stdout(output):
            exit_code = cli.main(
                [
                    "--profile",
                    "local",
                    "status",
                    result.operation_ref,
                    "--json",
                ]
            )

        self.assertEqual(exit_code, 4)
        self.assertEqual(json.loads(output.getvalue()), result.descriptor())
        self.assertEqual(
            metadata["project"]["scripts"]["cpk"],
            "control_plane_kit_servers_cpk_server.client.cli:main",
        )
        with self.assertRaises(ClientConfigurationError):
            load_profile("../local", config_home=self.root)
        symlink = profile_root / "linked.json"
        symlink.symlink_to(profile_path)
        with self.assertRaises(ClientConfigurationError):
            load_profile("linked", config_home=self.root)

    def test_lost_prepare_replays_exact_request_or_returns_attention_without_mutation(
        self,
    ) -> None:
        transport = ScriptedTransport(lose_prepare_once=True)
        client = self.client(transport)

        unresolved = client.plan(self.desired_path)
        calls_before_status = len(transport.calls)
        observed = client.status(unresolved.operation_ref)
        resumed = client.resume_prepare(unresolved.operation_ref)

        self.assertEqual(unresolved.status, "attention-required")
        self.assertEqual(unresolved.exit_code, 4)
        self.assertEqual(observed.status, "attention-required")
        self.assertEqual(len(transport.calls), calls_before_status + 4)
        prepare_calls = [
            call for call in transport.calls
            if call["route_id"] == "command.deployment.prepare"
        ]
        self.assertEqual(len(prepare_calls), 2)
        self.assertEqual(prepare_calls[0], prepare_calls[1])
        self.assertEqual(resumed.status, "planned")

        class LostPlanReadTransport(ScriptedTransport):
            def __init__(self) -> None:
                super().__init__()
                self.lost = False

            def call(self, route_id, *, path_parameters, payload, credential_role):
                if route_id == "read.plan-detail" and not self.lost:
                    self.lost = True
                    self.calls.append(
                        {
                            "route_id": route_id,
                            "path_parameters": dict(path_parameters),
                            "payload": dict(payload),
                            "credential_role": credential_role,
                        }
                    )
                    from control_plane_kit_servers_cpk_server.client import (
                        ClientTransportError,
                    )

                    raise ClientTransportError()
                return super().call(
                    route_id,
                    path_parameters=path_parameters,
                    payload=payload,
                    credential_role=credential_role,
                )

        lost_read_transport = LostPlanReadTransport()
        lost_read_client = self.client(lost_read_transport, state="lost-plan-state")
        lost_read = lost_read_client.plan(self.desired_path)
        self.assertEqual(lost_read.status, "attention-required")
        self.assertEqual(lost_read.next_public_read, "read.plan-detail")
        self.assertTrue(lost_read.operation_ref)
        self.assertEqual(
            [
                call["route_id"]
                for call in lost_read_transport.calls
                if call["route_id"].startswith("command.")
            ],
            ["command.deployment.prepare"],
        )

        class MalformedPlanActivityTransport(ScriptedTransport):
            def __init__(self, *, malformed: bool) -> None:
                super().__init__()
                self.malformed = malformed

            def call(self, route_id, *, path_parameters, payload, credential_role):
                response = super().call(
                    route_id,
                    path_parameters=path_parameters,
                    payload=payload,
                    credential_role=credential_role,
                )
                if route_id == "read.plan-detail" and self.malformed:
                    response["plan"]["payload"]["activities"][0]["operation"] = {
                        "kind": "create-node"
                    }
                return response

        malformed_prepare_transport = MalformedPlanActivityTransport(malformed=True)
        malformed_prepare_client = self.client(
            malformed_prepare_transport,
            state="malformed-prepare-state",
        )
        malformed_prepare = malformed_prepare_client.plan(self.desired_path)
        self.assertEqual(malformed_prepare.status, "attention-required")
        self.assertEqual(malformed_prepare.next_public_read, "read.plan-detail")
        self.assertTrue(
            (
                malformed_prepare_client.journal.root
                / f"{malformed_prepare.operation_ref}.json"
            ).exists()
        )
        self.assertEqual(
            [
                call["route_id"]
                for call in malformed_prepare_transport.calls
                if call["route_id"].startswith("command.")
            ],
            ["command.deployment.prepare"],
        )

        malformed_status_transport = MalformedPlanActivityTransport(malformed=False)
        malformed_status_client = self.client(
            malformed_status_transport,
            state="malformed-status-state",
        )
        malformed_status_plan = malformed_status_client.plan(self.desired_path)
        malformed_status_transport.malformed = True
        calls_before_malformed_status = len(malformed_status_transport.calls)
        malformed_status = malformed_status_client.status(
            malformed_status_plan.operation_ref
        )
        self.assertEqual(malformed_status.status, "attention-required")
        self.assertEqual(malformed_status.next_public_read, "read.plan-detail")
        self.assertTrue(
            all(
                call["route_id"].startswith("read.")
                for call in malformed_status_transport.calls[
                    calls_before_malformed_status:
                ]
            )
        )

    def test_lost_advancement_preserves_succeeded_execution_and_pending_intent(self) -> None:
        self.assert_unverified_advancement("lost")

    def test_invalid_advancement_preserves_succeeded_execution_and_pending_intent(self) -> None:
        self.assert_unverified_advancement("invalid")

    def test_advancement_authorization_refusal_preserves_existing_error_and_journal(self) -> None:
        self.assert_unverified_advancement("denied")

    def assert_unverified_advancement(self, outcome):
        from control_plane_kit_servers_cpk_server.client import ClientAuthorizationError, ClientTransportError

        snapshots = []
        authorization_error = ClientAuthorizationError()

        class LostAdvancementTransport(ScriptedTransport):
            def call(self, route_id, **arguments):
                if route_id == "command.graph.advance-current":
                    self.calls.append({"route_id": route_id, **arguments})
                    snapshots.append(client.journal.read(planned.operation_ref))
                    if outcome == "invalid":
                        return {"run_id": "foreign-run-canary"}
                    if outcome == "denied":
                        raise authorization_error
                    raise ClientTransportError()
                return super().call(route_id, **arguments)

        transport = LostAdvancementTransport()
        client = self.client(transport)
        planned = client.plan(self.desired_path)
        if outcome == "denied":
            with self.assertRaises(ClientAuthorizationError) as captured:
                client.apply(planned.operation_ref, execute_plan="plan-a", approve_plan="plan-a")
            self.assertIs(captured.exception, authorization_error)
            self.assertEqual(len(snapshots), 1)
            self.assertEqual(client.journal.read(planned.operation_ref), snapshots[0])
            self.assertFalse(transport.advanced)
            return
        result = client.apply(planned.operation_ref, execute_plan="plan-a", approve_plan="plan-a")

        self.assertEqual(result.execution, "succeeded")
        self.assertEqual(result.advancement, "unverified")
        self.assertEqual(result.status, "attention-required")
        self.assertEqual(result.exit_code, 4)
        self.assertEqual(len(snapshots), 1, "one apply must not redispatch an uncertain advancement")
        before = snapshots[0]
        after = client.journal.read(planned.operation_ref)
        self.assertEqual(before["phase"], "executed")
        self.assertEqual(after["phase"], "executed")
        for name in ("pending_request", "request_history", "coordinates"):
            self.assertEqual(json.dumps(after[name], sort_keys=True, separators=(",", ":")),
                json.dumps(before[name], sort_keys=True, separators=(",", ":")))
        self.assertEqual(after["pending_request"]["route_id"], "command.graph.advance-current")
        self.assertEqual(after["last_result"], result.descriptor())
        self.assertFalse(transport.advanced)

    def test_advancement_diagnostic_crosses_authenticated_http_and_reloaded_journal(self) -> None:
        from types import SimpleNamespace
        from urllib.error import HTTPError
        from urllib.parse import urlsplit
        from fastapi.testclient import TestClient
        from control_plane_kit_core.operations import ControlPlaneServiceRole
        from control_plane_kit_operations.advancement import CurrentGraphAdvancementFailure
        from control_plane_kit_operations.cpk_server import CpkServerAdvancementFailure
        from control_plane_kit_servers_cpk_server import server
        from control_plane_kit_servers_cpk_server.client import TopologyClient, JournalError
        from control_plane_kit_servers_cpk_server.client import cli
        from control_plane_kit_servers_cpk_server.client.transport import PublicHttpTransport
        from cpk_http_host_fixtures import fixture
        from test_http_mcp_boundaries import DeterministicVerifier, RecordingService

        failures = []
        class FailingLifecycle:
            def handle(self, request):
                diagnostic = CurrentGraphAdvancementFailure("publication", "internal-error",
                    request.path_parameters["workspace_id"], request.path_parameters["run_id"],
                    request.payload["plan_id"], request.payload["idempotency_key"])
                failures.append(diagnostic.descriptor())
                raise CpkServerAdvancementFailure(diagnostic)

        config = server.CpkServerBootstrapConfiguration.from_environment({
            "CPK_SERVER_MODE": "execution-capable", "CPK_CONTROL_AUTH_CONFIGURED": "true",
            "CPK_PORT": "8080", "CPK_RUNTIME_INTERPRETERS": "none",
            **{f"CPK_{store}_DATABASE_URL": "postgres://fixture:fixture@database.invalid/db"
               for store in ("WORKPLACE", "ACTIVITY_HISTORY", "OBSERVER_STATE", "GRAPH_TOPOLOGY")},
        })
        verifier = DeterministicVerifier()
        services = {role: RecordingService(role.value) for role in ControlPlaneServiceRole}
        services[ControlPlaneServiceRole.LIFECYCLE] = FailingLifecycle()
        with patch.object(server, "_operations_application", return_value=server.CpkServerOperationsApplication(
                services)):
            app = server.create_app(config, verifier, control=fixture().config, clock=lambda: 150)
        snapshots = []
        class HttpAdvancement(ScriptedTransport):
            allow_advance = False
            execution_succeeded = False
            def call(self, route_id, **arguments):
                if route_id == "command.graph.advance-current" and not self.allow_advance:
                    self.calls.append({"route_id": route_id, **arguments})
                    snapshots.append(client.journal.read(planned.operation_ref))
                    return http.call(route_id, **arguments)
                response = super().call(route_id, **arguments)
                if route_id == "command.deployment.execute":
                    self.execution_succeeded = response["run_status"] == "succeeded"
                if route_id == "read.plan-runs" and self.execution_succeeded:
                    response["items"][0]["status"] = "succeeded"
                return response
        transport = HttpAdvancement()
        client = self.client(transport)
        for credential in client.profile.credentials.values():
            credential.write_text("valid-token", encoding="ascii")
            credential.chmod(0o600)
        http = PublicHttpTransport(client.profile)
        planned = client.plan(self.desired_path)
        bodies = []
        def open_request(request, *, timeout):
            parts = urlsplit(request.full_url)
            response = web.request(request.get_method(), parts.path,
                headers=dict(request.header_items()), content=request.data)
            body = io.BytesIO(response.content)
            bodies.append(body)
            if response.status_code >= 400:
                raise HTTPError(request.full_url, response.status_code, "private-error-canary", None, body)
            return body
        with TestClient(app) as web, patch.object(http, "_opener", SimpleNamespace(open=open_request)):
            result = client.apply(planned.operation_ref, execute_plan="plan-a", approve_plan="plan-a")
        self.assertEqual(len(failures), 1)
        self.assertEqual(verifier.credentials, [b"valid-token"])
        self.assertTrue(all(body.closed for body in bodies))
        self.assertEqual((result.execution, result.advancement, result.http_status), ("succeeded", "unverified", 500))
        self.assertEqual(result.diagnostic, failures[0])
        saved = client.journal.read(planned.operation_ref)
        self.assertEqual(saved["last_result"], result.descriptor())
        for field in ("phase", "pending_request", "coordinates", "request_history"):
            self.assertEqual(saved[field], snapshots[0][field])
        self.assertNotIn("diagnostic", snapshots[0]["last_result"])
        serialized = json.dumps(saved)
        for secret in ("valid-token", "private-error-canary"):
            self.assertNotIn(secret, serialized)
        before_calls = len(transport.calls)
        reconstructed = TopologyClient(client.profile, transport=transport)
        observed = reconstructed.status(planned.operation_ref)
        self.assertEqual((observed.execution, observed.advancement), ("succeeded", "unverified"))
        self.assertEqual((observed.http_status, observed.diagnostic), (500, failures[0]))
        self.assertFalse(any(call["route_id"].startswith("command.") for call in transport.calls[before_calls:]))
        self.assertEqual(client.journal.read(planned.operation_ref), saved)
        tampered = json.loads(serialized)
        tampered["last_result"]["diagnostic"]["correlation"]["idempotency_key"] = "foreign-request"
        with self.assertRaises(JournalError):
            client.journal.write(planned.operation_ref, tampered)
        journal_path = client.profile.state_directory / "invocations" / (planned.operation_ref + ".json")
        original = journal_path.read_bytes()
        try:
            journal_path.write_text(json.dumps(tampered))
            with self.assertRaises(JournalError):
                client.journal.read(planned.operation_ref)
        finally:
            journal_path.write_bytes(original)
        for as_json in (False, True):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                cli._render(result, json_output=as_json)
            if as_json:
                self.assertEqual(json.loads(output.getvalue()), result.descriptor())
            else:
                self.assertIn("HTTP status: 500", output.getvalue())
                self.assertIn("publication / internal-error / unverified", output.getvalue())
        transport.allow_advance = True
        completed = reconstructed.apply(planned.operation_ref, execute_plan="plan-a")
        self.assertEqual((completed.execution, completed.advancement), ("succeeded", "advanced"))
        final = client.journal.read(planned.operation_ref)
        self.assertIsNone(final["pending_request"])
        self.assertNotIn("diagnostic", final["last_result"])
        self.assertNotIn("http_status", final["last_result"])
        self.assertEqual(sum(call["route_id"] == "command.graph.advance-current" for call in transport.calls), 2)

    def test_advancement_http_evidence_is_bounded_closed_and_request_bound(self) -> None:
        from types import SimpleNamespace
        from urllib.error import HTTPError
        from control_plane_kit_servers_cpk_server.client.transport import (
            PublicHttpTransport, ClientTransportError, ClientAuthorizationError,
        )
        profile = self.profile()
        profile.credentials["worker"].write_text("worker-canary")
        profile.credentials["worker"].chmod(0o600)
        transport = PublicHttpTransport(profile)
        correlation = {"workspace_id": "workspace-a", "run_id": "run-a", "plan_id": "plan-a", "idempotency_key": "key-a"}
        diagnostic = {"stage": "publication", "reason": "internal-error", "acceptance": "unverified", "correlation": correlation}
        def wire(value):
            return json.dumps({"error": {"status": 500, "message": "application service failed", "diagnostic": value}}).encode()
        valid = wire(diagnostic)
        cases = [("valid", valid, 500, True), ("malformed", b"not-json", 500, False),
            ("truncated", valid[:-1], 500, False), ("oversized", valid + b" " * 8192, 500, False),
            ("duplicate", valid.replace(b'"stage":', b'"stage":"unknown","stage":'), 500, False),
            ("extra", wire({**diagnostic, "private": "body-canary"}), 500, False),
            ("category", wire({**diagnostic, "reason": "body-canary"}), 500, False),
            ("recursive", b"[" * 2000 + b"]" * 2000, 500, False),
            ("wrong-status", valid, 503, False), ("bool-status", valid, True, False),
            ("unreadable", valid, 500, False), ("close-failure", valid, 500, False),
            ("other-route", valid, 500, False),
            ("denied", valid, 403, False), ("unauthenticated", valid, 401, False)]
        blocker = {"request_id": "req-older", "run_id": "run-older", "next_action": "inspect-run-history"}
        conflict = {**diagnostic, "reason": "conflict", "blocker": blocker}
        cases.append(("blocker", wire(conflict), 500, True))
        for label, bad in (
            ("same-run", {"run_id": correlation["run_id"]}),
            ("oversized-id", {"request_id": "a" * 201}),
            ("unsafe-id", {"run_id": "run\ncanary"}),
            ("wrong-action", {"next_action": "retry"}),
            ("extra-blocker-key", {"private": "body-canary"}),
        ):
            cases.append((label, wire({**conflict, "blocker": {**blocker, **bad}}), 500, False))
        cases.append(("wrong-reason", wire({**diagnostic, "blocker": blocker}), 500, False))
        for key in correlation:
            cases.append((key, wire({**diagnostic, "correlation": {**correlation, key: "foreign-canary"}}), 500, False))
        class Body(io.BytesIO):
            def read(self, size=-1):
                reads.append(size)
                if name == "unreadable":
                    raise OSError("private-read-canary")
                return super().read(size)
            def close(self):
                if self.closed:
                    return
                super().close()
                if name == "close-failure":
                    raise OSError("private-close-canary")
        for name, raw, status, accepted in cases:
            with self.subTest(name=name):
                reads = []
                body = Body(raw)
                def refuse(request, *, timeout):
                    raise HTTPError(request.full_url, status, "private-error-canary", None, body)
                with patch.object(transport, "_opener", SimpleNamespace(open=refuse)), self.assertRaises(ClientTransportError) as captured:
                    transport.call("read.workspace" if name == "other-route" else "command.graph.advance-current", path_parameters={"workspace_id": "workspace-a", "run_id": "run-a"},
                        payload={"plan_id": "plan-a", "idempotency_key": "key-a"}, credential_role="worker")
                self.assertTrue(body.closed)
                self.assertEqual(reads, [] if status in (True, 401, 403) or name == "other-route" else [8193])
                self.assertIsNone(captured.exception.__context__)
                self.assertEqual(isinstance(captured.exception, ClientAuthorizationError), status in (401, 403))
                self.assertEqual(captured.exception.http_status, None if status in (True, 401, 403) else status)
                expected = conflict if name == "blocker" else diagnostic
                self.assertEqual(captured.exception.diagnostic, expected if accepted else None)
                self.assertNotIn("canary", str(captured.exception))

    def test_injected_transport_diagnostic_is_rebound_before_journal_storage(self) -> None:
        from control_plane_kit_servers_cpk_server.client import ClientTransportError
        class UnboundTransport(ScriptedTransport):
            def call(self, route_id, **arguments):
                if route_id == "command.graph.advance-current":
                    failure = ClientTransportError(http_status=503)
                    failure.diagnostic = {"stage": "publication", "reason": "internal-error", "acceptance": "unverified",
                        "correlation": {"workspace_id": "foreign-canary", "run_id": "run-a",
                            "plan_id": "plan-a", "idempotency_key": arguments["payload"]["idempotency_key"]}}
                    raise failure
                return super().call(route_id, **arguments)
        client = self.client(UnboundTransport())
        planned = client.plan(self.desired_path)
        result = client.apply(planned.operation_ref, execute_plan="plan-a", approve_plan="plan-a")
        self.assertEqual((result.execution, result.advancement, result.http_status), ("succeeded", "unverified", 503))
        self.assertIsNone(result.diagnostic)
        self.assertNotIn("foreign-canary", json.dumps(client.journal.read(planned.operation_ref)))

    def test_advancement_attention_save_failure_is_bounded_without_retry(self) -> None:
        import os
        from control_plane_kit_servers_cpk_server.client import ClientTransportError
        from control_plane_kit_servers_cpk_server.client.journal import JournalError

        for after_replace in (False, True):
            with self.subTest(after_replace=after_replace):
                snapshots = []
                saves = []

                class LostAdvancementTransport(ScriptedTransport):
                    def call(self, route_id, **arguments):
                        if route_id == "command.graph.advance-current":
                            self.calls.append({"route_id": route_id, **arguments})
                            snapshots.append(client.journal.read(planned.operation_ref))
                            raise ClientTransportError()
                        return super().call(route_id, **arguments)

                transport = LostAdvancementTransport()
                client = self.client(transport, state=f"save-failure-{after_replace}")
                planned = client.plan(self.desired_path)
                write = client.journal.write
                replace_file, fsync = os.replace, os.fsync

                def fail_attention_save(operation_ref, value):
                    if value["last_result"]["status"] != "attention-required":
                        return write(operation_ref, value)
                    saves.append(operation_ref)
                    if not after_replace:
                        raise OSError("private-save-canary")
                    replaced = False

                    def mark_replace(*args, **kwargs):
                        nonlocal replaced
                        replace_file(*args, **kwargs)
                        replaced = True

                    def fail_directory_sync(descriptor):
                        if replaced:
                            raise OSError("private-directory-sync-canary")
                        return fsync(descriptor)

                    with patch("os.replace", side_effect=mark_replace), patch("os.fsync", side_effect=fail_directory_sync):
                        return write(operation_ref, value)

                with patch.object(client.journal, "write", side_effect=fail_attention_save):
                    with self.assertRaises(JournalError) as captured:
                        client.apply(planned.operation_ref, execute_plan="plan-a", approve_plan="plan-a")
                self.assertEqual(str(captured.exception),
                    "advancement and journal persistence could not be verified")
                self.assertIsNone(captured.exception.__cause__)
                self.assertEqual(saves, [planned.operation_ref])
                self.assertEqual(len(snapshots), 1)
                before, after = snapshots[0], client.journal.read(planned.operation_ref)
                for name in ("phase", "pending_request", "request_history", "coordinates"):
                    self.assertEqual(after[name], before[name])
                if after_replace:
                    self.assertEqual(after["last_result"]["execution"], "succeeded")
                    self.assertEqual(after["last_result"]["advancement"], "unverified")
                else:
                    self.assertEqual(after["last_result"], before["last_result"])
                self.assertFalse(transport.advanced)

    def test_unresolved_dispatch_is_unverified_attention_with_nonzero_exit(self) -> None:
        from control_plane_kit_servers_cpk_server.client import ClientTransportError

        class LostExecuteTransport(ScriptedTransport):
            def __init__(self) -> None:
                super().__init__()
                self.lost = False

            def call(self, route_id, **arguments):
                if route_id == "command.deployment.execute" and not self.lost:
                    self.lost = True
                    self.calls.append({"route_id": route_id, **arguments})
                    raise ClientTransportError()
                return super().call(route_id, **arguments)

        transport = LostExecuteTransport()
        client = self.client(transport)
        planned = client.plan(self.desired_path)

        result = client.apply(
            planned.operation_ref,
            execute_plan="plan-a",
            approve_plan="plan-a",
        )

        self.assertEqual(result.status, "attention-required")
        self.assertEqual(result.execution, "unverified")
        self.assertEqual(result.advancement, "not-attempted")
        self.assertEqual(result.next_public_read, "read.run-events")
        self.assertEqual(result.exit_code, 4)
        self.assertFalse(
            any(
                call["route_id"] == "command.graph.advance-current"
                for call in transport.calls
            )
        )
        calls_before_resume = len(transport.calls)
        resumed = client.apply(
            planned.operation_ref,
            execute_plan="plan-a",
        )
        resumed_calls = transport.calls[calls_before_resume:]
        replay_index = next(
            index
            for index, call in enumerate(resumed_calls)
            if call["route_id"] == "command.deployment.execute"
        )
        self.assertEqual(resumed.status, "converged")
        self.assertTrue(
            any(
                call["route_id"] == "read.plan-runs"
                for call in resumed_calls[:replay_index]
            )
        )
        self.assertTrue(
            any(
                call["route_id"] == "read.run-events"
                for call in resumed_calls[:replay_index]
            )
        )

        in_flight_transport = ScriptedTransport(attention_status="in-flight")
        in_flight_client = self.client(in_flight_transport, state="in-flight-state")
        in_flight_plan = in_flight_client.plan(self.desired_path)
        in_flight = in_flight_client.apply(
            in_flight_plan.operation_ref,
            execute_plan="plan-a",
            approve_plan="plan-a",
        )
        self.assertEqual(in_flight.status, "attention-required")
        self.assertEqual(in_flight.execution, "running")
        self.assertNotEqual(in_flight.execution, "in-flight")

        for name, transport_type in (
            ("workspace-after-execute", LostWorkspaceAfterExecuteTransport),
            ("current-after-advance", LostCurrentAfterAdvanceTransport),
        ):
            with self.subTest(readback=name):
                readback_transport = transport_type()
                readback_client = self.client(
                    readback_transport,
                    state=f"{name}-state",
                )
                readback_plan = readback_client.plan(self.desired_path)
                readback = readback_client.apply(
                    readback_plan.operation_ref,
                    execute_plan="plan-a",
                    approve_plan="plan-a",
                )
                self.assertEqual(readback.status, "attention-required")
                self.assertEqual(readback.execution, "succeeded")
                self.assertEqual(readback.advancement, "unverified")
                self.assertEqual(readback.next_public_read, "read.current-graph")

    def test_status_reads_truth_during_writer_lock_and_never_rebinds_target(self) -> None:
        from control_plane_kit_servers_cpk_server.client import JournalError, TopologyClient

        transport = ScriptedTransport(destructive=True)
        client = self.client(transport)
        planned = client.plan(self.desired_path)
        journal_path = client.journal.root / f"{planned.operation_ref}.json"
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal["last_result"]["changes"][0]["operation"] = "create-node"
        journal["last_result"]["required_scope"] = "plan:approve"
        journal["last_result"]["destructive"] = False
        journal_path.write_text(json.dumps(journal), encoding="utf-8")
        calls_before = len(transport.calls)

        with client.journal.mutation_lock(planned.operation_ref):
            status = client.status(planned.operation_ref)
            with self.assertRaises(JournalError):
                with client.journal.mutation_lock(planned.operation_ref):
                    pass

        mismatched = TopologyClient(
            self.profile(endpoint="https://other.example"),
            transport=transport,
            journal=client.journal,
        )
        with self.assertRaises(JournalError):
            mismatched.status(planned.operation_ref)

        self.assertEqual(status.status, "planned")
        self.assertEqual(status.changes[0]["operation"], "delete-node")
        self.assertEqual(status.required_scope, "plan:approve-destructive")
        self.assertIs(status.destructive, True)
        status_calls = transport.calls[calls_before:]
        self.assertTrue(status_calls)
        self.assertTrue(all(call["route_id"].startswith("read.") for call in status_calls))

    def test_journal_lock_paths_bounds_secrets_and_unresolved_retention(self) -> None:
        from control_plane_kit_servers_cpk_server.client import JournalError

        transport = ScriptedTransport(lose_prepare_once=True)
        client = self.client(transport)
        unresolved = client.plan(self.desired_path)
        journal_path = (
            client.journal.root / f"{unresolved.operation_ref}.json"
        )
        raw = journal_path.read_text(encoding="utf-8")
        document = json.loads(raw)

        semantic_corruption = dict(document)
        semantic_corruption["phase"] = "converged"
        semantic_corruption["pending_request"] = None
        journal_path.write_text(json.dumps(semantic_corruption), encoding="utf-8")
        calls_before_corruption = tuple(transport.calls)
        with self.assertRaises(JournalError):
            client.status(unresolved.operation_ref)
        self.assertEqual(tuple(transport.calls), calls_before_corruption)
        journal_path.write_text(raw, encoding="utf-8")

        self.assertNotIn("Hello", raw)
        self.assertNotIn("secret://hello/token", raw)
        self.assertEqual(document["desired"]["sha256"], _sha256(self.desired_path))
        self.assertIsNotNone(document["pending_request"])
        self.assertTrue(journal_path.exists())
        partial = journal_path.with_suffix(".json.part")
        partial.symlink_to(self.desired_path)
        with self.assertRaises(JournalError):
            client.journal.write(unresolved.operation_ref, document)
        self.assertTrue(partial.is_symlink())
        partial.unlink()
        oversized = dict(document)
        oversized["last_result"] = {"value": "x" * 1_048_576}
        with self.assertRaises(JournalError):
            client.journal.write(unresolved.operation_ref, oversized)
        self._assert_profile_and_cli_contract()
        journal_path.write_text("{", encoding="utf-8")
        with self.assertRaises(JournalError):
            client.status(unresolved.operation_ref)


def _sha256(path: Path) -> str:
    from hashlib import sha256

    return sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    unittest.main()
