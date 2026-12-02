"""Lambda 't5-ledger-worker' — SQS consumer for the asynchronous ledger path (P3).

Triggered by the SQS queue ``t5-payment-events`` (batch of 10,
``ReportBatchItemFailures``). For every message it:

1. Validates the body against the frozen event contract (``events.schema.json``).
2. In a single PostgreSQL transaction, deduplicates on ``event_id`` using
   ``processed_events`` (``INSERT ... ON CONFLICT DO NOTHING``) and, when the event
   is a first-seen ``payment.authorized``, posts a balanced double-entry journal.
3. After the commit, publishes the event enriched with ``ledger_journal_id`` to the
   ``t5-notifications`` queue so the webhook worker can deliver it.

SQS is at-least-once, so a duplicate delivery or a relay re-publish lands here more
than once. The ``processed_events`` primary key ``(consumer, event_id)`` turns that
into an exactly-once *effect*: the second attempt inserts nothing and is acked.

A message that cannot be processed because PostgreSQL is unreachable is reported as a
batch item failure, returns to the queue after the 60 s visibility timeout, and after
``maxReceiveCount = 5`` receives is moved to ``t5-payment-events-dlq``. A message whose
body is invalid (poison message) is reported as a failure as well, so it never blocks
the healthy messages in the same batch.
"""

import json
import os
import re
import uuid

from common import aws, db
from common.db import DatabaseUnavailableError
from common.log import log

CONSUMER = "ledger_worker"
SCHEMA_VERSION = 1
BUYER_ACCOUNT = "buyer_funds_receivable"
_UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")
_EVENT_TYPES = {"payment.authorized", "payment.failed", "payment.pending", "payment.requires_review"}
_STATUSES = {"authorized", "failed", "pending", "requires_review"}


class EventValidationError(ValueError):
    """Raised when a message body does not satisfy the frozen event contract."""


def _require(condition, message):
    if not condition:
        raise EventValidationError(message)


def _validate_event(event):
    """Validate the minimum subset of events.schema.json the ledger relies on."""
    _require(isinstance(event, dict), "event must be a JSON object")
    for field in (
        "event_id", "event_type", "schema_version", "payment_id",
        "seller_id", "amount_minor", "currency", "status", "occurred_at", "trace_id",
    ):
        _require(field in event, f"missing required field: {field}")
    _require(isinstance(event["event_id"], str) and _UUID_RE.match(event["event_id"]),
             "event_id must be a UUID string")
    _require(event["event_type"] in _EVENT_TYPES, "unsupported event_type")
    _require(event["schema_version"] == SCHEMA_VERSION, "unsupported schema_version")
    _require(isinstance(event["payment_id"], str) and event["payment_id"].startswith("pay_"),
             "payment_id must start with 'pay_'")
    _require(isinstance(event["seller_id"], str) and event["seller_id"], "seller_id must be a non-empty string")
    amount = event["amount_minor"]
    _require(isinstance(amount, int) and not isinstance(amount, bool) and amount >= 1,
             "amount_minor must be a positive integer")
    _require(isinstance(event["currency"], str) and re.fullmatch(r"[A-Z]{3}", event["currency"]),
             "currency must be a three-letter uppercase code")
    _require(event["status"] in _STATUSES, "unsupported status")


def _journal_id(event_id):
    """Deterministic journal id so a retry rebuilds the exact same primary key."""
    return "jrn_" + uuid.uuid5(uuid.NAMESPACE_URL, f"ledger:{event_id}").hex


def _entries_for(event):
    """Return the double-entry lines for an event, or an empty list for a journal
    with no financial movement.

    Day-0 decision (delivery_4/plan/P3-camino-asincrono.md): only
    ``payment.authorized`` moves money. ``payment.failed``, ``payment.pending`` and
    ``payment.requires_review`` record an auditable journal with no entries, so the
    ledger keeps one row per processed event without posting a balance change.
    """
    if event["event_type"] != "payment.authorized":
        return []
    amount = event["amount_minor"]
    return [
        (BUYER_ACCOUNT, "D", amount),
        (f"seller_payable:{event['seller_id']}", "C", amount),
    ]


def _post_journal(event):
    """Deduplicate and post the journal in one transaction.

    Returns ``(journal_id, duplicate)``. ``duplicate`` is True when the event had
    already been processed by this consumer, in which case nothing is written.
    """
    journal_id = _journal_id(event["event_id"])
    entries = _entries_for(event)

    with db.transaction() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO processed_events (consumer, event_id)
                VALUES (%s, %s::uuid)
                ON CONFLICT (consumer, event_id) DO NOTHING
                """,
                (CONSUMER, event["event_id"]),
            )
            if cursor.rowcount == 0:
                return journal_id, True

            cursor.execute(
                """
                INSERT INTO ledger_journals (journal_id, event_id, payment_id, currency)
                VALUES (%s, %s::uuid, %s, %s)
                """,
                (journal_id, event["event_id"], event["payment_id"], event["currency"]),
            )
            for account, direction, amount in entries:
                cursor.execute(
                    """
                    INSERT INTO ledger_entries (journal_id, account, direction, amount_minor)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (journal_id, account, direction, amount),
                )
        finally:
            cursor.close()
    return journal_id, False


def _publish_notification(event, journal_id):
    """Forward the event plus its ledger_journal_id to the notifications queue.

    A failure here is not fatal: the ledger journal is already committed and
    deduplicated, so re-delivering this SQS message only republishes the
    notification. The webhook worker deduplicates on event_id as well.
    """
    notification = {**event, "ledger_journal_id": journal_id}
    queue = aws.client("sqs", config=_sqs_config())
    queue.send_message(
        QueueUrl=os.environ["QUEUE_NOTIFICATIONS_URL"],
        MessageBody=json.dumps(notification, separators=(",", ":")),
    )


def _sqs_config():
    from botocore.config import Config

    return Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 2})


def _message_id(record):
    return record.get("messageId") or record.get("MessageId") or ""


def _message_body(record):
    body = record.get("body", record.get("Body"))
    if body is None:
        raise EventValidationError("SQS record has no body")
    return json.loads(body)


def handler(event, context):
    """SQS batch entry point with partial-batch-failure reporting."""
    records = event.get("Records", [])
    failures = []

    for record in records:
        message_id = _message_id(record)
        body = None
        try:
            body = _message_body(record)
            _validate_event(body)
        except (EventValidationError, json.JSONDecodeError, TypeError) as exc:
            # Poison message: report it so it is isolated and eventually goes to the DLQ
            # after maxReceiveCount, without blocking the rest of the batch.
            log("ERROR", "Rejected malformed ledger event; routing to DLQ after retries",
                event_id=(body.get("event_id") if isinstance(body, dict) else None),
                message_id=message_id, error=str(exc))
            failures.append({"itemIdentifier": message_id})
            continue

        try:
            journal_id, duplicate = _post_journal(body)
        except DatabaseUnavailableError as exc:
            # Transient: keep the message so it is retried after the visibility timeout.
            log("WARNING", "Ledger posting deferred; database unavailable",
                trace_id=body.get("trace_id"), payment_id=body.get("payment_id"),
                event_id=body.get("event_id"), message_id=message_id, error=str(exc))
            failures.append({"itemIdentifier": message_id})
            continue
        except Exception as exc:  # unbalanced journal or constraint violation
            log("ERROR", "Ledger posting failed",
                trace_id=body.get("trace_id"), payment_id=body.get("payment_id"),
                event_id=body.get("event_id"), message_id=message_id, error=str(exc))
            failures.append({"itemIdentifier": message_id})
            continue

        if duplicate:
            log("INFO", "Duplicate ledger event acknowledged without reposting",
                trace_id=body.get("trace_id"), payment_id=body.get("payment_id"),
                event_id=body.get("event_id"), ledger_journal_id=journal_id)
        else:
            log("INFO", "Ledger journal posted",
                trace_id=body.get("trace_id"), payment_id=body.get("payment_id"),
                event_id=body.get("event_id"), ledger_journal_id=journal_id,
                event_type=body["event_type"], posted_entries=len(_entries_for(body)))

        try:
            _publish_notification(body, journal_id)
            log("INFO", "Notification enqueued",
                trace_id=body.get("trace_id"), payment_id=body.get("payment_id"),
                event_id=body.get("event_id"), ledger_journal_id=journal_id)
        except Exception as exc:
            # The journal is durable; re-deliver this message to retry the notification.
            log("WARNING", "Could not enqueue notification; message will be retried",
                trace_id=body.get("trace_id"), payment_id=body.get("payment_id"),
                event_id=body.get("event_id"), ledger_journal_id=journal_id, error=str(exc))
            failures.append({"itemIdentifier": message_id})

    return {"batchItemFailures": failures}
