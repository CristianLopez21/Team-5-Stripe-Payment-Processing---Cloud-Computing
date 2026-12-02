"""Configurable bank simulator for payment-flow tests."""

import os
import random
import time


def _rate(name):
    value = float(os.environ.get(name, "0"))
    if not 0 <= value <= 1:
        raise ValueError(f"{name} must be between 0 and 1")
    return value


def handler(event, context):
    token = event.get("token", "")
    latency_ms = max(0, int(os.environ.get("BANK_LATENCY_MS", "50")))
    if latency_ms:
        time.sleep(latency_ms / 1000)

    if token == "tok_bank_timeout":
        timeout_ms = max(0, int(event.get("timeout_ms", "10000")))
        time.sleep((timeout_ms + 100) / 1000)
        return {"status": "timeout", "bank_reference": None, "decline_code": None}

    if token == "tok_bank_error":
        return {"status": "error", "bank_reference": None, "decline_code": None}

    if token == "tok_card_declined":
        return {
            "status": "declined",
            "bank_reference": None,
            "decline_code": "insufficient_funds",
        }

    if random.random() < _rate("BANK_TIMEOUT_RATE"):
        timeout_ms = max(0, int(event.get("timeout_ms", "10000")))
        time.sleep((timeout_ms + 100) / 1000)
        return {"status": "timeout", "bank_reference": None, "decline_code": None}
    if random.random() < _rate("BANK_ERROR_RATE"):
        return {"status": "error", "bank_reference": None, "decline_code": None}

    return {
        "status": "approved",
        "bank_reference": f"bnk_{random.getrandbits(48):012x}",
        "decline_code": None,
    }
