# Data Lakehouse Platform - OpenCode Project Instructions

## Mission

This repository implements an end-to-end cloud data platform using real external data.

The platform is an Earth-monitoring hazard and maritime lakehouse. It combines streaming and batch public
sources (earthquakes, vessel positions, fires, water gauges, ocean buoys and disaster alerts) so the Gold layer
can answer cross-source operational questions such as "which vessels are near a significant earthquake" or
"which buoys show anomalous wave height near an active alert".

The target architecture is AWS + Databricks with Python/Airflow API ingestion, always-on Python streaming
producers on ECS Fargate, S3 immutable raw storage, Databricks Delta Lake + Unity Catalog, dbt transformations,
Terraform IaC, GitHub Actions CI/CD with OIDC, Databricks AI/BI dashboards, and a planned SageMaker predictive
analytics phase. There are exactly three ingestion paths: MWAA batch, Firehose raw streaming archive, and Flink
processed streaming ETL.

The project is a data-engineering portfolio project. Prefer a small, understandable production-style solution
over adding services just to make the architecture look larger.

## Current phase

```
Current phase : P5 - dbt Silver + Gold + tests + snapshots
Status        : Not started
Last completed: P4c - Always-on foundation (EMSC, USGS Water Data, NOAA buoys, GDACS), closed 2026-12-01
Next phase    : P6 - Data quality + quarantine
```

P4c was closed with one deferred item: the container-restart duplicate measurement was deferred by Afonso's
decision on 2026-12-01, so only the job restart from the Auto Loader checkpoint was measured. That checkbox stays
open in `docs/NOTION_PROJECT_PLAN.md` §5c and is not recorded as done. Everything else was verified in the real
window of 2026-11-30/12-01.

Rules for this block:

- Work only on the current phase. If a task belongs to a later phase, say so and stop instead of doing it early.
- This block is updated as the last commit of the phase's PR, so merging the PR advances the project.
- Never advance the phase yourself if the phase's Definition of Done (in `docs/NOTION_PROJECT_PLAN.md`) is not met.
  If it is only partly met, keep the phase and list what is missing in the PR.

### Phase delivery: one branch, one PR

- A phase is delivered in a single pull request on a single branch.
- The PR is opened while the phase is in progress and stays **draft** until the work is done.
- The phase closing commit (the "Current phase" update, the Definition of Done and the phase checkboxes) is the
  **last** commit of the branch, and it is made only when the Definition of Done is met.
- There is no second PR and no re-branching: Afonso makes one merge, at the end, when the phase is complete.

## Git workflow (mandatory, read first)

Before touching any file, run `git branch --show-current`. If it is `main`, create the phase branch first
(`git switch -c feat/pX-<name>` or `chore/<name>`), or STOP if the working tree is dirty. There are no exceptions,
including bootstrap or docs-only work. Never commit to `main`, never push to `main`, never merge a PR.

### Publishing (agent does this automatically after Phase closing)

Standing authorization: applies to every phase; prompts do not need to repeat it. Run it only when the phase's
closing commit (the "Current phase" update) exists. Otherwise do not push; report what is pending.
The repo is PUBLIC. Steps:
1. Pre-push checks. If any fails, stop and report; do not push.
   - `git branch --show-current` is the phase branch, never `main`.
   - `git status --short` is empty.
   - `git ls-files | grep -E "\.env|tfstate|tfvars|profiles\.yml" | grep -v "\.example$"` prints nothing.
   - `git remote get-url origin` points to Afonso's repo.
2. `git push -u origin <phase-branch>`. Never force-push. If credentials are requested or auth fails, stop and report.
3. If `gh auth status` succeeds, run `gh pr create --base main --head <phase-branch> --title "<title>" --body-file /tmp/pr-body.md`.
   Otherwise print https://github.com/<owner>/<repo>/compare/main...<phase-branch>?expand=1
4. Print the raw output of `git status -sb` and `git ls-remote --heads origin <phase-branch>`.
   If the branch is not on origin, the phase is NOT complete: say so in the first line of the report.
5. Stop. Afonso reviews and merges on GitHub.

### Post-merge cleanup

The merge happens on GitHub and you cannot know when it was approved, so run this only in two situations:
(a) Afonso asks (e.g. "cleanup P0" or /cleanup P0); (b) automatically as the first step of the next phase or chore,
before creating its branch, for every leftover local phase or chore branch that is already merged. Never at any other time.

Always run cleanup with `bash scripts/cleanup.sh <branch>`; do not re-implement its steps by hand.

Run `git fetch origin --prune` before any check. Never state whether a PR is merged or open without running `gh pr view --json state,mergedAt` or comparing with origin/main after the fetch.

1. `git fetch origin --prune`
2. Verify the previous branch is really merged: `git merge-base --is-ancestor <phase-branch> origin/main` must succeed.
   If it fails (PR not merged, or squash/rebase-merged), stop, report and ask Afonso; delete nothing and, in case (b),
   do not start the new phase. If the branch no longer exists locally, there is nothing to clean up: continue.
3. If the working tree has uncommitted changes, show them and STOP.
4. `git checkout main && git pull --ff-only origin main`. Local main must end identical to origin/main
   (`git rev-parse main origin/main` gives the same hash, `git status` clean). Never use `git reset --hard` or force-push.
5. Delete the local branch with `git branch -d <phase-branch>` (never -D). Delete the remote one with
   `git push origin --delete <phase-branch>` only if it still exists (`git ls-remote --heads origin <phase-branch>`);
   GitHub may have deleted it already.
6. Report `git branch -a` and `git log --oneline -5`.

## How Afonso starts work

- "começa a fase atual" / "continua": work on the phase in "Current phase".
- "começa a fase N": valid only if N is the current phase. If N is a later phase, say so and stop.
  If N is an earlier phase, ask before doing anything. Never edit the "Current phase" block to make N valid.
- Read only the section of `docs/NOTION_PROJECT_PLAN.md` for that phase, plus the ADRs it references.
  Do not read or work on other phases.
- Before editing, print: the current repo state, the files you expect to touch, and any open ADRs or decisions
  that block you. Wait for Afonso's OK.
- P0 special case: OpenCode only does "Repository bootstrap (OpenCode, first PR)" and may draft Proposed ADRs and
  source shortlists on request. "Decisions" and "Manual prerequisites" belong to Afonso. Do not do them and do not
  mark them as done. The P0 bootstrap PR does not advance "Current phase"; Afonso advances it once the P0
  Definition of Done is met.

## Working language

- Talk to Afonso in European Portuguese in chat.
- Write everything that lands in the repository (code, comments, commit messages, docs, ADRs, PR text) in English.

## Source of truth

Use these files as the primary project references:

- `README.md` - public project overview and high-level setup.
- `docs/technical_datasheet.pdf` - architecture, technology choices, constraints, and build order.
- `docs/project-architecture.png` - visual architecture reference.
- `docs/NOTION_PROJECT_PLAN.md` - implementation roadmap, phases and Definition of Done. (Not in the repo root.)
- `docs/decisions/` - Architecture Decision Records (ADRs). Decisions live here, not only in Notion,
  because OpenCode can only see the repository.
- `docs/data-sources.md` - the concrete data sources and their status.
- `AGENTS.md` - OpenCode working rules (this file).

Notion is Afonso's tracking tool; it mirrors these files but is never the source of truth.

When an implementation detail is not specified, choose the simplest option that preserves the documented architecture.
Do not silently change the architecture. Record meaningful changes as decisions (see "Documentation rules").

## Current repository state

The repository may begin as a design/scaffold rather than a fully implemented platform. Do not claim that a
component exists merely because it appears in the datasheet or architecture diagram.

Before modifying an area, inspect the actual files and verify its current state.

At the time of writing the repository contains documentation, Terraform (AWS persistent, ephemeral, streaming and
Databricks stacks), the shared ingestion core, the NASA FIRMS batch ingestion with its MWAA DAG and Bronze COPY INTO
SQL, the always-on producers (EMSC, USGS Water Data, NOAA buoys, GDACS) with their Kinesis/Firehose/ECS runtime and
the Databricks Auto Loader job, tests and recorded fixtures. There is no dbt project yet. Verify this rather than
trusting this paragraph.

The datasheet and README previously contained placeholders such as `<API 1>`, `<API 2>`, and `<SaaS/DB>`. On
2026-11-06 the source direction changed to an Earth-monitoring platform: EMSC (earthquakes), AISstream (vessel
positions), NASA FIRMS (fires), USGS Water Data (gauges), NOAA buoys and GDACS (disaster alerts). NASA FIRMS is the
only source that runs through MWAA; EMSC, USGS Water Data, NOAA buoys and GDACS run always-on in one ECS Fargate
container (WebSocket consumers and polling loops) and publish to Kinesis. AISstream is selected but not implemented
(planned in P8). On 2026-12-01 the Supabase/Fivetran path and the source discovery agent were withdrawn (ADR-014,
ADR-015); alert thresholds and watched regions are now the `alert_rule` and `watch_region` dbt seeds. World Bank and
FRED are retired: their code still exists but is not part of the current design. Never invent that a source property
has been verified; every unverified endpoint, auth, rate limit, format or licence is recorded as "To verify in spike"
in `docs/data-sources.md`. Keep a source explicit until its entry has status `Selected` there.

## Decisions already taken

These are settled. Do not reverse them casually; if one must change, follow the change process in "Documentation rules".

| ID | Decision |
| --- | --- |
| D-001 | Fivetran is optional, not mandatory. The core platform must work without it. **Superseded by ADR-014 (2026-12-01).** |
| D-002 | APIs use S3 as immutable raw storage; Fivetran writes directly to Databricks. **Superseded by ADR-014 (2026-12-01).** |
| D-003 | KMS is not required at project start; SSE-S3 is sufficient for the portfolio scope. |
| D-004 | AWS Budgets exist from the beginning, before any expensive resource. |
| D-005 | MWAA is used directly. There is no local Airflow / Docker Compose orchestration in this project. MWAA is treated as an ephemeral environment: created for a work window with Terraform and destroyed afterwards. |
| D-006 | Terraform starts in P1, not at the end. AWS infrastructure is split into a persistent stack (survives destroys) and an ephemeral stack (MWAA and its networking). |
| D-007 | The platform is an Earth-monitoring hazard and maritime lakehouse. The six sources are EMSC, AISstream, NASA FIRMS, USGS Water Data, NOAA buoys and GDACS, mixing streaming, batch and polling ingestion shapes. World Bank and FRED are retired. Supabase/Fivetran remains optional and is re-scoped to `watch_region` and `alert_rule`. |
| D-008 | The Supabase/Fivetran ingestion path and the automated source discovery agent (including REA) were withdrawn on 2026-12-01 (ADR-014, ADR-015). No PostgreSQL operational database, no managed sync connector and no automated source discovery belong to the platform; new sources are added by a normal phase, documented in `docs/data-sources.md`. |
| D-009 | The architecture has exactly three ingestion paths: MWAA batch with `COPY INTO` (NASA FIRMS), Firehose raw streaming archive, and Flink processed streaming ETL. Firehose and Flink are independent Kinesis consumers and neither replaces the other. |
| D-010 | Alert thresholds and watched regions are not a data source. They are the `alert_rule` and `watch_region` dbt seeds, committed in the repository and read through `ref()` (ADR-014). |
| D-011 | Flink uses the DataStream API for ordinary streaming ETL. Complex Event Processing (FlinkCEP) is out of scope (ADR-016, Proposed). |
| D-012 | SageMaker predictive analytics is a mandatory planned phase (P10): training from Delta, Model Registry, inference from Flink features, predictions written back to Delta Gold (ADR-017, Proposed). |
| D-013 | Future phases were renumbered on 2026-12-01. Completed phases (P0 to P4c) and P5, P6, P7 keep their ids; the withdrawn numbers (old P8 Fivetran, old P12 discovery) are not reused. The map is in `docs/decisions/README.md`. |
| D-014 | The GitHub repository is `data-lakehouse-platform`. AWS resource names, buckets, Terraform state keys and the `dwh_dev` catalog keep the `cloud-data-platform` / `dwh_dev` names; the rename is documentation only. |
| D-015 | The repository is public. A scoped, reversible rename of the GitHub repository to `data-lakehouse-platform` is approved for this chore, after the Terraform cleanup. No AWS, Databricks, bucket, state key or catalog name changes with it. |
| D-016 | One-time scoped exception, this chore only: Afonso may approve a specific `terraform apply` that only removes the Fivetran leftovers, limited to the two roots `infra/terraform/databricks` and `infra/terraform/aws/persistent` and only to the `databricks_schema.raw_fivetran` resource plus its grants, and the `aws_secretsmanager_secret.macro_watchlist_db` resource plus its IAM ARN reference. The general rule forbidding agent-run `apply` and `destroy` is unchanged. |

D-005 and D-006 refine the datasheet: the datasheet's "shut resources down when not in use" is implemented
by destroying the ephemeral stack, because MWAA cannot be paused. The datasheet's flat `infra/terraform/aws/`
becomes `aws/persistent/`, `aws/ephemeral/` and, when streaming starts, `aws/streaming/`.

**D-007 note (2026-12-01):** the Supabase/Fivetran part of D-007 is **Superseded by ADR-014 (2026-12-01)**, in the
same way as D-001 and D-002. The Earth-monitoring source set in D-007 stands: the six sources are unchanged, and
`watch_region` and `alert_rule` are the dbt seeds in D-010. The row above keeps its original wording because it is
the record of the 2026-11-06 decision.

Also resolved (ADR-007, amended by ADR-012, both superseded by ADR-014): Supabase PostgreSQL as the operational source
for Fivetran. Withdrawn on 2026-12-01; see D-008.

## Open decisions (ADRs)

All ADRs are listed here. ADR-001 to ADR-004, ADR-006, ADR-008, ADR-010, ADR-011, ADR-013, ADR-014 and ADR-015 are
Accepted; ADR-008 is amended by ADR-013. ADR-005, ADR-007, ADR-009 and ADR-012 are Superseded. ADR-016 and ADR-017
are Proposed and must not be implemented until Afonso accepts them.

| ADR | Question | Status |
| --- | --- | --- |
| ADR-001 | How is Bronze loaded from raw JSON in S3 (who runs it, which mechanism), given a SQL Warehouse and no cluster? | Accepted |
| ADR-002 | Where is the quarantine boundary: file/schema level at ingestion, row level in dbt, or both? | Accepted |
| ADR-003 | Where does dbt run in the daily DAG (inside MWAA, external runner, Databricks job)? | Accepted |
| ADR-004 | MWAA operating model: creation/destruction workflow, what state must survive a destroy, networking cost options, how DAGs are validated before spending environment time. | Accepted |
| ADR-005 | Amazon RDS PostgreSQL as the operational source for Fivetran | Superseded by ADR-007 |
| ADR-006 | Unity Catalog grants in dev with single principal | Accepted |
| ADR-007 | Supabase PostgreSQL as the operational source for Fivetran | Superseded by ADR-014 |
| ADR-008 | Streaming ingestion path (P4c and P8b): EMSC, AISstream, USGS Water Data, NOAA and GDACS through Kinesis into Delta | Accepted (2026-11-12; amended by ADR-013) |
| ADR-009 | Should an OpenCode agent propose new data sources, and with how much autonomy (P12)? | Superseded by ADR-015 |
| ADR-010 | Where do the always-on ingestion producers run (local machine, ECS Fargate, small EC2)? | Accepted (2026-11-12) |
| ADR-011 | Compute and budget model for streaming and large-volume extensions | Accepted (2026-11-12) |
| ADR-012 | Re-scope the Supabase operational source to `watch_region` and `alert_rule` | Superseded by ADR-014 |
| ADR-013 | How the always-on producers land in Bronze on Databricks Free Edition (Firehose + S3 + Auto Loader) | Accepted (2026-11-30) |
| ADR-014 | Withdraw the Supabase/Fivetran ingestion path; `alert_rule` and `watch_region` become dbt seeds | Accepted (2026-12-01) |
| ADR-015 | Withdraw the automated source discovery agent and REA | Accepted (2026-12-01) |
| ADR-016 | Flink streaming ETL as an independent Kinesis consumer (P9); CEP out of scope | Proposed |
| ADR-017 | SageMaker predictive analytics (P10): training, Model Registry, inference, predictions in Gold | Proposed |

The current sources and business questions live in `docs/data-sources.md` and `docs/business-questions.md`:
the six selected sources, their ingestion mode, and the business questions the Gold layer must answer.

## Architecture

### End-to-end flow

```
1. BATCH INGESTION (NASA FIRMS)
   MWAA / Airflow ─> S3 immutable raw ─> COPY INTO ─> Databricks Bronze
                                      └─> Quarantine for rejected records (boundary: ADR-002)

2. RAW STREAMING ARCHIVE (EMSC, USGS Water Data, NOAA, GDACS; AISstream in P8)
   one Python container on ECS Fargate (WebSocket consumers + polling loops)
     └─> Kinesis Data Streams ─> Amazon Data Firehose ─> S3 landing prefix (JSON Lines)
           └─> scheduled serverless job, Auto Loader + Trigger.AvailableNow() ─> bronze.stream_<source>

3. PROCESSED STREAMING ETL (planned in P9, ADR-016 Proposed)
   same Kinesis Data Streams ─> Amazon Managed Service for Apache Flink (DataStream API)
     └─> S3 processed prefix (Parquet) ─> Auto Loader ─> Delta staging (separate from raw Bronze)

Bronze ─> dbt staging (Silver) ─> dbt marts (Gold) ─> Databricks AI/BI
                                    └─> SageMaker predictions written back to Gold (planned in P10, ADR-017 Proposed)

GitHub ─> GitHub Actions (OIDC) ─> Terraform / deployment / dbt checks   (planned in P11)
```

Firehose and Flink are independent consumers of the same stream: Firehose keeps the original events, Flink produces
derived output. Neither replaces the other, and processed output never mixes with the raw archive. Complex Event
Processing is out of scope.

The mechanism that turns batch raw JSON in S3 into a Bronze Delta table is **COPY INTO via Databricks SQL Warehouse** (ADR-001).
Do not assume `read_files`, streaming tables, or dbt does it. Streaming and polling sources (EMSC, USGS Water Data,
NOAA, GDACS, and AISstream from P8) follow ADR-008 as amended by ADR-013 (Accepted 2026-11-30): the producers publish
to Kinesis, Firehose delivers the records to an S3 landing prefix, and a scheduled serverless job reads that prefix
with Auto Loader and `Trigger.AvailableNow()` into the Bronze stream tables. This is near-real-time ingestion with
incremental micro-batch processing, not real-time. These sources never go through MWAA and never write the raw bucket.

### Core layers

- **S3 Raw/Landing**: immutable source payloads for the MWAA batch path (NASA FIRMS). API ingestions create new objects per ingestion date; do not overwrite raw data. Streaming and polling sources use Kinesis instead and never write the raw bucket; Firehose delivers them to a separate S3 landing bucket that lives in the streaming root (ADR-013). That bucket has a single prefix (`stream/year=YYYY/month=MM/day=DD/hour=HH/`), no dynamic partitioning, and the separation by source happens in Databricks.
- **Bronze**: data kept close to source plus technical metadata: `_batch_id`, `_ingested_at`, `_source_file`, `_source_system`, `_batch_date`. Batch tables come from COPY INTO; streaming tables (`bronze.stream_<source>`) come from a scheduled serverless Auto Loader job and carry stream metadata (`_ingested_at`, `_source_file`, `_delivery_stream`) instead of `_batch_id`/`_batch_date`.
- **Silver**: parsing, types, deduplication, normalization, and business rules. Implement this primarily with dbt staging models.
- **Gold**: analytical dimensions and facts in dbt marts.
- **Quarantine**: records rejected by validation rules; retain enough metadata to diagnose the rejection.
- **Snapshots**: dbt snapshot history using SCD2 where historical tracking is required.

### Ingestion responsibilities

- Python + Airflow owns extraction for the one MWAA batch source (NASA FIRMS): pagination, rate limiting, retries, schema validation, and writing raw JSON to S3.
- Python streaming producers own continuous WebSocket ingestion (EMSC, and AISstream from P8) and polling loops (USGS Water Data, NOAA, GDACS); they run in one container on ECS Fargate and write to Kinesis (ADR-008 and ADR-010, Accepted 2026-11-12).
- dbt does not own the main API ingestion. dbt starts at Bronze/Raw and transforms toward Silver/Gold.
- Alert thresholds and watched regions are not ingested from anywhere: they are the `alert_rule` and `watch_region` dbt seeds (ADR-014).
- Flink (P9) consumes the same Kinesis stream as a second, independent consumer and produces derived output; it never reads or replaces the Firehose archive.

### Non-negotiable architecture rules

- Use real external sources for the production pipeline. Test fixtures may be synthetic and must live under `tests/fixtures/`.
- Do not replace S3 raw storage with local files for the production flow.
- Do not overwrite immutable raw S3 objects. Use an ingestion-date-based path.
- Do not introduce AWS services that are outside the documented scope unless a concrete requirement justifies them.
- Prefer S3, IAM, MWAA, VPC/networking, CloudWatch Logs, Secrets Manager, and AWS Budgets as the essential AWS footprint.
- KMS, SNS, EventBridge, and CloudTrail are optional only when there is a demonstrated need.
- Redshift, Glue, EMR, Athena, Lambda, DynamoDB and RDS are out of scope for general workloads.
  (Consequence: Terraform state locking must not use DynamoDB. See "Terraform conventions".)
- Kinesis, ECS/Fargate, ECR and Firehose are allowed only inside `infra/terraform/aws/streaming`, applied and
  destroyed manually (ADR-008, ADR-010 and ADR-013, Accepted 2026-11-12 and 2026-11-30). They never belong to the
  persistent or ephemeral stack and are never created by CI. Firehose is allowed there only as the Kinesis-to-S3
  landing for the always-on path; any other use of Firehose stays out of scope.
- Amazon Managed Service for Apache Flink is allowed only from P9 onwards, in its own root inside
  `infra/terraform/aws/streaming`, applied and destroyed manually, and only once ADR-016 is Accepted (ADR-016, Proposed).
- Amazon SageMaker is allowed only from P10 onwards, in its own Terraform root, applied and destroyed manually, and
  only once ADR-017 is Accepted (ADR-017, Proposed).
- Secrets and credentials must never be committed to Git. Use AWS Secrets Manager or the appropriate runtime secret mechanism.
- GitHub authentication to AWS should use OIDC. Do not add long-lived AWS access keys to GitHub Actions.
- Preserve lineage and governance through Unity Catalog; do not introduce a separate lineage system without a specific requirement.
- Keep transformations in dbt models/macros/tests rather than duplicating business logic across Python, DAGs, and SQL.
- Do not add a local orchestration setup (local Airflow, Docker Compose Airflow, etc.). See D-005.
- Destroying the ephemeral stack must never be able to delete raw data, Unity Catalog storage, secrets or the budget.
  Those resources live only in the persistent stack.

## Repository structure

Use this structure unless there is a strong reason to change it:

```
data-lakehouse-platform/
├── ingestion/
│   ├── api/
│   └── streaming/              # always-on producers (ECS Fargate image)
├── orchestration/
│   └── dags/
├── dbt_project/                # created in P5
│   ├── models/
│   ├── seeds/                  # alert_rule, watch_region
│   ├── snapshots/
│   ├── tests/
│   └── macros/
├── infra/
│   └── terraform/
│       ├── aws/
│       │   ├── persistent/     # S3 raw + DAG + quarantine buckets, IAM, Secrets Manager, Budgets
│       │   ├── ephemeral/      # VPC/NAT, MWAA, CloudWatch log config for MWAA
│       │   └── streaming/      # Kinesis + Firehose + ECR + ECS Fargate producers (ADR-008/010/013), plus the Flink root in P9 and the SageMaker root in P10; applied/destroyed manually
│       └── databricks/
├── docs/
│   ├── decisions/              # ADRs
│   ├── runbooks/               # e.g. MWAA up/down
│   ├── evidence/               # notes/screenshots proving each phase works
│   ├── data-sources.md
│   └── business-questions.md
├── tests/
│   └── fixtures/
├── .github/
│   └── workflows/              # created in P11
├── .gitignore
├── README.md
└── AGENTS.md
```

Create directories only in the phase that needs them. Do not create empty scaffolding "for later".
Keep source-specific code isolated. Shared utilities are acceptable only when they are genuinely reusable.
Avoid creating large generic frameworks for a portfolio project.

## Phase workflow (branch -> cleanup -> PR -> stop)

One phase = one branch = one PR. Never commit directly to `main`.

### Start of phase

1. Read "Current phase" in this file and the matching section of `docs/NOTION_PROJECT_PLAN.md`.
2. Run the Post-merge cleanup of the previous phase (see Git workflow), then create `feat/pX-<short-name>` (or `chore/...`) from an up-to-date main.
3. For a large phase, make small commits with clear messages as you go.

### End of phase: cleanup checklist (before opening the PR)

- Remove scratch files, debug prints, commented-out code, unused imports and unused dependencies.
- Confirm no secrets or state are tracked: `git status`, and
  `git ls-files | grep -E "\.env|tfstate|tfvars|profiles\.yml" | grep -v "\.example$"` must return nothing. Run gitleaks if configured.
- Run the checks that match the files changed (fmt / lint / validate / tests / dbt parse).
  Report each command with its result. Never say "should pass".
- Tick the phase's Definition of Done in the plan; update README, ADR statuses and `docs/data-sources.md` if they changed.
- List every cloud resource that exists or is running because of this phase, with estimated cost, and say whether
  the ephemeral stack is currently up.
- List the evidence Afonso must capture manually (screenshots, console views) and where to store it in `docs/evidence/`.

### Open the PR, then stop

- Follow the Publishing steps in the Git workflow section. Do not merge. Do not start the next phase.
- Produce a PR title and body containing: summary, files touched, verification results, cloud resources and cost
  impact, manual steps left, open decisions, evidence to capture.
- Use `gh pr create` if `gh` is installed and authenticated; otherwise print the title and body so Afonso can paste
  them in the GitHub web UI.
- Last commit on the branch: update "Current phase" (only if the Definition of Done is met).
- Afonso reviews and merges manually. If he requests changes, fix them on the same branch and update the PR text.

## Phase todo list (mandatory)

Use the `todowrite` tool for every phase, chore or /phase run. This is how Afonso follows progress in the OpenCode sidebar.

- Before editing anything, create the todo list from the phase's Tasks in `docs/NOTION_PROJECT_PLAN.md`
  plus the fixed workflow steps: cleanup of the previous branch, branch creation, verification,
  end-of-phase cleanup checklist, push + PR, PHASE COMPLETION SUMMARY.
- Keep exactly one item `in_progress` at a time. Mark it `completed` as soon as it is done, not in batches.
- Add new items when new work is discovered. Never delete or silently skip an item.
- Anything that needs Afonso (terraform apply/destroy, filling a secret, merging) is its own item prefixed
  with `GATE:` and stays unchecked until he confirms it is done.
- The todo list does not replace the PHASE COMPLETION SUMMARY. At the end, every item must be `completed`
  or listed in the summary as left over, with the reason.
- Write todo items in English.

## Mandatory Phase-Completion Report

At the end of every completed phase/task, the agent MUST output exactly this structure:

## PHASE COMPLETION SUMMARY

Phase:
Status:

### What changed

### Files changed

### Verification

### Cloud resources / cost

### Manual steps remaining

### Open decisions

### Evidence

### PR

After this summary:

STOP.

The agent must NOT:

* start the next phase
* merge the PR
* continue making unrelated improvements
* silently expand the scope

The report must include the exact commands executed and their results under `### Verification`.

The report must explicitly state whether any cloud resources were created or modified and the resulting cost impact.

The summary MUST include the raw output of:
- `git branch --show-current`
- `git status -sb`
- `git ls-remote --heads origin <phase-branch>`
- `gh pr view --json url,state` (or "gh unavailable")

If the branch is not on origin, or the current branch is `main`, the phase is NOT complete and the first line of the summary must say so.

## Skills (on demand)

Skills live in `.opencode/skills/` and are loaded with the skill tool only when Afonso asks for one or the task clearly matches it. They never override this file. Reports they produce go to `reports/`, which is git-ignored.

- `pr-review` - review a change before a PR.
- `knowledge-refresh` - compare project knowledge with code and data.
- `test-data` - write synthetic test data and expected results.
- `impact` - map what a schema or code change breaks.
- `profile` - profile new sources before building on them.

## Permissions and safety

Allowed without asking: reading files, git on the working branch, formatters, linters, unit tests, `dbt parse`,
`terraform fmt / init / validate / plan`, read-only cloud CLI calls.

Never do without explicit, per-action approval from Afonso in the current conversation:

- `terraform apply`, `terraform destroy`, `terraform import`, `terraform state` write commands.
- Any command that creates, modifies or deletes AWS or Databricks resources or data.
- Anything that starts or leaves running a billable resource (MWAA, NAT Gateway, SQL Warehouse).
- Pushing to `main`, force-pushing, rewriting history, `--no-verify`, or merging a PR.
- Reading, printing or committing credentials, `.env` files or Terraform state.

If a task seems to require one of these, stop, explain what would run and its cost, and ask.

## API ingestion conventions

For each API:

- Separate API/client concerns from orchestration concerns.
- Handle pagination when the source supports it.
- Respect documented rate limits and implement bounded retries with backoff where appropriate.
- Validate the response shape before writing it as a successful ingestion.
- Preserve the raw response as JSON as close to the source as practical.
- Attach or derive the required batch/ingestion metadata downstream.
- Make reruns predictable: an Airflow retry must not corrupt the raw layer or silently overwrite a previous batch.
- Log useful operational metadata without logging credentials or sensitive payloads unnecessarily.
- Put source-specific assumptions in code comments or documentation, not hidden in magic constants.
- Keep client code testable with plain `pytest` and recorded fixtures, so most logic can be verified without MWAA running.

Recommended raw path pattern:

```
s3://<bucket>/api/<source_name>/ingest_date=YYYY-MM-DD/<object>.json
```

## Airflow / MWAA conventions

- DAG files should describe orchestration, not contain large blocks of business logic.
- Prefer small tasks with clear inputs/outputs and explicit dependencies.
- MWAA is ephemeral (D-005), so:
  - DAGs and `requirements.txt` live in a persistent S3 location managed by the persistent stack; a rebuilt
    environment must pick them up with no manual steps.
  - Connections and variables come from AWS Secrets Manager (Airflow secrets backend) or Terraform-managed
    configuration, never from values typed into the Airflow UI. Anything created only in the UI is lost on destroy.
  - Do not rely on the Airflow metadata database (run history, UI variables) for anything that must persist.
    Persistent facts (batch ids, ingestion status) live in S3 / Databricks.
- Pin the Airflow version and provider/constraint versions; check MWAA's supported versions before choosing.
- Add a DAG import/parse test that runs without MWAA, so mistakes are caught before spending environment time.

The intended main DAG flow is:

```
API ingestion
  > check S3
  > validate raw/landing availability
  > load Bronze (mechanism: ADR-001)
  > dbt build (runner: ADR-003)
  > dbt test / data quality checks
  > confirm marts are available
```

Use retries, timeouts, and clear failure states. Avoid infinite polling or unbounded retries.
When a provider API requires a long wait, use an Airflow-friendly sensor/deferrable pattern where appropriate
rather than blocking a worker unnecessarily.

## dbt conventions

- Keep staging models focused on source cleanup, typing, normalization, and reusable business rules.
- Keep marts focused on analytics-ready dimensions/facts and stable business definitions.
- Static configuration (`alert_rule`, `watch_region`) is a dbt seed, not a source: CSV committed under
  `dbt_project/seeds/`, read through `ref()`, tested like a model (ADR-014, D-010).
- Add tests for primary keys, relationships, accepted values, and non-null requirements where they are meaningful.
- Add freshness/recency checks where they provide operational value.
- Use snapshots for entities whose historical changes matter and document the SCD2 key/change semantics.
- Prefer incremental models only when data volume or processing cost justifies them; do not add incremental complexity automatically.
- Avoid duplicating the same metric definition in several models.
- Keep model names, column names, and tests predictable and consistent.
- Document important business assumptions in dbt documentation or project docs.
- Connection settings (host, HTTP path, token/OAuth) come from environment variables. `profiles.yml` with real values
  is never committed; commit only a profile that reads from `env_var()`.
- Where dbt runs in the daily DAG is open (ADR-003). Do not wire dbt into MWAA before that ADR is accepted.

## Unity Catalog conventions

Use the documented structure:

```
<catalog>.<schema>.<table>
```

The intended schema groups are: `bronze`, `silver`, `gold`, `quarantine`, `snapshots`. There is no `raw_fivetran`
schema: it was removed with the Fivetran path (ADR-014).

- Use permissions that follow least privilege: pipeline identities need write access where necessary,
  BI consumers need read access, and developers receive only the access needed for development.
- S3 access should use Unity Catalog storage credentials and external locations rather than ad-hoc credentials in code.
- Setup gotcha: the storage credential's external ID is needed in the IAM role trust policy, while the credential
  references the role. This is a circular dependency. Resolve it in Terraform by following the Databricks provider
  documentation (for example building the role ARN from its name), and verify the exact current procedure
  instead of assuming it. Confirm the workspace type actually supports storage credentials and external locations on
  S3 before writing any Terraform for it.

## Terraform conventions

- Keep AWS and Databricks resources separated under `infra/terraform/aws` and `infra/terraform/databricks`.
- Inside `aws/`, keep the persistent and ephemeral stacks as separate root modules with separate state.
- Cross-stack values (bucket names, role ARNs) pass through outputs, data sources or explicit variables, not copy-paste.
- Persistent stack: raw bucket (versioned, SSE-S3, public access blocked), DAG bucket, quarantine bucket, IAM,
  Secrets Manager entries (no secret values), Budgets. Protect the raw, DAG and quarantine buckets with
  `prevent_destroy` and no `force_destroy`. The quarantine bucket holds the records the streaming producers
  rejected: it lives here so it survives the destroy of `aws/streaming`.
- Ephemeral stack: VPC/subnets/NAT, MWAA environment, security groups, MWAA log configuration.
  Nothing here may hold data that must survive.
- Prefer small, composable modules/resources over one huge Terraform file.
- Use variables for environment-specific values and avoid hard-coded account IDs, ARNs, secrets, or personal paths.
- Tag every resource (project, stack, phase) so Cost Explorer can attribute spend.
- State: use a remote S3 backend for anything beyond a throwaway experiment. DynamoDB is out of scope, so use S3's
  native lockfile locking if the Terraform version in use supports it (verify), and document the state bucket
  bootstrap procedure. Never commit local state, plans, provider caches, or credentials.
- Run `terraform fmt -check` and `terraform validate` before considering an infrastructure task complete.
- `terraform plan` is verification. The agent does not apply (see "Permissions and safety"); Afonso applies and destroys.

## GitHub Actions conventions

Expected PR checks include, when the relevant files exist:

- tests
- `dbt parse`
- DAG import test
- linting
- gitleaks or equivalent secret scanning
- `terraform fmt -check`, `validate` and `plan`

Expected deployment behavior on merge to `main`, once infrastructure is ready:

- Terraform apply for the persistent stack and Databricks resources only
- Databricks deployment
- `dbt build`

Merge to `main` must never create the ephemeral stack (MWAA). Creating and destroying it is a deliberate manual action.

Use OIDC for AWS authentication. Never create a workflow that depends on a long-lived AWS secret unless the
documented architecture has been explicitly changed.

## Secrets and configuration

Never hard-code:

- API keys
- AWS access keys
- Databricks tokens
- database passwords
- account IDs when they should be variables

Use environment variables, AWS Secrets Manager, GitHub OIDC/secret mechanisms, or the native secret mechanism of
the target platform. Provide safe examples using placeholders only (for example `.env.example` with empty values).

## Data quality and quarantine

Data quality is a first-class output of the platform, not an afterthought.

- Validation failures should be observable and, when appropriate, diverted to Quarantine instead of being silently dropped.
- Include enough context to answer: which source produced the record? which batch produced it? why was it rejected?
  when was it rejected?
- Do not silently coerce bad data into plausible values just to make a test pass.
- The boundary between ingestion-time validation (file/schema level, Airflow) and row-level validation (dbt) is
  open (ADR-002). The architecture diagram, README and this file must all describe the accepted boundary once decided.

## Monitoring and cost control

- Use Airflow, CloudWatch Logs, and Databricks monitoring for operational visibility.
- The portfolio should demonstrate awareness of cloud cost, especially for MWAA and the Databricks SQL Warehouse.
- MWAA is billed while the environment exists, even when idle, and cannot be paused; only deleting it stops the charge.
  The small environment cost roughly US$0.49/hour when this was written; check current pricing before each window.
  Networking (especially a NAT Gateway) and log storage are billed separately and are the usual surprises.
- Use MWAA in short, planned windows. Every PR that involves MWAA states the expected window length, the
  estimated cost, and the exact destroy command. Creation and deletion take time that is also billed; account for it.
- Databricks SQL Warehouse: smallest size, short auto-stop, no leaving it running between sessions.
- Streaming producers (ECS Fargate) and Kinesis are always-on and are not covered by the batch budget guardrail;
  their compute and budget model is decided in ADR-011 (Accepted 2026-11-12). Do not invent a monthly cap;
  Afonso sets it after a measured window.
- AWS Budgets and alerts must exist before the first billable apply, and be created in the persistent stack once
  Terraform manages them.
- After a window, verify nothing is left running (console or Cost Explorer) and say so in the PR.
- When adding a managed service, document why it is needed and what cost/operational trade-off it introduces.

## Code quality

- Prefer readable, explicit code over clever abstractions.
- Keep functions small and testable.
- Use type hints for new Python code where practical.
- Fail loudly on configuration errors and invalid credentials rather than silently falling back.
- Preserve existing conventions when the repository already has them.
- Do not reformat or rewrite unrelated files.
- Do not add dependencies unless an existing dependency cannot reasonably solve the problem.
- Do not generate placeholder implementations that look production-ready without clearly marking them as scaffolding.

## Documentation rules

- Update documentation when architecture, source choices, operational behavior, or setup steps change.
- At minimum, keep `README.md`, the technical datasheet/architecture references, and this file consistent enough
  that a new contributor can understand the actual state of the platform.
- ADRs live in `docs/decisions/` as `ADR-NNN-short-title.md` with: Context, Options (with trade-offs),
  Decision, Consequences, Status (Proposed / Accepted / Superseded). An agent may write a Proposed ADR;
  only Afonso moves it to Accepted.
- When a decision changes, document: the old assumption, the new decision, why it changed, and the impact on
  architecture/cost/operations.
- Every phase should leave visible proof that it works. Note in `docs/evidence/` what proof exists or is still to be captured.

## Verification protocol

Before declaring a task complete:

1. Inspect the changed files and confirm the implementation matches the requested scope.
2. Run the narrowest relevant verification first.
3. Run broader checks when the change crosses component boundaries.
4. Report commands run and whether they passed or failed.
5. Never claim a cloud deployment, API sync, Terraform apply, or external integration succeeded unless it was
   actually executed and verified.

Typical checks, only when the corresponding project components exist:

```bash
python -m compileall ingestion orchestration tests
pytest

cd dbt_project
dbt deps
dbt parse
# dbt build / dbt test only against an approved target, never as a casual check

cd ../infra/terraform/aws/persistent
terraform fmt -check
terraform init
terraform validate
terraform plan

cd ../ephemeral
terraform fmt -check
terraform init
terraform validate
terraform plan

cd ../../databricks
terraform fmt -check
terraform init
terraform validate
terraform plan
```

Do not blindly run every command for every change. Match verification to the files and behavior changed.

## OpenCode workflow

For implementation tasks, follow this sequence:

### 1. Understand

Read `AGENTS.md`, then inspect the relevant repository files and `README.md` / architecture docs as needed.
Confirm the current phase. Do not start editing from the task description alone.

### 2. Plan

For changes spanning multiple components, first state a compact implementation plan and identify dependencies.
Check whether any open ADR blocks the work. For small, local fixes, proceed directly after inspecting the target code.

### 3. Implement minimally

- Make the smallest coherent change that satisfies the task.
- Do not opportunistically refactor unrelated code.
- Do not introduce new infrastructure services unless required.

### 4. Verify

Run focused tests/checks and inspect their output.
For infrastructure, use `fmt`, `validate`, and `plan`; never apply (see "Permissions and safety").

### 5. Report

Finish with:

- what changed
- files touched
- verification performed (exact commands and results)
- cloud resources created or running, and cost impact
- any remaining manual/cloud steps
- any assumptions or unresolved decisions

At the end of a phase, continue with "Phase workflow": cleanup checklist, PR, stop.

## Git rules

- Branch names: `feat/pX-...`, `chore/...`, `fix/...`, `docs/...`.
- Commit messages: short imperative subject, conventional prefix (`feat:`, `fix:`, `chore:`, `docs:`, `infra:`, `test:`).
- One logical change per commit. Do not mix unrelated changes.
- Do not commit generated artifacts, large files, virtualenvs, `target/`, `.terraform/`, or state.
- Do not rewrite shared history.

## Git safety

- Never merge PRs; merging is done by Afonso on GitHub.
- Never push directly to main, never force push, never git reset --hard.
- Never discard uncommitted changes without asking.
- Never touch branches other than the current phase branch.
- Phase workflow is triggered by the /phase command and cleanup by
  /cleanup (see .opencode/command/).
- Plain-text requests such as "cleanup P0" follow the Post-merge cleanup section in the same way as /cleanup.

