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
            f"Command failed ({result.returncode}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout.strip()


def _psql_json(query):
    db_user = os.environ.get("DB_USER")
    db_name = os.environ.get("DB_NAME")
    if not db_user or not db_name:
        raise DemoError("DB_USER/DB_NAME are missing; load prototype/.env.generated.")
    output = _run([
        "docker", "exec", "t5-postgres",
        "psql", "-X", "-A", "-t", "-q",
        "-U", db_user, "-d", db_name, "-c", query,
    ])
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        raise DemoError(f"psql did not return JSON: {output!r}") from error


def _outbox_rows(payment_id):
    if not _PAYMENT_ID.fullmatch(payment_id):
        raise DemoError(f"payment_id does not match the contract pattern: {payment_id!r}")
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
            "TABLE_WEBHOOK_DELIVERIES is not set. Ask P1 to expose the "
            "variable in the demo environment (.env.generated); the client does "
            "not invent or hardcode the resource name."
        )
    if not shutil.which("aws"):
        raise DemoError(
            "AWS CLI is required to query the DynamoDB table from the host. "
            "Install it or request a standard Floci-compatible query method."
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
        raise DemoError(f"AWS CLI did not return JSON: {output!r}") from error
    return response.get("Items", [])


def run_demo(api_base_url, wait_seconds):
    if not api_base_url:
        raise DemoError("API_BASE_URL is not set; run `make demo`.")
    if not os.environ.get("TABLE_WEBHOOK_DELIVERIES"):
        raise DemoError(
            "TABLE_WEBHOOK_DELIVERIES is not set. Ask P1 to expose the "
            "variable in the demo environment (.env.generated); the client does "
            "not invent or hardcode the resource name."
        )
    if not shutil.which("aws"):
        raise DemoError(
            "AWS CLI is required to query the DynamoDB table from the host. "
            "Install it or request a standard Floci-compatible query method."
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
        raise DemoError(f"The demo payment was expected to be authorized; got HTTP {response.status_code}.")

    payment_id = response.body.get("payment_id")
    if not isinstance(payment_id, str) or not _PAYMENT_ID.fullmatch(payment_id):
        raise DemoError(f"Response lacks a contract-valid payment_id: {response.body!r}")

    payment = request_json(api_base_url, "GET", f"/v1/payments/{payment_id}")
    _print_step(f"GET /v1/payments/{payment_id} — HTTP {payment.status_code}", payment.body)
    if payment.status_code != 200:
        raise DemoError(f"GET payment returned HTTP {payment.status_code}.")

    outbox = _outbox_rows(payment_id)
    _print_step("PostgreSQL outbox", outbox)
    if not outbox:
        raise DemoError(f"No outbox row found for {payment_id}.")
    event_id = outbox[0].get("event_id")
    if not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id):
        raise DemoError(f"Outbox row has an invalid event_id: {outbox[0]!r}")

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
            f"No journal appeared for {payment_id} within {wait_seconds}s; "
            "check `make logs FN=ledger_worker` and the queues."
        )

    logs = _ledger_log(payment_id)
    _print_step("ledger_worker logs for the payment", logs)
    if not logs:
        print("WARNING: no matching log line found in the last hour.")

    webhook = []
    while time.monotonic() < deadline:
        webhook = _webhook_items(event_id)
        if webhook:
            break
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    _print_step("DynamoDB webhook deliveries", webhook)
    if not webhook:
        raise DemoError(f"No webhook delivery appeared for event_id={event_id}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait-seconds", type=float, default=90)
    args = parser.parse_args()
    if args.wait_seconds < 0:
        parser.error("--wait-seconds must be >= 0")
    try:
        run_demo(os.environ.get("API_BASE_URL"), args.wait_seconds)
    except (DemoError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"ERROR demo: {error}") from error


if __name__ == "__main__":
    main()
