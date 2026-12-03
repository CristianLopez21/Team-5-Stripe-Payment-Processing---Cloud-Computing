# Delivery 4: Prototype, Resilience and Final Architecture

This delivery documents the payment-processing vertical slice, its client and tests,
Floci-based local integration and failure experiments, and the proposed AWS production
architecture. The report source is `report/main.tex`; the final PDF is named
`group5_delivery4.pdf`.

## Prototype and client

The prototype implements UC-01 payment creation and retrieval. The client, scenarios, and
standard-library mock live in `../prototype/client/`; the asynchronous load generator uses
`httpx` from that directory's virtual environment. From `prototype/`:

```bash
client/.venv/bin/python -m unittest discover -s tests/p4_client -v
make test-infra
make demo
```

`API_BASE_URL` is read from the generated environment. Floci measurements are local results,
not AWS performance or availability claims. For a production-like deployment, see
`../prototype/README.md` §7 and its Learner Lab instructions (`use_emulator=false`).

For opening the Floci console, running the live payment demo, shutting down the local
services, and preparing a presentation, see the
[execution and presentation guide](./GUIA_EJECUCION_Y_EXPOSICION.md).

## Evidence

`evidence/` contains the Scenario A/B/C records, demo and scenario output, load-test CSVs,
the saturation investigation, and `STATUS.md`. The saturation investigation reached
20/40 req/s but did not complete three valid warmed runs at 40 req/s or the 80 req/s step;
services stopped during the test window. The evidence and limits are described in the report.
Optional Floci console screenshots can be placed in `evidence/screenshots/`.

The final report uses the team's decision of 99.999% as the primary availability target and
99.99% as a sensitivity case. D1/D3 capacity and cost figures are design inputs; prototype
measurements are explicitly labeled as local. The incremental cost of additional resilience
options is not quantified where the repository has no itemized source.

## Finalization action plan

The remaining AWS validation, owner reviews, cost inputs, and submission steps are tracked in
[FINAL_DELIVERY_ACTION_PLAN.md](./FINAL_DELIVERY_ACTION_PLAN.md).

## Build the report

With `pdflatex` and `latexmk` installed, run from `report/`:

```bash
latexmk -pdf -interaction=nonstopmode -halt-on-error -file-line-error \
  -jobname=group5_delivery4 -outdir=/tmp/d4-latex-final main.tex
```

The output is `/tmp/d4-latex-final/group5_delivery4.pdf`; build files are kept outside the
repository. The repository does not currently ignore TeX build artifacts in the report path.
