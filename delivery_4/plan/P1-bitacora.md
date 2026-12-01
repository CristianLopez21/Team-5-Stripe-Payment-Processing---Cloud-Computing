# Bitácora de P1: Infraestructura y plataforma

> Registro de lo que se hizo, por qué y cómo se verificó. Complementa el checklist de
> [P1-infraestructura.md](P1-infraestructura.md) y la guía de uso de [`prototype/README.md`](../../prototype/README.md).

| Campo | Valor |
|---|---|
| Rama de trabajo | `p1-infra`, integrada en `main` con el merge `99b544c` (2026-12-01) |
| Commits | 41 microcommits, desde `4d8f447` hasta `36075e4` (`git log --oneline 7eb3b45..36075e4`) |
| Estado | Infraestructura terminada y verificada. Faltan las secciones 06 y 08 del informe y el diagrama revisado (fase de informe). |

---

## 1. Qué se entregó

| Pieza | Archivos | Commits principales |
|---|---|---|
| Entorno local | `prototype/docker-compose.yml`, `scripts/webhook_receiver.py`, `.env.example` | `002bd2a`, `481b022`, `12133c5` |
| Terraform (42 recursos) | `prototype/infrastructure/*.tf` | `b14e7d0` … `b45278d` |
| Empaquetado de Lambdas | `scripts/package_lambdas.sh` | `f92ee52`, `97f809c` |
| Esquema SQL | `scripts/apply_schema.sh` (aplica `contracts/schema.sql`) | `7d1f2b5` |
| Terraform sin instalarlo | `scripts/tf.sh` | `81ebf68`, `4e0ce17` |
| Un solo comando | `setup.sh`, `teardown.sh`, `Makefile` | `c2988d4`, `91f30be`, `968c555` |
| Utilidades sin AWS CLI | `scripts/floci.py` (status, logs, invoke, purge) | `6a567de`, `0938322` |
| Verificación del contrato | `tests/p1_infra/check_resources.py` (26 chequeos) | `56673b5`, `ec0a69c` |
| Escenario B | `chaos/scenario_b.sh` | `410e4b7`, `4b3dc21`, `36075e4` |
| Documentación | `prototype/README.md` | `617b28c` |
| Informe | `delivery_4/report/sections/04b-scenario-b.tex` (borrador) | `87e46c3` |

Los 42 recursos de Terraform son:
- API Gateway REST con `POST /v1/payments` y `GET /v1/payments/{payment_id}`.
- 6 Lambdas `python3.12` de 256 MB.
- 2 colas SQS más 2 DLQ (visibilidad de 60 s, `maxReceiveCount` 5).
- 2 tablas DynamoDB con TTL.
- Una regla de EventBridge `rate(1 minute)` que invoca el outbox relay.
- 6 roles IAM con una política cada uno.
- 2 event source mappings con `ReportBatchItemFailures`.
- Permisos de invocación.

---

## 2. Decisiones y desvíos respecto al plan

| # | El plan decía | Se hizo | Motivo | Afecta a |
|---|---|---|---|---|
| D1 | PostgreSQL vía **Floci RDS** (`t5-payments-db`), y el contenedor `postgres` solo como respaldo | En el emulador se usa el contenedor **`postgres:16.4-alpine`** del compose. `rds.tf` crea RDS **solo** con `use_emulator=false`. | Las Lambdas lo alcanzan por nombre en `t5-net` sin proxies de puertos. El Escenario C (P3) puede detenerlo de forma determinista con `docker stop t5-postgres`. | P2 y P3 no cambian nada: leen `DB_HOST` (= `postgres`). **Pendiente:** actualizar `contracts/resources.md` §Base de datos y `00-overview.md` §2 con un PR de contrato. |
| D2 | Terraform instalado en cada máquina | `scripts/tf.sh` usa el binario local si existe y, si no, `hashicorp/terraform:1.9.8` en Docker | Nadie del equipo necesita instalar Terraform. | Nadie |
| D3 | Ver logs y estado con la AWS CLI | `scripts/floci.py` habla con Floci usando solo la librería estándar de Python | La AWS CLI pasa a ser opcional. | P2, P3 y P4 (`make logs`, `make status`, `make invoke`) |
| D4 | Imagen `floci/floci:<versión>` | Fijada en **`2.5.0`** | La 2.6.0 salió el 2026-11-30; se prefirió una con dos semanas de uso. | Nadie |
| D5 | URL de la API variable | ID fijo **`t5api`**, con la etiqueta `floci:override-id` | La URL `http://localhost:4566/restapis/t5api/dev/_user_request_` no cambia entre despliegues. | P4 (cliente) |
| D6 | Webhook receiver con una imagen de terceros | Script propio `scripts/webhook_receiver.py` sobre `python:3.12-alpine`, multihilo, y con `WEBHOOK_FAIL=1` responde 500 | Sin dependencias externas, y permite probar los reintentos de P3. | P3 |
| D7 | `ReportBatchItemFailures` solo en ledger-worker | También en **webhook-worker** | El plan de P3 devuelve los fallos por mensaje, así que hace falta en los dos. | **Pendiente:** alinear `contracts/resources.md` (PR de contrato, aviso a P3). |
| D8 | Zips sin requisitos de reproducibilidad | Zips **deterministas** (fechas fijas, orden estable) | El mismo código produce el mismo hash, así que `terraform apply` solo redespliega lo que cambió. | Nadie |
| D9 | En AWS Academy, roles IAM propios | `lab_role_arn` reemplaza todos los roles (el Learner Lab no permite crearlos). RDS pública con su security group (`db_allowed_cidrs`). | Restricciones del Learner Lab. Lambdas fuera de VPC. | Despliegue en AWS real |

---

## 3. Revisión de código y correcciones

Una revisión externa del trabajo dejó 11 hallazgos más uno adicional. Este fue el resultado de cada uno:

| # | Severidad | Hallazgo | Corrección | Commit |
|---|---|---|---|---|
| 1 | Crítico | RDS en AWS real sin security group para el puerto 5432 | SG en la VPC por defecto, con `db_allowed_cidrs` | `637b914` |
| 2 | Crítico | Carrera entre la política IAM y los event source mappings | `depends_on = [aws_iam_role_policy.fn]` | `012c4c6` |
| 3 | Crítico | `tf.sh` en Docker no pasaba las credenciales de AWS | Reenvía `AWS_*` y monta `~/.aws` | `4e0ce17` |
| 4 | Crítico | `make deploy` y `make redeploy-fn` ignoraban `DB_PASSWORD` de `.env` | `tf.sh` lee `.env` y fija `TF_VAR_db_password` | `4e0ce17` |
| 5 | Medio | Escenario B: sondas huérfanas, ventana de caída desfasada, `date +%3N` solo GNU | La sonda espera sus peticiones en vuelo, la BD cae exactamente `DOWN_S` y `now_ms` es portable | `4b3dc21` |
| 6 | Medio | El empaquetador usaba el pip del host y `cp --parents` (solo GNU) | Siempre en contenedor `linux/amd64` y copia con `tar` | `97f809c` |
| 7 | Medio | `floci.py` con tracebacks si no existe el log group o Floci está caído | Errores manejados con mensajes claros | `0938322` |
| 8 | Medio | Receptor de webhooks monohilo | `ThreadingHTTPServer` | `2a321b4` |
| 9 | Medio | La prueba de humo aceptaba 503/504; `psql` se validaba tarde; enlace a Floci en modo AWS | Solo acepta 2xx/4xx, valida `psql` en el paso 1 y el enlace depende del modo | `1be5440` |
| 10 | Menor | Cobertura incompleta del verificador | Se agregaron memoria, variables de entorno, target del relay, trigger y receptor (de 16 a 26 chequeos) | `ec0a69c` |
| 11 | Menor | `ReportBatchItemFailures` en el webhook-worker no figura en el contrato | Queda pendiente para un PR de contrato (ver D7) | — |
| 12 | Medio | `scenario_b.sh` fallaba con locales de coma decimal (`es_CO`) | `unset LC_ALL; export LC_NUMERIC=C` | `36075e4` |

Problemas que encontró P1 durante el trabajo:

| Problema | Corrección | Commit |
|---|---|---|
| `__pycache__` versionados por error en el commit del plan | `.gitignore` y borrado | `4d8f447` |
| Floci consume la etiqueta `floci:override-id` y cada apply veía cambios | `ignore_changes = [tags, tags_all]` | `0eee21e` |
| La contraseña de `.env` no llegaba a Terraform | Sincronización en `setup.sh`, luego centralizada en `tf.sh` | `3c4725d` |
| Tras un despliegue nuevo, el primer `plan` quería redesplegar la API | El trigger de redeploy se calcula solo con campos estables | `dddfd88` |

---

## 4. Verificación (2026-12-01, Linux, Docker 29.10, Floci 2.5.0)

| Prueba | Resultado |
|---|---|
| `./teardown.sh && ./setup.sh` desde cero | **2 min 05 s**, 42 recursos creados. Objetivo: < 5 min. |
| Segundo `./setup.sh` | 0 cambios |
| `terraform plan -detailed-exitcode` tras el setup | exit 0 (sin cambios) |
| `make test-infra` | 26/26 chequeos. Con el receptor apagado sale con código 1 (prueba negativa). |
| `make redeploy-fn FN=bank_sim` | ~12 s. Objetivo: < 30 s. |
| Dentro de una Lambda | Resuelve `postgres`, `floci` y `webhook-receiver`. Conecta a PostgreSQL con `pg8000`, consulta SQS e importa `common`. |
| SQS → ledger-worker | El mensaje se consume en segundos. |
| Trigger de balance de `schema.sql` | Rechaza un asiento con D=100 y C=90 (`journal j1 unbalanced by 10`). |
| `apply_schema.sh` dos veces | Idempotente |
| Empaquetado repetido | Mismo SHA-1 del zip |
| Escenario B (`DOWN_S=5`) | Corre de punta a punta. Ventana medida de 5,7 s (incluye el arranque de Postgres). Funciona con `LC_ALL=es_CO.UTF-8` y `LC_ALL=C`. |
| `terraform fmt -check` y `validate` | OK |
| Sintaxis de todos los `.sh` y `.py` | OK (`shellcheck` no estaba instalado) |

**Lo que no se pudo verificar:** el despliegue en AWS Academy (`use_emulator=false`), por falta de credenciales. Solo pasó `terraform validate`.

Con los stubs actuales, el Escenario B da 0 errores porque los stubs no usan la BD. Las cifras reales se toman en la fase 3, cuando P2 y P3 reemplacen los stubs.

---

## 5. Pendientes

| Pendiente | Responsable | Cuándo |
|---|---|---|
| Acordar el SLA: NFR-06 dice **99.99 %** (4.32 min/mes) y WL-05 dice **99.999 %** (~26 s/mes). Afecta los escenarios A, B y C y los costos. | Todo el equipo | Antes de la fase 3 |
| PR de contrato: en `resources.md`, BD = contenedor `postgres` en el emulador (D1) y `ReportBatchItemFailures` en el webhook-worker (D7). Ajustar `00-overview.md` §2. | P1 propone, P3 aprueba | Próxima reunión |
| Ejecutar el Escenario B con el código real de P2 y P3 y completar los TODO `[Measured]` de `04b-scenario-b.tex` | P1 | Fase 3 (D6–D7) |
| Sección 06 (arquitectura de nube revisada) y diagrama drawio actualizado | P1 | Fase 4, con los resultados de A y C |
| Sección 08 (costos: inicial, 20× y delta de resiliencia, partiendo de la §10 de la D3) | P1 | Fase 4 |
| Probar el despliegue en AWS Academy si el profesor lo exige | P1 | Según la respuesta del profesor (P4 envía el correo) |
| Push de `main` a `origin` | Quien integra | — |
