# Signed handoff qualification

Run from a clean, committed Servers checkout with the cached Servers test image
and PostgreSQL image used by the repository suite. The three directories are
Git repositories containing the exact worker, interpreter and SDK revisions in
`test.sh`. The Servers checkout also needs gateway commit `718d84f4`, which
provides the earlier HTTP sample endpoint alongside the management relay.

```sh
./test.sh --signed-handoff-postgres-tests ../control-plane-kit ../control-plane-kit-interpreters ../control-plane-kit-server-sdk
```

The launcher archives committed sources and starts an internal Docker network
with no published ports. The first three cases cover HTTP verification. The
management case follows one Core-compiled plan through the Operations scheduler.
It interrupts recording after a signed reply, then loses the successor's
acknowledgement after the server has committed. A fresh application and MCP
client must recover the two attempts without repeating the observation.

| Phase | Additional receiver calls |
| --- | --- |
| Interrupted first attempt | One signed gateway readiness request |
| Preview, denied commands, approval and repeated approval | Zero |
| Approved successor | One authenticated gateway reply while unhealthy |
| Restart, replay and lease renewal | Zero |
| Ordinary completion | Separate healthy gateway readiness and API liveness |

Only the final explicit advancement may select the saved Desired pair as
Current. The test uses disposable PostgreSQL, product signing and verification,
gateway and SDK listeners, and in-process HTTP and MCP clients. Runtime,
connector and ingress provider effects use the existing Operations test ports.
The named ingress transport checks the destination then uses loopback HTTP.
This does not verify public TLS, DNS, an installed worker or a live child's state.
