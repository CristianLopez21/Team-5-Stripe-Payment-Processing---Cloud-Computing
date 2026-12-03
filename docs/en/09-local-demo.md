# 9. Running the demo locally, step by step

This guide takes you from a machine with nothing running to the full prototype demo: bring
everything up with Docker, check that it works, show a payment end to end, run the tests and the
failure scenarios, and shut the environment down. All commands run from the `prototype/` folder
unless stated otherwise.

> Everything shown in the demo runs on the **Floci** emulator on a single machine. It shows the
> behavior of the architecture (idempotency, outbox, ledger, retries, recovery), not AWS latency
> or capacity.

![Prototype deployed on Floci](../../delivery_4/diagrams/prototype_slice.png)

---

## 9.1 Requirements

| Tool | Version | Used for |
|---|---|---|
| Docker Engine + Compose plugin | Docker ≥ 24, Compose v2 | Floci, PostgreSQL, the webhook receiver and the Lambdas (each one is a container). |
| Python | 3.10 or later | Scripts, client, tests and dashboard (standard library). |
| `bash`, `make`, `curl`, `zip` | any | `setup.sh`, shortcuts and manual tests. |
| Terraform | ≥ 1.6 (**optional**) | If it is not installed, the scripts use the `hashicorp/terraform:1.9.8` image. |
| Browser | any modern one | Dashboard and Floci console. |

Quick checks:

```bash
docker version --format '{{.Server.Version}}'   # must respond without sudo
docker compose version
python3 --version
```

If `docker` asks for `sudo`: `sudo usermod -aG docker $USER` and log in again.

Ports that must be free: **4566** (Floci), **5432** (PostgreSQL), **8080** (webhook receiver)
and **8090** (dashboard). To see whether something is using them:

```bash
ss -ltnp | grep -E ':(4566|5432|8080|8090) '
```

The first run downloads the Floci, PostgreSQL, Python and Lambda base images (about 2 GB in
total): do it on a good connection and before the day of the presentation.

---

## 9.2 Bringing everything up

```bash
git clone https://github.com/CristianLopez21/Team-5-Stripe-Payment-Processing---Cloud-Computing.git
cd Team-5-Stripe-Payment-Processing---Cloud-Computing/prototype
./setup.sh
```

`setup.sh` takes 2-3 minutes the first time and ~1 minute afterwards. In order, it:

![What setup.sh does](../../delivery_4/diagrams/setup_pipeline.png)

1. Checks the dependencies (`docker`, `python3`, `zip`, `curl`; Terraform or Docker to run it).
2. `docker compose up -d`: starts three containers on the `t5-net` network:
   - `t5-floci`: the AWS emulator at `localhost:4566`.
   - `t5-postgres`: PostgreSQL 16 (user `t5app`, database `payments`).
   - `t5-webhook-receiver`: the seller endpoint at `localhost:8080`.
3. Applies `contracts/schema.sql` (payments, outbox and ledger tables, and the double-entry trigger).
4. Packages each `src/<function>/` into `build/<function>.zip`.
5. `terraform apply`: creates the 42 resources (API Gateway `t5api`, 6 Lambdas, 4 SQS queues, 2
   DynamoDB tables, the EventBridge rule, IAM roles and event source mappings).
6. Writes `.env.generated` with the API URL and the connection details.
7. Runs a smoke test: a `GET` for a payment that does not exist, which **must** respond 404.

A successful run ends like this:

```
✓ API responded HTTP 404: {"error":{"code":"not_found",...}}
Done. API: http://localhost:4566/restapis/t5api/dev/_user_request_
```

To see the containers:

```bash
docker ps --format 'table {{.Names}}\t{{.Status}}'
```

`t5-floci` and `t5-postgres` must show as `healthy` and `t5-webhook-receiver` as `Up`.
Once payments arrive, `floci-aws-t5-…` containers also appear: those are the Lambdas.

---

## 9.3 Checking that everything works

```bash
make test-infra      # 26 checks of the resources against contracts/resources.md
make status          # queue depth, in-flight messages, DLQ and deployed functions
```

`make test-infra` must end with `✓ all contract infrastructure is deployed`.

Load the environment variables into the terminal (needed in every new terminal):

```bash
set -a; source .env.generated; set +a
echo "$API_BASE_URL"     # http://localhost:4566/restapis/t5api/dev/_user_request_
```

---

## 9.4 Warming up the Lambdas before presenting

The first invocation of each Lambda takes ~20 s because Floci creates its container (cold
start). To keep that from happening live, run this once beforehand:

```bash
make demo                     # one payment end to end: warms payment-api, fraud, bank, ledger and webhook
python3 client/scenarios.py   # the 8 contract cases: warms the rest
```

After this, requests respond in ~150-250 ms.

---

## 9.5 Opening the dashboard and the console

In a separate terminal (it keeps running):

```bash
make dashboard               # http://127.0.0.1:8090
```

Open in the browser:

- <http://127.0.0.1:8090>: the prototype dashboard (in English, like the whole interface).
- <http://localhost:4566/_floci/ui>: the Floci console with queues, tables and functions.

![Dashboard, Overview tab](../img/01-overview.png)

In the top bar, the four indicators (**Floci :4566**, **PostgreSQL**, **API Gateway**,
**Webhook :8080**) must be green. If any of them is red, see section 9.12.

For the presentation, keep two tabs: one pinned on **Overview** (the counters refresh every
3 s) and another one to work in.

---

## 9.6 Demo script (8-10 minutes)

| Min | What to do | Where | What to say |
|---|---|---|---|
| 0-1 | Show the live architecture | **Overview** → *Live architecture* | "This is the full UC-01: API Gateway, 6 Lambdas, 2 queues with DLQ, 2 DynamoDB tables and PostgreSQL, created by Terraform on Floci." |
| 1-3 | Create an approved payment and open its trace | **Create payment** → *Send payment* → *View full trace →* | "The payment and its event are saved in the same transaction. In less than a second it is in the ledger with a debit and a credit, and the seller received a signed webhook." |
| 3-4 | Repeat the same payment | **Create payment** → *Resend same (replay)* | "Retrying never charges twice: same response and `Idempotent-Replayed: true`." |
| 4 | Same key with a different amount | Change *Amount* and reuse the same key | "Reusing the key for something else responds 409." |
| 4-5 | Run the contract cases | **Cases** → *Run all* | "Every contract rule against the real API: declines, fraud, bank timeout, validation. 14 out of 14." |
| 5-6 | Show the ledger | **Ledger** | "Σ debits = Σ credits; a database trigger rejects any unbalanced entry." |
| 6-8 | Scenario A live | **Run** → *Scenario A · instance failure* → *Run*; watch **Overview** in the other tab | "We kill the instance with payments in flight: every response is 201, 0 duplicates." |
| 8-9 | Scenario C from the evidence | **Evidence** → `chaos-c/…/queue_depth.csv` | "3 minutes without a database: the API responds 503 instead of losing payments; when it comes back, the queue rises and drains by itself. 825 payments, 825 entries." |
| 9-10 | Wrap up | **Overview** | "The invariants are still at zero: no payment posted twice, no event lost, DLQs empty." |

Suggested opening line:

> "This runs locally on Floci, not on AWS. I am going to create a payment, follow it to the ledger
> and the webhook, and then break an instance in the middle of the load."

### Details of each step in the dashboard

**Create a payment.** In **Create payment**, the *Preset case* selector fills the form with each
case (approved, declined, review, block, bank timeout, bank error, invalid). The
*Idempotency-Key* is generated automatically; *New* creates another one. *Send payment* shows the
response, the headers and the equivalent `curl` in *curl equivalent*.

**Follow a payment.** *View full trace →* (or **Payments & traces** and click a payment) shows, in
order: the row in `payments`, the row in `outbox` with its `sent_at`, the journal and its lines in
the ledger, the record in `t5-webhook-deliveries` and the log lines of each Lambda with the same
`trace_id`.

**Test tokens** (for the form or `curl`):

| Token / amount | Expected result |
|---|---|
| `tok_visa_approved` | 201 `authorized` |
| `tok_card_declined` | 402 `failed`, `card_declined` |
| `tok_bank_error` | 402 `failed`, `bank_error` |
| `tok_bank_timeout` | 201 `pending` |
| `tok_review` or amount ≥ 500 000 | 201 `requires_review` |
| amount ≥ 1 000 000 | 402 `failed`, `fraud_blocked` |
| no `Idempotency-Key` or invalid body | 400 |

---

## 9.7 The same demo from the terminal

If the dashboard is not available, everything can be shown with commands (with
`.env.generated` loaded, section 9.3).

**A payment with `curl`:**

```bash
KEY=$(uuidgen)
curl -s -X POST "$API_BASE_URL/v1/payments" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $KEY" \
  -d '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}'
```

**The same payment again** (same `KEY`): same response and the replay header:

```bash
curl -s -i -X POST "$API_BASE_URL/v1/payments" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $KEY" \
  -d '{"seller_id":"sel_123","amount_minor":2500,"currency":"USD","payment_method":{"token":"tok_visa_approved"}}' \
  | grep -i -E 'HTTP/|idempotent-replayed'
```

**Query the payment** (replace `pay_…` with the `id` from the response):

```bash
curl -s "$API_BASE_URL/v1/payments/pay_..."
```

**Follow it end to end with the client:**

```bash
make demo
```

`client/demo.py` creates an approved payment and shows, with the same `payment_id` and
`event_id`: the API response, the outbox row with `sent_at`, the journal with its two balanced
lines, the DynamoDB delivery with status `delivered` and the line in the receiver log.

**Look at the data directly:**

```bash
# PostgreSQL (without installing psql on the host)
docker exec -it t5-postgres psql -U t5app -d payments \
  -c "select id, status, amount_minor from payments order by created_at desc limit 5;"
docker exec -it t5-postgres psql -U t5app -d payments \
  -c "select account, sum(amount_minor) filter (where direction='D') debits,
             sum(amount_minor) filter (where direction='C') credits
      from ledger_entries group by account;"

# Webhooks received by the seller
docker logs --tail 5 t5-webhook-receiver

# Queues and DLQ
make status

# Logs of one Lambda
make logs FN=ledger_worker
```

---

## 9.8 Running the tests

All from `prototype/`:

| Test | Command | Expected result |
|---|---|---|
| Infrastructure | `make test-infra` | 26 ✓ |
| Synchronous path (P2) | `python3 -m unittest discover -s tests/p2_sync -v` | 18 tests OK (6 skipped without integration) |
| P2 against the real API | `P2_INTEGRATION=1 python3 -m unittest discover -s tests/p2_sync -v` | 18 OK |
| Asynchronous path (P3) | `python3 -m unittest discover -s tests/p3_async -v` | 15 OK |
| Client (P4) | `client/.venv/bin/python -m unittest discover -s tests/p4_client -t . -v` | 7 OK |
| Contract cases | `python3 client/scenarios.py` | 8 `PASS` |
| Cases from the browser | Dashboard → **Cases** → *Run all* | 14 out of 14 |

The P2 and P3 tests print JSON log lines while they run (including simulated warnings such as
`queue unavailable`); what counts is the final `OK`.

The load client and the P4 tests need `httpx`, in their own virtual environment (only once):

```bash
python3 -m venv client/.venv
client/.venv/bin/pip install -r client/requirements.txt
```

All tests can also be launched from the dashboard, in **Run** (*Check
infrastructure*, *P2 unit tests*, *P3 unit tests*, *P4 client tests*); the output appears in the
console of that tab.

---

## 9.9 Load test

```bash
client/.venv/bin/python client/loadtest.py --rps 5 --duration 30 --concurrency 16 --retry \
    --output /tmp/loadtest-5rps.csv
```

It prints completed requests, error rate, throughput and p50/p95/p99. With warm Lambdas and up to
10 req/s, every response is 201 and p95 stays below ~400 ms. Above 20 req/s the machine
saturates (each Lambda is a container): do **not** go above 10 req/s during a presentation.

From the dashboard: **Run** → *Load test* (choose req/s and duration; the chart appears at the end).

---

## 9.10 Failure scenarios

| Scenario | Command | Duration | What it does | What you should see |
|---|---|---|---|---|
| A · instance | `make chaos-a` | ~45 s | Load at 4 req/s and kills the warm `payment-api` container at 10 s. | Every response 201, 0 duplicate keys. |
| B · zone (simulated) | `make chaos-b` | ~1.5 min | Kills the warm Lambdas and stops PostgreSQL for ~30 s while a probe queries the API. | 503 or timeouts during the failure; valid responses again ~35 s later. |
| C · database | `make chaos-c` | ~5-6 min | Stops PostgreSQL for 180 s under a 3 req/s load. | 503 with `Retry-After` during the outage; the queue rises and drains when it comes back; as many journals as authorized payments, DLQ at 0. |

Each run leaves its evidence in `delivery_4/evidence/chaos-a|b|c/<date>/` (`summary.txt`,
CSV and `events.log`). Parameters can be changed with variables, for example
`DOWN_S=60 make chaos-c` for a shorter outage.

Recommendations for the presentation:

- **Scenario A** is short and safe: it can be run live.
- Scenarios **B** and **C** stop the database and take longer: show them from the evidence
  already recorded (**Evidence** in the dashboard), or start C at the beginning and come back to
  it at the end.
- After B or C, wait until `make status` shows the queues at 0 before continuing.

If anything is left in a DLQ, it can be redriven:

```bash
python3 chaos/redrive_dlq.py payment_events     # or notifications
# in the dashboard: Queues & webhooks → Redrive DLQ payment-events / notifications
```

---

## 9.11 Shutting the environment down

```bash
# stop the dashboard: Ctrl+C in its terminal
./teardown.sh       # destroys the resources, stops the containers and deletes the local state
```

To start again from scratch: `./teardown.sh && ./setup.sh`.

---

## 9.12 Common problems

| Symptom | Cause and fix |
|---|---|
| `permission denied` on `/var/run/docker.sock` | The user is not in the `docker` group: `sudo usermod -aG docker $USER` and log in again. |
| `port is already allocated` (4566, 5432 or 8080) | Another process or container is using the port (`ss -ltnp`). Stop it, or change the port in `docker-compose.yml` (for 5432, also `DB_PORT` in `.env.generated`). |
| The first request takes ~20 s or times out | Lambda cold start. Retry; for the demo, warm up beforehand (section 9.4). |
| `make demo` says `API_BASE_URL` does not exist | `.env.generated` is missing: run `./setup.sh`. |
| `terraform apply` fails after restarting Docker | Floci keeps everything in memory and the state is stale: `./teardown.sh && ./setup.sh`. |
| A dashboard indicator is red | Check `docker ps`; if a container is missing, `docker compose up -d` and then `make deploy`. |
| A queue does not drain or there are messages in the DLQ | `make status`; wait for the relay (every 1 min) or `make relay`; if they stay in the DLQ, `python3 chaos/redrive_dlq.py payment_events` (or `notifications`). |
| `ModuleNotFoundError: httpx` | Use `client/.venv/bin/python` (section 9.8). |
| The dashboard does not open on 8090 | Another process is using the port: `DASHBOARD_PORT=8091 make dashboard`. |

---

## 9.13 Pre-presentation checklist

- [ ] `./teardown.sh && ./setup.sh` finished with the smoke test at 404.
- [ ] `make test-infra` green.
- [ ] `make demo` and `python3 client/scenarios.py` have already run (warm Lambdas).
- [ ] `make dashboard` open, the four indicators green, one tab on **Overview**.
- [ ] Floci console open at <http://localhost:4566/_floci/ui>.
- [ ] A terminal in `prototype/` with `.env.generated` loaded.
- [ ] The presentation (`presentation/index.html`) open; slide 8 is the demo slide.
- [ ] No credentials or personal data on screen.
