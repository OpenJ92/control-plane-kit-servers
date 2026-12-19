# First receiver failure readback

[Servers #471](https://github.com/OpenJ92/control-plane-kit-servers/issues/471) must show an operator what happened to the original running workload when a management update stops. The test uses the paired product declarations from Operations, its fileless workload and two-ingress setup, and the graph renderer for the additional receiver. The six activities come from CPK.

| Stop | Successful activities | Replacement outcomes retained |
|---|---:|---|
| Key set changes before the workload | 0 | None |
| Key set changes before the gateway | 1 | Workload |
| Gateway refuses replacement | 1 | Workload, plus a failed gateway attempt |
| Gateway reports unhealthy | 4 | Both |
| Member reports unhealthy | 5 | Both |

Before each fault, the fixture executes the ordinary workload and the managed
bootstrap using the registered worker for node starts. It checks both original
installation receipts and the corresponding admitted and returned dispatches
against their exact attempts, events, fingerprints and runtime registration.
The same worker executes both replacements. In the gateway refusal case the
test verifies that dispatch returned and the attempt stored the provider's
`replacement-refused` result. The later health steps keep their own execution
path. The test ports supply product outcomes. Operations owns dispatch recording.

Each case uses the disposable PostgreSQL database created by the Servers client gate. The test checks the saved effects, tries to publish the incomplete run and compares the original Current graph and projection and the pending Desired pair. A fresh MCP connection must report the same attempts as HTTP without producing new effects.

Only the execution history, public client reads and authorization checks are under test here. The external ports supply controlled outcomes. The Docker interpreter tests own missing and mismatched containers. Signed transport, real replacements and retained Cloudflare ingress are separate [disposable evidence](https://github.com/OpenJ92/control-plane-kit-servers/issues/471#issuecomment-7863908487). No installed service, live credential or public route is used by this test.
