# Delivery 4: plan general del equipo

> Léanlo todos antes del Día 0. Cada persona tiene además su archivo:
> [P1](P1-infraestructura.md) · [P2](P2-camino-sincrono.md) · [P3](P3-camino-asincrono.md) · [P4](P4-cliente-medicion-informe.md)

**Asignación de personas.** Llenen esta tabla en el Día 0.

| Rol | Persona |
|---|---|
| P1 Infraestructura y plataforma | _por asignar_ |
| P2 Camino síncrono (API de pagos) | _por asignar_ |
| P3 Camino asíncrono (outbox, ledger, webhooks) | _por asignar_ |
| P4 Cliente, medición, integración e informe | _por asignar_ |

---

## 1. Qué hay que entregar
Lo pide `delivery_4/Delivery_4.pdf`:
1. Un **prototipo de corte vertical**: Client → API Gateway → servicio → BD + SQS → worker. Debe tener IaC (Terraform), `setup.sh`, cliente de prueba y un README reproducible.
2. **Resiliencia:** los escenarios A (cae una instancia), B (cae una AZ) y C (BD caída de 2 a 5 minutos). En cada uno hay que cubrir detección, failover, recuperación, pérdida de datos e impacto al usuario, más los cambios propuestos y si valen su costo frente al SLA de la D1. D1 contiene valores diferentes: NFR-06 fija 99.99 % y WL-05 adopta 99.999 %; el equipo debe resolver cuál es autoritativo antes de cerrar la comparación.
3. **Revisión de las arquitecturas de software (D2) y de nube (D3)**, con ADRs nuevos.
4. **Tabla cuantitativa:** normal, pico, 20×, A, B y C.
5. **Costo final:** inicial, 20× y delta de resiliencia.
6. **El PDF `group5_delivery4.pdf`**, el README raíz y el tag `v1.0-final`.

## 2. Decisiones ya tomadas

| Decisión | Elección | Por qué |
|---|---|---|
| Emulador | **Floci** (`floci/floci`, versión fijada) | Licencia MIT y sin token. Lambda corre en Docker real, y tiene API Gateway, SQS con DLQ, DynamoDB con TTL y transacciones, y RDS en Docker real. Funciona con el Terraform estándar. LocalStack exige token desde marzo de 2026. |
| Plan B del emulador | LocalStack o MiniStack, cambiando solo el endpoint | Todo el código lee `AWS_ENDPOINT_URL`. |
| Plan B de AWS real | `use_emulator = false` en Terraform → Learner Lab | Por si el profesor exige AWS Academy. |
| Flujo | **UC-01 Make a Payment** | Es el flujo más crítico (D1). |
| Datos | Pagos, outbox y ledger en **PostgreSQL (RDS)**; idempotencia en **DynamoDB** | Es fiel a DS-02, DS-04 y DS-03 de la D3, y permite ejecutar de verdad el Escenario C. |
| Cómputo | Lambda (Python 3.12) | La D3 usa Fargate; el cambio se documenta en el ADR-D4-01. |
| Mensajería | SQS con DLQ | La D3 usa MSK; el cambio se documenta en el ADR-D4-03. |
| Informe | LaTeX, misma plantilla que D1–D3 | En `delivery_4/report/`. |

> ⚠️ **Acción inmediata (P4).** El enunciado dice "AWS Academy Learner Lab". Escriban al profesor y pidan **por escrito** aprobación para usar Floci. Guarden la respuesta en `delivery_4/evidence/`.

## 3. Arquitectura del prototipo

```
client/ ──HTTP──► API Gateway REST (Floci :4566, stage dev)
                    └─► λ t5-payment-api ──► DynamoDB t5-idempotency (DS-03, TTL 24h)
                          │  ├─ invoke λ t5-fraud-scoring  (allow | review | block)
                          │  ├─ invoke λ t5-bank-sim       (approved | declined | error | timeout)
                          │  └─ 1 transacción PG: payments + outbox   (DS-02)
                          └─► SQS t5-payment-events  (publicación directa y marca outbox.sent_at)
   λ t5-outbox-relay (cada 1 min) ─ publica filas de outbox sin enviar ─► SQS t5-payment-events
   SQS t5-payment-events ─► λ t5-ledger-worker ─► PG ledger_* (DS-04, doble partida, dedup event_id)
                                └─► SQS t5-notifications ─► λ t5-webhook-worker (HMAC, backoff) ─► DynamoDB t5-webhook-deliveries
   Cada cola tiene su DLQ (maxReceiveCount 5)
```

**Frontera entre personas.** P2 es dueño de todo lo que ocurre antes de que exista una fila en `outbox` o un mensaje en la cola. P3 es dueño de todo lo que ocurre después. P1 es dueño de que todo exista y se levante con un comando. P4 lo usa, lo mide y lo cuenta.

## 4. Estructura del repositorio y propiedad

| Ruta | Dueño | Nadie más la toca |
|---|---|---|
| `prototype/contracts/` | **Todos** (solo con un PR de contrato) | — |
| `prototype/docker-compose.yml`, `setup.sh`, `teardown.sh`, `Makefile`, `README.md`, `infrastructure/`, `scripts/` | P1 | ✔ |
| `prototype/src/payment_api/`, `fraud_scoring/`, `bank_sim/`, `common/` | P2 | ✔ (P3 puede *importar* `common/`, no editarlo) |
| `prototype/src/outbox_relay/`, `ledger_worker/`, `webhook_worker/` | P3 | ✔ |
| `prototype/client/`, `chaos/run_all.sh` | P4 | ✔ |
| `prototype/chaos/scenario_a.sh` · `scenario_b.sh` · `scenario_c.sh` | P2 · P1 · P3 | ✔ |
| `prototype/tests/p1_infra` … `p4_client` | dueño de cada una | ✔ |
| `delivery_4/report/sections/<archivo>.tex` | dueño indicado en la cabecera del archivo | ✔ |
| `delivery_4/report/main.tex`, `delivery_4/README.md`, `README.MD` raíz, `delivery_4/evidence/` | P4 | ✔ |

**Ramas:** `p1-infra`, `p2-sync`, `p3-async` y `p4-client-report`, más `contracts/<tema>` para los cambios de contrato. Se hace merge a `main` por PR; con la aprobación de una persona más basta.

## 5. Día 0: sesión de contratos (2 h, los cuatro)
Los borradores ya están en `prototype/contracts/` (estado DRAFT). En la sesión:
1. (20 min) Recorrer el flujo UC-01 en la pizarra con el diagrama de §3.
2. (60 min) Revisar y ajustar `openapi.yaml`, `events.schema.json`, `schema.sql`, `dynamodb-tables.md`, `resources.md` e `internal-calls.md`.
3. (10 min) Cambiar `STATUS: DRAFT` por `FROZEN v1.0` y registrarlo en `CHANGELOG.md`.
4. (10 min) Asignar personas en la tabla de arriba y crear las ramas.
5. (20 min) Cada persona lee su `P*.md` en voz alta y confirma que puede empezar sin esperar a nadie.

## 6. Cronograma
Los días son relativos. Ajústenlos a la fecha límite real y escriban aquí la fecha: **Entrega: ____**.

| Fase | Días | Hito verificable |
|---|---|---|
| 0 Contratos | D0 (2 h) | `contracts/` congelado y ramas creadas |
| 1 Construcción en paralelo | D1–D4 | Cada módulo pasa sus tests contra stubs o mocks propios |
| 2 Integración | D5 | `make up && make deploy && make demo` funciona de punta a punta en la máquina de P1 |
| 3 Chaos y medición | D6–D7 | Escenarios A, B y C ejecutados con evidencia, y tabla cuantitativa con valores medidos |
| 4 Informe | D7–D9 | **Corte de secciones: final del D8.** P4 ensambla el D9. |
| 5 Cierre | D10 | Reproducción en un clon limpio en otra máquina, tag `v1.0-final` y ensayo cruzado de defensa |

**Seguimiento diario (15 min, asíncrono vale).** Cada uno responde tres cosas: qué terminé, qué sigue y si algo me bloquea o necesito un cambio de contrato.

## 7. Matriz de dependencias que quedan

| De → a | Qué se necesita | Cómo se evita esperar |
|---|---|---|
| P1 ← P2, P3 | El código real de las Lambdas | P1 despliega los stubs hola-mundo de `src/*/handler.py`. El empaquetador toma cualquier `src/<fn>/` sin cambios. |
| P2 → P3 | El formato de outbox y del evento | `schema.sql` y `events.schema.json` congelados. P3 inserta filas de prueba a mano. |
| P4 ← todos | El sistema integrado para medir | `client/mock_server.py` sirve el OpenAPI. La tabla arranca con las cifras de la D3 y se completa en la fase 3. |
| P2, P3 ← P1 | Un entorno con Floci y Postgres | Cada uno puede ejecutar `docker compose up` con el compose de P1 apenas exista (D1). Mientras tanto, `docker run floci/floci` y `docker run postgres:16` sueltos. |
| Informe ← todos | Las secciones | La plantilla `sections/*.tex` ya existe con el dueño en la cabecera. |

## 8. Reparto del informe (`delivery_4/report/sections/`)

| Sección del enunciado | Archivo | Dueño |
|---|---|---|
| Executive Summary | `01-executive-summary.tex` | P4 |
| Prototype Description | `02-prototype-description.tex` | P4 (con insumos de P1, P2 y P3) |
| Prototype Evidence | `03-prototype-evidence.tex` | P4 |
| Resilience: Scenario A | `04a-scenario-a.tex` | P2 |
| Resilience: Scenario B | `04b-scenario-b.tex` | P1 |
| Resilience: Scenario C | `04c-scenario-c.tex` | P3 |
| Revised Software Architecture (servicios, datos, ADR-D4-01 y 02) | `05-revised-software-architecture.tex` | P2 |
| Revised Software Architecture (comunicación, ADR-D4-03 y 04) | `05b-revised-communication.tex` | P3 |
| Revised Cloud Architecture | `06-revised-cloud-architecture.tex` | P1 |
| Final Quantitative Analysis | `07-quantitative-analysis.tex` | P4 |
| Final Cost Breakdown | `08-cost-breakdown.tex` | P1 |
| Lessons Learned | `09-lessons-learned.tex` | P4 (cada uno aporta 3 viñetas antes del D8) |
| Conclusions | `10-conclusions.tex` | P4 |

**Plantilla obligatoria para cada escenario (A, B y C).** Subsecciones Detection, Failover, Recovery, Data Loss (RPO) y User Impact, seguidas de *Proposed changes* y *Cost-effectiveness vs SLA*. En cada cifra se marca **[Medido]** (prototipo) o **[Diseño D3 / Doc AWS]**, con su referencia.

## 9. Reglas de oro
1. **Ningún contrato cambia sin un PR de contrato y aviso.** Es la principal causa de que se rompa la integración.
2. Ningún nombre de recurso escrito a mano en el código: todo sale de variables de entorno (`resources.md`).
3. Montos siempre en enteros (`amount_minor`), nunca float.
4. Logs en JSON con `trace_id` en todas las funciones. Es la evidencia del flujo de punta a punta.
5. Se hace merge a `main` solo con los tests propios en verde.
6. **Todos deben poder explicar todo.** La defensa es individual. Antes del D10 cada persona explica su módulo a las otras tres durante 15 minutos, y todos deben saber recorrer UC-01 de punta a punta (§3).
