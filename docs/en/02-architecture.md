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

```mermaid
flowchart TB
    R53["Route 53 · CloudFront · WAF"] --> ALB
    subgraph CELL["us-east-1 cell · 3 availability zones"]
        ALB["ALB (3 AZ) + ARC zonal shift (D4)"]
        subgraph PVPC["Platform VPC"]
            ECS["ECS Fargate ARM64<br/>orchestrator · fraud · ledger · workers<br/>87 → 834 tasks · N−1 per AZ"]
            PROXY["RDS Proxy"]
            AUR[("Aurora PostgreSQL<br/>writer + 2 replicas per cluster<br/>sharded payments and ledger")]
            DDB[("DynamoDB<br/>idempotency · webhooks")]
            MSK[["MSK (Kafka) + MSK Connect / Debezium"]]
            SQS[["SQS + DLQ"]]
            CACHE[("ElastiCache Valkey")]
        end
        subgraph CVPC["CDE VPC (PCI DSS)"]
            TOK["Tokenization · Token Vault · CloudHSM"]
            NGW["Network Gateway → Direct Connect / VPN"]
        end
    end
    ALB --> ECS
    ECS --> PROXY --> AUR
    ECS --> DDB
    ECS --> CACHE
    AUR -. CDC .-> MSK --> ECS
    ECS --> SQS
    ECS --> TOK
    ECS --> NGW
```

The official D3 diagram is in [`delivery_3/diagrams/aws_architecture.png`](../../delivery_3/diagrams/aws_architecture.png).

## 2.3 From the D3 design to the prototype

```mermaid
flowchart LR
    subgraph D3["Production (D3)"]
        a1["ALB + ECS Fargate"]
        a2["Sharded Aurora + RDS Proxy"]
        a3["MSK (Kafka)"]
        a4["Debezium CDC"]
        a5["Webhook retries 72 h"]
    end
    subgraph D4["Prototype (D4, Floci)"]
        b1["API Gateway + Lambda"]
        b2["1 PostgreSQL 16"]
        b3["SQS + DLQ"]
        b4["outbox-relay Lambda every 1 min"]
        b5["5 attempts · 30-60-120-240 s · DLQ"]
    end
    a1 -- ADR-D4-01 --> b1
    a2 -- ADR-D4-02 --> b2
    a3 -- ADR-D4-03 --> b3
    a4 -- ADR-D4-04 --> b4
    a5 -- ADR-D4-05 --> b5
```

What does **not** change between production and prototype: API and event contracts, idempotency
with a lease, outbox in the same transaction, deduplication by `event_id`, double entry verified by
a trigger and HMAC signing of webhooks.

Outside the prototype (documented in D3): authentication, real CDE and tokenization, VPCs, multiple
regions and Kafka.

## 2.4 The deployed prototype

42 resources created by Terraform (`prototype/infrastructure/`):

```mermaid
flowchart LR
    C(["Client<br/>curl · client/ · dashboard"]) -->|"POST /v1/payments<br/>Idempotency-Key"| APIGW["API Gateway REST<br/>t5api · stage dev"]
    APIGW --> PAPI["λ t5-payment-api"]
    PAPI -->|"reservation with 20 s lease"| IDEM[("DynamoDB<br/>t5-idempotency<br/>TTL 24 h")]
    PAPI -->|"timeout 0.3 s"| FR["λ t5-fraud-scoring"]
    PAPI -->|"timeout 3 s"| BK["λ t5-bank-sim"]
    PAPI -->|"1 transaction:<br/>payments + outbox"| PG[("PostgreSQL 16<br/>t5-postgres")]
    PAPI -.->|"direct publish"| QE[["SQS t5-payment-events"]]
    EB["EventBridge<br/>rate(1 minute)"] --> RELAY["λ t5-outbox-relay"]
    PG -.->|"rows without sent_at"| RELAY -.-> QE
    QE -.-> LW["λ t5-ledger-worker"]
    LW -->|"journal + processed_events"| PG
    LW -.-> QN[["SQS t5-notifications"]]
    QN -.-> WW["λ t5-webhook-worker"]
    WW -->|"POST + Stripe-Signature"| RCV["Seller receiver<br/>:8080"]
    WW --> WD[("DynamoDB<br/>t5-webhook-deliveries")]
    QE -.->|"5 failed receives"| DLQ1[["t5-payment-events-dlq"]]
    QN -.->|"5 failed receives"| DLQ2[["t5-notifications-dlq"]]
```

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

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as API Gateway
    participant P as payment-api
    participant D as DynamoDB idempotency
    participant F as fraud-scoring
    participant B as bank-sim
    participant G as PostgreSQL
    participant Q as SQS payment-events

    C->>A: POST /v1/payments + Idempotency-Key
    A->>P: invokes
    P->>D: conditional PutItem (attribute_not_exists) · lease 20 s
    alt the key already exists and is completed
        D-->>P: stored record
        P-->>C: same response + Idempotent-Replayed: true
    else same key with a different body
        P-->>C: 409 idempotency_conflict
    end
    P->>G: INSERT payments (status = processing)
    P->>F: fraud score (timeout 0.3 s)
    Note over P,F: on failure: allow if amount < 50 000, otherwise review
    alt decision allow
        P->>B: authorization (timeout 3 s)
    end
    P->>G: BEGIN · UPDATE payments · INSERT outbox · COMMIT
    P->>Q: SendMessage(event) and sets outbox.sent_at
    Note over P,Q: if publishing fails, the outbox relay does it within 1 min
    P->>D: status completed + stored response
    P-->>C: 201 / 402 with the payment
```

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

```mermaid
sequenceDiagram
    autonumber
    participant Q as SQS payment-events
    participant L as ledger-worker
    participant G as PostgreSQL
    participant N as SQS notifications
    participant W as webhook-worker
    participant S as Seller :8080
    participant D as DynamoDB deliveries

    Q->>L: batch of events
    L->>G: BEGIN · INSERT processed_events (ledger_worker, event_id)
    alt event_id already processed
        G-->>L: conflict → duplicate, ignored
    else first time
        L->>G: INSERT ledger_journals (UNIQUE event_id) + ledger_entries D/C
        Note over G: deferred trigger: Σ debits = Σ credits or ROLLBACK
        L->>G: COMMIT
    end
    L->>N: event + ledger_journal_id
    N->>W: batch
    W->>S: POST /hook · Stripe-Signature: t=…,v1=HMAC-SHA256
    alt 2xx
        W->>D: status delivered
    else error
        W->>D: status retrying · backoff 30, 60, 120, 240 s
        Note over W,N: after 5 receives the message goes to the DLQ
    end
```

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
