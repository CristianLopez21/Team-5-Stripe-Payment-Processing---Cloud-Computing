"""Opt-in integration tests for the deployed Floci and PostgreSQL stack."""

import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import time
import unittest
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

PROTOTYPE_ROOT = Path(__file__).resolve().parents[2]
INTEGRATION_ENABLED = os.environ.get("P2_INTEGRATION") == "1"


def _generated_environment():
    path = PROTOTYPE_ROOT / ".env.generated"
    if not path.is_file():
        raise unittest.SkipTest("Run prototype/setup.sh before P2 integration tests")
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    return values


def _http_request(base_url, method, path, body=None, headers=None, timeout=20):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        base_url + path,
        data=data,
        headers=headers or {},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            return error.code, error.headers, json.loads(error.read() or b"{}")
        finally:
            error.close()


@unittest.skipUnless(INTEGRATION_ENABLED, "Set P2_INTEGRATION=1 to use local services")
class PaymentFlowIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        environment = _generated_environment()
        cls.environment = environment
        cls.api_base_url = environment["API_BASE_URL"]
        cls.event_schema = json.loads(
            (PROTOTYPE_ROOT / "contracts/events.schema.json").read_text(encoding="utf-8")
        )

    def _dynamodb_request(self, operation, payload):
        request = urllib.request.Request(
            self.environment["AWS_ENDPOINT_URL"] + "/",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/x-amz-json-1.0",
                "X-Amz-Target": f"DynamoDB_20120810.{operation}",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read() or b"{}")

    def _seed_stale_reservation(self, key, body, payment_id):
        normalized = json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        self._dynamodb_request(
            "PutItem",
            {
                "TableName": "t5-idempotency",
                "Item": {
                    "idempotency_key": {"S": f"{body['seller_id']}#{key}"},
                    "request_hash": {
                        "S": hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                    },
                    "state": {"S": "in_progress"},
                    "payment_id": {"S": payment_id},
                    "lease_expires_at": {"N": str(int(time.time()) - 1)},
                    "expires_at": {"N": str(int(time.time()) + 86_400)},
                },
            },
        )

    def _create_payment(self, token, amount=2500, key=None):
        key = key or str(uuid.uuid4())
        body = {
            "seller_id": "sel_p2_integration",
            "amount_minor": amount,
            "currency": "USD",
            "payment_method": {"token": token},
        }
        response = _http_request(
            self.api_base_url,
            "POST",
            "/v1/payments",
            body,
            {
                "Content-Type": "application/json",
                "Idempotency-Key": key,
                "X-Trace-Id": "tr_p2_integration",
            },
        )
        return key, body, response

    def _psql(self, statement):
        return subprocess.check_output(
            [
                "docker", "exec", "t5-postgres", "psql", "-U", "t5app",
                "-d", "payments", "-tA", "-c", statement,
            ],
            text=True,
            timeout=10,
        ).strip()

    def _assert_event_matches_schema(self, event):
        schema = self.event_schema
        self.assertTrue(set(schema["required"]) <= set(event))
        self.assertFalse(set(event) - set(schema["properties"]))
        for name, definition in schema["properties"].items():
            if name not in event:
                continue
            value = event[name]
            expected_types = definition.get("type")
            if expected_types:
                if isinstance(expected_types, str):
                    expected_types = [expected_types]
                type_checks = {
                    "string": lambda item: isinstance(item, str),
                    "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
                    "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
                    "boolean": lambda item: isinstance(item, bool),
                    "object": lambda item: isinstance(item, dict),
                    "null": lambda item: item is None,
                }
                self.assertTrue(
                    any(type_checks[type_name](value) for type_name in expected_types),
                    f"{name} has invalid type",
                )
            if "const" in definition:
                self.assertEqual(value, definition["const"])
            if "enum" in definition:
                self.assertIn(value, definition["enum"])
            if "minimum" in definition:
                self.assertGreaterEqual(value, definition["minimum"])
            if "pattern" in definition:
                self.assertRegex(value, re.compile(definition["pattern"]))
        datetime.fromisoformat(event["occurred_at"].replace("Z", "+00:00"))

    def _assert_outbox_event(self, payment_id, expected_status):
        result = self._psql(
            "SELECT json_build_object('payload', payload, 'sent', sent_at IS NOT NULL)::text "
            f"FROM outbox WHERE payment_id = '{payment_id}'"
        )
        record = json.loads(result)
        event = record["payload"]
        self._assert_event_matches_schema(event)
        self.assertEqual(event["status"], expected_status)
        self.assertEqual(event["event_type"], f"payment.{expected_status}")
        self.assertTrue(record["sent"], "Outbox row should be marked sent after SQS accepts the event")
        self.assertEqual(event["trace_id"], "tr_p2_integration")

    def test_terminal_payment_cases_and_outbox_schema(self):
        cases = (
            ("tok_visa_approved", 2500, 201, "authorized"),
            ("tok_card_declined", 2500, 402, "failed"),
            ("tok_review", 2500, 201, "requires_review"),
            ("tok_visa_approved", 1_000_000, 402, "failed"),
            ("tok_bank_error", 2500, 402, "failed"),
            ("tok_bank_timeout", 2500, 201, "pending"),
        )
        for token, amount, expected_http, expected_status in cases:
            with self.subTest(token=token, amount=amount):
                _, _, (status_code, _, response) = self._create_payment(token, amount)
                self.assertEqual(status_code, expected_http, response)
                self.assertEqual(response["status"], expected_status)
                self._assert_outbox_event(response["payment_id"], expected_status)

    def test_get_replay_and_hash_conflict(self):
        key, body, first = self._create_payment("tok_visa_approved")
        status, _, first_body = first
        replay_status, replay_headers, replay_body = _http_request(
            self.api_base_url,
            "POST",
            "/v1/payments",
            body,
            {"Content-Type": "application/json", "Idempotency-Key": key},
        )
        self.assertEqual(replay_status, status)
        self.assertEqual(replay_body, first_body)
        self.assertEqual(replay_headers.get("Idempotent-Replayed"), "true")

        conflict = dict(body)
        conflict["amount_minor"] += 1
        conflict_status, _, conflict_body = _http_request(
            self.api_base_url,
            "POST",
            "/v1/payments",
            conflict,
            {"Content-Type": "application/json", "Idempotency-Key": key},
        )
        self.assertEqual(conflict_status, 409, conflict_body)

        get_status, _, fetched = _http_request(
            self.api_base_url, "GET", f"/v1/payments/{first_body['payment_id']}"
        )
        self.assertEqual(get_status, 200)
        self.assertEqual(fetched["payment_id"], first_body["payment_id"])

    def test_ten_concurrent_requests_create_one_payment_and_event(self):
        key = str(uuid.uuid4())
        body = {
            "seller_id": "sel_p2_parallel",
            "amount_minor": 3500,
            "currency": "USD",
            "payment_method": {"token": "tok_visa_approved"},
        }

        def send(_):
            return _http_request(
                self.api_base_url,
                "POST",
                "/v1/payments",
                body,
                {"Content-Type": "application/json", "Idempotency-Key": key},
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            responses = list(pool.map(send, range(10)))

        self.assertTrue(all(status in {201, 409} for status, _, _ in responses))
        scoped_key = f"sel_p2_parallel#{key}"
        counts = self._psql(
            "SELECT COUNT(*), COUNT(DISTINCT payment_id) FROM payments "
            f"WHERE idempotency_key = '{scoped_key}'"
        )
        payment_count, distinct_payment_count = map(int, counts.split("|"))
        outbox_count = int(
            self._psql(
                "SELECT COUNT(*) FROM outbox WHERE payment_id IN "
                f"(SELECT payment_id FROM payments WHERE idempotency_key = '{scoped_key}')"
            )
        )
        self.assertEqual((payment_count, distinct_payment_count, outbox_count), (1, 1, 1))

    def test_expired_reservation_recovers_processing_payment_without_bank_retry(self):
        key = str(uuid.uuid4())
        payment_id = f"pay_recovery_{uuid.uuid4().hex}"
        seller_id = "sel_p2_recovery"
        scoped_key = f"{seller_id}#{key}"
        body = {
            "seller_id": seller_id,
            "amount_minor": 2500,
            "currency": "USD",
            "payment_method": {"token": "tok_visa_approved"},
        }
        self._psql(
            "INSERT INTO payments (payment_id, idempotency_key, seller_id, amount_minor, "
            "currency, status, trace_id) VALUES "
            f"('{payment_id}', '{scoped_key}', '{seller_id}', 2500, 'USD', "
            "'processing', 'tr_abandoned')"
        )
        self._seed_stale_reservation(key, body, payment_id)

        status, _, response = _http_request(
            self.api_base_url,
            "POST",
            "/v1/payments",
            body,
            {"Content-Type": "application/json", "Idempotency-Key": key},
        )

        self.assertEqual(status, 201, response)
        self.assertEqual(response["payment_id"], payment_id)
        self.assertEqual(response["status"], "pending")
        self.assertEqual(
            self._psql(f"SELECT status FROM payments WHERE payment_id = '{payment_id}'"),
            "pending",
        )
        record = json.loads(
            self._psql(
                "SELECT json_build_object('event_type', event_type, 'payload', payload, "
                "'sent', sent_at IS NOT NULL)::text "
                f"FROM outbox WHERE payment_id = '{payment_id}'"
            )
        )
        self._assert_event_matches_schema(record["payload"])
        self.assertEqual(record["event_type"], "payment.pending")
        self.assertEqual(record["payload"]["trace_id"], "tr_abandoned")
        self.assertTrue(record["sent"])

    def test_expired_reservation_without_payment_row_reuses_payment_id(self):
        key = str(uuid.uuid4())
        payment_id = f"pay_recovery_{uuid.uuid4().hex}"
        body = {
            "seller_id": "sel_p2_recovery",
            "amount_minor": 2500,
            "currency": "USD",
            "payment_method": {"token": "tok_visa_approved"},
        }
        self._seed_stale_reservation(key, body, payment_id)

        status, _, response = _http_request(
            self.api_base_url,
            "POST",
            "/v1/payments",
            body,
            {"Content-Type": "application/json", "Idempotency-Key": key},
        )

        self.assertEqual(status, 201, response)
        self.assertEqual(response["payment_id"], payment_id)
        self.assertEqual(response["status"], "authorized")
        self.assertEqual(
            self._psql(f"SELECT COUNT(*) FROM payments WHERE payment_id = '{payment_id}'"),
            "1",
        )


@unittest.skipUnless(
    INTEGRATION_ENABLED and os.environ.get("P2_TEST_DB_OUTAGE") == "1",
    "Set P2_INTEGRATION=1 and P2_TEST_DB_OUTAGE=1 to stop and restart local PostgreSQL",
)
class PaymentDatabaseOutageIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        environment = _generated_environment()
        cls.api_base_url = environment["API_BASE_URL"]

    def test_database_outage_returns_fast_503_and_allows_retry(self):
        key = str(uuid.uuid4())
        body = {
            "seller_id": "sel_p2_db_outage",
            "amount_minor": 4000,
            "currency": "USD",
            "payment_method": {"token": "tok_visa_approved"},
        }
        _http_request(
            self.api_base_url,
            "GET",
            f"/v1/payments/pay_{uuid.uuid4().hex}",
        )
        subprocess.run(["docker", "stop", "-t", "0", "t5-postgres"], check=True, timeout=10)
        try:
            started = time.monotonic()
            status, _, response = _http_request(
                self.api_base_url,
                "POST",
                "/v1/payments",
                body,
                {"Content-Type": "application/json", "Idempotency-Key": key},
                timeout=5,
            )
            elapsed = time.monotonic() - started
            self.assertEqual(status, 503, response)
            self.assertLess(elapsed, 3)
            self.assertEqual(response["error"]["code"], "service_unavailable")
        finally:
            subprocess.run(["docker", "start", "t5-postgres"], check=True, timeout=20)
            for _ in range(50):
                ready = subprocess.run(
                    [
                        "docker", "exec", "t5-postgres", "pg_isready",
                        "-q", "-U", "t5app", "-d", "payments",
                    ],
                    capture_output=True,
                    timeout=3,
                )
                if ready.returncode == 0:
                    break
                time.sleep(0.2)
            else:
                self.fail("PostgreSQL did not become ready after the outage test")

        retry_status, _, retry = _http_request(
            self.api_base_url,
            "POST",
            "/v1/payments",
            body,
            {"Content-Type": "application/json", "Idempotency-Key": key},
        )
        self.assertEqual(retry_status, 201, retry)
        self.assertEqual(retry["status"], "authorized")
