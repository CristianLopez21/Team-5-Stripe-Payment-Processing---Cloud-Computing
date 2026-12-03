# Team 5 — Stripe Payment Processing

Cloud Computing course project, Universidad Distrital Francisco José de Caldas (2026-III).
The team designed a Stripe-like payment platform from requirements to a cloud architecture, and
validated its critical workflow with a working vertical-slice prototype.

## Team members
* Cristian Santiago Lopez Cadena - 20222020027
* Xiomara Salomé Arias Arias - 20222020028
* Juan Diego Grajales Castillo - 20221020128
* Arlo Nicolás Ocampo Gallego - 20221020104

## Project summary

| Delivery | Report | Content |
|---|---|---|
| 1 — Requirements & workload | [`delivery_1/group5_delivery1.pdf`](delivery_1/group5_delivery1.pdf) | Actors, use cases, 14 functional requirements, NFRs (p95 < 500 ms, RPO = 0, 99.99 %/99.999 %), workload model: 20.83 M req/h average, 98.62 M req/h peak |
| 2 — Software architecture | [`delivery_2/group5_Delivery2.pdf`](delivery_2/group5_Delivery2.pdf) | Cloud-independent services, data ownership (DS-01…DS-13), transactional outbox, double-entry ledger, idempotency, sync/async communication, ADRs |
| 3 — Cloud architecture & scalability | [`delivery_3/group5_delivery_3.pdf`](delivery_3/group5_delivery_3.pdf) | AWS regional cells over three AZs, ECS Fargate, Aurora PostgreSQL + RDS Proxy, DynamoDB, MSK + SQS, security, operations, 20× growth, cost (USD 418,921.92/month initial, USD 6,595,033.10 at 20×) |
| 4 — Prototype & resilience | [`delivery_4/group5_delivery4.pdf`](delivery_4/group5_delivery4.pdf) · [prototype report](delivery_4/prototype_report/group5_prototype_report.pdf) | UC-01 vertical slice, failure scenarios A/B/C, revised architecture and ADRs, quantitative analysis |
| Final delivery | [Integrated project report](final_delivery/group5_final_report.pdf) | Definitive revised architecture, prototype validation, resilience, scalability, cost estimates, and conclusions |

## The prototype

[`prototype/`](prototype/) implements **UC-01 Make a Payment** end to end:

![Prototype slice on Floci, drawn with the AWS Architecture Icons](delivery_4/diagrams/prototype_slice.png)

AWS Academy Learner Lab access was not made available to the team, so the prototype runs on the
[Floci](https://github.com/floci-io/floci) AWS emulator with the same Terraform that targets AWS
(`use_emulator=false`). All measurements in the report are labeled as local.

### Quick start

Requirements: Docker Engine with Compose v2, Python 3.10+, `curl`, `zip`, `make`. Terraform and
the AWS CLI are optional (Terraform runs in Docker when it is not installed).

```bash
cd prototype
./setup.sh          # starts Floci, PostgreSQL and the webhook receiver; deploys 42 resources
make test-infra     # checks every resource of the contract
make demo           # one payment followed through outbox, ledger and webhook
make dashboard      # web dashboard on http://127.0.0.1:8090
./teardown.sh       # removes everything
```

**Documentation.** [`docs/en/`](docs/en/README.md) explains the whole project with architecture
diagrams, every functional case with its command and expected output, the failure scenarios and
their results, and the user guide of the dashboard.

**Presentation.** [`presentation/`](presentation/README.md) holds the final presentation (11 slides
focused on the architecture and the prototype, four short parts, one per team member) with its
speaker notes. The step-by-step local demo is in [`docs/en/09-local-demo.md`](docs/en/09-local-demo.md).

Full instructions, the test client, chaos scenarios and troubleshooting are in
[`prototype/README.md`](prototype/README.md).

## Repository structure

| Path | Content |
|---|---|
| `delivery_1/` … `delivery_3/` | Reports and diagrams of Deliveries 1–3 |
| `delivery_4/` | Delivery 4 report, prototype report, AWS-icon diagrams, and local resilience and test evidence |
| `final_delivery/` | Definitive integrated project report and its [README](final_delivery/README.md) |
| `prototype/` | Terraform, Lambda source, contracts, test client, chaos scenarios, tests, dashboard |
| `docs/en/` | Project documentation: architecture, how to run, cases, results, dashboard, demo and presentation guides |
| `docs/es/` | Internal team copy of the documentation, in Spanish |
| `presentation/` | Final presentation with speaker notes |

The final state of the project is tagged `v1.0-final`.
