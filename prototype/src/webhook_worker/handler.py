"""Lambda 't5-webhook-worker' — signed webhook delivery worker (P3).

Triggered by the SQS queue ``t5-notifications`` (batch of 10,
``ReportBatchItemFailures``). Each message is an event enriched by the ledger worker
with ``ledger_journal_id``. For every message the worker:

1. Builds the webhook body and a Stripe-style signature header
   ``t=<ts>,v1=HMAC_SHA256(WEBHOOK_SECRET, "<ts>.<body>")``.
2. POSTs it to ``WEBHOOK_ENDPOINT`` with a 2 s timeout.
3. On a 2xx response, records ``delivered`` in DynamoDB ``t5-webhook-deliveries`` and
   acks the message.
4. On any error, records ``retrying``, lengthens the message visibility with an
   exponential backoff derived from ``ApproximateReceiveCount``, and reports the
   message as a batch item failure so SQS redelivers it. After ``maxReceiveCount = 5``
   it lands on ``t5-notifications-dlq``.

``verify_signature`` shows how the seller validates an incoming webhook; it is covered
by the unit tests.
"""

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from common import aws
from common.log import log

_WEBHOOK_TIMEOUT_S = 2
_DELIVERY_TTL_SECONDS = 30 * 24 * 3600  # 30 days (dynamodb-tables.md)
_BASE_BACKOFF_S = 30  # first retry after 30 s; must exceed the 2 s webhook timeout by far
_MAX_BACKOFF_S = 300  # never exceed the SQS 15-minute ceiling


def _signature(secret, timestamp, body):
    """Return the 't=<ts>,v1=<hmac_sha256>' header value."""
    signed_payload = f"{timestamp}.{body}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_signature(secret, header, body, tolerance_s=300):
    """Validate a 't=<ts>,v1=<hmac>' header the way the seller's endpoint would.

    Returns True when the HMAC matches and the timestamp is within ``tolerance_s``.
    Uses a constant-time comparison to avoid leaking the signature through timing.
    """
    parts = dict(
        piece.split("=", 1) for piece in header.split(",") if "=" in piece
    )
    timestamp = parts.get("t")
    provided = parts.get("v1")
    if not timestamp or not provided:
        return False
    try:
        age = abs(int(time.time()) - int(timestamp))
    except ValueError:
        return False
    if age > tolerance_s:
        return False
    expected = hmac.new(
        secret.encode("utf-8"), f"{timestamp}.{body}".encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, provided)


def _webhook_body(event):
    """Shape the payload the seller receives. Amounts stay integer minor units."""
    return {
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "payment_id": event["payment_id"],
        "seller_id": event["seller_id"],
        "amount_minor": event["amount_minor"],
        "currency": event["currency"],
        "status": event["status"],
        "ledger_journal_id": event.get("ledger_journal_id"),
        "occurred_at": event.get("occurred_at"),
    }


def _post(endpoint, body, signature):
    request = urllib.request.Request(
        endpoint,
        data=body.encode("utf-8"),
        headers={"Content-Type": "application/json", "Stripe-Signature": signature},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=_WEBHOOK_TIMEOUT_S) as response:
        return response.status


def _receive_count(record):
    attributes = record.get("attributes") or record.get("Attributes") or {}
    try:
        return int(attributes.get("ApproximateReceiveCount", "1"))
    except (TypeError, ValueError):
        return 1


def _backoff_seconds(receive_count):
    """Exponential backoff: 30, 60, 120, 240, then capped at 300 s.

    receive_count is 1 on the first try. With maxReceiveCount = 5 a message is retried after
    30 + 60 + 120 + 240 = 450 s (about 7.5 minutes) of seller-endpoint failures before it is
    moved to t5-notifications-dlq, from where chaos/redrive_dlq.py can replay it.
    """
    return min(_MAX_BACKOFF_S, _BASE_BACKOFF_S * 2 ** (receive_count - 1))


def _extend_visibility(record, receive_count):
    """Delay the next redelivery with an exponential backoff (best effort)."""
    receipt_handle = record.get("receiptHandle") or record.get("ReceiptHandle")
    queue_url = _queue_url_from_arn(record.get("eventSourceARN") or record.get("eventSourceArn"))
    if not receipt_handle or not queue_url:
        return
    try:
        aws.client("sqs", config=_sqs_config()).change_message_visibility(
            QueueUrl=queue_url,
            ReceiptHandle=receipt_handle,
            VisibilityTimeout=_backoff_seconds(receive_count),
        )
    except Exception as exc:
        log("WARNING", "Could not extend message visibility for backoff", error=str(exc))


def _queue_url_from_arn(arn):
    if not arn:
        return None
    parts = arn.split(":")
    if len(parts) < 6:
        return None
    _, _, _, region, account, name = parts[:6]
    endpoint = os.environ.get("AWS_ENDPOINT_URL")
    if endpoint:
        return f"{endpoint.rstrip('/')}/{account}/{name}"
    return f"https://sqs.{region}.amazonaws.com/{account}/{name}"


def _sqs_config():
    from botocore.config import Config

    return Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 1})


def _record_delivery(event, endpoint, status, status_code, attempts, signature):
    """Persist one delivery attempt in DynamoDB t5-webhook-deliveries."""
    now = int(time.time())
    item = {
        "delivery_id": {"S": f"{event['event_id']}#{endpoint}"},
        "event_id": {"S": event["event_id"]},
        "payment_id": {"S": event["payment_id"]},
        "endpoint": {"S": endpoint},
        "status": {"S": status},
        "attempts": {"N": str(attempts)},
        "signature": {"S": signature},
        "updated_at": {"S": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")},
        "expires_at": {"N": str(now + _DELIVERY_TTL_SECONDS)},
    }
    if status_code is not None:
        item["last_status_code"] = {"N": str(status_code)}
    try:
        aws.client("dynamodb", config=_sqs_config()).put_item(
            TableName=os.environ["TABLE_WEBHOOK_DELIVERIES"], Item=item
        )
    except Exception as exc:
        log("WARNING", "Could not record webhook delivery attempt",
            payment_id=event.get("payment_id"), event_id=event.get("event_id"), error=str(exc))


def _message_id(record):
    return record.get("messageId") or record.get("MessageId") or ""


def handler(event, context):
    """SQS batch entry point for webhook delivery with partial-batch-failure reporting."""
    endpoint = os.environ["WEBHOOK_ENDPOINT"]
    secret = os.environ["WEBHOOK_SECRET"]
    failures = []

    for record in event.get("Records", []):
        message_id = _message_id(record)
        receive_count = _receive_count(record)
        try:
            notification = json.loads(record.get("body", record.get("Body", "{}")))
        except (json.JSONDecodeError, TypeError) as exc:
            log("ERROR", "Rejected malformed notification; routing to DLQ after retries",
                message_id=message_id, error=str(exc))
            failures.append({"itemIdentifier": message_id})
            continue

        body = json.dumps(_webhook_body(notification), separators=(",", ":"))
        timestamp = int(time.time())
        signature = _signature(secret, timestamp, body)

        try:
            status_code = _post(endpoint, body, signature)
        except urllib.error.HTTPError as exc:
            status_code = exc.code
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            status_code = None
            log("WARNING", "Webhook endpoint unreachable",
                trace_id=notification.get("trace_id"), payment_id=notification.get("payment_id"),
                event_id=notification.get("event_id"), error=str(exc))

        delivered = status_code is not None and 200 <= status_code < 300
        if delivered:
            _record_delivery(notification, endpoint, "delivered", status_code, receive_count, signature)
            log("INFO", "Webhook delivered",
                trace_id=notification.get("trace_id"), payment_id=notification.get("payment_id"),
                event_id=notification.get("event_id"),
                ledger_journal_id=notification.get("ledger_journal_id"),
                status_code=status_code, attempts=receive_count)
        else:
            _record_delivery(notification, endpoint, "retrying", status_code, receive_count, signature)
            _extend_visibility(record, receive_count)
            log("WARNING", "Webhook delivery failed; scheduling retry with backoff",
                trace_id=notification.get("trace_id"), payment_id=notification.get("payment_id"),
                event_id=notification.get("event_id"),
                status_code=status_code, attempts=receive_count,
                next_retry_s=_backoff_seconds(receive_count))
            failures.append({"itemIdentifier": message_id})

    return {"batchItemFailures": failures}
