# Data Lakehouse Platform

End-to-end, 100% cloud data platform for **Earth monitoring**: hazards (earthquakes, fires, floods, disasters) and
maritime activity, ingested from six public sources into a medallion architecture on Databricks, transformed with dbt,
governed by Unity Catalog and built with infrastructure as code.

> The sources are real; the pipeline that ingests, transforms and governs them is real too.

## Architecture

![Architecture](docs/project-architecture.png)

The platform has exactly **three ingestion paths**, all feeding the same Databricks lakehouse:

| Path | What it does | Technology |
|---|---|---|
| **1. Batch** | A scheduled job pulls a source, writes immutable raw JSON to S3 and loads Bronze with `COPY INTO` | MWAA / Airflow, S3, Databricks SQL Warehouse (ADR-001) |
| **2. Raw streaming archive** | Always-on producers publish every message to Kinesis; Firehose delivers the original events to an S3 landing prefix and a scheduled serverless Auto Loader job lands them in Bronze | ECS Fargate, Kinesis, Firehose, Auto Loader (ADR-008, ADR-010, ADR-013) |
| **3. Processed streaming ETL** | A second, independent consumer of the same stream parses, validates, enriches and aggregates events, and writes checkpointed Parquet to its own S3 prefix | Amazon Managed Service for Apache Flink, Auto Loader (ADR-016, proposed) |

Three paths is not three sources: the same six public sources are used, and each one takes the path that matches how
it publishes data. Firehose and Flink are independent Kinesis consumers — Firehose keeps the original events, Flink
produces derived output — and neither replaces the other.

This is **near-real-time**, not real-time: Firehose delivers in incremental micro-batches, and Flink adds file
rolling, checkpoint commits and a further Auto Loader pass before its output is queryable in Delta. For the polling
sources the source's own poll interval can dominate the end-to-end freshness. Complex Event Processing is out of
scope.

In the diagram, the planned components — Flink (P9) and SageMaker predictive analytics (P10) — are distinguished only
by colour and dashed arrows. They are **not implemented**: the implemented paths are the MWAA batch ingestion, the
Firehose raw streaming archive with its Auto Loader job up to Bronze, and the EMSC, USGS Water Data, NOAA and GDACS
producers that feed them.

Full details: [Technical Datasheet (PDF)](docs/technical_datasheet.pdf), version 2.0 of 2026-12-01, aligned with
the three-path architecture described here.

Notion Plan - https://app.notion.com/p/NOTION_PROJECT_PLAN-a0545b08c0b682c9adac81d55a468fd1?source=copy_link

## Stack

| Layer | Technology |
|---|---|
| Cloud / Storage | AWS, S3 |
| Orchestration (batch) | Amazon MWAA (Apache Airflow) |
| Ingestion (batch) | Python (scheduled HTTP APIs) |
| Ingestion (streaming / polling) | Python WebSocket consumers and polling loops on ECS Fargate, Amazon Kinesis, Amazon Data Firehose to an S3 landing prefix, scheduled serverless Auto Loader job (ADR-008, ADR-010, ADR-013) |
| Ingestion (processed streaming) | Amazon Managed Service for Apache Flink, DataStream API (ADR-016, proposed) |
| Predictive analytics | Amazon SageMaker: Training, Model Registry, inference (ADR-017, proposed) |
| Lakehouse | Databricks, Delta Lake |
| Governance | Unity Catalog |
| Transformation | dbt-core, dbt-databricks (P5) |
| BI | Databricks AI/BI |
| IaC | Terraform |
| CI/CD | GitHub Actions (OIDC) |
| Secrets | AWS Secrets Manager |

## Data Sources

| Source | Type | Mode | Path |
|---|---|---|---|
| **EMSC** (earthquakes) | WebSocket feed | Streaming | Producer → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **AISstream** (vessel positions) | WebSocket feed | Streaming | Producer → Kinesis → Firehose → S3 landing → Bronze (planned in P8, ADR-013) |
| **NASA FIRMS** (active fires) | Scheduled HTTP API | Batch | Airflow → S3 → Bronze via `COPY INTO` |
| **USGS Water Data** (river gauges) | HTTP polling | Polling | Container polling loop → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **NOAA** (ocean buoys) | HTTP polling | Polling | Container polling loop → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **GDACS** (disaster alerts) | RSS/API polling | Polling | Container polling loop → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |

Alert thresholds and watched regions are **not** a source: they are the `alert_rule` and `watch_region` dbt seeds
committed in the repository and read through `ref()` (ADR-014).

Ingestion paths are decided in ADR-008 (amended by ADR-013) and ADR-010. Details and status per source:
`docs/data-sources.md`.

## Data Layers

- **S3 Raw/Landing:** immutable source payloads for the MWAA batch path, partitioned by ingestion date. Streaming and polling sources never write S3 raw; Firehose delivers their messages to a separate landing bucket that lives in the streaming stack (ADR-013)
- **Bronze:** data close to the source, with technical metadata. Batch tables carry `_batch_id`, `_ingested_at`, `_source_file`, `_source_system`, `_batch_date`; stream tables carry `_ingested_at`, `_source_file`, `_delivery_stream`
- **Silver:** types, deduplication, normalization and business rules (dbt staging, P5)
- **Gold:** analytical dimensions and facts (dbt marts, P5)
- **Quarantine:** records rejected by validations (structural → S3, semantic → Databricks)
- **Snapshots:** dbt snapshot history using SCD2 where historical tracking is required

The questions the platform answers are in `docs/business-questions.md`; the data quality questions are tracked
alongside them.

## Repository Structure

```
├── ingestion/        # extraction code (batch APIs, streaming producers)
├── orchestration/    # Airflow DAGs
├── infra/terraform/  # AWS (persistent, ephemeral, streaming) and Databricks
├── docs/             # architecture, ADRs, runbooks, evidence, sources, business questions
└── tests/            # unit tests and recorded fixtures
```

Created in the phase that needs it: `dbt_project/` (P5) and `.github/workflows/` (P11). Neither exists yet.

## Status

| Phase | Scope | Status |
|---|---|---|
| P1 | Persistent foundation (Terraform, S3 raw, IAM, secrets, budget, Unity Catalog) | Done |
| P2 | Ephemeral MWAA create/run/destroy | Done |
| P4b | NASA FIRMS batch ingestion to Bronze | Done |
| P4c | Always-on foundation: EMSC, USGS Water Data, NOAA buoys, GDACS | Done (2026-12-01) |
| **P5** | **dbt Silver + Gold + tests + snapshots + seeds** | **Current — not started** |
| P6 | Data quality and quarantine | Planned |
| P7 | Daily pipeline on MWAA | Planned |
| P8 | AISstream scale-out | Planned |
| P9 | Flink streaming ETL and curated features | Planned |
| P10 | SageMaker predictive analytics | Planned |
| P11 | CI/CD with OIDC | Planned |
| P12 | Databricks AI/BI dashboards | Planned |
| P13 | Security, reliability and portfolio hardening | Planned |

P3 and P4 ran against World Bank and FRED, retired on 2026-11-06; they stay in the plan as completed history.
Fivetran and the automated source discovery agent were withdrawn on 2026-12-01 (ADR-014, ADR-015).

## Getting Started

**Prerequisites:** AWS account, Databricks workspace (AWS), Terraform 1.x, Python 3.12+.

```bash
# 1. Infrastructure (plan only; Afonso applies)
cd infra/terraform/aws/persistent && terraform init && terraform plan
cd ../ephemeral && terraform init && terraform plan   # MWAA, apply/destroy manually
cd ../../databricks && terraform init && terraform plan

# 2. Python dependencies
pip install -e ".[dev]"

# 3. Tests
pytest

# 4. dbt (from P5 onwards)
cd dbt_project && dbt deps && dbt build
```

Credentials and API keys live in AWS Secrets Manager, never in the repository.

## CI/CD

Planned in P11; no workflow exists yet.

| Event | Actions |
|---|---|
| Pull Request | tests, `dbt parse`, DAG import test, lint, gitleaks, `terraform plan` |
| Merge to `main` | persistent-stack `terraform apply`, Databricks deployment, `dbt build` |

Merge to `main` never creates the ephemeral MWAA stack or the streaming stack; both are applied and destroyed
manually.

## Costs

MWAA and the Databricks SQL Warehouse are the most expensive batch components. An AWS Budget is configured
($10/month guardrail with alerts at 50%, 80%, 100% actual and 100% forecasted); shut resources down when not in use.

The streaming and large-volume extensions are not bound by the $10/month threshold; their compute and budget model is
decided in ADR-011, which adds a separate streaming budget with a provisional limit that Afonso sets and adjusts
after a measured window. The account-wide $10/month budget is still charged for streaming spend, because it filters
only on the linked account.

## License

MIT
