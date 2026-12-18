# Oasis Library follow-ups

This first rebrand adapts React 16, Material UI 4 and Webpack 4, preserving the
Django schema, folder/content API and export contracts. Larger changes need
separate review and verification.

## Dependency and framework maintenance

The 8 October 2026 `npm audit` reports **100 dependency vulnerabilities** (7 low,
27 moderate, 51 high, 15 critical). This is an inherited dependency inventory,
not an application exploitability assessment. A successful build is not security
remediation.

Upgrade active Axios, Immer, Lodash, Moment and XLSX with workflow tests. Remove
unused direct dependencies after verifying references: this audit found no source
imports for react-pdf, react-codemod, chart.js, react-chartjs-2, font-awesome, csv,
papaparse, downshift, react-image-picker, react-keyed-file-browser,
react-sortable-tree, react-cookie, js-cookie, keycode or react-dnd. Recheck current
advisories during upgrade. Evaluate React, Material UI and bundler migrations
together, preserving keyboard navigation, dates/metadata, multipart upload and
offline chunk loading.

The curator workspace loads separately from visitors. Further bundle reduction
should remove redundant modules. Browserslist’s compatibility dataset remains old.

The isolated preview runs pinned Django 5.2/DRF 3.16 and the device runs
`requirements-device.lock.txt` on SQLite. Legacy `requirements.txt` remains only for
upstream provenance. A PostgreSQL/public deployment recipe is no longer planned:
the central library lives in kuwala-station (18 Dec 2026).

## Publication and access

Follow [the architecture](OASIS_LIBRARY_ARCHITECTURE.md) for immutable
versions/releases. Standard active-staff session login now protects the private
device curator; add distinct curator/reviewer/publisher roles and server-enforced
approval. Loopback restriction alone is a development boundary. Published readers must expose only approved immutable
versions without staging/private authoring metadata. Upload and active flags
do not establish approval; recorded review does not certify expert advice.

Visitor search over approved releases is now served by the station's signed
library packs (installed from the manager, PR #28), not by this curator. The search
adapter here stays restricted to private curator drafts.

Export version paths, ZIP library transfers and batch spreadsheet imports are
now fenced (batch originals must be staged under the device `imports` folder).
Rights/source records and release artifacts still need validation before wider
remote access. Export creates a local build; it does not activate or
publish it to Oasis.

## Localisation and scale

Add reviewed Chichewa, Swahili, Zulu and French visitor packs. Curator interface copy
is in resources; Django API validation/error messages remain English and would
need gettext catalogues. Do not translate document attribution. Test long labels with speakers. Membership/counts load the
selected version's lightweight folder tree and counts; document lists use bounded
server pagination and subtree search. The document editor loads field names and the
document's own values, then searches each field's values on the server as the
curator types (`/api/metadata/?type=&q=`), so vocabulary size does not slow it.

## Protected central library and downloads

Superseded (18 Dec 2026): the protected central library and signed per-box pack
downloads are built and run from kuwala-station (`central_library/`,
`deploy/pack-installer/`). [The original requirements](OASIS_CENTRAL_LIBRARY_FUTURE.md)
are kept for history.

## Existing parallel work

Chat streaming, Jetson inference, extraction/vector maintenance, remote trial
exposure and release activation remain in their existing workstreams. The private
index queue delegates to the existing station maintenance commands in new draft
directories. It does not add a second ingestion pipeline or activate a reader release.
The [private device deployment process](OASIS_DEVICE_DEPLOYMENT.md) now supplies
supervised operation, durable queued jobs, maintenance, backups and paired recovery.
Remote management runs behind Access at `/manage`, and curators can cancel a
queued or running indexing job. Resource scheduling remains a follow-up.
The adapter follows the station importer's shared limit, currently 128 PDFs in a reviewed snapshot.
Larger index packages, scoped/incremental indexing and resource scheduling belong
in that existing pipeline workstream; the paginated catalogue can browse more
records without claiming those records have matching published indexes.
