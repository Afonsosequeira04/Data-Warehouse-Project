# ADR-013: Streaming landing through Firehose and Auto Loader on Databricks Free Edition

## Status

Accepted (2026-11-30).

## Context

ADR-008 (Accepted 2026-11-12) sends the always-on producers to Kinesis and has a Databricks Structured
Streaming job read Kinesis directly and write the `bronze.stream_<source>` Delta tables. It also records, in
its "Direction" section, that "the Free Edition workspace supports Structured Streaming jobs and the Kinesis
connector", based on an answer given on 2026-11-06 rather than on Databricks documentation.

On 2026-11-30 the official documentation was checked again and it contradicts that assumption. The findings,
with the page and its last-updated date, are:

| Source (last updated) | What it says |
| --- | --- |
| [Databricks Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations) (2026-11-16) | "Free Edition users only have access to serverless compute resources. Custom compute configurations are not supported. Additionally, outbound internet access is restricted to a limited set of trusted domains." Also: "Jobs: Max of 5 concurrent job tasks per account", "Lakeflow pipelines: One active pipeline per pipeline type", "No access to the account console or account-level APIs". A fair-usage quota exists; when it is exceeded, "your workspace's compute resources will be shut down and unavailable for the rest of the day". The quota value is not published. |
| [Serverless compute limitations](https://docs.databricks.com/aws/en/compute/serverless/limitations) (2026-11-23) | For DML, serverless permits only `CSV, JSON, AVRO, DELTA, KAFKA, PARQUET, ORC, TEXT, UNITY_CATALOG, BINARYFILE, XML, SIMPLESCAN, ICEBERG`. `KINESIS` is absent. Supported streaming triggers are `Trigger.AvailableNow()` and the deprecated `Trigger.Once()`; `Trigger.Continuous` and `Trigger.ProcessingTime` are "not supported in serverless notebooks or jobs". "You must use Unity Catalog to connect to external data sources. Use external locations to access cloud storage." |
| [Streaming on serverless compute](https://docs.databricks.com/aws/en/compute/serverless/streaming) (2026-11-05) | For "Incremental ingestion from cloud storage", the recommendation is "Auto Loader inside Lakeflow pipelines (for low latency) or in a serverless job with `Trigger.AvailableNow()` (if higher latency is acceptable)". For "Periodic micro-batch processing in a notebook or job": "Serverless job with `Trigger.AvailableNow()`. Cost-efficient when minute-level freshness is enough." Also: "Real-time mode in Structured Streaming requires classic compute." |
| [Compare Auto Loader file detection modes](https://docs.databricks.com/aws/en/ingestion/cloud-object-storage/auto-loader/file-detection-modes) (2026-09-11) | Directory listing is the default and is supported on AWS S3 for "All versions". File notification with file events needs Databricks Runtime 14.3 LTS or above and permission to create storage credentials and external locations. |

The conclusion is that the Free Edition cannot run the path ADR-008 describes. The workspace is
serverless-only, the Kinesis source is not in the serverless allow-list, and continuous or processing-time
triggers are rejected on serverless jobs. Both the "classic compute for real-time mode" statement and the
absence of `KINESIS` from an explicit allow-list are independent blockers; the second one is not a
documentation omission, because `KAFKA` is listed next to it.

How this repository reaches S3 today, for reference (read, not modified): the NASA FIRMS batch path writes
raw objects from Airflow and loads Bronze with `COPY INTO` through the SQL Warehouse, using an `s3://` path
authorised by the Unity Catalog external location `raw` (`read_only = true`), its storage credential and its
IAM role, all declared in `infra/terraform/databricks/unity_catalog.tf`. Serverless compute reaches S3 the
same way: a Unity Catalog external location, never a bare credential. The raw location is read-only by
design, so a writable landing location needs its own external location.

Constraints that still apply: no Firehose outside an accepted ADR (AGENTS.md), no billable resource outside
`infra/terraform/aws/streaming`, manual apply/destroy, Free Edition must be kept (ADR-011 Option 1), and no
price or limit may be assumed without a source.

## Decision Being Considered

Given that Databricks Free Edition is serverless-only and cannot read Kinesis, how should the always-on
producers land their messages in `bronze.stream_<source>` without abandoning Kinesis, ECS Fargate, the
manual streaming root or the Free Edition?

## Options

### Option 1: Move to a paid Databricks tier

Create a new Databricks account on a paid tier and run the job on classic or serverless compute with the
Kinesis connector.

**Trade-offs:**
- Pros: keeps ADR-008 exactly as written; continuous streaming is possible; the Kinesis connector is documented for classic compute.
- Cons: recurring Databricks spend with no measured figure; requires a new account and a new budget decision (ADR-011 Option 2); the largest change in the phase.
- Rejected: the cost model ADR-011 accepted is Free Edition, and this phase must not open a new spending commitment.

### Option 2: Kinesis → Firehose → S3 → scheduled serverless job with Auto Loader (chosen)

Keep the producers and Kinesis. Add an Amazon Data Firehose stream that reads the Kinesis stream and delivers
the records to an S3 landing prefix as JSON Lines. A scheduled serverless Databricks job runs Auto Loader
(`cloudFiles`, JSON) with `Trigger.AvailableNow()` and appends to one `bronze.stream_<source>` table per source.

**Trade-offs:**
- Pros: every component is documented for the compute tier actually available (serverless job, Auto Loader, JSON, `Trigger.AvailableNow`); no Databricks credential for Kinesis is needed at all; Firehose is a managed consumer, so no consumer code to maintain; the landing files give a replay window beyond Kinesis 24-hour retention while the stack is applied; the Kinesis and ECS decisions in ADR-008/ADR-010 stand.
- Cons: adds Firehose (previously out of scope) and an S3 landing bucket; latency becomes minute-level, not seconds; a second copy of the data exists in S3; the job is a scheduled micro-batch, not a continuously running query; the Free Edition quota can pause the job.
- Chosen.

### Option 3: Consumer in the container writes Delta directly

The producer container also reads Kinesis and writes Delta tables itself.

**Trade-offs:**
- Pros: no new AWS service; no Databricks source restriction.
- Cons: reimplements checkpointing and exactly-once semantics by hand; writes Delta outside Databricks; larger failure surface in the container; contradicts "dbt and Databricks own the transformation side" and the separation the project already has.
- Rejected.

### Option 4: Stop the phase at the producers

Keep the producers and Kinesis and defer the Bronze leg.

**Trade-offs:**
- Pros: no new component.
- Cons: the phase's Definition of Done is not met; no Bronze table, no evidence of an end-to-end path.
- Rejected.

## Decision

Accepted by Afonso on 2026-11-30.

**Option 2.** The always-on path becomes:

```
ECS Fargate producers (unchanged, ADR-010)
  └─> Kinesis Data Streams (1 shard, 24 h retention, unchanged)
        └─> Amazon Data Firehose (new, in infra/terraform/aws/streaming)
              └─> S3 landing prefix, JSON Lines (new bucket in the streaming root)
                    └─> scheduled serverless Databricks job, Auto Loader (cloudFiles, JSON)
                          + Trigger.AvailableNow()
                          └─> bronze.stream_emsc_earthquakes
                              bronze.stream_usgs_water_gauges
                              bronze.stream_noaa_ocean_buoys
                              bronze.stream_gdacs_disaster_alerts
```

The path is described as **near-real-time ingestion with incremental micro-batch processing**. It is not
real-time and must not be called real-time in any document: the freshness is bounded by the Firehose buffer
interval, the job schedule and the queue of files waiting for the next run, and the measured latency is
recorded as evidence instead of being promised.

Design points fixed by this ADR:

- **One Kinesis stream, one Firehose stream.** Firehose reads from `LATEST` when it is created, so the
  Kinesis stream and the Firehose stream must exist before the producers start; this ordering belongs in the
  runbook.
- **JSON Lines in S3.** Firehose concatenates records without delimiters by default. Each record published to
  Kinesis therefore ends with a newline, so a delivered object is valid JSON Lines regardless of the Firehose
  configuration. Firehose's own `AppendDelimiterToRecord` processor is documented and remains a fallback, but
  the producer-side delimiter is the primary mechanism because it is testable without AWS.
- **Single landing prefix, no dynamic partitioning (decided 2026-11-30).** All four sources write to the same
  prefix layout, `s3://<landing>/stream/year=YYYY/month=MM/day=DD/hour=HH/`, and the separation by `source` is
  done in Databricks: four Auto Loader streams, each with its own checkpoint, read the same prefix and filter on
  the `source` column of the envelope before appending to their own table. Dynamic partitioning by `source` was
  rejected because it adds a per-GB, per-object and per-JQ-hour charge for no analytical gain (the Bronze tables
  already separate the sources), and because the JQ processing hour is priced per hour of processing with no
  documented way to bound it at this volume. The Firehose buffer is the documented minimum without dynamic
  partitioning: 60 s interval and 1 MiB size, so small volumes still deliver every minute.
- **Bronze schema.** One table per source, `bronze.stream_<source>`, with the envelope columns
  (`source`, `message_id`, `record_key`, `source_timestamp`, `producer_id`, `ingested_at`, `payload_format`,
  `payload` as STRING) plus stream metadata (`_ingested_at`, `_source_file`, `_firehose_delivery_stream`).
  Typing and normalisation stay in dbt, as in the batch path.
- **Checkpoints and schema location.** Unity Catalog managed storage, in a dedicated volume that is never
  inside the raw external location (ADR-008, open question 2).
- **Quarantine.** Unchanged in shape: `quarantine/stream/<source>/` in S3 with source, batch id, rejection
  reason and rejected-at timestamp (ADR-002). It does **not** live in the landing bucket: that bucket is
  destroyed with the streaming stack and expires every object after seven days, which is exactly when a
  quarantined record is most needed and least available. The streaming root writes to a dedicated bucket owned by
  the persistent stack (`<project>-quarantine-<name_suffix>`, 90-day expiry, `prevent_destroy`), so a rejected
  record outlives the destroy. The task role can only `s3:PutObject` under `quarantine/stream/`; nothing reads
  quarantine credentials from the producer.
- **Landing bucket lifecycle.** The landing bucket belongs to the streaming root and is destroyed with it,
  objects included. Bronze remains the system of record; the landing objects are a delivery buffer and a replay
  window, not storage that must survive a destroy. The bucket name is deterministic
  (`<project>-stream-landing-<name_suffix>`), so re-applying recreates the same bucket and the existing Unity
  Catalog external location validates against it again; it must never be renamed without recreating the
  external location.
- **Free Edition quota.** The job runs on the Free Edition quota and can be paused by it. Nothing upgrades
  automatically and no billing starts; a pause longer than the Kinesis retention window loses the messages
  that fall out of the stream (ADR-011).

### What this replaces

- **ADR-008, Key Design Points, "No immutable raw S3 object"**: the statement that "unlike the batch path,
  streaming messages are not first written to S3 raw. The first persistent copy is Bronze; Kinesis retains
  messages for 24 hours and bounds replay" no longer holds. Messages now pass through an S3 landing prefix
  before Bronze, so replay is bounded by Kinesis retention **and** by how long the landing objects are kept.
  Bronze remains the first *queryable* copy and the system of record.
- **ADR-008, Decision**: "a Databricks Structured Streaming job on serverless compute writes the
  `bronze.stream_<source>` Delta tables" becomes a scheduled serverless job using Auto Loader with
  `Trigger.AvailableNow()`.
- **ADR-008, Scope Limits**: "Firehose remains out of scope until a later accepted ADR" is superseded by this
  ADR for the Kinesis-to-S3 landing only. Firehose for any other purpose stays out of scope.
- **ADR-010, "Not chosen: pollers writing S3 files loaded by Auto Loader"**: the reason given was that it
  "adds a second ingestion path and a second Bronze loader for no architectural gain while the platform
  already has Kinesis". The architecture now has a documented constraint that makes the Kinesis consumer
  unavailable on the only compute tier the project uses, so the trade-off changed. The producers still do not
  write S3 files themselves; Firehose does, from Kinesis, so there is still one ingestion path and one
  Bronze loader.
- **ADR-008, "Future considerations"**: the optional Firehose consumer is no longer optional or future work;
  it is part of the path.

This ADR does not change the producer design (one container, one task, in-memory deduplication), the Kinesis
stream configuration, the ECS runtime decision or the budget model. It changes only how messages travel from
Kinesis to Bronze.

## Consequences

### Architecture

- Adds Amazon Data Firehose, an S3 landing bucket and a scheduled serverless Databricks job with Auto Loader.
  Kinesis, ECS Fargate, ECR and the producers stay as decided in ADR-008 and ADR-010.
- Removes every Databricks-to-Kinesis credential, connection and network requirement. Databricks only needs
  read access to the landing prefix and write access to its checkpoint volume.
- Two copies of a message exist while the stack is applied: the landing object and the Bronze row.

### Cost

- Firehose is billed per GB read from Kinesis (US$0.029 per GB for the first 500 TB/month in `us-east-2`,
  AWS Price List API, published 2026-11-25). At this project's volume the Firehose charge is cents per day;
  the dominant cost stays the Fargate task and the Kinesis shard. The measured estimate belongs in the
  implementation plan and in ADR-011.
- The landing bucket adds S3 storage and PUT requests, bounded by a lifecycle rule.
- Databricks stays at US$0.00 within the Free Edition quota; the cost is a quota pause, not a bill.

### Operations

- Freshness is minute-level and depends on three intervals (Firehose buffer, job schedule, job duration).
  Measure it; do not promise it.
- Firehose starts at `LATEST`, so apply order matters: Kinesis and Firehose first, producers second.
- The job is a scheduled task, so a missed or failed run is visible as a gap, and a rerun resumes from the
  Auto Loader checkpoint.
- **The job is created paused and only runs while the streaming stack is applied.** The runbook says to
  resume it after the streaming apply and pause it before the destroy; a paused job cannot spend Free Edition
  quota failing against a bucket that no longer exists.
- Destroying the streaming root deletes the landing bucket. Re-applying starts from an empty prefix and the
  existing checkpoint; a deliberate reset of the checkpoint volume is a separate, documented action.

### Data quality

- **Bronze can contain duplicates.** The producers deduplicate in memory only, so a container restart
  republishes records that were already delivered, and Auto Loader processes each landing file exactly once
  but cannot deduplicate across restarts. Silver deduplicates with the per-source key recorded in each spike.
  This is expected behaviour and must be documented as such, not treated as a pipeline failure.
- A job restart resumes from the checkpoint and does not re-read files it already committed, so duplicates
  come from the producer side, not from the job.

### Security

- No long-lived Databricks credential for Kinesis. Firehose uses a delivery role scoped to the one Kinesis
  stream and the one landing bucket. Databricks uses a Unity Catalog external location over the landing
  prefix, with a role that can read that prefix only.
- The landing bucket stays private, encrypted with SSE-S3 (D-003) and blocked from public access.
- No Firehose SSE-KMS: the provider documents that server-side encryption should not be enabled on a Firehose
  stream whose source is Kinesis.

### Developer experience

- The producer code does not change except for the newline at the end of each record.
- The Databricks side becomes a small, readable Auto Loader job instead of a streaming query against an
  unsupported source.

### Timeline

- Adds one AWS service and one job definition to the phase, and one documented ordering constraint at apply
  time. No new account, no new tier and no new credential model.

## (i) versus (ii): scheduled job now, continuous pipeline later

| | (i) Scheduled serverless job + Auto Loader + `Trigger.AvailableNow()` | (ii) Lakeflow pipeline in continuous mode + Auto Loader |
| --- | --- | --- |
| Status | Implemented by this ADR | Possible evolution, not implemented in P4c |
| Freshness | Minute-level; bounded by the job schedule | Seconds to minutes; the pipeline stays running |
| Free Edition fit | One scheduled job; counts against "max 5 concurrent job tasks per account" | Consumes the "one active pipeline per pipeline type" slot permanently |
| Cost on Free Edition | Compute starts and exits per run | Pipeline runs continuously and consumes quota continuously |
| Recovery | Rerun resumes from the checkpoint | Managed state and automatic recovery |
| Complexity | Small job, standard Auto Loader options | Pipeline definition, continuous mode, pipeline-scoped configuration |
| Why not now | Chosen: simplest path that satisfies the minute-level requirement inside the quota | Deferred: better freshness, but it holds the only pipeline slot and burns quota 24/7 |

The comparison criterion is the Free Edition quota. A continuous pipeline would keep consuming the single
allowed pipeline slot and the daily quota for as long as it runs, which is the resource the project can least
afford to spend on a portfolio demonstration. The scheduled job only spends quota while it runs.

## Alternatives rejected

- **Paid Databricks tier (Option 1)**: contradicts ADR-011 Option 1 and opens a recurring spend with no
  measured figure.
- **Delta writer inside the container (Option 3)**: hand-written checkpointing, Delta writes outside
  Databricks, and a much larger failure surface.
- **Stopping at the producers (Option 4)**: does not meet the Definition of Done.
- **Auto Loader reading Kinesis directly**: not possible; Auto Loader reads files, not streams.
- **Producers writing S3 files directly**: would put retry, batching and delivery semantics in the producer
  and duplicate what Firehose already does; Firehose is the managed consumer the architecture was missing.

## Open points carried into implementation

1. Firehose buffer values (interval and size) and job schedule are fixed in this ADR (60 s / 1 MiB, 10-minute
   schedule); any change is a new decision, not a tuning knob changed silently.
2. Task sizing and liveness (still open in ADR-010).
3. The streaming budget in the persistent stack, which must exist and be tested before the first apply
   (ADR-011).

## Related

- ADR-002: quarantine boundary
- ADR-008: streaming ingestion path (amended by this ADR)
- ADR-010: always-on producer runtime (the "not chosen" poller option is revisited here)
- ADR-011: compute and budget model (Free Edition quota behaviour)
- ADR-001: Bronze loading for the batch path (COPY INTO, unchanged)
- `docs/NOTION_PROJECT_PLAN.md`: P4c tasks and Definition of Done
- `docs/data-sources.md`: per-source ingestion mode and findings
