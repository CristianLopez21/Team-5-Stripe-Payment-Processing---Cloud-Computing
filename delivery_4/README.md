# Delivery 4: Prototype, Resilience & Final Architecture

## Overview

Delivery 4 validates the critical payment workflow as a local vertical-slice prototype, analyzes its behavior under selected failures, and uses the findings to revise the project's software and cloud architecture. Its scope is UC-01, **Make a Payment**; it is not a complete implementation of every use case or a production deployment.

## Objectives

- Implement and demonstrate UC-01 from payment request through ledger posting and seller notification.
- Exercise idempotency, the transactional outbox, ledger deduplication, and webhook delivery.
- Observe recovery behavior in three controlled local failure scenarios.
- Record implementation findings and relate them to the proposed production architecture and cost analysis.

## Prototype

The client sends a payment request through the emulated API Gateway to `payment-api`. The API validates the request, checks idempotency in DynamoDB, calls the fraud-scoring and bank-simulation Lambdas, and stores the payment and outbox event together in PostgreSQL. It publishes the event to SQS; a scheduled outbox relay can recover unpublished events. The `ledger-worker` records the double-entry ledger and sends a notification to another SQS queue. The `webhook-worker` delivers a signed webhook and records delivery attempts in DynamoDB.

The six Lambda functions are `payment-api`, `fraud-scoring`, `bank-sim`, `outbox-relay`, `ledger-worker`, and `webhook-worker`. Floci locally emulates the AWS-facing API Gateway, Lambda, DynamoDB, SQS, and EventBridge resources. PostgreSQL and the test webhook receiver run in Docker containers. The results below are local prototype evidence, not measurements of AWS availability, capacity, or resilience.

## Resilience Analysis

- **Scenario A — application instance failure:** terminates a warm payment API Lambda container while requests are in flight; observes client retries and idempotent recovery.
- **Scenario B — Availability Zone failure simulation:** terminates warm Lambda containers and stops the local PostgreSQL container to model an AZ disruption. It does not exercise an AWS AZ, ALB, ARC, or Aurora failover.
- **Scenario C — database outage:** stops the local PostgreSQL container during payment traffic, then observes request outcomes and asynchronous backlog recovery.

Scenario measurements were collected on Floci and a single local host. Production AWS behavior and capacity remain design projections; they were not verified by these experiments.

## Directory Structure

```text
delivery_4/
├── README.md
├── group5_delivery4.pdf
├── diagrams/
├── evidence/
│   ├── STATUS.md
│   ├── chaos-a/, chaos-b/, chaos-c/
│   ├── webhook-retry/
│   ├── load-test outputs and summaries
│   └── demo, fraud fallback, Terraform validation, and Floci console evidence
└── prototype_report/
    └── group5_prototype_report.pdf
```

## Deliverables

- [Delivery 4 report](group5_delivery4.pdf)
- [Prototype report](prototype_report/group5_prototype_report.pdf)
- [Diagram catalog and regeneration details](diagrams/README.md), including the [prototype slice](diagrams/prototype_slice.png), [revised architecture](diagrams/revised_architecture.png), and [D3-to-prototype mapping](diagrams/d3_to_prototype.png).
- **Architecture Decision Records:** ADR-D4-01 through ADR-D4-05 are documented in the final report, covering the prototype substitutions and retry-window revision.
- [Evidence index and limitations](evidence/STATUS.md), with the [Scenario A](evidence/chaos-a/) runs, [Scenario B](evidence/chaos-b/20261202-171423/), [Scenario C](evidence/chaos-c/20261202-171846/), [webhook retry evidence](evidence/webhook-retry/20261202-221203/), [live demo output](evidence/p4-live-demo-after-setup.txt), and [Terraform validation output](evidence/terraform-validate.txt).

## Prototype Execution

For requirements, setup, execution, tests, and troubleshooting, see the [prototype README](../prototype/README.md). This README does not duplicate those instructions.

## Final Delivery

The definitive, revised report integrates the results of all four deliveries, including the architecture, local prototype validation, resilience analysis, production projections, and cost estimates. See the [final_delivery/ folder](../final_delivery/) and its [group5_final_report.pdf](../final_delivery/group5_final_report.pdf). The local experiments demonstrate functional feasibility; production-scale AWS performance, availability, and recovery still require AWS validation.
