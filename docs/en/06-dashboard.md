# 6. Dashboard

A local web interface to **see the whole prototype visually**: the architecture with live
counters, creating payments, running the contract cases, following a payment through every
component, checking the ledger and the queues, launching the failure scenarios and the load
tests, and charting the evidence.

- Code: [`prototype/dashboard/`](../../prototype/dashboard/) — `server.py` (server) and `static/`
  (HTML, CSS and JavaScript).
- **No dependencies**: only the Python standard library and browser JavaScript; no
  `npm install`, no CDN and no build step. It works offline.

## 6.1 Starting it

```bash
cd prototype
./setup.sh            # if the environment is not up
make dashboard        # → T5 dashboard on http://127.0.0.1:8090
```

Open `http://127.0.0.1:8090`. For another port: `DASHBOARD_PORT=9000 make dashboard`. Stop it with
`Ctrl+C` (if a job is running, it is stopped too).

> The server only listens on `127.0.0.1` and only runs the fixed list of jobs in section 6.10; it
> does not accept arbitrary commands. Evidence files are opened read-only and only inside
> `delivery_4/evidence/` and `prototype/build/dashboard/`.

## 6.2 How it works inside

```mermaid
flowchart LR
    NAV["Browser<br/>static/index.html · app.js · charts.js"] -->|"fetch /api/*"| SRV["dashboard/server.py<br/>127.0.0.1:8090"]
    SRV -->|"POST/GET /v1/payments"| APIGW["API Gateway (Floci)"]
    SRV -->|"SQS · DynamoDB · CloudWatch Logs · Lambda Invoke"| FLOCI["Floci :4566"]
    SRV -->|"docker exec t5-postgres psql"| PG[("PostgreSQL")]
    SRV -->|"subprocess (fixed list)"| JOBS["demo · scenarios · tests<br/>chaos A/B/C · loadtest · relay · redrive"]
    SRV -->|"read-only"| EV["delivery_4/evidence/<br/>prototype/build/dashboard/"]
```

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Status of Floci, PostgreSQL, the API and the webhook receiver. |
| `GET /api/overview` | Payments by status, outbox, journals, invariants, queues, webhooks and functions. |
| `POST /api/payments` | Proxy to `POST /v1/payments` (with or without `Idempotency-Key`). |
| `GET /api/payments` · `/api/payments/<id>` · `/api/payments/<id>/trace` | List, lookup and full trace of a payment. |
| `GET /api/ledger` · `/api/queues` · `/api/webhooks` · `/api/logs` | Ledger, queues, deliveries and logs. |
| `POST /api/invoke` | Invokes one of the 6 Lambdas. |
| `POST /api/jobs` · `GET /api/jobs/current` · `POST /api/jobs/stop` | Launches, follows and stops jobs. |
| `GET /api/evidence` · `/api/evidence/file` · `/api/evidence/raw` | Lists and reads the evidence. |

## 6.3 Top bar

Four pills: **Floci :4566**, **PostgreSQL**, **API Gateway** and **Webhook :8080**. Green = it
answers; red = it does not answer (usually `./setup.sh` has not been run). They are checked every
15 s. The **◐ Theme** button toggles light/dark (by default it follows the operating system).

## 6.4 Overview

![Overview](../img/01-overview.png)

- **Cards:** *Payments* (and how many are authorized), *Unsent outbox*, *Ledger journals* (with
  and without entries), *Webhooks delivered* (plus retrying and failed), *Messages in queues* and
  *Messages in DLQs*.
- **Live architecture:** the prototype diagram with real counters on the queues, the DLQs,
  PostgreSQL and DynamoDB. Solid line = *synchronous* call; dashed = *asynchronous*. A red border
  (*needs attention*) marks something that requires attention (messages in a DLQ or an unbalanced
  ledger). **Clicking a component** opens its tab.
- **Payments by status:** one bar per status, each with its label and icon.
- **Invariants:** *Payments posted twice*, ledger difference (*Ledger balanced*), payments stuck
  in `processing` for more than 1 min, *Unsent outbox* and *Messages in the DLQs*. A ✓ means
  everything is fine.

It refreshes every 3 s: ideal to leave open while a failure scenario is running.

## 6.5 Create payment

![Create payment](../img/02-create-payment.png)

1. Pick a case in **Preset case** (*Approved*, *Card declined*, *Bank error*, *Bank timeout*,
   *Manual review (token)*, *Review by amount*, *Fraud block*, *Invalid request*). The expected
   response (*Expected*) appears below.
2. Adjust *Seller*, *Currency*, *Amount* or *Card token* if you want.
3. The **Idempotency-Key** is generated automatically; *New* creates another one. The *Send
   without Idempotency-Key* checkbox tests the 400.
4. **Send payment.** On the right: HTTP code, status, `Idempotent-Replayed`, fraud decision
   (flagged if the fallback policy was used), `trace_id`, JSON body and headers.
5. **Resend same (replay)** sends the same request with the same key: it must return the same
   response with `Idempotent-Replayed: true`. Change the amount and resend to see the 409.
6. *curl equivalent* shows the command to reproduce it in the terminal.
7. **View full trace →** opens the payment in the *Payments & traces* tab.

*Session history* lists every request; ↺ marks the replays.

## 6.6 Cases

![Cases](../img/03-cases.png)

**Run all** runs 14 cases against the real API, in order, and compares each response with the
contract:

| # | Case (name in the UI) | What it checks | Expected |
|---|---|---|---|
| 1 | Approved payment | Approved payment | 201 · `authorized` |
| 2 | Retry with the same key (replay) | Retry with the same key | 201 · `Idempotent-Replayed: true` · same `payment_id` |
| 3 | Same key, different body | Same key, different body | 409 · `idempotency_conflict` |
| 4 | Card declined | Card declined | 402 · `card_declined` |
| 5 | Bank error | Bank error | 402 · `bank_error` |
| 6 | Bank timeout | Bank timeout | 201 · `pending` |
| 7 | Review by token | Review by token | 201 · `requires_review` |
| 8 | Review by amount (500,000) | Review by amount | 201 · `requires_review` |
| 9 | Fraud block (1,000,000) | Fraud block | 402 · `fraud_blocked` |
| 10 | Invalid body (no token) | Invalid body | 400 · `invalid_request` |
| 11 | No Idempotency-Key | No Idempotency-Key | 400 · `invalid_request` |
| 12 | Get the approved payment | Get the approved payment | 200 · same status |
| 13 | Get a missing payment | Get a payment that does not exist | 404 · `not_found` |
| 14 | Async path of the approved payment | Asynchronous path of the approved payment | outbox published · 1 journal with entries · webhook `delivered` |

Case 14 polls the trace every 2 s for up to 90 s. At the end, "N of 14 cases pass" appears and
each row shows *PASS* or *FAIL*. Each `payment_id` is a link to its trace.

## 6.7 Payments & traces

![Payment trace](../img/04-trace.png)

On the left, the latest 200 payments (filterable by status), with how many events were published
and how many journals they have. When you click one, or paste a `payment_id` and press *Search*,
the right side shows the **trace** (*Payment trace*) in five steps:

1. **Synchronous API:** `payment_id`, `trace_id`, fraud decision and score, bank reference, time
   between creation and update.
2. **Outbox:** the event, whether it was already published to SQS and how long after the commit
   (or "*pending*: the outbox relay will publish it").
3. **Ledger:** the journal, when it was recorded and its debit/credit entries (non-authorized
   events leave an audit journal without entries).
4. **Webhook:** delivery status (`delivered`, `retrying`, `failed`), attempts, last HTTP code,
   endpoint and `t=…,v1=…` signature.
5. **Logs:** every line from the 6 Lambdas that mentions the `payment_id` or the `trace_id`, in
   order.

Each step has a green circle when it is complete and an amber one when something is missing.
*Reload* queries again (useful while the event travels through the queues).

## 6.8 Ledger

![Ledger](../img/05-ledger.png)

The *Σ debits*, *Σ credits* and *Difference* cards (it must be 0.00 with *✓ balanced*); the
balance per account (*Balances by account*: `buyer_funds_receivable`, `seller_payable:<seller>`)
and the latest 30 journals with their entries (*Latest journals*).

## 6.9 Queues & webhooks

![Queues & webhooks](../img/06-queues.png)

- One card per queue: visible, *in flight*, *delayed*, and a **mini chart** of the depth over the
  last ~5 min (refreshed every 2 s while the tab is open). DLQs are marked in red if they hold
  messages.
- **Actions:** *Invoke outbox relay*, *Redrive DLQ payment-events*, *Redrive DLQ notifications*
  and *Status (floci.py status)*. The output appears in the *Run* tab.
- **Webhook deliveries:** the 100 most recent from `t5-webhook-deliveries`.

## 6.10 Run

![Run](../img/07-run-load-test.png)

Launches jobs from the allowed list; only one at a time. The **console** (*Console*) shows the
exact command (with its variables) and the live output; *Stop* sends SIGTERM to the process group.

| Job (card in the UI) | Equivalent command | Approx. duration |
|---|---|---|
| End-to-end demo | `python3 client/demo.py` | 5-10 s |
| Functional scenarios (CLI) | `python3 client/scenarios.py` | ~10 s |
| Check infrastructure | `python3 tests/p1_infra/check_resources.py` | ~5 s |
| P2 unit tests / P3 unit tests / P4 client tests | `python3 -m unittest discover -s tests/<folder> -v` | seconds |
| Scenario A · instance failure | `PRE_S=10 POST_S=30 RATE=4 bash chaos/scenario_a.sh` | ~45 s |
| Scenario B · AZ failure | `DOWN_S=30 PRE_S=10 POST_S=40 RATE=2 bash chaos/scenario_b.sh` | ~1.5 min |
| Scenario C · database outage | `DOWN_S=180 PRE_S=15 POST_S=90 RATE=3 bash chaos/scenario_c.sh` | ~5-6 min |
| Load test | `client/.venv/bin/python client/loadtest.py --rps … --duration … --concurrency … --retry` | as long as you choose |

The parameters on each card are limited to safe ranges (for example, `DOWN_S` for C between 30
and 300 s). Scenarios A, B and C write their evidence to `delivery_4/evidence/chaos-*/<date>/`,
just like `make chaos-*`; the *view evidence* link opens that folder in the *Evidence* tab. The
load test saves the CSV in `prototype/build/dashboard/` (ignored by git) and, when it finishes,
charts it below the console with p50/p95/p99, success rate and throughput.

> The failure scenarios really stop containers (`docker kill`, `docker stop`). While they run, the
> rest of the dashboard will show errors: that is expected. Open **Overview** in another browser
> tab to watch the queues grow and drain.

## 6.11 Evidence

![Scenario C evidence](../img/08-evidence-c-queues.png)

On the left, every file in `delivery_4/evidence/` and from the load tests launched from the
dashboard, grouped by folder and with a text filter (*Files*). On the right, the viewer
(*Viewer*):

- **Request CSVs** (`requests.csv` from A and C, `probe.csv` from B, `loadtest-*.csv`): statistics
  (requests, success %, p50/p95/p99, maximum, throughput, codes) and a scatter plot of latency (or
  attempts per request) over time, colored by result: green 2xx, amber 4xx, red 5xx or no
  response. In the B probe a **404 counts as a valid response**.
- **`queue_depth.csv` from C:** the four queues over time.
- The **gray band** marks the failure window, read from the `events.log` of the same run; its
  label is *database down* (C), *AZ down* (B) or *container terminated* (A).
- Hover over the points or lines to see the details. *Table (first 300 rows)* shows the raw rows.
- `.txt`, `.log` and `.md` files are shown as text; `.png` files, as images.

![Scenario B evidence](../img/09-evidence-b-probe.png)

## 6.12 Logs

![Logs](../img/11-logs.png)

Pick the function, the period (10 min to 24 h) and an optional text (for example a `trace_id`).
Each JSON line is shown compactly: time, level, function, message and the remaining fields.
*Load* fetches the lines and the **Follow** checkbox reloads every 3 s.

## 6.13 Dark theme (*Theme*)

![Dark theme](../img/12-dark-theme.png)

## 6.14 Common problems

| Symptom | Cause and fix |
|---|---|
| "dashboard offline" | `make dashboard` is not running. |
| Red pills and errors in *Overview* | The environment is down: `./setup.sh`. |
| `Address already in use` | Port 8090 is taken: `DASHBOARD_PORT=9000 make dashboard`. |
| "a job is already running" | Only one job runs at a time; wait or press *Stop*. |
| The load test fails with `No module named httpx` | Create `client/.venv` ([Installation §3.4](03-installation.md#34-test-client-and-unit-tests)). |
| The first request takes ~20 s | Lambda cold start; the following ones take milliseconds. |
| The trace shows no logs | Logs appear a few seconds later; press *Reload*. |

Next: [Demo and defense guide](07-demo-and-defense-guide.md).
