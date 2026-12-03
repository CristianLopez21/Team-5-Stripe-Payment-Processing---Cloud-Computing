# Issue draft for P2: Confirm the fail-open policy when fraud scoring times out

**Owner:** P2
**Priority:** Confirm before final risk/availability claims; no code defect is asserted by this draft.

## Context

The payment API applies an `allow` fallback when the fraud-scoring invocation fails. This
preserves payment-path availability, but an authorization can complete without a successful
fraud decision. The intended fail-open/fail-closed policy and its risk boundary should be
explicitly confirmed.

## Reproduction and observed results

1. On the local Floci stack, run the demo before explicitly warming `t5-fraud-scoring`.
2. In the retained run, payment `pay_01M8WHWW87DBFFHNMSJR41PYP1` completed as
   `authorized` with `fallback_used=true`.
3. The `payment_api` warning for trace
   `tr_f8e48cefd66e4d918af9a002812b4f1a` records:
   `Fraud scoring failed; fallback policy applied`, `fallback_decision=allow`, and a
   read timeout calling `t5-fraud-scoring`.
4. Repeat after two direct fraud-scoring invocations. The calls returned `allow`,
   `score=0.12`, `fallback_used=false` in 1508 ms and 41 ms; the subsequent demo
   (`tr_0658cd2d8f6542c5aa5a887efc5f6d24`) completed with `fallback_used=false`.
   The timeout did not reproduce in this warmed run. Its cause is not established.

## Expected vs. observed

- **Expected:** P2 confirms the intended risk policy for fraud-scoring unavailability,
  including whether `allow` is an acceptable fallback for every amount/risk class,
  what is logged/alerted, and how the behavior is tested.
- **Observed:** one local request used the `allow` fallback after a read timeout; a
  warmed repetition invoked fraud scoring successfully. This evidence does not establish
  the behavior or frequency in AWS.

## Request

Please document and, if needed, implement the approved failure policy. Add a focused test
for the chosen behavior when the fraud-scoring invocation times out, and verify that
fallback usage is observable through structured logs or metrics. Do not change the
policy to fail-closed or fail-open until the product/risk owner confirms the decision.

## Evidence

- `delivery_4/evidence/fraud-scoring-fallback-original-payment-api.log`
- `delivery_4/evidence/p4-live-demo-after-setup.txt`
- `delivery_4/evidence/fraud-scoring-warmup.txt`
- `delivery_4/evidence/p4-live-demo-fraud-warm.txt`
- `delivery_4/evidence/fraud-scoring-warm-payment-api.log`
- `delivery_4/evidence/fraud-scoring-warm-worker.log` (Floci reported no fraud-scoring
  log events during the last-hour query)
