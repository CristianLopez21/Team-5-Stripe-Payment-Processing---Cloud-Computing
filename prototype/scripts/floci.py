#!/usr/bin/env python3
"""Local environment utilities without the AWS CLI or boto3 (owner: P1). Uses only the standard library.

  python3 scripts/floci.py status                    # queues (messages, in flight, DLQ) and functions
  python3 scripts/floci.py logs payment_api [-f]     # logs of a Lambda (-f = follow)
  python3 scripts/floci.py invoke outbox_relay '{}'  # invokes a Lambda and prints the response
  python3 scripts/floci.py purge payment_events      # empties a queue (or its DLQ: payment_events-dlq)

Works against Floci (http://localhost:4566 or $AWS_ENDPOINT_URL). Floci does not validate signatures by
default, so requests are sent unsigned.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566").rstrip("/")
ACCOUNT = "000000000000"
QUEUES = ["t5-payment-events", "t5-payment-events-dlq", "t5-notifications", "t5-notifications-dlq"]


def fn_name(arg: str) -> str:
    """payment_api -> t5-payment-api (also accepts the full name)."""
    return arg if arg.startswith("t5-") else "t5-" + arg.replace("_", "-")


def queue_url(name: str) -> str:
    return f"{ENDPOINT}/{ACCOUNT}/{name}"


class AwsError(Exception):
    def __init__(self, code, body):
        super().__init__(f"HTTP {code} {body[:300]}")
        self.code, self.body = code, body


def urlopen(req, timeout=30):
    """urlopen that turns 'Floci is down' into a clear message instead of a traceback."""
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise AwsError(e.code, e.read().decode(errors="replace"))
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise SystemExit(f"✗ could not connect to {ENDPOINT} ({getattr(e, 'reason', e)}). Did you run ./setup.sh?")


def call_json(target: str, body: dict, content_type: str) -> dict:
    req = urllib.request.Request(
        ENDPOINT + "/",
        data=json.dumps(body).encode(),
        headers={"Content-Type": content_type, "X-Amz-Target": target},
        method="POST",
    )
    with urlopen(req) as resp:
        return json.loads(resp.read() or b"{}")


def sqs(action: str, body: dict) -> dict:
    return call_json(f"AmazonSQS.{action}", body, "application/x-amz-json-1.0")


def logs_api(action: str, body: dict) -> dict:
    return call_json(f"Logs_20140328.{action}", body, "application/x-amz-json-1.1")


def cmd_status(_args):
    print(f"Floci: {ENDPOINT}\n")
    print(f"{'queue':<26}{'visible':>10}{'in flight':>10}{'delayed':>12}")
    for q in QUEUES:
        a = sqs("GetQueueAttributes", {"QueueUrl": queue_url(q), "AttributeNames": ["All"]}).get("Attributes", {})
        mark = "  ← check DLQ" if q.endswith("-dlq") and a.get("ApproximateNumberOfMessages", "0") != "0" else ""
        print(f"{q:<26}{a.get('ApproximateNumberOfMessages', '?'):>10}"
              f"{a.get('ApproximateNumberOfMessagesNotVisible', '?'):>10}"
              f"{a.get('ApproximateNumberOfMessagesDelayed', '?'):>12}{mark}")

    req = urllib.request.Request(f"{ENDPOINT}/2015-03-31/functions/")
    with urlopen(req) as resp:
        fns = json.loads(resp.read()).get("Functions", [])
    print(f"\n{'function':<22}{'runtime':<12}{'memory':>8}{'timeout':>9}")
    for f in sorted(fns, key=lambda f: f["FunctionName"]):
        if f["FunctionName"].startswith("t5-"):
            print(f"{f['FunctionName']:<22}{f.get('Runtime', ''):<12}{f.get('MemorySize', ''):>8}{f.get('Timeout', ''):>9}")


def cmd_logs(args):
    if not args:
        raise SystemExit("usage: floci.py logs <function> [-f]")
    group = f"/aws/lambda/{fn_name(args[0])}"
    follow = "-f" in args or "--follow" in args
    start = int((time.time() - 3600) * 1000)  # last hour
    seen = set()
    while True:
        body = {"logGroupName": group, "startTime": start, "limit": 10000}
        try:
            events = logs_api("FilterLogEvents", body).get("events", [])
        except AwsError as e:
            if "ResourceNotFound" not in e.body:
                raise
            events = []  # the log group is created on the function's first invocation
        for e in sorted(events, key=lambda e: (e.get("timestamp", 0), e.get("eventId", ""))):
            key = e.get("eventId") or (e.get("timestamp"), e.get("message"))
            if key in seen:
                continue
            seen.add(key)
            ts = time.strftime("%H:%M:%S", time.localtime(e.get("timestamp", 0) / 1000))
            print(f"{ts}  {e.get('message', '').rstrip()}", flush=True)
            start = max(start, e.get("timestamp", start))
        if not follow:
            if not seen:
                print(f"(no logs in {group} during the last hour)")
            return
        time.sleep(2)


def cmd_invoke(args):
    if not args:
        raise SystemExit("usage: floci.py invoke <function> [payload-json]")
    payload = (args[1] if len(args) > 1 else "{}").encode()
    url = f"{ENDPOINT}/2015-03-31/functions/{fn_name(args[0])}/invocations"
    req = urllib.request.Request(url, data=payload, method="POST")
    started = time.time()
    try:
        with urlopen(req, timeout=120) as resp:
            out = resp.read().decode(errors="replace")
            err = resp.headers.get("X-Amz-Function-Error")
    except AwsError as e:
        hint = " (does the function exist? check `make status`)" if e.code == 404 else ""
        raise SystemExit(f"✗ invoke {fn_name(args[0])}: HTTP {e.code} {e.body[:200]}{hint}")
    print(out)
    print(f"({(time.time() - started) * 1000:.0f} ms{', error: ' + err if err else ''})", file=sys.stderr)


def cmd_purge(args):
    if not args:
        raise SystemExit("usage: floci.py purge <queue>   e.g. payment_events or payment_events-dlq")
    name = fn_name(args[0])
    sqs("PurgeQueue", {"QueueUrl": queue_url(name)})
    print(f"✓ {name} purged")


COMMANDS = {"status": cmd_status, "logs": cmd_logs, "invoke": cmd_invoke, "purge": cmd_purge}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    try:
        COMMANDS[sys.argv[1]](sys.argv[2:])
    except AwsError as e:
        raise SystemExit(f"✗ {e}")
    except KeyboardInterrupt:
        pass
