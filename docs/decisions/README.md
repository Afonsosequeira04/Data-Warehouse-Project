# Architecture Decision Records (ADRs)

This directory contains Architecture Decision Records for the Data Lakehouse Platform project.

## ADR Index

| ADR | Title | Status |
|-----|-------|--------|
| [ADR-001](ADR-001-bronze-loading.md) | How Bronze is loaded from raw JSON in S3 | Accepted |
| [ADR-002](ADR-002-quarantine-boundary.md) | Quarantine boundary: file/schema vs row level | Accepted |
| [ADR-003](ADR-003-dbt-runner.md) | Where dbt runs in the daily DAG | Accepted |
| [ADR-004](ADR-004-mwaa-operating-model.md) | MWAA ephemeral operating model | Accepted |
| [ADR-005](ADR-005-rds-operational-source.md) | Amazon RDS PostgreSQL as the operational source for Fivetran | Superseded by ADR-007 |
| [ADR-006](ADR-006-unity-catalog-grants-dev.md) | Unity Catalog grants in dev with single principal | Accepted |
| [ADR-007](ADR-007-supabase-operational-source.md) | Supabase PostgreSQL as the operational source for Fivetran | Superseded by ADR-014 |
| [ADR-008](ADR-008-streaming-ingestion-path.md) | Streaming ingestion path (P4c and P8b) | Accepted (2026-11-12; amended by ADR-013) |
| [ADR-009](ADR-009-source-discovery-agent.md) | Source discovery agent (P12) | Superseded by ADR-015 |
| [ADR-010](ADR-010-always-on-producer-runtime.md) | Where the always-on ingestion producers run | Accepted (2026-11-12) |
| [ADR-011](ADR-011-streaming-compute-budget.md) | Compute and budget model for streaming and large-volume extensions | Accepted (2026-11-12) |
| [ADR-012](ADR-012-supabase-source-rescope.md) | Re-scope the Supabase operational source for the Earth-monitoring platform | Superseded by ADR-014 |
| [ADR-013](ADR-013-firehose-auto-loader-landing.md) | Streaming landing through Firehose and Auto Loader on Databricks Free Edition | Accepted (2026-11-30) |
| [ADR-014](ADR-014-withdraw-supabase-fivetran.md) | Withdraw the Supabase/Fivetran ingestion path | Accepted (2026-12-01) |
| [ADR-015](ADR-015-withdraw-source-discovery.md) | Withdraw the automated source discovery agent | Accepted (2026-12-01) |
| [ADR-016](ADR-016-flink-streaming-etl.md) | Flink streaming ETL as an independent Kinesis consumer | Proposed |
| [ADR-017](ADR-017-sagemaker-predictive-analytics.md) | SageMaker predictive analytics on curated lakehouse data | Proposed |

## Phase renumbering (2026-12-01)

ADR-014 withdrew the Fivetran path (old P8) and ADR-015 withdrew the source discovery agent (old P12). Two planned
phases were added and the remaining future phases were renumbered. Completed phases (P0 to P4c) and P5, P6, P7 keep
their identifiers.

| Old ID | Name | New ID |
|---|---|---|
| P8 | Fivetran ingestion path | withdrawn (ADR-014) |
| P8b | AISstream scale-out | **P8** |
| — | Flink streaming ETL and curated features | **P9** (ADR-016) |
| — | SageMaker predictive analytics | **P10** (ADR-017) |
| P9 | GitHub Actions + OIDC CI/CD | **P11** |
| P10 | Databricks AI/BI dashboards | **P12** |
| P11 | Security, reliability and portfolio hardening | **P13** |
| P12 | Source discovery agent | withdrawn (ADR-015) |

ADRs written before 2026-12-01 keep the old identifiers in their bodies: ADR-008 mentions P8b, ADR-009 mentions P12
and P9, and ADR-006 mentions P11. Those bodies are historical records and are not rewritten; this table is the bridge.
`docs/NOTION_PROJECT_PLAN.md` carries the same map.

## ADR Lifecycle

- **Proposed**: Draft written, under review, not yet accepted
- **Accepted**: Decision approved by Afonso, implementation may proceed
- **Superseded**: Replaced by a later ADR

## ADR Template

Use [ADR-template.md](ADR-template.md) when creating new ADRs.

## Process

1. OpenCode may draft Proposed ADRs
2. Only Afonso moves an ADR to Accepted
3. When a decision changes, create a new ADR that supersedes the old one
4. Never delete ADRs; mark them Superseded instead
