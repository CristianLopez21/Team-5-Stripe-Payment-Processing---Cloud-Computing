import contextlib
import io
import json
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from client.demo import DemoError, run_demo
from client.http_client import request_json
from client.loadtest import run_load_test
from client.mock_server import Handler, PaymentApi, make_server
from client.scenarios import run_scenarios


class PaymentApiClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server("127.0.0.1", 0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        Handler.api = PaymentApi()

    @staticmethod
    def _body(token="tok_visa_approved", amount=2500):
        return {
            "seller_id": "sel_123",
            "amount_minor": amount,
            "currency": "USD",
            "payment_method": {"token": token},
        }

    def test_create_replay_and_changed_body_conflict(self):
        key = str(uuid.uuid4())
        first = request_json(
            self.base_url, "POST", "/v1/payments", self._body(),
            {"Idempotency-Key": key},
        )
        replay = request_json(
            self.base_url, "POST", "/v1/payments", self._body(),
            {"Idempotency-Key": key},
        )
        conflict = request_json(
            self.base_url, "POST", "/v1/payments",
            self._body(token="tok_card_declined"),
            {"Idempotency-Key": key},
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.headers.get("idempotent-replayed"), "true")
        self.assertEqual(replay.body["payment_id"], first.body["payment_id"])
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.body["error"]["code"], "idempotency_conflict")

    def test_internal_call_tokens_map_to_contract_statuses(self):
        cases = (
            ("tok_card_declined", 2500, 402, "failed"),
            ("tok_review", 2500, 201, "requires_review"),
            ("tok_bank_timeout", 2500, 201, "pending"),
            ("tok_bank_error", 2500, 402, "failed"),
            ("tok_visa_approved", 1_000_000, 402, "failed"),
        )
        for token, amount, expected_code, expected_status in cases:
            with self.subTest(token=token, amount=amount):
                result = request_json(
                    self.base_url,
                    "POST",
                    "/v1/payments",
                    self._body(token, amount),
                    {"Idempotency-Key": str(uuid.uuid4())},
                )
                self.assertEqual(result.status_code, expected_code)
                self.assertEqual(result.body["status"], expected_status)

    def test_validation_and_get_not_found_use_error_contract(self):
        invalid = request_json(
            self.base_url,
            "POST",
            "/v1/payments",
            {**self._body(), "payment_method": {}},
            {"Idempotency-Key": str(uuid.uuid4())},
        )
        missing = request_json(
            self.base_url,
            "GET",
            "/v1/payments/pay_00000000000000000000",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.body["error"]["code"], "invalid_request")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.body["error"]["code"], "not_found")

    def test_scenario_suite_passes_against_mock(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            results = run_scenarios(self.base_url)
        self.assertEqual(len(results), 8)
        self.assertIn("PASS same-key replay", output.getvalue())

    def test_loadtest_records_successful_requests(self):
        import asyncio

        results = asyncio.run(run_load_test(
            self.base_url,
            rps=4,
            duration=1,
            concurrency=2,
        ))
        self.assertEqual(len(results), 4)
        self.assertTrue(all(result["http_code"] == 201 for result in results))
        self.assertTrue(all(result["success"] for result in results))

    def test_loadtest_retries_503_with_the_same_idempotency_key(self):
        class RetryHandler(BaseHTTPRequestHandler):
            attempts = 0
            keys = []

            def do_POST(self):
                type(self).attempts += 1
                type(self).keys.append(self.headers.get("Idempotency-Key"))
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                if type(self).attempts == 1:
                    status, body = 503, {"error": {"code": "service_unavailable", "message": "retry"}}
                else:
                    status, body = 201, {
                        "payment_id": "pay_0123456789abcdefghij",
                        "seller_id": "sel_123",
                        "amount_minor": 2500,
                        "currency": "USD",
                        "status": "authorized",
                        "created_at": "2026-12-01T00:00:00Z",
                    }
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                if status == 503:
                    self.send_header("Retry-After", "0")
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, _format, *_args):
                return

        import asyncio

        server = ThreadingHTTPServer(("127.0.0.1", 0), RetryHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            results = asyncio.run(run_load_test(
                f"http://127.0.0.1:{server.server_port}",
                rps=1,
                duration=1,
                concurrency=1,
                retry=True,
            ))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["attempts"], 2)
        self.assertTrue(results[0]["success"])
        self.assertEqual(RetryHandler.keys[0], RetryHandler.keys[1])

    def test_demo_requires_delivery_table_before_creating_a_payment(self):
        with patch.dict("os.environ", {"TABLE_WEBHOOK_DELIVERIES": ""}):
            with self.assertRaisesRegex(DemoError, "TABLE_WEBHOOK_DELIVERIES"):
                run_demo(self.base_url, wait_seconds=0)


if __name__ == "__main__":
    unittest.main()
