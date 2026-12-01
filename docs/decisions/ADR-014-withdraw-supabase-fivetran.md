# ADR-014: Withdraw the Supabase/Fivetran ingestion path

## Status

Accepted (2026-12-01).

Supersedes [ADR-007](ADR-007-supabase-operational-source.md) and the re-scope proposed in
[ADR-012](ADR-012-supabase-source-rescope.md).

## Context

ADR-007 (Accepted 2026-10-13) made a Supabase PostgreSQL database (`macro_watchlist_db`) the operational source for
a Fivetran connector, and ADR-012 (Proposed, never accepted) re-scoped its tables to `watch_region` and `alert_rule`
for the Earth-monitoring platform. D-001 always described Fivetran as optional: the core platform had to work
without it.

The P8 phase that would have built that path never started. P4c closed on 2026-12-01 with the batch path (NASA FIRMS
through MWAA and `COPY INTO`) and the always-on path (EMSC, USGS Water Data, NOAA buoys and GDACS through Kinesis,
Firehose, S3 landing and Auto Loader) both working end to end.

What the Fivetran path would actually contribute was one small, static reference table set: watched regions and alert
thresholds, under 1,000 rows in total, changing rarely and owned by the project itself. Carrying it costs a real
external database project, a dedicated read-only user, a connector configuration, a Databricks destination schema,
credentials in AWS Secrets Manager, IAM coverage for those credentials, and a phase of its own.

Meanwhile the repository already contains the natural home for static configuration: the dbt project created in P5.
A CSV seed is versioned in Git, reviewed like code, tested like a model, and readable with `ref()` without any
network, credential or connector.

## Options

### Option 1: Keep the Fivetran path as planned (P8)

Create the Supabase project, seed `watch_region` and `alert_rule`, configure the connector and build the phase.

**Trade-offs:**
- Pros: demonstrates a second, managed ingestion strategy; ADR-007 and ADR-012 would finally be implemented.
- Cons: an external service and a credential chain to maintain for under 1,000 static rows; a whole phase spent on
  something that answers no additional business question; the second strategy adds no variety that the batch,
  streaming and polling paths do not already demonstrate; cost and plan constraints of the Databricks destination
  were never verified.
- Rejected.

### Option 2: Withdraw the path and keep the configuration as dbt seeds (chosen)

Remove the Supabase/Fivetran ingestion path from the architecture. `alert_rule` and `watch_region` become two CSV
seeds committed in the dbt project created in P5 (exact path defined in P5), read through `ref()` by
`dim_alert_rule` and the region dimension. Remove the leftover Terraform resources: the
`aws_secretsmanager_secret.macro_watchlist_db` secret and its IAM ARN reference in the persistent stack, and the
`databricks_schema.raw_fivetran` schema, its grants, its output and its mention in the `uc_principal_pipeline`
description in the Databricks stack.

**Trade-offs:**
- Pros: the configuration is versioned, reviewed and testable like any other model input; no external database, no
  connector, no credential chain, no destination schema; the number of ingestion paths stays at three, which is the
  architecture that is actually built and documented; P5 gains a small, well-scoped task instead of P8 carrying a
  whole phase; the portfolio loses a weak claim ("we configured a connector for 900 static rows") and keeps the
  strong ones.
- Cons: the project no longer demonstrates a managed ELT connector; configuration changes require a commit and a
  deployment rather than a database update, which is a deliberate trade for a portfolio project with a single owner.
- Chosen.

### Option 3: Keep Fivetran but move the database to RDS PostgreSQL

Reuse the ADR-005 design and run the operational database inside AWS.

**Trade-offs:**
- Pros: keeps the managed connector and the AWS-only footprint.
- Cons: RDS is explicitly out of scope for general workloads; it adds a billable always-on database for static
  reference data; it is strictly more expensive than Option 2 for the same result.
- Rejected.

## Decision

The Supabase/Fivetran ingestion path is withdrawn. There is no PostgreSQL operational database, no Fivetran
connector, no `macro_watchlist_db` and no `raw_fivetran` schema in this platform.

`alert_rule` and `watch_region` are **not** a data source. They are static configuration committed in the repository
as two dbt seeds in the dbt project created in P5 and read through `ref()`. `dim_alert_rule` reads `alert_rule`; the
region dimension reads `watch_region`. The columns documented in ADR-007 and ADR-012 are the starting point; any
column not defined there is decided in P5.

The architecture has exactly three ingestion paths:

1. **Batch** — MWAA/Airflow pulls the source, writes raw JSON to the persistent S3 raw bucket, and Bronze loads it
   with `COPY INTO` (ADR-001). NASA FIRMS is the only source on this path.
2. **Raw streaming archive** — the always-on producers publish to Kinesis, Firehose delivers the original events to
   the streaming stack's S3 landing prefix, and a scheduled serverless Auto Loader job lands them in
   `bronze.stream_<source>` (ADR-008 as amended by ADR-013).
3. **Processed streaming ETL** — a Flink application consumes the same Kinesis stream independently and writes
   derived output to its own prefix (ADR-016, Proposed).

Three paths is not three sources: the six selected public sources are unchanged.

### Phase renumbering map (2026-12-01)

Withdrawing the Fivetran path also frees its phase number, and the two new planned phases need numbers. Completed
phases keep their identifiers because evidence files, merged PRs, branches and accepted ADR text refer to them.

| Old ID | Name | New ID |
|---|---|---|
| P0 to P4c | Completed phases | unchanged |
| P5, P6, P7 | dbt, data quality, daily pipeline | unchanged |
| P8 | Fivetran ingestion path | **withdrawn** (this ADR) |
| P8b | AISstream scale-out | **P8** |
| — | Flink streaming ETL and curated features | **P9** (ADR-016) |
| — | SageMaker predictive analytics | **P10** (ADR-017) |
| P9 | GitHub Actions + OIDC CI/CD | **P11** |
| P10 | Databricks AI/BI dashboards | **P12** |
| P11 | Security, reliability and portfolio hardening | **P13** |
| P12 | Source discovery agent | **withdrawn** (ADR-015) |

The withdrawn numbers are not reused. ADRs written before 2026-12-01 keep the old identifiers in their bodies
(ADR-008 mentions P8b, ADR-009 mentions P12) and are not rewritten; this table and the one in
`docs/decisions/README.md` are the bridge.

## Consequences

- ADR-007 and ADR-012 are Superseded by this ADR. Their bodies stay as written; they are the record of what was
  decided in October 2026.
- D-001 ("Fivetran is optional") no longer has anything to be optional about. The phase that implemented it (old P8)
  is withdrawn and its number is not reused.
- The Terraform removal is a two-stack change, made in a later stage of the same chore: `infra/terraform/databricks`
  loses one schema and its grants, `infra/terraform/aws/persistent` loses one secret and one IAM ARN entry. Both are
  applied manually by Afonso, with a per-root approval. Nothing in this ADR asserts that a resource has already been
  destroyed; the schema is expected to be empty because the connector was never configured.
- The runbook no longer describes a Fivetran secret to populate. The repo documentation drops the Fivetran wording
  when the change lands; the docs are updated by the same chore, not by this ADR alone.
- `docs/data-sources.md` records `macro_watchlist_db` as Withdrawn in the decision log, and the retired-sources table
  carries it for history.
- Nothing about the completed phases changes: no data, no bucket, no catalog name, no state key and no completed
  evidence file is touched.
- The repository keeps demonstrating three genuinely different ingestion shapes without an external database.

## References

- [ADR-007](ADR-007-supabase-operational-source.md) — Superseded by this ADR
- [ADR-012](ADR-012-supabase-source-rescope.md) — Superseded by this ADR
- [ADR-016](ADR-016-flink-streaming-etl.md) — the third ingestion path
- `docs/data-sources.md` — source status and decision log
- `docs/business-questions.md` — BQ-003 and the seeds
