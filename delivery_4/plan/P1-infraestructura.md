# P1: Infraestructura y plataforma

> **Estado (2026-12-01):** infraestructura terminada y verificada; faltan las secciones 06 y 08 del informe. Detalle, decisiones y verificación en [P1-bitacora.md](P1-bitacora.md).

**Objetivo.** Que cualquiera, desde un clon limpio, levante todo con `./setup.sh` (o `make up deploy`) y lo destruya con `./teardown.sh`. P1 es dueño del entorno, no de la lógica de negocio.

## Archivos que posees (solo tú los editas)
- `prototype/docker-compose.yml`, `setup.sh`, `teardown.sh`, `Makefile`, `README.md` y `.env.example`
- `prototype/infrastructure/**` (Terraform)
- `prototype/scripts/**` (empaquetado y utilidades)
- `prototype/chaos/scenario_b.sh`
- `prototype/tests/p1_infra/**`
- `delivery_4/report/sections/04b-scenario-b.tex`, `06-revised-cloud-architecture.tex` y `08-cost-breakdown.tex`
- `delivery_4/diagrams/` (diagrama de nube revisado, en drawio)

## Contratos
- **Consumes:** `resources.md` (nombres, variables de entorno, tamaños), `schema.sql` (lo aplicas) y `dynamodb-tables.md`.
- **Produces:** `prototype/.env.generated` con `API_BASE_URL`, `QUEUE_EVENTS_URL` y `QUEUE_NOTIFICATIONS_URL`, que usa P4.

## Entregables (checklist)

### Entorno (D1)
- [x] `docker-compose.yml`:
  - [x] `floci` con imagen `floci/floci:<versión fijada>`, **no** `latest`; anota la versión en el README.
  - [x] Puerto `4566` y `/var/run/docker.sock` montado (Lambda y RDS corren como contenedores).
  - [x] Red Docker con nombre `t5-net`, para que los contenedores de Lambda alcancen a `floci` y a Postgres. Revisa en la documentación de Floci la variable que fija la red de los contenedores Lambda.
  - [ ] Volumen de persistencia opcional. *Descartado: Floci corre en memoria y `setup.sh` descarta el estado de Terraform obsoleto (bitácora §2).*
  - [x] `postgres:16` como **respaldo** en `t5-net`, con usuario y contraseña de `resources.md`. *Quedó como BD principal en el emulador (`postgres:16.4-alpine`), ver bitácora D1.*
  - [x] `webhook-receiver`: un contenedor mínimo (por ejemplo `mendhak/http-https-echo` o un `python -m http.server` propio) en `t5-net`, que es el destino de los webhooks de P3. *Script propio `scripts/webhook_receiver.py`, multihilo, con `WEBHOOK_FAIL=1` (bitácora D6).*
- [x] Prueba de humo: `aws --endpoint-url http://localhost:4566 sqs list-queues`. *Se hace con `make status` y `make test-infra`, sin AWS CLI (bitácora D3).*

### Terraform (D1–D3)
- [x] `main.tf`: provider `aws` con `skip_credentials_validation`, `skip_requesting_account_id` y bloque `endpoints {}` hacia `http://localhost:4566` **solo si** `var.use_emulator`.
- [x] `variables.tf`: `use_emulator` (por defecto `true`), `region`, `db_password` y `lambda_zip_dir`.
- [x] `dynamodb.tf`: `t5-idempotency` (TTL en `expires_at`) y `t5-webhook-deliveries`.
- [x] `sqs.tf`: las dos colas con su DLQ y `redrive_policy` (`maxReceiveCount = 5`, visibilidad de 60 s).
- [x] `rds.tf`: `t5-payments-db` con PostgreSQL 16. Si Floci RDS no es alcanzable desde Lambda, usa el `postgres` del compose y pasa `DB_HOST=postgres`. Documenta la decisión en el README y avisa a P2 y P3 (solo cambia una variable de entorno). *Se usa el contenedor `postgres`; RDS solo con `use_emulator=false` (bitácora D1).*
- [x] `lambda.tf`: las 6 funciones de `resources.md` con su zip, variables de entorno y timeouts; event source mappings SQS → `ledger-worker` (con `function_response_types = ["ReportBatchItemFailures"]`) y SQS → `webhook-worker`; programación del `outbox-relay` (EventBridge rule si Floci la soporta; si no, `make relay` hace un bucle que invoca cada 60 s). *Floci la soporta; `ReportBatchItemFailures` también en webhook-worker (bitácora D7).*
- [x] `apigw.tf`: API REST, recursos `/v1/payments` y `/v1/payments/{payment_id}`, integración `AWS_PROXY` → `t5-payment-api` y stage `dev`.
- [x] `iam.tf`: rol por función con mínimo privilegio. En el emulador no se aplica, pero tiene que estar correcto para el Learner Lab (que usa `LabRole`; agrega `var.lab_role_arn` opcional).
- [x] `outputs.tf`: URL de la API, URLs de las colas y endpoint de la BD.

### Scripts (D2–D3)
- [x] `scripts/package_lambdas.sh`: por cada `src/<fn>/`, ejecuta `pip install -r requirements.txt -t build/<fn>`, copia `src/common/` y `src/<fn>/*.py`, y genera `build/<fn>.zip`. Debe ser **genérico**: no conoce la lógica.
- [x] `setup.sh`:
  1. Verifica las dependencias (docker, terraform, aws cli, python3).
  2. `docker compose up -d` y espera a que el endpoint de salud responda.
  3. Empaqueta.
  4. `terraform init && apply -auto-approve`.
  5. Aplica `contracts/schema.sql` con `psql` desde un contenedor.
  6. Escribe `.env.generated`.
  7. Imprime "listo" y el comando de demo.
- [x] `teardown.sh`: `terraform destroy` y `docker compose down -v`.
- [x] `Makefile`: `up`, `deploy`, `redeploy-fn FN=<nombre>` (reempaqueta y actualiza solo una función, para que P2 y P3 iteren rápido), `logs FN=`, `relay`, `demo` (llama a `client/demo.py`), `chaos-a|b|c` y `down`.
- [x] `README.md` del prototipo: requisitos, pasos 1-2-3, cómo ver logs, la consola `http://localhost:4566/_floci/ui`, problemas frecuentes y cómo desplegar en el Learner Lab (`use_emulator=false`).

### Chaos B: caída de AZ (D6)
- [x] `chaos/scenario_b.sh`: simula "perder la AZ-a" deteniendo los contenedores que representan esa zona (las Lambdas calientes y el Postgres primario si se modela así). Registra los errores y el tiempo hasta que el sistema vuelve a responder.
- [x] Análisis teórico basado en la D3 (que es la parte principal, porque una AZ no se emula en local): *Borrador en `04b-scenario-b.tex`; faltan las cifras [Measured] con el código real de P2/P3.*
  - Health check del ALB cada 10 s (Tabla 5 de la D3) y tiempo para marcar unhealthy.
  - Fargate redistribuye en las AZ que siguen vivas.
  - Aurora Multi-AZ promueve una réplica en menos de 30 s (NFR-06).
  - DynamoDB y SQS son regionales y replican en 3 AZ, así que su RPO es 0.
  - ElastiCache Multi-AZ.
  - NAT por AZ.
  - Riesgos de split-brain al recuperar la zona.
  - RPO y RTO por almacén.

## Cómo trabajar sin esperar a nadie
- Los `src/*/handler.py` ya son stubs hola-mundo. Con ellos despliegas y pruebas toda la infraestructura desde el D1.
- Para validar SQS y DynamoDB usa la AWS CLI directa. No necesitas a P2 ni a P3.

## Definición de hecho
- En un clon limpio, `./setup.sh` termina sin intervención en menos de 5 minutos y `curl -X POST $API_BASE_URL/v1/payments` responde (aunque sea el stub).
- `make redeploy-fn FN=payment_api` actualiza una función en menos de 30 s.
- `terraform plan -var use_emulator=false` es válido (no hace falta aplicarlo).

## Pruebas (`tests/p1_infra/`)
- Un script que verifique que existen las 6 funciones, las 4 colas, las 2 tablas, la API y la BD con el esquema aplicado (`\dt`).

## Informe
- **06 Revised Cloud Architecture:**
  - Diagrama de la D3 actualizado con las mejoras de resiliencia que salgan de A, B y C.
  - Cambios de sizing según lo aprendido.
  - Red (huecos detectados en B).
  - Infraestructura de datos (huecos de RTO y RPO detectados en C).
  - Correspondencia entre el prototipo y la producción (Lambda ↔ Fargate, SQS ↔ MSK, RDS ↔ Aurora).
- **08 Final Cost Breakdown:** parte del §10 de la D3. Incluye costo mensual inicial, costo a 20× y **delta de cada mejora de resiliencia** (por ejemplo Multi-AZ, réplicas, RDS Proxy), con cálculos para ambos valores de D1: 99.99 % (NFR-06, p. 24) y 99.999 % (WL-05, p. 25). El valor autoritativo sigue pendiente de confirmación.
- **04b Scenario B** con la plantilla de escenario (ver `00-overview.md` §8).

## Preguntas de defensa que debes dominar
¿Qué hace Floci y en qué se diferencia de AWS real? ¿Qué cambia con `use_emulator=false`? ¿Por qué cada Lambda tiene su rol IAM? ¿Qué pasa si se cae la AZ que tiene el writer de Aurora? ¿Cuánto cuesta pasar de una AZ a Multi-AZ y cómo cambia su costo-efectividad bajo los dos valores de D1 (99.99 % y 99.999 %)?
