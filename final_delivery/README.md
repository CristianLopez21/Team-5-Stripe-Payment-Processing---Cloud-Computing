# Final Delivery — Stripe Payment Processing

## Overview

This final delivery integrates the results of the four project deliveries, from requirements
engineering and software architecture to cloud infrastructure design, prototype implementation,
and resilience analysis.

It presents the revised architecture and the final technical and quantitative assessment of the
proposed Stripe-like payment processing platform.

## Final Deliverables

| Document | Description |
|----------|-------------|
| [Final Integrated Project Report](group5_final_report.pdf) | Final revised architecture, prototype validation, resilience analysis, scalability, cost estimates, and conclusions. |

## Project Evolution

- [Delivery 1 — Requirements & Workload Model](../delivery_1/)
- [Delivery 2 — Software Architecture](../delivery_2/)
- [Delivery 3 — Cloud Architecture & Scalability](../delivery_3/)
- [Delivery 4 — Prototype & Resilience](../delivery_4/)

## Prototype Implementation

The implemented vertical slice focuses on UC-01 — Make a Payment, including payment
authorization, fraud detection, idempotency, transactional outbox, ledger processing, and webhook
delivery.

The prototype was implemented and evaluated locally using Floci, Terraform, Docker, and
PostgreSQL.

For installation, execution, and testing instructions, see the
[Prototype Documentation](../prototype/README.md).

## Final Architecture

The revised architecture incorporates the lessons learned during prototype implementation and
resilience testing, while preserving the production infrastructure design established in
Delivery 3.

The experimental results demonstrate local functional feasibility. Production-scale performance,
availability, and recovery objectives require further AWS validation.

## Release

- Final version: `v1.0-final`
- Course: Cloud Computing
- Semester: 2026-III
- Team: 5 — Stripe Payment Processing
