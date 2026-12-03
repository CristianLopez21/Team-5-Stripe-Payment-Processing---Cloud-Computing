# 1. Visión general

## El problema

El proyecto diseña una **plataforma de procesamiento de pagos tipo Stripe**: los vendedores
(sellers) cobran a compradores con tarjeta a través de una API; la plataforma evalúa fraude, pide
autorización al banco, registra el dinero en un libro contable de partida doble y avisa al vendedor
por webhook. Es un dominio donde los errores cuestan dinero: un cobro duplicado, un pago perdido o
un libro descuadrado son inaceptables. Por eso el diseño gira alrededor de **idempotencia,
consistencia y recuperación ante fallas**.

Curso: Cloud Computing, Universidad Distrital Francisco José de Caldas (2026-III).

## Equipo

Los cuatro integrantes trabajaron en todas las entregas (D1, D2, D3 y D4). La columna de la derecha
indica solo la división del trabajo en la entrega 4.

| Integrante | Código | Rol en la entrega 4 |
|---|---|---|
| Juan Diego Grajales Castillo | 20221020128 | P1 · infraestructura (Floci, Terraform, escenario B) |
| Xiomara Salomé Arias Arias | 20222020028 | P2 · camino síncrono (API, fraude, banco, escenario A) |
| Cristian Santiago Lopez Cadena | 20222020027 | P3 · camino asíncrono (relay, ledger, webhooks, escenario C) |
| Arlo Nicolás Ocampo Gallego | 20221020104 | P4 · cliente, carga e informe |

## Recorrido de las cuatro entregas

```mermaid
flowchart LR
    D1["<b>D1 · Requisitos</b><br/>actores, 10 casos de uso<br/>14 RF · 11 RNF<br/>modelo de carga"]
    D2["<b>D2 · Software</b><br/>11 servicios<br/>dueños de datos DS-01…13<br/>outbox · ledger · ADRs"]
    D3["<b>D3 · Nube AWS</b><br/>celdas regionales · 3 AZ<br/>Fargate · Aurora · MSK<br/>capacidad 20× · costo"]
    D4["<b>D4 · Prototipo</b><br/>UC-01 de punta a punta<br/>fallas A · B · C<br/>arquitectura revisada"]
    D1 --> D2 --> D3 --> D4
```

### Entrega 1 · Requisitos y modelo de carga

- **Actores:** comprador, vendedor, administrador, auditor; sistemas externos: redes bancarias y
  proveedores de notificaciones.
- **10 casos de uso**, entre ellos **UC-01 Realizar un pago** (el que implementa el prototipo),
  transacciones sospechosas, reembolsos y disputas.
- **14 requisitos funcionales** (FR-01 a FR-14) y **11 no funcionales**, entre ellos:
  - p95 de la API síncrona **< 500 ms** (NFR-05);
  - disponibilidad **99.99 %** (NFR-06) y **99.999 %** en el modelo de carga (WL-05);
  - **RPO = 0** para registros financieros confirmados (NFR-07);
  - PCI DSS v4.0.1.
- **Carga:** 20.83 M solicitudes/hora en promedio y 98.62 M/hora en pico; 195 TB iniciales con
  crecimiento anual de 34 %.

### Entrega 2 · Arquitectura de software

- **11 servicios** independientes de la nube (Payment Orchestrator, Ledger, Tokenization, Fraud,
  Notifications, etc.), cada uno dueño de sus datos (**DS-01 a DS-13**).
- **Transactional outbox:** el pago y su evento se escriben en la misma transacción; nunca hay un
  pago sin evento ni un evento sin pago.
- **Libro de partida doble:** cada pago autorizado genera un asiento con débito y crédito iguales.
- **Idempotencia** con `Idempotency-Key` en toda escritura.
- Comunicación síncrona solo en la ruta crítica; el resto es asíncrona por eventos.
- 6 ADRs: servicios de grano grueso, arquitectura orientada a eventos, CQRS y sagas orquestadas.

### Entrega 3 · Arquitectura en la nube y capacidad

- **Celdas regionales** en us-east-1 (60 % del tráfico) y eu-west-1 (40 %), cada una en **3 zonas
  de disponibilidad**, con una VPC de plataforma y otra para el entorno de datos de tarjeta (CDE).
- Cómputo en **ECS Fargate**; datos en **Aurora PostgreSQL + RDS Proxy** y **DynamoDB**; eventos en
  **MSK (Kafka) + SQS**; outbox con **Debezium** sobre MSK Connect.
- Dimensionado **N−1**: cada AZ carga la mitad del pico, así que perder una AZ deja el 100 % del pico.
- Celda us-east-1: 3,472 req/s promedio y 16,437 req/s en pico; 87 tareas Fargate mínimas.
- Costo mensual: **USD 418,921.92** con la carga inicial y **USD 6,595,033.10** con 20×.

### Entrega 4 · Prototipo, resiliencia y arquitectura final

- **Corte vertical de UC-01** desplegado con Terraform sobre Floci: API Gateway, 6 Lambdas,
  PostgreSQL, 2 tablas DynamoDB, 4 colas SQS (2 DLQ) y una regla de EventBridge.
- **Tres escenarios de falla medidos:** A (cae una instancia), B (cae una AZ) y C (base de datos
  caída 2-5 min). En los tres se conservaron los invariantes financieros.
- **Arquitectura revisada:** ADR-D4-01 a ADR-D4-05 explican las simplificaciones del prototipo; la
  arquitectura de producción agrega zonal shift (ARC), reintentos con `Retry-After`, la ventana de
  reintentos de webhooks corregida y game days con AWS FIS.
- **Costo final:** USD 418,939.92 / mes (inicial) y USD 6,595,051.10 / mes (20×): el costo de D3
  más USD 18 de game days. La resiliencia representa ~48 % del total.

## Decisiones que conviene recordar

| Decisión | Motivo |
|---|---|
| Emulador Floci en vez de AWS | AWS Academy no fue habilitado. El Terraform conserva el modo AWS. |
| SLA principal 99.999 %, sensibilidad 99.99 % | D1 declara ambos valores (WL-05 y NFR-06); el informe evalúa el diseño contra los dos. |
| Lambda en lugar de Fargate (ADR-D4-01) | Es lo que Floci emula con fidelidad; la lógica es la misma. |
| Un PostgreSQL en lugar de Aurora fragmentado (ADR-D4-02) | Suficiente para demostrar outbox y ledger; el escenario C lo detiene con `docker stop`. |
| SQS en lugar de MSK (ADR-D4-03) | Floci no emula MSK; SQS da colas con DLQ y entrega al menos una vez. |
| Relay programado en lugar de Debezium (ADR-D4-04) | Misma garantía del outbox con una Lambda cada minuto. |
| Ventana de reintentos de webhooks en minutos (ADR-D4-05) | Producción usa 72 h; el prototipo usa 5 intentos con backoff 30-60-120-240 s y una DLQ. |

Siguiente: [Arquitectura](02-arquitectura.md).
