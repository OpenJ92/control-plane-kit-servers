Source: [pyproject.toml](../../pyproject.toml).
Maintain this companion alongside its source and selected dependencies.

## Management edge dependencies (#471)

The [selected revisions](coordinates/server-products.json.md) give the server,
SDK, Secrets and Docker interpreter a single Core archive. The installed
package and CPK image must agree on the Core, Operations, SDK and interpreter
versions. Secrets is a separate service in the packaged installation.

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

For #313, existing generated dependency URLs select the accepted cohort in `coordinates/server-products.json`. Package subsets/extras, recipe behavior, base images and process identities are unchanged. This source dependency adoption does not change historical published product identities or enable confidential intake. Normal owner CI must establish installed compatibility.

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

Source: [pyproject.toml](../../pyproject.toml).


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

The generated requirements select Operations `2d10a61c` and Interpreters
`2274d974`, retaining Core `73d87e99`, SDK `1657cb91` and Secrets `7ff1e771`.
Package subsets and extras are unchanged. See the
[canonical coordinate account](coordinates/server-products.json.md) for exact
commits, preserved product provenance and pending owning-gate validation. This
dependency availability does not implement native adapter selection or dispatch.
Earlier selected-coordinate accounts below are historical.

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

Servers #228 adds the cloudflared connector implementation namespace to package
discovery for its bounded native reader. This is product-owned standard-library
code, with no SDK/process startup on import and no dependency-coordinate change.

The September 26 #181 dependency adoption selects Core and Operations f1e6cf2 through separately owned archive subdirectories, reviewed Interpreters4bb9d857, SDK22f1267b and Secrets43b742d1. The canonical upstream fields and generated installation mirrors agree; the unchanged owner gate checks generated bytes and installed provenance. Product descriptors, source coordinates and image digests remain unchanged. This is source dependency adoption, not completed process composition or live qualification.
Maintain this document alongside its source file. When the source or relevant imported contracts change, verify and update this companion in the same change.

This distribution includes the shared catalogue package and selected product implementation namespaces, and exposes the cpk CLI through the cpk-server client entrypoint. Package-data includes the generated catalogue and checksum. It does not start those product processes when the lightweight root is imported.

Core and Operations retain independent coordinate fields, currently both f1e6cf2
with their own package subdirectories. Accepted Interpreters4bb9d857,
SDK22f1267b and Secrets43b742d1 share the exact Core archive. SDK[fastapi]
selects FastAPI0.141.1 and Starlette1.6.0; Uvicorn and build dependencies still
use ranges, so exact CPK pins do not make the whole environment a lockfile.
Selected software availability does not wire the new awaited Operations path.

Dockerfile.test installs this combination on Python3.12. The owning package metadata test verifies installed direct-URL provenance for all five distributions in an isolated Python process and imports SDK verification/health/stdlib/FastAPI surfaces and checks the installed FastAPI/Starlette versions. This establishes installed source compatibility without starting a listener or granting authority. Product-specific Dockerfile SDK installation remains with each wrapper issue; this root package dependency does not qualify an existing published image.

Related source and evidence: [coordinates/server-products.json](../../coordinates/server-products.json), [scripts/apply_coordinates.py](../../scripts/apply_coordinates.py), [src/control_plane_kit_servers/__init__.py](../../src/control_plane_kit_servers/__init__.py), [tests/test_package_metadata.py](../../tests/test_package_metadata.py).

Servers #177 consumes the reviewed CPK secret-delivery selection/admission correction through this generated pin. The installation composition test exercises the real composer and public Operations translator with default and substituted references. This packages future material behavior; it neither authorizes runtime effects nor changes persisted intents.

Servers203 introduced the explicit Secrets dependency and packaging of products/secrets_server/src. This product owner imports only the actual public receiving codec and frames its value for topology. The lightweight catalogue/root remains independent of the service/process. Secrets selects the same Core/SDK pins already adopted here; its custody implementation is not copied into Servers.

#180 declares HTTPX directly (`>=0.27,<1`) for the gateway's bounded async health
relay, rather than relying on a transitive client dependency. Immutable CPK
package coordinates remain unchanged. This does not lock the entire transitive
resolution or publish an image.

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

#349 selects accepted Core and Operations `fec0816281aeb83ede98616adcc4f96dfe5777a8`
through the existing coordinate generator. The tuple adds authorized workspace
product list/detail while preserving the accepted optional fresh-only schema
admission. The initial unchanged SDK, Secrets and Interpreters pins caused a
resolver conflict; the accepted aligned cohort below supersedes them. This source selection
is not a published-image or live-adoption claim. Concurrent bootstrap integration
must retain newer accepted pins and initialization behavior.


## #349 aligned Components dependency cohort

Current generated dependencies and provenance expectations follow accepted
Core/Operations fec0816, SDK cd4722f, Secrets 46e0718 and Interpreters 27457ca
in `coordinates/server-products.json`. Predicates, extras, runtime behavior and
historical product identities are unchanged. The canonical coordinate companion
records the resolved packaging blocker; the owning Servers gate remains pending.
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
