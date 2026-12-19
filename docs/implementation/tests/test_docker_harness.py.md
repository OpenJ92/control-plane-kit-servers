Source: [test_docker_harness.py](../../../tests/test_docker_harness.py).

The residue cases drive the audit script with synthetic Docker observations.
They cover unchanged resources in a different order, an added container, a
missing network, a same-name volume with a different creation time, and failed
list or inspect calls. A failing default-gate phase also checks that the exit
audit reads the captured baseline and preserves the phase's original exit code.

The witness preflight cases run its actual shell function with a deterministic
CLI double inside the owning Docker test suite. Linux/default and Desktop/named
contexts retain the observed daemon identity; remote or missing endpoints,
endpoint/TLS overrides and missing context/daemon identity refuse. Refusal tests
check that no later daemon read occurs where admission already failed. No daemon
or provider is contacted by these unit cases. Real mounted-daemon/controller
checks remain in the existing full image witness, without assertion changes.

#386 executes the maintained CPK smoke cleanup functions with Docker command
doubles. A failed post-removal observation and foreign helper label must each
produce cleanup uncertainty while independently owned CPK/Postgres/network
cleanup still runs. Foreign helper removal is refused. These source tests prove
shell failure propagation; actual resource absence belongs to the real gate.

The uncertainty regression now supplies synthetic bearer files plus a public
marker: normal credential deletion must leave only public evidence, while an
injected unlink failure must remain a bounded failing cleanup with no contents
in output. Independent runtime cleanup assertions remain unchanged.

The workflow check locates registry login and the product suite in the same
job. Both test jobs must consume the shared image ID. The required check
covers the build and both suites, including failure and skipped dependencies.
