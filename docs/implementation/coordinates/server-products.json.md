Source: [coordinates/server-products.json](../../../coordinates/server-products.json).
Maintain this companion alongside its source and selected dependencies.

## First management binding (Servers #471)

The server and bootstrap recipes select Core and Operations `d77bb45c`,
Interpreters `35831871`, SDK `1f941924` and Secrets `d58874f5`.
The SDK, Secrets and Docker interpreter require the same Core archive.
The updated planner accounts for explicit gateway bindings when adding
management to a running pair and retiring a wholly ephemeral deployment.
Retained data still prevents that form of teardown.
For a retained named management ingress, the worker must select the
connector and authenticated path, then verify gateway readiness through
that ingress before it can check the member. A local endpoint cannot
substitute for this path. Earlier plans retain their original derivation.
Check the full commits in the manifest against the installed distributions.
The artifact digests still identify the earlier published images.

The [MCP client check](../products/cpk_server/current_postgres_tests/test_management_edge_clients.py.md)
exercises draft storage and readback. The [wrapper check](../test.sh.md)
exercises graph-derived routing to an already configured receiver.
The disposable transition still has to start with an ordinary installation
and prove both replacements, the retained connectors and signed readiness.

## Standalone Current health observation (Core #2084)

The earlier recipes selected Core and Operations `89d3f33b`, SDK `8c4b2e94`, Secrets
`1ef39a97` and Interpreters `74bd28d3`. The CPK server image uses the
[observation dispatcher](../products/cpk_server/src/control_plane_kit_servers_cpk_server/current_health_observation.py.md).
An existing installation needs the explicit Operations observation-table
upgrade. The published product digests record their original builds.

## Workspace lease renewal (#467)

The previous server recipes selected Core and Operations `9e6a2506`, SDK `e825ae12`, Secrets `66ae71ef`, and Interpreters `aedf66b8`. The MCP adapter exposes the Operations preview, confirmation, and receipt lookup. The packaged schema records the additional workspace permissions on execution receipts. Existing installations require the explicit receipt capacity upgrade before using the expanded schema.

## Run Graph inspection (#459)

The #459 source recipes selected Core and Operations `c34eb3d2`, SDK `3719cb67`, Secrets `41848e6e`, and Interpreters `aa3e0947`. The package installer checks the archive URLs across all four repositories. The public client check exercises the selected Operations reader through HTTP and MCP against disposable PostgreSQL.

## Child 08 image upgrade (#456)

The #456 source-built grandparent selected Core and Operations `b0dc5e29`, SDK `56b26d7f`, Secrets `abe4e0fc`, and Interpreters `37cce189`. The Core compiler plans the image-only replacement and its declared checks. Operations supplies the installed predecessor receipt, and Docker checks the actual predecessor before transferring runtime access. The connector qualifier in Interpreters #260 recognizes the retained plan with its declared HTTP checks and uses the original connector installation receipt. The coordinate generator feeds these commits into each consuming recipe. The published product references and the named historical qualification cohorts keep their recorded coordinates.

#431 selects Core and Operations `68f18771`, SDK `b988030b` and Interpreters `45866b2d` for the CPK image. The bootstrap driver and repository tests also select Secrets `fd6da8a3`. Each direct Core URL resolves to the same archive. Product descriptors continue to identify their previously published images.

Historically, #371 selected Operations merge `9822cab5831c0cb7f8584a99607812b07cc346b6`.

## #225 native material integration

Operations selects accepted #2072 / PR #2074 merge
`c31dafd81b4ebd3e70216d51cfa0f00e0cee74d7`. The maintained generator changes
root metadata and the existing CPK/bootstrap recipes; exact installed-provenance
expectations advance with it. Core, Interpreters, SDK and Secrets remain fixed,
as do published product source/image coordinates and descriptor/catalogue bytes.
This is selected source, not publication or live adoption. The unchanged native
composition targets have intended old-pin red; owning green remains pending.

## #341 accepted dependency cohort

The selected source cohort is Core/Operations `4cc1716b`, Interpreters
`bd08b931`, SDK `464df26c`, and Secrets `067678fb`; full immutable hashes
are in the canonical coordinates manifest. Each prerequisite passed its owning
gate and independent review before merge. Existing generated recipes and
current-source provenance expectations advance together, with their assertions
unchanged. Published product identities remain historical. The first #341 gate
stopped during dependency resolution before tests; this corrected source
checkpoint awaits its released owning-gate retry and claims no target-red,
dynamic composition or live acceptance. Earlier selections below are historical.

## Current #313 dependency adoption

The accepted upstream cohort is Core/Operations `879efb9576ac0580a6236d0a7372c036537b4dfe`, SDK `43838fd0f4391428cfffa87f8c4dbd5cc6d5eab1`, Secrets `78a2ed7c8abee6da31f8661993ed4c5426edd7ee` and Interpreters `6faf6698e47381476fb2f09058894eab16f0c768`. Only the five upstream fields change. The existing generator updates root requirements and nine dependency recipes. Product source/image/tag/digest fields and descriptor/catalogue bytes stay unchanged; generated source dependencies do not establish publication. Normal owner CI and source review must establish installed compatibility before #311 composition.

Earlier checkpoint accounts below describe their named historical selections; they are not the current cohort or acceptance status.

## Current #293 accepted dependency adoption

Interpreters is now528fb20692400c01e107f86b3952a52a70883652, supplying accepted
fixed Unix acquisition and pure native qualification. Core/Operations95566689,
SDKcad5cc3d and Secretsf4747b23 remain selected. The unchanged coordinate generator
updated only existing consumers of the Interpreter pin (root requirements and
CPK Dockerfile); two current-source test expectations match. Published product
source/image values and catalogue bytes are unchanged. Older checkpoint accounts
below are historical. This adoption supports issue293 programmatic owned native
clients; startup294 and live evidence remain separate. Full owning green for293
is pending source review.

Source: [coordinates/server-products.json](../../../coordinates/server-products.json).


## Current #291 target and dependency checkpoint

The selected owner cohort is Core/Operations `95566689`, Interpreters
`350b1918`, SDK `cad5cc3d` and Secrets `f4747b23`; full immutable commits live
in `coordinates/server-products.json`. The unchanged coordinate generator
renders each existing package subset and extras into the root requirements and
eight product recipes. Current provenance expectations advance together;
published product source/image values, descriptor/catalogue bytes and native/base
image inputs remain unchanged. Earlier coordinate accounts below are historical.

This checkpoint prepares targets and dependency availability; the retained-image
proof-forwarding production branch is deliberately unchanged pending causal red.
No owning gate result, image qualification or live readiness is claimed.
Source acceptance and mandatory real CPK-driven #291/#225 live acceptance are
separate gates; the source PR must not close #291.

## Current #181 native-installation dependency adoption

Operations selects accepted #2010 merge
`2d10a61c7951cd253e2dd33f537ba1087392a6c0`; Interpreters selects accepted
#209 merge `2274d974c7f18ca61f39683fb78154a63c20490b`. Core remains
`73d87e99`, SDK `1657cb91`, and Secrets `7ff1e771`. The unchanged generator
renders only the root metadata and CPK recipe's two selected dependencies;
current host provenance expectations advance with them. Published product
source/image coordinates, descriptors and catalogue bytes remain fixed.

This makes the accepted installation-proof and retained-observation APIs
available to the process package. It does not wire or activate a native adapter:
pre-allocation shape qualification and compatible product/profile selection
remain separate decisions. Existing exact-coordinate, generator and composition
tests remain the owning laws; no assertion or gate stage is weakened.

This source checkpoint has not passed the full owning gate. Accepted #279 now
supplies the corrected PostgreSQL source-image witness before the terminal
residue audit, removing the earlier apparatus blocker without validating this
selected-package composition. One normal PR-triggered full gate remains required.
Earlier dependency selections below are historical. No provider, credential,
data or network mutation is introduced by this source adoption.

## Historical dependency adoption

The canonical dependency tuple selects accepted Operations #1983 `8fb86473`,
Core #1981 `fe8d44fa`, SDK #51 `a35e3a50`, Secrets #49 `d1901723` and
Interpreters #192 `6b8697f4`. Operations now bounds retained receiver validation
while preserving receiver-free capacity behavior. Core's selected tree is
unchanged, and independently selected package coordinates require no other pin
updates. Full immutable commits live in the canonical manifest; generated
package subsets/extras and exact provenance checks stay aligned.
This adoption changes no runtime source, published product source/image
coordinates, descriptors, catalogue bytes or owning gate. The normal hosted
Servers gate must establish compatibility and complete the held S1 assertions;
the accepted owner correction alone does not prove source-process replacement.

## Historical declared-slot adoption (#237)

The canonical tuple selects accepted Core/Operations #1969 `a3f21206`, SDK #50
`f1bc730a`, Secrets #48 `fc018b09` and Interpreters #188 `7c52e678`.
The manifest contains full immutable commits; each generated destination keeps
its existing package subset and extras. Exact provenance expectations move with
these pins. The maintained offline generator updates only dependency mirrors;
published source/image, descriptor and catalogue bytes remain unchanged.
The normal owning Servers gate must establish this tuple's joined compatibility.
Earlier selection and pending statements below describe historical checkpoints.

## Historical receiving adoption (#237)

The receiving candidate selects Core and Operations
250d65e19dc748ebe840f705be77eb732dab3cb3, SDK
5dc93b92c27bb9bbe2af027f945a347e5e4131bc and Secrets
edfb8c0ebfc0cfcf3a667fb60d52b4a83bda1634. Its Interpreters runtime dependency is
accepted Interpreters I-M
bdbab01c0babaead958450b3c5e643317b2f4cd9, whose merge tree equals reviewed
I-C 6137017. Its shipped implementation is byte-identical to producer I-A.
The approved finite paired-gate exception retains S-B 9921911 as the final
Interpreters test witness. Earlier coordinates below are historical. This S-D
adoption still requires the unchanged whole Servers gate before merge.

The existing coordinate generator ran in repository policy Docker image
python:3.14-slim with network disabled and only this checkout writable. Canonical
upstream fields generate pyproject and six product recipes; published source/image
coordinates, product descriptors and both catalogue byte sets are unchanged.
Generation is not test green or image qualification. All existing gate stages,
installed provenance checks, source/historical witnesses and cleanup remain.

Historical context follows; the current adoption above governs selected dependencies.

The September 26 #181 dependency adoption selects Core and Operations f1e6cf2 through separately owned archive subdirectories, reviewed Interpreters4bb9d857, SDK22f1267b and Secrets43b742d1. The canonical upstream fields and generated installation mirrors agree; the unchanged owner gate checks generated bytes and installed provenance. Product descriptors, source coordinates and image digests remain unchanged. This is source dependency adoption, not completed process composition or live qualification.
Maintain this document alongside its source file. When the source or relevant imported contracts change, verify and update this companion in the same change.

This is the maintained input for upstream source pins and published product image/source coordinates. The three cpk-server descriptor variants share one image coordinate and implementation directory while retaining distinct product IDs and descriptor paths. A variant is not a separate build merely because it has its own descriptor.

The declared source commit, selected dependency commits and image digest are separate evidence coordinates. They must be updated through actual reviewed adoption/publication, not inferred from the current checkout or a moved tag. The coordinate helper renders registry/repository@digest for execution and discards the mutable tag for that purpose. This file contains declarations, not a registry query, image-account seal or proof that any deployment ran.

Related source and evidence: [scripts/apply_coordinates.py](../../../scripts/apply_coordinates.py), [scripts/product_image_coordinate.py](../../../scripts/product_image_coordinate.py), [tests/test_coordinates.py](../../../tests/test_coordinates.py).

The former shared Core/Operations field was split by the early181 prerequisite.
Both fields remain required canonical lowercase 40-character commits, and may
select the same commit with different package subdirectories. Current
Interpreters, SDK and Secrets select the identical Core f1e archive. Root SDK
uses its FastAPI extra while product recipes retain their own extras. Generated
destination equality and installed direct-URL provenance remain the evidence;
the separate historical product source/image coordinates do not advance.

#221 historically selected Interpreters388282ae42d3a5629707d24630cc079664112636
through this canonical input and the existing generator's root/CPK recipe
outputs. Coreb79, Operationsbc559, SDK2c5 and Secrets827 remain fixed. This
isolated diagnostic composition supplies the existing149 signer/147 client;
it does not select newer164/e074 work or change published image/catalogue
coordinates. The unchanged gate must validate generated bytes and installation.

Servers #245 selects the accepted shared-contract tuple: Core and Operations
`ba0bd45e7fa7673b837366f7f5da5f9159b0dee8`, SDK
`23500b1445dc6a748bd92a441e781d7f9ed90299`, Secrets
`d8849bbfe12b9c613ace71ed86531baab2695236`, and Interpreters
`67a0d3d13974314fbc49fe8ac9639b2d760216a7`. The maintained generator renders
all owned dependency destinations. Published product sources, image digests and
catalogue bytes remain unchanged; dependency selection is not publication or
live composition evidence. The initial target checkpoint is unvalidated.

## Historical initial #251 source adoption

Core and Operations now select accepted O2 merge
`05b5f28a624e6e03f1dadbe6ad77ece2bec09601`. Interpreters remains accepted
`95548fa62409f0b5b708380dfa0b32abd31d91a2`, SDK remains `a35e3a50`, and
Secrets remains `d1901723`. The canonical manifest, generated dependency URLs
and exact installed-provenance expectations must agree. Historical published
product descriptors/catalogue coordinates remain unchanged. This source
checkpoint is unvalidated until the normal owning gate; the coordinate generator
and its --check gate remain the authority for generated consistency.

## Current #251 compatible dependency adoption

The accepted owner chain now selects SDK #53
`9aa01ef7b2df6106f6ad87c1625a7feb93394b88`, Secrets #51
`28c9045c5d0aecf7471c151cae90ebb9ac88a123`, and Interpreters #199
`1b7997609d423d0b77b62e0c127a54d937a7da86`. Core and Operations retain
`05b5f28a624e6e03f1dadbe6ad77ece2bec09601`. The canonical manifest and
maintained generator supply dependency mirrors; existing exact installed
provenance expectations advance without weakening assertions or changing extras.
This supersedes the incompatible initial #251 selection. Owner gates passed;
the joined Servers gate remains required. Runtime source, witness logic,
qualified images, product publication coordinates and catalogue stay unchanged.

## Current #253 verifier-refresh dependency adoption

The accepted producer closure now selects Core and Operations
`012a7b8b7cc153cbf17b1a62513fab747eaad782`, SDK
`e289d6939b7e6432ffa5181789b0600bf8e3ffe2`, Secrets
`08076140178d59b91d585099136b7d8b6f51866b`, and Interpreters
`5f4e2b521a91f57289a19b0f1488db0d850f2f71`. All producer owning gates and
independent reviews passed before their actual merge outputs were selected.
Unlike the prior Operations-only adoption, Core now changes its managed-update
compiler to admit the closed retained-verifier refresh relation. Operations
checks the current authoritative public family at fresh planning and locked
first start. SDK/Secrets/Interpreter runtime source is unchanged.
Canonical coordinates, generated dependency mirrors and exact installed
provenance expectations move together; the unchanged owning gate checks their
consistency and actual installed family. Published product source/image and
catalogue coordinates are unchanged. This source checkpoint is unvalidated;
installed refresh and full #237/#225 acceptance are separate evidence.
Earlier coordinate accounts in this document are historical.

## Historical initial declaration-update dependency adoption (#254)

The canonical manifest now selects actual accepted Core/Operations #1998
`9861e536e79314005499ae07379f627bfb1599a2`, SDK #61
`d4e7c4d91c054f139e2971774ae5e37fc741262d`, Secrets #59
`165a7dc7abd75e1ba50b9494d0f0aabf0aa3c33c`, and Interpreters #206
`2b33ab15dc8f20cc85a458f95781a227a57bae49`. Ordered predecessor gates and
independent reviews passed. The maintained Docker coordinate generator updates
each consumer's existing package subset/extras; the exact Secrets expectation
moves with the manifest. Existing published product source/image descriptors
and catalogue bytes remain unchanged. No new image or installed declaration
cutover is claimed. The normal Servers gate must establish this selected tuple's
composition; client declaration authoring is separately described by its source
companions. Earlier dependency accounts in this document are historical.

## Current retained-selection correction adoption (#254)

The canonical upstream tuple now selects accepted Core/Operations #2005 merge
`73d87e99`, SDK #63 merge `1657cb91`, Secrets #61 merge `7ff1e771`, and
Interpreters #208 merge `fdba5f27`; full commits are in
`coordinates/server-products.json`. The maintained generator renders existing
package subsets/extras, and exact current installed-provenance expectations
advance together. Core preserves admitted selected versions through the supported
same-image declaration successor; Operations production and downstream runtime
source are unchanged. The earlier #254 planning failure remains historical;
this source adoption still requires the original coupled public Docker gate.
No scenario/assertion/runner change or new image publication is included.
Qualified Hello retains its immutable digest and actual installed Core `9861e536`
and SDK `d4e7c4d` provenance; source Dockerfile pins do not rewrite that artifact.

## Pending #280 required-configuration adoption

The source checkpoint selects accepted Core/Operations `ec61e2b`, SDK
`eff0909`, Secrets `b30e626`, and Interpreters `2365565`; full immutable commits
are in the canonical coordinates manifest.
Dependency mirrors and current installed-source expectations advance together.
Earlier dependency/evidence accounts above remain historical. This checkpoint
is unvalidated: pin edits do not establish installed compatibility, image
qualification or live acceptance. Existing package subsets/extras, native/base
images, runtime/license inputs, assertion strength and published product
source/image/descriptor/catalogue identities remain unchanged. The existing
coordinate generator and Docker-backed owning gate must verify the prepared
source; no validation result is claimed here.

## #341 Operations admitted-target handoff (unvalidated consumer checkpoint)

Operations advances alone to accepted CPK PR2056 merge
`b08d87668b7208042ecd8dda68770ccb9cdf41c1`; Core remains
`4cc1716bef4d7548ddb4cd343e53fa06bb447104`. Existing SDK, Secrets and
Interpreter pins and all published artifact coordinates remain unchanged.
The canonical field, package/Dockerfile mirrors and installed provenance
expectation advance together. Generator check and actual dependency resolution
remain obligations of the existing Docker suite; there is no resolver override,
image publication, deployment or compatibility-success claim in this pin edit.

## #346 fresh-only schema owner selection

The #346 checkpoint selected accepted CPK #2057 / PR #2058 merge
`a487fc0ed9b9c821256e4f4c065dd6bc6312331f`, whose tree matches the independently
reviewed and fully tested owner source. The existing generator rendered the
root dependency and both CPK Dockerfiles; the two existing installed-provenance
expectations select the same commit. Other upstream pins and published product,
descriptor and catalogue bytes are unchanged.

This supplies `install_schema(connection, *, require_empty=False)` for the
explicit initializer's future `require_empty=True` call under the owner's
existing namespace lock. Ordinary startup retains default create-or-verify
behavior. Generator write/check completed in Docker; this is source rendering
evidence, not installed compatibility, full bootstrap or live-state evidence.
The #346 implementation and owning suite remain separate obligations.

#349 selects accepted Core and Operations `fec0816281aeb83ede98616adcc4f96dfe5777a8`
through the existing coordinate generator. The tuple adds authorized workspace
product list/detail while preserving the accepted optional fresh-only schema
admission. The initial unchanged SDK, Secrets and Interpreters pins caused a
resolver conflict; the accepted aligned cohort below supersedes them. This source selection
is not a published-image or live-adoption claim. Concurrent bootstrap integration
must retain newer accepted pins and initialization behavior.


## #349 aligned Components dependency cohort

Current source selects accepted Core/Operations `fec0816281aeb83ede98616adcc4f96dfe5777a8`,
SDK `cd4722fbfb942e7c2467a39b3cd0e32ded4a90ac`,
Secrets `46e0718664c425d002f2420a6ad1f996be62b2c5` and
Interpreters `27457ca5eab6ae96d78146e7ea0c998b986feab3`.
SDK #72, Secrets #77 and Interpreters #230 passed their owning gates and
independent review before acceptance. Existing generation and current-source
provenance expectations advance together without changing predicates, extras,
runtime source or historical published-product identities. The previous #349
Core-only adoption failed at dependency resolution before collection; this
aligned cohort passed owning run 40739006086 before PR #350 merged as `fc4cd5b`.
The combined #348 bootstrap tree retains these exact generated bytes and still
requires its own owning gate. No resolver override, policy
roadmap adoption, image publication or live deployment is included. Earlier
cohort accounts above are historical; acceptance is recorded in the issue/PR.
## Current #351 dependency selection

#351 advances this source's existing dependency/provenance surface through
`coordinates/server-products.json`: Core 7afef43, Operations 802a4ce, SDK 220f631,
Secrets a3ca963, Interpreters 71ab335. These are actual accepted owner merges.
The canonical manifest carries full commits. Existing extras, runner, provenance
predicates and published product/image/catalogue identities are preserved.
Earlier cohort accounts below are historical. This checkpoint awaits the owning
Servers gate; pin selection alone is not installed or live acceptance.

## Secrets E adoption (#354)

The selected Secrets dependency is accepted develop merge
`09442303740ed2e648cf354e35dd61df93974b9c` (Secrets #85/PR #86), replacing the
historical #351 main-provider selection above. Core7af, Operations802a, SDK220f
and Interpreters71ab remain unchanged. The canonical manifest and existing
coordinate generator own the dependency recipes; existing provenance assertions
advance without weakening. Published product/image/catalogue identities remain
unchanged. The protected-input fixture now uses accepted E's four-value
initializer and normal credential seeding; no administrator grant is added.
The unchanged Servers Docker gate must establish this consumer's compatibility.
G #342 separately owns real-process policy mutation/readback and retained-upgrade
proof. Paused wildcard-seeding source-live scripts remain held; this adoption
neither repairs live state nor authorizes their execution or publication.

The #408 selection moves the shipping Operations package to `9b93ac2a` for
preview-backed draft revision. The authoring test manifest selects that same
Operations commit. Published product digests have their own release history.

The selected Docker interpreter creates an ordinary replacement on its declared network. This pin takes effect when the CPK service that executes the workspace’s activities runs the newly built image. Previously failed runs retain their history.
