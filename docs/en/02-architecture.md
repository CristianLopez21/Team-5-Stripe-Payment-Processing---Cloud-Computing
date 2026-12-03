# 2. Architecture

The diagrams are written in Mermaid: GitHub renders them directly. They go from the general (D2
services) to the concrete (each step of a payment in the prototype).

## 2.1 Software architecture (Delivery 2)

D2 services grouped by trust zone. The prototype implements the ones in blue: the critical path of
UC-01.

```mermaid
flowchart LR
    subgraph PUB["Public zone"]
        EDGE["Edge Gateway<br/>TLS · WAF · rate limit"]
        AUTH["Authentication Service<br/>DS-08"]
    end
    subgraph APP["Application zone"]
        ORCH["Payment Orchestrator<br/>DS-02 payments + outbox · DS-03 idempotency"]
        FRAUD["Fraud Scoring Service<br/>DS-05 · decides in 100 ms"]
        LEDGER["Ledger Service<br/>DS-04 double entry + outbox"]
        NOTIF["Notification and Webhook Dispatcher<br/>DS-09"]
        REFUND["Refund and Dispute Service<br/>DS-07 · sagas"]
        SETTLE["Settlement and Reconciliation"]
        AUDIT["Monitoring and Audit<br/>DS-10"]
        QUERY["Read Models and Query<br/>DS-12"]
        LOG[("Event Log DS-11")]
    end
    subgraph CDE["CDE zone (card data)"]
        TOKEN["Tokenization Service<br/>DS-01 Token Vault"]
        NET["Network Gateway"]
    end
    BANK(["Banking networks"])

    EDGE --> AUTH
    EDGE --> ORCH
    ORCH --> FRAUD
    ORCH --> NET --> BANK
    NET --> TOKEN
    ORCH -- outbox --> LOG
    LOG --> LEDGER
    LEDGER -- outbox --> LOG
    LOG --> NOTIF
    LOG --> AUDIT
    LOG --> QUERY
    LOG --> SETTLE
    REFUND --> LOG

    classDef proto fill:#dbeafe,stroke:#257de0,color:#111
    class EDGE,ORCH,FRAUD,LEDGER,NOTIF,NET,LOG proto
```

Key D2 ideas that the prototype keeps:

- **Each service owns its data.** Nobody writes into another service's database; they communicate
  through APIs or events.
- **No distributed transactions.** The payment and its event go in one local transaction (outbox);
  the ledger consumes the event afterwards.
- **At-least-once delivery + idempotent consumers.** Each consumer deduplicates by `event_id`, so a
  repeated event does not duplicate anything.

## 2.2 Cloud architecture (Delivery 3)

Regional cell in us-east-1 (60 % of traffic). The eu-west-1 cell is identical.

![Revised us-east-1 cell (Delivery 3 design with the Delivery 4 changes in orange)](../../delivery_4/diagrams/revised_architecture.png)

The image shows the payment and event path of the cell. The full D3 design also has ElastiCache (Valkey), a separate CDE VPC for PCI DSS (tokenization, token vault, CloudHSM) and a network gateway over Direct Connect/VPN; ECS Fargate runs on ARM64 and scales from 87 to 834 tasks with N−1 per AZ.

The official D3 diagram is in [`delivery_3/diagrams/aws_architecture.png`](../../delivery_3/diagrams/aws_architecture.png).

## 2.3 From the D3 design to the prototype

![How each D3 component was replaced in the prototype](../../delivery_4/diagrams/d3_to_prototype.png)

What does **not** change between production and prototype: API and event contracts, idempotency
with a lease, outbox in the same transaction, deduplication by `event_id`, double entry verified by
a trigger and HMAC signing of webhooks.

Outside the prototype (documented in D3): authentication, real CDE and tokenization, VPCs, multiple
regions and Kafka.

## 2.4 The deployed prototype

42 resources created by Terraform (`prototype/infrastructure/`):

![The deployed prototype on Floci](../../delivery_4/diagrams/prototype_slice.png)

| Resource | Name | Detail |
|---|---|---|
| API | `t5api`, stage `dev` | Fixed URL: `http://localhost:4566/restapis/t5api/dev/_user_request_` |
| Lambdas | `t5-payment-api`, `t5-fraud-scoring`, `t5-bank-sim`, `t5-outbox-relay`, `t5-ledger-worker`, `t5-webhook-worker` | Python 3.12, 256 MB, one IAM role per function |
| Queues | `t5-payment-events`, `t5-notifications` + their DLQs | visibility 60 s, `maxReceiveCount` 5 |
| Tables | `t5-idempotency` (DS-03), `t5-webhook-deliveries` (DS-09) | on-demand, TTL |
| Database | `t5-postgres` container | DS-02 (payments + outbox) and DS-04 (ledger) in one instance |
| Scheduling | EventBridge rule | invokes the relay every minute |

The exact names are in [`prototype/contracts/resources.md`](../../prototype/contracts/resources.md).

## 2.5 Sequence of a payment (synchronous path)

![Synchronous path of a payment](../../delivery_4/diagrams/sequence_sync.png)

Final decision based on fraud and bank (`_payment_outcome` in `src/payment_api/handler.py`):

| Fraud | Bank | Status | HTTP | `failure_reason` |
|---|---|---|---|---|
| block (amount ≥ 1 000 000) | not called | `failed` | 402 | `fraud_blocked` |
| review (amount ≥ 500 000 or `tok_review`) | not called | `requires_review` | 201 | — |
| allow | approved | `authorized` | 201 | — |
| allow | declined (`tok_card_declined`) | `failed` | 402 | `card_declined` |
| allow | timeout (`tok_bank_timeout`) | `pending` | 201 | — |
| allow | error (`tok_bank_error`) | `failed` | 402 | `bank_error` |

## 2.6 Asynchronous path

![Asynchronous path of a payment](../../delivery_4/diagrams/sequence_async.png)

Only `payment.authorized` moves money: the journal has two lines
(`buyer_funds_receivable` debit and `seller_payable:<seller>` credit). The `failed`, `pending` and
`requires_review` events produce an auditable journal **with no lines**.

## 2.7 Idempotency: states of a key

```mermaid
stateDiagram-v2
    [*] --> in_progress: conditional PutItem (lease 20 s)
    in_progress --> completed: response stored
    in_progress --> in_progress: another request with an active lease, 409 + Retry-After
    in_progress --> reclaimed: lease expired (the instance died)
    reclaimed --> completed: reconciliation with PostgreSQL
    completed --> completed: replay with Idempotent-Replayed true
    completed --> [*]: TTL 24 h
```

When reclaiming a key with an expired lease, the API reconciles with PostgreSQL: if there is no
payment, it reuses the `payment_id`; if the payment was left in `processing`, it moves it to
`pending` and writes its event in the same transaction (without calling the bank again); if it was
already terminal, it rebuilds the response.

This lease is the fix that came out of scenario A: without it, a key stayed locked if the instance
died in the middle of the request.

## 2.8 Data model (PostgreSQL)

```mermaid
erDiagram
    payments ||--o{ outbox : "produces"
    payments ||--o{ ledger_journals : "is recorded in"
    ledger_journals ||--o{ ledger_entries : "contains"
    ledger_journals ||--|| processed_events : "deduplicates by event_id"

    payments {
        text payment_id PK
        text idempotency_key UK "seller_id + key"
        text seller_id
        bigint amount_minor "greater than 0"
        char currency
        text status "created, processing, authorized, pending, requires_review, failed"
        text failure_reason
        text fraud_decision "allow, review, block"
        bool fraud_fallback
        text trace_id
    }
    outbox {
        uuid event_id PK
        text payment_id FK
        text event_type
        jsonb payload
        timestamptz sent_at "NULL = not published"
        int attempts
    }
    ledger_journals {
        text journal_id PK
        uuid event_id UK "one journal per event"
        text payment_id
        char currency
    }
    ledger_entries {
        bigserial entry_id PK
        text journal_id FK
        text account
        char direction "D or C"
        bigint amount_minor
    }
    processed_events {
        text consumer PK
        uuid event_id PK
    }
```

Full schema: [`prototype/contracts/schema.sql`](../../prototype/contracts/schema.sql). The
DynamoDB tables are in [`contracts/dynamodb-tables.md`](../../prototype/contracts/dynamodb-tables.md).

## 2.9 States of a payment

```mermaid
stateDiagram-v2
    [*] --> processing: INSERT when the key is reserved
    processing --> authorized: fraud allow + bank approved
    processing --> pending: bank does not answer within 3 s
    processing --> requires_review: fraud review
    processing --> failed: fraud block · card declined · bank error
    processing --> pending: reconciliation after an expired lease
```

Next: [Installation and execution](03-installation.md).
