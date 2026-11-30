# Streaming Stack Up/Down Runbook

This runbook covers the always-on path: the producer container on ECS Fargate, Kinesis, Firehose, the S3 landing
bucket and the scheduled Databricks job that lands the messages in Bronze (ADR-008 as amended by ADR-013, ADR-010,
ADR-011).

Everything here is manual. CI never creates or destroys this stack, and neither the persistent nor the ephemeral
stack is involved.

## Prerequisites

- `AWS_PROFILE=dwh`, Terraform >= 1.10.0, Docker running, AWS CLI v2.
- The persistent stack is applied (it owns the budget and the state bucket).
- The streaming budget `streaming-cost-guardrail` exists and the notification email is verified. The budget is
  applied before the first streaming apply, never after.
- Databricks credentials are exported for the Databricks root (host and token), never committed.

## What the stack creates

| Resource | Name | Why it costs while it exists |
| --- | --- | --- |
| Kinesis stream | `<project>-stream-<env>-<suffix>` | per shard and hour |
| Firehose delivery stream | `<project>-stream-s3-<env>-<suffix>` | per GB delivered |
| S3 landing bucket | `<project>-stream-landing-<suffix>` | storage and PUT requests |
| ECR repository | `<project>-streaming-producers` | image storage |
| ECS cluster, service, task | `producers` | Fargate vCPU/GB-hour + public IPv4 |
| CloudWatch log groups | producers, Firehose | log ingestion and retention |

Measured model with the approved sizing (0.25 vCPU, 0.5 GB, one shard, public IPv4, no NAT): about
**US$0.033/hour ≈ US$0.79/day ≈ US$23.7/month** while the stack is applied and the task is running. The budget
limit is US$6/month, so it is expected to fire during a long window; that is the guardrail working, not a fault.

One bucket this stack **uses but does not create**: the quarantine bucket `<project>-quarantine-<suffix>`, owned
by the persistent stack so rejected records outlive the destroy (see `Down`). Its cost is negligible at this
volume and is counted by the account-wide budget, not by the streaming one.

No KMS key is created: the landing bucket uses SSE-S3 and the Kinesis stream is unencrypted at rest, because the
payloads are public hazard data and KMS is not required at project start (D-003).

## Apply order

1. Persistent stack — the streaming budget and the quarantine bucket (both already applied in P4c).
2. `infra/terraform/aws/streaming` — the resources in the table above.
3. `infra/terraform/databricks` — the read-only landing policy, the external location, the checkpoint volume and
   the paused job. It must come last because the external location validates against a bucket that has to exist.

Never reverse this order: the Databricks external location cannot validate against a bucket that does not exist.

## Networking

The task runs in the account's **default VPC** (`var.vpc_id` empty resolves to it with a `default = true` data
source) and in **every subnet of that VPC** (`var.subnet_ids` empty resolves to all of them), which in us-east-2
means the three default subnets, one per availability zone. The default VPC's main route table sends `0.0.0.0/0`
to the internet gateway, so the subnets are public.

The service sets `assign_public_ip = true` and uses the security group
`<project>-streaming-producers-<env>-<suffix>`, which has **one egress rule** (all protocols, `0.0.0.0/0`) and
**no ingress rules at all**: there is no HTTP endpoint, no port to open, and the health check is a local command.
Terraform owns every rule of that group, so the allow-all rules AWS puts on a new group are removed. The cost is
the public IPv4 charge (US$0.005/hour), which is still far below a NAT gateway.

Both variables exist so a future VPC can be passed explicitly; nothing else in the stack depends on the default VPC.

The service is created with `desired_count = var.desired_count`, whose default is **0**, and the resource ignores
changes to `desired_count`. A later `terraform apply` therefore does not reset a task started by the runbook to
0 (or, worse, restart it); scaling is only ever done by `aws ecs update-service`.

## Up

```bash
export AWS_PROFILE=dwh

# 1. Infrastructure
cd infra/terraform/aws/streaming
terraform init -backend-config="bucket=dwh-terraform-state-9015f2"
terraform plan  -var="name_suffix=9015f2" -out=plan-streaming.tfplan
terraform apply plan-streaming.tfplan

# 2. Image: the task cannot start before the image exists, which is why the
#    service is created with desired_count = 0.
cd ../../../..
REPO_URL="$(cd infra/terraform/aws/streaming && terraform output -raw ecr_repository_url)"
aws ecr get-login-password --region us-east-2 \
  | docker login --username AWS --password-stdin "${REPO_URL%%/*}"
# Braces matter: in zsh, "$REPO_URL:latest" applies the :l modifier and
# produces "...producersatest". Always write "${REPO_URL}".
docker build --platform linux/amd64 -f ingestion/streaming/Dockerfile -t "${REPO_URL}:latest" .
docker push "${REPO_URL}:latest"

# The task definition pins cpu_architecture = "X86_64", so the image must be
# linux/amd64. On an Intel Mac the default build already matches; on Apple
# Silicon the default is arm64, the task then fails at startup with an image
# platform mismatch, and --platform above is what prevents it. Verify:
docker image inspect "${REPO_URL}:latest" --format '{{.Os}}/{{.Architecture}}'

# 3. Scale the service to one task (Terraform ignores desired_count on purpose)
CLUSTER="$(cd infra/terraform/aws/streaming && terraform output -raw ecs_cluster_name)"
aws ecs update-service --cluster "$CLUSTER" --service producers --desired-count 1

# 4. Databricks: external location, checkpoint volume and the paused job
cd infra/terraform/databricks
terraform init -backend-config="bucket=dwh-terraform-state-9015f2"
terraform plan  -var="name_suffix=9015f2" # must show additions only
terraform apply -var="name_suffix=9015f2"
```

Then **resume the job**: in the Databricks UI (Workflows → `<project>-stream-bronze-<env>` → Resume), or through
the REST API with `jobs/reset` and `pause_status: "UNPAUSED"`. It is created paused on purpose.

### Verify it is running

```bash
aws ecs describe-services --cluster "$CLUSTER" --services producers \
  --query "services[0].[desiredCount,runningCount,deployments[0].rolloutState]"

aws kinesis describe-stream-summary --stream-name <project>-stream-dev-<suffix> \
  --query "StreamDescriptionSummary.[StreamStatus,RetentionPeriodHours]"

aws s3 ls "s3://<project>-stream-landing-<suffix>/stream/" --recursive | head

aws s3 ls "s3://<project>-quarantine-<suffix>/quarantine/stream/" --recursive | head

aws logs tail "/ecs/<project>-streaming-dev-<suffix>" --follow
```

A healthy task logs `connected to wss://...` for EMSC and one `poll:` line per polling source, and the health
check (`python -m ingestion.streaming.health`) stays silent in the logs because ECS only records a status change.

The first cycle of every source lands within seconds of the container starting: each polling thread polls before
its first wait and the threads start without a stagger or an initial sleep. The health check allows a 120 s start
period, so a task is only marked unhealthy about 210 s after start (120 s + 3 retries × 30 s), long after the
first cycle of a healthy source.

### Deployments

The service runs with `deployment_minimum_healthy_percent = 0` and `deployment_maximum_percent = 100`: the old
task is stopped before the new one starts, so there is never more than one EMSC consumer on the same WebSocket.
A deployment therefore has a gap of a few tens of seconds, during which nothing is published. The circuit
breaker rolls back a task definition that never becomes healthy.

Do not "improve" this to 100/100. With a desired count of 1 it deadlocks: the minimum healthy percent is rounded
up (one task must stay RUNNING) and the maximum percent is rounded down (one task may exist), so ECS can neither
stop the old task nor start a new one, and the deployment stalls with a `unable to stop or start tasks during a
deployment because of the service deployment configuration` service event.

### Freshness and duplicates

- Freshness is bounded by three intervals: the Firehose buffer (60 s), the job schedule (10 minutes) and the job
  duration. Measure it as evidence; do not promise a figure.
- A container restart republishes everything the producers still hold in memory, because deduplication is in
  memory only. This is expected and documented; it is not a defect. Silver deduplicates.
- A job run after a pause resumes from the Auto Loader checkpoint and does not re-read processed files.

## Down

```bash
export AWS_PROFILE=dwh

# 1. Pause the job first (UI or jobs/reset with pause_status PAUSED). A paused
#    job cannot spend Free Edition quota failing against a deleted bucket.
# 2. Stop the task before deleting the infrastructure.
CLUSTER="$(cd infra/terraform/aws/streaming && terraform output -raw ecs_cluster_name)"
aws ecs update-service --cluster "$CLUSTER" --service producers --desired-count 0

# 3. Destroy the streaming stack (landing bucket included)
cd infra/terraform/aws/streaming
terraform destroy -var="name_suffix=9015f2"
```

What survives the destroy, on purpose:

- The Databricks external location, checkpoint volume, IAM policy and the paused job. None of them bills.
- The checkpoints in the Unity Catalog volume, so a later apply resumes from them instead of re-reading files.
- Bronze, which is the system of record for every message; the landing bucket is only a delivery buffer.
- The **quarantine bucket** `<project>-quarantine-<suffix>`, owned by the persistent stack. A rejected record is
  the evidence used to diagnose a bad payload, so it is the one S3 object this path writes that must outlive the
  destroy. It expires objects after 90 days (`quarantine_retention_days`), far longer than the landing bucket's 7.

What does not survive: the landing objects. The bucket is destroyed with the stack because a bucket that outlives
its stack would need `prevent_destroy` in an ephemeral root and would keep billing after the phase.

### Verify nothing is left running

```bash
aws ecs list-clusters --query "clusterArns[?contains(@,'streaming')]"
aws kinesis list-streams --query "StreamNames[?contains(@,'stream')]"
aws firehose list-delivery-streams --query "DeliveryStreamNames[?contains(@,'stream')]"
aws s3api head-bucket --bucket <project>-stream-landing-<suffix>   # expect 404
```

### Re-apply after a destroy

The bucket name is deterministic (`<project>-stream-landing-<suffix>`), so a new apply recreates the same bucket
and the existing external location validates against it with no Terraform change. Check it explicitly:

1. `terraform plan` in `infra/terraform/databricks` shows no changes.
2. In Unity Catalog → External locations → the streaming landing location, the "Test" action succeeds again.
3. The first resumed job run lands fresh objects without touching the old checkpoint state.

If the bucket name is unavailable (it was taken by another account after the destroy), **stop**: do not rename the
bucket, because the external location and the job parameters point at the name.

## Budget reconciliation (first month)

The budget filters on the `Service` dimension, and this account had no usage of Kinesis, Firehose, ECS or ECR
before P4c, so the exact Cost Explorer display names are verified against the first month:

```bash
aws ce get-cost-and-usage \
  --time-period Start=<first-of-month>,End=<today> \
  --granularity MONTHLY --metrics UnblendedCost \
  --filter '{"Dimensions":{"Key":"SERVICE","Values":["Amazon Kinesis","Amazon Kinesis Firehose","Amazon Data Firehose","Amazon Elastic Container Service","Amazon EC2 Container Registry (ECR)","Amazon Elastic Container Registry","AmazonCloudWatch","Amazon Virtual Private Cloud"]}}'
```

Compare with `aws budgets describe-budget --budget-name streaming-cost-guardrail`. If a service reports spend under
a name that is not in the filter, add it to `infra/terraform/aws/persistent/budgets.tf`. A missing name undercounts;
an unknown name is inert.

Reminder: the account-wide `monthly-cost-guardrail` budget also counts streaming spend, because it filters only on
the linked account. Two alerts are expected.
