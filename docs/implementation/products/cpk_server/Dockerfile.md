Source: [products/cpk_server/Dockerfile](../../../../products/cpk_server/Dockerfile).
Maintain this companion alongside its source and selected dependencies.

The grandparent image for #456 installs the [child 08 release coordinates](../../coordinates/server-products.json.md) through the normal CPK product recipe. The restored database and installed service have separate qualification evidence under Servers #456.

## Current #367 connector-label correction

Select supported Interpreters backport
`a26586e9f075c2f8f525c0b5bb2c4294e93c66cf` from deployed `ed5ca565`,
carrying Interpreters #239 while preserving the deployed provider-policy code.
Core `7afef43`, Operations `c31dafd`, SDK `220f631` and Secrets `094423`
remain selected. The CPK process recipe installs the corrected interpreter through its existing dependency URL and extras. No other recipe input or process behavior changes.

The backport passed its full owning Docker gate; Servers composition validation
is pending. This source selection does not publish an image or upgrade the
retained installation. Later adoption requires a same-producer CPK/Secrets pair,
observed image-account admission and actual-pair qualification. Earlier dependency
accounts below describe their named historical checkpoints.

For #341, the unchanged coordinate generator renders this recipe's existing
dependency subset from the accepted Core/Operations `4cc1716b`, Interpreters
`bd08b931`, SDK `464df26c`, Secrets `067678fb` cohort. Full hashes live in
the canonical manifest. Extras, base images, process behavior and published
identities stay unchanged. The released owning-gate retry is pending.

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

Source: [products/cpk_server/Dockerfile](../../../../products/cpk_server/Dockerfile).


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

The existing generator advances only Operations to `2d10a61c` and Interpreters
to `2274d974`. Core/SDK pins, extras, process entrypoint and image hardening
remain unchanged. This recipe has not yet passed the complete owning gate and
does not change any published image. See the
[canonical coordinate account](../../coordinates/server-products.json.md) for
the pending selected-composition validation and separate semantic adapter work.
Earlier selections below are historical.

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

Source startup now supplies CPK_WRAPPER_CONFIGURATION_FILE for the existing
product-specific mounted 0444 public control file. Common receiver V2 is required;
no default key, private bootstrap rename, UID, port or listener change is made.

Historical context follows; the current adoption above governs selected dependencies.

The September 26 #181 dependency adoption selects Core and Operations f1e6cf2 through separately owned archive subdirectories, reviewed Interpreters4bb9d857, SDK22f1267b and Secrets43b742d1. The canonical upstream fields and generated installation mirrors agree; the unchanged owner gate checks generated bytes and installed provenance. Product descriptors, source coordinates and image digests remain unchanged. This is source dependency adoption, not completed process composition or live qualification.
Maintain this document alongside its source file. When the source or relevant imported contracts change, verify and update this companion in the same change.

This is the shared process-image build lane for all three CPK descriptors.
It installs the independently coordinate-selected Core and Operations commits and the
Interpreters commit with Cloudflare, Docker, gateway and public-DNS extras.
Available interpreter software is distinct from the selected process mode and
from workspace authority. The recipe contains no provider credentials or
Docker socket mount.

The Python base is tagged and Uvicorn uses a lower bound, so source pins
do not make the entire build immutable. Product source is copied from the
checkout, owned by the cpk account, and run under numeric UID 10001. The default
command starts the server module; EXPOSE 8080 does not publish a host port.
Database, auth and interpreter bootstrap inputs are supplied at runtime.

Review dependency changes against the actual selected commits, not current
upstream heads. Building this recipe does not establish the published digest
or verify its account/HOME/protected-file behavior; those are separate image
identity and numeric-recipient witnesses.

Related source and evidence: [coordinates/server-products.json](../../../../coordinates/server-products.json), [products/cpk_server/bootstrap.contract.json](../../../../products/cpk_server/bootstrap.contract.json), [products/cpk_server/src/control_plane_kit_servers_cpk_server/server.py](../../../../products/cpk_server/src/control_plane_kit_servers_cpk_server/server.py), [products/cpk_server/tests/live_numeric_bootstrap.py](../../../../products/cpk_server/tests/live_numeric_bootstrap.py), [products/cpk_server/tests/test_image_bootstrap.py](../../../../products/cpk_server/tests/test_image_bootstrap.py).

The recipe selects Core and Operations f1e6cf2 by distinct package URLs.
Interpreters4bb9d857 and SDK22f1267b share the exact Core archive. SDK[fastapi]
retains FastAPI0.141.1 and Starlette1.6.0. The canonical generator owns these
URLs. Ordinary source-image witnesses establish selected dependency composition,
not published health qualification.

Servers200 source main now requires the public control.json artifact documented
in bootstrap.contract.json. The recipe still copies only product src: synthetic
private test authority and grant/header files are never image inputs. UID10001
reads the explicit0444 readonly file mount in the source smoke. Historical image
coordinates remain unchanged; current source dependencies are selected independently above.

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
