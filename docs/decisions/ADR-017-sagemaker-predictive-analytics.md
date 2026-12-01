# ADR-017: SageMaker predictive analytics on curated lakehouse data

## Status

Proposed (2026-12-01). Afonso accepts this ADR when P10 starts; nothing in it is implemented yet.

P10 is a **mandatory** phase: it counts toward the definition of portfolio completion. Mandatory does not mean
always-on — the ADR-011 budget rules still apply.

## Context

By P10 the platform has a curated Delta history in Silver and Gold, an independent stream processor producing current
features (ADR-016), and a BI layer that reads Gold. What it does not have is any form of prediction: every dashboard
describes what happened, never what is likely to happen next.

A predictive step is the difference between "the gauge is rising" and "this gauge is likely to cross its threshold in
the next N hours". That is the kind of question the hazard framing of this project implies, and it is the one
capability a reviewer will look for beyond ingestion and transformation.

Constraints that apply:

- Databricks is Free Edition (ADR-011, ADR-013). Training and serving must therefore live outside it, or inside its
  documented limits. No assumption about GPU availability, cluster size or endpoint type is made here; the P10 spike
  measures them.
- The BI layer is Databricks AI/BI and reads Gold in Delta. It never reads SageMaker directly.
- Anything billable is applied and destroyed manually, with a measured cost and a post-destroy check.
- Predictions are only useful if their freshness and model version are visible next to the prediction.

## Options

### Option 1: No predictive phase — stop at descriptive analytics

**Trade-offs:**
- Pros: smallest scope, no new service, no new cost.
- Cons: the platform never answers a forward-looking question; a whole class of portfolio evidence (training,
  evaluation against a baseline, model registry, inference, predictions back into the lakehouse) is missing.
- Rejected by Afonso's decision on 2026-12-01: the phase is mandatory.

### Option 2: SageMaker training, registry and real-time endpoint (chosen)

Train from curated Delta history exported to S3, evaluate against a stated baseline, register the model in the
SageMaker Model Registry with an approval step, and serve inference from selected current features produced by Flink
(P9). Persist predictions back into Delta Gold with lineage columns.

**Trade-offs:**
- Pros: a complete, explainable ML lifecycle (data, training, evaluation, approval, serving, monitoring, write-back);
  the model is versioned and approvable; inference uses current features rather than a static snapshot; predictions
  sit next to observations in the same Gold layer the dashboards already read; the whole stack is reproducible from
  Terraform and destroyable.
- Cons: the most expensive phase in the project while applied; a new service and a new Terraform root; training data
  has to leave Delta and predictions have to return, both of which need a documented mechanism; a real-time endpoint
  is billable while it exists, so the window must be short and measured.
- Chosen, with the inference mode confirmed in the P10 spike (see open questions).

### Option 3: SageMaker serverless or asynchronous inference

Use serverless inference or asynchronous inference instead of a real-time endpoint.

**Trade-offs:**
- Pros: no idle endpoint cost; serverless scales to zero; asynchronous suits batch-shaped scoring.
- Cons: cold-start latency and payload limits may not fit a per-event or per-minute feature feed; concurrency and
  quota behaviour for this account are not verified; the choice depends on the actual scoring cadence, which is not
  known until the spike.
- Not decided here. Explicitly one of the options the P10 spike compares on cost and latency.

### Option 4: Batch transform only

Score in scheduled batches, no endpoint at all.

**Trade-offs:**
- Pros: cheapest and simplest; no serving infrastructure; fits a daily forecast horizon.
- Cons: cannot use current streaming features from P9, which is the point of having them; freshness is limited to the
  batch cadence.
- Not chosen, but kept as the fallback if a real-time or serverless endpoint proves unaffordable for the window.

## Decision

P10 adds a SageMaker predictive analytics capability with this shape:

```
Delta Silver / Gold historical data
-> SageMaker Training -> Model Registry (approval step) -> inference
Selected current features from Flink (P9) ----------------> ^
Predictions -> Delta Gold -> Databricks SQL Warehouse -> Databricks AI/BI
```

Rules that the phase must respect:

- **Training data** comes from the curated Delta Silver/Gold history, through a reproducible, versioned training
  dataset with a time-based train/validation split.
- **Flink does not predict.** P9 produces current rolling features; SageMaker estimates future outcomes using an
  approved model from the Model Registry. The separation is deliberate and must not blur.
- **Predictions are data.** They land in Delta with timestamps, forecast horizon, model version, feature version and
  input freshness, and they are covered by dbt tests.
- **Gold is the only serving surface for BI.** Databricks AI/BI reads Gold in Delta, never SageMaker. No QuickSight.
- **Evaluation against a baseline is mandatory.** A model that cannot beat a stated simple baseline is a negative
  result to be reported, not a reason to change the baseline.
- **Manual lifecycle and measured cost.** The SageMaker stack lives in its own Terraform root, applied and destroyed
  manually, never by CI, with the cost included in the ADR-011 budget model.
- **Nothing billable left running** after the window, verified and recorded as evidence.

The starting candidate target is the USGS gauge threshold-forecasting experiment from BQ-003; the final target,
horizon and baseline are confirmed in the P10 spike.

## Consequences

- A new Terraform root, a training pipeline, a model registry entry with approval, an inference path and a write-back
  path are added in P10, with measured cost and a post-destroy check.
- Gold gains prediction tables that must be documented, tested and explained next to observations; the BI layer gains
  a forecast view.
- The project must document how data moves out of Delta into training and how predictions return — a real design
  question, not an implementation detail.
- The budget model is extended with a training and inference line, measured in the window.
- Mandatory status means the definition of portfolio completion includes a model that beats its baseline. A negative
  result is reported as a finding, not hidden.
- Nothing about the ingestion paths, Bronze, the raw archive or the completed phases changes.

## Open questions (to close in P10)

- Inference mode: real-time endpoint, serverless, asynchronous or batch transform — decided on measured cost and
  latency, not assumption.
- How training data leaves Delta and how predictions return (for example an S3 export and an S3 landing read by Auto
  Loader or `COPY INTO`), within the Free Edition limits.
- Which current features from Flink are actually useful for the chosen target, and their cadence.
- The forecast horizon and the baseline the model must beat.
- Instance types, quotas and the measured cost of one full training-plus-serving window.

## References

- [ADR-011](ADR-011-streaming-compute-budget.md) — compute and budget model
- [ADR-013](ADR-013-firehose-auto-loader-landing.md) — landing pattern reused for predictions
- [ADR-016](ADR-016-flink-streaming-etl.md) — the feature producer
- `docs/business-questions.md` — BQ-003 and the candidate target
