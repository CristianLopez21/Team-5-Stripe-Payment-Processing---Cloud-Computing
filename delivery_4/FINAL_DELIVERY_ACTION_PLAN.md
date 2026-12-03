# Delivery 4 — Finalization and Submission Action Plan

This checklist maps the remaining work to the requirements in
[Delivery_4.pdf](./Delivery_4.pdf). The report and local evidence are substantially
complete, but the prototype ran in Floci rather than AWS Academy. Treat all Floci
measurements as local-only; do not present them as AWS results.

The current status and known limitations are recorded in
[evidence/STATUS.md](./evidence/STATUS.md). The report source is in
[report/](./report/), and the production Learner Lab instructions are in
[../prototype/README.md](../prototype/README.md).

## 1. Complete the AWS Academy vertical slice

**Requirement:** Delivery 4, pp. 2, 6–7: deploy the representative workflow in AWS
Academy Learner Lab; provide infrastructure-as-code, setup instructions, a reproducible
client, and evidence of the complete request-to-worker path.

**Status:** The existing end-to-end prototype and client tests ran against Floci. No AWS
Academy account was available for that run, so there is no real-AWS deployment evidence.

**Actions**

1. **P1 / deployment owner:** obtain an active Learner Lab account and confirm which
   services and quotas it permits. Do not copy Floci endpoints or emulator-only settings
   into the AWS deployment.
2. Deploy the existing Terraform with `use_emulator=false`, following `prototype/README.md`
   §7. Record the Terraform output, region, deployed resources, and any limits encountered.
3. From a clean checkout, follow only the README instructions. Run the setup, client demo,
   and focused tests. Verify the API response, persisted payment, published event, worker
   result, and webhook delivery in AWS logs and service state.
4. Save redacted terminal output and console screenshots under `delivery_4/evidence/`.
   Exclude credentials, account identifiers that should remain private, and customer data.
5. If Learner Lab blocks a required resource, record the exact service, error, and
   workaround or limitation. Do not label the Floci run as satisfying real-AWS validation.

**Exit evidence:** reproducible setup instructions, successful AWS end-to-end output, and
resource/log evidence tied to the same payment trace.

## 2. Validate the three resilience scenarios in AWS

**Requirement:** Delivery 4, pp. 3–5: for A, B, and C, explain detection, failover,
recovery, data loss/RPO, user impact, and cost-effectiveness. Give mechanisms and measured
or defensibly estimated timings; do not write only “automatic failover.”

### A — One application instance fails

**Current evidence:** A Lambda container was terminated in Floci. Production uses the
Delivery 3 ECS/Fargate and ALB design, so local restart timings do not establish ALB
detection or ECS replacement times.

**Actions — P2 application owner and P1 infrastructure owner**

1. Exercise one production-equivalent Fargate task failure in an approved test environment.
2. Capture the task health transition, ALB target health/routing, ECS replacement events,
   client retries, and request outcomes with correlated timestamps.
3. Verify idempotency and in-flight request behavior in the database and queue. Report
   lost/duplicated effects and user-visible errors or retries.
4. Compare measured detection and recovery against the proposed health-check and retry
   policies. If AWS testing is unavailable, retain the design mechanism and clearly label
   timing as unmeasured.

### B — One Availability Zone is unavailable

**Current evidence:** Scenario B is a local Floci simulation, not an AWS AZ outage. Its
baseline p95 is explicitly marked contaminated; it is not a healthy baseline.

**Actions — P1 infrastructure owner**

1. Use AWS Fault Injection Service or an approved equivalent game day to exercise only
   supported failure actions in a disposable, approved environment.
2. Capture the failure trigger, ARC zonal-shift operator action if applicable, ALB target
   behavior, ECS capacity in surviving AZs, database/proxy behavior, queue behavior, and
   recovery/rebalancing.
3. For each data store, document the configured replication/failover behavior and measured
   or sourced RPO. Check for duplicate processing, split-brain symptoms, or unprocessed work.
4. Record event timestamps, requests and errors, degraded capacity, and recovery duration.
   Keep unsupported AWS-service behaviors labeled “not covered” until tested.

### C — Database unavailable for 2–5 minutes

**Current evidence:** The database outage was injected against local PostgreSQL. It does
not establish Aurora Multi-AZ failover, RDS Proxy reconnection, or AWS RPO.

**Actions — P1 infrastructure owner and P3 data/worker owner**

1. In an approved AWS environment, test the planned Aurora failover or an approved
   database-unavailability experiment for the specified 2–5 minute window.
2. Capture application connection errors/timeouts, health behavior, RDS Proxy reconnection,
   in-flight transactions, API responses, queue depth, retries, and recovery timestamps.
3. Verify committed records and ledger effects before and after recovery; state the observed
   RPO and whether writes were rejected, retried, or queued.
4. Report user impact and any manual action. Do not infer Aurora behavior from the local
   PostgreSQL result.

**Cost-effectiveness for A/B/C:** retain the report's 99.999% primary SLA and 99.99%
sensitivity case. Compare each proposed resilience option against both budgets using
verified cost inputs and measured or explicitly unmeasured recovery behavior.

## 3. Obtain owner validation for the revised architectures

**Requirement:** Delivery 4, pp. 4–5: revise software and cloud architecture, including
service/data/communication decisions, ADRs, compute sizing, networking, and RTO/RPO gaps.

1. **P2:** review the revised service definitions, idempotency and fallback behavior,
   synchronous/asynchronous boundaries, and the relevant ADRs. Confirm the fail-open
   fraud-scoring decision and its risk controls.
2. **P3:** review the outbox, queues, workers, retry/deduplication behavior, database
   recovery claims, and the revised communication flow.
3. **P1:** validate the three-AZ topology, ARC zonal shift, retries, RDS Proxy, health-check
   tuning, compute sizing, networking, and RTO/RPO gaps against the D3 design and available
   AWS evidence.
4. Put owner-approved changes in the corresponding delivery architecture documents and
   keep unvalidated assumptions visibly identified.

## 4. Close quantitative analysis and cost estimates

**Requirement:** Delivery 4, pp. 5 and 8: consolidate normal, peak, 20×, A/B/C figures;
show degraded capacity and impact; update initial and 20× monthly costs, including
resilience deltas.

1. **P1 / D3 cost owner:** provide the itemized Pricing Calculator exports or equivalent
   documented inputs for initial and 20× workloads, including region, service quantities,
   and assumptions.
2. Reconcile the D3 baseline with resources already included in that design (for example
   Multi-AZ, RDS Proxy, and N−1 headroom). Calculate deltas for each newly adopted change;
   distinguish included, additional, and not quantifiable resources.
3. Recalculate both monthly totals and show the cost delta for resilience improvements.
   The assignment states that Multi-AZ adds 2× instance cost; apply that only to the
   appropriate documented baseline and resources, not as a blanket multiplier.
4. Update the report's quantitative table only with D1/D3 sources or measured AWS
   evidence. Keep Floci p95 values labeled local and do not extrapolate them to production.

## 5. Finish evidence, report, and repository submission

**Requirement:** Delivery 4, pp. 6–7: a single English PDF named
`group5_delivery4.pdf`, prototype evidence, complete repository instructions, repository
link, and final tag `v1.0-final`.

1. Add AWS console screenshots and terminal excerpts from the validated deployment, with
   secrets and sensitive identifiers removed.
2. Rebuild the PDF after evidence and owner-approved revisions. Check page layout,
   references, figures, quantitative values, and that no internal TODO/review markers
   appear in the rendered PDF.
3. Verify the root and Delivery 4 README instructions from a clean checkout. Confirm the
   Learner Lab path and report-generation command. Keep generated LaTeX build files outside
   the repository or covered by an approved ignore rule.
4. Fill `\repourl{}` with the actual repository URL; do not invent it.
5. After AWS evidence, cost inputs, and owner reviews are complete, publish the approved
   final state on the agreed non-`main` branch. Create `v1.0-final` only on the final
   delivery commit, then submit the PDF through the course platform and prepare each
   member to defend the whole architecture.

## Known blockers — do not present as completed

- No real AWS Academy deployment or AWS failure-injection results are in the current
  evidence set.
- The authorized local saturation sequence stopped before the third 40 req/s run and the
  80 req/s step; it did not establish a reproducible saturation threshold.
- AWS recovery timings, RPOs, and service-specific AZ behavior remain unvalidated.
- The repository has no itemized Pricing Calculator export to calculate resilience deltas.
- P1/P2/P3 lessons and architecture changes still require the respective owner reviews.
- `make test-infra` requires the local Floci/PostgreSQL/webhook stack to be available;
  those containers were left stopped after the prior test sequence.
