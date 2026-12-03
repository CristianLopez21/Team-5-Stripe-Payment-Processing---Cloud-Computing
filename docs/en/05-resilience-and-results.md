# 5. Resilience and results

> Every **[measured]** figure comes from the prototype running on Floci on a single machine. They
> validate **behavior** (nothing is lost or duplicated, the system recovers on its own), not AWS
> capacity or latency. Production figures come from the D3 design and the AWS documentation.

## 5.1 What must always be preserved

All three scenarios check the same financial invariants:

| Invariant | How it is measured |
|---|---|
| No duplicate payment | Unique `idempotency_key` in `payments`; the client retries with the same key. |
| No payment stuck in `processing` | Count of `processing` at the end of the run. |
| One journal per authorized payment, no duplicates | `ledger_journals` against `authorized` payments; unique `event_id`. |
| Nothing committed is lost (RPO = 0) | Outbox with no pending rows and empty DLQs at the end. |
| Balanced ledger | Σ debits − Σ credits = 0. |

The dashboard shows them live in the **Overview** tab, **Invariants** card.

## 5.2 Scenario A · A service instance fails

**What it simulates.** A Fargate task (in the prototype, the warm Lambda container of
`payment-api`) dies with requests in flight.

**How to run it.**

```bash
make chaos-a                               # PRE_S=10 POST_S=30 RATE=4 by default
PRE_S=10 POST_S=30 RATE=4 chaos/scenario_a.sh
```

Or dashboard → **Run** tab → *Scenario A · instance failure*. The script generates load with
`tok_bank_timeout` (each payment takes ~3 s, so there are always payments in flight), kills the
container with `docker kill`, the client retries with the same key, and at the end it counts
duplicate keys and payments in `processing`. Output in `delivery_4/evidence/chaos-a/<date>/`
(`requests.csv`, `events.log`, `summary.txt`).

**Result [measured], run 2 (`chaos-a/20261201-171031`).**

| Metric | Value |
|---|---|
| Requests | 16, all ended in 201 |
| Final failures | 0 |
| Retried requests | 1 (the worst one needed 3 attempts and 20.7 s: it waited for the 20 s lease to expire) |
| First healthy response after killing the container | 4.30 s |
| p95 after the failure | 3,185 ms (includes a cold start) |
| Duplicate keys / payments in `processing` | 0 / 0 |

![Scenario A](../img/10-evidence-a.png)

**What it taught us.** The first version had no lease on the key: if the instance died, the key
stayed `in_progress` forever and the client received 409 indefinitely. The 20 s lease and the
reconciliation with PostgreSQL were added (see [Architecture §2.7](02-architecture.md#27-idempotency-states-of-a-key)).

**In production (D3).** With 21 orchestrator tasks at peak, losing one leaves 95 % of the
capacity (1.6× what is needed). The ALB stops routing after 2 failed health checks (≈20 s) and
ECS replaces the task in ~1 min. Only in-flight requests are affected, and the client retries
them.

## 5.3 Scenario B · An availability zone goes down

**What it simulates.** Everything that lives in "AZ-a" is lost: the warm Lambdas (`docker kill`)
and the PostgreSQL writer (`docker stop` for `DOWN_S` seconds, which represent the promotion of
the replica in another AZ). SQS and DynamoDB are regional and stay alive: the script checks this.

**How to run it.**

```bash
make chaos-b                                # DOWN_S=30 PRE_S=10 POST_S=40 RATE=2
AZ_INCLUDES_DB=false chaos/scenario_b.sh    # variant: only compute fails, the writer is in another AZ
```

A probe calls `GET /v1/payments/pay_chaos_probe` twice per second; a **404 is the healthy
response** (the payment does not exist, but the service answered). Output in
`delivery_4/evidence/chaos-b/`.

**Result [measured] (`chaos-b/20261202-171423`).**

| Metric | Value |
|---|---|
| Probes | 169 (404 = 101, 503 = 53, no response = 15) |
| Window with the database down | 34.8 s |
| Probes during the failure | 65, all failed |
| First valid response after the failure | 36.0 s (new Lambda instance with a cold start) |
| p95 after recovery | 56 ms, 0 failures |
| Error budget consumed | **134 %** of the monthly budget at 99.999 % · **13.4 %** at 99.99 % |

![Scenario B](../img/09-evidence-b-probe.png)

**Limitation.** Locally there is no ALB, ARC or Aurora: the scenario models the *consequence* of
losing the AZ, not the mechanism. The baseline p95 (9,495 ms) is contaminated by three probes
that started after the failure, so it is not reported as a healthy baseline.

**In production (D3 + D4).** With N−1, the two remaining AZs carry 100 % of the peak. Writes fail
while Aurora promotes the replica (target < 30 s) and while ARC zonal shift drains the zone. D4
adds the zonal shift runbook and game days with AWS FIS to rehearse it.

## 5.4 Scenario C · Database down for 2-5 minutes

**What it simulates.** The database primary is unavailable (failover, maintenance or network
partition) for `DOWN_S` seconds.

**How to run it.**

```bash
make chaos-c                                # DOWN_S=180 PRE_S=15 POST_S=90 RATE=3 TICK_S=10
```

While the database is down, the script keeps creating payments, measures the queue depth every
10 s and invokes the relay every 15 s. After recovery it checks that the queues drain, that there
are no duplicate journals and that there is exactly one journal per authorized payment.

**Result [measured] (`chaos-c/20261202-171846`).**

| Metric | Value |
|---|---|
| Database down | 199.2 s (includes the container restart) |
| Requests | 885 → 201 = 837 · 503 = 47 · 409 = 1 |
| Retried successfully (> 1 attempt) | 61 |
| Authorized payments / journals | 825 / 825 |
| Duplicate journals | 0 |
| Unsent outbox rows at the end | 0 |
| DLQs at the end | 0 and 0 |
| Peak messages in `t5-payment-events` | 297 (drained in ~100 s) |
| Error budget consumed | **768.5 %** at 99.999 % · **76.9 %** at 99.99 % |
| Script verdict | `INVARIANTS: PASS` |

![Scenario C: queue depth](../img/08-evidence-c-queues.png)

**How to read the chart.** During the outage (gray *database down* band) the API answers **503
with `Retry-After`** instead of accepting payments it cannot store: nothing committed is lost.
Events that were already committed wait in SQS. When the database comes back, clients retry, the
queue rises to 297 and drains in ~100 s without touching the DLQs (a 60 s visibility × 5 receives
gives ~5 min of margin, the ceiling of the scenario).

**In production.** RDS Proxy keeps connections open during the Aurora failover (< 30 s target),
which is exactly where the prototype lost time: reconnecting after the database came back.

## 5.5 Load tests

```bash
client/.venv/bin/python client/loadtest.py --rps 10 --duration 30 --concurrency 16 --retry --output /tmp/c.csv
```

Or dashboard → **Run** tab → *Load test* (the CSV is written to `prototype/build/dashboard/` and
charted automatically).

**Results [measured], with a warm environment:**

| Load | Requests | Errors | p50 | p95 | p99 |
|---|---|---|---|---|---|
| 2 req/s | 20 | 0 % | 194 ms | 404 ms | 488 ms |
| 5 req/s | 50 | 0 % | 189 ms | 318 ms | 368 ms |
| 10 req/s | 100 | 0 % | 180 ms | 218 ms | 231 ms |
| 20 req/s | 3 runs | — | — | 9.9–12.1 s | — |
| 40 req/s | 2 runs | 41 % and 98 % | — | — | — |

![Load test from the dashboard](../img/07-run-load-test.png)

**Interpretation.** Up to 10 req/s latency stays at ~200 ms. At 20-40 req/s a single machine runs
Floci, every Lambda container and PostgreSQL at the same time and saturates; at 40 req/s the local
services stopped and the 80 req/s step was not run. This marks the limit of the host, **not** of
the design: production sizing remains the D3 sizing (87-834 tasks in the cell, ~16,000 at 20×).

## 5.6 Quantitative table (us-east-1 cell)

| Scenario | Requests | Instances | Estimated p95 | Impact |
|---|---|---|---|---|
| Normal load | 12.50 M/h (3,472 req/s) | Orchestrator 6 · cell 87 | 230-290 ms | None; capacity 2.3× the average. |
| Peak (Black Friday) | 59.17 M/h (16,437 req/s) | Orchestrator 21 · cell up to 834 | < 500 ms | None; 150 % of the peak, survives losing an AZ. |
| 20× growth | 1,183.5 M/h at peak | Orchestrator 381 · cell ≈ 16,000 | < 500 ms required | The limits move to Aurora (≈ 50 DS-02 clusters) and Fargate quotas. |
| A · an instance fails | peak | 20 of 21 (95 %) | unchanged after failover | Only in-flight requests; [M] 0 failures, 0 duplicates. |
| B · an AZ fails | peak | 14 of 21 (2/3 = 100 % of the peak) | < 500 ms after failover | Writes fail during the promotion; [M] 34.8 s without the database. |
| C · database down 2-5 min | peak | same compute; 0 % writes | rejection in ≤ 2 s | 503 + `Retry-After`, RPO = 0; [M] 825/825 journals. |

Source: section 7 of the final report.

## 5.7 SLA error budget

30-day month = 2,592,000 s.

| Target | Monthly budget | Annual budget |
|---|---|---|
| **99.999 %** (primary, WL-05) | 25.92 s | 5.26 min |
| **99.99 %** (sensitivity, NFR-06) | 259.2 s (4.32 min) | 52.56 min |

```mermaid
xychart-beta
    title "Monthly error budget consumed per event (%)"
    x-axis ["B at 99.999 %", "B at 99.99 %", "C at 99.999 %", "C at 99.99 %"]
    y-axis "% of the budget" 0 --> 800
    bar [134.3, 13.4, 768.5, 76.9]
```

**Conclusion.** Instance failures (A) are absorbed without spending a noticeable budget. A single
AZ or database outage (B or C) **exceeds** the 99.999 % monthly budget on its own, but fits within
the 99.99 % one. That is why the design meets 99.999 % only if those events are rare, and meets
99.99 % with margin.

## 5.8 Costs

| Item | Initial (USD/month) | 20× (USD/month) |
|---|---:|---:|
| D3 cost (AWS Pricing Calculator) | 418,921.92 | 6,595,033.10 |
| + game days with AWS FIS (new in D4) | 18.00 | 18.00 |
| + ARC zonal shift, client retries, webhook backoff | 0.00 | 0.00 |
| **Final cost** | **418,939.92** | **6,595,051.10** |

How much of that total buys resilience:

| Resource | Initial | 20× | Is it justified? |
|---|---:|---:|---|
| Aurora Multi-AZ (2 replicas per cluster) | 176,249.74 | 2,604,904.26 | Yes, mandatory: without a replica a failover takes < 10 min (600 s = 23× the 99.999 % budget); it is also the only thing that gives RPO = 0. The 2nd replica (88,124.87 at 1×) is the first thing to cut if only 99.99 % is adopted. |
| RDS Proxy | 22,075.20 | 326,266.20 | Yes: it shortens reconnection after the failover (what C showed). |
| N−1 headroom (1/3 of Fargate) | 1,629.18 | 32,583.55 | Yes: the cheapest measure; without it, losing an AZ leaves 2/3 of what is needed. |
| ARC + FIS + retries | 18.00 | 18.00 | Yes: they turn an AZ failure into a rehearsed operation. |
| **Total resilience** | **199,972.12** (47.7 %) | **2,963,772.01** (44.9 %) | |

Next: [Dashboard](06-dashboard.md).
