#!/bin/sh
set -eu

IMAGE="${CPK_SERVERS_TEST_IMAGE:-control-plane-kit-servers-test:local}"
POLICY_IMAGE="${CPK_SERVERS_POLICY_IMAGE:-python:3.14-slim}"
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

cd "$ROOT"

PG_TEST_CASE=
PG_TEST_PATH=
CURRENT_SOURCE=
CURRENT_INTERPRETERS=
COHORT=default
COHORT_IMAGE_ID=
if [ "${1:-}" = --cohort ]; then
  [ "$#" = 7 ] && [ "$3" = --mcp-source-tests ] || exit 2
  case "$2" in grandparent|topology-authoring) COHORT=$2 ;; *) exit 2 ;; esac
  COHORT_CORE=$4 COHORT_OPERATIONS=$5 COHORT_INTERPRETERS_ARCHIVE=$6 COHORT_SDK=$7
  set -- --mcp-source-tests
fi

if [ "${1:-}" = --first-binding-postgres-tests ]; then
  [ "$#" = 5 ] || exit 2
  PG_TEST_CASE=test_first_binding_stops.FirstBindingStopClients
  shift
  set -- --current-mcp-postgres-tests "$@"
fi

case "${1:-}" in
  --signed-handoff-postgres-tests)
    [ "$#" = 4 ] || { echo 'expected Core/Operations, Interpreters and SDK checkouts' >&2; exit 2; }
    POLICY_IMAGE=$(docker image inspect --format '{{.Id}}' "$POLICY_IMAGE")
    ;;
  --management-edge-wrapper-tests)
    [ "$#" = 3 ] && [ "$3" = d77bb45cd9800d9b98b33e0de353ebc8733a3a9f ] || exit 2
    [ "$(git -C "$2" rev-parse --verify "$3^{commit}")" = "$3" ] || exit 2
    CURRENT_SOURCE=$3
    POLICY_IMAGE=$(docker image inspect --format '{{.Id}}' "$POLICY_IMAGE")
    ;;
  --current-mcp-postgres-tests)
    case "$#" in
      2) ;;
      3|5)
        CURRENT_SOURCE=$3
        [ "${#CURRENT_SOURCE}" = 40 ] || exit 2
        [ "$(git -C "$2" rev-parse --verify "$CURRENT_SOURCE^{commit}")" = "$CURRENT_SOURCE" ] || exit 2
        if [ "$#" = 5 ]; then
          CURRENT_INTERPRETERS=$5
          [ "${#CURRENT_INTERPRETERS}" = 40 ] || exit 2
          [ "$(git -C "$4" rev-parse --verify "$CURRENT_INTERPRETERS^{commit}")" = "$CURRENT_INTERPRETERS" ] || exit 2
        fi
        POLICY_IMAGE=$(docker image inspect --format '{{.Id}}' "$POLICY_IMAGE")
        ;;
      *) exit 2 ;;
    esac
    ;;
  --bootstrap-packaged-schema-tests)
    [ "$#" = 1 ] || exit 2
    exec sh scripts/bootstrap_packaged_schema.sh
    ;;
  --build-test-image|--bootstrap-schema-tests|--http-sample-witness-tests)
    [ "$#" = 1 ] || exit 2
    ;;
  --postgres-release-tests|--postgres-published-image|--postgres-source-image)
    exec sh scripts/postgres_artifact_shell.sh "$@"
    ;;
  --managed-connector-controller|--managed-connector-release-tests|--managed-connector-contents)
    exec sh scripts/cloudflared_release_shell.sh "$@"
    ;;
  --managed-connector-candidate)
    exec sh scripts/cloudflared_managed_witness.sh "$@"
    ;;
esac

. ./scripts/root_artifact_shell.sh
root_artifact_selection

case "${1:-}" in
  --build-test-image|--management-edge-wrapper-tests|--signed-handoff-postgres-tests|--current-mcp-postgres-tests|--mcp-source-tests|--bootstrap-schema-tests|--http-sample-witness-tests) ;;
  *)
    # Each full run takes its own baseline. Only the nested image smokes
    # receive it. Scoped commands keep their original cleanup contracts.
    GATE_RESIDUE_BASELINE=$(mktemp)
    if ! sh scripts/docker_residue_audit.sh --capture > "$GATE_RESIDUE_BASELINE"; then
      rm -f "$GATE_RESIDUE_BASELINE"
      echo 'could not capture the initial Docker inventory' >&2
      exit 1
    fi
    finish_gate() {
      gate_status=$?
      trap - 0 INT TERM
      if ! sh scripts/docker_residue_audit.sh --compare "$GATE_RESIDUE_BASELINE"; then
        echo 'final Docker inventory differs or could not be verified' >&2
        [ "$gate_status" != 0 ] || gate_status=1
      fi
      rm -f "$GATE_RESIDUE_BASELINE" || { [ "$gate_status" != 0 ] || gate_status=1; }
      exit "$gate_status"
    }
    trap finish_gate 0
    trap 'exit 130' INT
    trap 'exit 143' TERM
    chmod 400 "$GATE_RESIDUE_BASELINE"
    ;;
esac

docker run --rm \
  -v "$ROOT:/source:ro" \
  -e PYTHONDONTWRITEBYTECODE=1 \
  "$POLICY_IMAGE" \
  sh -c 'cd /source && PYTHONPATH=/source/src python scripts/apply_coordinates.py --check'

docker run --rm \
  -v "$ROOT:/source:ro" \
  -v "$ROOT/test_support:/test-support:ro" \
  -e CPK_PACKAGE_ROOT=/source \
  -e PYTHONDONTWRITEBYTECODE=1 \
  "$POLICY_IMAGE" \
  sh -c 'cd /test-support && python -m unittest discover -s tests -v'

docker run --rm \
  -v "$ROOT:/source:ro" \
  -v "$ROOT/test_support:/test-support:ro" \
  -e PYTHONDONTWRITEBYTECODE=1 \
  "$POLICY_IMAGE" \
  python /test-support/package_integrity.py \
    --package-root /source \
    --source-root src \
    --source-root products \
    --test-root tests \
    --test-root products \
    --gate-file test.sh

if [ "$COHORT" != default ]; then
  [ -z "$(git status --porcelain)" ] || { echo 'cohort requires a committed source checkpoint' >&2; exit 2; }
  CANDIDATE_SOURCE=$(git rev-parse HEAD)
  selection=$(docker run --rm --network none --mount "type=bind,source=$ROOT,target=/source,readonly" \
    --workdir /source "$POLICY_IMAGE" python scripts/test_cohort.py admit-export "$COHORT")
  set -- $selection
  [ "$#" = 6 ] || exit 2
  CORE_REVISION=$1 OPERATIONS_REVISION=$2 INTERPRETERS_REVISION=$3 SDK_REVISION=$4
  INTERPRETERS_ARCHIVE_SHA256=$5 INTERPRETERS_MODULE_TREE=$6
  archive_digest=$(shasum -a 256 "$COHORT_INTERPRETERS_ARCHIVE")
  archive_digest=${archive_digest%% *}
  [ "$archive_digest" = "$INTERPRETERS_ARCHIVE_SHA256" ] || exit 2
  [ "$(git get-tar-commit-id < "$COHORT_INTERPRETERS_ARCHIVE")" = "$INTERPRETERS_REVISION" ] || exit 2
  COHORT_CONTEXT=$(mktemp -d /private/tmp/cpk401-test-context.XXXXXX)
  finish_cohort_context() {
    status=$?
    trap - 0
    cleanup_failed=0
    rm -rf "$COHORT_CONTEXT" || cleanup_failed=1
    if [ -e "$COHORT_CONTEXT" ] || [ -L "$COHORT_CONTEXT" ]; then cleanup_failed=1; fi
    if [ "$cleanup_failed" = 0 ]; then
      echo 'cohort source context absence verified'
    else
      echo 'cohort source context cleanup unverified' >&2
      [ "$status" != 0 ] || status=1
    fi
    exit "$status"
  }
  trap finish_cohort_context 0
  git archive "$CANDIDATE_SOURCE" | tar -x -C "$COHORT_CONTEXT"
  mkdir "$COHORT_CONTEXT/cohort"
  printf '%s\n' "$CANDIDATE_SOURCE" > "$COHORT_CONTEXT/cohort/candidate.txt"
  for role in core operations interpreters sdk; do
    if [ "$role" = interpreters ]; then
      mkdir "$COHORT_CONTEXT/cohort/interpreters"
      tar -x -f "$COHORT_INTERPRETERS_ARCHIVE" -C "$COHORT_CONTEXT/cohort/interpreters"
      (
        cd "$COHORT_CONTEXT/cohort/interpreters"
        git -c init.templateDir= init -q
        find src/control_plane_kit_interpreters -type f -print | while IFS= read -r source_file; do
          source_blob=$(git hash-object --no-filters -w -- "$source_file")
          source_mode=100644
          [ ! -x "$source_file" ] || source_mode=100755
          printf '%s %s\t%s\n' "$source_mode" "$source_blob" "$source_file"
        done > "$COHORT_CONTEXT/interpreters.index"
        git -c core.hooksPath=/dev/null -c core.fsmonitor=false update-index --index-info < "$COHORT_CONTEXT/interpreters.index"
        reconstructed_root=$(git write-tree)
        [ "$(git rev-parse "${reconstructed_root}:src/control_plane_kit_interpreters")" = "$INTERPRETERS_MODULE_TREE" ]
        git ls-tree -r "$reconstructed_root" src/control_plane_kit_interpreters > "$COHORT_CONTEXT/cohort/interpreters.git-tree"
        rm -rf .git
      )
      rm "$COHORT_CONTEXT/interpreters.index"
      continue
    fi
    case "$role" in
      core) repository=$COHORT_CORE; revision=$CORE_REVISION; prefix=control-plane-kit-core; module=control_plane_kit_core ;;
      operations) repository=$COHORT_OPERATIONS; revision=$OPERATIONS_REVISION; prefix=control-plane-kit-operations; module=control_plane_kit_operations ;;
      sdk) repository=$COHORT_SDK; revision=$SDK_REVISION; prefix=.; module=control_plane_kit_server_sdk ;;
    esac
    mkdir "$COHORT_CONTEXT/cohort/$role"
    git -C "$repository" archive "$revision" "$prefix" > "$COHORT_CONTEXT/$role.tar"
    if [ "$prefix" = . ]; then
      tar -x -f "$COHORT_CONTEXT/$role.tar" -C "$COHORT_CONTEXT/cohort/$role"
      source_prefix=src/$module
    else
      tar -x -f "$COHORT_CONTEXT/$role.tar" -C "$COHORT_CONTEXT/cohort/$role" --strip-components=1
      source_prefix=$prefix/src/$module
    fi
    git -C "$repository" ls-tree -r "$revision" "$source_prefix" > "$COHORT_CONTEXT/cohort/$role.git-tree"
    rm "$COHORT_CONTEXT/$role.tar"
  done
  for role in server gateway hello; do
    case "$role" in server) source_prefix=products/cpk_server/src/control_plane_kit_servers_cpk_server ;;
      gateway) source_prefix=products/cpk_local_gateway/src/control_plane_kit_servers_cpk_local_gateway ;;
      hello) source_prefix=products/hello_server/src/control_plane_kit_servers_hello_server ;; esac
    git ls-tree -r "$CANDIDATE_SOURCE" "$source_prefix" > "$COHORT_CONTEXT/cohort/$role.git-tree"
  done
  docker build -f "$COHORT_CONTEXT/Dockerfile.test" --target grandparent \
    --build-arg "CPK_TEST_COHORT=$COHORT" --iidfile "$COHORT_CONTEXT/test-image.id" \
    -t "$IMAGE" "$COHORT_CONTEXT"
  COHORT_IMAGE_ID=$(cat "$COHORT_CONTEXT/test-image.id")
  [ "${#COHORT_IMAGE_ID}" = 71 ]
  case "$COHORT_IMAGE_ID" in sha256:*) ;; *) exit 1 ;; esac
  [ "$(docker image inspect --format '{{.Id}}' "$COHORT_IMAGE_ID")" = "$COHORT_IMAGE_ID" ]
  echo "cohort source=$CANDIDATE_SOURCE immutable test image=$COHORT_IMAGE_ID"
  set -- --mcp-source-tests
elif [ "${1:-}" != --signed-handoff-postgres-tests ] && [ -z "$CURRENT_SOURCE" ]; then
  if [ "${CPK_CI_TEST_IMAGE_ID+set}" = set ]; then
    [ "${GITHUB_ACTIONS:-}" = true ] || exit 2
    case "${1:-}" in ''|--current-mcp-postgres-tests) ;; *) exit 2 ;; esac
    observed=$(docker image inspect --format '{{.Id}}' "$IMAGE")
    [ -n "$observed" ] && [ "$observed" = "$CPK_CI_TEST_IMAGE_ID" ] || {
      echo 'Shared CI controller image does not match the build job' >&2
      exit 1
    }
    IMAGE=$observed
    echo "Using shared CI controller $IMAGE"
  else
    docker build -f Dockerfile.test -t "$IMAGE" .
  fi
fi
if [ "${1:-}" = --build-test-image ]; then
  exit 0
fi
run_mcp_authoring_postgres() (
  # Both client test suites use the same disposable database lifecycle.
  # Its trap is local; the outer source-export cleanup remains in force.
  DB_RECORDS=$(mktemp -d "${TMPDIR:-/tmp}/cpk417-postgres-test.XXXXXX")
  DB_RUN="cpk417-$(basename "$DB_RECORDS")"
  DB_NETWORK_ATTEMPTED=0 DB_POSTGRES_ATTEMPTED=0 DB_TEST_ATTEMPTED=0
  cleanup_authoring_container() {
    record=$1
    [ -s "$record" ] || return 1
    identity=$(cat "$record") || return 1
    [ "${#identity}" = 64 ] || return 1
    case "$identity" in *[!0-9a-f]*) return 1 ;; esac
    observed=$(docker container ls -aq --no-trunc --filter "id=$identity") || return 1
    if [ -n "$observed" ]; then
      [ "$observed" = "$identity" ] || return 1
      owner=$(docker inspect --format '{{index .Config.Labels "org.openj92.cpk.test-run"}}' "$identity") || return 1
      [ "$owner" = "$DB_RUN" ] || return 1
      docker container rm -f "$identity" >/dev/null || return 1
    fi
    observed=$(docker container ls -aq --no-trunc --filter "id=$identity") || return 1
    [ -z "$observed" ]
  }
  cleanup_authoring_network() {
    [ -s "$DB_RECORDS/network.id" ] || return 1
    identity=$(cat "$DB_RECORDS/network.id") || return 1
    [ "${#identity}" = 64 ] || return 1
    case "$identity" in *[!0-9a-f]*) return 1 ;; esac
    observed=$(docker network ls -q --no-trunc --filter "id=$identity") || return 1
    if [ -n "$observed" ]; then
      [ "$observed" = "$identity" ] || return 1
      properties=$(docker network inspect --format '{{.Internal}}|{{index .Labels "org.openj92.cpk.test-run"}}|{{len .Containers}}' "$identity") || return 1
      [ "$properties" = "true|$DB_RUN|0" ] || return 1
      docker network rm "$identity" >/dev/null || return 1
    fi
    observed=$(docker network ls -q --no-trunc --filter "id=$identity") || return 1
    [ -z "$observed" ]
  }
  cleanup_authoring_database() {
    cleanup_failed=0
    if [ "$DB_TEST_ATTEMPTED" = 1 ]; then
      if cleanup_authoring_container "$DB_RECORDS/test.id"; then
        echo 'authoring test container absence verified'
      else
        echo 'authoring test container cleanup unknown' >&2
        cleanup_failed=1
      fi
    fi
    if [ "$DB_POSTGRES_ATTEMPTED" = 1 ]; then
      if cleanup_authoring_container "$DB_RECORDS/postgres.id"; then
        echo 'authoring postgres container absence verified'
      else
        echo 'authoring postgres container cleanup unknown' >&2
        cleanup_failed=1
      fi
    fi
    if [ "$DB_NETWORK_ATTEMPTED" = 1 ]; then
      if cleanup_authoring_network; then
        echo 'authoring network absence verified'
      else
        echo 'authoring network cleanup unknown' >&2
        cleanup_failed=1
      fi
    fi
    return "$cleanup_failed"
  }
  finish_authoring_database() {
    result=$?
    trap - 0 INT TERM
    echo "authoring fixture/test exit=$result"
    if ! cleanup_authoring_database; then
      echo "authoring cleanup unknown; retained records=$DB_RECORDS" >&2
      result=1
    fi
    echo "authoring terminal exit=$result; records=$DB_RECORDS"
    exit "$result"
  }
  trap finish_authoring_database 0
  trap 'exit 130' INT
  trap 'exit 143' TERM
  # Missing fixture images are a prerequisite failure, never an implicit pull.
  db_image=postgres:16-alpine
  db_health='pg_isready -U cpk -d cpk'
  if [ -n "$PG_TEST_PATH" ]; then
    db_health='pg_isready -h 127.0.0.1 -U cpk -d cpk'
    db_image=$(docker image inspect --format '{{.Id}}' "$db_image")
  else
    docker image inspect "$db_image" >/dev/null
  fi
  DB_NETWORK_ATTEMPTED=1
  docker network create --internal --label "org.openj92.cpk.test-run=$DB_RUN" \
    "$DB_RUN" > "$DB_RECORDS/network.id"
  DB_NETWORK_ID=$(cat "$DB_RECORDS/network.id")
  DB_POSTGRES_ATTEMPTED=1
  docker create --pull=never --cidfile "$DB_RECORDS/postgres.id" \
    --name "$DB_RUN-postgres" --label "org.openj92.cpk.test-run=$DB_RUN" \
    --network "$DB_NETWORK_ID" --network-alias authoring-postgres \
    --tmpfs /var/lib/postgresql/data:rw,noexec,nosuid,size=512m \
    -e POSTGRES_DB=cpk -e POSTGRES_USER=cpk -e POSTGRES_PASSWORD=cpk \
    --health-cmd "$db_health" --health-interval 1s \
    --health-timeout 5s --health-retries 30 "$db_image" >/dev/null
  DB_POSTGRES_ID=$(cat "$DB_RECORDS/postgres.id")
  docker start "$DB_POSTGRES_ID" >/dev/null
  health_attempt=0
  while [ "$health_attempt" -lt 30 ]; do
    health=$(docker inspect --format '{{.State.Health.Status}}' "$DB_POSTGRES_ID")
    [ "$health" != healthy ] || break
    [ "$health" != unhealthy ] || exit 1
    health_attempt=$((health_attempt + 1))
    sleep 1
  done
  [ "$health" = healthy ] || { echo 'authoring postgres health admission failed' >&2; exit 1; }
  # Verify fixture isolation before passing its URL to the source test image.
  [ "$(docker network inspect --format '{{.Internal}}' "$DB_NETWORK_ID")" = true ]
  [ "$(docker inspect --format '{{len .HostConfig.PortBindings}}' "$DB_POSTGRES_ID")" = 0 ]
  DB_TEST_ATTEMPTED=1
  if [ -n "$PG_TEST_PATH" ]; then
    set -- "$@" --network-alias api --workdir /tmp --cap-drop ALL --security-opt no-new-privileges
  else
    PG_TEST_PATH=/app/src:/app/products/cpk_server/src:/app/products/cpk_local_gateway/src:/app/products/hello_server/src:/app/products/cloudflared_connector/src:/app/products/cpk_server/tests:/opt/cpk-test-cohort/operations/tests:/opt/cpk-test-cohort/operations
  fi
  set -- "$@" -e "PYTHONPATH=$PG_TEST_PATH" "$PG_TEST_IMAGE" python -m unittest
  if [ -n "$PG_TEST_CASE" ]; then
    set -- "$@" -v "$PG_TEST_CASE"
  else
    set -- "$@" discover -s "$PG_TEST_ROOT" -p 'test_*.py' -v
  fi
  docker create --pull=never --cidfile "$DB_RECORDS/test.id" \
    --name "$DB_RUN-tests" --label "org.openj92.cpk.test-run=$DB_RUN" \
    --network "$DB_NETWORK_ID" \
    -e CPK_OPERATIONS_TEST_DATABASE_URL=postgresql://cpk:cpk@authoring-postgres:5432/cpk \
    -e PYTHONDONTWRITEBYTECODE=1 \
    "$@" >/dev/null
  DB_TEST_ID=$(cat "$DB_RECORDS/test.id")
  invocation_status=0
  docker start -a "$DB_TEST_ID" || invocation_status=$?
  state=$(docker inspect --format '{{.State.Status}}|{{.State.ExitCode}}' "$DB_TEST_ID")
  [ "$invocation_status" = 0 ] && [ "$state" = 'exited|0' ]
)

if [ "${1:-}" = --signed-handoff-postgres-tests ]; then
  # The cached Servers suite image supplies the third-party environment. Export
  # exact Git objects so that neither installed CPK packages nor working files
  # select the gateway, worker, interpreter or test fixtures for this proof.
  PG_TEST_IMAGE=$(docker image inspect --format '{{.Id}}' "$IMAGE")
  fixture_export=$(mktemp -d /tmp/cpk-signed-handoff.XXXXXXXX)
  trap 'rm -rf -- "$fixture_export"' EXIT
  export_handoff_source() {
    role=$1 repo=$2 revision=$3
    shift 3
    [ "$(git -C "$repo" rev-parse --verify "$revision^{commit}")" = "$revision" ] || return 1
    mkdir "$fixture_export/$role"
    git -C "$repo" archive --output="$fixture_export/source.tar" "$revision" "$@"
    tar -xf "$fixture_export/source.tar" -C "$fixture_export/$role"
    echo "handoff qualification $role=$revision"
  }
  export_handoff_source worker "$2" 5be492a8785032e8bc58b36617d1fa2d4b4fa72c \
    control-plane-kit-core/src control-plane-kit-operations/src control-plane-kit-operations/tests
  export_handoff_source interpreter "$3" 0d2a2905bf5be5e94319d64137e3fc57d361589b src
  export_handoff_source sdk "$4" 1f941924b787ef6783f76b4ed6639717bd3b8097 src
  export_handoff_source gateway "$ROOT" 718d84f455721017e02c9dce1de163a768c62f67 products/cpk_local_gateway/src
  export_handoff_source servers "$ROOT" "$(git rev-parse HEAD)" products/cpk_server
  rm "$fixture_export/source.tar"
  pkg=/qualified/servers/products/cpk_server
  ops=/qualified/worker/control-plane-kit-operations
  PG_TEST_PATH="/qualified/worker/control-plane-kit-core/src:$ops/src:$ops:$ops/tests:/qualified/interpreter/src:/qualified/sdk/src:/qualified/gateway/products/cpk_local_gateway/src:$pkg/src:$pkg/tests:$pkg/current_postgres_tests:$pkg/signed_handoff_tests"
  PG_TEST_CASE=test_signed_handoff_service.SignedHandoffServiceTests
  run_mcp_authoring_postgres --network-alias gateway --mount "type=bind,source=$fixture_export,target=/qualified,readonly"
  exit 0
fi

if [ "${1:-}" = --current-mcp-postgres-tests ]; then
  PG_TEST_IMAGE=$(docker image inspect --format '{{.Id}}' "$IMAGE")
  if [ -n "$CURRENT_SOURCE" ]; then
    # Exercise committed candidate sources with the cached product's third-party
    # packages. This qualifies source composition, not the eventual image.
    fixture_export=$(mktemp -d /tmp/cpk-mcp-renewal.XXXXXXXX)
    trap 'rm -rf -- "$fixture_export"' EXIT
    server_revision=$(git rev-parse HEAD)
    mkdir "$fixture_export/owners" "$fixture_export/servers"
    git -C "$2" archive --output="$fixture_export/owners.tar" "$CURRENT_SOURCE" \
      control-plane-kit-core/src control-plane-kit-operations/src control-plane-kit-operations/tests
    tar -xf "$fixture_export/owners.tar" -C "$fixture_export/owners"
    git archive --output="$fixture_export/servers.tar" "$server_revision" src products
    tar -xf "$fixture_export/servers.tar" -C "$fixture_export/servers"
    rm "$fixture_export/owners.tar" "$fixture_export/servers.tar"
    pkg=/qualified/servers/products/cpk_server
    ops=/qualified/owners/control-plane-kit-operations
    PG_TEST_ROOT=$pkg/current_postgres_tests
    PG_TEST_PATH=/qualified/owners/control-plane-kit-core/src:$ops/src:$ops:$ops/tests:/qualified/servers/src:$pkg/src:$pkg/tests
    if [ -n "$CURRENT_INTERPRETERS" ]; then
      mkdir "$fixture_export/interpreters"
      git -C "$4" archive --output="$fixture_export/interpreters.tar" "$CURRENT_INTERPRETERS" src
      tar -xf "$fixture_export/interpreters.tar" -C "$fixture_export/interpreters"
      rm "$fixture_export/interpreters.tar"
      PG_TEST_PATH="$PG_TEST_PATH:/qualified/interpreters/src"
      echo "MCP PostgreSQL qualification interpreters=$CURRENT_INTERPRETERS"
    fi
    if [ -n "$PG_TEST_CASE" ]; then
      PG_TEST_PATH="$PG_TEST_ROOT:$PG_TEST_PATH"
    fi
    echo "MCP PostgreSQL source qualification servers=$server_revision owners=$CURRENT_SOURCE image=$PG_TEST_IMAGE"
    run_mcp_authoring_postgres --mount "type=bind,source=$fixture_export,target=/qualified,readonly"
    exit 0
  fi
  # For image acceptance, take only fixtures from its selected Operations commit.
  PG_TEST_ROOT=products/cpk_server/current_postgres_tests
  revision=$(docker run --rm --network none "$PG_TEST_IMAGE" python -c \
    'import json; print(json.load(open("coordinates/server-products.json"))["upstreams"]["control_plane_kit_operations_commit"])')
  [ "$(git -C "$2" rev-parse --verify "$revision^{commit}")" = "$revision" ]
  fixture_export=$(mktemp -d /tmp/cpk-run-graph-fixtures.XXXXXXXX)
  trap 'rm -rf -- "$fixture_export"' EXIT
  git -C "$2" archive --output="$fixture_export/tests.tar" "$revision" control-plane-kit-operations/tests
  tar -xf "$fixture_export/tests.tar" -C "$fixture_export"
  run_mcp_authoring_postgres --mount \
    "type=bind,source=$fixture_export/control-plane-kit-operations,target=/opt/cpk-test-cohort/operations,readonly"
  exit 0
fi
if [ "${1:-}" = --http-sample-witness-tests ]; then
  docker run --rm --network none "$IMAGE" python -m unittest discover -s tests -p test_http_sample_witness.py -v
  exit 0
fi
if [ "${1:-}" = --bootstrap-schema-tests ]; then
  docker run --rm --network none --workdir /app/products/cpk_server/tests "$IMAGE" \
    python -m unittest -v test_bootstrap_schema_correlation.ArchiveSchemaOwnershipTests \
    test_bootstrap_schema_correlation.InitializationTargetDiagnosticsTests
  exit 0
fi
if [ "${1:-}" = --mcp-source-tests ]; then
  [ "$#" = 1 ] || exit 2
  docker run --rm --network none "${COHORT_IMAGE_ID:-$IMAGE}" python scripts/run_all_tests.py --mcp-source-tests
  if [ "$COHORT" = topology-authoring ]; then
    PG_TEST_IMAGE=$COHORT_IMAGE_ID
    PG_TEST_ROOT=products/cpk_server/postgres_tests
    run_mcp_authoring_postgres
  fi
  exit 0
fi
if [ "${1:-}" = --management-edge-wrapper-tests ]; then
  # Reuse the wrapper gate below. The controller gets committed source only,
  # and runs the two cached product images without rebuilding or pulling.
  [ -z "$(git status --porcelain)" ] || { echo 'commit the wrapper proof before running it' >&2; exit 2; }
  edge_export=$(mktemp -d /tmp/cpk-wrapper-edge.XXXXXXXX)
  trap 'rm -rf -- "$edge_export"' EXIT
  server_revision=$(git rev-parse HEAD)
  git -C "$2" archive --output="$edge_export/owners.tar" "$CURRENT_SOURCE" \
    control-plane-kit-core/src control-plane-kit-operations/src
  git archive --output="$edge_export/products.tar" "$server_revision" products src
  tar -xf "$edge_export/owners.tar" -C "$edge_export"
  tar -xf "$edge_export/products.tar" -C "$edge_export"
  rm "$edge_export/owners.tar" "$edge_export/products.tar"
  echo "Wrapper source qualification servers=$server_revision core/operations=$CURRENT_SOURCE"
else
docker run --rm "$IMAGE"
docker run --rm "$IMAGE" \
  sh -c 'cd /tmp && python -c "import control_plane_kit_servers; print(\"control-plane-kit-servers import ok\")"'

# Exercise the actual Docker renderer in default mode, before product effects.
(
  INSPECTION_RECORDS="$(mktemp -d)"
  finish_inspection() {
    inspection_result=$?
    trap - EXIT INT TERM
    rm -f "$INSPECTION_RECORDS/inspection.json" "$INSPECTION_RECORDS/inspection.status" || inspection_result=1
    rmdir "$INSPECTION_RECORDS" || inspection_result=1
    if [ "$inspection_result" = 0 ]; then
      echo 'root artifact inspection serialization passed'
    else
      echo 'root artifact inspection serialization failed' >&2
    fi
    exit "$inspection_result"
  }
  trap finish_inspection EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  INSPECTION_CONTROLLER_ID="$(docker image inspect "$IMAGE" --format '{{.Id}}')"
  # The existing preloader verifies this cached image's identity/revision label.
  INSPECTION_REFERENCE="$(docker run --pull never --rm --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
    "$INSPECTION_CONTROLLER_ID" python -B -c \
    'import json; print(json.load(open("products/cpk_server/tests/docker_image_update_images.json"))["hello_family"]["reference"])')"
  INSPECTION_IMAGE_ID="$(docker image inspect "$INSPECTION_REFERENCE" --format '{{.Id}}')"
  umask 077
  : > "$INSPECTION_RECORDS/inspection.json"
  : > "$INSPECTION_RECORDS/inspection.status"
  if (
    set +e
    root_artifact_inspection "$INSPECTION_IMAGE_ID" 2>/dev/null
    inspection_producer_status=$?
    printf '%s\n' "$inspection_producer_status" > "$INSPECTION_RECORDS/inspection.status"
  ) | head -c 65537 > "$INSPECTION_RECORDS/inspection.json"; then :; else
    echo 'root artifact inspection capture failed' >&2; exit 1
  fi
  [ -s "$INSPECTION_RECORDS/inspection.status" ] || {
    echo 'root artifact inspection producer status missing' >&2; exit 1;
  }
  inspection_status="$(cat "$INSPECTION_RECORDS/inspection.status")" || {
    echo 'root artifact inspection producer status unreadable' >&2; exit 1;
  }
  [ "$inspection_status" = 0 ] || {
    echo 'root artifact inspection renderer failed' >&2; exit 1;
  }
  inspection_size="$(wc -c < "$INSPECTION_RECORDS/inspection.json")" || {
    echo 'root artifact inspection size observation failed' >&2; exit 1;
  }
  [ "$inspection_size" -le 65536 ] || {
    echo 'root artifact inspection output exceeds bound' >&2; exit 1;
  }
  docker run --pull never --rm --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --user "$(id -u):$(id -g)" -i \
    --mount "type=bind,source=$INSPECTION_RECORDS,target=/inspection,readonly" \
    "$INSPECTION_CONTROLLER_ID" python -B - "$INSPECTION_IMAGE_ID" <<'PY'
import json
import sys
from scripts.root_artifact_inputs import identity, read_json, require, RootArtifactError

try:
    with open("/inspection/inspection.json", "rb") as source:
        observed = read_json(source)
    require(type(observed) is dict and set(observed) == {
        "Id", "RepoDigests", "Os", "Architecture", "Config"})
    require(identity(sys.argv[1]) and observed["Id"] == sys.argv[1])
    digests = observed["RepoDigests"]
    require(digests is None or (type(digests) is list and all(type(value) is str for value in digests)))
    require(type(observed["Os"]) is str and type(observed["Architecture"]) is str)
    config = observed["Config"]
    require(type(config) is dict and set(config) == {"User", "Labels"})
    require(type(config["User"]) is str)
    labels = config["Labels"]
    require(type(labels) is dict and set(labels) == {"org.opencontainers.image.revision"})
    revision = labels["org.opencontainers.image.revision"]
    require(revision is None or type(revision) is str)
except json.JSONDecodeError:
    print("root artifact inspection JSON parse failed", file=sys.stderr)
    raise SystemExit(1)
except (RootArtifactError, ValueError, TypeError, KeyError, OSError):
    print("root artifact inspection contract failed", file=sys.stderr)
    raise SystemExit(1)
PY
)

fi

# Source-built file and wrapper witnesses. Only this isolated controller receives
# local daemon authority; the ordinary package suite above remains socket-free.
(
  WRAPPER_MODE="${CPK_WRAPPER_ARTIFACT_MODE:-source-built}"
  case "$WRAPPER_MODE" in
    source-built) ;;
    published-digest)
      for reference in "${CPK_WRAPPER_HELLO_A:?select exact Hello A digest}" \
          "${CPK_WRAPPER_HELLO_B:?select exact Hello B digest}" \
          "${CPK_WRAPPER_GATEWAY:?select exact gateway digest}"; do
        case "$reference" in ghcr.io/openj92/control-plane-kit-servers/*@sha256:*) ;;
          *) echo 'wrapper qualification requires the reviewed GHCR digest tuple' >&2; exit 1 ;;
        esac
        # Preload is a separate authorized producer action on this same daemon.
        docker image inspect "$reference" >/dev/null
      done
      [ "$CPK_WRAPPER_HELLO_A" != "$CPK_WRAPPER_HELLO_B" ] || exit 1
      ;;
    *) echo 'unsupported wrapper artifact qualification mode' >&2; exit 1 ;;
  esac
  RECORDS="$(mktemp -d)"
  RUN="cpk-numeric-$(basename "$RECORDS")"
  TAG="control-plane-kit-secrets-numeric:$RUN"
  CPK_TAG="control-plane-kit-cpk-numeric:$RUN"
  HELLO_TAG="control-plane-kit-hello-wrapper:$RUN"
  GATEWAY_TAG="control-plane-kit-gateway-wrapper:$RUN"
  cleanup_numeric_bootstrap() {
    failed=0
    if [ -s "$RECORDS/controller" ]; then
      identity="$(cat "$RECORDS/controller")" || return 1
      observed="$(docker container ls -aq --no-trunc --filter "id=$identity")" || return 1
      if [ -n "$observed" ]; then
        [ "$observed" = "$identity" ] || return 1
        owner="$(docker inspect --format '{{index .Config.Labels "org.openj92.cpk.test-run"}}' "$identity")" || return 1
        [ "$owner" = "$RUN" ] || return 1
        docker rm -f "$identity" >/dev/null || failed=1
        observed="$(docker container ls -aq --no-trunc --filter "id=$identity")" || return 1
        [ -z "$observed" ] || failed=1
      fi
    fi
    if [ -s "$RECORDS/network" ]; then
      identity="$(cat "$RECORDS/network")" || return 1
      observed="$(docker network ls -q --no-trunc --filter "id=$identity")" || return 1
      if [ -n "$observed" ]; then
        [ "$observed" = "$identity" ] || return 1
        owner="$(docker network inspect --format '{{index .Labels "org.openj92.cpk.test-run"}}' "$identity")" || return 1
        [ "$owner" = "$RUN" ] || return 1
        docker network rm "$identity" >/dev/null || failed=1
        observed="$(docker network ls -q --no-trunc --filter "id=$identity")" || return 1
        [ -z "$observed" ] || failed=1
      fi
    fi
    for record in image cpk-image hello-image gateway-image; do
      if [ -s "$RECORDS/$record" ]; then
        case "$record" in image) image_tag="$TAG" ;; cpk-image) image_tag="$CPK_TAG" ;;
          hello-image) image_tag="$HELLO_TAG" ;; gateway-image) image_tag="$GATEWAY_TAG" ;; esac
        identity="$(cat "$RECORDS/$record")" || return 1
        observed="$(docker image inspect --format '{{.Id}}' "$image_tag")" || return 1
        owner="$(docker image inspect --format '{{index .Config.Labels "org.openj92.cpk.test-run"}}' "$identity")" || return 1
        [ "$observed" = "$identity" ] && [ "$owner" = "$RUN" ] || return 1
        docker image rm "$image_tag" >/dev/null || failed=1
        observed="$(docker image ls -q --no-trunc --filter "reference=$image_tag")" || return 1
        [ -z "$observed" ] || failed=1
      fi
    done
    [ "$failed" = 0 ] || return 1
    rm -f "$RECORDS/controller" "$RECORDS/network" "$RECORDS/image" "$RECORDS/cpk-image" \
      "$RECORDS/hello-image" "$RECORDS/gateway-image"
    rmdir "$RECORDS"
  }
  trap 'result=$?; trap - 0; cleanup_numeric_bootstrap || { echo "numeric bootstrap cleanup incomplete; records=$RECORDS" >&2; result=1; }; exit "$result"' 0
  if [ -n "${DOCKER_TLS_VERIFY:-}" ] || [ -n "${DOCKER_CERT_PATH:-}" ]; then
    echo 'numeric bootstrap witness requires a local Unix Docker context' >&2
    exit 1
  fi
  ENDPOINT="${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}"
  case "$ENDPOINT" in
    unix:///*) ;;
    *) echo 'numeric bootstrap witness rejects remote or ambiguous Docker context' >&2; exit 1 ;;
  esac
  ENGINE_ID="$(docker info --format '{{.ID}}')"
  [ -n "$ENGINE_ID" ]
  EXISTING="$(docker container ls -aq --no-trunc --filter "name=^/$RUN$")"
  [ -z "$EXISTING" ] || { echo 'numeric bootstrap controller already exists' >&2; exit 1; }
  EXISTING="$(docker network ls -q --filter "name=^$RUN$")"
  [ -z "$EXISTING" ] || { echo 'numeric bootstrap network already exists' >&2; exit 1; }
  EXISTING="$(docker image ls -q --no-trunc --filter "reference=$TAG")"
  [ -z "$EXISTING" ] || { echo 'numeric bootstrap image tag already exists' >&2; exit 1; }
  EXISTING="$(docker image ls -q --no-trunc --filter "reference=$CPK_TAG")"
  [ -z "$EXISTING" ] || { echo 'numeric CPK image tag already exists' >&2; exit 1; }
  for image_tag in "$HELLO_TAG" "$GATEWAY_TAG"; do
    EXISTING="$(docker image ls -q --no-trunc --filter "reference=$image_tag")"
    [ -z "$EXISTING" ] || { echo 'wrapper source image tag already exists' >&2; exit 1; }
  done
  if [ "${1:-}" = --management-edge-wrapper-tests ]; then
    HELPER_IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"
    docker network create --internal \
      --label "org.openj92.cpk.test-run=$RUN" \
      --label org.openj92.project=control-plane-kit-servers "$RUN" > "$RECORDS/network"
    NETWORK_ID="$(cat "$RECORDS/network")"
    docker run --pull never --name "$RUN" --cidfile "$RECORDS/controller" \
      --label "org.openj92.cpk.test-run=$RUN" --label org.openj92.project=control-plane-kit-servers \
      --network "$NETWORK_ID" --workdir /qualified \
      --mount type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock \
      --mount "type=bind,source=$edge_export,target=/qualified,readonly" \
      -e DOCKER_HOST=unix:///var/run/docker.sock -e DOCKER_CONFIG=/tmp/cpk-wrapper-empty-docker-config \
      -e PYTHONDONTWRITEBYTECODE=1 \
      -e PYTHONPATH=/qualified:/qualified/control-plane-kit-core/src:/qualified/control-plane-kit-operations/src:/qualified/src:/qualified/products/cpk_server/src:/qualified/products/cpk_local_gateway/src:/qualified/products/cpk_local_gateway/tests:/qualified/products/hello_server/src:/qualified/products/secrets_server/src \
      -e "CPK_SECRET_TEST_RUN=$RUN" -e "CPK_SECRET_HELPER_IMAGE=$HELPER_IMAGE_ID" \
      -e "CPK_SECRET_ENGINE_ID=$ENGINE_ID" -e "CPK_SECRET_NETWORK=$NETWORK_ID" \
      "$HELPER_IMAGE_ID" python products/secrets_server/tests/live_numeric_bootstrap.py --management-edge
    exit 0
  fi
  docker build -f products/secrets_server/Dockerfile \
    --label "org.openj92.cpk.test-run=$RUN" \
    --iidfile "$RECORDS/image" -t "$TAG" .
  PRODUCT_IMAGE_ID="$(cat "$RECORDS/image")"
  docker build -f products/cpk_server/Dockerfile \
    --label "org.openj92.cpk.test-run=$RUN" \
    --iidfile "$RECORDS/cpk-image" -t "$CPK_TAG" .
  CPK_PRODUCT_IMAGE_ID="$(cat "$RECORDS/cpk-image")"
  docker build -f products/hello_server/Dockerfile \
    --label "org.openj92.cpk.test-run=$RUN" \
    --iidfile "$RECORDS/hello-image" -t "$HELLO_TAG" .
  HELLO_IMAGE_ID="$(cat "$RECORDS/hello-image")"
  docker build -f products/cpk_local_gateway/Dockerfile \
    --label "org.openj92.cpk.test-run=$RUN" \
    --iidfile "$RECORDS/gateway-image" -t "$GATEWAY_TAG" .
  GATEWAY_IMAGE_ID="$(cat "$RECORDS/gateway-image")"
  HELPER_IMAGE_ID="$(docker image inspect --format '{{.Id}}' "$IMAGE")"
  docker network create --internal \
    --label "org.openj92.cpk.test-run=$RUN" \
    --label org.openj92.project=control-plane-kit-servers "$RUN" > "$RECORDS/network"
  NETWORK_ID="$(cat "$RECORDS/network")"
  docker run --name "$RUN" --cidfile "$RECORDS/controller" \
    --label "org.openj92.cpk.test-run=$RUN" \
    --label org.openj92.project=control-plane-kit-servers \
    --network "$NETWORK_ID" \
    --mount type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock \
    -e DOCKER_HOST=unix:///var/run/docker.sock \
    -e PYTHONPATH=/app:/app/products/cpk_local_gateway/tests \
    -e DOCKER_CONFIG=/tmp/cpk-wrapper-empty-docker-config \
    -e "CPK_SECRET_TEST_RUN=$RUN" \
    -e "CPK_SECRET_PRODUCT_IMAGE=$PRODUCT_IMAGE_ID" \
    -e "CPK_NUMERIC_PRODUCT_IMAGE=$CPK_PRODUCT_IMAGE_ID" \
    -e "CPK_WRAPPER_HELLO_IMAGE=$HELLO_IMAGE_ID" \
    -e "CPK_WRAPPER_GATEWAY_IMAGE=$GATEWAY_IMAGE_ID" \
    -e "CPK_WRAPPER_ARTIFACT_MODE=$WRAPPER_MODE" \
    -e "CPK_WRAPPER_HELLO_A=${CPK_WRAPPER_HELLO_A:-}" \
    -e "CPK_WRAPPER_HELLO_B=${CPK_WRAPPER_HELLO_B:-}" \
    -e "CPK_WRAPPER_GATEWAY=${CPK_WRAPPER_GATEWAY:-}" \
    -e "CPK_SECRET_HELPER_IMAGE=$HELPER_IMAGE_ID" \
    -e "CPK_SECRET_ENGINE_ID=$ENGINE_ID" \
    -e "CPK_SECRET_NETWORK=$NETWORK_ID" \
    "$HELPER_IMAGE_ID" python products/secrets_server/tests/live_numeric_bootstrap.py
)

if [ "${1:-}" = --management-edge-wrapper-tests ]; then
  echo 'management edge controller and network cleanup verified'
  exit 0
fi

CPK_SECRETS_SMOKE_PROFILE=wrapped-source \
CPK_SECRETS_BUILD_CONTROLLER=0 \
CPK_SERVERS_TEST_IMAGE="$IMAGE" \
CPK_SECRETS_IMAGE="${CPK_SECRETS_SOURCE_IMAGE:-localhost/control-plane-kit-servers/secrets-server:local}" \
CPK_SECRETS_BUILD_IMAGE=1 sh scripts/secrets_server_image_smoke.sh
SECRETS_IMAGE="$(docker run --rm "$IMAGE" python scripts/product_image_coordinate.py secrets-server)"
CPK_SECRETS_SMOKE_PROFILE=published-baseline \
CPK_SECRETS_BUILD_IMAGE=0 \
CPK_SECRETS_BUILD_CONTROLLER=0 \
CPK_SERVERS_TEST_IMAGE="$IMAGE" \
CPK_SECRETS_IMAGE="$SECRETS_IMAGE" \
  sh scripts/secrets_server_image_smoke.sh
CPK_SERVER_SMOKE_PROFILE=wrapped-source CPK_SERVERS_TEST_IMAGE="$IMAGE" \
CPK_SERVER_BUILD_IMAGE=1 sh scripts/cpk_server_image_smoke.sh --residue-baseline "$GATE_RESIDUE_BASELINE"
CPK_IMAGE="$(docker run --rm "$IMAGE" python scripts/product_image_coordinate.py cpk-server)"
CPK_SERVER_IMAGE="$CPK_IMAGE" sh scripts/cpk_server_published_image_smoke.sh --residue-baseline "$GATE_RESIDUE_BASELINE"

# Additional current immutable pair; neither source nor historical coverage is
# replaced. Producer-side preload and publication are separately authorized.
if [ "${CPK_ROOT_ARTIFACT_MODE:-source-built}" = published-digest ]; then
  ROOT_ARTIFACT_GATE_SOURCE="$(git rev-parse HEAD)"
  printf 'current root artifact qualification gate_source=%s producer_source=%s\n' \
    "$ROOT_ARTIFACT_GATE_SOURCE" "$CPK_ROOT_SOURCE_REVISION"
  CPK_SECRETS_SMOKE_PROFILE=wrapped-artifact CPK_SECRETS_BUILD_IMAGE=0 \
    CPK_SECRETS_BUILD_CONTROLLER=0 CPK_SERVERS_TEST_IMAGE="$IMAGE" \
    CPK_SECRETS_IMAGE="$CPK_ROOT_SECRETS_IMAGE" sh scripts/secrets_server_image_smoke.sh
  CPK_SERVER_SMOKE_PROFILE=wrapped-artifact CPK_SERVER_BUILD_IMAGE=0 \
    CPK_SERVERS_TEST_IMAGE="$IMAGE" CPK_SERVER_IMAGE="$CPK_ROOT_CPK_IMAGE" \
    sh scripts/cpk_server_image_smoke.sh --residue-baseline "$GATE_RESIDUE_BASELINE"
fi
# Real external-root launcher: canonical products, isolated test workspace, no
# provider/DNS exposure or retained acceptance installation.
root_bootstrap_witness() (
  ROOT_CASE="$1"
  ROOT_BASE_IMAGE="$CPK_IMAGE"
  if [ "$ROOT_CASE" = dynamic ]; then
    ROOT_BASE_IMAGE="$CPK_ROOT_CPK_IMAGE"
  else
    CPK_ROOT_ARTIFACT_MODE=source-built
    CPK_ROOT_CPK_IMAGE= CPK_ROOT_SECRETS_IMAGE= CPK_ROOT_SOURCE_REVISION=
  fi
  RECORDS="$(mktemp -d)"
  [ "${GITHUB_ACTIONS:-}" = true ] || printf 'root bootstrap: private diagnostic records=%s\n' "$RECORDS"
  RUN="root-$ROOT_CASE-$(date +%s)-$$"
  DRIVER_TAG="control-plane-kit-bootstrap-test:$RUN"
  DRIVER=""
  cleanup_root_bootstrap() {
    [ -n "$DRIVER" ] || return 0
    docker run --rm --network none \
      --mount type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock \
      --mount "type=bind,source=$ROOT,target=/source,readonly" \
      --mount "type=bind,source=$RECORDS,target=/witness" \
      -e PYTHONPATH=/source:/app/products/cpk_server/src "$DRIVER" \
      python /source/products/cpk_server/tests/live_root_bootstrap.py cleanup "$RUN" || return 1
    [ "$(docker image inspect --format '{{.Id}}' "$DRIVER_TAG")" = "$DRIVER" ] || return 1
    [ "$(docker image inspect --format '{{index .Config.Labels "org.openj92.cpk.test-run"}}' "$DRIVER")" = "$RUN" ] || return 1
    if [ "$ROOT_CASE" = dynamic ] && [ "$result" = 0 ]; then
      docker run --rm --network none \
        --mount "type=bind,source=$ROOT,target=/source,readonly" \
        --mount "type=bind,source=$RECORDS,target=/witness" \
        -e PYTHONPATH=/source:/app/products/cpk_server/src "$DRIVER" \
        python /source/products/cpk_server/tests/live_root_bootstrap.py cleanup-private "$RUN" || return 1
    fi
    docker image rm "$DRIVER_TAG" >/dev/null
  }
  trap 'result=$?; trap - 0; cleanup_root_bootstrap || { echo "root bootstrap cleanup HOLD; records=$RECORDS" >&2; result=1; }; exit "$result"' 0
  [ -z "$(docker image ls -q --filter "reference=$DRIVER_TAG")" ]
  root_bootstrap_driver_build "$ROOT_BASE_IMAGE" "$RUN" "$RECORDS/driver" "$DRIVER_TAG"
  DRIVER="$(cat "$RECORDS/driver")"
  docker run --rm --network none --user "$(id -u):$(id -g)" \
    -e "CPK_ROOT_TEST_PORT=${CPK_ROOT_TEST_PORT:-18089}" \
    -e "CPK_ROOT_ARTIFACT_MODE=$CPK_ROOT_ARTIFACT_MODE" \
    -e "CPK_ROOT_CPK_IMAGE=$CPK_ROOT_CPK_IMAGE" \
    -e "CPK_ROOT_SECRETS_IMAGE=$CPK_ROOT_SECRETS_IMAGE" \
    -e "CPK_ROOT_SOURCE_REVISION=$CPK_ROOT_SOURCE_REVISION" \
    -e "CPK_ROOT_DRIVER_IMAGE_ID=$DRIVER" \
    --mount "type=bind,source=$ROOT,target=/source,readonly" \
    --mount "type=bind,source=$RECORDS,target=/witness" \
    -e PYTHONPATH=/source:/app/products/cpk_server/src:/app/products/cpk_local_gateway/src:/app/products/secrets_server/src:/app/products/postgres_server/src "$DRIVER" \
    python /source/products/cpk_server/tests/live_root_bootstrap.py prepare "$RUN"
  sh bootstrap.sh plan "$DRIVER" "$RECORDS/input.json" > "$RECORDS/plan.json"
  DIGEST="$(docker run --rm --network none \
    --mount "type=bind,source=$ROOT,target=/source,readonly" \
    --mount "type=bind,source=$RECORDS,target=/witness,readonly" \
    -e PYTHONPATH=/source:/app/products/cpk_server/src "$DRIVER" \
    python /source/products/cpk_server/tests/live_root_bootstrap.py digest "$RUN")"
  sh bootstrap.sh apply "$DRIVER" "$RECORDS/plan.json" "$DIGEST" "$RECORDS/material/index.json" "$RECORDS/state" > "$RECORDS/result.json"
  docker run --rm --network none \
    --mount type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock \
    --mount "type=bind,source=$ROOT,target=/source,readonly" \
    --mount "type=bind,source=$RECORDS,target=/witness" \
    -e PYTHONPATH=/source:/app/products/cpk_server/src:/app/products/cpk_local_gateway/src "$DRIVER" \
    python /source/products/cpk_server/tests/live_root_bootstrap.py check "$RUN"
  if [ "$ROOT_CASE" = dynamic ]; then
    sh bootstrap.sh inspect-initialization "$DRIVER" "$RECORDS/plan.json" "$DIGEST" \
      "$RECORDS/material/index.json" "$RECORDS/state" > "$RECORDS/initialization-after.json"
    docker run --rm --network none \
      --mount "type=bind,source=$ROOT,target=/source,readonly" \
      --mount "type=bind,source=$RECORDS,target=/witness" \
      -e PYTHONPATH=/source:/app/products/cpk_server/src "$DRIVER" \
      python /source/products/cpk_server/tests/live_root_bootstrap.py initialization-after "$RUN"
  fi
  if sh bootstrap.sh apply "$DRIVER" "$RECORDS/plan.json" "$DIGEST" "$RECORDS/material/index.json" "$RECORDS/state" > "$RECORDS/reapply.json"; then
    echo 'root bootstrap unexpectedly redispatched completed acquisition' >&2
    exit 1
  fi
  docker run --rm --network none \
    --mount "type=bind,source=$ROOT,target=/source,readonly" \
    --mount "type=bind,source=$RECORDS,target=/witness,readonly" \
    -e PYTHONPATH=/source:/app/products/cpk_server/src "$DRIVER" \
    python /source/products/cpk_server/tests/live_root_bootstrap.py unchanged "$RUN"
)
root_bootstrap_witness static
if [ "${CPK_ROOT_ARTIFACT_MODE:-source-built}" = published-digest ]; then
  root_bootstrap_witness dynamic
fi
sh scripts/cloudflared_connection_witness.sh
sh scripts/cloudflared_managed_witness.sh

# PostgreSQL source image: exact non-root wrapper, retained native data and
# bounded failure/stop behavior. The controller owns only its labeled resources.
(
  RECORDS="$(mktemp -d)"
  RECORDS="$(CDPATH= cd -- "$RECORDS" && pwd -P)"
  CONTROLLER="$(docker image inspect "$IMAGE" --format '{{.Id}}')"
  sh scripts/postgres_artifact_shell.sh --postgres-source-image \
    --controller-image-id "$CONTROLLER" --receipt-dir "$RECORDS/receipts"
)
