# Prototype: UC-01 Make a Payment (vertical slice)

> **Owner: P1.** This file is a skeleton. P1 completes it with the exact, reproducible steps (see `delivery_4/plan/P1-infraestructura.md`).

The vertical slice runs locally on the **Floci** AWS emulator (`floci/floci`, pinned version), and can be deployed to AWS Academy by setting `use_emulator=false`.

```
Client → API Gateway → λ payment-api ──► DynamoDB (idempotency) + PostgreSQL (payments + outbox)
                                     └─► SQS payment-events ──► λ ledger-worker ──► PostgreSQL (ledger)
                                                                   └─► SQS notifications ──► λ webhook-worker
```

## Layout

| Path | Content | Owner |
|---|---|---|
| `contracts/` | API, event, schema and resource-name contracts (frozen on Day 0) | All |
| `infrastructure/` | Terraform (`use_emulator` toggle) | P1 |
| `docker-compose.yml`, `setup.sh`, `teardown.sh`, `Makefile`, `scripts/` | Local environment and provisioning | P1 |
| `src/payment_api`, `src/fraud_scoring`, `src/bank_sim`, `src/common` | Synchronous path | P2 |
| `src/outbox_relay`, `src/ledger_worker`, `src/webhook_worker` | Asynchronous path | P3 |
| `client/` | Demo, scenario tests, load test, mock server | P4 |
| `chaos/` | Failure scenarios A (P2), B (P1), C (P3), runner (P4) | — |
| `tests/` | One subfolder per owner | — |

## Quick start (target, to be completed by P1)

```bash
cd prototype
./setup.sh          # starts Floci and Postgres, packages the Lambdas, runs terraform apply, loads the schema
make demo           # runs the full end-to-end flow
./teardown.sh
```

## Requirements
Docker, Terraform ≥ 1.6, AWS CLI v2, Python 3.12.
