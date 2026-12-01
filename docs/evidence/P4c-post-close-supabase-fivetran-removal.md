# Evidence - Supabase/Fivetran removal (post P4c close, pre P5)

Date: 2026-12-01. Decision: [ADR-014](../decisions/ADR-014-withdraw-supabase-fivetran.md).
This is a new evidence file. No existing evidence file was edited.

## What was removed and in which order

The Terraform code change is commit `5246cc6 infra: remove the Fivetran leftovers from the Terraform state`.
It was applied manually by Afonso with a separate approval per root.

The intended order was Databricks first, then AWS persistent. The Databricks root could not run at first
because its host and token were not available in the session, so the persistent root was planned, approved and
applied on its own, and the Databricks root was planned, approved and applied later once the credentials were
provided. Each root was still reviewed and approved as a separate plan.

| Applied (UTC) | Root | Result |
|---|---|---|
| 2026-12-01T21:41Z | `infra/terraform/aws/persistent` | `0 added, 1 changed, 1 destroyed` |
| 2026-12-01T21:57Z | `infra/terraform/databricks` | `0 added, 0 changed, 2 destroyed` |

Approval wording: the persistent plan was approved with the exact word `APPLY`. The Databricks plan was approved
with `apply` in lowercase; it was accepted as the same approval for that specific saved plan file, and no other
flag or target was added because of it.

## Root A - `infra/terraform/databricks`

### Pre-check (read-only)

`SHOW TABLES IN dwh_dev.raw_fivetran` through the SQL Statements API on the workspace warehouse
`77f92b769ca8025d` returned `SUCCEEDED` with **0 rows**: the schema existed and was empty, so no table was
dropped and no force destroy was needed.

### Plan (approved verbatim)

```
Plan: 0 to add, 0 to change, 2 to destroy.

Changes to Outputs:
  - schema_raw_fivetran_name = "raw_fivetran" -> null
```

- `databricks_grants.schema["raw_fivetran"]` destroyed (`for_each` key removed).
- `databricks_schema.raw_fivetran` destroyed with `force_destroy = false`.
- Nothing else in the plan: the catalog `dwh_dev`, the `bronze`, `silver`, `gold`, `quarantine` and
  `snapshots` schemas, their grants, the notebooks, the jobs, the storage credential and the stream-landing
  IAM policy only appeared as state refresh.

### Apply

```
databricks_grants.schema["raw_fivetran"]: Destruction complete after 1s
databricks_schema.raw_fivetran: Destruction complete after 0s

Apply complete! Resources: 0 added, 0 changed, 2 destroyed.
```

The remaining outputs still list `schema_bronze_name`, `schema_silver_name`, `schema_gold_name`,
`schema_quarantine_name`, `schema_snapshots_name`, `catalog_name`, the four external locations, the storage
credential, the SQL warehouse and the `stream_bronze` job/checkpoint path.

### Follow-up plan

```
No changes. Your infrastructure matches the configuration.
```

## Root B - `infra/terraform/aws/persistent`

### Pre-check (read-only)

`aws secretsmanager describe-secret` returned metadata only; the secret value was never read or printed.

```
Name        : cloud-data-platform/macro-watchlist-db
ARN         : arn:aws:secretsmanager:us-east-2:<aws-account-id>:secret:cloud-data-platform/macro-watchlist-db-k00A1R
Description : Supabase PostgreSQL (macro_watchlist) connection details for Fivetran
LastChanged : 2026-10-13T06:17:23+01:00
Tags        : project=cloud-data-platform, stack=persistent, environment=dev, managed_by=terraform
```

Afonso confirmed that deleting the secret was acceptable with the default recovery window.

### Plan (approved verbatim)

```
  # aws_iam_policy.mwaa_execution will be updated in-place
  # aws_secretsmanager_secret.macro_watchlist_db will be destroyed
Plan: 0 to add, 1 to change, 1 to destroy.

Changes to Outputs:
  - macro_watchlist_db_secret_arn = "arn:...:macro-watchlist-db-k00A1R" -> null
```

### Apply

```
aws_secretsmanager_secret.macro_watchlist_db: Destruction complete after 1s
aws_iam_policy.mwaa_execution: Modifications complete after 1s

Apply complete! Resources: 0 added, 1 changed, 1 destroyed.
```

The secret was destroyed with the provider's default recovery window and no force deletion. `DeletedDate` was
observed from `aws secretsmanager describe-secret` as `2026-12-01T21:41:23Z`; that timestamp is the moment the
deletion was requested, not the moment it becomes final. The end of the recovery window is **derived**, not
observed: the Terraform provider leaves `recovery_window_in_days` at its default of 30, so the secret becomes
eligible for final deletion 30 days after the `DeletedDate` (around 2026-12-31). Nothing in this evidence reads
the actual scheduled deletion time from the service. The IAM policy
`cloud-data-platform-mwaa-execution-dev` lost only the ARN entry of that secret; the `databricks` and `firms`
secrets and their ARN entries are unchanged, as are the raw, DAG, quarantine and Unity Catalog managed
buckets, the roles and the monthly budget.

### Follow-up plan

```
No changes. Your infrastructure matches the configuration.
```

## What is deliberately not done here

- The Supabase project and any Fivetran connector/destination are deleted by Afonso in the vendors'
  consoles; nothing in this repository can do that.
- The secret is in the 30-day recovery window, not purged.
- No bucket, IAM role, state key, catalog or schema was renamed, and no new infrastructure was added.

## Verification commands used

```
terraform fmt -check -recursive      (both roots, before the applies)
terraform init -backend=false        (both roots, Stage B)
terraform init -input=false          (both roots, Stage C)
terraform validate                   (both roots, Stage B)
terraform plan -out=<file outside the repo>   (both roots)
terraform apply <planfile>           (both roots, after the per-root approval)
terraform plan                       (both roots, follow-up: No changes)
```

No `-auto-approve`, `-target`, `-replace`, `terraform destroy`, `terraform state` or `terraform import` was used.
