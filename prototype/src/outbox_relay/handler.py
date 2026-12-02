"""Lambda 't5-outbox-relay' — scheduled transactional-outbox publisher (P3).

Invoked every minute by EventBridge (``infrastructure/events.tf``). It is the
recovery path for the direct publication that ``t5-payment-api`` attempts right after
committing a payment: if that direct send failed, or the API crashed between the send
and marking ``outbox.sent_at``, the row stays unsent and this relay publishes it.

Each run claims a batch of unsent rows that are at least ``OUTBOX_MIN_AGE_S`` seconds
old (so it never races the API's own publish of a just-committed row), publishes each
payload to ``t5-payment-events``, and marks ``sent_at = now()`` while incrementing
``attempts``. ``FOR UPDATE SKIP LOCKED`` lets concurrent relay invocations divide the
backlog without blocking each other.

At-least-once by design: if the relay crashes after publishing but before the
``UPDATE``, the row is published again on the next run. The ledger worker deduplicates
on ``event_id``, so a re-publish never produces a second journal. If PostgreSQL is
unreachable the invocation fails loudly and the next scheduled run retries; nothing is
lost because unsent rows remain unsent.
"""

import json
import os

from common import aws, db
from common.db import DatabaseUnavailableError
from common.log import log

_BATCH_LIMIT = 100
_PUBLISH_CHUNK = 10


def _sqs_config():
    from botocore.config import Config

    return Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 2})


def _claim_unsent_rows(cursor, min_age_s):
    cursor.execute(
        """
        SELECT event_id, payment_id, event_type, payload
          FROM outbox
         WHERE sent_at IS NULL
           AND created_at < now() - make_interval(secs => %s)
         ORDER BY created_at
         LIMIT %s
         FOR UPDATE SKIP LOCKED
        """,
        (float(min_age_s), _BATCH_LIMIT),
    )
    rows = []
    for event_id, payment_id, event_type, payload in cursor.fetchall():
        if isinstance(payload, str):
            payload = json.loads(payload)
        rows.append({
            "event_id": str(event_id),
            "payment_id": payment_id,
            "event_type": event_type,
            "payload": payload,
        })
    return rows


def _publish_batch(queue_url, rows):
    """Publish rows to SQS in chunks of 10; return the event_ids that were accepted."""
    queue = aws.client("sqs", config=_sqs_config())
    published = []
    for start in range(0, len(rows), _PUBLISH_CHUNK):
        chunk = rows[start:start + _PUBLISH_CHUNK]
        entries = [
            {"Id": str(index), "MessageBody": json.dumps(row["payload"], separators=(",", ":"))}
            for index, row in enumerate(chunk)
        ]
        response = queue.send_message_batch(QueueUrl=queue_url, Entries=entries)
        succeeded = {entry["Id"] for entry in response.get("Successful", [])}
        for index, row in enumerate(chunk):
            if str(index) in succeeded:
                published.append(row["event_id"])
            else:
                log("WARNING", "Outbox row not accepted by SQS; will retry next run",
                    payment_id=row["payment_id"], event_id=row["event_id"])
    return published


def _mark_sent(cursor, event_ids):
    cursor.execute(
        """
        UPDATE outbox
           SET sent_at = now(), attempts = attempts + 1
         WHERE event_id = ANY(%s::uuid[])
        """,
        (event_ids,),
    )


def handler(event, context):
    """Publish one batch of unsent outbox rows. Raises on database failure so the
    scheduled retry picks the backlog up again."""
    queue_url = os.environ["QUEUE_EVENTS_URL"]
    min_age_s = os.environ.get("OUTBOX_MIN_AGE_S", "10")

    try:
        with db.transaction() as connection:
            cursor = connection.cursor()
            try:
                rows = _claim_unsent_rows(cursor, min_age_s)
                if not rows:
                    log("INFO", "Outbox relay found no unsent rows")
                    return {"published": 0, "claimed": 0}

                published = _publish_batch(queue_url, rows)
                if published:
                    _mark_sent(cursor, published)
            finally:
                cursor.close()
    except DatabaseUnavailableError as exc:
        log("ERROR", "Outbox relay aborted; database unavailable", error=str(exc))
        raise

    for row in rows:
        if row["event_id"] in published:
            log("INFO", "Outbox row relayed to payment-events",
                trace_id=row["payload"].get("trace_id"),
                payment_id=row["payment_id"], event_id=row["event_id"],
                event_type=row["event_type"])

    log("INFO", "Outbox relay run complete",
        claimed=len(rows), published=len(published))
    return {"published": len(published), "claimed": len(rows)}
