import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DockerWitnessDaemonTests(unittest.TestCase):
    def preflight(self, endpoint="unix:///var/run/docker.sock", context="default",
                  daemon="witness-daemon", **overrides):
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith("DOCKER_")}
        environment.update(WITNESS_ENDPOINT=endpoint, WITNESS_CONTEXT=context,
                           WITNESS_DAEMON=daemon, **overrides)
        with tempfile.TemporaryDirectory() as directory:
            calls = Path(directory) / "calls"
            environment["WITNESS_CALLS"] = str(calls)
            result = subprocess.run(
                ["sh", "-ec", '''
docker() {
    printf '%s\n' "$*" >> "$WITNESS_CALLS"
    case "$*" in
      'context show') printf '%s\n' "$WITNESS_CONTEXT" ;;
      "context inspect $WITNESS_CONTEXT --format {{.Endpoints.docker.Host}}")
        printf '%s\n' "$WITNESS_ENDPOINT" ;;
      'info --format {{.ID}}') printf '%s\n' "$WITNESS_DAEMON" ;;
      *) return 1 ;;
    esac
}
. "$1"
docker_witness_daemon
printf '%s\n' "$DOCKER_CONTEXT" "$image_witness_daemon"
''', "witness-test", str(ROOT / "scripts/docker_witness_daemon.sh")],
                env=environment, text=True, capture_output=True, check=False,
            )
            return result, calls.read_text() if calls.exists() else ""

    def test_linux_and_desktop_contexts_preserve_daemon_identity(self):
        for context, endpoint in (
            ("default", "unix:///var/run/docker.sock"),
            ("desktop-linux", "unix:///Users/test/.docker/run/docker.sock"),
        ):
            with self.subTest(context=context):
                result, calls = self.preflight(endpoint, context, DOCKER_CONTEXT=context)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"{context}\nwitness-daemon\n")
                self.assertIn(f"context inspect {context} --format", calls)
                self.assertIn("info --format {{.ID}}", calls)

    def test_remote_and_missing_endpoints_refuse_before_daemon_read(self):
        for endpoint in ("tcp://host:2376", "ssh://host", "npipe:////./pipe/docker_engine",
                         "", "unix:///", "unix://relative"):
            with self.subTest(endpoint=endpoint):
                result, calls = self.preflight(endpoint)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("info --format", calls)

    def test_endpoint_and_tls_overrides_refuse_before_cli_calls(self):
        for key, value in (("DOCKER_HOST", "unix:///another.sock"),
                           ("DOCKER_HOST", "tcp://host:2376"), ("DOCKER_TLS", "1"),
                           ("DOCKER_TLS_VERIFY", "1"), ("DOCKER_CERT_PATH", "/certs")):
            with self.subTest(key=key, value=value):
                result, calls = self.preflight(DOCKER_CONTEXT="desktop-linux", **{key: value})
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertEqual(calls, "")

    def test_missing_context_or_daemon_identity_refuses(self):
        for values in ({"context": ""}, {"daemon": ""}):
            with self.subTest(values=values):
                result, _ = self.preflight(**values)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")


class DockerHarnessTests(unittest.TestCase):
    def test_residue_comparison_observes_additions_losses_and_failed_reads(self):
        audit = ROOT / "scripts/docker_residue_audit.sh"
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            docker = work / "docker"
            docker.write_text("""#!/bin/sh
set -eu
case "$1:$2" in
  info:--format) echo daemon-a ;;
  ps:-a) printf '%s' "$CONTAINERS" ;;
  network:ls) [ "$NETWORKS" != unavailable ] || exit 19; printf '%s' "$NETWORKS" ;;
  volume:ls) printf '%s' "$VOLUMES" ;;
  volume:inspect)
    [ -n "$CREATED" ] || exit 17
    printf '%s|local|%s|control-plane-kit-servers\\n' "$5" "$CREATED" ;;
  run:--rm) : > "$REFUSED_PHASE"; exit 23 ;;
  *) exit 78 ;;
esac
""")
            docker.chmod(0o700)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ["PATH"],
                       CONTAINERS="container-a\ncontainer-b", NETWORKS="network-a",
                       VOLUMES="volume-a", CREATED="2026-01-01T00:00:00Z",
                       REFUSED_PHASE=str(work / "phase-started"))

            def run(*args, script=audit, **overrides):
                return subprocess.run(["sh", str(script), *args], env={**env, **overrides},
                                      cwd=ROOT, capture_output=True, text=True)

            baseline = work / "baseline"
            captured = run("--capture")
            self.assertEqual(captured.returncode, 0, captured.stderr)
            baseline.write_text(captured.stdout)
            def compare(**changes):
                return run("--compare", str(baseline), **changes)

            self.assertEqual(compare(CONTAINERS="container-b\ncontainer-a").returncode, 0)
            for changes, marker in (({"CONTAINERS": env["CONTAINERS"]+"\ncontainer-c"}, "+container container-c"),
                                    ({"NETWORKS": ""}, "-network network-a"),
                                    ({"CREATED": "later"}, "+volume volume-a|local|later")):
                result = compare(**changes)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(marker, result.stderr)
            self.assertNotEqual(compare(CREATED="").returncode, 0)
            self.assertNotEqual(compare(NETWORKS="unavailable").returncode, 0)
            self.assertEqual(run("--capture", NETWORKS="unavailable").stdout, "")
            self.assertNotEqual(run().returncode, 0)
            self.assertEqual(run(CONTAINERS="", NETWORKS="", VOLUMES="").returncode, 0)

            # A full run ignores an inherited baseline and keeps a failed phase's status.
            result = run(script=ROOT/"test.sh", GATE_RESIDUE_BASELINE=str(work/"untrusted"))
            self.assertEqual(result.returncode, 23, result.stderr)
            self.assertIn("Docker residue audit passed", result.stdout)
            self.assertTrue((work/"phase-started").is_file())

    def test_sample_cleanup_uncertainty_does_not_skip_independent_owned_cleanup(self):
        # Execute the maintained smoke's real cleanup functions with failed
        # Docker observations. No runtime effect or alternate harness is used.
        definitions = (ROOT / "scripts/cpk_server_image_smoke.sh").read_text().split("trap finish EXIT",1)[0]
        commands = r'''
NETWORK=witness-network
CONTROL_RECORDS="$WITNESS_RECORDS"
SAMPLE_HELPER=helper-id
CONTAINER=cpk-id
POSTGRES_CONTAINER=postgres-id
docker() {
    printf '%s\n' "$*" >> "$WITNESS_CALLS"
    case "$*" in
      'container ls -aq --no-trunc --filter id=helper-id')
        [ ! -f "$WITNESS_REMOVED" ] || return 9
        printf '%s\n' helper-id ;;
      inspect*)
        if [ "$WITNESS_MODE" = foreign ]; then printf '%s\n' foreign-run
        else printf '%s\n' witness-network; fi ;;
      'rm -f helper-id') : > "$WITNESS_REMOVED" ;;
      *) return 0 ;;
    esac
}
rm() {
    if [ "$WITNESS_MODE" = unlink ] && [ "$2" = "$WITNESS_RECORDS/surface.headers" ]; then return 7; fi
    command rm "$@"
}
if cleanup; then status=0; else status=$?; fi
printf 'cleanup-status=%s\n' "$status"
if cleanup_control_fixture; then status=0; else status=$?; fi
printf 'control-status=%s\n' "$status"
'''
        for mode in ("post-removal-observation-failure", "foreign", "unlink"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                calls = Path(directory) / "calls"
                records = Path(directory) / "records"
                records.mkdir()
                for name in ("surface.headers", "health.headers"):
                    (records/name).write_text("synthetic-bearer-do-not-print")
                (records/"sample.prepared").write_text("public marker")
                environment = dict(os.environ, CPK_SERVER_SMOKE_PROFILE="wrapped-source",
                    CPK_SERVERS_TEST_IMAGE="fixture-controller", WITNESS_MODE=mode,
                    WITNESS_CALLS=str(calls), WITNESS_REMOVED=str(Path(directory)/"removed"),
                    WITNESS_RECORDS=str(records))
                result = subprocess.run(["sh","-c",definitions + commands],cwd=ROOT,
                    env=environment,text=True,capture_output=True,check=False)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(result.stdout,"cleanup-status=1\ncontrol-status=1\n")
                self.assertIn("helper cleanup uncertain",result.stderr)
                self.assertNotIn("synthetic-bearer-do-not-print",result.stdout+result.stderr)
                self.assertTrue((records/"sample.prepared").is_file())
                if mode == "unlink":
                    self.assertIn("credential cleanup incomplete",result.stderr)
                else:
                    self.assertFalse((records/"surface.headers").exists())
                    self.assertFalse((records/"health.headers").exists())
                observed = calls.read_text().splitlines()
                self.assertIn("rm -f cpk-id",observed)
                self.assertIn("rm -f postgres-id",observed)
                self.assertIn("network rm witness-network",observed)
                if mode == "foreign":
                    self.assertNotIn("rm -f helper-id",observed)

    def test_test_sh_is_docker_first_and_avoids_broad_cleanup(self) -> None:
        test_sh = (ROOT / "test.sh").read_text(encoding="utf-8")

        self.assertIn("docker build", test_sh)
        self.assertIn("docker run", test_sh)
        self.assertIn("scripts/docker_residue_audit.sh", test_sh)
        self.assertIn("scripts/apply_coordinates.py --check", test_sh)
        self.assertIn("/test-support/package_integrity.py", test_sh)
        self.assertIn("CPK_SERVER_BUILD_IMAGE=1", test_sh)
        self.assertIn('"$POLICY_IMAGE"', test_sh)
        self.assertIn("sh -c 'cd /test-support", test_sh)
        self.assertNotIn("docker system prune", test_sh)
        self.assertNotIn("docker volume prune", test_sh)

    def test_test_image_runs_unittest_and_product_image_lane(self) -> None:
        dockerfile = (ROOT / "Dockerfile.test").read_text(encoding="utf-8")
        runner = (ROOT / "scripts" / "run_all_tests.py").read_text(encoding="utf-8")

        self.assertIn("python:3.12-slim", dockerfile)
        self.assertIn("python", dockerfile)
        self.assertIn("scripts/run_all_tests.py", dockerfile)
        self.assertIn("COPY products ./products", dockerfile)
        self.assertIn("unittest", runner)
        self.assertIn("def product_test_roots", runner)
        self.assertIn('path / "tests"', runner)
        self.assertIn("product test package is missing", runner)
        self.assertIn("scripts/apply_coordinates.py", runner)
        self.assertIn("compileall", runner)
        self.assertIn("product_image_lane.py", runner)

    def test_product_image_lane_reports_cpk_server_image_definition(self) -> None:
        result = subprocess.run(
            [
                "python",
                str(ROOT / "scripts" / "product_image_lane.py"),
                "--inventory",
                str(ROOT / "coordination" / "product-inventory.json"),
            ],
            check=True,
            text=True,
            capture_output=True,
        )
        report = json.loads(result.stdout)

        self.assertEqual(report["schema"], "cpk-servers.product-image-lane-report")
        self.assertEqual(
            [product["product_id"] for product in report["products"]],
            [
                "cpk-server",
                "cpk-server-docker",
                "cpk-server-docker-cloudflare",
                "hello-server",
                "http-active-router",
                "http-multiplexer",
                "cpk-local-gateway",
                "cloudflared-connector",
                "postgres-server",
                "secrets-server",
                "managed-website",
                "cloudflared-connector-managed",
            ],
        )
        self.assertEqual(
            report["image_builds"],
            [
                {
                    "product_id": "cpk-server",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/cpk_server/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "cpk-server-docker",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/cpk_server/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "cpk-server-docker-cloudflare",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/cpk_server/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "hello-server",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/hello_server/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "http-active-router",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/http_active_router/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "http-multiplexer",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/http_multiplexer/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "cpk-local-gateway",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/cpk_local_gateway/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "cloudflared-connector",
                    "image_source": "external-oci",
                    "external_image": "docker.io/cloudflare/cloudflared@sha256:6d91c121b803126f7a5344005d17a9324788fc09d305b6e2560ec6040a7ae283",
                    "status": "external-oci-pinned",
                },
                {
                    "product_id": "postgres-server",
                    "image_source": "external-oci",
                    "external_image": "docker.io/library/postgres@sha256:57c72fd2a128e416c7fcc499958864df5301e940bca0a56f58fddf30ffc07777",
                    "status": "external-oci-pinned",
                },
                {
                    "product_id": "secrets-server",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/secrets_server/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "managed-website",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/website_server/Dockerfile",
                    "status": "image-definition-present",
                },
                {
                    "product_id": "cloudflared-connector-managed",
                    "image_source": "local-dockerfile",
                    "dockerfile": "products/cloudflared_connector/Dockerfile.managed",
                    "status": "image-definition-present",
                },
            ],
        )
        self.assertEqual(report["status"], "product-image-definitions-present")


    def test_publish_product_image_workflow_is_per_product_and_uses_ghcr(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "publish-product-image.yml").read_text(
            encoding="utf-8"
        )
        script = (ROOT / "scripts" / "publish_product_image.sh").read_text(
            encoding="utf-8"
        )

        self.assertIn("workflow_dispatch", workflow)
        self.assertIn("packages: write", workflow)
        self.assertIn("scripts/publish_product_image.sh", workflow)
        self.assertIn("ghcr.io", script)
        self.assertIn("products/cpk_server/Dockerfile", script)
        self.assertIn("products/hello_server/Dockerfile", script)
        self.assertIn("products/http_active_router/Dockerfile", script)
        self.assertIn("products/http_multiplexer/Dockerfile", script)
        self.assertIn("products/cpk_local_gateway/Dockerfile", script)
        self.assertIn("products/secrets_server/Dockerfile", script)
        self.assertIn("unsupported product id", script)
        self.assertIn('docker run --rm', script)
        self.assertIn('-v "$ROOT:/source:ro"', script)
        self.assertNotIn("\nPYTHONPATH=src python3 ", script)
        self.assertNotIn("docker system prune", script)
        self.assertNotIn("docker volume prune", script)

    def test_residue_audit_filters_only_owned_resources(self) -> None:
        audit = (ROOT / "scripts" / "docker_residue_audit.sh").read_text(encoding="utf-8")

        self.assertIn("org.openj92.project=control-plane-kit-servers", audit)
        self.assertIn("docker ps", audit)
        self.assertIn("docker network ls", audit)
        self.assertIn("docker volume ls", audit)
        self.assertNotIn("docker rm", audit)
        self.assertNotIn("docker volume rm", audit)
        self.assertNotIn("prune", audit)
        self.assertIn("Pottery Factory", audit)

    def test_github_actions_run_authoritative_gate_for_every_pull_request(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("  push:\n    branches:\n      - main\n", workflow)
        self.assertNotIn("      - develop", workflow.splitlines())
        self.assertIn("  workflow_dispatch:", workflow.splitlines())
        self.assertIn("pull_request:", workflow)
        self.assertNotIn("pull_request:\n    branches:", workflow)
        self.assertIn("packages: read", workflow)
        self.assertIn("docker/login-action@v3", workflow)
        self.assertIn("registry: ghcr.io", workflow)
        self.assertIn("secrets.GITHUB_TOKEN", workflow)
        import yaml
        jobs = yaml.load(workflow, Loader=yaml.BaseLoader)["jobs"]
        steps = jobs["docker-tests"]["steps"]
        login = next(i for i, step in enumerate(steps) if step.get("uses") == "docker/login-action@v3")
        suite = next(i for i, step in enumerate(steps) if step.get("run") == "./test.sh")
        self.assertLess(login, suite)
        for job, command in (("docker-tests", "./test.sh"),
                             ("client-tests", './test.sh --current-mcp-postgres-tests "$RUNNER_TEMP/client-test-inputs"')):
            self.assertEqual(jobs[job]["needs"], "build-test-image")
            run, = (step for step in jobs[job]["steps"] if command in step.get("run", "").splitlines())
            self.assertEqual(run["env"]["CPK_CI_TEST_IMAGE_ID"], "${{ needs.build-test-image.outputs.image }}")
        required = jobs["required-tests"]
        self.assertEqual(required["name"], "control-plane-kit-servers")
        self.assertCountEqual(required["needs"], ["build-test-image", "docker-tests", "client-tests"])
        self.assertIn("always()", required["if"])
        for dependency in required["needs"]:
            self.assertIn("needs." + dependency + ".result", required["steps"][0]["run"])


if __name__ == "__main__":
    unittest.main()
