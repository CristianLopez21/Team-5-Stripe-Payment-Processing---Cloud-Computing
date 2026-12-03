"""Unit tests for the P3 asynchronous path: outbox relay, ledger worker, webhook worker.

These tests use mocks and the standard library only; they do not require Docker. Run:

    python3 -m unittest discover -s prototype/tests/p3_async -v

The opt-in integration test (P3_INTEGRATION=1) exercises the deployed stack end to end
and is described in this folder's README.
"""

import json
import os
import sys
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from ledger_worker import handler as ledger
from outbox_relay import handler as relay
from webhook_worker import handler as webhook

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def sqs_record(body, message_id="m1", receive_count=1, source="t5-payment-events"):
    return {
        "messageId": message_id,
        "receiptHandle": f"rh-{message_id}",
        "body": json.dumps(body) if isinstance(body, (dict, list)) else body,
        "attributes": {"ApproximateReceiveCount": str(receive_count)},
        "eventSourceARN": f"arn:aws:sqs:us-east-1:000000000000:{source}",
    }


class FakeCursor:
    """Minimal cursor that records SQL and simulates INSERT ... ON CONFLICT dedup."""

    def __init__(self, store, fetch_rows=None):
        self._store = store
        self._fetch_rows = list(fetch_rows or [])
        self.rowcount = 0
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        normalized = " ".join(sql.split())
        if "INSERT INTO processed_events" in normalized:
            key = (params[0], str(params[1]))
            if key in self._store["processed"]:
                self.rowcount = 0
            else:
                self._store["processed"].add(key)
                self.rowcount = 1
        elif "INSERT INTO ledger_journals" in normalized:
            self._store["journals"].append(params)
            self.rowcount = 1
        elif "INSERT INTO ledger_entries" in normalized:
            self._store["entries"].append(params)
            self.rowcount = 1
        else:
            self.rowcount = 0

    def fetchall(self):
        return self._fetch_rows

    def fetchone(self):
        return self._fetch_rows[0] if self._fetch_rows else None

    def close(self):
        pass


@contextmanager
def fake_transaction(store, fetch_rows=None):
    connection = MagicMock()
    connection.cursor.return_value = FakeCursor(store, fetch_rows)
    yield connection


class LedgerWorkerTests(unittest.TestCase):
    def setUp(self):
        self.env = {"QUEUE_NOTIFICATIONS_URL": "http://localhost/notifications"}

    def _run(self, records, store):
        sqs = MagicMock()

        def transaction():
            return fake_transaction(store)

        with (
            patch.dict(os.environ, self.env),
            patch.object(ledger.db, "transaction", side_effect=transaction),
            patch.object(ledger.aws, "client", return_value=sqs),
            patch.object(ledger, "_sqs_config", return_value=None),
        ):
            result = ledger.handler({"Records": records}, None)
        return result, sqs

    def test_authorized_event_posts_balanced_double_entry(self):
        store = {"processed": set(), "journals": [], "entries": []}
        event = load_fixture("authorized.json")
        result, sqs = self._run([sqs_record(event)], store)

        self.assertEqual(result["batchItemFailures"], [])
        self.assertEqual(len(store["journals"]), 1)
        self.assertEqual(len(store["entries"]), 2)
        accounts = {(row[1], row[2], row[3]) for row in store["entries"]}
        self.assertIn((ledger.BUYER_ACCOUNT, "D", 2500), accounts)
        self.assertIn(("seller_payable:sel_123", "C", 2500), accounts)
        debits = sum(r[3] for r in store["entries"] if r[2] == "D")
        credits = sum(r[3] for r in store["entries"] if r[2] == "C")
        self.assertEqual(debits, credits)
        self.assertEqual(sqs.send_message.call_count, 1)
        published = json.loads(sqs.send_message.call_args.kwargs["MessageBody"])
        self.assertTrue(published["ledger_journal_id"].startswith("jrn_"))

    def test_same_event_three_times_produces_one_journal(self):
        store = {"processed": set(), "journals": [], "entries": []}
        event = load_fixture("authorized.json")
        records = [sqs_record(event, message_id=f"m{i}") for i in range(3)]
        result, sqs = self._run(records, store)

        self.assertEqual(result["batchItemFailures"], [])
        self.assertEqual(len(store["journals"]), 1)
        self.assertEqual(len(store["entries"]), 2)
        # All three are acknowledged and each still forwards a notification.
        self.assertEqual(sqs.send_message.call_count, 3)

    def test_non_authorized_event_records_journal_without_entries(self):
        for fixture in ("failed.json", "pending.json", "requires_review.json"):
            with self.subTest(fixture=fixture):
                store = {"processed": set(), "journals": [], "entries": []}
                result, _ = self._run([sqs_record(load_fixture(fixture))], store)
                self.assertEqual(result["batchItemFailures"], [])
                self.assertEqual(len(store["journals"]), 1)
                self.assertEqual(len(store["entries"]), 0)

    def test_poison_message_is_isolated_without_blocking_batch(self):
        store = {"processed": set(), "journals": [], "entries": []}
        good = sqs_record(load_fixture("authorized.json"), message_id="good")
        poison = sqs_record(load_fixture("invalid.json"), message_id="poison")
        result, _ = self._run([good, poison], store)

        failures = {item["itemIdentifier"] for item in result["batchItemFailures"]}
        self.assertEqual(failures, {"poison"})
        self.assertEqual(len(store["journals"]), 1)

    def test_database_unavailable_reports_failure_for_retry(self):
        event = load_fixture("authorized.json")

        def transaction():
            raise ledger.DatabaseUnavailableError("db down")

        with (
            patch.dict(os.environ, self.env),
            patch.object(ledger.db, "transaction", side_effect=transaction),
        ):
            result = ledger.handler({"Records": [sqs_record(event, message_id="x")]}, None)

        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "x"}])

    def test_notification_failure_requeues_message(self):
        store = {"processed": set(), "journals": [], "entries": []}
        sqs = MagicMock()
        sqs.send_message.side_effect = RuntimeError("notifications unavailable")

        def transaction():
            return fake_transaction(store)

        with (
            patch.dict(os.environ, self.env),
            patch.object(ledger.db, "transaction", side_effect=transaction),
            patch.object(ledger.aws, "client", return_value=sqs),
            patch.object(ledger, "_sqs_config", return_value=None),
        ):
            result = ledger.handler(
                {"Records": [sqs_record(load_fixture("authorized.json"), message_id="n")]}, None
            )

        # The journal committed, but the message is retried to republish the notification.
        self.assertEqual(len(store["journals"]), 1)
        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "n"}])

    def test_deterministic_journal_id_is_stable_per_event(self):
        event = load_fixture("authorized.json")
        self.assertEqual(
            ledger._journal_id(event["event_id"]), ledger._journal_id(event["event_id"])
        )


class OutboxRelayTests(unittest.TestCase):
    def setUp(self):
        self.env = {"QUEUE_EVENTS_URL": "http://localhost/events", "OUTBOX_MIN_AGE_S": "10"}

    def test_claims_unsent_rows_publishes_and_marks_sent(self):
        event = load_fixture("authorized.json")
        rows = [(event["event_id"], event["payment_id"], event["event_type"], json.dumps(event))]
        store = {"processed": set(), "journals": [], "entries": []}
        cursor = FakeCursor(store, fetch_rows=rows)
        connection = MagicMock()
        connection.cursor.return_value = cursor
        sqs = MagicMock()
        sqs.send_message_batch.return_value = {"Successful": [{"Id": "0"}]}

        @contextmanager
        def transaction():
            yield connection

        with (
            patch.dict(os.environ, self.env),
            patch.object(relay.db, "transaction", side_effect=transaction),
            patch.object(relay.aws, "client", return_value=sqs),
            patch.object(relay, "_sqs_config", return_value=None),
        ):
            result = relay.handler({}, None)

        self.assertEqual(result, {"published": 1, "claimed": 1})
        self.assertEqual(sqs.send_message_batch.call_count, 1)
        update_sql = [sql for sql, _ in cursor.executed if "UPDATE outbox" in " ".join(sql.split())]
        self.assertEqual(len(update_sql), 1)

    def test_no_unsent_rows_is_a_noop(self):
        store = {"processed": set(), "journals": [], "entries": []}
        cursor = FakeCursor(store, fetch_rows=[])
        connection = MagicMock()
        connection.cursor.return_value = cursor
        sqs = MagicMock()

        @contextmanager
        def transaction():
            yield connection

        with (
            patch.dict(os.environ, self.env),
            patch.object(relay.db, "transaction", side_effect=transaction),
            patch.object(relay.aws, "client", return_value=sqs),
        ):
            result = relay.handler({}, None)

        self.assertEqual(result, {"published": 0, "claimed": 0})
        sqs.send_message_batch.assert_not_called()

    def test_database_unavailable_raises_so_schedule_retries(self):
        def transaction():
            raise relay.DatabaseUnavailableError("db down")

        with (
            patch.dict(os.environ, self.env),
            patch.object(relay.db, "transaction", side_effect=transaction),
        ):
            with self.assertRaises(relay.DatabaseUnavailableError):
                relay.handler({}, None)


class WebhookWorkerTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "WEBHOOK_ENDPOINT": "http://webhook-receiver:8080/hook",
            "WEBHOOK_SECRET": "whsec_local",
            "TABLE_WEBHOOK_DELIVERIES": "t5-webhook-deliveries",
        }
        self.notification = {**load_fixture("authorized.json"), "ledger_journal_id": "jrn_abc"}

    def test_signature_round_trips_through_verify(self):
        body = json.dumps({"hello": "world"}, separators=(",", ":"))
        ts = int(time.time())
        header = webhook._signature("whsec_local", ts, body)
        self.assertTrue(webhook.verify_signature("whsec_local", header, body))
        self.assertFalse(webhook.verify_signature("wrong_secret", header, body))
        self.assertFalse(webhook.verify_signature("whsec_local", header, body + "tampered"))

    def test_verify_rejects_stale_timestamp(self):
        body = "{}"
        old_ts = int(time.time()) - 10_000
        header = webhook._signature("whsec_local", old_ts, body)
        self.assertFalse(webhook.verify_signature("whsec_local", header, body, tolerance_s=300))

    def test_successful_delivery_records_delivered_and_acks(self):
        ddb = MagicMock()
        with (
            patch.dict(os.environ, self.env),
            patch.object(webhook.aws, "client", return_value=ddb),
            patch.object(webhook, "_post", return_value=200),
            patch.object(webhook, "_sqs_config", return_value=None),
        ):
            result = webhook.handler(
                {"Records": [sqs_record(self.notification, source="t5-notifications")]}, None
            )

        self.assertEqual(result["batchItemFailures"], [])
        self.assertEqual(ddb.put_item.call_count, 1)
        item = ddb.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["status"]["S"], "delivered")
        self.assertEqual(item["last_status_code"]["N"], "200")

    def test_failed_delivery_records_retrying_backs_off_and_requeues(self):
        ddb = MagicMock()
        with (
            patch.dict(os.environ, self.env),
            patch.object(webhook.aws, "client", return_value=ddb),
            patch.object(webhook, "_post", return_value=500),
            patch.object(webhook, "_extend_visibility") as extend,
            patch.object(webhook, "_sqs_config", return_value=None),
        ):
            result = webhook.handler(
                {"Records": [sqs_record(self.notification, message_id="w", receive_count=3,
                                        source="t5-notifications")]},
                None,
            )

        self.assertEqual(result["batchItemFailures"], [{"itemIdentifier": "w"}])
        item = ddb.put_item.call_args.kwargs["Item"]
        self.assertEqual(item["status"]["S"], "retrying")
        extend.assert_called_once()

    def test_backoff_grows_exponentially_and_is_capped(self):
        self.assertEqual(webhook._backoff_seconds(1), 30)
        self.assertEqual(webhook._backoff_seconds(2), 60)
        self.assertEqual(webhook._backoff_seconds(3), 120)
        self.assertEqual(webhook._backoff_seconds(4), 240)
        self.assertEqual(webhook._backoff_seconds(5), webhook._MAX_BACKOFF_S)
        self.assertEqual(webhook._backoff_seconds(20), webhook._MAX_BACKOFF_S)


if __name__ == "__main__":
    unittest.main()
