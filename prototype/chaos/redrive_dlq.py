#!/usr/bin/env python3
"""Dead-letter-queue redrive helper for the asynchronous path (owner: P3).

Standard-library only, same approach as ``scripts/floci.py``: it talks to Floci (or
real SQS) over the JSON protocol, so it needs neither the AWS CLI nor boto3.

After Scenario C (database unavailable 2--5 minutes) a healthy message should never
reach a DLQ, because the 60 s visibility timeout and ``maxReceiveCount = 5`` give a
message about five minutes of retries. If a genuinely poisoned message does land on a
DLQ, this tool moves messages from a DLQ back to its source queue by receiving and
re-sending them (a portable equivalent of ``aws sqs start-message-move-task``).

Usage:
    python3 chaos/redrive_dlq.py payment_events     # t5-payment-events-dlq -> t5-payment-events
    python3 chaos/redrive_dlq.py notifications      # t5-notifications-dlq  -> t5-notifications
    python3 chaos/redrive_dlq.py payment_events --max 50
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566").rstrip("/")
ACCOUNT = "000000000000"
SOURCES = {"payment_events": "t5-payment-events", "notifications": "t5-notifications"}


def queue_url(name):
    return f"{ENDPOINT}/{ACCOUNT}/{name}"


def sqs(action, body):
    request = urllib.request.Request(
        ENDPOINT + "/",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/x-amz-json-1.0", "X-Amz-Target": f"AmazonSQS.{action}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"SQS {action} failed: HTTP {exc.code} {exc.read().decode(errors='replace')[:200]}")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise SystemExit(f"Could not reach {ENDPOINT} ({getattr(exc, 'reason', exc)}). Run ./setup.sh first.")


def redrive(source_key, max_messages):
    source = SOURCES[source_key]
    dlq_url = queue_url(f"{source}-dlq")
    main_url = queue_url(source)
    moved = 0
    while moved < max_messages:
        received = sqs("ReceiveMessage", {
            "QueueUrl": dlq_url, "MaxNumberOfMessages": 10, "WaitTimeSeconds": 1,
        }).get("Messages", [])
        if not received:
            break
        for message in received:
            if moved >= max_messages:
                break
            sqs("SendMessage", {"QueueUrl": main_url, "MessageBody": message["Body"]})
            sqs("DeleteMessage", {"QueueUrl": dlq_url, "ReceiptHandle": message["ReceiptHandle"]})
            moved += 1
            print(f"redriven {moved}: {message.get('MessageId', '?')}")
    print(f"Done. Moved {moved} message(s) from {source}-dlq back to {source}.")


def main():
    parser = argparse.ArgumentParser(description="Redrive a DLQ back to its source queue.")
    parser.add_argument("queue", choices=sorted(SOURCES), help="logical queue name")
    parser.add_argument("--max", type=int, default=1000, help="maximum messages to move")
    args = parser.parse_args()
    redrive(args.queue, args.max)


if __name__ == "__main__":
    sys.exit(main())
