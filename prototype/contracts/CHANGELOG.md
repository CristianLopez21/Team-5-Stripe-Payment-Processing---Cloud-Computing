# Contracts changelog

Rule: a change to `contracts/` follows four steps.
1. It is made in a PR that touches **only** `contracts/`.
2. It is approved by at least the two affected owners.
3. It is recorded with an entry here.
4. The team is notified in the group chat.

Nobody changes a contract inside a code PR.

| Date | Version | Change | Author | Affects |
|---|---|---|---|---|
| 2026-11-30 | 0.1.0-draft | Initial draft of all contracts (to be frozen on Day 0) | — | all |
| 2026-12-01 | 0.1.1-draft | Proposal: clarify the replay of 201/402 responses and `X-Trace-Id` headers; add a 20 s idempotency lease, safe recovery of abandoned reservations, and `Retry-After` for 409 `in_progress`. **Must be split into a PR that touches only `contracts/` and be approved before the code is merged.** | P2 | P1 (DS-03), P2, P4 |
| 2026-12-02 | 1.0.0 | Contracts frozen; documentation translated to English (no schema or behavior change) | P1 | all |
