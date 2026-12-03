"""Test webhook receiver (owner: P1).

Simulates the merchant's endpoint. Responds 200 and logs each request as a single JSON line.
Variables:
  WEBHOOK_FAIL=1  -> responds 500 to everything (to test webhook_worker retries).
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def _respond(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._respond(200, {"status": "ok"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode(errors="replace")
        fail = os.environ.get("WEBHOOK_FAIL", "0") == "1"
        print(json.dumps({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "path": self.path,
            "signature": self.headers.get("Stripe-Signature"),
            "body": raw,
            "responded": 500 if fail else 200,
        }), flush=True)
        if fail:
            self._respond(500, {"error": "forced failure"})
        else:
            self._respond(200, {"received": True})

    def log_message(self, *args):
        pass  # the useful log line is already printed in do_POST


if __name__ == "__main__":
    # Multithreaded: webhook_worker delivers batches in parallel and P4 uses it in load tests.
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
