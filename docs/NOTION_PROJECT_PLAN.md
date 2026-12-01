# Notion Implementation Plan - Cloud Data Platform

## Project outcome

Build and document a real-data, end-to-end cloud data platform that demonstrates:

`Public feeds (streaming + batch) -> controlled ingestion -> S3/Databricks -> Bronze -> Silver -> Gold -> data quality -> BI`

with:

`Terraform + GitHub Actions/OIDC + Unity Catalog + Secrets Manager + monitoring + cost controls`

The platform monitors natural hazards and maritime activity across sources: earthquakes and disaster alerts,
vessel traffic, ocean buoys, river/stream gauges, and active fires. It is a data-engineering portfolio project,
so the goal is a small, understandable production-style solution rather than a large architecture.

Revision note (2026-11-06): the platform was re-planned from a macroeconomic source set (World Bank Indicators,
FRED Economic Series) to a cross-source Earth-monitoring lakehouse. Six public sources are now `Selected`:
EMSC (earthquakes), AISstream (vessel positions), NASA FIRMS (active fires), USGS Water Data (gauges),
NOAA buoys, and GDACS (disaster alerts). P3 and P4 were completed against the retired World Bank and FRED
sources; they stay in this plan as completed legacy history and their evidence is kept unchanged. The current
roadmap continues at P4c. ADR-008 (streaming ingestion path), ADR-010 (always-on producer runtime) and ADR-011
(streaming compute and budget) were accepted on 2026-11-12. ADR-012 (re-scoped Supabase operational source) was
left `Proposed` and was later superseded on 2026-12-01 (see the next note). Only Afonso moves an ADR to `Accepted`.

Revision note (2026-12-01): the Supabase/Fivetran ingestion path and the automated source-discovery agent were
withdrawn (ADR-014 and ADR-015), the ingestion architecture is fixed at exactly three paths, Flink streaming ETL (P9)
and SageMaker predictive analytics (P10) were added as planned phases, and the remaining future phases were
renumbered. ADRs written before 2026-12-01 keep the old phase identifiers; the "Phase renumbering map (2026-12-01)"
below is the bridge between the two numberings.

Earlier revision note: this version adds a phase for the ephemeral MWAA environment, moves Terraform to the start
of the project (persistent + ephemeral stacks), turns the open technical questions into ADRs, and adds a
branch -> cleanup -> PR workflow. The old "P8 - Terraform" phase no longer exists: Terraform is built
incrementally in P1 and P2, and reviewed in P13.

Fixed decisions: MWAA is used directly (no local Airflow) as an ephemeral environment created and destroyed with
Terraform; Terraform starts in P1; raw data, secrets and the budget live in a persistent stack that a destroy can
never touch. See `AGENTS.md` (D-001 to D-016) for the full list.

## Phase overview

| Phase | Name | Main outcome |
|---|---|---|
| P0 | Decisions and bootstrap | **DONE** — ADRs accepted, guardrails ready. Sources and business questions later re-planned on 2026-11-06 |
| P1 | Persistent foundation | **DONE** — Terraform persistent stack, S3 raw, IAM, secrets, budget, Unity Catalog |
| P2 | Ephemeral MWAA | **DONE** — repeatable create/destroy of MWAA with a hello DAG |
| P3 | API 1 ingestion (legacy) | **DONE** — World Bank Indicators -> S3 raw -> Bronze (source retired 2026-11-06) |
| P4 | API 2 ingestion (legacy) | **DONE** — FRED -> S3 raw -> Bronze (source retired 2026-11-06) |
| P4b | NASA FIRMS batch ingestion | **DONE** — three VIIRS satellites -> S3 raw -> Bronze via COPY INTO (2026-11-10) |
| P4c | Always-on foundation (EMSC, USGS, NOAA, GDACS) | **DONE** — one container on ECS Fargate -> Kinesis -> Firehose -> S3 landing -> scheduled serverless Auto Loader job -> Bronze (closed 2026-12-01 with one deferred item) |
| P5 | dbt Silver + Gold | **CURRENT — not started.** Models, tests, snapshots and seeds over NASA FIRMS, EMSC, USGS, NOAA and GDACS |
| P6 | Data quality + quarantine | Rejected records visible and explained |
| P7 | daily_pipeline | Daily MWAA DAG for FIRMS ingestion, Bronze load, dbt build and dbt test |
| P8 | AISstream scale-out | AISstream producer -> Kinesis -> Firehose -> S3 landing -> scheduled Auto Loader job -> Bronze (ADR-008, ADR-010, ADR-011, ADR-013) |
| P9 | Flink streaming ETL and curated features | **Planned / not started.** Independent Kinesis consumer: Flink DataStream ETL -> S3 processed landing -> Auto Loader -> separate Delta staging (ADR-016, Proposed) |
| P10 | SageMaker predictive analytics | **Planned / not started.** Training from Delta, Model Registry, inference from Flink features, predictions back into Delta Gold (ADR-017, Proposed) |
| P11 | CI/CD with OIDC | PR checks and merge-to-main deployment (persistent stack only) |
| P12 | AI/BI dashboards | Hazard, maritime and data-quality dashboards |
| P13 | Hardening | Security, cost, idempotency, docs, evidence |

The implementation should be portfolio-ready: reproducible, observable, secure enough for a demo environment, and easy to explain in an interview.

The target architecture has exactly **three ingestion paths** feeding the same Databricks lakehouse: batch through
MWAA and COPY INTO (NASA FIRMS), raw streaming archive through Firehose, and processed streaming ETL through Flink.
Three paths is not three sources: the six selected public sources are unchanged. Firehose and Flink are independent
Kinesis consumers; Firehose preserves the original events and Flink produces enriched or aggregated output in a
separate S3 prefix. Do not describe the platform as real-time end to end: Firehose keeps the near-real-time,
incremental micro-batch model, and Flink adds file rolling, checkpoint commits and Auto Loader latency before its
output is queryable in Delta. Complex Event Processing (CEP) is out of scope.

## Phase renumbering map (2026-12-01)

| Old ID | Name | New ID |
|---|---|---|
| P8 | Fivetran ingestion path | **withdrawn** (ADR-014) |
| P8b | AISstream scale-out | **P8** |
| (new) | Flink streaming ETL and curated feature pipeline | **P9** |
| (new) | SageMaker predictive analytics | **P10** |
| P9 | GitHub Actions + OIDC CI/CD | **P11** |
| P10 | Databricks AI/BI dashboards | **P12** |
| P11 | Security, reliability and portfolio hardening | **P13** |
| P12 | Source discovery agent | **withdrawn** (ADR-015) |

Completed phases keep their identifiers (P0, P1, P2, P3, P4, P4b, P4c) because evidence files, merged PRs, branches
and accepted ADR text refer to them. P5, P6 and P7 are unchanged. The withdrawn numbers are not reused.

ADRs written before 2026-12-01 keep the **old** identifiers: ADR-008 mentions P8b, ADR-009 mentions P12 and P9, and
ADR-006 mentions P11. Their bodies are historical records and are not rewritten; this map is the bridge. ADR-014
records the same map.

---

# 0. How to build this in Notion

Create one main Notion page called:

**Cloud Data Platform - Build Tracker**

Inside it, create these databases.

## Database A - Tasks

Use these properties:

| Property | Type | Suggested values |
|---|---|---|
| Task | Title | Task name |
| Phase | Select | P0 Decisions, P1 Foundation, P2 MWAA, P3 API 1 (legacy), P4 API 2 (legacy), P4b FIRMS, P4c Always-on, P5 dbt, P6 Quality, P7 Pipeline, P8 AISstream, P9 Flink, P10 SageMaker, P11 CI/CD, P12 BI, P13 Hardening |
| Status | Status | Not started, In progress, Blocked, Review, Done |
| Priority | Select | Must, Should, Could |
| Component | Multi-select | AWS, S3, IAM, Databricks, Unity Catalog, Python, Airflow/MWAA, dbt, Terraform, GitHub Actions, Flink, SageMaker, BI, Docs |
| Depends on | Relation | Relation to Tasks |
| Definition of Done | Text | Testable completion criteria |
| Verification | Text | Command/check used |
| GitHub | URL | PR/issue/commit |
| Notes | Text | Decisions, risks, follow-ups |

Use **Status** as the main board view.

Create these views:

- **Board - by Status**
- **Roadmap - by Phase**
- **Blocked**
- **Must Have**
- **Portfolio Ready**

## Database B - Architecture Decisions

Properties:

`ADR ID | Decision | Status | Date | Area | Context | Decision | Alternatives | Consequences`

Use this for source selection, ingestion modes, runtime placement, streaming compute, incremental strategy,
snapshot strategy, networking decisions, and anything else that changes architecture.

## Database C - Data Sources

Properties:

`Source | Mode | Type | Owner/Provider | API/Connector | Auth | Frequency | Grain | Expected Volume | Raw Path | Destination | Status | Notes`

`Mode` is mandatory: Streaming, Polling or Batch. Alert thresholds and watched regions are not a source: they are
the `alert_rule` and `watch_region` dbt seeds (ADR-014).
Status values: Not selected, Shortlisted, Selected, Ready, Retired.
Do not mark a source "Ready" until its endpoint/connector, authentication approach, expected response shape, and
destination are known. A property that has not been verified must say "To verify in spike"; never invent endpoints,
rate limits or volumes.

## Database D - Portfolio Evidence

Properties:

`Evidence | Phase | Type | Location | Status | Notes`

Examples:

- architecture diagram
- screenshot of successful Airflow run
- screenshot of Databricks lineage
- dbt docs screenshot
- data quality dashboard
- GitHub Actions successful run
- Terraform plan output
- README section

This database is important because every major phase should leave visible proof that it works.


## Notion vs repository

Notion is for tracking. OpenCode only sees the repository, so anything the agent needs must exist in the repo:
ADRs in `docs/decisions/`, sources in `docs/data-sources.md`, business questions in `docs/business-questions.md`,
the current phase in `AGENTS.md`. Mirror these into Notion, never the other way round.

---

# 1. P0 - Decisions and project bootstrap

**Goal:** remove ambiguity before writing implementation code.

> **Legacy (2026-11-06):** P0 was completed against World Bank Indicators, FRED and Supabase. The two macro
> sources were retired and the business questions were replaced. This section remains as history; current source
> decisions live in `docs/data-sources.md`, `docs/business-questions.md`, ADR-008 and ADR-010 to ADR-012.
> **Superseded on 2026-12-01:** the Supabase/Fivetran path was withdrawn too (ADR-014). The completed checkboxes
> below record what was done then and are not rewritten.

### Repository bootstrap (OpenCode, first PR)

- [x] Inspect the repo and confirm it only contains documentation.
- [x] Add `.gitignore` (env files, Terraform state, dbt artifacts, profiles, caches).
- [x] Create `docs/decisions/` with an ADR template and index.
- [x] Create `docs/data-sources.md` and `docs/business-questions.md`.
- [x] Create ADR-001 to ADR-004 as `Proposed` (options and trade-offs only).

### Decisions (Afonso, with OpenCode shortlists)

- [x] Accept or amend ADR-001 (how Bronze is loaded and who runs it) — **Accepted: COPY INTO via SQL Warehouse**
- [x] Accept or amend ADR-002 (quarantine boundary) — **Accepted: Hybrid (ingestion structural, dbt semantic)**
- [x] Accept or amend ADR-003 (where dbt runs) — **Accepted: dbt from MWAA execution context against SQL Warehouse**
- [x] Accept or amend ADR-004 (MWAA ephemeral operating model) — **Accepted: GitHub Actions create/destroy, private subnets + NAT**
- [x] Accept ADR-005 (RDS PostgreSQL operational source for Fivetran) — **Accepted (superseded by ADR-007 on 2026-10-13)**
- [x] Define business questions the Gold layer and dashboard must answer, **before** choosing APIs — **replaced on 2026-11-06 by BQ-001 to BQ-005**
- [x] Shortlist and choose **API 1** — **World Bank Indicators API** (retired 2026-11-06)
- [x] Shortlist and choose **API 2** — **FRED Economic Series API** (retired 2026-11-06)
- [x] Choose the **SaaS/DB source** for Fivetran — **Supabase PostgreSQL** (`macro_watchlist_db`; re-scoped by ADR-012, Proposed)
- [x] Record each source in `docs/data-sources.md` and in the Data Sources database.
- [x] Define a rough data grain for each source.
- [x] Define target catalog and schemas in Unity Catalog — **Catalog: `dwh_dev`; Schemas: `bronze`, `silver`, `gold`, `quarantine`, `snapshots`, `raw_fivetran`**
- [x] Define environment naming convention (`dev` and `prod` only if actually needed).

### Manual prerequisites (Afonso)

- [x] AWS: MFA on the root account, an admin identity that is not root, and an **AWS Budget with alerts** created before anything billable.
- [x] Databricks: confirm the workspace plan/type and that it supports a storage credential and an external location on S3
      plus a SQL Warehouse.
- [x] Fivetran: confirm whether the Databricks destination is available on the plan; otherwise mark P8 optional.

### Definition of Done (historical)

- ADR-001 to ADR-005 are `Accepted` (ADR-005 superseded by ADR-007).
- API 1 (World Bank Indicators), API 2 (FRED), and SaaS/DB (Supabase PostgreSQL) were no longer placeholders.
- Data sources had expected schemas/grains documented in `docs/data-sources.md`.
- The Gold/dashboard questions were defined and the chosen sources could answer them.
- Cost guardrails exist (AWS Budget $10/month with alerts at 50%, 80%, 100% actual and 100% forecasted).
- The Databricks workspace capability is confirmed.
- No implementation depends on an undocumented service.

The 2026-11-06 replan keeps the cost guardrail for batch sources only. Streaming and TB-scale extensions are
covered by ADR-011 and are not bound by the $10/month guardrail or by Databricks Free Edition limits.

---

# 2. P1 - Persistent foundation: Terraform + S3 + IAM + Unity Catalog

**Goal:** establish the minimum secure platform that never gets destroyed, and build it as code from the start.

### Terraform bootstrap

- [x] Decide and document the Terraform state approach (remote S3 backend; native lockfile locking since DynamoDB is out of scope).
- [x] Document how the state bucket itself is bootstrapped.
- [x] Create `infra/terraform/aws/persistent` and `infra/terraform/databricks` with `fmt` / `validate` / `plan` passing.

### AWS tasks (persistent stack)

- [x] Raw/landing S3 bucket: versioning, SSE-S3, public access blocked, `prevent_destroy`, no `force_destroy`.
- [x] Separate S3 location (or bucket) for MWAA DAGs and `requirements.txt`, also persistent.
- [x] Define the raw path convention and document it.
- [x] IAM roles/policies with least privilege.
- [x] Secrets Manager entries (names and structure only, no secret values in Git).
- [x] AWS Budgets managed in Terraform (or the manual budget documented and imported).
- [x] Resource tagging convention for cost attribution.
- [x] Validate that no credentials are stored in Git.

**Note:** The Supabase PostgreSQL source (`macro_watchlist_db`) is a manual prerequisite (create project, schema,
tables, read-only user). The AWS persistent stack only holds the secret container. No RDS resource is created in
the persistent stack. (Supersedes the previous RDS note from ADR-005, superseded by ADR-007 on 2026-10-13;
re-scoped by ADR-012, Proposed.)

> **Superseded on 2026-12-01:** the Supabase secret container was withdrawn from the persistent stack (ADR-014).
> The paragraph above is the record of what P1 created at the time and is not rewritten. The `raw_fivetran` schema
> created in the Databricks stack was removed in the same change.

### Databricks / Unity Catalog tasks

- [x] Confirm the Unity Catalog metastore / workspace relationship.
- [x] Storage credential and IAM role, resolving the external-ID circular dependency (verify the current documented procedure).
- [x] S3 external location.
- [x] Target catalog `dwh_dev` and the `bronze`, `silver`, `gold`, `quarantine`, `snapshots`, `raw_fivetran` schemas (Fivetran destination schema prefix to be confirmed in P8).
- [x] Baseline grants for pipeline, BI, and developer access.
- [x] SQL Warehouse: smallest size, short auto-stop.
- [x] Verify Databricks can read the intended S3 location without hard-coded cloud credentials.

### Definition of Done

- The persistent stack is created from Terraform and `plan` shows no drift.
- S3 exists and follows the immutable raw design.
- Unity Catalog governs the target schemas with least-privilege grants.
- A small S3 -> Databricks smoke test passes (a test file under a non-raw prefix).
- Budget and alerts exist.

### Evidence to save

- `terraform plan` / apply output (without secrets)
- Unity Catalog catalog/schemas screenshot
- smoke test result

---

# 3. P2 - Ephemeral MWAA environment: create, run, destroy

**Goal:** prove that MWAA can be created for a work window and destroyed afterwards without losing anything important,
before any real pipeline depends on it.

### Tasks

- [ ] Create `infra/terraform/aws/ephemeral` (VPC/subnets, NAT or the accepted networking option from ADR-004, security groups, MWAA execution role, MWAA environment, log configuration).
- [ ] Pin the Airflow version and constraints; confirm they are supported by MWAA.
- [ ] Point MWAA at the persistent DAG location so a rebuilt environment loads DAGs and `requirements.txt` automatically.
- [ ] Configure the Secrets Manager backend so connections/variables survive a rebuild.
- [ ] Write a `hello_world` DAG that reads one secret and writes a small object under a **test** prefix (never the raw prefix).
- [ ] Write `docs/runbooks/mwaa-up-down.md`: exact create command, destroy command, expected duration, expected cost, post-destroy checklist.
- [ ] Add a DAG import/parse test that runs without MWAA.
- [ ] Run one full cycle: apply -> run DAG -> collect evidence -> destroy. Record how long creation and deletion took.
- [ ] Verify after destroy that the persistent stack (raw bucket, DAG bucket, secrets, budget, Unity Catalog) is untouched.
- [ ] Verify nothing billable is left running.

### Definition of Done

- One complete apply -> DAG run -> destroy cycle is documented with measured time and cost.
- Destroying the ephemeral stack leaves all persistent resources intact.
- A rebuilt environment needs no manual configuration.

### Evidence to save

- Airflow UI with the successful `hello_world` run
- CloudWatch log sample
- runbook with measured durations
- post-destroy check (console / Cost Explorer)

---

# 4. P3 - World Bank ingestion (legacy): Python -> Airflow -> S3 -> Bronze

**Goal:** complete the first real ingestion path end to end.

> **Legacy (2026-11-06):** completed against World Bank Indicators, a source retired on 2026-11-06. The code and
> evidence stay in the repository until a later chore removes the retired source. Do not extend this phase.

Client logic is tested with `pytest` and recorded fixtures without MWAA running. The DAG run happens inside one planned MWAA window (see the P2 runbook).

### Tasks

- [x] Create a source-specific API client for World Bank Indicators.
- [x] Implement authentication/configuration through secrets or environment variables (no auth required for World Bank).
- [x] Implement pagination (page + per_page).
- [x] Implement rate-limit handling.
- [x] Implement bounded retries with backoff.
- [x] Validate response shape.
- [x] Write raw JSON to the immutable S3 path (`s3://<bucket>/api/world_bank_indicators/ingest_date=YYYY-MM-DD/`).
- [x] Generate a batch identifier.
- [x] Include ingestion-date information.
- [x] Add technical metadata for Bronze.
- [x] Create the first Bronze Delta table using the mechanism accepted in ADR-001 (COPY INTO via SQL Warehouse).
- [x] Test a successful run.
- [x] Test an expected API/schema failure.
- [x] Test a retry/idempotency scenario.

### Definition of Done

A real API call produces a dated raw object in S3 and a usable Bronze table, with metadata and a clear failure path.

### Evidence to save in Notion

- successful ingestion log/screenshot
- S3 object path
- Bronze table preview
- failure/retry example

---

# 5. P4 - FRED ingestion (legacy)

**Goal:** prove the architecture handles more than one API shape.

> **Legacy (2026-11-06):** completed against FRED, a source retired on 2026-11-06. The code and evidence stay in
> the repository until a later chore removes the retired source. Do not extend this phase.

### Tasks

- [x] Build FRED client independently from World Bank client.
- [x] Reuse common ingestion utilities only where genuinely useful.
- [x] Handle FRED's pagination (limit + offset), rate limits (120 req/min), and API key auth.
- [x] Write FRED raw payloads to its own S3 prefix (`s3://<bucket>/api/fred_economic_series/ingest_date=YYYY-MM-DD/`).
- [x] Add FRED Bronze table (`<catalog>.bronze.fred_economic_series`).
- [x] Add validation for source-specific fields.
- [x] Test a bad payload/validation path.
- [x] Confirm both APIs can coexist in the same daily pipeline without overwriting each other's raw data.

### Definition of Done

Two real APIs run through the same platform pattern while preserving source-specific logic and raw data.

---

# 5b. P4b - NASA FIRMS batch ingestion

**Goal:** add the first current source: a scheduled HTTP batch ingestion of active-fire detections into immutable
S3 raw storage and Bronze, without depending on MWAA for the client tests.

NASA FIRMS is the only source that follows the MWAA batch pattern. Read the source entry in `docs/data-sources.md`
first; every property not verified there says "To verify in spike".

### Tasks

- [x] **Spike:** verify endpoint, authentication (e.g. API key), rate limits, response format, terms/licence and
      expected volume. Save real recorded samples (never synthetic stand-ins for the real shape) under
      `tests/fixtures/nasa_firms_fires/` and record the findings in `docs/data-sources.md`.
- [x] Create a source-specific client, separate from orchestration.
- [x] Read credentials/configuration from environment variables or AWS Secrets Manager; never hard-code them.
- [x] Implement bounded retries with backoff and respect the documented rate limits.
- [x] Validate the response shape before writing a successful ingestion.
- [x] Write raw payloads to the immutable path `s3://<bucket>/api/nasa_firms_fires/ingest_date=YYYY-MM-DD/`.
- [x] Generate a batch identifier and include ingestion metadata.
- [x] Load Bronze (`dwh_dev.bronze.nasa_firms_fires`) with the mechanism accepted in ADR-001 (COPY INTO via SQL Warehouse).
- [x] Add source-specific field validation.
- [x] Test: successful run, expected schema failure, and rerun/idempotency (no raw overwrite).
- [x] Add the DAG task that runs the client, with a client import/parse test that runs without MWAA.

### Definition of Done

A real NASA FIRMS call produces dated raw objects in S3 and a usable Bronze table with the standard technical
metadata, the spike samples and findings are committed, and the failure/retry path is tested.

Met on 2026-11-10: batch `nasa_firms_fires_20261110T005534Z_35c6528c151f` wrote three raw objects (139 253 rows
in total) and loaded them into `dwh_dev.bronze.nasa_firms_fires`; a same-day rerun skipped all three satellites
and added nothing. The retry/backoff and payload-failure paths are covered by
`tests/test_core_http.py` and `tests/test_firms_client.py`. Evidence: `docs/evidence/P4b-evidence.md`.

Advancing "Current phase" to P4c is deliberately not done here: P4c is blocked until ADR-008, ADR-010 and
ADR-011 are `Accepted`, which is Afonso's decision.

### Evidence to save

- successful ingestion log/screenshot
- S3 object path
- Bronze table preview
- spike notes and fixture paths
- failure/retry example

---

# 5c. P4c - Always-on foundation (EMSC, USGS, NOAA, GDACS)

**Goal:** prove the always-on ingestion path with one Python container on ECS Fargate that runs a WebSocket
consumer for EMSC and polling loops for USGS Water Data, NOAA buoys and GDACS, publishing every message to
Kinesis, delivering it through Amazon Data Firehose to an S3 landing prefix, and landing it in Bronze through a
scheduled serverless Auto Loader job. This is near-real-time ingestion with incremental micro-batch processing,
not real-time.

ADR-008, ADR-010 and ADR-011 were accepted on 2026-11-12 and ADR-013 on 2026-11-30. The phase ran end to end on
2026-11-30/12-01 and was closed on 2026-12-01 with one deferred item: the container-restart duplicate measurement.

### Tasks

Spike each source separately, saving real samples under `tests/fixtures/<source_name>/` and recording findings in
`docs/data-sources.md`:

- [x] `emsc_earthquakes` (WebSocket)
- [x] `usgs_water_gauges` (polling)
- [x] `noaa_ocean_buoys` (polling)
- [x] `gdacs_disaster_alerts` (polling)

Then:

- [x] Package one Python container image with the EMSC WebSocket consumer and the three polling loops (runtime per ADR-010).
- [x] Read configuration and any credentials from environment variables or AWS Secrets Manager.
- [x] Implement reconnection, bounded retries/backoff, validation and bounded queueing.
- [x] Publish each record as one newline-terminated JSON line, so Firehose objects are valid JSON Lines.
- [x] Write the producer runtime and its Terraform root; keep Kinesis, Firehose and the container out of the persistent stack.
- [x] Create the Kinesis stream (1 shard, 24 h retention), the Firehose delivery to the S3 landing prefix and the
      scheduled serverless Auto Loader job (ADR-013).
- [x] Use one landing prefix, `stream/year=YYYY/month=MM/day=DD/hour=HH/`, with no dynamic partitioning; the four
      Auto Loader streams share the prefix, each with its own checkpoint, and filter on the `source` column.
- [x] Keep the S3 landing bucket inside the streaming root, with a deterministic name, a lifecycle rule, and
      destroyed together with the root.
- [x] Create the streaming job paused, resume it after the streaming apply, and pause it before the destroy.
- [x] Land messages into `bronze.stream_emsc_earthquakes`, `bronze.stream_usgs_water_gauges`,
      `bronze.stream_noaa_ocean_buoys` and `bronze.stream_gdacs_disaster_alerts`.
- [x] Route invalid messages to `s3://<bucket>/quarantine/stream/<source>/` with source and batch context.
- [x] Keep checkpoints in a non-raw location (Unity Catalog managed storage or a separate checkpoint bucket).
- [x] Deploy the container to ECS Fargate and verify it keeps running with reconnection (one task stayed `HEALTHY`
      for the whole 5.4 h window with no restarts; the reconnect path is covered by unit tests, and no forced
      reconnect was exercised in the window).
- [x] Add producer tests that run without AWS (310 tests pass), and a job restart from the Auto Loader checkpoint
      that does not re-read processed files (verified: the duplicate counts did not change after the pause/resume).
- [ ] **DEFERRED — measured container restart that shows the expected duplicates. Deferred by Afonso's decision on
      2026-12-01; this item is not completed.** Only the job restart from the Auto Loader checkpoint was measured,
      never a container restart. The producers deduplicate in memory only, so a container restart is expected to
      republish the snapshot it holds and to produce duplicates that Silver must remove. It has to be measured in a
      future window that runs the streaming stack, and this checkbox stays open until then.
- [x] Measure the Kinesis-to-Bronze latency instead of promising a figure.
- [x] Document the manual apply/destroy procedure for the streaming stack and its cost while applied.

### Definition of Done

The four always-on sources reach their `bronze.stream_*` tables end to end through Kinesis, Firehose, an S3
landing prefix and a scheduled serverless Auto Loader job, invalid messages are visible in Quarantine, each spike
sample and finding is committed, a job restart from the checkpoint is verified without re-reading processed
files, the measured latency is recorded, and the streaming stack is applied and destroyed manually without
touching the persistent stack.

A container restart measured and documented as expected duplicates (the producers deduplicate in memory only) was
**deferred by Afonso's decision on 2026-12-01**, so the phase was closed without it. Only the job restart from the
Auto Loader checkpoint was measured. The deferred checkbox stays open in Tasks above and is not recorded as done.

### Evidence to save

- Firehose objects in S3 per source
- streaming job run
- Bronze previews per source
- quarantine example
- measured Kinesis-to-Bronze latency
- restart-from-checkpoint evidence (the container-restart duplicate measurement was deferred, not captured)
- spike notes and fixture paths

### Measured results (2026-12-01, first real window)

First real run of the always-on path, 2026-11-30T21:38:37Z onwards. Stack applied manually: 22 resources
(streaming), then 1 added / 2 changed / 1 destroyed for the task definition revision 2, and 6 Databricks
resources. Drift checks returned `No changes` after each apply. One ECS task, `HEALTHY` from 21:39:03 with no
restarts during the window.

Ingestion:

- Landing prefix `stream/`: 19 objects at the start of the window, 169 objects at 02:52Z, delivered hour by hour.
- 26 scheduled runs, all `TERMINATED / SUCCESS` (25 between 22:10 and 02:10, plus the 02:40 catch-up run).
  Duration 211-244 s, median 225 s.
- Bronze row counts at the end of the window: `stream_emsc_earthquakes` 315 rows / 305 distinct `message_id`,
  `stream_gdacs_disaster_alerts` 553 / 375, `stream_noaa_ocean_buoys` 402 / 402,
  `stream_usgs_water_gauges` 146 / 136.

Measured Kinesis-to-Bronze latency (`_ingested_at` minus envelope `ingested_at`), excluding the first run that
loaded the pre-existing backlog:

| Source | p50 | p90 | p99 | max |
| --- | --- | --- | --- | --- |
| `emsc_earthquakes` | 373 s | 586 s | 654 s | 655 s |
| `gdacs_disaster_alerts` | 249 s | 255 s | 256 s | 257 s |
| `noaa_ocean_buoys` | 558 s | 571 s | 578 s | 578 s |
| `usgs_water_gauges` | 560 s | 580 s | 586 s | 586 s |

That is the 10-minute schedule plus the 60-second Firehose buffer, not a property of the sources. The first run
showed a 5 550 s maximum because it drained data produced at 20:21 and loaded at 21:54.

Duplicates found in Bronze, by `message_id`:

- `gdacs_disaster_alerts`: 178 ids stored twice, identical payload, in two different landing objects with the same
  `_ingested_at` second. Firehose at-least-once delivery, not a producer defect.
- `usgs_water_gauges`: 10 ids stored twice, same shape (identical payload, two objects, no time gap).
- `noaa_ocean_buoys`: none.
- `emsc_earthquakes`: 10 ids stored twice with **two different payloads** and up to 4 811 s between them. These are
  legitimate EMSC revisions of the same event, not duplicates; Silver must keep the latest version per event.

Restart from the Auto Loader checkpoint: the job was paused at 02:19Z and resumed at 02:29:44Z. The 02:20 tick was
lost (resuming does not replay a missed tick), so the 02:40 run had to drain about 20 minutes of backlog and did it
in 266 s. Row counts grew by 75 (emsc +20, noaa +41, usgs +14, gdacs +0 because its feed answered HTTP 304) and the
duplicate counts stayed exactly the same, so no processed file was re-read. The checkpoint volume holds four
checkpoints whose `commits/` count matches the number of runs, and during the chained run the counts differ per task
(30/30/29/29) as expected.

Quarantine: one object, `quarantine/stream/emsc_earthquakes/ingest_date=2026-11-30/20261130T234353Z-*.ndjson`
(276 bytes), `reason: bad_value_shape`, `detail: unknown action 'delete'`, payload
`{"action":"delete","data":"20261130_0000386"}`. EMSC retracts events with an `action: delete` message; the
producer rejects it instead of dropping it silently, and the record survives in the persistent quarantine bucket
rather than in the landing bucket that is destroyed with the stack. Handling retractions is Silver work, not P4c.

Not measured, and deferred by Afonso's decision on 2026-12-01: the container restart that would show the expected
duplicates (the producers deduplicate in memory only, so a restart should re-publish the current snapshot). Only the
job restart from the Auto Loader checkpoint was measured, above. The deferred checkbox in Tasks stays open.

The window was closed on 2026-12-01T03:09Z: the job is paused, the task is at zero and `terraform destroy` removed
the 22 streaming resources (0 added, 0 changed, 22 destroyed). The landing bucket returned 404 afterwards, the
quarantine bucket survived, and the four checkpoints and the four `bronze.stream_*` tables were left untouched, so a
later apply resumes from the same checkpoint instead of re-reading files.

---

# 6. P5 - dbt Silver + Gold + tests + snapshots

**Goal:** convert the Bronze sources (NASA FIRMS, EMSC, USGS, NOAA, GDACS) into analytics-ready data that answers
BQ-001 to BQ-005. AISstream arrives later, in P8.

## Seeds (static configuration)

- [ ] Create the `alert_rule` and `watch_region` dbt seeds as CSV files committed in the repository (exact path defined in this phase), replacing the withdrawn Supabase operational database (ADR-014).
- [ ] Define the columns of both seeds. `alert_rule` keeps the columns documented in ADR-007 and ADR-012; any column not defined there is decided in this phase.
- [ ] Read both seeds through `ref()`: `dim_alert_rule` reads `alert_rule`, and the region dimension reads `watch_region`.
- [ ] Add tests for the seed primary keys and accepted values.

## Silver / staging

- [ ] Configure the dbt Databricks adapter (connection via environment variables, no committed `profiles.yml` with real values; run location per ADR-003).
- [ ] Create source definitions for each Bronze table (batch and stream).
- [ ] Create one staging model per source (FIRMS, EMSC earthquakes, USGS gauges, NOAA buoys, GDACS).
- [ ] Standardize names and data types.
- [ ] Deduplicate records where required.
- [ ] Normalize dates, identifiers, coordinates and categorical fields.
- [ ] Implement business rules that belong in transformation, not ingestion.
- [ ] Resolve the common spatial key open question (candidate: H3; resolution to be decided in this phase) and document it.

## Gold / marts

- [ ] Decide the analytical grain of each fact table against `docs/business-questions.md` (draft grains there still need Afonso's confirmation).
- [ ] Create dimension models (e.g. `dim_region`, `dim_fire_detection`, `dim_gauge_station`, `dim_buoy_station`, `dim_disaster_event`, `dim_alert_rule`). `dim_alert_rule` reads the `alert_rule` seed and the region dimension reads the `watch_region` seed; neither reads an external database.
- [ ] Create fact models (e.g. `fact_fire_detection`, `fact_gauge_observation`, `fact_buoy_observation`, `fact_disaster_event`, `fact_alert_evaluation`).
- [ ] Document how the same earthquake appearing in EMSC and GDACS will be reconciled.
- [ ] Add a stable metric layer for dashboard KPIs.
- [ ] Document business definitions.

## Data quality

- [ ] Add not-null tests where appropriate.
- [ ] Add unique tests where appropriate.
- [ ] Add relationship tests for foreign keys.
- [ ] Add accepted-value tests where business domains are controlled.
- [ ] Add source freshness/recency checks where useful.
- [ ] Add custom tests for important business rules.

## Snapshots

- [ ] Identify an entity whose attribute history is meaningful (e.g. a gauge, buoy or disaster event).
- [ ] Implement a dbt snapshot using SCD2 semantics.
- [ ] Verify historical versions can be reconstructed.

### Definition of Done

`Bronze -> dbt Silver -> dbt Gold` builds successfully over the Bronze sources (NASA FIRMS, EMSC, USGS, NOAA,
GDACS), the `alert_rule` and `watch_region` seeds are committed and tested, quality tests are meaningful, and at
least one historical change is represented through a snapshot.

---

# 7. P6 - Data quality + quarantine

**Goal:** demonstrate what happens when data is bad instead of silently accepting or dropping it.

### Tasks

- [ ] Define which records are invalid vs merely incomplete.
- [ ] Implement the quarantine boundary accepted in ADR-002 and keep the diagram, README and AGENTS.md consistent with it.
- [ ] Define validation rules at the correct layer.
- [ ] Create a Quarantine destination/table.
- [ ] Persist rejection reason.
- [ ] Persist source/batch metadata with rejected records.
- [ ] Add a quality summary: ingested rows, rejected rows, failed tests, freshness.
- [ ] Create a reproducible bad-record test fixture.
- [ ] Verify that valid and invalid records follow separate paths.

### Definition of Done

A controlled invalid-record scenario is visible in the Quarantine path and in the data-quality reporting.

---

# 8. P7 - daily_pipeline on MWAA

**Goal:** orchestrate the daily batch pipeline over the MWAA environment proven in P2.

The environment is created for planned windows only. Each window: apply the ephemeral stack, run/observe the DAG, capture evidence, destroy.
The always-on sources (EMSC, USGS, NOAA, GDACS, AISstream) run continuously in their own container and are never orchestrated by MWAA.

### Tasks

- [ ] Add the NASA FIRMS batch ingestion task.
- [ ] Add FIRMS S3 availability/check tasks.
- [ ] Add the FIRMS Bronze load step (mechanism per ADR-001).
- [ ] Add the dbt build step over the batch and always-on Bronze tables (runner per ADR-003).
- [ ] Add the dbt test / data-quality step.
- [ ] Add the final mart-availability check.
- [ ] Configure retries, timeouts, and failure visibility.
- [ ] Test a full successful run inside one MWAA window.
- [ ] Test a controlled failure and recovery inside a window.
- [ ] Destroy the environment and confirm the persistent stack is intact.

### Definition of Done

One Airflow DAG runs the daily batch pipeline (FIRMS ingestion, the Bronze load, and the dbt build and dbt test) with clear dependencies, retries, and observable outcomes, and the environment can be destroyed and rebuilt without losing the ability to run it.

### Evidence to save

- DAG graph
- successful run screenshot
- failed/recovered task screenshot
- CloudWatch log sample
- cost of the window

---

# 9. P8 - AISstream scale-out

**Goal:** add AISstream to the always-on foundation built in P4c, as a regular phase of the portfolio (not
optional). ADR-008, ADR-010 and ADR-011 Accepted on 2026-11-12; ADR-013 Accepted on 2026-11-30.

```
AISstream (WebSocket)
-> existing ECS Fargate container (new consumer alongside EMSC and the polling loops; runtime per ADR-010)
-> Kinesis Data Streams (1 shard, 24h retention; separate Terraform root)
-> Amazon Data Firehose -> S3 landing prefix (JSON Lines; per ADR-013)
-> scheduled serverless Auto Loader job, Trigger.AvailableNow() (compute per ADR-011)
-> bronze.stream_ais_vessel_positions
-> dbt incremental Silver -> Gold
```

Invalid messages go to the S3 raw bucket prefix `quarantine/stream/<source>/`. Checkpoints live in a non-raw
location (Unity Catalog managed storage or a separate checkpoint bucket). Streaming freshness and consumer health
are shown in the data-quality dashboard. The environment is applied and destroyed manually, never by CI, and it
runs continuously while it is applied; cost is tracked and the decision is documented.

### Tasks

- [ ] **Spike:** verify endpoint, authentication, message format, rate limits, terms/licence and expected volume; save real samples under `tests/fixtures/aisstream_vessel_positions/`; record findings in `docs/data-sources.md`.
- [ ] Add the AISstream consumer to the existing producer container.
- [ ] Implement reconnection, bounded retries/backoff, validation and bounded queueing.
- [ ] Publish messages to the Kinesis stream created in P4c.
- [ ] Land messages into `bronze.stream_ais_vessel_positions` with the standard technical metadata.
- [ ] Route invalid messages to the quarantine prefix with source and ingestion context.
- [ ] Add dbt incremental Silver models and Gold models on top of the AIS Bronze table and the spatial joins needed by BQ-001 and BQ-002.
- [ ] Show AISstream freshness and consumer health in the data-quality dashboard.
- [ ] Run one apply -> stream -> verify -> destroy cycle with measured cost.
- [ ] Add a consumer test that runs without AWS.

### Definition of Done

AISstream reaches Bronze end to end through Kinesis, Firehose and the scheduled Auto Loader job, invalid messages
are visible in Quarantine, the Gold layer answers BQ-002 and completes BQ-001, the stack is applied and destroyed
manually with measured cost, and nothing billable is left running.

### Evidence to save

- producer and Kinesis metrics screenshots
- streaming job run
- Bronze and Gold previews
- quarantine example
- cost while the stack is applied
- post-destroy check

---

# 10. P9 - Flink Streaming ETL and Curated Feature Pipeline

**Status:** Planned / not started. A committed roadmap phase, not an idea under evaluation, and nothing in it is
implemented. The decision and its constraints are in ADR-016 (Proposed; Afonso accepts it when this phase starts).

**Goal:** add a second, independent consumer of the existing Kinesis stream that continuously transforms events and
produces curated features, without touching the raw archive that Firehose keeps.

```
ECS Fargate producers
-> Amazon Kinesis Data Streams
-> Amazon Managed Service for Apache Flink
     Parsing, validation, normalization, deduplication
     Reference-data enrichment
     Time-window aggregations, feature calculations
-> S3 processed landing (Parquet, separate prefix from the Firehose landing)
-> Databricks Auto Loader
-> Delta streaming staging (separate from raw Bronze)
-> Silver -> Gold
```

Architectural rules:

- Firehose and Flink are independent consumers of the same stream. Firehose keeps the original events; Flink produces
  derived output. Neither replaces the other.
- Flink uses the DataStream API for ordinary streaming ETL. FlinkCEP and Complex Event Processing are **out of scope**:
  no predefined cross-event sequence rules and no CEP-based alerts.
- Processed output lives under its own S3 prefix, never mixed with the Firehose landing prefix.
- Flink-derived Delta staging tables are separate from the raw `bronze.stream_<source>` tables.
- Event ids, source timestamps, ingestion timestamps and lineage are preserved end to end.
- Raw and processed representations must not be double-counted; reconciliation happens in Silver.
- S3 Parquet plus Auto Loader is the recommended first integration. A direct Flink-to-Delta connector remains a
  documented alternative, subject to connector compatibility and recovery testing.

Freshness: Flink processes events continuously, but file rolling, checkpoint commits and Auto Loader ingestion add
latency before the output is queryable in Delta, and source polling frequency may dominate the end-to-end latency.
Do not describe this path as real-time.

### Tasks

1. [ ] Verify and document the existing Kinesis event contract (envelope, `message_id`, `source`, `ingested_at`).
2. [ ] Review Kinesis capacity, shard configuration and consumer-read requirements for a second consumer.
3. [ ] Deploy the Flink application on Amazon Managed Service for Apache Flink in its own Terraform root, applied and destroyed manually.
4. [ ] Consume the existing stream independently of Firehose.
5. [ ] Implement parsing, validation, normalization, deduplication and reference enrichment.
6. [ ] Implement useful time-window aggregations and feature calculations.
7. [ ] Write processed Parquet files to the separate processed prefix.
8. [ ] Configure checkpoint-aware file delivery and file rolling.
9. [ ] Integrate the processed prefix with Databricks Auto Loader.
10. [ ] Create a distinct Delta staging destination for Flink output.
11. [ ] Reconcile Flink-derived records with raw Bronze data in Silver, without double counting.
12. [ ] Implement replay, checkpoint-recovery, duplicate and late-event tests.
13. [ ] Measure end-to-end freshness and record it.
14. [ ] Expose the derived metrics to Gold and the BI layer.

### Definition of Done

The Flink application consumes the same Kinesis stream as Firehose, writes checkpointed Parquet to its own prefix,
Auto Loader lands it in a distinct Delta staging schema, Silver reconciles processed and raw records without double
counting, replay and checkpoint recovery are tested, the measured end-to-end freshness is recorded, and the stack is
applied and destroyed manually with measured cost and nothing billable left running.

### Evidence to save

- Flink application state and checkpoint metrics
- processed objects in the S3 processed prefix
- Delta staging and Silver previews
- replay / checkpoint-recovery test output
- measured end-to-end freshness
- cost while the stack is applied and post-destroy check

---

# 11. P10 - SageMaker Predictive Analytics

**Status:** Planned / not started, and **mandatory**: it counts toward the Definition of Portfolio Completion. The
decision, inference-mode options, data movement and budget are in ADR-017 (Proposed; Afonso accepts it when this
phase starts). Nothing in it is implemented.

**Goal:** use the curated lakehouse history to train a model, serve inference from current streaming features, and
persist predictions back into Delta Gold so the dashboards can show forecasts next to observations.

```
Delta Silver / Gold historical data
-> SageMaker Training -> Model Registry -> SageMaker Endpoint
Selected current features from Flink (P9) --> ^
Predictions -> Delta Gold -> Databricks SQL Warehouse -> Databricks AI/BI
```

Rules:

- Training data comes from the curated Delta Silver/Gold history.
- Flink (P9) produces the current rolling features for online inference. Flink does not generate predictions.
- SageMaker estimates future outcomes using an approved model from the Model Registry.
- Predictions are persisted back into Delta with timestamps, forecast horizon, model version, feature version and input freshness.
- Gold exposes predictions alongside current observations and historical metrics.
- The BI layer is Databricks AI/BI and reads Gold in Delta, never SageMaker directly. No QuickSight, no CEP.
- The SageMaker stack is applied and destroyed manually, never by CI. Mandatory does not mean always-on: the ADR-011 budget rules still apply.

### Tasks

1. [ ] **Spike:** confirm history volume and data availability for the target; compare real-time endpoint, serverless, asynchronous and batch transform with their cost; decide how training data moves from Delta to SageMaker (for example an S3 export) and how predictions return to Delta (for example S3 landing + Auto Loader, or COPY INTO) within the Databricks Free Edition limits. Record the outcome in ADR-017.
2. [ ] Define the modelling target. The starting candidate is the USGS gauge threshold forecasting experiment; the final target, horizon and baseline are confirmed in the spike.
3. [ ] Build a reproducible, versioned training dataset from Delta Silver/Gold with a time-based train/validation split.
4. [ ] Train and evaluate the model against a simple baseline, and register it in the SageMaker Model Registry with an approval step.
5. [ ] Deploy inference per ADR-017 in its own Terraform root, applied and destroyed manually, with measured cost and nothing billable left running.
6. [ ] Feed selected current features from P9 to inference, preserving feature versions and input freshness.
7. [ ] Persist predictions to Delta with timestamps, forecast horizon, model version, feature version and input freshness.
8. [ ] Expose predictions in Gold alongside current observations and historical metrics, with dbt tests.
9. [ ] Backtest and report model quality against the baseline.
10. [ ] Include the SageMaker cost in the budget model.

### Definition of Done

A model registered in the Model Registry with an approval step scores a defined target better than the stated
baseline, inference uses current features from P9 with their versions and freshness preserved, predictions land in
Delta Gold with their lineage columns, dbt tests cover the prediction tables, the backtest report is committed, the
SageMaker stack is applied and destroyed manually with measured cost, and nothing billable is left running.

### Evidence to save

- training job and evaluation metrics versus the baseline
- Model Registry entry and approval
- endpoint configuration and cost while applied
- Gold prediction preview and dbt test output
- backtest report
- post-destroy check

---

# 12. P11 - GitHub Actions + OIDC CI/CD

**Goal:** turn the project into a repeatable engineering workflow.

### Pull Request workflow

- [ ] Python tests.
- [ ] Python lint/format checks.
- [ ] `dbt parse`.
- [ ] dbt tests that can run safely in CI.
- [ ] gitleaks/secret scanning.
- [ ] Terraform formatting.
- [ ] Terraform validation.
- [ ] Terraform plan (persistent stack, ephemeral stack, Databricks; not the streaming root unless explicitly selected).
- [ ] DAG import test.

### Main workflow

- [ ] Establish protected `main` workflow.
- [ ] Authenticate to AWS with OIDC.
- [ ] Deploy Terraform for the persistent stack and Databricks only. Merge to `main` must never create the ephemeral (MWAA) stack, the streaming stack, the Flink stack or the SageMaker stack.
- [ ] Keep the Flink (P9) and SageMaker (P10) roots out of every workflow: they are applied and destroyed manually, with a measured cost window.
- [ ] Deploy Databricks changes.
- [ ] Run `dbt build`.
- [ ] Surface failures clearly.

### Definition of Done

A pull request produces automated verification, and merge-to-main performs the documented deployment path
without long-lived AWS keys.

---

# 13. P12 - Databricks AI/BI dashboards

**Goal:** make the result understandable to a business user and a data engineer.

## Business dashboard

Answer the approved business questions, for example:

- recent significant earthquakes and the vessels near each one (BQ-001)
- buoys with anomalous wave height or pressure and the vessels in the area (BQ-002)
- gauges near or above flood thresholds, or rising fast (BQ-003)
- active fires and their evolution by region (BQ-004)
- GDACS orange/red events and what other sources show nearby (BQ-005)
- Flink-derived metrics and features from P9, next to the observations they describe (P9)
- forecasts from P10 next to the current observation and the historical metrics, with the forecast horizon, model version and input freshness visible (P10)

Do not force metrics that do not make sense for the final sources.

## Data quality dashboard

Include:

- pipeline status
- latest successful batch and latest stream checkpoint
- Flink application health: checkpoint state, replay lag and processed-record counts (P9)
- prediction freshness: latest prediction, model version and forecast horizon (P10)
- rows ingested
- rows rejected
- failed tests
- freshness/recency
- source health where possible

### Definition of Done

A user can understand both the business output and the health of the data pipeline without opening the source code.

---

# 14. P13 - Security, reliability, and portfolio hardening

**Goal:** move from "it works" to "it is explainable and defensible in an interview".

### Tasks

- [ ] Remove secrets and accidental credentials from Git history/repository.
- [ ] Confirm least-privilege IAM, including the producer runtime, the streaming stack, the Flink application role and the SageMaker execution role.
- [ ] Confirm OIDC workflow.
- [ ] Confirm no raw S3 overwrite behavior.
- [ ] Confirm retry/idempotency behavior.
- [ ] Confirm failure alerts/logging are useful.
- [ ] Confirm quarantine behavior for batch and streaming.
- [ ] Confirm checkpoint retention and recovery for the Flink application (P9), and that replay does not duplicate rows.
- [ ] Confirm the SageMaker endpoint, training jobs and Model Registry artifacts are torn down after the P10 window, and that no billable resource is left running.
- [ ] Confirm Flink and SageMaker spend is attributed and included in the ADR-011 budget model.
- [ ] Confirm dbt tests cover the critical models.
- [ ] Confirm snapshot history works.
- [ ] Review cloud cost controls, including a check that nothing billable is left running.
- [ ] Terraform completeness review: anything created by hand is either in code or documented as manual.
- [ ] Full rebuild test: destroy and recreate the ephemeral and streaming stacks from a clean checkout and run the pipelines.
- [ ] Review dependency versions and remove unused packages, including the retired World Bank/FRED code.
- [ ] Add architecture diagram showing the final implementation, not only the planned state.
- [ ] Update README with a reproducible quickstart.
- [ ] Add a "How data flows" section.
- [ ] Add a "Why these technologies" section.
- [ ] Add a "Trade-offs and limitations" section.
- [ ] Add screenshots/evidence to the portfolio documentation.

### Definition of Done

Someone unfamiliar with the project can clone it, read the documentation, understand the architecture/trade-offs, and see evidence that each major component was actually used.

---

# Withdrawn - Source discovery agent

The former P12 (source discovery agent, including the REA-based investigation of undocumented sources) was
withdrawn on 2026-12-01 (ADR-015). It is no longer a phase, it does not count toward portfolio completion, and no
automated source-discovery agent or REA usage is part of this repository. New sources are added by a normal phase
or chore, following the selection criteria in `docs/data-sources.md`.

---

# 15. Suggested Notion milestones

Create milestone pages or checkboxes for these outcomes:

- [x] **M1 - Architecture locked** (P0)
- [x] **M2 - S3 + Unity Catalog working, built with Terraform** (P1)
- [x] **M3 - MWAA create/run/destroy cycle proven** (P2)
- [x] **M4 - First API reaches Bronze** (P3, legacy)
- [x] **M5 - Two APIs reach Bronze** (P4, legacy)
- [ ] **M5b - First current batch source (NASA FIRMS) reaches Bronze** (P4b)
- [x] **M5c - EMSC, USGS, NOAA and GDACS reach Bronze** (P4c)
- [ ] **M6 - Silver + Gold + tests + seeds working over the batch and always-on sources** (P5)
- [ ] **M7 - Quarantine path working** (P6)
- [ ] **M8 - Daily Airflow pipeline working** (P7)
- [ ] **M9 - Always-on streaming path demonstrated end to end** (P4c foundation, P8 AISstream)
- [ ] **M10 - Flink processed path landing in Delta staging** (P9)
- [ ] **M11 - SageMaker predictions in Gold** (P10)
- [ ] **M12 - CI/CD with OIDC working** (P11)
- [ ] **M13 - BI + data-quality dashboards working** (P12)
- [ ] **M14 - Portfolio hardening complete** (P13)

The former M9 (Fivetran) and M14 (source discovery) were withdrawn on 2026-12-01 (ADR-014, ADR-015) and are not
reused.

---

# 16. OpenCode execution style

Do not give OpenCode the entire roadmap as one giant implementation request.
Use one phase, or one small group of dependent tasks, at a time. One phase = one branch = one PR.

Recommended prompt pattern:

```text
Read AGENTS.md and the section of docs/NOTION_PROJECT_PLAN.md for the current phase.
We are in phase <PX>. Branch: <feat/pX-name>.

Task:
<copy one group of tasks here>

Constraints:
- Follow AGENTS.md, including "Permissions and safety" (no apply/destroy, no cloud mutations).
- Follow the architecture in `README.md`, `docs/project-architecture.png`, the technical datasheet
  (`docs/technical_datasheet.pdf`, v2.0 2026-12-01) and the accepted ADRs.
- Do not depend on any ADR that is still Proposed.
- Do not change unrelated components.
- Do not invent credentials or cloud resources that do not exist.
- Keep the implementation minimal and production-like.

Before editing:
- identify the current state
- list files you expect to change
- identify dependencies/risks

After editing:
- run the narrowest relevant verification
- report changed files, exact commands and results
- list any manual AWS/Databricks steps still required

When the phase tasks are done:
- run the cleanup checklist from AGENTS.md
- push the branch and produce the PR title and body
- do not merge and do not start the next phase
```

For infrastructure tasks, use a plan-first approach: `terraform plan` is the agent's limit; Afonso applies after reviewing.
For source selection, stop and resolve the source decision before building source-specific ingestion code.

---

# 17. Definition of portfolio completion

The project is complete when all of the following are true:

- real data from the selected public sources is ingested into immutable raw storage (S3 raw for the MWAA batch source, Kinesis plus an S3 landing prefix for the always-on sources, ADR-013);
- Bronze, Silver, Gold, Quarantine, and Snapshot layers exist where applicable;
- the `alert_rule` and `watch_region` seeds are committed, tested and read by the Gold models;
- dbt transformations and tests are reproducible;
- the daily Airflow pipeline orchestrates the configured batch components;
- the always-on streaming path is demonstrated end to end (P4c foundation, P8 AISstream);
- the three ingestion paths exist and are documented: MWAA batch, Firehose raw streaming archive, and Flink processed streaming ETL;
- Unity Catalog governs the Databricks objects;
- Terraform represents the core infrastructure, including a separate streaming root;
- CI/CD runs checks and uses OIDC rather than long-lived AWS credentials;
- secrets are handled outside source code;
- business and data-quality dashboards exist;
- a model trained with SageMaker scores better than its stated baseline and its predictions land in Delta Gold (P10);
- monitoring, cost control, and failure handling are documented;
- the README and architecture diagram describe the actual final state;
- screenshots/logs/examples provide evidence for the major portfolio claims.

Fivetran and the source discovery agent are no longer part of the definition: both were withdrawn on 2026-12-01
(ADR-014, ADR-015).

---

# 18. Starting the replanned roadmap (2026-11-06)

The bootstrap and P1 to P4 are historical and complete. World Bank and FRED are retired; their code is removed in a
later dedicated chore, after the shared ingestion core is in place.

1. Review and merge the replan PR (`docs: replan around Earth-monitoring sources`).
2. Afonso accepts or amends ADR-008, ADR-010, ADR-011 and ADR-012.
3. Run the P4b spike for NASA FIRMS and save real samples under `tests/fixtures/nasa_firms_fires/`.
4. Build P4b (NASA FIRMS) end to end, including Bronze.
5. Build P4c in two steps: the always-on foundation (container, Kinesis, Firehose, S3 landing and the scheduled Auto Loader job, ADR-013) and then the EMSC, USGS, NOAA and GDACS producers, with one spike per source.
6. Move to P5 (dbt Silver + Gold) once NASA FIRMS and the four always-on sources reach Bronze.
7. Do not start AISstream or CI/CD before the batch data contracts are understood.

Schedule the later chores explicitly in the PR/backlog: remove the World Bank/FRED code after the shared ingestion
core is extracted. The datasheet update is done: `docs/technical_datasheet.pdf` was replaced with version 2.0 on
2026-12-01.

> **Update 2026-12-01:** the Supabase/Fivetran path and the source discovery agent were withdrawn (ADR-014,
> ADR-015). The architecture PNG was redrawn in the pre-P5 alignment chore. The technical datasheet was replaced
> with version 2.0 on 2026-12-01 and now matches the three-path architecture; it has no editable source in the
> repository.

Done 2026-11-11: chore `chore/remove-legacy-sources` deleted the retired `world-bank` and `fred` Secrets Manager entries from the persistent stack (names stay reserved during the 30-day recovery window) and moved the `hello_world` DAG to the `databricks` variable.
