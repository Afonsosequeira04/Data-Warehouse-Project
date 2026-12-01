# ADR-016: Flink streaming ETL as an independent Kinesis consumer

## Status

Proposed (2026-12-01). Afonso accepts this ADR when P9 starts; nothing in it is implemented yet.

## Context

ADR-008 as amended by ADR-013 gives the platform one consumer of the Kinesis stream: Firehose, which delivers the
original producer events to an S3 landing prefix and stops there. Bronze keeps those events close to the source, and
Silver does the typing, deduplication and normalization in dbt.

That design answers "what did the source publish" well. It answers "what is happening right now, already parsed,
normalized, deduplicated and aggregated" only after a dbt run. For features that a model needs at low latency — a
rolling wave-height anomaly, a rising-gauge rate of change, an event count per region per window — the batch-shaped
path adds latency and repeats work that a stream processor can do once.

The platform also has no second consumer of the stream. Firehose proves one consumption pattern; a stream processor
proves a different one (stateful, windowed, stateful recovery) on the same event backbone.

Constraints that apply today:

- Kinesis, ECS/Fargate, ECR and Firehose are allowed only inside `infra/terraform/aws/streaming`, applied and destroyed
  manually (ADR-008, ADR-010, ADR-013). Any new streaming compute must follow the same rule.
- The Databricks side is Free Edition, serverless-only, and cannot read Kinesis (ADR-013). Flink output must therefore
  arrive as files in S3, read by Auto Loader — not as a Kinesis source inside Databricks.
- The budget model is ADR-011: measured windows, manual apply/destroy, nothing billable left running.
- No real-time claim. Source polling frequency, file rolling, checkpoint intervals and Auto Loader ingestion all add
  latency before output is queryable.

## Options

### Option 1: Do nothing — keep Firehose as the only consumer

**Trade-offs:**
- Pros: no new service, no new cost, no new operational surface.
- Cons: no stateful streaming transformation anywhere in the platform; every derived metric waits for dbt; the
  "streaming" claim stays at "land the events".

### Option 2: Amazon Managed Service for Apache Flink, DataStream API (chosen)

Deploy a Flink application on Amazon Managed Service for Apache Flink in its own Terraform root under
`infra/terraform/aws/streaming`, consuming the existing Kinesis stream independently of Firehose. The application
parses, validates, normalizes and deduplicates events, enriches them with reference data, and computes time-window
aggregations and features. It writes checkpointed Parquet to a dedicated S3 processed prefix, which Auto Loader reads
into a Delta staging destination separate from raw Bronze.

**Trade-offs:**
- Pros: a genuine second consumer of the same stream, so the event backbone is demonstrably reusable; stateful,
  windowed processing with checkpoint-based recovery and replay; the output is already parsed and normalized, so
  Silver reconciles rather than re-does; the service is managed (no cluster to operate); file-based integration
  matches the Free Edition constraint that ADR-013 established; the raw archive stays untouched and complete.
- Cons: a new managed service, a new Terraform root and a new cost line; a second representation of the same events
  that Silver must reconcile without double counting; Flink application code and its tests are a real maintenance
  surface; checkpoint and file-rolling behaviour needs its own recovery testing.
- Chosen.

### Option 3: Flink writing directly to Delta with a connector

Use a Flink Delta sink instead of S3 files plus Auto Loader.

**Trade-offs:**
- Pros: one fewer hop; lower latency; no intermediate files to manage.
- Cons: the connector's compatibility with the Databricks Free Edition table format, the transaction protocol and
  recovery semantics are not verified for this workspace; a failed sink can leave the Delta table in a state that
  Auto Loader would not; the S3-plus-Auto-Loader route reuses a pattern already proven in P4c.
- Not chosen now. Kept as a documented alternative, subject to connector compatibility and recovery testing in P9.

### Option 4: Complex Event Processing with FlinkCEP

Use pattern matching to detect cross-event sequences and raise alerts.

**Trade-offs:**
- Pros: would answer "sequence of events" questions the current business questions do not ask.
- Cons: no approved business question requires a cross-event sequence rule; CEP state and rule maintenance would be
  designed for hypothetical requirements; it enlarges the phase without adding evidence for any BQ.
- Rejected. **Complex Event Processing is out of scope for this project.**

## Decision

P9 adds Amazon Managed Service for Apache Flink as a second, independent consumer of the existing Kinesis stream,
using the **DataStream API** for ordinary streaming ETL. FlinkCEP and Complex Event Processing are out of scope: no
predefined cross-event sequence rules, no CEP-based alerting.

Rules that the phase must respect:

- **Independence.** Firehose and Flink consume the same stream separately. Firehose keeps the original events; Flink
  produces derived output. Neither replaces the other, and neither reads the other's output.
- **Separate destinations.** Processed output lives under its own S3 prefix, never mixed with the Firehose landing
  prefix, and lands in a Delta staging destination separate from the raw `bronze.stream_<source>` tables.
- **Lineage.** Event ids, source timestamps, ingestion timestamps and the producing source survive the transformation
  end to end.
- **No double counting.** Raw and processed representations are reconciled in Silver; a metric is computed from one
  of them, never from both.
- **Manual lifecycle.** The Flink stack is applied and destroyed manually, inside `infra/terraform/aws/streaming`, and
  never by CI. The ADR-011 budget rules apply, and the P9 window records measured cost.
- **No real-time claim.** Freshness is measured, not assumed.

The initial target is the existing event contract: the Kinesis envelope with `message_id`, `source` and `ingested_at`,
plus each producer's payload. P9 verifies and documents that contract before writing the application.

## Consequences

- The architecture has three ingestion paths, and the streaming one has two independent consumers. Documentation,
  the README and the architecture diagram must say so and must not present Flink as implemented before P9.
- A new Terraform root, a new Flink application, its tests and its recovery procedure are added in P9, with measured
  cost and a post-destroy check.
- Silver gains a reconciliation step. This is a real modelling cost and must be covered by dbt tests in P6/P9.
- Replay and checkpoint recovery become testable claims, which is the point: the platform can show recovery rather
  than assert it.
- Kinesis retention, shard count and read capacity for two consumers are reviewed in P9, not assumed here.
- Nothing about Firehose, the raw archive, Bronze or the completed phases changes.

## Open questions (to close in P9)

- Exact Flink runtime version, application packaging and deployment mechanism supported for the account.
- Parquet file rolling and checkpoint interval values, measured against the freshness target.
- How the processed prefix is partitioned and how Auto Loader schema evolution is handled.
- The precise reconciliation rule in Silver between raw and processed records.

## References

- [ADR-008](ADR-008-streaming-ingestion-path.md) — streaming ingestion path, as amended by ADR-013
- [ADR-010](ADR-010-always-on-producer-runtime.md) — where the producers run
- [ADR-011](ADR-011-streaming-compute-budget.md) — compute and budget model
- [ADR-013](ADR-013-firehose-auto-loader-landing.md) — Firehose plus Auto Loader landing
- [ADR-017](ADR-017-sagemaker-predictive-analytics.md) — the phase that consumes these features
