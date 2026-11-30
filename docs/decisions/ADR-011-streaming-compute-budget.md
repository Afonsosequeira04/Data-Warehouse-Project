# ADR-011: Compute and Budget Model for Streaming and Large-Volume Extensions

## Status

Accepted (2026-11-12)

## Context

The original platform was designed around a small, batch-only footprint:

- Six-month budget guardrail of about US$10/month for the persistent AWS stack.
- Databricks Free Edition for the workspace and SQL Warehouse.
- MWAA and a NAT Gateway used only in short, deliberate work windows (ADR-004).

The replanned platform keeps those constraints for the batch path: only NASA FIRMS still runs inside the small budget. The other five sources are always-on and break that envelope:

1. **Always-on ingestion** (EMSC, AISstream, USGS Water Data, NOAA buoys, GDACS) needs a producer container (ADR-010, Accepted 2026-11-12), a Kinesis stream with 24-hour retention, a Databricks Structured Streaming job, and checkpoints. None of these are covered by the batch guardrail, and the producers cannot be turned off without abandoning the freshness claim.
2. **Large-volume extensions** (for example, a wider FIRMS area, denser vessel traffic, or longer retention) can exceed Free Edition and TB-scale assumptions.

Afonso has directed that always-on streaming and the large-volume extensions are **not bound by the US$10/month guardrail or by Free Edition limits**. What has not been decided is which compute tier and which budget envelope govern them, and how spend is stopped when the streaming root is destroyed.

Current state of the account matters: Databricks Free Edition has usage limits, and the AWS account has budgets and alerts (per the persistent stack). This ADR must not invent monthly figures. The cap is **to be set by Afonso**, based on real prices measured while the streaming root is applied.

## Decision Being Considered

Which compute tier (workspace/SQL/Jobs) should run streaming and large-volume workloads, and which budget envelope and stop procedure should govern that spend, given that it is deliberately outside the US$10/month batch guardrail?

## Options

### Option 1: Keep Free Edition, smallest compute, monthly cap and manual stop

Keep Databricks Free Edition and the smallest available compute for the streaming job; run streaming while the streaming root is applied; set a monthly budget cap and tear everything down to stop spend.

**Trade-offs:**
- Pros: No new Databricks spend commitment; consistent with the existing portfolio budget story; forces a clean start/stop runbook.
- Cons: Free Edition limits may block a 24/7 streaming job or the required Kinesis connector behavior; a monthly cap plus manual stop still requires someone to notice the budget alert; the platform may spend more time being rebuilt than running.
- Best use: proving the streaming path cheaply before committing to paid compute.

### Option 2: Paid workspace tier with serverless/Jobs compute

Move the Databricks workspace (or only the streaming workload) to a paid tier with serverless or Jobs compute sized for the stream, and keep the batch path on the free/smallest footprint.

**Trade-offs:**
- Pros: A real 24/7 streaming deployment is feasible; serverless avoids a permanently running cluster; the platform demonstrates cost-aware tiering.
- Cons: Introduces recurring Databricks spend; requires a clear account/workspace decision and Afonso's budget approval; more Terraform and account configuration; a paid tier is a larger change than the rest of the portfolio.
- Best use: the durable streaming deployment once the path is proven.

### Option 3: No fixed cap, alerts only

Run the streaming and large-volume work with budget alerts but no hard monthly cap, relying on Afonso to notice the alerts and destroy the streaming root manually.

**Trade-offs:**
- Pros: Maximum flexibility for spikes and experiments; no artificial ceiling on a portfolio demonstration.
- Cons: Weakest cost discipline; an unattended producer or stream can accumulate charges; contradicts the project's documented cost-awareness goal.
- Best use: not recommended as the default.

## Consequences

### Architecture

- Option 1 and Option 2 both require the streaming Terraform root (`aws/streaming`) and the Databricks streaming job described in ADR-008. Option 2 may also require changes to the Databricks Terraform stack and account tier.
- The batch path keeps the current persistent stack, MWAA windows, and SQL Warehouse auto-stop.

### Cost

- The batch guardrail (about US$10/month) stays in force for the batch path only.
- The streaming/large-volume envelope is separate. The exact monthly cap is **to be set by Afonso** after the first measured period. This ADR does not assume a figure.
- Every time the streaming root is applied, the expected resources and the exact stop/destroy commands must be documented. Creation and deletion time also bills.

### Operations

- Each option needs a documented start/stop runbook and a check that Kinesis, the producer, and the Databricks job are actually stopped afterwards.
- Option 1 adds repeated rebuild work; Option 2 needs a stable, always-on operational posture; Option 3 needs manual vigilance.
- Budget alerts must be verified before the first paid streaming run.

### Security

- No change to the secrets model: AISstream keys and Databricks tokens stay in Secrets Manager or the platform's secret mechanism.
- A paid Databricks tier may change workspace/account permissions, which must be reviewed against ADR-006 (least privilege).

### Developer experience

- Option 1 keeps the local/Free Edition workflow but limits what can be demonstrated.
- Option 2 is a more realistic deployment but requires account and budget setup.
- Option 3 is the least structured and should not be the default.

### Timeline

- Option 1 can start as soon as ADR-008 and ADR-010 are Accepted.
- Option 2 adds a budget approval and account/tier change before the durable streaming phase.
- Option 3 imposes no setup but risks cost surprises.

## Decision

Accepted by Afonso on 2026-11-12.

**Option 1: keep Databricks Free Edition, use the smallest available compute, and stop spend with a manual
stop and a manual destroy of the streaming Terraform root.** The batch path keeps its existing small monthly
guardrail; streaming and large-volume extensions remain deliberately outside it.

- **The monthly cap is not set.** It stays open until a first real streaming window is measured. This ADR does
  not invent a figure; Afonso sets it from measured usage.
- **Budget alerts before any apply.** AWS Budgets alerts covering the `aws/streaming` root must be created and
  tested **before the first apply** of that root. The persistent-stack budget is the batch guardrail: it filters
  on `LinkedAccount` only, so it is charged for the whole account and **does** count streaming spend, but its
  US$10/month threshold is not a streaming guardrail and it sends the same alerts for batch and streaming. A
  missing streaming budget is its own blocking gate.
- **Streaming budget (2026-11-30).** The persistent stack also holds a second, separate COST budget named
  `streaming-cost-guardrail`, filtered on the `Service` dimension to the services the streaming stack can bill
  (Kinesis, Firehose, ECS, ECR, CloudWatch Logs, and the task's public IPv4 or NAT under Amazon Virtual Private
  Cloud). It has email notifications for ACTUAL at 50/80/100% and FORECASTED at 100%, no budget actions, and a
  provisional monthly limit chosen by Afonso (`streaming_budget_limit_amount`). The limit is a tripwire for a
  forgotten stack, not the streaming ceiling of this ADR. Budgets without actions cost nothing. The account-wide
  budget is not modified.
- **Manual stop.** Spend stops by destroying the streaming root (ADR-008, ADR-010); Kinesis, the ECS service
  and the ECR image are the billable items while it is applied.

### Free Edition quota behaviour

Afonso's preference is no downtime when the free quota runs out, with a notification when billing starts.
That is not possible on Free Edition, and the Databricks documentation confirms why (checked 2026-11-12 on the
"Databricks Free Edition limitations" page, last updated 2026-10-18):

- Free Edition accounts have daily usage quotas. When a quota is exceeded, the workspace's compute is shut down
  and unavailable for the rest of the day, in extreme cases for the rest of the month; data and settings are
  kept and work resumes when the quota resets.
- Free Edition cannot be upgraded in place. Moving to the full platform requires a new Databricks account,
  which is ADR-011 Option 2.

Consequences recorded here so nobody assumes an automatic switch:

- There is **no automatic switch** to a paid tier and therefore **no automatic billing notification**; quota
  exhaustion simply pauses the streaming job.
- **Kinesis 24-hour retention bounds how long the job may stay paused without losing messages.** A pause longer
  than the retention window drops the messages that fall out of the stream.
- **Moving to a paid tier is a deliberate decision by Afonso** (ADR-011 Option 2) and requires a new ADR
  update and a budget approval, not an in-place upgrade.

## Related

- ADR-008: Streaming ingestion path (EMSC, AISstream, USGS Water Data, NOAA buoys, GDACS → Kinesis → Databricks)
- ADR-010: Where the always-on ingestion producers run (Accepted 2026-11-12)
- ADR-004: MWAA ephemeral operating model and window costs
- ADR-006: Unity Catalog grants in dev (permissions if the Databricks tier changes)
- `docs/NOTION_PROJECT_PLAN.md`: P4c always-on foundation, P8b AISstream scale-out, and budget rules
- `AGENTS.md`: "Monitoring and cost control"
