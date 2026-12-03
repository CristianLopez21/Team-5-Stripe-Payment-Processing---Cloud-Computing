# Delivery 4: Prototype, Resilience and Final Architecture

Final report: [`group5_delivery4.pdf`](group5_delivery4.pdf) (LaTeX source in [`report/`](report/)).
Prototype report: [`group5_prototype_report.pdf`](group5_prototype_report.pdf) (LaTeX source and chart generator in [`prototype_report/`](prototype_report/)).
Cloud diagrams with the AWS Architecture Icons: [`diagrams/`](diagrams/README.md).

The delivery implements UC-01 Make a Payment as a vertical slice, analyzes three failure
scenarios, and revises the software and cloud architectures of Deliveries 2 and 3.

**Environment constraint.** AWS Academy Learner Lab access was not made available to the team.
The prototype therefore runs on the Floci AWS emulator; the same Terraform deploys to AWS with
`use_emulator=false` (see [`../prototype/README.md`](../prototype/README.md) §7). Every
measured value in the report is marked as local and is never presented as an AWS benchmark.

## Team members

| Name | Student ID |
|---|---|
| Juan Diego Grajales Castillo | 20221020128 |
| Xiomara Salomé Arias Arias | 20222020028 |
| Cristian Santiago Lopez Cadena | 20222020027 |
| Arlo Nicolás Ocampo Gallego | 20221020104 |

## Contents

| Path | Content |
|---|---|
| `group5_delivery4.pdf` | Final integrated report |
| `group5_prototype_report.pdf` | Prototype report (history, implementation, tests, results) |
| `report/` | LaTeX source, one file per section |
| `evidence/` | Raw evidence: demo and scenario output, load tests, chaos A/B/C, webhook retry run, Floci screenshot |
| `evidence/STATUS.md` | Index of the evidence and its known limits |
| `evidence/terraform-validate.txt` | `terraform validate` in AWS mode (`use_emulator=false`), without credentials |
| `plan/` | Internal team work plan (Spanish) |
| `Delivery_4.pdf` | Assignment statement |

## Reproduce the evidence

From `prototype/` (see its README for requirements):

```bash
./setup.sh
make test-infra
make demo                                    # end-to-end flow
set -a; source .env.generated; set +a
python3 client/scenarios.py                  # functional scenarios
make chaos-a; make chaos-b; make chaos-c     # failure scenarios; output under delivery_4/evidence/
```

## Build the report

With `pdflatex` and `latexmk` installed, from `report/`:

```bash
latexmk -pdf -interaction=nonstopmode -halt-on-error -jobname=group5_delivery4 \
  -outdir=/tmp/d4-latex main.tex
cp /tmp/d4-latex/group5_delivery4.pdf ../group5_delivery4.pdf
```

Build files stay outside the repository.

## Key decisions

- **Availability target.** Delivery 1 states 99.99 % (NFR-06) and 99.999 % (WL-05). The report
  uses 99.999 % as the primary target and 99.99 % as the sensitivity case.
- **Prototype simplifications** (ADR-D4-01 to ADR-D4-05): Lambda instead of Fargate, one
  PostgreSQL instance instead of sharded Aurora, SQS instead of MSK, a scheduled outbox relay
  instead of Debezium, and a minutes-long webhook retry window instead of 72 hours.
