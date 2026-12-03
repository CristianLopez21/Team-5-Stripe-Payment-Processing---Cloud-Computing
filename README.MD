# Team 5 — Stripe Payment Processing

Cloud Computing project, Universidad Distrital Francisco José de Caldas. The project
designs and prototypes an idempotent payment-processing platform with a transactional
outbox, asynchronous ledger processing, and webhook notifications.

## Deliveries

- [`delivery_1/`](delivery_1/) — requirements and workload model.
- [`delivery_2/`](delivery_2/) — software architecture.
- [`delivery_3/`](delivery_3/) — AWS cloud architecture, capacity plan, and cost estimates.
- [`delivery_4/`](delivery_4/) — Floci prototype, resilience evidence, and final architecture report.
- [`prototype/`](prototype/) — local implementation of the UC-01 payment vertical slice.

## Run the local prototype

Requirements: Docker Desktop/Engine, Terraform, AWS CLI, Python 3, and the dependencies
documented in [`prototype/README.md`](prototype/README.md). From `prototype/`:

```bash
./setup.sh
make test-infra
make demo
```

The local emulator is Floci; its results are not AWS measurements. See the prototype
README for setup, troubleshooting, Learner Lab deployment, tests, and teardown details.
The client uses the generated `API_BASE_URL` and does not hard-code the endpoint.

## Delivery 4 report

The report source is [`delivery_4/report/main.tex`](delivery_4/report/main.tex), with
supporting figures and local test records under [`delivery_4/evidence/`](delivery_4/evidence/).
See the [Delivery 4 report guide](delivery_4/README.md) for build instructions, the
`group5_delivery4.pdf` output name, and evidence limitations.
