# 7. Demo and defense guide

## 7.1 Before the presentation (15 min before)

```bash
cd prototype
./teardown.sh && ./setup.sh          # clean environment
make test-infra                      # all ✓
make demo                            # warms up the Lambdas (avoids the cold start live)
make dashboard                       # leave http://127.0.0.1:8090 open
```

Open two browser tabs with the dashboard: one on **Overview** (to show the queues live) and
another one to work in.

## 7.2 Team

All four members worked on every delivery; each one led one area of the prototype:

| Member | Student ID | Area |
|---|---|---|
| Juan Diego Grajales Castillo | 20221020128 | P1 · infrastructure and IaC |
| Xiomara Salomé Arias Arias | 20222020028 | P2 · synchronous path |
| Cristian Santiago Lopez Cadena | 20222020027 | P3 · asynchronous path |
| Arlo Nicolás Ocampo Gallego | 20221020104 | P4 · client, tests and evidence |

## 7.3 10-minute demo script

| Min | What to show | Where | Key message |
|---|---|---|---|
| 0-1 | Live architecture | Overview → *Live architecture* | "This is the complete UC-01: API, 6 Lambdas, PostgreSQL, DynamoDB, 4 queues. Deployed with the same Terraform that targets AWS." |
| 1-3 | An approved payment and its trace | Create payment → *Send payment* → *View full trace* | "The payment and its event are stored in the same transaction (outbox). In less than a second it is in the ledger with a debit and a credit, and the seller has received a signed webhook." |
| 3-4 | Replay and conflict | Create payment → *Resend same (replay)*; change the amount and resend | "Retrying never charges twice: same response and `Idempotent-Replayed`. Reusing the key for something else returns 409." |
| 4-5 | The 14 cases | Cases → *Run all* | "Every contract rule, verified against the real API: declines, fraud, bank timeout, validation." |
| 5-8 | Scenario A live | Run → *Scenario A · instance failure* → *Run*; while it runs, Overview in the other tab | "We kill the instance with payments in flight. The client retries with the same key: 0 duplicates, 0 stuck." |
| 8-9 | Scenario C (recorded evidence) | Evidence → `chaos-c/…/queue_depth.csv` | "3 minutes without a database: the API answers 503 instead of losing payments; when it comes back, the queue rises to 297 and drains on its own. 825 payments, 825 journals." |
| 9-10 | Error budget and cost | [Resilience §5.7-5.8](05-resilience-and-results.md#57-sla-error-budget) | "An AZ or database outage exceeds the 99.999 % budget but fits within 99.99 %. Resilience is ~48 % of the cost and every piece is justified." |

Scenario C takes ~6 minutes, which is why it is shown from the evidence. If there is time, launch
it at the beginning of the presentation and come back to it at the end.

## 7.4 Frequently asked questions

**Why is it not on AWS?**
The course did not enable AWS Academy for the team. We used Floci, an open-source AWS emulator,
with the same Terraform (`use_emulator=false` switches the target). That is why every measured
figure is labeled as local and never presented as an AWS benchmark.

**So what does the prototype demonstrate?**
Behavior, not capacity: idempotency, that payments are neither lost nor duplicated, that the
ledger always balances and that the system recovers on its own from the three failures. Production
capacity and latency come from the D3 design and the AWS documentation.

**Why Lambda if the design says Fargate? (ADR-D4-01)**
Floci emulates Lambda faithfully and the service logic is the same. What is lost is the behavior
of the ALB and ECS (health checks, task replacement), which has been documented since D3 and is
rehearsed in production with FIS.

**What happens if the client retries while the first request is still in progress?**
It receives 409 with `Retry-After`: the key has a 20 s lease. If the instance died, once the lease
expires another request claims the key and reconciles with PostgreSQL without calling the bank
again.

**How do you guarantee the event is published if the API crashes right after the commit?**
Transactional outbox: the event is written in the same transaction as the payment. If the direct
publish to SQS fails, the row keeps a null `sent_at` and the outbox relay (every minute) publishes
it.

**And if SQS delivers the same event twice?**
The ledger-worker records `(consumer, event_id)` in `processed_events` inside the same transaction
as the journal; a duplicate writes nothing. In addition, `ledger_journals.event_id` is unique.

**How do you know the ledger never goes out of balance?**
A deferred PostgreSQL trigger rejects at commit time any journal whose debits and credits do not
add up to the same amount. The dashboard shows the global difference live (always 0).

**What happens if the fraud service does not respond?**
It has 0.3 s. If it does not respond, the fallback policy applies: `allow` if the amount is below
50,000, `review` otherwise. The payment is flagged with `fraud_fallback`. We saw it on the first
request after deploying (cold start).

**What happens if the seller's webhook is down?**
Five attempts with a backoff of 30, 60, 120 and 240 s; then the message goes to the DLQ and is
reprocessed with `chaos/redrive_dlq.py`. In production the window is 72 h (ADR-D4-05). The
prototype found that the original schedule (2-4-8-16 s) would have sent webhooks to the DLQ in
~30 s; it was fixed.

**Do you meet the SLA?**
It depends on the target. D1 states 99.99 % (NFR-06) and 99.999 % (WL-05). At 99.999 % the budget
is 25.92 s per month: a single AZ failure (34.8 s measured locally; < 30 s target on Aurora) or
database outage exceeds it. At 99.99 % (259.2 s) they fit with margin. Conclusion: the design
meets 99.99 % and meets 99.999 % only if those events are rare.

**What did you learn from the prototype that you did not see in the design?**
Three real defects: the idempotency key without a lease (scenario A), a missing configuration
value on the host side and a webhook retry schedule that was too short. All three were fixed and
appear in the report as revisions.

**Why does latency rise so much at 20-40 req/s?**
A single machine runs the emulator, every Lambda container and PostgreSQL. It is the limit of the
host, not of the design; up to 10 req/s latency stayed at ~200 ms.

**How much does it cost and how much of it is for resilience?**
USD 418,939.92 per month with the initial load and USD 6,595,051.10 at 20×. Resilience (Aurora
Multi-AZ, RDS Proxy, N−1 headroom, ARC, FIS) adds up to USD 199,972.12 (47.7 %). The only new D4
item that costs money is FIS: USD 18 per month.

**What would you cut if the SLA were only 99.99 %?**
The second Aurora replica per cluster: it saves USD 88,124.87 per month and one replica still
fails over in less than 30 s.

## 7.5 Final checklist

- [ ] `./setup.sh` ends with "Done." and the smoke test at 404.
- [ ] `make test-infra` all ✓.
- [ ] Dashboard: the four pills are green.
- [ ] Cases: "14 of 14 cases pass".
- [ ] Overview → Invariants: everything at 0 with ✓.
- [ ] The final report is at `delivery_4/group5_delivery4.pdf`.
- [ ] The repository has the `v1.0-final` tag.
- [ ] When finished: `./teardown.sh`.
