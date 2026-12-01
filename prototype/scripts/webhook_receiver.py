"""Receptor de webhooks de prueba (dueño: P1).

Simula el endpoint del vendedor. Responde 200 y registra cada petición en una línea JSON.
Variables:
  WEBHOOK_FAIL=1  -> responde 500 a todo (para probar reintentos del webhook_worker).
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
        pass  # el log útil ya se imprime en do_POST


if __name__ == "__main__":
    # Multihilo: webhook_worker entrega lotes en paralelo y P4 lo usa en pruebas de carga.
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
