# Delivery 4 — Closeout Plan Without AWS Access

## Confirmed scope and requirement deviation

Delivery~4 asks the team to deploy the representative payment workflow in AWS Academy
Learner Lab. This submission will not meet that deployment requirement: the team has no
AWS or AWS Academy account, and the project was exercised in Floci instead. The team
reported that the professor approved using Floci in place of Learner Lab. That approval
does not convert local emulator measurements into AWS results; the report must state the
deviation, identify the professor approval as team-reported, and distinguish local evidence
from unvalidated AWS behavior.

El equipo informó que el profesor aprobó el uso de Floci. No hay documento de evidencia
en el repositorio. Si más adelante se aporta una constancia, se archivará en
`delivery_4/evidence/` y se actualizará esta línea.

The SLA decision is **99.999% as the primary objective** (D1 WL-05, p. 25) and **99.99%
as the sensitivity case** (D1 NFR-06, p. 24). Keep this choice consistent throughout the
report.

## 1. Limitations and mitigations

### AWS Academy deployment

**Limitation:** No AWS/AWS Academy account is available. The Learner Lab deployment
requested by Delivery~4 was therefore not performed.

**Available substitute evidence:** Floci demo and scenario output, local PostgreSQL and
worker evidence, client tests, and retained chaos/load-test artifacts under
`delivery_4/evidence/`.

**Mitigation and reporting rule:** State the deviation and the team-reported professor
approval. Label every Floci result `[Measured, local]`; do not call it AWS validation or
AWS performance. Use D3 architecture values only when cited as `[D3 design]`, and official
AWS behavior only when verified from a source cited as `[AWS documentation]`. Describe
unmeasured AWS outcomes as “not measured in this prototype.”

### Resilience scenarios

- **A — application instance failure:** The local Lambda-container termination exercises
  application recovery and idempotent retry behavior, not production ALB/ECS task
  replacement. Cite the two separate local runs; leave AWS detection and recovery timing
  unmeasured.
- **B — Availability Zone failure:** The Floci event is a local simulation, not an AWS AZ
  outage. Its 9,495 ms baseline p95 is contaminated by probes falling on the wrong side of
  the script's failure-phase boundary; retain that caveat and do not use it as a healthy
  baseline.
- **C — database unavailability:** The injected local PostgreSQL outage exercises local
  API/queue recovery only. It does not establish Aurora failover, RDS Proxy behavior, or
  AWS RPO.

**Mitigation and reporting rule:** Use the existing run evidence for observed local effects.
For each AWS-only cell that cannot be supported by D3 or verified official documentation,
write: “Not covered by the prototype; to be validated with AWS Fault Injection Service /
a Learner Lab deployment.” Record each such cell in `delivery_4/evidence/STATUS.md`.

### Saturation testing

The authorized local sequence stopped before its third 40 req/s run and the 80 req/s step;
the warm-up criteria were not met at the higher step. Existing CSVs, logs, Docker stats,
and status snapshots are retained. They show exploratory local degradation, not a
reproducible saturation threshold or AWS capacity. Do not start containers or rerun load
tests without the user's explicit approval. If another local run is approved, isolate it,
capture before/after `docker stats` and `make status`, and stop and remove only the
test-created containers when complete.

## 2. Future validation plan

These are future experiments, not blockers to finishing this no-AWS submission. Run them
only if an approved AWS/Learner Lab environment becomes available and the owner authorizes
the test.

| Scenario | Tool and observations | Success criterion |
|---|---|---|
| A — application task failure | Learner Lab deployment; CloudWatch/ECS/ALB events, client timestamps, API and database records. Use an approved task-stop/failure mechanism. | Report detection and recovery durations from correlated timestamps; requests recover according to the agreed retry policy; no duplicate payment or ledger effect; compare measured results with approved D1/SLA targets. |
| B — AZ impairment | AWS Fault Injection Service or an approved Learner Lab experiment; ARC zonal shift where available; ALB/ECS/Aurora/Proxy/queue events and client probes. | Record the affected services and capacity; verify the D3 N−1 design assumptions against observed behavior; confirm committed-payment integrity and duplicate-free processing; report measured recovery and any unavailable service behavior. |
| C — database outage | AWS Fault Injection Service or an approved Learner Lab database failover experiment; CloudWatch/RDS events, application logs, queue depth, and before/after data checks. | Measure outage and reconnection times; verify committed records and ledger effects; state observed RPO and rejected/retried writes; compare only with explicitly approved RTO/RPO targets. |

If a tool or failure action is unavailable in Learner Lab, record the exact limitation rather
than substituting an unsupported claim. Keep all observations tied to timestamps and a
correlation/trace identifier.

## 3. Remaining closeout work executable without AWS

| Owner | Task | Output evidence | Closure criterion |
|---|---|---|---|
| P4 | Reconcile the report with Delivery~4 and the approved Floci deviation. Keep all local measurements labeled `[Measured, local]`; retain the 99.999% primary SLA and 99.99% sensitivity case. | Updated report and `evidence/STATUS.md`. | No unsupported AWS claim or unresolved internal marker remains; every required section is present and the deviation is explicit. |
| P4 | Rebuild and inspect the report after content is stable. Keep LaTeX output outside the repository. | `group5_delivery4.pdf`, compile log, warning/reference counts in `STATUS.md`. | Two-pass `latexmk` succeeds, references resolve, the PDF text contains no internal markers, and layout is reviewed. |
| P4 | Reconcile scenario tables and the quantitative analysis against retained evidence and D1/D3 sources. | Evidence citations in the report and a requirement-to-section checklist in `STATUS.md`. | Each numerical statement has exactly one applicable provenance label and source; unsupported AWS cells are explicitly limited. |
| P1 | Review the cloud architecture, D3-derived capacity/topology statements, health-check/retry proposals, RTO/RPO gaps, and cost baseline. | Owner comments or approved corrections recorded in `STATUS.md`; cited D3 files/sections. | All D3 claims are source-backed; unavailable AWS outcomes remain labeled unmeasured. |
| P2 | Review the application architecture, Scenario A interpretation, and fraud-scoring fallback/fail-open description. | Owner comments or approved corrections; issue draft retained if policy needs a decision. | Fallback is never described as successful scoring, and the policy/risks are accurately stated. |
| P3 | Review outbox, queues, workers, deduplication, Scenario C interpretation, and communication architecture. | Owner comments or approved corrections recorded in `STATUS.md`. | Local evidence is accurately described and no AWS database/queue behavior is implied. |
| P1 cost owner | Supply existing D3 calculator exports, itemized assumptions, or other repository-available source data; if unavailable, identify the missing inputs. | Source files/links and calculation notes, or a documented limitation in `STATUS.md`. | Initial and 20x D3 totals are cited; resilience deltas are calculated only when supported, otherwise shown as “not quantified” with the requested inputs and owner. |
| P4 | Complete repository and submission checks without Git write operations. | Updated README files, report PDF, repository-link field left for the user if not supplied. | Instructions reproduce the documented local workflow; no invented repository URL, tag, or submission receipt appears. |

**Not an authorized task in this closeout:** Terraform plan/apply, infrastructure setup,
Docker stack startup, chaos scenarios, saturation tests, Git writes, or creating the final
tag. Ask the user before any of these operations.

## 4. Owner review map

- **P1:** revised cloud architecture and D3 design/cost claims.
- **P2:** application and fraud-scoring fallback/fail-open statements.
- **P3:** revised communication architecture and asynchronous recovery claims.
- **P4:** report consistency, evidence labels, PDF build, and repository instructions.

The current local evidence and blockers remain tracked in
[`evidence/STATUS.md`](./evidence/STATUS.md).
