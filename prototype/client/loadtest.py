#!/usr/bin/env python3
"""Asynchronous, rate-controlled load test for the public payment API."""

import argparse
import asyncio
import csv
import math
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = ROOT.parent / "delivery_4" / "evidence"
_PAYMENT_STATUSES = {
    "created", "processing", "authorized", "pending", "requires_review", "failed",
}


def _is_payment_response(body):
    return (
        isinstance(body, dict)
        and isinstance(body.get("payment_id"), str)
        and re.fullmatch(r"pay_[A-Za-z0-9]{20,}", body["payment_id"]) is not None
        and isinstance(body.get("seller_id"), str)
        and isinstance(body.get("amount_minor"), int)
        and not isinstance(body.get("amount_minor"), bool)
        and isinstance(body.get("currency"), str)
        and re.fullmatch(r"[A-Z]{3}", body["currency"]) is not None
        and body.get("status") in _PAYMENT_STATUSES
        and isinstance(body.get("created_at"), str)
    )


def _percentile(samples, percentile):
    if not samples:
        return 0
    ordered = sorted(samples)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def _retry_delay(value):
    try:
        return max(0.0, min(float(value), 30.0))
    except (TypeError, ValueError):
        return 1.0


async def run_load_test(
    api_base_url,
    rps,
    duration,
    concurrency,
    retry=False,
    timeout=30,
):
    total_slots = math.ceil(rps * duration)
    next_slot = 0
    slot_lock = asyncio.Lock()
    start = time.monotonic()
    measurements = []
    client_timeout = httpx.Timeout(timeout)

    async def worker(client):
        nonlocal next_slot
        while True:
            async with slot_lock:
                slot = next_slot
                next_slot += 1
            scheduled_offset = slot / rps
            if slot >= total_slots or scheduled_offset >= duration:
                return

            delay = start + scheduled_offset - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)

            key = str(uuid.uuid4())
            request_body = {
                "seller_id": "sel_123",
                "amount_minor": 2500,
                "currency": "USD",
                "payment_method": {"token": "tok_visa_approved"},
            }
            started = time.monotonic()
            status_code = 0
            payment_id = ""
            attempts = 0
            error = ""
            result = {}
            while True:
                attempts += 1
                try:
                    response = await client.post(
                        "/v1/payments",
                        json=request_body,
                        headers={"Idempotency-Key": key},
                    )
                    status_code = response.status_code
                    try:
                        result = response.json()
                    except ValueError as parse_error:
                        result = {}
                        error = f"invalid JSON response: {parse_error}"
                    if response.status_code in (201, 402) and not _is_payment_response(result):
                        error = "payment response is missing contract fields"
                    payment_id = result.get("payment_id", "") if isinstance(result, dict) else ""
                    if retry and status_code == 503 and attempts < 5:
                        await asyncio.sleep(_retry_delay(response.headers.get("Retry-After")))
                        continue
                    break
                except httpx.HTTPError as request_error:
                    error = str(request_error)
                    status_code = 0
                    break

            elapsed_ms = (time.monotonic() - started) * 1000
            measurements.append({
                "request_number": slot + 1,
                "scheduled_offset_s": f"{scheduled_offset:.6f}",
                "started_at_utc": datetime.now(timezone.utc).isoformat(),
                "http_code": status_code,
                "attempts": attempts,
                "latency_ms": f"{elapsed_ms:.3f}",
                "success": (
                    status_code in (201, 402)
                    and not error
                    and _is_payment_response(result)
                ),
                "payment_id": payment_id,
                "error": error,
            })

    async with httpx.AsyncClient(
        base_url=api_base_url.rstrip("/"),
        timeout=client_timeout,
    ) as client:
        await asyncio.gather(*(worker(client) for _ in range(concurrency)))

    return measurements


def _write_csv(path, measurements):
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "request_number", "scheduled_offset_s", "started_at_utc",
        "http_code", "attempts", "latency_ms", "success", "payment_id", "error",
    ]
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(measurements)


def _print_summary(measurements, duration, output_path):
    latencies = [float(row["latency_ms"]) for row in measurements]
    failures = sum(not row["success"] for row in measurements)
    completed = len(measurements)
    success_count = completed - failures
    error_rate = failures / completed if completed else 0
    throughput = completed / duration if duration else 0
    success_throughput = success_count / duration if duration else 0
    print(f"requests completed: {completed}")
    print(f"successful (HTTP 201/402): {success_count}")
    print(f"failed: {failures}")
    print(f"error rate: {error_rate:.2%}")
    print(f"throughput: {throughput:.2f} completed requests/s")
    print(f"successful throughput: {success_throughput:.2f} requests/s")
    print(f"latency p50: {_percentile(latencies, 0.50):.3f} ms")
    print(f"latency p95: {_percentile(latencies, 0.95):.3f} ms")
    print(f"latency p99: {_percentile(latencies, 0.99):.3f} ms")
    print(f"CSV: {output_path}")
    for row in measurements:
        if row["error"]:
            print(f"request {row['request_number']} error: {row['error']}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rps", type=float, required=True)
    parser.add_argument("--duration", type=float, required=True, help="seconds")
    parser.add_argument("--concurrency", type=int, required=True)
    parser.add_argument("--retry", action="store_true", help="retry 503 using the same idempotency key")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.rps <= 0 or args.duration <= 0 or args.concurrency <= 0 or args.timeout <= 0:
        parser.error("--rps, --duration, --concurrency y --timeout deben ser positivos")

    api_base_url = os.environ.get("API_BASE_URL")
    if not api_base_url:
        parser.error("API_BASE_URL no está definido; carga prototype/.env.generated")

    output = args.output or (
        DEFAULT_OUTPUT_DIR
        / f"loadtest-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
    )
    measurements = asyncio.run(run_load_test(
        api_base_url,
        args.rps,
        args.duration,
        args.concurrency,
        retry=args.retry,
        timeout=args.timeout,
    ))
    _write_csv(output, measurements)
    _print_summary(measurements, args.duration, output)


if __name__ == "__main__":
    main()
