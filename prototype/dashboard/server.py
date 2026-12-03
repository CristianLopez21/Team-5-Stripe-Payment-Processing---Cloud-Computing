#!/usr/bin/env python3
"""Local dashboard for the UC-01 prototype (standard library only).

    python3 dashboard/server.py            # http://127.0.0.1:8090
    DASHBOARD_PORT=9000 python3 dashboard/server.py

It serves a single-page app from dashboard/static/ and a small JSON API that reads the
running Floci environment: PostgreSQL (through `docker exec t5-postgres psql`), SQS,
DynamoDB, CloudWatch Logs and the API Gateway endpoint. It can also start a fixed list of
jobs (demo, scenarios, chaos A/B/C, load test, unit tests, relay, DLQ redrive). Nothing
outside that list can be executed, and the server only listens on 127.0.0.1.
"""
import csv
import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parent
REPO = PROTOTYPE.parent
STATIC = HERE / "static"
EVIDENCE = REPO / "delivery_4" / "evidence"
RUNS = PROTOTYPE / "build" / "dashboard"          # load-test CSVs started from the dashboard (git-ignored)

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566").rstrip("/")
ACCOUNT = "000000000000"
DEFAULT_API = "http://localhost:4566/restapis/t5api/dev/_user_request_"
QUEUES = ["t5-payment-events", "t5-payment-events-dlq", "t5-notifications", "t5-notifications-dlq"]
FUNCTIONS = ["payment_api", "fraud_scoring", "bank_sim", "outbox_relay", "ledger_worker", "webhook_worker"]
SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")


# ---------------------------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------------------------
def generated_env():
    """Values from prototype/.env.generated (written by setup.sh), without touching os.environ."""
    values = {}
    path = PROTOTYPE / ".env.generated"
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.removeprefix("export ").split("=", 1)
                values[key.strip()] = value.strip().strip("'\"")
    return values


def api_base():
    return os.environ.get("API_BASE_URL") or generated_env().get("API_BASE_URL") or DEFAULT_API


# ---------------------------------------------------------------------------------------------
# AWS (Floci) over plain HTTP, same approach as scripts/floci.py
# ---------------------------------------------------------------------------------------------
class Unavailable(Exception):
    pass


def aws_json(target, body, content_type="application/x-amz-json-1.0", timeout=10):
    req = urllib.request.Request(ENDPOINT + "/", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": content_type, "X-Amz-Target": target})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise Unavailable(f"{target}: HTTP {e.code} {e.read()[:200].decode(errors='replace')}")
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise Unavailable(f"Floci is not reachable at {ENDPOINT} ({getattr(e, 'reason', e)})")


def queue_depths():
    out = {}
    for q in QUEUES:
        attrs = aws_json("AmazonSQS.GetQueueAttributes",
                         {"QueueUrl": f"{ENDPOINT}/{ACCOUNT}/{q}", "AttributeNames": ["All"]}).get("Attributes", {})
        out[q] = {"visible": int(attrs.get("ApproximateNumberOfMessages", 0)),
                  "in_flight": int(attrs.get("ApproximateNumberOfMessagesNotVisible", 0)),
                  "delayed": int(attrs.get("ApproximateNumberOfMessagesDelayed", 0))}
    return out


def ddb_value(attr):
    """DynamoDB attribute value -> plain Python value."""
    (kind, value), = attr.items()
    if kind == "N":
        return float(value) if "." in value else int(value)
    if kind == "BOOL":
        return value
    return value


def webhook_deliveries(payment_id=None, limit=200):
    body = {"TableName": generated_env().get("TABLE_WEBHOOK_DELIVERIES", "t5-webhook-deliveries"), "Limit": 1000}
    if payment_id:
        body.update({"FilterExpression": "payment_id = :p", "ExpressionAttributeValues": {":p": {"S": payment_id}}})
    items = aws_json("DynamoDB_20120810.Scan", body).get("Items", [])
    rows = [{k: ddb_value(v) for k, v in item.items()} for item in items]
    if payment_id:  # in case the emulator ignores FilterExpression
        rows = [r for r in rows if r.get("payment_id") == payment_id]
    rows.sort(key=lambda r: str(r.get("updated_at", "")), reverse=True)
    return rows[:limit]


def function_logs(fn, contains="", minutes=30, limit=300):
    name = fn if fn.startswith("t5-") else "t5-" + fn.replace("_", "-")
    body = {"logGroupName": f"/aws/lambda/{name}", "startTime": int((time.time() - minutes * 60) * 1000),
            "limit": 10000}
    try:
        events = aws_json("Logs_20140328.FilterLogEvents", body, "application/x-amz-json-1.1").get("events", [])
    except Unavailable as e:
        if "ResourceNotFound" in str(e):
            return []          # log group appears on the first invocation
        raise
    events.sort(key=lambda e: (e.get("timestamp", 0), e.get("eventId", "")))
    out = []
    for e in events:
        msg = e.get("message", "").rstrip()
        if contains and contains not in msg:
            continue
        out.append({"ts": e.get("timestamp", 0), "function": name, "message": msg})
    return out[-limit:]


def lambda_functions():
    try:
        with urllib.request.urlopen(f"{ENDPOINT}/2015-03-31/functions/", timeout=10) as resp:
            fns = json.loads(resp.read()).get("Functions", [])
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise Unavailable(str(e))
    return sorted(({"name": f["FunctionName"], "runtime": f.get("Runtime"), "memory": f.get("MemorySize"),
                    "timeout": f.get("Timeout")} for f in fns if f["FunctionName"].startswith("t5-")),
                  key=lambda f: f["name"])


def invoke_function(fn, payload=b"{}"):
    name = "t5-" + fn.replace("_", "-")
    req = urllib.request.Request(f"{ENDPOINT}/2015-03-31/functions/{name}/invocations", data=payload, method="POST")
    started = time.time()
    with urllib.request.urlopen(req, timeout=120) as resp:
        return {"function": name, "ms": round((time.time() - started) * 1000),
                "error": resp.headers.get("X-Amz-Function-Error"), "body": resp.read().decode(errors="replace")}


# ---------------------------------------------------------------------------------------------
# PostgreSQL through the container (no psql needed on the host)
# ---------------------------------------------------------------------------------------------
def sql_json(query):
    """Runs a SELECT and returns its rows as a list of dicts."""
    wrapped = f"SELECT coalesce(json_agg(t), '[]'::json) FROM ({query}) t"
    try:
        proc = subprocess.run(["docker", "exec", "-i", "t5-postgres", "psql", "-U", "t5app", "-d", "payments",
                               "-At", "-v", "ON_ERROR_STOP=1", "-c", wrapped],
                              capture_output=True, text=True, timeout=15)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        raise Unavailable(f"PostgreSQL: {e}")
    if proc.returncode != 0:
        raise Unavailable("PostgreSQL: " + (proc.stderr.strip() or "container t5-postgres is not running"))
    return json.loads(proc.stdout.strip() or "[]")


def quote(value):
    if not SAFE_ID.match(value):
        raise ValueError("invalid identifier")
    return "'" + value + "'"


# ---------------------------------------------------------------------------------------------
# Payment API proxy
# ---------------------------------------------------------------------------------------------
def call_api(method, path, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(api_base().rstrip("/") + path, data=data, headers=hdrs, method=method)
    started = time.time()
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        resp = e
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise Unavailable(f"API Gateway not reachable ({getattr(e, 'reason', e)})")
    with resp:
        raw = resp.read().decode(errors="replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = raw
        return {"status": resp.status, "latency_ms": round((time.time() - started) * 1000),
                "headers": {k.lower(): v for k, v in resp.headers.items()}, "body": parsed,
                "request": {"method": method, "url": req.full_url, "headers": hdrs, "body": body}}


# ---------------------------------------------------------------------------------------------
# Jobs: a fixed whitelist, one at a time
# ---------------------------------------------------------------------------------------------
def _num(params, key, default, lo, hi):
    try:
        value = float(params.get(key, default))
    except (TypeError, ValueError):
        value = default
    value = max(lo, min(hi, value))
    return str(int(value)) if value == int(value) else str(value)


def _venv_python():
    venv = PROTOTYPE / "client" / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def build_job(name, params):
    """Returns (argv, extra_env, description). Raises KeyError for anything not whitelisted."""
    py = sys.executable
    if name == "demo":
        return [py, "client/demo.py"], {}, "Flujo de extremo a extremo (client/demo.py)"
    if name == "scenarios":
        return [py, "client/scenarios.py"], {}, "Casos funcionales (client/scenarios.py)"
    if name == "test-infra":
        return [py, "tests/p1_infra/check_resources.py"], {}, "Verifica los 42 recursos del contrato"
    if name in ("tests-p2", "tests-p3"):
        folder = "p2_sync" if name == "tests-p2" else "p3_async"
        return [py, "-m", "unittest", "discover", "-s", f"tests/{folder}", "-v"], {}, f"Pruebas unitarias {folder}"
    if name == "tests-p4":
        return [_venv_python(), "-m", "unittest", "discover", "-s", "tests/p4_client", "-t", ".", "-v"], {}, \
            "Pruebas del cliente (P4)"
    if name == "status":
        return [py, "scripts/floci.py", "status"], {}, "Estado de colas y funciones"
    if name == "relay":
        return [py, "scripts/floci.py", "invoke", "outbox_relay", "{}"], {}, "Invoca el outbox relay una vez"
    if name in ("redrive-events", "redrive-notifications"):
        src = "payment_events" if name == "redrive-events" else "notifications"
        return [py, "chaos/redrive_dlq.py", src], {}, f"Redrive de la DLQ de {src}"
    if name == "chaos-a":
        env = {"PRE_S": _num(params, "PRE_S", 10, 0, 120), "POST_S": _num(params, "POST_S", 30, 5, 300),
               "RATE": _num(params, "RATE", 4, 1, 20)}
        return ["bash", "chaos/scenario_a.sh"], env, "Escenario A: falla una instancia"
    if name == "chaos-b":
        env = {"DOWN_S": _num(params, "DOWN_S", 30, 5, 300), "PRE_S": _num(params, "PRE_S", 10, 0, 120),
               "POST_S": _num(params, "POST_S", 20, 5, 300), "RATE": _num(params, "RATE", 2, 1, 20)}
        return ["bash", "chaos/scenario_b.sh"], env, "Escenario B: cae una zona de disponibilidad"
    if name == "chaos-c":
        env = {"DOWN_S": _num(params, "DOWN_S", 180, 30, 300), "PRE_S": _num(params, "PRE_S", 15, 0, 120),
               "POST_S": _num(params, "POST_S", 90, 10, 300), "RATE": _num(params, "RATE", 3, 1, 20)}
        return ["bash", "chaos/scenario_c.sh"], env, "Escenario C: base de datos caída"
    if name == "loadtest":
        RUNS.mkdir(parents=True, exist_ok=True)
        rps, dur = _num(params, "rps", 5, 1, 100), _num(params, "duration", 30, 5, 600)
        out = RUNS / f"loadtest-{time.strftime('%Y%m%d-%H%M%S')}-{rps}rps.csv"
        argv = [_venv_python(), "client/loadtest.py", "--rps", rps, "--duration", dur,
                "--concurrency", _num(params, "concurrency", 16, 1, 128), "--output", str(out)]
        if params.get("retry", True):
            argv.append("--retry")
        return argv, {}, f"Prueba de carga {rps} req/s × {dur} s → {out.relative_to(REPO)}"
    raise KeyError(name)


class JobRunner:
    def __init__(self):
        self.lock = threading.Lock()
        self.job = None

    def start(self, name, params):
        argv, extra, desc = build_job(name, params)
        with self.lock:
            if self.job and self.job["state"] == "running":
                raise RuntimeError(f"ya hay un trabajo en curso: {self.job['name']}")
            env = {**os.environ, **generated_env(), **extra, "PYTHONUNBUFFERED": "1"}
            proc = subprocess.Popen(argv, cwd=PROTOTYPE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1, start_new_session=True)
            self.job = {"id": uuid.uuid4().hex[:8], "name": name, "description": desc, "argv": argv,
                        "env": extra, "state": "running", "exit_code": None, "started": time.time(),
                        "ended": None, "lines": [], "proc": proc}
            job = self.job
        threading.Thread(target=self._pump, args=(job,), daemon=True).start()
        return self.public(job)

    def _pump(self, job):
        for line in job["proc"].stdout:
            job["lines"].append(line.rstrip("\n"))
            if len(job["lines"]) > 20000:
                del job["lines"][:5000]
        job["exit_code"] = job["proc"].wait()
        job["ended"] = time.time()
        job["state"] = "ok" if job["exit_code"] == 0 else ("stopped" if job["state"] == "stopping" else "failed")

    def stop(self):
        job = self.job
        if job and job["state"] == "running":
            job["state"] = "stopping"
            try:
                os.killpg(job["proc"].pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        return self.public(job) if job else None

    def public(self, job, since=0):
        if not job:
            return None
        return {k: v for k, v in job.items() if k not in ("proc", "lines")} | \
               {"lines": job["lines"][since:], "next": len(job["lines"]),
                "command": " ".join([f"{k}={v}" for k, v in job["env"].items()] + job["argv"])}


JOBS = JobRunner()


# ---------------------------------------------------------------------------------------------
# Evidence (read-only)
# ---------------------------------------------------------------------------------------------
TEXT_EXT = {".txt", ".csv", ".log", ".md", ".json"}


def evidence_tree():
    out = []
    for root, label in ((EVIDENCE, "delivery_4/evidence"), (RUNS, "prototype/build/dashboard")):
        if not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file() and p.suffix in TEXT_EXT | {".png"}:
                out.append({"path": f"{label}/{p.relative_to(root)}", "size": p.stat().st_size,
                            "mtime": p.stat().st_mtime})
    return out


def resolve_evidence(rel):
    for root, label in ((EVIDENCE, "delivery_4/evidence"), (RUNS, "prototype/build/dashboard")):
        if rel.startswith(label + "/"):
            path = (root / rel[len(label) + 1:]).resolve()
            if path.is_file() and root.resolve() in path.parents:
                return path
    raise FileNotFoundError(rel)


def read_csv(path, max_rows=20000):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    return rows[:max_rows]


# ---------------------------------------------------------------------------------------------
# API handlers
# ---------------------------------------------------------------------------------------------
def h_health(_q, _b):
    out = {"floci": False, "postgres": False, "api": False, "webhook_receiver": False, "api_base": api_base(),
           "env_generated": (PROTOTYPE / ".env.generated").exists(), "venv": (PROTOTYPE / "client/.venv").exists()}
    try:
        with urllib.request.urlopen(ENDPOINT + "/_floci/health", timeout=3):
            out["floci"] = True
    except urllib.error.HTTPError:
        out["floci"] = True              # reachable, even if this path is not served
    except Exception:
        pass
    try:
        sql_json("SELECT 1 AS ok")
        out["postgres"] = True
    except Unavailable:
        pass
    try:
        out["api"] = call_api("GET", "/v1/payments/pay_healthcheck", timeout=20)["status"] == 404
    except Unavailable:
        pass
    try:
        urllib.request.urlopen("http://localhost:8080/", timeout=3)
        out["webhook_receiver"] = True
    except urllib.error.HTTPError:
        out["webhook_receiver"] = True
    except Exception:
        pass
    return out


def h_overview(_q, _b):
    out = {"errors": []}
    try:
        stats = sql_json("""
            SELECT (SELECT coalesce(json_object_agg(status, n), '{}'::json)
                      FROM (SELECT status, count(*) n FROM payments GROUP BY status) s) AS by_status,
                   (SELECT count(*) FROM payments) AS payments,
                   (SELECT count(*) FROM outbox) AS outbox_total,
                   (SELECT count(*) FROM outbox WHERE sent_at IS NULL) AS outbox_unsent,
                   (SELECT count(*) FROM ledger_journals) AS journals,
                   (SELECT count(*) FROM ledger_entries) AS entries,
                   (SELECT count(DISTINCT journal_id) FROM ledger_entries) AS posted_journals,
                   (SELECT count(*) FROM (SELECT j.payment_id FROM ledger_journals j
                                           WHERE EXISTS (SELECT 1 FROM ledger_entries e WHERE e.journal_id = j.journal_id)
                                           GROUP BY j.payment_id HAVING count(*) > 1) d) AS duplicated_journals,
                   (SELECT coalesce(sum(CASE WHEN direction='D' THEN amount_minor ELSE -amount_minor END), 0)
                      FROM ledger_entries) AS ledger_imbalance,
                   (SELECT count(*) FROM payments WHERE status='processing'
                       AND updated_at < now() - interval '1 minute') AS stuck_processing""")[0]
        out["db"] = stats
    except Unavailable as e:
        out["errors"].append(str(e))
    try:
        out["queues"] = queue_depths()
    except Unavailable as e:
        out["errors"].append(str(e))
    try:
        rows = webhook_deliveries(limit=100000)
        counts = {}
        for r in rows:
            counts[r.get("status", "?")] = counts.get(r.get("status", "?"), 0) + 1
        out["webhooks"] = counts
    except Unavailable as e:
        out["errors"].append(str(e))
    try:
        out["functions"] = lambda_functions()
    except Unavailable as e:
        out["errors"].append(str(e))
    return out


def h_payments_list(q, _b):
    limit = max(1, min(500, int(q.get("limit", ["50"])[0])))
    where = ""
    status = q.get("status", [""])[0]
    if status:
        where = f"WHERE p.status = {quote(status)}"
    return sql_json(f"""
        SELECT p.payment_id, p.seller_id, p.amount_minor, p.currency, p.status, p.failure_reason,
               p.fraud_decision, p.fraud_score, p.fraud_fallback, p.trace_id, p.created_at,
               (SELECT count(*) FROM outbox o WHERE o.payment_id = p.payment_id AND o.sent_at IS NOT NULL) AS events_sent,
               (SELECT count(*) FROM ledger_journals j WHERE j.payment_id = p.payment_id) AS journals
          FROM payments p {where} ORDER BY p.created_at DESC LIMIT {limit}""")


def h_payment_create(_q, body):
    req = body.get("request")
    headers = {}
    if not body.get("omit_key"):
        headers["Idempotency-Key"] = body.get("idempotency_key") or str(uuid.uuid4())
    return call_api("POST", "/v1/payments", req, headers)


def h_payment_get(pid):
    if not SAFE_ID.match(pid):
        raise ValueError("invalid payment id")
    return call_api("GET", "/v1/payments/" + pid)


def h_trace(pid):
    p = quote(pid)
    rows = sql_json(f"SELECT * FROM payments WHERE payment_id = {p}")
    if not rows:
        return {"payment": None}
    payment = rows[0]
    outbox = sql_json(f"SELECT event_id, event_type, payload, created_at, sent_at, attempts FROM outbox "
                      f"WHERE payment_id = {p} ORDER BY created_at")
    journals = sql_json(f"""
        SELECT j.journal_id, j.event_id, j.currency, j.created_at,
               (SELECT json_agg(json_build_object('account', e.account, 'direction', e.direction,
                                                  'amount_minor', e.amount_minor) ORDER BY e.entry_id)
                  FROM ledger_entries e WHERE e.journal_id = j.journal_id) AS entries,
               (SELECT processed_at FROM processed_events pe WHERE pe.event_id = j.event_id
                   AND pe.consumer = 'ledger_worker') AS processed_at
          FROM ledger_journals j WHERE j.payment_id = {p} ORDER BY j.created_at""")
    out = {"payment": payment, "outbox": outbox, "journals": journals, "errors": []}
    try:
        out["webhooks"] = webhook_deliveries(pid)
    except Unavailable as e:
        out["webhooks"] = []
        out["errors"].append(str(e))
    logs = []
    needles = {pid, payment.get("trace_id") or pid}
    for fn in FUNCTIONS:
        try:
            for line in function_logs(fn, minutes=24 * 60, limit=5000):
                if any(n and n in line["message"] for n in needles):
                    logs.append(line)
        except Unavailable as e:
            out["errors"].append(str(e))
    logs.sort(key=lambda l: l["ts"])
    out["logs"] = logs[-300:]
    return out


def h_ledger(_q, _b):
    balances = sql_json("""
        SELECT account,
               sum(CASE WHEN direction='D' THEN amount_minor ELSE 0 END) AS debits,
               sum(CASE WHEN direction='C' THEN amount_minor ELSE 0 END) AS credits,
               count(*) AS entries
          FROM ledger_entries GROUP BY account ORDER BY account""")
    journals = sql_json("""
        SELECT j.journal_id, j.payment_id, j.event_id, j.currency, j.created_at,
               (SELECT json_agg(json_build_object('account', e.account, 'direction', e.direction,
                                                  'amount_minor', e.amount_minor) ORDER BY e.entry_id)
                  FROM ledger_entries e WHERE e.journal_id = j.journal_id) AS entries
          FROM ledger_journals j ORDER BY j.created_at DESC LIMIT 30""")
    return {"balances": balances, "journals": journals}


def h_queues(_q, _b):
    return {"queues": queue_depths(), "ts": time.time()}


def h_webhooks(_q, _b):
    return webhook_deliveries(limit=100)


def h_logs(q, _b):
    fn = q.get("fn", ["payment_api"])[0]
    if fn not in FUNCTIONS:
        raise ValueError("unknown function")
    minutes = max(1, min(24 * 60, int(q.get("minutes", ["30"])[0])))
    return function_logs(fn, q.get("filter", [""])[0], minutes)


def h_invoke(_q, body):
    fn = body.get("fn")
    if fn not in FUNCTIONS:
        raise ValueError("unknown function")
    return invoke_function(fn, json.dumps(body.get("payload", {})).encode())


def h_jobs_start(_q, body):
    try:
        return JOBS.start(body.get("name", ""), body.get("params") or {})
    except KeyError:
        raise ValueError("job not allowed")


def h_jobs_current(q, _b):
    return JOBS.public(JOBS.job, int(q.get("since", ["0"])[0])) if JOBS.job else None


def h_jobs_stop(_q, _b):
    return JOBS.stop()


def h_evidence(_q, _b):
    return evidence_tree()


def h_evidence_file(q, _b):
    path = resolve_evidence(q.get("path", [""])[0])
    if path.suffix == ".csv":
        return {"kind": "csv", "rows": read_csv(path)}
    return {"kind": "text", "text": path.read_text(errors="replace")[:400_000]}


GET_ROUTES = {"/api/health": h_health, "/api/overview": h_overview, "/api/payments": h_payments_list,
              "/api/ledger": h_ledger, "/api/queues": h_queues, "/api/webhooks": h_webhooks, "/api/logs": h_logs,
              "/api/jobs/current": h_jobs_current, "/api/evidence": h_evidence,
              "/api/evidence/file": h_evidence_file}
POST_ROUTES = {"/api/payments": h_payment_create, "/api/invoke": h_invoke, "/api/jobs": h_jobs_start,
               "/api/jobs/stop": h_jobs_stop}
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css",
        ".svg": "image/svg+xml", ".png": "image/png"}


class Handler(BaseHTTPRequestHandler):
    server_version = "t5-dashboard/1.0"

    def log_message(self, fmt, *args):
        if os.environ.get("DASHBOARD_VERBOSE"):
            super().log_message(fmt, *args)

    def _send(self, code, payload, ctype="application/json; charset=utf-8"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _dispatch(self, fn, *args):
        try:
            self._send(200, fn(*args))
        except Unavailable as e:
            self._send(503, {"error": str(e)})
        except (ValueError, KeyError) as e:
            self._send(400, {"error": str(e)})
        except FileNotFoundError as e:
            self._send(404, {"error": f"not found: {e}"})
        except RuntimeError as e:
            self._send(409, {"error": str(e)})
        except Exception as e:  # keep the dashboard alive whatever happens
            self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if url.path in GET_ROUTES:
            return self._dispatch(GET_ROUTES[url.path], q, {})
        m = re.match(r"^/api/payments/([^/]+)(/trace)?$", url.path)
        if m:
            return self._dispatch(h_trace if m.group(2) else h_payment_get, m.group(1))
        if url.path == "/api/evidence/raw":
            try:
                path = resolve_evidence(q.get("path", [""])[0])
            except FileNotFoundError as e:
                return self._send(404, {"error": str(e)})
            return self._send(200, path.read_bytes(), MIME.get(path.suffix, "text/plain; charset=utf-8"))
        rel = "index.html" if url.path in ("/", "") else url.path.lstrip("/")
        path = (STATIC / rel).resolve()
        if STATIC.resolve() in path.parents and path.is_file():
            return self._send(200, path.read_bytes(), MIME.get(path.suffix, "application/octet-stream"))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid JSON"})
        if url.path in POST_ROUTES:
            return self._dispatch(POST_ROUTES[url.path], {}, body)
        self._send(404, {"error": "not found"})


def main():
    host = os.environ.get("DASHBOARD_HOST", "127.0.0.1")
    port = int(os.environ.get("DASHBOARD_PORT", "8090"))
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    print(f"T5 dashboard on http://{host}:{port}  (Floci: {ENDPOINT}, API: {api_base()})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        JOBS.stop()


if __name__ == "__main__":
    main()
