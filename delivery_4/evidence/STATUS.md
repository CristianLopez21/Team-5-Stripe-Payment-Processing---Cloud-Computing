# Delivery 4 — evidence index and limits

All evidence was produced on the local Floci emulator (Floci 2.5.0, PostgreSQL 16 in Docker,
one Linux host). AWS Academy access was not made available to the team, so none of it is an AWS
measurement. The report labels every local value as **[Measured]**.

## Index

| Evidence | Path | Report section |
|---|---|---|
| End-to-end demo (payment → outbox → ledger → webhook) | `p4-live-demo*.txt` | 3 |
| Functional scenarios against the live API | `p4-live-scenarios.txt` | 3 |
| Client contract tests against the mock | `p4-mock-scenarios.txt` | 3 |
| Load steps at 2, 5, 10 req/s (warmed) | `loadtest-*.csv`, `loadtest-stage-*.txt` | 3, 10 |
| Saturation attempt at 20 and 40 req/s | `saturation-20261202-1929/` | 3, 10 |
| Latency figure and its generator (provenance-verified CSVs only) | `figures/load-latency.png`, `figures/plot_latency.py` | 3 |
| Terraform validation in AWS mode (`use_emulator=false`, no credentials) | `terraform-validate.txt` | 2 |
| Scenario A — instance failure (runs 1 and 2) | `chaos-a/` | 4, 10 |
| Scenario B — AZ failure simulation | `chaos-b/20261202-171423/` | 5, 10 |
| Scenario C — database outage | `chaos-c/20261202-171846/` | 6, 10 |
| Webhook retry window with a failing seller endpoint | `webhook-retry/20261202-221203/` | 8 (ADR-D4-05) |
| Fraud-scoring cold-start fallback | `fraud-scoring-*.log`, `issue-draft-p2-fraud-fail-open.md` | 12 |
| Floci console | `screenshots/floci-console.png` | 3 |

## Known limits

- **Scenario B** is modeled locally by killing the warm Lambda containers and stopping
  PostgreSQL. It does not exercise ALB, ARC or Aurora behavior. Its baseline p95 (9,495 ms) is
  contaminated by three probes that started after the fault, so it is not reported as a
  healthy baseline.
- **Percentile methods.** Scenario B computes p95 as `sorted(xs)[int(0.95*n)-1]`, while
  `client/loadtest.py` uses nearest rank (`ceil(0.95*n)-1`). On the same 24 baseline values they
  give 9,495 ms and 10,002 ms; the report keeps both and notes they are not directly comparable.
- **Floci approval.** The team reported that the professor approved using Floci; no documentary
  evidence of that approval is stored in the repository.
- **Saturation.** The 40 req/s runs degraded (41 % and 98 % errors) and the local services
  stopped during the sequence, so the third 40 req/s run and the 80 req/s step were not run.
  The results show where the single host saturates, not a capacity of the design.
- **Webhook retry.** Floci redelivers on the queue's 60 s visibility timeout and does not apply
  the per-message visibility the worker sets, so the local run shows the five attempts and the
  DLQ hand-off but not the exact backoff schedule (covered by unit tests).
- **Raw outputs** of `chaos-b/`, the saturation status snapshots and the fraud-scoring worker logs were
  produced before the scripts were translated, so their labels were printed in Spanish. Only those
  labels were later translated to English; every value, timestamp and count is unchanged.
