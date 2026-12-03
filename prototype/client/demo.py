#!/usr/bin/env python3
"""Run one public payment request and show its asynchronous processing evidence."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

if __package__:
    from .http_client import request_json
else:
    from http_client import request_json


ROOT = Path(__file__).resolve().parents[1]
_PAYMENT_ID = re.compile(r"^pay_[A-Za-z0-9]{20,}$")
_EVENT_ID = re.compile(r"^[0-9a-fA-F-]{36}$")


class DemoError(RuntimeError):
    pass


def _print_step(label, value):
    timestamp = datetime.now().astimezone().strftime("%H:%M:%S")
    color = "\033[36m" if sys.stdout.isatty() else ""
    reset = "\033[0m" if color else ""
    print(f"{color}[{timestamp}] {label}{reset}")
    print(json.dumps(value, indent=2, ensure_ascii=False, default=str))


def _run(command, *, timeout=30):
    result = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise DemoError(
            f"Comando falló ({result.returncode}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout.strip()


def _psql_json(query):
    db_user = os.environ.get("DB_USER")
    db_name = os.environ.get("DB_NAME")
    if not db_user or not db_name:
        raise DemoError("Faltan DB_USER/DB_NAME; carga prototype/.env.generated.")
    output = _run([
        "docker", "exec", "t5-postgres",
        "psql", "-X", "-A", "-t", "-q",
        "-U", db_user, "-d", db_name, "-c", query,
    ])
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        raise DemoError(f"psql no devolvió JSON: {output!r}") from error


def _outbox_rows(payment_id):
    if not _PAYMENT_ID.fullmatch(payment_id):
        raise DemoError(f"payment_id no cumple el patrón del contrato: {payment_id!r}")
    query = (
        "SELECT COALESCE(json_agg(row_to_json(r)), '[]'::json) "
        "FROM (SELECT event_id::text AS event_id, event_type, payload, created_at, "
        "sent_at, attempts FROM outbox "
        f"WHERE payment_id = '{payment_id}' ORDER BY created_at) AS r;"
    )
    return _psql_json(query)


def _ledger_rows(payment_id):
    query = (
        "SELECT COALESCE(json_agg(row_to_json(r)), '[]'::json) "
        "FROM (SELECT journal_id, event_id::text AS event_id, currency, created_at "
        "FROM ledger_journals "
        f"WHERE payment_id = '{payment_id}' ORDER BY created_at) AS r;"
    )
    return _psql_json(query)


def _ledger_log(payment_id):
    output = _run([
        sys.executable, "scripts/floci.py", "logs", "ledger_worker",
    ])
    matches = [line for line in output.splitlines() if payment_id in line]
    return matches


def _webhook_items(event_id):
    table_name = os.environ.get("TABLE_WEBHOOK_DELIVERIES")
    if not table_name:
        raise DemoError(
            "TABLE_WEBHOOK_DELIVERIES no está definido. Pide a P1 que exponga "
            "la variable en el entorno de demo (.env.generated); no se inventa "
            "ni se escribe el nombre del recurso en el cliente."
        )
    if not shutil.which("aws"):
        raise DemoError(
            "Falta AWS CLI para consultar la tabla DynamoDB desde el host. "
            "Instálalo o solicita una forma de consulta estándar compatible con Floci."
        )

    command = [
        "aws", "dynamodb", "scan",
        "--table-name", table_name,
        "--filter-expression", "event_id = :event_id",
        "--expression-attribute-values",
        json.dumps({":event_id": {"S": event_id}}, separators=(",", ":")),
        "--output", "json",
    ]
    endpoint = os.environ.get("AWS_ENDPOINT_URL")
    if endpoint:
        command.extend(["--endpoint-url", endpoint])
    output = _run(command, timeout=30)
    try:
        response = json.loads(output)
    except json.JSONDecodeError as error:
        raise DemoError(f"AWS CLI no devolvió JSON: {output!r}") from error
    return response.get("Items", [])


def run_demo(api_base_url, wait_seconds):
    if not api_base_url:
        raise DemoError("API_BASE_URL no está definido; ejecuta `make demo`.")
    if not os.environ.get("TABLE_WEBHOOK_DELIVERIES"):
        raise DemoError(
            "TABLE_WEBHOOK_DELIVERIES no está definido. Pide a P1 que exponga "
            "la variable en el entorno de demo (.env.generated); no se inventa "
            "ni se escribe el nombre del recurso en el cliente."
        )
    if not shutil.which("aws"):
        raise DemoError(
            "Falta AWS CLI para consultar la tabla DynamoDB desde el host. "
            "Instálalo o solicita una forma de consulta estándar compatible con Floci."
        )

    body = {
        "seller_id": "sel_123",
        "amount_minor": 2500,
        "currency": "USD",
        "payment_method": {"token": "tok_visa_approved"},
    }
    response = request_json(
        api_base_url,
        "POST",
        "/v1/payments",
        body,
        {"Idempotency-Key": str(uuid.uuid4())},
        timeout=45,
    )
    _print_step(f"POST /v1/payments — HTTP {response.status_code}", response.body)
    if response.status_code != 201:
        raise DemoError(f"El pago de demostración debía autorizarse; HTTP {response.status_code}.")

    payment_id = response.body.get("payment_id")
    if not isinstance(payment_id, str) or not _PAYMENT_ID.fullmatch(payment_id):
        raise DemoError(f"Respuesta sin payment_id válido del contrato: {response.body!r}")

    payment = request_json(api_base_url, "GET", f"/v1/payments/{payment_id}")
    _print_step(f"GET /v1/payments/{payment_id} — HTTP {payment.status_code}", payment.body)
    if payment.status_code != 200:
        raise DemoError(f"GET del pago devolvió HTTP {payment.status_code}.")

    outbox = _outbox_rows(payment_id)
    _print_step("PostgreSQL outbox", outbox)
    if not outbox:
        raise DemoError(f"No se encontró fila outbox para {payment_id}.")
    event_id = outbox[0].get("event_id")
    if not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id):
        raise DemoError(f"Fila outbox con event_id inválido: {outbox[0]!r}")

    deadline = time.monotonic() + wait_seconds
    ledger = []
    while time.monotonic() < deadline:
        ledger = _ledger_rows(payment_id)
        if ledger:
            break
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    _print_step("PostgreSQL ledger_journals", ledger)
    if not ledger:
        raise DemoError(
            f"No apareció el journal para {payment_id} en {wait_seconds}s; "
            "revisa `make logs FN=ledger_worker` y las colas."
        )

    logs = _ledger_log(payment_id)
    _print_step("Logs de ledger_worker para el pago", logs)
    if not logs:
        print("AVISO: no se encontró log coincidente en la última hora.")

    webhook = []
    while time.monotonic() < deadline:
        webhook = _webhook_items(event_id)
        if webhook:
            break
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    _print_step("DynamoDB webhook deliveries", webhook)
    if not webhook:
        raise DemoError(f"No apareció webhook delivery para event_id={event_id}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait-seconds", type=float, default=90)
    args = parser.parse_args()
    if args.wait_seconds < 0:
        parser.error("--wait-seconds debe ser >= 0")
    try:
        run_demo(os.environ.get("API_BASE_URL"), args.wait_seconds)
    except (DemoError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"ERROR demo: {error}") from error


if __name__ == "__main__":
    main()
