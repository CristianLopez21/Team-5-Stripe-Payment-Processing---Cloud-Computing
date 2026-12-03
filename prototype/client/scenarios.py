#!/usr/bin/env python3
"""Exercise the payment API behaviors defined by the public and internal contracts."""

import os
import uuid

if __package__:
    from .http_client import request_json
else:
    from http_client import request_json


def _key():
    return str(uuid.uuid4())


def run_scenarios(api_base_url):
    base_request = {
        "seller_id": "sel_123",
        "amount_minor": 2500,
        "currency": "USD",
        "payment_method": {"token": "tok_visa_approved"},
    }
    key = _key()
    created = request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        base_request,
        {"Idempotency-Key": key},
    )
    assert created.status_code == 201, f"approved payment: HTTP {created.status_code} {created.body}"
    assert created.body["status"] == "authorized", created.body

    replay = request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        base_request,
        {"Idempotency-Key": key},
    )
    assert replay.status_code == created.status_code, (
        f"replay must preserve original HTTP status: {replay.status_code}"
    )
    assert replay.headers.get("idempotent-replayed") == "true", replay.headers
    assert replay.body["payment_id"] == created.body["payment_id"], replay.body

    changed_request = {
        **base_request,
        "payment_method": {"token": "tok_card_declined"},
    }
    conflict = request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        changed_request,
        {"Idempotency-Key": key},
    )
    assert conflict.status_code == 409, f"changed request: HTTP {conflict.status_code}"
    assert conflict.body.get("error", {}).get("code") == "idempotency_conflict", conflict.body

    declined = _create_with_token(api_base_url, "tok_card_declined")
    assert declined.status_code == 402, declined.body
    assert declined.body["failure_reason"] == "card_declined", declined.body

    review = _create_with_token(api_base_url, "tok_review")
    assert review.status_code == 201, review.body
    assert review.body["status"] == "requires_review", review.body

    blocked = request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        {**base_request, "amount_minor": 1_000_000},
        {"Idempotency-Key": _key()},
    )
    assert blocked.status_code == 402, blocked.body
    assert blocked.body["failure_reason"] == "fraud_blocked", blocked.body

    pending = _create_with_token(api_base_url, "tok_bank_timeout")
    assert pending.status_code == 201, pending.body
    assert pending.body["status"] == "pending", pending.body

    invalid = request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        {**base_request, "payment_method": {}},
        {"Idempotency-Key": _key()},
    )
    assert invalid.status_code == 400, invalid.body
    assert invalid.body.get("error", {}).get("code") == "invalid_request", invalid.body

    results = [
        ("approved", created.status_code, created.body["payment_id"]),
        ("same-key replay", replay.status_code, replay.body["payment_id"]),
        ("changed body conflict", conflict.status_code, ""),
        ("card declined", declined.status_code, declined.body["payment_id"]),
        ("fraud review", review.status_code, review.body["payment_id"]),
        ("fraud block", blocked.status_code, blocked.body["payment_id"]),
        ("bank timeout", pending.status_code, pending.body["payment_id"]),
        ("request validation", invalid.status_code, ""),
    ]
    for name, status, payment_id in results:
        print(f"PASS {name}: HTTP {status}" + (f" {payment_id}" if payment_id else ""))
    return results


def _create_with_token(api_base_url, token):
    body = {
        "seller_id": "sel_123",
        "amount_minor": 2500,
        "currency": "USD",
        "payment_method": {"token": token},
    }
    return request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        body,
        {"Idempotency-Key": _key()},
        timeout=45,
    )


def main():
    api_base_url = os.environ.get("API_BASE_URL")
    if not api_base_url:
        raise SystemExit("API_BASE_URL no está definido; ejecuta `make demo` o exporta .env.generated.")
    run_scenarios(api_base_url)


if __name__ == "__main__":
    main()
