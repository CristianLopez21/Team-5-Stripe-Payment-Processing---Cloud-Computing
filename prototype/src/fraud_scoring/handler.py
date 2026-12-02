"""Deterministic fraud-scoring rules used by the payment API."""


def handler(event, context):
    amount_minor = event.get("amount_minor")
    token = event.get("token", "")
    if not isinstance(amount_minor, int) or isinstance(amount_minor, bool) or amount_minor < 1:
        raise ValueError("amount_minor must be a positive integer")

    if amount_minor >= 1_000_000:
        decision, score, rule = "block", 0.99, "amount_block"
    elif amount_minor >= 500_000 or token == "tok_review":
        decision, score, rule = "review", 0.75, "amount_or_token_review"
    else:
        decision, score, rule = "allow", 0.12, None

    return {
        "decision": decision,
        "score": score,
        "fallback_used": False,
        "rules_hit": [rule] if rule else [],
    }
