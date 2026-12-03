# 2. Arquitectura

Los diagramas están en Mermaid: GitHub los dibuja directamente. Van de lo general (servicios de D2)
a lo concreto (cada paso de un pago en el prototipo).

## 2.1 Arquitectura de software (Entrega 2)

Servicios de D2 agrupados por zona de confianza. El prototipo implementa los que están en azul:
la ruta crítica de UC-01.

```mermaid
flowchart LR
    subgraph PUB["Zona pública"]
        EDGE["Edge Gateway<br/>TLS · WAF · rate limit"]
        AUTH["Authentication Service<br/>DS-08"]
    end
    subgraph APP["Zona de aplicación"]
        ORCH["Payment Orchestrator<br/>DS-02 pagos + outbox · DS-03 idempotencia"]
        FRAUD["Fraud Scoring Service<br/>DS-05 · decide en 100 ms"]
        LEDGER["Ledger Service<br/>DS-04 partida doble + outbox"]
        NOTIF["Notification and Webhook Dispatcher<br/>DS-09"]
        REFUND["Refund and Dispute Service<br/>DS-07 · sagas"]
        SETTLE["Settlement and Reconciliation"]
        AUDIT["Monitoring and Audit<br/>DS-10"]
        QUERY["Read Models and Query<br/>DS-12"]
        LOG[("Event Log DS-11")]
    end
    subgraph CDE["Zona CDE (datos de tarjeta)"]
        TOKEN["Tokenization Service<br/>DS-01 Token Vault"]
        NET["Network Gateway"]
    end
    BANK(["Redes bancarias"])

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

Ideas clave de D2 que el prototipo conserva:

- **Cada servicio es dueño de sus datos.** Nadie escribe en la base de otro; se comunican por API o
  por eventos.
- **Sin transacciones distribuidas.** El pago y su evento van en una transacción local (outbox); el
  ledger consume el evento después.
- **Entrega al menos una vez + consumidores idempotentes.** Cada consumidor deduplica por
  `event_id`, así que un evento repetido no duplica nada.

## 2.2 Arquitectura en la nube (Entrega 3)

Celda regional de us-east-1 (60 % del tráfico). La de eu-west-1 es idéntica.

```mermaid
flowchart TB
    R53["Route 53 · CloudFront · WAF"] --> ALB
    subgraph CELL["Celda us-east-1 · 3 zonas de disponibilidad"]
        ALB["ALB (3 AZ) + ARC zonal shift (D4)"]
        subgraph PVPC["VPC de plataforma"]
            ECS["ECS Fargate ARM64<br/>orquestador · fraude · ledger · workers<br/>87 → 834 tareas · N−1 por AZ"]
            PROXY["RDS Proxy"]
            AUR[("Aurora PostgreSQL<br/>writer + 2 réplicas por cluster<br/>pagos y ledger fragmentados")]
            DDB[("DynamoDB<br/>idempotencia · webhooks")]
            MSK[["MSK (Kafka) + MSK Connect / Debezium"]]
            SQS[["SQS + DLQ"]]
            CACHE[("ElastiCache Valkey")]
        end
        subgraph CVPC["VPC CDE (PCI DSS)"]
            TOK["Tokenización · Token Vault · CloudHSM"]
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

El diagrama oficial de D3 está en [`delivery_3/diagrams/aws_architecture.png`](../../delivery_3/diagrams/aws_architecture.png).

## 2.3 Del diseño de D3 al prototipo

```mermaid
flowchart LR
    subgraph D3["Producción (D3)"]
        a1["ALB + ECS Fargate"]
        a2["Aurora fragmentado + RDS Proxy"]
        a3["MSK (Kafka)"]
        a4["Debezium CDC"]
        a5["Reintentos de webhooks 72 h"]
    end
    subgraph D4["Prototipo (D4, Floci)"]
        b1["API Gateway + Lambda"]
        b2["1 PostgreSQL 16"]
        b3["SQS + DLQ"]
        b4["Lambda outbox-relay cada 1 min"]
        b5["5 intentos · 30-60-120-240 s · DLQ"]
    end
    a1 -- ADR-D4-01 --> b1
    a2 -- ADR-D4-02 --> b2
    a3 -- ADR-D4-03 --> b3
    a4 -- ADR-D4-04 --> b4
    a5 -- ADR-D4-05 --> b5
```

Lo que **no** cambia entre producción y prototipo: contratos de API y eventos, idempotencia con
lease, outbox en la misma transacción, deduplicación por `event_id`, partida doble verificada
por trigger y firma HMAC de los webhooks.

Fuera del prototipo (documentado en D3): autenticación, CDE y tokenización reales, VPC, múltiples
regiones y Kafka.

## 2.4 El prototipo desplegado

42 recursos creados por Terraform (`prototype/infrastructure/`):

```mermaid
flowchart LR
    C(["Cliente<br/>curl · client/ · dashboard"]) -->|"POST /v1/payments<br/>Idempotency-Key"| APIGW["API Gateway REST<br/>t5api · stage dev"]
    APIGW --> PAPI["λ t5-payment-api"]
    PAPI -->|"reserva con lease 20 s"| IDEM[("DynamoDB<br/>t5-idempotency<br/>TTL 24 h")]
    PAPI -->|"timeout 0.3 s"| FR["λ t5-fraud-scoring"]
    PAPI -->|"timeout 3 s"| BK["λ t5-bank-sim"]
    PAPI -->|"1 transacción:<br/>payments + outbox"| PG[("PostgreSQL 16<br/>t5-postgres")]
    PAPI -.->|"publicación directa"| QE[["SQS t5-payment-events"]]
    EB["EventBridge<br/>rate(1 minute)"] --> RELAY["λ t5-outbox-relay"]
    PG -.->|"filas sin sent_at"| RELAY -.-> QE
    QE -.-> LW["λ t5-ledger-worker"]
    LW -->|"asiento + processed_events"| PG
    LW -.-> QN[["SQS t5-notifications"]]
    QN -.-> WW["λ t5-webhook-worker"]
    WW -->|"POST + Stripe-Signature"| RCV["Receptor del vendedor<br/>:8080"]
    WW --> WD[("DynamoDB<br/>t5-webhook-deliveries")]
    QE -.->|"5 recepciones fallidas"| DLQ1[["t5-payment-events-dlq"]]
    QN -.->|"5 recepciones fallidas"| DLQ2[["t5-notifications-dlq"]]
```

| Recurso | Nombre | Detalle |
|---|---|---|
| API | `t5api`, stage `dev` | URL fija: `http://localhost:4566/restapis/t5api/dev/_user_request_` |
| Lambdas | `t5-payment-api`, `t5-fraud-scoring`, `t5-bank-sim`, `t5-outbox-relay`, `t5-ledger-worker`, `t5-webhook-worker` | Python 3.12, 256 MB, un rol IAM por función |
| Colas | `t5-payment-events`, `t5-notifications` + sus DLQ | visibilidad 60 s, `maxReceiveCount` 5 |
| Tablas | `t5-idempotency` (DS-03), `t5-webhook-deliveries` (DS-09) | on-demand, TTL |
| Base de datos | contenedor `t5-postgres` | DS-02 (pagos + outbox) y DS-04 (ledger) en una instancia |
| Programación | regla EventBridge | invoca el relay cada minuto |

Los nombres exactos están en [`prototype/contracts/resources.md`](../../prototype/contracts/resources.md).

## 2.5 Secuencia de un pago (camino síncrono)

```mermaid
sequenceDiagram
    autonumber
    participant C as Cliente
    participant A as API Gateway
    participant P as payment-api
    participant D as DynamoDB idempotency
    participant F as fraud-scoring
    participant B as bank-sim
    participant G as PostgreSQL
    participant Q as SQS payment-events

    C->>A: POST /v1/payments + Idempotency-Key
    A->>P: invoca
    P->>D: PutItem condicional (attribute_not_exists) · lease 20 s
    alt la key ya existe y está completed
        D-->>P: registro guardado
        P-->>C: misma respuesta + Idempotent-Replayed: true
    else misma key con otro cuerpo
        P-->>C: 409 idempotency_conflict
    end
    P->>G: INSERT payments (status = processing)
    P->>F: puntaje de fraude (timeout 0.3 s)
    Note over P,F: si falla: allow si monto < 50 000, si no review
    alt decisión allow
        P->>B: autorización (timeout 3 s)
    end
    P->>G: BEGIN · UPDATE payments · INSERT outbox · COMMIT
    P->>Q: SendMessage(evento) y marca outbox.sent_at
    Note over P,Q: si la publicación falla, el outbox relay la hace en ≤ 1 min
    P->>D: estado completed + respuesta guardada
    P-->>C: 201 / 402 con el pago
```

Decisión final según fraude y banco (`_payment_outcome` en `src/payment_api/handler.py`):

| Fraude | Banco | Estado | HTTP | `failure_reason` |
|---|---|---|---|---|
| block (monto ≥ 1 000 000) | no se llama | `failed` | 402 | `fraud_blocked` |
| review (monto ≥ 500 000 o `tok_review`) | no se llama | `requires_review` | 201 | — |
| allow | approved | `authorized` | 201 | — |
| allow | declined (`tok_card_declined`) | `failed` | 402 | `card_declined` |
| allow | timeout (`tok_bank_timeout`) | `pending` | 201 | — |
| allow | error (`tok_bank_error`) | `failed` | 402 | `bank_error` |

## 2.6 Camino asíncrono

```mermaid
sequenceDiagram
    autonumber
    participant Q as SQS payment-events
    participant L as ledger-worker
    participant G as PostgreSQL
    participant N as SQS notifications
    participant W as webhook-worker
    participant S as Vendedor :8080
    participant D as DynamoDB deliveries

    Q->>L: lote de eventos
    L->>G: BEGIN · INSERT processed_events (ledger_worker, event_id)
    alt event_id ya procesado
        G-->>L: conflicto → duplicado, se ignora
    else primera vez
        L->>G: INSERT ledger_journals (UNIQUE event_id) + ledger_entries D/C
        Note over G: trigger diferido: Σ débitos = Σ créditos o ROLLBACK
        L->>G: COMMIT
    end
    L->>N: evento + ledger_journal_id
    N->>W: lote
    W->>S: POST /hook · Stripe-Signature: t=…,v1=HMAC-SHA256
    alt 2xx
        W->>D: status delivered
    else error
        W->>D: status retrying · backoff 30, 60, 120, 240 s
        Note over W,N: tras 5 recepciones el mensaje va a la DLQ
    end
```

Solo `payment.authorized` mueve dinero: el asiento tiene dos líneas
(`buyer_funds_receivable` débito y `seller_payable:<seller>` crédito). Los eventos `failed`,
`pending` y `requires_review` generan un asiento auditable **sin líneas**.

## 2.7 Idempotencia: estados de una key

```mermaid
stateDiagram-v2
    [*] --> in_progress: PutItem condicional (lease 20 s)
    in_progress --> completed: respuesta guardada
    in_progress --> in_progress: otra petición con lease activo, 409 + Retry-After
    in_progress --> reclamada: lease vencido (la instancia murió)
    reclamada --> completed: reconciliación con PostgreSQL
    completed --> completed: replay con Idempotent-Replayed true
    completed --> [*]: TTL 24 h
```

Al reclamar una key con lease vencido, la API reconcilia con PostgreSQL: si no hay pago, reusa el
`payment_id`; si el pago quedó en `processing`, lo pasa a `pending` y escribe su evento en la misma
transacción (sin volver a llamar al banco); si ya era terminal, reconstruye la respuesta.

Este lease es la corrección que salió del escenario A: sin él, una key quedaba bloqueada si la
instancia moría a mitad de la petición.

## 2.8 Modelo de datos (PostgreSQL)

```mermaid
erDiagram
    payments ||--o{ outbox : "genera"
    payments ||--o{ ledger_journals : "se contabiliza en"
    ledger_journals ||--o{ ledger_entries : "contiene"
    ledger_journals ||--|| processed_events : "deduplica por event_id"

    payments {
        text payment_id PK
        text idempotency_key UK "seller_id + key"
        text seller_id
        bigint amount_minor "mayor que 0"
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
        timestamptz sent_at "NULL = sin publicar"
        int attempts
    }
    ledger_journals {
        text journal_id PK
        uuid event_id UK "un asiento por evento"
        text payment_id
        char currency
    }
    ledger_entries {
        bigserial entry_id PK
        text journal_id FK
        text account
        char direction "D o C"
        bigint amount_minor
    }
    processed_events {
        text consumer PK
        uuid event_id PK
    }
```

Esquema completo: [`prototype/contracts/schema.sql`](../../prototype/contracts/schema.sql). Las
tablas DynamoDB están en [`contracts/dynamodb-tables.md`](../../prototype/contracts/dynamodb-tables.md).

## 2.9 Estados de un pago

```mermaid
stateDiagram-v2
    [*] --> processing: INSERT al reservar la key
    processing --> authorized: fraude allow + banco approved
    processing --> pending: banco no responde en 3 s
    processing --> requires_review: fraude review
    processing --> failed: fraude block · tarjeta rechazada · error del banco
    processing --> pending: reconciliación tras lease vencido
```

Siguiente: [Instalación y ejecución](03-instalacion.md).
