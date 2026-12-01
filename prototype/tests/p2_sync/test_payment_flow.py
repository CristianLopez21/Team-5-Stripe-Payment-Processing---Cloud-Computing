"""Focused tests for the synchronous payment flow."""

import json
import os
import sys
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from bank_sim.handler import handler as bank_handler
from fraud_scoring.handler import handler as fraud_handler
from payment_api import handler as payment_api


class FraudScoringTests(unittest.TestCase):
    def test_amount_and_token_rules_are_deterministic(self):
        self.assertEqual(
            fraud_handler({"amount_minor": 1_000_000}, None)["decision"],
            "block",
        )
        self.assertEqual(
            fraud_handler({"amount_minor": 500_000}, None)["decision"],
            "review",
        )
        self.assertEqual(
            fraud_handler({"amount_minor": 2500, "token": "tok_review"}, None)["decision"],
            "review",
        )
        result = fraud_handler({"amount_minor": 2500}, None)
        self.assertEqual(result["decision"], "allow")
        self.assertEqual(result["score"], 0.12)
        self.assertFalse(result["fallback_used"])


class BankSimulatorTests(unittest.TestCase):
    def test_magic_tokens_select_expected_bank_result(self):
        with patch.dict(
            os.environ,
            {"BANK_LATENCY_MS": "0", "BANK_ERROR_RATE": "0", "BANK_TIMEOUT_RATE": "0"},
        ):
            self.assertEqual(
                bank_handler({"token": "tok_card_declined"}, None)["decline_code"],
                "insufficient_funds",
            )
            self.assertEqual(bank_handler({"token": "tok_bank_error"}, None)["status"], "error")
            with patch("bank_sim.handler.time.sleep"):
                self.assertEqual(
                    bank_handler({"token": "tok_bank_timeout", "timeout_ms": 0}, None)["status"],
                    "timeout",
                )
            self.assertEqual(bank_handler({"token": "tok_visa_approved"}, None)["status"], "approved")


class PaymentApiTests(unittest.TestCase):
    def setUp(self):
        self.request_body = {
            "seller_id": "sel_123",
            "amount_minor": 2500,
            "currency": "USD",
            "payment_method": {"token": "tok_visa_approved"},
        }

    def test_fraud_and_bank_results_map_to_contract_statuses(self):
        cases = (
            ({"decision": "block"}, None, ("failed", "fraud_blocked", 402, None)),
            ({"decision": "review"}, None, ("requires_review", None, 201, None)),
            (
                {"decision": "allow"},
                {"status": "approved", "bank_reference": "bnk_1"},
                ("authorized", None, 201, "bnk_1"),
            ),
            (
                {"decision": "allow"},
                {"status": "declined"},
                ("failed", "card_declined", 402, None),
            ),
            (
                {"decision": "allow"},
                {"status": "error"},
                ("failed", "bank_error", 402, None),
            ),
            (
                {"decision": "allow"},
                {"status": "timeout"},
                ("pending", None, 201, None),
            ),
        )
        for fraud, bank, expected in cases:
            with self.subTest(fraud=fraud, bank=bank):
                self.assertEqual(payment_api._payment_outcome(fraud, bank or {}), expected)

    def test_invalid_request_is_rejected_before_service_calls(self):
        with patch.object(payment_api.aws, "client") as client:
            for body in (
                {**self.request_body, "amount_minor": True},
                {**self.request_body, "unexpected": "field"},
                {**self.request_body, "description": None},
                {
                    **self.request_body,
                    "payment_method": {"token": "tok_visa_approved", "country": None},
                },
            ):
                with self.subTest(body=body):
                    event = {
                        "httpMethod": "POST",
                        "path": "/v1/payments",
                        "headers": {"Idempotency-Key": "valid-key-123"},
                        "body": json.dumps(body),
                    }
                    response = payment_api.handler(event, None)
                    self.assertEqual(response["statusCode"], 400)
                    self.assertEqual(
                        json.loads(response["body"])["error"]["code"],
                        "invalid_request",
                    )
        client.assert_not_called()

    def test_completed_idempotency_record_replays_original_status_and_body(self):
        class ConditionalFailure(Exception):
            response = {"Error": {"Code": "ConditionalCheckFailedException"}}

        original_body = {"payment_id": "pay_original", "status": "failed"}
        ddb = MagicMock()
        ddb.put_item.side_effect = ConditionalFailure()
        ddb.get_item.return_value = {
            "Item": {
                "request_hash": {"S": "same-hash"},
                "state": {"S": "completed"},
                "response_status": {"N": "402"},
                "response_body": {"S": json.dumps(original_body)},
                "payment_id": {"S": "pay_original"},
            }
        }
        with (
            patch.dict(os.environ, {"TABLE_IDEMPOTENCY": "t5-idempotency"}),
            patch.object(payment_api.aws, "client", return_value=ddb),
        ):
            response, _, _ = payment_api._reserve_idempotency(
                "sel_123#same-key", "same-hash", "tr_test"
            )

        self.assertEqual(response["statusCode"], 402)
        self.assertEqual(response["headers"]["Idempotent-Replayed"], "true")
        self.assertEqual(json.loads(response["body"]), original_body)

    def test_same_idempotency_key_with_different_hash_conflicts(self):
        class ConditionalFailure(Exception):
            response = {"Error": {"Code": "ConditionalCheckFailedException"}}

        ddb = MagicMock()
        ddb.put_item.side_effect = ConditionalFailure()
        ddb.get_item.return_value = {
            "Item": {
                "request_hash": {"S": "original-hash"},
                "state": {"S": "completed"},
            }
        }
        with (
            patch.dict(os.environ, {"TABLE_IDEMPOTENCY": "t5-idempotency"}),
            patch.object(payment_api.aws, "client", return_value=ddb),
        ):
            response, _, _ = payment_api._reserve_idempotency(
                "sel_123#same-key", "different-hash", "tr_test"
            )

        self.assertEqual(response["statusCode"], 409)
        self.assertEqual(json.loads(response["body"])["error"]["code"], "idempotency_conflict")

    def test_in_progress_idempotency_record_returns_conflict(self):
        class ConditionalFailure(Exception):
            response = {"Error": {"Code": "ConditionalCheckFailedException"}}

        ddb = MagicMock()
        ddb.put_item.side_effect = ConditionalFailure()
        ddb.get_item.return_value = {
            "Item": {
                "request_hash": {"S": "same-hash"},
                "state": {"S": "in_progress"},
                "lease_expires_at": {"N": str(int(time.time()) + 15)},
            }
        }
        with (
            patch.dict(os.environ, {"TABLE_IDEMPOTENCY": "t5-idempotency"}),
            patch.object(payment_api.aws, "client", return_value=ddb),
        ):
            response, _, _ = payment_api._reserve_idempotency(
                "sel_123#same-key", "same-hash", "tr_test"
            )

        self.assertEqual(response["statusCode"], 409)
        self.assertEqual(json.loads(response["body"])["error"]["message"], "request in progress")
        self.assertIn("Retry-After", response["headers"])
        self.assertGreaterEqual(int(response["headers"]["Retry-After"]), 1)
        ddb.update_item.assert_not_called()

    def test_expired_reservation_without_payment_row_is_reclaimed(self):
        class ConditionalFailure(Exception):
            response = {"Error": {"Code": "ConditionalCheckFailedException"}}

        payment_id = "pay_abandoned"
        ddb = MagicMock()
        ddb.put_item.side_effect = ConditionalFailure()
        ddb.get_item.return_value = {
            "Item": {
                "request_hash": {"S": "same-hash"},
                "state": {"S": "in_progress"},
                "payment_id": {"S": payment_id},
                "lease_expires_at": {"N": str(int(time.time()) - 1)},
            }
        }
        with (
            patch.dict(os.environ, {"TABLE_IDEMPOTENCY": "t5-idempotency"}),
            patch.object(payment_api.aws, "client", return_value=ddb),
            patch.object(payment_api, "_recover_payment_state", return_value=None),
        ):
            response, item_key, recovered_payment_id = payment_api._reserve_idempotency(
                "sel_123#same-key", "same-hash", "tr_test"
            )

        self.assertIsNone(response)
        self.assertEqual(item_key, "sel_123#same-key")
        self.assertEqual(recovered_payment_id, payment_id)
        ddb.update_item.assert_called_once()
        self.assertIn("lease_expires_at <= :now", ddb.update_item.call_args.kwargs["ConditionExpression"])

    def test_fraud_failure_uses_documented_fallback_threshold(self):
        payload = {"amount_minor": 2500, "payment_id": "pay_test"}
        with (
            patch.dict(os.environ, {"FRAUD_FN": "t5-fraud-scoring"}),
            patch.object(payment_api, "_invoke", side_effect=RuntimeError("unavailable")),
        ):
            allowed = payment_api._fraud_decision(payload, "tr_test")
            reviewed = payment_api._fraud_decision(
                {**payload, "amount_minor": 50_000}, "tr_test"
            )

        self.assertEqual(allowed["decision"], "allow")
        self.assertTrue(allowed["fallback_used"])
        self.assertEqual(reviewed["decision"], "review")

    def test_database_failure_returns_retryable_503_and_releases_reservation(self):
        with (
            patch.object(
                payment_api,
                "_reserve_idempotency",
                return_value=(None, "scoped-key", "pay_test"),
            ),
            patch.object(payment_api, "_payment_id", return_value="pay_test"),
            patch.object(
                payment_api,
                "_insert_processing",
                side_effect=payment_api.db.DatabaseUnavailableError("database down"),
            ),
            patch.object(payment_api, "_release_idempotency") as release,
        ):
            response = payment_api._create_payment(
                self.request_body, "same-key-123", "tr_test"
            )

        self.assertEqual(response["statusCode"], 503)
        self.assertEqual(response["headers"]["Retry-After"], "5")
        release.assert_called_once()

    def test_payment_is_saved_with_outbox_and_replayed_response(self):
        ddb = MagicMock()
        sqs = MagicMock()
        timestamp = datetime.now(timezone.utc)
        cursor = MagicMock()
        cursor.fetchone.return_value = (timestamp, timestamp)
        connection = MagicMock()
        connection.cursor.return_value = cursor

        @contextmanager
        def transaction():
            yield connection

        def client(name, **kwargs):
            return {"dynamodb": ddb, "sqs": sqs}[name]

        event = {
            "httpMethod": "POST",
            "path": "/v1/payments",
            "headers": {
                "Idempotency-Key": "same-key-123",
                "X-Trace-Id": "tr_test",
            },
            "body": json.dumps(self.request_body),
        }
        env = {
            "TABLE_IDEMPOTENCY": "t5-idempotency",
            "QUEUE_EVENTS_URL": "http://localhost/queue",
            "FRAUD_MODE": "local",
            "BANK_MODE": "local",
            "BANK_LATENCY_MS": "0",
            "BANK_ERROR_RATE": "0",
            "BANK_TIMEOUT_RATE": "0",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(payment_api.aws, "client", side_effect=client),
            patch.object(payment_api.db, "transaction", side_effect=transaction),
            patch.object(payment_api, "_sdk_config", return_value=None),
        ):
            response = payment_api.handler(event, None)

        self.assertEqual(response["statusCode"], 201)
        result = json.loads(response["body"])
        self.assertEqual(result["status"], "authorized")
        self.assertTrue(result["payment_id"].startswith("pay_"))
        self.assertEqual(result["trace_id"], "tr_test")
        self.assertEqual(ddb.put_item.call_count, 1)
        self.assertEqual(ddb.update_item.call_count, 1)
        self.assertEqual(sqs.send_message.call_count, 1)
        published_event = json.loads(sqs.send_message.call_args.kwargs["MessageBody"])
        self.assertEqual(published_event["event_type"], "payment.authorized")
        self.assertEqual(published_event["trace_id"], "tr_test")
        sql_statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(any("INSERT INTO payments" in sql for sql in sql_statements))
        self.assertTrue(any("UPDATE payments" in sql for sql in sql_statements))
        self.assertTrue(any("INSERT INTO outbox" in sql for sql in sql_statements))
        self.assertTrue(any("UPDATE outbox SET sent_at" in sql for sql in sql_statements))

    def test_sqs_failure_does_not_fail_committed_payment(self):
        ddb = MagicMock()
        timestamp = datetime.now(timezone.utc)
        cursor = MagicMock()
        cursor.fetchone.return_value = (timestamp, timestamp)
        connection = MagicMock()
        connection.cursor.return_value = cursor

        @contextmanager
        def transaction():
            yield connection

        def client(name, **kwargs):
            if name == "sqs":
                raise RuntimeError("queue unavailable")
            return ddb

        event = {
            "httpMethod": "POST",
            "path": "/v1/payments",
            "headers": {"Idempotency-Key": "same-key-456"},
            "body": json.dumps(self.request_body),
        }
        env = {
            "TABLE_IDEMPOTENCY": "t5-idempotency",
            "QUEUE_EVENTS_URL": "http://localhost/queue",
            "FRAUD_MODE": "local",
            "BANK_MODE": "local",
            "BANK_LATENCY_MS": "0",
            "BANK_ERROR_RATE": "0",
            "BANK_TIMEOUT_RATE": "0",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(payment_api.aws, "client", side_effect=client),
            patch.object(payment_api.db, "transaction", side_effect=transaction),
            patch.object(payment_api, "_sdk_config", return_value=None),
        ):
            response = payment_api.handler(event, None)

        self.assertEqual(response["statusCode"], 201)
        self.assertEqual(json.loads(response["body"])["status"], "authorized")
        self.assertEqual(ddb.update_item.call_count, 1)


if __name__ == "__main__":
    unittest.main()
