# Prototype: UC-01 Make a Payment (vertical slice)

This is the vertical slice of the Stripe-like payment platform from Deliveries 1–3. It runs locally on the **[Floci](https://github.com/floci-io/floci)** AWS emulator (`floci/floci:2.5.0`, MIT, no account or token required). The same Terraform can be deployed to AWS Academy with `use_emulator=false`.

```
Client ──► API Gateway (REST) ──► λ t5-payment-api ──► DynamoDB t5-idempotency (DS-03)
                                     │  ├─ λ t5-fraud-scoring
                                     │  ├─ λ t5-bank-sim
                                     │  └─ PostgreSQL: payments + outbox (DS-02)
                                     └─► SQS t5-payment-events ──► λ t5-ledger-worker ──► PostgreSQL ledger (DS-04)
                                                                       └─► SQS t5-notifications ──► λ t5-webhook-worker ──► seller webhook
        λ t5-outbox-relay (EventBridge, every minute) ──► SQS t5-payment-events          (every queue has a DLQ)
```

## 1. Requirements

| Tool | Version | Notes |
|---|---|---|
| Docker Engine + Compose plugin | Docker ≥ 24, Compose v2 | Your user must be able to run `docker` without `sudo`. |
| Python | 3.10+ | Used by the helper scripts (standard library only). |
| `curl`, `zip`, `bash`, `make` | any | |
| Terraform | ≥ 1.6 (**optional**) | If it is not installed, the scripts run `hashicorp/terraform:1.9.8` in Docker. |
| AWS CLI | v2 (**optional**) | Not required. `scripts/floci.py` covers status, logs and invocations. |

Free ports: **4566** (Floci), **5432** (PostgreSQL), **8080** (webhook receiver).

## 2. Run it

```bash
cd prototype
./setup.sh        # ~2–3 min the first time (pulls images); ~1 min afterwards
make test-infra   # checks every resource of contracts/resources.md
make demo         # end-to-end flow (client/demo.py)
./teardown.sh     # stops everything and removes local state
```

`setup.sh` runs these steps in order:
1. Checks dependencies.
2. Runs `docker compose up` (Floci, PostgreSQL 16 and the webhook receiver).
3. Applies `contracts/schema.sql`.
4. Packages every `src/<fn>/` into `build/<fn>.zip`.
5. Runs `terraform apply`. This creates 42 resources: API Gateway, 6 Lambdas, 4 SQS queues, 2 DynamoDB tables, an EventBridge schedule, IAM roles and event-source mappings.
6. Writes `.env.generated`.
7. Runs a smoke test.

### Test client (`client/`)

`demo.py`, `scenarios.py` and `mock_server.py` use only the standard library. `loadtest.py` uses `httpx`, so the client has its own virtual environment (needed for the load test and the P4 unit tests):

```bash
python3 -m venv client/.venv
client/.venv/bin/pip install -r client/requirements.txt

set -a; source .env.generated; set +a      # exports API_BASE_URL and the DB settings
python3 client/demo.py                     # one payment, followed through outbox, ledger and webhook
python3 client/scenarios.py                # approved, replay, 409, declined, review, block, timeout, 400
client/.venv/bin/python client/loadtest.py --rps 5 --duration 60 --concurrency 16 --retry \
    --output ../delivery_4/evidence/loadtest-normal.csv
client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v
```

`make demo` runs `client/demo.py` with `.env.generated` already loaded.

The API base URL is stable: `http://localhost:4566/restapis/t5api/dev/_user_request_`

```bash
source .env.generated
curl -s -X POST "$API_BASE_URL/v1/payments" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $(uuidgen)" \
  -d '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}'
```

### Dashboard (`dashboard/`)

A local web UI over the running environment (standard library only, no build step):

```bash
make dashboard        # http://127.0.0.1:8090
```

It shows the live architecture with queue and table counters, creates payments with every magic token,
runs the 14 contract cases, traces a payment through PostgreSQL, the outbox, the ledger, the webhook
delivery and the Lambda logs, and starts the demo, the unit tests, chaos A/B/C and load tests from the
browser. It also charts every CSV under `delivery_4/evidence/`. The user guide (Spanish) is
[`../docs/06-dashboard.md`](../docs/06-dashboard.md).

## 3. Day-to-day commands

Run `make help` to list all targets.

| Command | What it does |
|---|---|
| `make redeploy-fn FN=payment_api` | Repackages and redeploys **one** function (~15 s). Use it while coding. |
| `make deploy` | Repackages everything and runs `terraform apply` without restarting containers. |
| `make status` | Shows queue depth, in-flight messages and DLQ size, plus the deployed functions. |
| `make logs FN=ledger_worker` | Follows a function's logs. |
| `make invoke FN=bank_sim PAYLOAD='{"token":"tok_card_declined"}'` | Invokes a function directly. |
| `make schema` | Re-applies `contracts/schema.sql`. It is idempotent. |
| `make relay` | Invokes the outbox relay every 60 s by hand, in case you want to drive it yourself. |
| `make chaos-a` / `chaos-b` / `chaos-c` | Runs the failure scenarios A, B and C. |
| `docker logs -f t5-webhook-receiver` | Shows the webhooks the seller endpoint received. |
| `http://localhost:4566/_floci/ui` | Floci web console: queues, tables and functions. |

Database from the host: `psql postgresql://t5app:t5localpass@localhost:5432/payments`

## 4. Where things live

| Path | Content | Owner |
|---|---|---|
| `contracts/` | API, events, SQL schema, resource names. Frozen on Day 0; change them only through a contract PR. | All |
| `docker-compose.yml`, `setup.sh`, `teardown.sh`, `Makefile` | Local environment | P1 |
| `infrastructure/` | Terraform (`use_emulator` toggle) | P1 |
| `scripts/` | `package_lambdas.sh`, `apply_schema.sh`, `tf.sh`, `floci.py`, `webhook_receiver.py` | P1 |
| `src/payment_api`, `src/fraud_scoring`, `src/bank_sim`, `src/common` | Synchronous path | P2 |
| `src/outbox_relay`, `src/ledger_worker`, `src/webhook_worker` | Asynchronous path | P3 |
| `client/` | Demo, scenario tests, load test, API mock | P4 |
| `dashboard/` | Local web dashboard (`make dashboard`) | — |
| `chaos/` | `scenario_a.sh` (P2), `scenario_b.sh` (P1), `scenario_c.sh` (P3), `run_all.sh` (P4) | — |
| `tests/p1_infra` … `tests/p4_client` | One folder per owner | — |

## 5. Rules for function code (for P2 and P3)

- Each function lives in `src/<folder>/` and exposes `handler.handler(event, context)`.
- List the dependencies in `src/<folder>/requirements.txt`. They are installed in a `python:3.12-slim` container, so the binaries are Linux-compatible. Don't list `boto3`: the Lambda runtime already ships it.
- `src/common/` is copied into every zip as the `common` package (`from common import db`).
- Read **every** resource name from environment variables (`contracts/resources.md`). Terraform injects them from `infrastructure/functions.tf`. If you need a new variable, ask P1 to add it there.
- Use `AWS_ENDPOINT_URL` when it is defined: `boto3.client("sqs", endpoint_url=os.environ.get("AWS_ENDPOINT_URL"))`. In real AWS it is not set.
- Inside a Lambda, these hosts resolve on the Docker network `t5-net`: `postgres:5432`, `floci:4566` and `webhook-receiver:8080`.
- Print one JSON line per log event. Floci stores stdout in CloudWatch Logs, and `make logs` reads it from there.

## 6. Implementation decisions (P1)

| Decision | Why |
|---|---|
| PostgreSQL runs as a plain `postgres:16.4-alpine` container instead of Floci RDS. | Lambdas reach it by name on `t5-net`, and Scenario C can stop it with `docker stop t5-postgres`. In real AWS, `rds.tf` creates the RDS instance. |
| Floci image pinned to `2.5.0`. | Reproducibility: `latest` changes every two weeks. |
| API ID pinned to `t5api` (Floci `floci:override-id` tag). | The URL does not change between deployments, so the client and the scripts can hard-code it. |
| Deterministic Lambda zips (fixed timestamps, sorted entries). | Unchanged code produces the same hash, so `terraform apply` only redeploys functions that actually changed. |
| Terraform runs in Docker when it is not installed. | Nobody on the team needs to install Terraform. |
| One IAM role per function, least privilege. | Floci does not enforce IAM, but the policies are the real ones for AWS. In AWS Academy, `lab_role_arn` replaces them because the Learner Lab does not allow creating roles. |
| SQS visibility timeout 60 s, `maxReceiveCount` 5. | A message that keeps failing reaches the DLQ after about 5 minutes, which is the upper bound of Scenario C. |

## 7. Deploying to AWS Academy (Learner Lab)

AWS Academy Learner Lab access was not made available to the team during Delivery 4, so every result in the report comes from the Floci emulator. The Terraform keeps a real-AWS mode for when an account is available; it has been written for the Learner Lab constraints but has **not** been exercised against real AWS:

```bash
# 1. Copy the Learner Lab credentials (AWS Details → AWS CLI) into ~/.aws/credentials
# 2. Get the ARN of LabRole: IAM → Roles → LabRole
export USE_EMULATOR=false
export TF_VAR_lab_role_arn=arn:aws:iam::<account>:role/LabRole
export TF_VAR_db_password='<strong password>'
./setup.sh          # creates the RDS instance (~10 min), applies the schema with local psql, writes .env.generated
USE_EMULATOR=false ./teardown.sh
```

Differences from the emulator:
- RDS runs as `db.t3.micro`, publicly accessible so that Lambdas outside a VPC can reach it. That is acceptable for the prototype only.
- `AWS_ENDPOINT_URL` is not set.
- The webhook endpoint has to be a public URL, set with `TF_VAR_webhook_endpoint`.

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `permission denied` on `/var/run/docker.sock` | Add your user to the `docker` group (`sudo usermod -aG docker $USER`) and log in again. |
| Port 4566, 5432 or 8080 already in use | Stop the process that holds it, or change the host port in `docker-compose.yml` (for 5432, also change `DB_PORT` in `.env.generated`). |
| The first request takes ~20 s | That is the cold start: Floci pulls the Lambda image the first time. Later requests take milliseconds. |
| `terraform apply` fails after restarting Docker | Floci keeps everything in memory. `./setup.sh` detects a stale state and discards it; if it doesn't, run `./teardown.sh && ./setup.sh`. |
| A Lambda cannot reach `postgres` | Check that the Lambda container joined `t5-net`: `docker inspect <container> --format '{{json .NetworkSettings.Networks}}'`. |
| A Lambda returns `Runtime.ImportModuleError` | The module is missing from `requirements.txt`, or the file is not at `src/<fn>/handler.py`. |
