#!/usr/bin/env python3
"""Small standard-library mock for the public payment API contract."""

import argparse
import hashlib
import json
import re
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


_PAYMENT_ID = re.compile(r"^pay_[A-Za-z0-9]{20,}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")
_IDEMPOTENCY_KEY = re.compile(r"^.{8,64}$")


class PaymentApi:
    def __init__(self):
        self.payments = {}
        self.idempotency = {}
        self.lock = threading.Lock()

    @staticmethod
    def _error(status, code, message, trace_id):
        return status, {
            "error": {"code": code, "message": message, "trace_id": trace_id}
        }

    def create_payment(self, body, idempotency_key, trace_id):
        required = {"seller_id", "amount_minor", "currency", "payment_method"}
        allowed = required | {"description"}
        if not isinstance(body, dict) or required - body.keys() or body.keys() - allowed:
            return self._error(400, "invalid_request", "Invalid payment request", trace_id), {}

        seller_id = body["seller_id"]
        amount = body["amount_minor"]
        currency = body["currency"]
        payment_method = body["payment_method"]
        if (
            not isinstance(seller_id, str)
            or not seller_id
            or not isinstance(amount, int)
            or isinstance(amount, bool)
            or not 1 <= amount <= 99_999_999
            or not isinstance(currency, str)
            or not _CURRENCY.fullmatch(currency)
            or not isinstance(payment_method, dict)
            or not isinstance(payment_method.get("token"), str)
            or not payment_method["token"]
            or ("country" in payment_method and (
                not isinstance(payment_method["country"], str)
                or not _COUNTRY.fullmatch(payment_method["country"])
            ))
            or ("description" in body and (
                not isinstance(body["description"], str)
                or len(body["description"]) > 200
            ))
            or not isinstance(idempotency_key, str)
            or not _IDEMPOTENCY_KEY.fullmatch(idempotency_key)
        ):
            return self._error(400, "invalid_request", "Invalid payment request", trace_id), {}

        normalized = json.dumps(body, sort_keys=True, separators=(",", ":"))
        request_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        scoped_key = (seller_id, idempotency_key)
        with self.lock:
            previous = self.idempotency.get(scoped_key)
            if previous:
                if previous["request_hash"] != request_hash:
                    error = self._error(
                        409,
                        "idempotency_conflict",
                        "Idempotency-Key was already used with a different request",
                        trace_id,
                    )
                    return error, {}
                return (
                    previous["status"],
                    previous["body"],
                ), {"Idempotent-Replayed": "true"}

            payment_id = "pay_" + uuid.uuid4().hex
            token = payment_method["token"]
            fraud = {"decision": "allow", "score": 0.12, "fallback_used": False}
            if amount >= 1_000_000:
                fraud = {"decision": "block", "score": 0.99, "fallback_used": False}
                status, failure_reason = "failed", "fraud_blocked"
            elif amount >= 500_000 or token == "tok_review":
                fraud = {"decision": "review", "score": 0.75, "fallback_used": False}
                status, failure_reason = "requires_review", None
            elif token == "tok_card_declined":
                status, failure_reason = "failed", "card_declined"
            elif token == "tok_bank_error":
                status, failure_reason = "failed", "bank_error"
            elif token == "tok_bank_timeout":
                status, failure_reason = "pending", None
            else:
                status, failure_reason = "authorized", None

            now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            payment = {
                "payment_id": payment_id,
                "seller_id": seller_id,
                "amount_minor": amount,
                "currency": currency,
                "status": status,
                "failure_reason": failure_reason,
                "fraud": fraud,
                "trace_id": trace_id,
                "created_at": now,
                "updated_at": now,
            }
            response_status = 402 if failure_reason else 201
            self.payments[payment_id] = payment
            self.idempotency[scoped_key] = {
                "request_hash": request_hash,
                "status": response_status,
                "body": payment,
            }
            return (response_status, payment), {}


class Handler(BaseHTTPRequestHandler):
    api = PaymentApi()

    def _trace_id(self):
        return self.headers.get("X-Trace-Id") or f"tr_{uuid.uuid4().hex}"

    def _send_json(self, status, body, trace_id, extra_headers=None):
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Trace-Id", trace_id)
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        trace_id = self._trace_id()
        if self.path.rstrip("/") != "/v1/payments":
            status, body = PaymentApi._error(404, "not_found", "Route not found", trace_id)
            self._send_json(status, body, trace_id)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length))
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            status, body = PaymentApi._error(400, "invalid_request", "Body must be valid JSON", trace_id)
            self._send_json(status, body, trace_id)
            return

        (status, response_body), extra_headers = self.api.create_payment(
            body,
            self.headers.get("Idempotency-Key"),
            trace_id,
        )
        self._send_json(status, response_body, trace_id, extra_headers)

    def do_GET(self):
        trace_id = self._trace_id()
        match = re.fullmatch(r"/v1/payments/([^/]+)/?", self.path)
        if not match or not _PAYMENT_ID.fullmatch(match.group(1)):
            status, body = PaymentApi._error(404, "not_found", "Payment not found", trace_id)
            self._send_json(status, body, trace_id)
            return

        with self.api.lock:
            payment = self.api.payments.get(match.group(1))
        if payment is None:
            status, body = PaymentApi._error(404, "not_found", "Payment not found", trace_id)
            self._send_json(status, body, trace_id)
            return
        self._send_json(200, payment, trace_id)

    def log_message(self, _format, *_args):
        return


def make_server(host="127.0.0.1", port=8000):
    Handler.api = PaymentApi()
    return ThreadingHTTPServer((host, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = make_server(args.host, args.port)
    print(f"Mock API listening at http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
