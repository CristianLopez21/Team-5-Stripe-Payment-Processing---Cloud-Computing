# Project documentation · Team 5 · Stripe-like payments

This folder is the **documentation of the project**: what was designed in deliveries 1 to 4, how the
prototype is built, how to run it, how to demonstrate each case and how to read the results. The
official reports remain the PDFs of each delivery; this documentation is the practical guide to run,
demonstrate and defend the work.

| # | Document | What it is for |
|---|---|---|
| 1 | [Overview](01-overview.md) | The problem, the team and the D1 → D4 journey with its key figures. |
| 2 | [Architecture](02-architecture.md) | Diagrams: services (D2), AWS cloud (D3), prototype, sequence of a payment, asynchronous flow, idempotency and data model. |
| 3 | [Installation and execution](03-installation.md) | Requirements, bringing the environment up and down, checking that everything works and troubleshooting. |
| 4 | [Cases and demos](04-cases-and-demos.md) | Each functional case with the command, the expected response and how to check it in the database, the queues, the logs and the dashboard. |
| 5 | [Resilience and results](05-resilience-and-results.md) | Failure scenarios A, B and C, load tests, SLA error budget and costs. |
| 6 | [Dashboard](06-dashboard.md) | Manual of the web interface (`make dashboard`), tab by tab. |
| 7 | [Demo and defense guide](07-demo-and-defense-guide.md) | 10-minute demo script and frequently asked questions with their answers. |
| 8 | [Execution and presentation guide](08-execution-and-presentation-guide.md) | Preparing the environment, opening the Floci console and the dashboard, and showing a live payment. |
| 9 | [Running the demo locally, step by step](09-local-demo.md) | From Docker and `setup.sh` to the demo script, tests, load, failure scenarios, shutdown and troubleshooting. |

## Quick path

```bash
cd prototype
./setup.sh            # starts Floci, PostgreSQL and the webhook receiver; deploys 42 resources (~2-3 min)
make dashboard        # opens http://127.0.0.1:8090 in the browser
#   Cases → "Run all"             14 contract cases against the real API
#   Run → Scenario A/B/C          failure tests with fresh evidence
./teardown.sh         # when you are done, removes everything
```

![Dashboard overview](../img/01-overview.png)

## Where everything lives in the repository

| Path | Contents |
|---|---|
| `delivery_1/` … `delivery_3/` | PDF reports and diagrams of deliveries 1 to 3. |
| `delivery_4/group5_delivery4.pdf` | Final report (LaTeX source in `delivery_4/report/`). |
| `delivery_4/group5_prototype_report.pdf` | Prototype report: build history, implementation, tests and results with charts (source in `delivery_4/prototype_report/`). |
| `delivery_4/diagrams/` | Cloud diagrams drawn with the AWS Architecture Icons and their generator. |
| `delivery_4/evidence/` | Raw evidence: demo, scenarios, load, chaos A/B/C, webhook retries. Index in `STATUS.md`. |
| `prototype/` | The prototype: Terraform, Lambda code, contracts, client, chaos, tests and dashboard. |
| `prototype/contracts/` | Frozen contracts (v1.0): OpenAPI, events, SQL schema, DynamoDB tables, resource names. |
| `docs/` | This documentation. |

> **Environment constraint.** The course did not enable AWS Academy for the team, so the prototype
> runs on the [Floci](https://github.com/floci-io/floci) emulator. The same Terraform has an AWS mode
> (`use_emulator=false`). All measured figures are local: they validate **behavior**
> (idempotency, recovery, integrity), not production capacity or latency.
