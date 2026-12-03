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

![Celda us-east-1 revisada (diseño de la Entrega 3 con los cambios de la Entrega 4 en naranja)](../../delivery_4/diagrams/revised_architecture.es.png)

La imagen muestra el camino de pagos y eventos de la celda. El diseño completo de D3 también tiene ElastiCache (Valkey), una VPC CDE separada para PCI DSS (tokenización, token vault, CloudHSM) y un gateway de red sobre Direct Connect/VPN; ECS Fargate corre en ARM64 y escala de 87 a 834 tareas con N−1 por AZ.

El diagrama oficial de D3 está en [`delivery_3/diagrams/aws_architecture.png`](../../delivery_3/diagrams/aws_architecture.png).

## 2.3 Del diseño de D3 al prototipo

![Cómo se reemplazó cada componente de D3 en el prototipo](../../delivery_4/diagrams/d3_to_prototype.es.png)

Lo que **no** cambia entre producción y prototipo: contratos de API y eventos, idempotencia con
lease, outbox en la misma transacción, deduplicación por `event_id`, partida doble verificada
por trigger y firma HMAC de los webhooks.

Fuera del prototipo (documentado en D3): autenticación, CDE y tokenización reales, VPC, múltiples
regiones y Kafka.

## 2.4 El prototipo desplegado

42 recursos creados por Terraform (`prototype/infrastructure/`):

![El prototipo desplegado sobre Floci](../../delivery_4/diagrams/prototype_slice.es.png)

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

![Camino síncrono de un pago](../../delivery_4/diagrams/sequence_sync.es.png)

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

![Camino asíncrono de un pago](../../delivery_4/diagrams/sequence_async.es.png)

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
