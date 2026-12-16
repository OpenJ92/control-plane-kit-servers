Source: [mcp_adapter.py](../../../../../../products/cpk_server/src/control_plane_kit_servers_cpk_server/mcp_adapter.py).
Maintain this companion with the standard MCP tool schemas.

The Current observation command advertises a 200-character limit for the node,
socket and idempotency key. The receipt read applies that limit to the
observation ID. Each workspace ID keeps the workspace contract's 512 limit.

Servers #397 composes released `mcp==2.3.0` low-level Server and its ordinary
Streamable HTTP ASGI application over the existing application boundary.
Core parity supplies stable tool names and route identity. A curated read-only
catalogue supplies explicit coordinate/query schemas and accurate annotations.
Operations retains semantic validation, authorization and durable read ownership.

#417/#404 adds the existing product list/detail bindings to the standard profile,
with the owner's1–100 page limit and exact digest grammar. Product displays
remain redacted/noncanonical; exact revoked detail remains visible without
admitting it for new authoring. #413 instructions point to current public data,
treat descriptions as untrusted, and do not advertise these tools under G4.
See [discovery decisions and validation](../../../../../mcp-product-discovery.md).

#417/#408 adds the owner-declared `preview_product_topology`, then the existing
session-start and draft-create parity bindings when that preview contract is
present in the standard profile's selected Core. The public recipe requires its returned proposal commitment.
For complete authored graphs, #427 exposes draft creation and revision through
standard MCP when the selected owner supplies the command and exact revision read.
When the selected Core exports `ManagementEdge`, both full-graph inputs also
accept an optional `management_edges` map keyed by edge ID. The Core codec
validates each binding. Older graph documents omit the map. Earlier Core
selections retain their closed input schema. The [client proof](../../../../../../products/cpk_server/current_postgres_tests/test_management_edge_clients.py)
checks both SDK modes against the selected Core graph. Older owners reject the
additional field on create and revise before dispatch. Edge-capable owners must
save the synthetic first receiver and pass exact draft readback.
For configured files, pass the receipt's workspace, draft and revision to
`get_desired_topology_draft_revision_metadata`. A workspace reader can compare
the returned graph ID and each node's file paths, modes and digests. Operations
constructs this observation from the exact saved revision. The adapter advertises
the read in the standard profile when the selected Core exposes its route.

Create accepts one graph or one supported recipe. Revise requires the previous
head revision. Each returns the four coordinates for fresh readback. For both forms, Operations resolves canonical product
documents and owns compilation, admission, authorization and persistence.
Schema fields describe transport shape, not a second product validator.
Start/save are marked as writes with a conservative non-idempotent tool hint
for this single-submission caller flow; owner idempotency remains unchanged.
Lost start stops before save; lost save remains unknown. A received receipt
allows exact revision readback without another write. The same profile exposes the existing exact-revision selection command. Its closed
schema requires the previous Desired graph, projection and generation, and accepts
the existing optional receiver lifecycle expectation. Operations owns edit authorization,
the atomic pointer update, action history and exact-key replay. G4 omits all authoring tools.
The dedicated PostgreSQL test root exercises the actual SDK/ASGI/owner path;
see the [authoring design](../../../../../mcp-product-topology-authoring-design.md).

Standard `prepare_deployment` takes an already-selected saved revision,
observed lineage and generation, and a caller-owned idempotency key. The closed
schema admits ordinary omission or one readiness choice. It validates the two
scalar values before dispatch. The shared HTTP planning service converts each
choice to the Operations intent type. Operations owns the session, exact-key
replay, changed-intent conflict and planning outcome. Session, plan, approval
and delivery reads expose the existing owner records. Delivery inspection
requires its own permission.

The raw wrapper uses the existing bounded collector and strict decoder. It
authenticates before sensitive decode and places the verified identity in the
current ASGI request state. The SDK's request context carries that request to
each handler; no session caches identity. The SDK owns protocol versions,
discovery, envelopes, Host/Origin admission and transport lifecycle. Host startup
enters its manager explicitly. Stateless JSON mode supports both selected eras.

Raw validation/auth failures are converted to fixed rejection data inside their
catch, but response sending happens only after leaving the catch. ASGI send may
raise on disconnect; that original send failure propagates without inheriting
raw validation or credential exception context. The focused failing-send canary
regression covers validation, authentication and ingress-limit rejection, no
service dispatch, original error identity and a safe formatted traceback.

The handler validates wire argument shape, route budgets and existing closed
reobservation framing, then awaits the existing dispatcher. Owner errors retain
their bounded safe status/message in isError results; no exception text is added.
All owner outputs are measured before SDK result construction. Public owner
objects remain unchanged, including durable identifiers. Graph descriptions
explicitly identify redacted observations, not executable exports.

There is no custom initialize implementation, mutation replay, plan state
machine, resource framework, persistence, grant or credential installation.
The historical custom wire boundary remains separately at `/mcp/legacy`.
Source/client tests are not evidence of deployed compatibility or installed Codex
access. Full child acceptance and dependency resolution evidence remain in #397.

For #422, standard MCP exposes the Core product-import binding alongside exact
product detail. The input is an inline public declaration and a canonical UTC
timestamp. Operations resolves the authenticated actor, enforces workspace edit,
and owns first admission, conflict detection and the public receipt. For sequential
imports, duplicate content preserves the original registration. Concurrent first
imports require separate PostgreSQL qualification under OpenJ92/control-plane-kit#2004. After a lost response, read the
canonical descriptor digest in the same workspace and compare identity and status.
The image digest identifies the OCI artifact. The descriptor digest also covers
the declared runtime contract. Product import performs no registry or provider I/O.

The standard profile exposes `register_ingress_authority` for one exact hostname
and `get_ingress_authority_detail` for its named workspace binding. Operations
checks the current register or read grant on each call. A successful MCP write
returns the workspace, authority reference, registration ID, provider kind and
active status. The HTTP write's nested authority contains protected setup
references and stays inside the dispatcher. Detail uses the owner's redaction.
The command records the binding without contacting Cloudflare. After a lost
reply, use a fresh authorized read and compare the independently expected
registration ID, public policy and active status. A matching ID establishes
the current definition. Which request first registered it can remain unknown.

The standard profile exposes `admit_deployment` to submit a plan with its
recorded approval. The authenticated admission owner checks workspace grants
and returns the execution request's queued receipt. A separate worker claims
that request. With a receipt, match its request ID to the exact plan's run
history. If the reply was lost before claim, an empty run page is consistent
with a committed request. Without evidence linking the original caller key to
a receipt, report submission unknown and stop.

Standard preview admits the named-ingress extension over an exact saved base.
Revision accepts its normalized recipe, extension commitment and lifecycle as
one alternative to a complete graph. The authenticated planning service owns
the append. The adapter bounds its reply to the same four coordinates as
complete-graph revision, including the workspace, draft and revision checks.
