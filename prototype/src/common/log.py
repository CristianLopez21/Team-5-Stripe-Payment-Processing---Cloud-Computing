"""Structured JSON logging shared by the Lambda functions."""

import json
import os
from datetime import datetime, timezone


def log(level, msg, **fields):
    """Write one JSON log record with common trace and payment identifiers."""
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "fn": os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "local"),
        "trace_id": fields.pop("trace_id", None),
        "payment_id": fields.pop("payment_id", None),
        "event_id": fields.pop("event_id", None),
        "msg": msg,
        **fields,
    }
    print(json.dumps(record, separators=(",", ":"), default=str))
