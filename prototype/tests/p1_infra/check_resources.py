#!/usr/bin/env python3
"""Verifica que la infraestructura desplegada cumple contracts/resources.md (dueño: P1).

Solo librería estándar. Uso: python3 tests/p1_infra/check_resources.py   (o `make test-infra`)
Sale con código 1 si algún chequeo falla.
"""
import json
import os
import subprocess
import urllib.error
import urllib.request

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566").rstrip("/")
ACCOUNT = "000000000000"

# nombre -> (timeout, variables de entorno obligatorias según contracts/resources.md)
DB_ENV = {"DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"}
FUNCTIONS = {
    "t5-payment-api": (15, DB_ENV | {"TABLE_IDEMPOTENCY", "QUEUE_EVENTS_URL", "FRAUD_FN", "BANK_FN", "BANK_TIMEOUT_MS"}),
    "t5-fraud-scoring": (10, set()),
    "t5-bank-sim": (10, {"BANK_LATENCY_MS", "BANK_ERROR_RATE", "BANK_TIMEOUT_RATE"}),
    "t5-outbox-relay": (10, DB_ENV | {"QUEUE_EVENTS_URL", "OUTBOX_MIN_AGE_S"}),
    "t5-ledger-worker": (10, DB_ENV | {"QUEUE_NOTIFICATIONS_URL"}),
    "t5-webhook-worker": (10, {"TABLE_WEBHOOK_DELIVERIES", "WEBHOOK_ENDPOINT", "WEBHOOK_SECRET"}),
}
COMMON_ENV = {"AWS_ENDPOINT_URL", "LOG_LEVEL"}
MEMORY_MB = 256
QUEUES = ["t5-payment-events", "t5-notifications"]
TABLES = {"t5-idempotency": "idempotency_key", "t5-webhook-deliveries": "delivery_id"}
SQL_TABLES = {"payments", "outbox", "ledger_journals", "ledger_entries", "processed_events"}
ROUTES = {("POST", "/v1/payments"), ("GET", "/v1/payments/{payment_id}")}

failures = []


def check(name, ok, detail=""):
    print(f"  {'✓' if ok else '✗'} {name}{'' if ok else '  -> ' + detail}")
    if not ok:
        failures.append(name)


def http(method, path, body=None, target=None, ctype="application/json"):
    headers = {"Content-Type": ctype}
    if target:
        headers["X-Amz-Target"] = target
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(ENDPOINT + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"__error__": e.code, "__body__": e.read().decode(errors="replace")[:200]}


def main():
    print("Lambdas")
    fns = {f["FunctionName"]: f for f in http("GET", "/2015-03-31/functions/").get("Functions", [])}
    for name, (timeout, env_keys) in FUNCTIONS.items():
        f = fns.get(name)
        if not f:
            check(f"{name} existe", False, "no existe")
            continue
        check(f"{name}: python3.12, {MEMORY_MB} MB, timeout {timeout}s",
              f.get("Runtime") == "python3.12" and f.get("MemorySize") == MEMORY_MB and f.get("Timeout") == timeout,
              json.dumps({k: f.get(k) for k in ("Runtime", "MemorySize", "Timeout")}))
        env = set((f.get("Environment") or {}).get("Variables", {}))
        missing = (env_keys | COMMON_ENV) - env
        check(f"{name}: variables de entorno del contrato", not missing, f"faltan {sorted(missing)}")

    print("SQS")
    for q in QUEUES:
        attrs = http("POST", "/", {"QueueUrl": f"{ENDPOINT}/{ACCOUNT}/{q}", "AttributeNames": ["All"]},
                     "AmazonSQS.GetQueueAttributes", "application/x-amz-json-1.0").get("Attributes", {})
        redrive = json.loads(attrs.get("RedrivePolicy", "{}") or "{}")
        check(f"{q} con DLQ {q}-dlq (maxReceiveCount 5, visibilidad 60s)",
              redrive.get("deadLetterTargetArn", "").endswith(f":{q}-dlq")
              and int(redrive.get("maxReceiveCount", 0)) == 5 and attrs.get("VisibilityTimeout") == "60",
              json.dumps(redrive) or "sin atributos")

    mappings = http("GET", "/2015-03-31/event-source-mappings/").get("EventSourceMappings", [])
    pairs = {(m.get("EventSourceArn", "").split(":")[-1], m.get("FunctionArn", "").split(":")[-1]) for m in mappings}
    check("t5-payment-events -> t5-ledger-worker", ("t5-payment-events", "t5-ledger-worker") in pairs, str(pairs))
    check("t5-notifications -> t5-webhook-worker", ("t5-notifications", "t5-webhook-worker") in pairs, str(pairs))

    print("DynamoDB")
    for table, pk in TABLES.items():
        desc = http("POST", "/", {"TableName": table}, "DynamoDB_20120810.DescribeTable",
                    "application/x-amz-json-1.0").get("Table", {})
        keys = [k["AttributeName"] for k in desc.get("KeySchema", [])]
        ttl = http("POST", "/", {"TableName": table}, "DynamoDB_20120810.DescribeTimeToLive",
                   "application/x-amz-json-1.0").get("TimeToLiveDescription", {})
        check(f"{table} (PK {pk}, TTL expires_at)",
              keys == [pk] and ttl.get("AttributeName") == "expires_at"
              and ttl.get("TimeToLiveStatus") in ("ENABLED", "ENABLING"),
              f"keys={keys} ttl={ttl}")

    print("API Gateway")
    items = http("GET", "/restapis/t5api/resources").get("item", [])
    routes = {(m, r.get("path")) for r in items for m in (r.get("resourceMethods") or {})}
    for route in sorted(ROUTES):
        check(f"{route[0]} {route[1]}", route in routes, str(sorted(routes)))

    print("EventBridge")
    rules = http("POST", "/", {"NamePrefix": "t5-"}, "AWSEvents.ListRules", "application/x-amz-json-1.1").get("Rules", [])
    check("t5-outbox-relay-schedule rate(1 minute)",
          any(r.get("Name") == "t5-outbox-relay-schedule" and r.get("ScheduleExpression") == "rate(1 minute)" for r in rules),
          str(rules))
    targets = http("POST", "/", {"Rule": "t5-outbox-relay-schedule"}, "AWSEvents.ListTargetsByRule",
                   "application/x-amz-json-1.1").get("Targets", [])
    check("la regla invoca a t5-outbox-relay",
          any(t.get("Arn", "").endswith(":function:t5-outbox-relay") for t in targets), str(targets))

    print("PostgreSQL")

    def psql(sql):
        out = subprocess.run(["docker", "exec", "t5-postgres", "psql", "-U", "t5app", "-d", "payments", "-tAc", sql],
                             capture_output=True, text=True, timeout=20)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip() or "psql falló")
        return out.stdout.split()

    try:
        tables = set(psql("select tablename from pg_tables where schemaname='public'"))
        check("esquema de contracts/schema.sql aplicado", SQL_TABLES <= tables, f"faltan {SQL_TABLES - tables}")
        triggers = psql("select tgname from pg_trigger where tgrelid = 'ledger_entries'::regclass and not tgisinternal")
        check("trigger trg_journal_balanced (débitos = créditos)", "trg_journal_balanced" in triggers, str(triggers))
    except (FileNotFoundError, subprocess.TimeoutExpired, RuntimeError) as e:
        check("PostgreSQL accesible (contenedor t5-postgres)", False, str(e))

    print("Receptor de webhooks")
    try:
        with urllib.request.urlopen("http://localhost:8080/", timeout=5) as r:
            check("webhook-receiver responde en :8080", r.status == 200, f"HTTP {r.status}")
    except (urllib.error.URLError, OSError) as e:
        check("webhook-receiver responde en :8080", False, str(e))

    print()
    if failures:
        print(f"✗ {len(failures)} chequeo(s) fallaron")
        raise SystemExit(1)
    print("✓ toda la infraestructura del contrato está desplegada")


if __name__ == "__main__":
    main()
