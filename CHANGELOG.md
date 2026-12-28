# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.10.6] - 2026-12-28

### Changed

- Migrate `docker/docker-compose.npm.yml` to GeneFoundry Deploy Contract Standard v1: literal
  project name `mavedb-link` (C2), fleet-wide `${GF_IMAGE:-${MAVEDB_LINK_IMAGE}}` image
  reference (C3), explicit production volume name
  `${GF_DATA_VOLUME:-mavedb-data-data-2026-06-24-s4-r3-app-v0512}` (C5), and subnet registry
  block `${GF_INTERNAL_SUBNET:-10.251.6.0/28}` on the shared internal network (C6).

## [0.10.5] - 2026-12-23

### Changed

- Adopt `genefoundry-core` 0.2.1, pinned by commit, and refresh all locked dependencies.
- Bump `github/codeql-action` to v4.39.6; bound the container-security job at 30 minutes.

### Fixed

- `search_experiments` with target/organism/type facets counts every matching score set. It
  read only the first 100, so `total` was far too low (71 instead of 976 for human targets).
- `search_experiments` no longer ignores `authors` and `published` when a target facet is set.
- `get_variant_score` by HGVS searches the whole score set; a variant past row 200,000 was
  reported as `not_found`.
- `drop_na_columns=true` works on mirror-served scores and counts, as it does live.
- Mirror-served experiments report `num_score_sets` (it was null).
- `get_classified_variants` rejects a `calibration_urn` that belongs to another score set
  instead of labelling its classes with the requested one.
- Mirror and mapped-cache queries and CSV parsing run off the event loop, so one large score
  set no longer stalls other requests; the in-memory mapped-variant cache is bounded by rows.
- The stdio transport now stops on SIGTERM and Ctrl-C; a handler meant for the HTTP server
  swallowed both.

## [0.10.4] - 2026-12-03

### Changed

- Adopt `genefoundry-core` v0.2.0: enable 64 MiB runtime `PRAGMA mmap_size`, build-time `finalize_readonly_db()` (`ANALYZE` + `PRAGMA optimize`), and `DataVersionHeaderMiddleware` (`X-GF-Data-Version`).

## [0.10.3] - 2026-12-03

### Changed

- SQLite reliability and performance hardening: `RLock` + `BEGIN IMMEDIATE` read-write mapped-variant cache, bounded read-only mirror connection pool, LRU `fetched_at` pruning, re-vendored fleet conformance gates, and CI & Docker hardening (upstream mirror `data-2026-06-24-s4-r3` verified semantically unchanged).

## [0.10.2] - 2026-11-26

### Fixed

- `_meta.next_commands` no longer carries the caller's unvalidated input (GTS-CORE-TXT-04). A step forwards a URN or gene symbol only after it passes the identifier check. A search's page/widen step repeats the query only when it is at most 200 characters with no control or format characters (new `safe_echo` helper), otherwise the step is omitted. Affects `search_score_sets`, `search_experiments`, and the error steps of `get_score_set`, `get_variant_scores`, `get_mapped_variants`, `get_experiment`, `get_gene_score_sets` and `find_variant`.
- Facet validation messages (`targets`, `target_organism_names`, `authors`, `facet_mode`) are fixed text naming the parameter and no longer echo the caller's value.

## [0.10.1] - 2026-11-26

### Fixed

- A tool call now answers within a bounded total deadline (`MAVEDB_LINK_API__TOOL_DEADLINE`, default 45 s, retries included, so below a common 60 s client timeout) with a retryable `upstream_unavailable` instead of running past the client's timeout. A live unpaged upstream search (e.g. the unfiltered experiments browse without a mirror) times out at 30 s per attempt, and five attempts could exceed two minutes.
- `get_experiment`, `get_collection` and `get_classified_variants(calibration_urn=)` validate the URN before building the upstream URL: malformed or hostile input (control characters, spaces, `/`) is now `invalid_input` with `field` set, never an `internal` error from an invalid URL.
- `get_classified_variants` no longer puts the caller's `classification` value into its error message (GTS-CORE-TXT-04): the message is fixed text naming the parameter, with the allowed values in `allowed_values`.

## [0.10.0] - 2026-11-26

### Added

- Every list tool reports `_meta.pagination` (Response-Envelope Standard v1 §5): `total_count` (null when the total is unknown), `has_more`, `next_offset` and `next_cursor`. The tools page by `offset`, so `next_offset` is the continuation and `next_cursor` is always null. The block is present at every `response_mode` and describes the page as shipped, after a budget trim. The top-level `total`, `truncated` and `next_offset` are unchanged.

### Fixed

- `get_gene_score_sets` no longer answers an Ensembl gene id (`ENSG00000012048`), an HGNC id (`HGNC:1100`) or an NCBI Gene id (`NCBIGene:672`) with `not_found`. MaveDB's gene lookup is keyed by symbol, so the gene was never looked up and the answer read as "no MAVE data for this gene". The tool now returns `invalid_input` with `field`, `allowed_values` and the converter (`hgnc_resolve_symbol` or `hgnc_resolve_gene_by_xref`) in `_meta.next_commands` (Response-Envelope Standard v1 §2b), and does not query MaveDB.

## [0.9.0] - 2026-11-26

### Changed

- **Breaking:** every data tool's payload now sits under the Response-Envelope v1 §1 primary key, `results` (array) for a collection tool and `result` (object) for a record tool. List metadata (`total`, `returned`, `limit`, `offset`, `start`, `truncated`, `next_offset`, `next_start`) stays at the envelope top level, and the other keys of a collection tool stay beside `results`. `get_server_capabilities` and `get_diagnostics` are unchanged. Old key to new key:

  | Tool | Old | New |
  |---|---|---|
  | `search_score_sets`, `search_experiments` | `results` | `results` (unchanged) |
  | `get_gene_score_sets` | `score_sets` | `results` |
  | `get_variant_scores` | `rows` | `results` |
  | `get_variant_score` | `variants` | `results` |
  | `get_classified_variants` | `variants` | `results` |
  | `get_mapped_variants` | `mapped_variants` | `results` |
  | `find_variant` | `hits` | `results` |
  | `get_score_set`, `get_experiment`, `get_collection`, `get_hgvs_validation`, `get_score_distribution` | every top-level field `<field>` | `result.<field>` |

- Conformance: the vendored envelope schema now applies in full; the strict-xfail exclusion of the `result`/`results` rule is removed.

## [0.8.0] - 2026-11-26

### Added

- Response-Envelope v1.2 provenance (#145): every successful data result carries `_meta.source` (`mavedb`), `_meta.data_version` (the Zenodo release the mirror was built from, or `live` for a live read) and `_meta.retrieved_at` (RFC 3339 UTC, `Z`), at every `response_mode`. `retrieved_at` is the time of the upstream fetch: a mirror read reports the snapshot build, a cached read keeps the time of the fetch that filled the entry, and a result from several fetches reports the oldest. `_meta.data_source` and `_meta.mirror_as_of` are unchanged. `get_server_capabilities` and `get_diagnostics` are outside the rule.
- Every error envelope now carries `_meta.elapsed_ms` (argument-binding and unknown-tool errors lacked it).
- Conformance: the envelope JSON Schema (genefoundry-envelope v1.2.0, sha256-pinned) is vendored and every data tool is validated against it in-process; `tests/conformance/behaviour.py` is re-vendored with the provenance check.

### Known gaps

- The payload is still returned flat beside `success`; the schema's `result`/`results` primary key (v1 §1) is not met and is tracked by a strict-xfail test.

## [0.7.3] - 2026-11-21

### Fixed

- Mirror and live now return the same VRS ids and the same rows (#140). The dump stores the bare post-mapped VRS digest, so mirror-served reads returned `2NPp…` where live returns `ga4gh:VA.2NPp…`, and mirror and live rows could not be joined. The mirror repository now serves every stored digest as `ga4gh:VA.<digest>` on read (every post-mapped variant is an Allele, verified live). Existing mirrors self-heal on read; no rebuild or migration is needed.
- The `find_variant` cross-dataset rollup (`/variants/vrs/{id}`) is always live: the mirror only held same-allele rows from its snapshot, while live also matches the variant at the other levels (genomic/cDNA/protein), so the mirror answered with fewer rows. VRS resolution (variant URN or HGVS to VRS) stays mirror-served, so `_meta.data_source` reads `mixed`.
- `find_variant` accepts a bare 32-character VRS digest as well as `ga4gh:VA.<digest>`.

## [0.7.2] - 2026-11-21

### Fixed

- `get_mapped_variants` works again (#137). MaveDB removed `GET /score-sets/{urn}/mapped-variants` (HTTP 410); mapped variants now come from the NDJSON `GET /score-sets/{urn}/variant-details` export, streamed line by line so only each variant's mapping is held in memory. A legacy JSON-array body is still read. A truncated export (row count short of `X-Total-Count`, seen live as a 200) and a mid-stream drop are errors, never a silently short list; retryable statuses are retried. The lazy mapped-variant cache warm-up uses the same path.
- `current_only` (`get_mapped_variants`) and `only_current` (`find_variant`) cannot widen a result any more: MaveDB serves only each variant's current mapping. Their descriptions say so, and `false` adds a `note` to the response; `find_variant` no longer sends the parameter upstream.

## [0.7.1] - 2026-11-21

### Fixed

- Follow MaveDB's reshaped variant API (#136). `GET /variants/{urn}` now carries `scores`/`counts`/`mapped`/`postMapped` instead of `data.score_data`/`hgvsNt`/`mappedVariants`, so `get_variant_score` by URN and `find_variant` enrichment returned no score, and the live HGVS probe found no VRS and answered a false `not_found` for transcript `c.` input (e.g. `NM_000546.6:c.455C>T`, `ENST00000269305.9:c.455C>T`). The record is now read in its current shape (legacy keys as fallback), and the cross-dataset rollup calls `/variants/vrs/{id}` (the old `/mapped-variants/vrs/{id}` is a 301), which also returns the protein-level score sets for a coding variant.
- `find_variant` errors with `gene=` now offer a ready `get_gene_score_sets {"symbol": gene}` next command, and the `not_found` prose no longer uses call syntax that the gateway rewrote into a non-callable form.

## [0.7.0] - 2026-11-19

### Fixed

- `get_variant_scores` and `get_classified_variants` advertised `response_mode` but returned identical payloads at `compact` and `full` (contract truth; caught by the behaviour probe, router #314). `full` now adds record-level detail: `dataset_columns` (score vs count CSV columns, as `get_score_set` at full) and the calibration threshold ladder (`calibration`) respectively.

## [0.6.0] - 2026-11-18

### Changed

- Upgrade FastMCP 3.4 → 4.2.2 and MCP SDK 1.x → 2.x; supports the 2026-07-28 sessionless protocol era alongside the legacy handshake.
- Not-found reflection guard Layer 3 ported to the SDK 2.x `get_request_handler`/`add_request_handler` API; resource/prompt backstop now raises `MCPError(INVALID_PARAMS)` (-32602) instead of a bare exception (which SDK 2.x would send as JSON-RPC code 0).
- `ToolAnnotations` / `CallToolResult` use the SDK 2.x snake_case fields.

### Security

- MCP SDK 2.x echoes an unknown JSON-RPC method verbatim in the METHOD_NOT_FOUND error `data`; a new outermost low-level middleware strips it (both eras), and the log scrub now covers `mcp.server.runner` notification-drop records.

## [0.5.14] - 2026-11-13

### Changed

- Release built with genefoundry-router v0.10.17 reusable workflows (recovery/attestation fixes).
- CI: re-pin the reusable container CI/release workflows to genefoundry-router v0.10.17 (`2cd86e3`), picking up the release recovery-path (v0.10.14), validate-config evidence-predicate (v0.10.16), and recovery attestation / GHCR tag-race / partial-rerun fixes (v0.10.17).

## [0.5.13] - 2026-11-11

### Security

- authlib 1.9.5 (GHSA critical + 2 high/medium; patched >=1.9.1), joserfc 1.8.0 (>=1.7.6), dnspython 2.9.2 (>=2.9.0), fastmcp/fastmcp-slim 3.4.11 (>=3.4.10), opentelemetry-api 1.45.2 (>=1.45.1).

### Changed

- container-release.json image_allowlist: beartype now ships `hint/data/` modules (false positive of the data-path policy).
- Router reusable workflows re-pinned to v0.10.10 (refreshed control ledger).
- Full `uv lock --upgrade`; fastmcp floor raised to 3.4.10; GitHub Actions pins bumped (setup-python 7.1.0, setup-uv 10.3.2, codeql-action 4.39.1).

## [0.5.12] - 2026-10-20

### Security

- certifi 2026.10.19: drops emSign root CAs whose intermediate CA keys were compromised (critical).

### Changed
- Unify on Python 3.14 (`requires-python`, ruff/mypy targets, CI single-version matrix, router reusable workflows pinned to v0.10.5); cancel superseded PR runs; Dependabot no longer proposes Python minor jumps.

## [0.5.11] - 2026-10-20

### Security

- Upgrade `mcp` to 1.30.0 (requires `mcp>=1.30.0`), fixing unbounded session accumulation in the
  StreamableHTTP transport (Dependabot alert: resource exhaustion).

### Changed

- Dependency bumps: `ast-serialize`, `fastapi`, `librt`, `mypy`, `orjson`, `pydantic`,
  `pydantic-core`, `pydantic-settings`, `ruff`, `typer`, `typing-inspection`.
- CI/GitHub Actions bumps: `astral-sh/setup-uv` 10.3.0, `actions/upload-artifact` 7.0.2,
  `actions/download-artifact` 8.0.2, `github/codeql-action` 4.38.3; router reusable workflows
  pinned to `genefoundry-router` v0.10.4.

## [0.5.10] - 2026-10-03

### Fixed

- Run the release smoke stack in production mode against the exact immutable MaveDB bundle
  pinned by the application manifest, including the one-shot data initializer.

## [0.5.9] - 2026-10-03

### Fixed

- Verify the active, read-only MaveDB mirror against its pinned release at startup and publish
  the runtime-v1 identity and semantic query probe required by fleet data admission.
- Pin application release metadata to the provenance-complete `data-2026-06-24-s4-r3` bundle.

## [0.5.8] - 2026-10-03

- Update PyJWT to 2.15.0 and Ruff to 0.16.9, preserving the open GitHub Actions updates.
- Refresh the pinned Python 3.14 base image and router v0.9.3 reusable container workflows.


## [0.5.7] - 2026-09-18

### Changed

- Consolidated Dependabot maintenance updates: bumped Pydantic to 2.13.5, Typer to 0.27.2, Ruff to 0.16.8, and MyPy to 2.3.1.
- Updated reusable container workflow pins to genefoundry-router v0.9.1.
- Updated GitHub Actions pins for setup-uv (v10.1.0) and CodeQL (v4.38.0).
- Configured Dependabot grouping for Python dependencies and GitHub Actions.

### Fixed

- Fail closed on orphaned same-tag GitHub draft releases before creating the exact data tag.
- Advance the collision-free MaveDB data candidate to `-r3`; retain the audited orphan `-r2`
  draft unchanged.

## [0.5.6] - 2026-09-02

### Fixed

- Deploy: declare the image's numeric uid:gid in docker/docker-compose.npm.yml so the fleet
  controller can deploy the service; a guard test keeps `user` out of the release Compose files.

## [0.5.5] - 2026-08-31

### Fixed

- Bound each data-release tag to the exact reviewed build revision and added a
  revision-qualified release identity for the superseding MaveDB mirror.
- Re-download and verify exact remote asset identities and attestations
  immediately before promoting a draft release.
- Create and verify the exact immutable Git ref before opening a data-release
  draft; GitHub does not materialize a tag for an unpublished draft.

## [0.5.4] - 2026-08-31

- Consolidated runtime and workflow maintenance updates; mirror-primary and
  identity-aware live-backup behavior are unchanged.

## [0.5.3] - 2026-08-10

Consolidated Dependabot maintenance release. No MCP, API or data-contract
behaviour change.

### Security

- Updated locked `cryptography` to 50.0.0, closing CVE-2026-69247 without
  weakening the image vulnerability policy.

### Changed

- Updated Uvicorn to 0.52.1, Typer to 0.27.1, FastMCP to 3.4.6 and Ruff to
  the current 0.16.x release.
- Updated both CodeQL phases together to v4.37.6, provenance attestation to
  v4.2.2, and both reusable container workflows to reviewed router v0.7.4.

## [0.5.2] - 2026-07-30

Ships and tests on Python 3.14. v0.5.1 deliberately deferred the base-image jump because
`container-release.json`'s `data.image_allowlist` hardcodes `python3.12` site-packages
paths; this release moves the base, the allowlist and the CI interpreter together. No
runtime behaviour change.

### Changed

- **Runtime interpreter is now Python 3.14.** `docker/Dockerfile` re-bases both the
  `builder` and `prepared` stages onto
  `python:3.14-slim@sha256:cea0e6040540fb2b965b6e7fb5ffa00871e632eef63719f0ea54bca189ce14a6`
  (the fleet-current digest, matching clingen/mgi/orphanet and 10 further siblings), and
  the in-image `python3.12`/`pip3.12` cleanup paths follow.
- **`container-release.json` `data.image_allowlist` repointed to `python3.14`.** This is
  the coupling the base bump has to carry, and why Dependabot's Dockerfile-only PR could
  not be green: the router's OCI content inspector matches these paths literally against
  tar member names, so re-basing relocates all seven declared data-bearing files and the
  allowlist then matches nothing. Verified against the exported OCI layer of an actual
  local build — the seven members under
  `opt/venv/lib/python3.14/site-packages/mavedb_link/data/` match the allowlist exactly.
- **CI now tests on the interpreter the image ships.** `ci.yml` and `data.yml` move
  `python-version` 3.12 → 3.14. This is the substantive half of the change: before it,
  no gate had ever executed the 3.14 runtime that a bare base bump would have deployed.
- `.python-version` (which pinned 3.12) is removed so uv resolves the interpreter from
  `requires-python` instead of overriding CI's 3.14 back down to 3.12. Matches the
  fleet majority, which ships no `.python-version`.
- Classifiers gain `Programming Language :: Python :: 3.14`.

### Notes

- **`requires-python` stays `>=3.12`, and so do ruff `target-version` and mypy
  `python_version`.** Raising the floor to `>=3.14` was tried and reverted: the pinned
  reusable workflow `genefoundry-router/_container-ci.yml@86b11f7e` sets up only Python
  3.12 and then runs `uv lock --check` in the caller repo, so a `>=3.14` floor makes the
  container gate depend on uv fetching a 3.14 interpreter it does not have — here it
  resolved only to `cpython-3.14.0rc1`, a *release candidate*, and on a repo without a
  `.python-version` request it fails outright with `No interpreter found for Python
  >=3.14`. Fixing that properly means re-pinning the reusable workflow, which is
  operator-gated and out of scope. The floor is a packaging lower bound, not a claim
  about the tested runtime; the tested runtime is 3.14 and matches the image.
  orphanet-link reached the same conclusion independently in its own 3.14 migration.

## [0.5.1] - 2026-07-30

Dependency sweep. **This repo had no `.github/dependabot.yml`**, so Dependabot had only
ever run *security* updates against it — no version update had ever been proposed here.
"0 open Dependabot PRs" measured the absence of a watcher, not the absence of drift.

### Added

- **Dependabot coverage** (`.github/dependabot.yml`), fleet-standard four-ecosystem
  config: `uv` at `/`, `github-actions` at `/`, and `docker` + `docker-compose` at
  `/docker`. Weekly Monday, Europe/Berlin, staggered 04:00–04:45, 5 open PRs per
  ecosystem, `deps`/`ci` commit prefixes.

### Changed

- **Swept 30 of 97 locked packages** — the first blanket `uv lock --upgrade` this repo
  has had. FastAPI 0.137.2→0.141.1, uvicorn 0.49.0→0.52.0, mcp 1.28.1→1.29.0,
  fastmcp 3.4.4→3.4.5, mypy 2.1.0→2.3.0, ruff 0.15.18→0.16.0, typer 0.26.7→0.27.0,
  websockets 16.0→17.0, certifi 2026.6.17→2026.7.22, plus 21 further transitives.
  No packages added or removed; pyproject floors unchanged (this repo's convention is
  a permissive floor plus a major upper cap, not floor == locked).
- **Ruff rule set is now pinned with `select` instead of `extend-select`.** Ruff 0.16
  grew its *implicit* default rule set from 59 to 413 rules; `extend-select` would have
  silently inherited ~350 unopted rules. The rule list is unchanged and already a
  superset of the pre-0.16 default (E4/E7/E9 + F), so lint policy is byte-identical.
- Refreshed the `python:3.12-slim` base digest (`423ed6ab` → `57cd7c3a`). Deliberately
  **not** a Python minor-version jump: `container-release.json`'s `data.image_allowlist`
  hardcodes `opt/venv/lib/python3.12/site-packages/...` paths that the router's OCI
  content inspector matches against, and a base jump would relocate them.
- Bumped SHA-pinned Actions: `actions/checkout` → v7.0.1 (container-security.yml was a
  whole major behind at v6.0.3), `actions/setup-python` → v7.0.0, `astral-sh/setup-uv`
  → v9.0.0, `actions/attest-build-provenance` → v4.1.1.

### Fixed

- **Three SHA pins whose version comment lied.** `actions/upload-artifact@043fb46d` was
  labelled `v6` but is **v7.0.1**; `actions/download-artifact@3e5f45b2` was labelled `v7`
  but is **v8.0.1** (comments corrected, pins were already right).
  `github/codeql-action@ed410739` is an annotated **tag object**, not a commit, so
  Dependabot could not track it and it had silently frozen at v4.35.3 — repinned to the
  commit `f205ea1c` (v4.37.4) per the ratified fleet decision.
  `actions/attest-build-provenance@43d14bc2` had the identical tag-object defect.
- `test_data_workflow_is_draft_first_and_non_overwriting` asserted a literal action SHA
  prefix, so every legitimate version bump arrived as a red test. It now asserts the real
  invariant: provenance is attested by a *digest-pinned* action (any full 40-hex SHA).
- Synced `CITATION.cff` `version:`, which had drifted to 0.4.5 while the package was at
  0.5.0.

## [0.5.0] - 2026-07-15

MCP contract-hardening sweep (fleet-wide). Behaviour Conformance v1 gate: **0 fail /
0 UNGATED** (was non-conformant).

### Changed

- Re-vendored the behaviour conformance gate from genefoundry-router `56db958`
  (`docs/conformance/behaviour.py` blob `c69801687`) so live MCP contract checks
  treat not-found example probes as inconclusive and keep empty auxiliary objects from hiding counted rows.

### Fixed

- **Every error envelope now carries protocol `isError: true`.** Errors are returned as
  `ToolResult(structured_content=..., is_error=True)` at the envelope chokepoint (both a
  raised exception and a body that returns `success:false`), and the argument-binding
  middleware sets `is_error=True` too. A client that branches on `isError` previously read
  every failure as a successful call.
- **`error_code` is now the closed six-value fleet enum** (`invalid_input`, `not_found`,
  `ambiguous_query`, `upstream_unavailable`, `rate_limited`, `internal`). Off-enum codes are
  mapped onto it (`data_unavailable`→`upstream_unavailable`, `response_too_large`/
  `validation_failed`→`invalid_input`, `internal_error`→`internal`), with the specific cause
  retained additively in a new `error_subtype` field. Capabilities/resources taxonomy synced.
- **Silent-empty facet filters now error instead of returning `success:true, 0 rows`.**
  `target_types` is a declared `enum` (`protein_coding | regulatory | other_noncoding`, exactly
  the values the runtime accepts); `targets`, `target_organism_names`, and `authors` are
  validated against the mirror corpus and reject an unmatched value with a naming
  `invalid_input`. An unrecognised value is no longer indistinguishable from "the data has none".
- **`search_experiments` unfiltered browse is served from the local mirror** (was a ~30s unpaged
  live `/experiments/search`), so the front door returns in milliseconds. Text/author searches
  stay live.

### Changed

- **Tool-surface budget:** `output_schema` is suppressed on every tool and
  `FastMCP(dereference_schemas=False)` is set — surface **11,226 → 6,517 tokens (−42%)**,
  `outputSchema` share 41% → 0%. `structuredContent` is unaffected (every tool returns a dict).
- **`find_variant` takes a single required `variant` anchor** (auto-detects VRS id / variant URN /
  HGVS), replacing the all-optional `vrs_id`/`variant_urn`/`hgvs` trio so the tool is
  schema-probeable. The old parameter names remain accepted as aliases (non-breaking).
- Schema examples corrected so a schema-derived call resolves: `get_experiment` (experiment URN),
  `get_collection` (collection URN), `get_classified_variants` (a calibrated score set), and
  `get_variant_score` (a full variant URN first).

### Added

- Vendored Behaviour Conformance v1 gate (`tests/conformance/behaviour.py` +
  `test_behaviour_v1.py`, byte-identical from genefoundry-router) and wired the behaviour probe
  into `conformance.yml`.

## [0.4.7] - 2026-07-14

### Fixed

- **The mirror build could not produce a bundle at all**, so no schema-4 data release existed
  and the service could not run in production (which requires schema 4.0.0). Three defects
  compounded: the ingest bounds had been calibrated on 2026-07-10 measurements MaveDB has since
  grown past (`archive has more than 10000 entries`, then `archive expanded size exceeds 16 GiB`);
  and the data release tag was derived from the upstream dump date alone, so re-building the same
  dump under a newer schema collided with the published release instead of creating a new one.
- The data release tag now identifies `(dump, schema)` as `data-<date>-s<schema>`, and the schema
  is read from the database rather than asserted as the literal `"4.0.0"` in the metadata payload.
- **The NPM overlay's `tmpfs` was an unquoted YAML flow sequence**, so Compose could not start the
  container at all (`invalid mount path: 'mode=1777'`).

## [0.4.6] - 2026-07-14

### Fixed

- **The NPM overlay's `tmpfs` was an unquoted YAML flow sequence, so the deploy could not
  start.** `tmpfs: [/tmp:rw,noexec,nosuid,size=512m,mode=1777]` is parsed by YAML as five
  separate entries — `['/tmp:rw', 'noexec', 'nosuid', 'size=512m', 'mode=1777']` — so Docker
  treated `mode=1777` as a mount path and `docker compose up` failed with
  `invalid mount path: 'mode=1777' mount path must be absolute`. Quoting it makes it the
  single mount option string it was meant to be.

## [0.4.5] - 2026-07-14

### Changed

- **The NPM deployment pulls the released image instead of building from source.**
  `docker/docker-compose.npm.yml` carried `build:` (plus a local `mavedb-link:latest` tag
  that existed only to name that build), so a deploy rebuilt the image on the server even
  though CI had already published an attested, digest-addressable image to GHCR. Both the
  `mavedb_data_init` sidecar and the `mavedb_link` server now run the same released image
  via `MAVEDB_LINK_IMAGE`, pinned to a digest and failing closed when it is unset — the
  same contract `docker/docker-compose.prod.yml` already applies to both services.
  Nothing else in the overlay changed: `container_name`, the Compose project name, the
  healthcheck, `depends_on`, networks and volumes are all preserved, so the deployed
  topology and the persisted MaveDB release bundle are untouched.

## [0.4.4] - 2026-07-13

### Fixed

- Release evidence now states the data contract this repository actually
  declares. The reusable release workflow hardcoded `data-independent` and a
  fixed `data_requirements: {"mode":"none"}`, so every published manifest
  claimed mavedb-link binds to no data at all, while `container-release.json`
  declares `data-bound` with an immutable pinned MaveDB mirror bundle
  (`data-2026-06-24`) and its digest. Because `_require_data_binding` returns
  early for a data-independent contract, the binding assertion in the evidence
  chain was silently skipped as well.
- Re-pin both container workflows to the corrected container standard
  (`86b11f7e`), which sources the contract and the exact data identity from
  `container-release.json` and seals them into the capture artifact. This is an
  evidence-only re-release: the v0.4.3 image and attestations were sound.

## [0.4.3] - 2026-07-13

### Added

- Split mirror materialization out of the server: a one-shot `mavedb-data-init`
  sidecar downloads and verifies the pinned MaveDB bundle into `/data/reference`
  and exits; `mavedb-link` waits for `service_completed_successfully` before it
  serves.
- Declare the sidecar in `container-release.json` under `service.auxiliary` with
  its `init` role, `approved-networks` egress (the bundle is fetched from GitHub
  Releases), and its exact `writable_targets` (`/data`, `/tmp`), so the central
  fleet compose gate authorizes it **by role, never by name**.

### Changed

- Adopt the GeneFoundry container-release caller workflow and code-only
  production image release configuration bound to the published MaveDB
  `data-2026-06-24` external mirror artifact.
- Production now runs `mavedb-link-data pull` in the init sidecar rather than
  `bootstrap`, so advancing the pinned bundle installs exactly that release
  instead of reusing whatever mirror the volume already holds.
- Consolidate storage onto the two writable targets the fleet compose policy
  approves. The immutable mirror (`/data/reference`, opened `mode=ro`) and the
  deletable mapped-variant cache (`/data/cache`) now share the single `mavedb-data`
  volume at `/data`, and scratch is a size-capped tmpfs at `/tmp` (was
  `/tmp/mavedb-link`, which the image's `TMPDIR` now also points at). The cache
  stays outside the reference root, which the production config still enforces.
- Harden both services to the Container & Deployment Hardening Standard:
  digest-pinned untagged image, `read_only` rootfs, `cap_drop: [ALL]`,
  `no-new-privileges`, `deploy.resources.limits` (cpus/memory/pids) instead of the
  service-level `pids_limit`, no `deploy.resources.reservations`, bounded
  `json-file` logging, no published ports, and the standard `GF_HEALTHCHECK_HOST`
  healthcheck.
- Inline the compose service definitions: top-level `x-*` anchors are emitted
  verbatim by `docker compose config` and are rejected as unapproved fields.

## [0.4.2] - 2026-07-12

### Security

- Redact upstream HGVS-resolution failures before they reach caller-visible
  error envelopes, including the live fallback path.

## [0.4.1] - 2026-07-11

### Security

- Guard the FastMCP-core not-found reflection surface. FastMCP core (pinned
  `>=3.4.4,<4.0.0`) reflects the caller's OWN requested tool name / resource URI
  / prompt name back to the caller and to logs BEFORE any backend middleware
  runs. A new `mavedb_link/mcp/notfound_guard.py` closes every observed
  sub-surface with fixed, input-free messages built from constants only:
  a registry preflight in `on_call_tool` returns a name-free `not_found`
  envelope for an unknown tool (no `_meta.tool` echo); an `on_read_resource`
  boundary re-raises a URI-free `ResourceError`; a protocol-handler backstop
  wraps the raw CallTool/ReadResource/GetPrompt handlers (the only layer that
  covers the unknown-prompt echo, `Unknown prompt: '<name>'`, even though MaveDB
  registers no prompts); and a validation-log scrub filter neutralizes the
  FastMCP/MCP-SDK log records that echo the raw name/URI (`Tool cache miss for
  <name>`, `Handler called: ... <uri>`, and the root-logger `Failed to validate
  request: ...` for a malformed URI). Caller self-reflection surface (the hostile
  bytes are supplied by, and reflected to, the same caller) — defense in depth;
  research use only. No success schema or error-envelope shape changed.

## [0.4.0] - 2026-07-11

### Security

- Adopt Response-Envelope Standard v1.1 untrusted-content fencing for MaveDB
  depositor/curator prose. Externally sourced free text is now emitted as a typed
  `untrusted_text` object (`kind`/`text`/`provenance`/`raw_sha256`) at the MCP
  serialization boundary, so hosts and the router treat retrieved content as
  data — never instructions. NFC normalization strips only the ratified
  control/zero-width/bidirectional code points; scientific symbols, tabs, and
  newlines are preserved, and `raw_sha256` digests the pre-normalization bytes.
  Defense in depth; research use only.
- Enforce the v1.1 untrusted-text limits over the WHOLE response (fenced
  object-count and total bytes across all rows), applied after the token-budget
  guard at the envelope boundary. A breach returns a typed `response_too_large`
  error (new error code) rather than silently omitting content.
- Never echo attacker-influenceable upstream error bodies into caller-visible
  strings. Upstream 4xx/5xx response bodies are severed at the API client
  (`_raise_for_status` raises fixed, status-keyed messages; the body is neither
  surfaced nor logged), `get_hgvs_validation` returns a fixed rejection reason,
  and diagnostics no longer exposes raw upstream detail. A defensive
  `sanitize_message` strips the fence's forbidden control/zero-width/bidi/NUL
  code points from every caller-visible message/error string (error envelopes,
  diagnostics, HGVS validation) as belt-and-suspenders.

### Changed (BREAKING)

- The following MaveDB free-text fields change type from `string` to the v1.1
  `untrusted_text` object: `get_score_set` `short_description` / `abstract_text`
  / `method_text`; `get_experiment` `short_description` / `abstract_text` /
  `method_text`; `search_score_sets` (and `get_gene_score_sets`) row
  `short_description` (plus `abstract_text` / `method_text` in full mode);
  `get_collection` `description`; and the calibration ladder's
  `baseline_score_description` / `notes` wherever it is emitted
  (`get_score_set` `score_calibrations`, and the `calibrations` block of
  `get_variant_scores` / `get_variant_score` / `get_score_distribution`).
  Consumers that read these as bare strings must update to read `.text` from the
  typed object. No sibling field duplicates the prose. The tool output schemas
  declare the `kind: untrusted_text` literal, including list-item schemas for the
  discovery arrays (`search_score_sets`/`get_gene_score_sets`/`search_experiments`)
  and the calibration array items.

## [0.3.0] - 2026-07-10

### Security

- Enforce exact configurable Host and Origin allowlists across every HTTP
  route, with safe loopback defaults, wildcard rejection, explicit production
  proxy hosts, and native FastMCP protection in depth. FastMCP is upgraded to
  3.4.4 while preserving structured argument-validation error envelopes.

### Changed (BREAKING)

- Host and Origin admission is now default-deny outside the configured
  loopback values. Non-loopback and reverse-proxy deployments must list their
  exact public names in `MAVEDB_LINK_ALLOWED_HOSTS` and browser origins, when
  used, in `MAVEDB_LINK_ALLOWED_ORIGINS`.

## [0.2.0] - 2026-07-10

### Added

- Per-call research-use disclaimer: `_meta.unsafe_for_clinical_use` is now
  stamped `True` on every tool response -- success and error paths alike -- at
  every `response_mode` (`minimal`/`compact`/`standard`/`full`), including
  argument-binding failures raised by the MCP middleware. Previously the
  disclaimer was only static text (server capabilities, README); it is now
  also an in-band `_meta` flag per the fleet's Response-Envelope Standard v1.
  This is additive only -- no envelope keys were renamed, removed, or
  restructured, and no version literal changed.

### Security

- Hardened remote artifact ingestion with validated manual redirect handling,
  incremental metadata and download limits, trusted digest and size checks,
  streamed SHA-256 provenance, atomic installation, bounded decompression, and
  strict tar/ZIP member policies that reject traversal, duplicates, links, and
  special files.

## [0.1.2] - 2026-07-03

### Fixed

- MCP `initialize` now advertises the real package version in
  `serverInfo.version` instead of leaking the FastMCP framework version
  (previously `3.4.2`). The `FastMCP(...)` instance in
  `mavedb_link/mcp/facade.py` was constructed without a `version=` argument,
  so FastMCP fell back to its own framework version; it is now built with
  `version=__version__`. `/health` was already correct and is unchanged.

### Changed

- Single-source versioning: `pyproject.toml` `[project].version` is now the
  sole source of truth. `mavedb_link.__version__` is derived at import time
  from the installed distribution metadata (`importlib.metadata.version`)
  instead of a hardcoded literal, so a version bump only has to be made in one
  place. This keeps `pyproject.toml`, the installed metadata, `__version__`,
  and the advertised `serverInfo.version` a single value. A new
  `tests/unit/test_version_single_source.py` guard locks the invariant against
  future drift.
