# 1. Overview

## The problem

The project designs a **Stripe-like payment processing platform**: sellers charge buyers by card
through an API; the platform evaluates fraud, requests authorization from the bank, records the
money in a double-entry ledger and notifies the seller by webhook. It is a domain where mistakes cost
money: a duplicate charge, a lost payment or an unbalanced ledger are unacceptable. That is why the
design revolves around **idempotency, consistency and recovery from failures**.

Course: Cloud Computing, Universidad Distrital Francisco José de Caldas (2026-III).

## Team

All four members worked on every delivery (D1, D2, D3 and D4). The right-hand column only shows how
the work was split in delivery 4.

| Member | Student ID | Role in delivery 4 |
|---|---|---|
| Juan Diego Grajales Castillo | 20221020128 | P1 · infrastructure (Floci, Terraform, scenario B) |
| Xiomara Salomé Arias Arias | 20222020028 | P2 · synchronous path (API, fraud, bank, scenario A) |
| Cristian Santiago Lopez Cadena | 20222020027 | P3 · asynchronous path (relay, ledger, webhooks, scenario C) |
| Arlo Nicolás Ocampo Gallego | 20221020104 | P4 · client, load and report |

## The four deliveries

```mermaid
flowchart LR
    D1["<b>D1 · Requirements</b><br/>actors, 10 use cases<br/>14 FR · 11 NFR<br/>workload model"]
    D2["<b>D2 · Software</b><br/>11 services<br/>data owners DS-01…13<br/>outbox · ledger · ADRs"]
    D3["<b>D3 · AWS cloud</b><br/>regional cells · 3 AZ<br/>Fargate · Aurora · MSK<br/>20× capacity · cost"]
    D4["<b>D4 · Prototype</b><br/>UC-01 end to end<br/>failures A · B · C<br/>revised architecture"]
    D1 --> D2 --> D3 --> D4
```

### Delivery 1 · Requirements and workload model

- **Actors:** buyer, seller, administrator, auditor; external systems: banking networks and
  notification providers.
- **10 use cases**, among them **UC-01 Make a payment** (the one the prototype implements),
  suspicious transactions, refunds and disputes.
- **14 functional requirements** (FR-01 to FR-14) and **11 non-functional requirements**, including:
  - p95 of the synchronous API **< 500 ms** (NFR-05);
  - availability **99.99 %** (NFR-06) and **99.999 %** in the workload model (WL-05);
  - **RPO = 0** for confirmed financial records (NFR-07);
  - PCI DSS v4.0.1.
- **Workload:** 20.83 M requests/hour on average and 98.62 M/hour at peak; 195 TB initially with
  34 % annual growth.

### Delivery 2 · Software architecture

- **11 cloud-independent services** (Payment Orchestrator, Ledger, Tokenization, Fraud,
  Notifications, etc.), each one owning its data (**DS-01 to DS-13**).
- **Transactional outbox:** the payment and its event are written in the same transaction; there is
  never a payment without an event or an event without a payment.
- **Double-entry ledger:** every authorized payment produces a journal with equal debit and credit.
- **Idempotency** with `Idempotency-Key` on every write.
- Synchronous communication only on the critical path; everything else is asynchronous through events.
- 6 ADRs: coarse-grained services, event-driven architecture, CQRS and orchestrated sagas.

### Delivery 3 · Cloud architecture and capacity

- **Regional cells** in us-east-1 (60 % of traffic) and eu-west-1 (40 %), each one across **3
  availability zones**, with a platform VPC and another one for the cardholder data environment (CDE).
- Compute on **ECS Fargate**; data on **Aurora PostgreSQL + RDS Proxy** and **DynamoDB**; events on
  **MSK (Kafka) + SQS**; outbox with **Debezium** on MSK Connect.
- **N−1** sizing: each AZ carries half of the peak, so losing one AZ still leaves 100 % of the peak.
- us-east-1 cell: 3,472 req/s on average and 16,437 req/s at peak; 87 minimum Fargate tasks.
- Monthly cost: **USD 418,921.92** with the initial workload and **USD 6,595,033.10** at 20×.

### Delivery 4 · Prototype, resilience and final architecture

- **Vertical slice of UC-01** deployed with Terraform on Floci: API Gateway, 6 Lambdas,
  PostgreSQL, 2 DynamoDB tables, 4 SQS queues (2 DLQs) and one EventBridge rule.
- **Three measured failure scenarios:** A (an instance fails), B (an AZ fails) and C (database down
  for 2-5 min). The financial invariants were preserved in all three.
- **Revised architecture:** ADR-D4-01 to ADR-D4-05 explain the prototype simplifications; the
  production architecture adds zonal shift (ARC), retries with `Retry-After`, the corrected webhook
  retry window and game days with AWS FIS.
- **Final cost:** USD 418,939.92 / month (initial) and USD 6,595,051.10 / month (20×): the D3 cost
  plus USD 18 for game days. Resilience accounts for ~48 % of the total.

## Decisions worth remembering

| Decision | Reason |
|---|---|
| Floci emulator instead of AWS | AWS Academy was not enabled. The Terraform keeps the AWS mode. |
| Main SLA 99.999 %, sensitivity 99.99 % | D1 states both values (WL-05 and NFR-06); the report evaluates the design against both. |
| Lambda instead of Fargate (ADR-D4-01) | It is what Floci emulates faithfully; the logic is the same. |
| One PostgreSQL instead of sharded Aurora (ADR-D4-02) | Enough to demonstrate outbox and ledger; scenario C stops it with `docker stop`. |
| SQS instead of MSK (ADR-D4-03) | Floci does not emulate MSK; SQS provides queues with a DLQ and at-least-once delivery. |
| Scheduled relay instead of Debezium (ADR-D4-04) | Same outbox guarantee with a Lambda every minute. |
| Webhook retry window in minutes (ADR-D4-05) | Production uses 72 h; the prototype uses 5 attempts with 30-60-120-240 s backoff and a DLQ. |

Next: [Architecture](02-architecture.md).
