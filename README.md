# Cloud Data Platform

End-to-end, 100% cloud data platform for **Earth monitoring**: hazards (earthquakes, fires, floods, disasters) and maritime activity, ingested from six public sources and an operational database (Supabase PostgreSQL via Fivetran), a medallion architecture on Databricks, dbt transformations, Unity Catalog governance and infrastructure as code.

> The sources are real; the pipeline that ingests, transforms and governs them is real too.

## Architecture

![Architecture](docs/project-architecture.png)

Full details: [Technical Datasheet (PDF)](docs/technical_datasheet.pdf)

Notion Plan - https://app.notion.com/p/NOTION_PROJECT_PLAN-a0545b08c0b682c9adac81d55a468fd1?source=copy_link

## Stack

| Layer | Technology |
|---|---|
| Cloud / Storage | AWS, S3 |
| Orchestration | Amazon MWAA (Apache Airflow) |
| Ingestion (batch) | Python (scheduled HTTP APIs) |
| Ingestion (streaming/polling) | Python WebSocket consumers and polling loops on ECS Fargate, Amazon Kinesis, Amazon Data Firehose to an S3 landing prefix, scheduled serverless Auto Loader job (ADR-008, ADR-010, ADR-013) |
| Ingestion (database) | Fivetran (Supabase PostgreSQL) |
| Lakehouse | Databricks, Delta Lake |
| Governance | Unity Catalog |
| Transformation | dbt-core, dbt-databricks |
| BI | Databricks AI/BI |
| IaC | Terraform |
| CI/CD | GitHub Actions (OIDC) |
| Secrets | AWS Secrets Manager |

## Data Sources

| Source | Type | Mode | Path |
|---|---|---|---|
| **EMSC** (earthquakes) | WebSocket feed | Streaming | Producer → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **AISstream** (vessel positions) | WebSocket feed | Streaming | Producer → Kinesis → Firehose → S3 landing → Bronze (P8b, ADR-013) |
| **NASA FIRMS** (active fires) | Scheduled HTTP API | Batch | Airflow → S3 → Bronze |
| **USGS Water Data** (river gauges) | HTTP polling | Polling | Container polling loop → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **NOAA** (ocean buoys) | HTTP polling | Polling | Container polling loop → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **GDACS** (disaster alerts) | RSS/API polling | Polling | Container polling loop → Kinesis → Firehose → S3 landing → Bronze (ADR-013) |
| **Supabase PostgreSQL** | Fivetran connector (PostgreSQL) | Managed sync | Fivetran → Databricks (schema: raw_fivetran) |

Streaming and polling ingestion is decided in ADR-008; the producers' runtime is decided in ADR-010 (both accepted 2026-11-12);
how their messages reach Bronze is decided in ADR-013 (accepted 2026-11-30), which uses Amazon Data Firehose and an S3 landing
prefix read by a scheduled serverless Auto Loader job. This is near-real-time ingestion with incremental micro-batch
processing, not real-time. Details and status per source: `docs/data-sources.md`.

## Data Layers

- **S3 Raw/Landing:** immutable source payloads for the MWAA batch path, partitioned by ingestion date; streaming and polling sources never write S3 raw, and Firehose delivers their messages to a separate landing bucket that lives in the streaming stack (ADR-013)
- **Bronze:** data close to the source, with technical metadata (`_batch_id`, `_ingested_at`, `_source_file`, `_source_system`, `_batch_date`)
- **raw_fivetran:** Fivetran-managed landing area for the operational database (schema name confirmed in P8)
- **Silver:** types, deduplication, normalization and business rules (dbt staging)
- **Gold:** analytical dimensions and facts (dbt marts)
- **Quarantine:** records rejected by validations (structural → S3, semantic → Databricks)
- **Snapshots:** dbt snapshot history using SCD2 where historical tracking is required

The questions the platform answers are in `docs/business-questions.md`; the data quality questions are tracked alongside them.

## Repository Structure

```
├── ingestion/        # extraction code (APIs, streaming producers) and Fivetran config
├── orchestration/    # Airflow DAGs
├── dbt_project/      # models, snapshots, tests, macros
├── infra/terraform/  # AWS (persistent, ephemeral, streaming) and Databricks
├── docs/             # datasheet, diagrams, ADRs, runbooks, evidence
├── tests/
└── .github/workflows/
```

## Getting Started

**Prerequisites:** AWS account, Databricks workspace (AWS), Terraform, Python 3.11+, dbt-core with dbt-databricks.

```bash
# 1. Infrastructure
cd infra/terraform/aws/persistent && terraform init && terraform plan
cd ../ephemeral && terraform init && terraform plan   # MWAA, apply/destroy manually
cd ../../databricks && terraform init && terraform plan

# 2. Python dependencies
pip install -r requirements.txt

# 3. dbt
cd dbt_project
dbt deps
dbt build
```

Credentials and API keys live in AWS Secrets Manager, never in the repository.

## CI/CD

| Event | Actions |
|---|---|
| Pull Request | tests, `dbt parse`, DAG import test, lint, gitleaks, `terraform plan` |
| Merge to `main` | persistent-stack `terraform apply`, Databricks deployment, `dbt build` |

Merge to `main` never creates the ephemeral MWAA stack or the streaming stack; both are applied and destroyed manually.

## Costs

MWAA and the Databricks SQL Warehouse are the most expensive batch components. An AWS Budget is configured ($10/month guardrail with alerts at 50%, 80%, 100% actual and 100% forecasted); shut resources down when not in use.

The streaming and large-volume extensions are not bound by the $10/month threshold; their compute and budget model is decided in ADR-011, which adds a separate streaming budget with a provisional limit that Afonso sets and adjusts after a measured window. The account-wide $10/month budget is still charged for streaming spend, because it filters only on the linked account.

## License

MIT
