"""Synchronous payment API: validation, idempotency, authorization, and outbox."""

import base64
import hashlib
import json
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import unquote

from common import aws, db
from common.log import log

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_IDEMPOTENCY_TTL_SECONDS = 86_400
_IDEMPOTENCY_LEASE_SECONDS = 20
_PAYMENT_FIELDS = {
    "seller_id",
    "amount_minor",
    "currency",
    "payment_method",
    "description",
}


class RequestValidationError(ValueError):
    """Raised when an incoming payment request violates the API contract."""


class IdempotencyStoreUnavailableError(RuntimeError):
    """Raised when the idempotency record cannot be safely persisted."""


class PaymentRecoveryError(RuntimeError):
    """Raised when PostgreSQL state cannot be reconciled into a valid payment response."""


def _json_response(status_code, body, headers=None):
    response_headers = {"Content-Type": "application/json"}
    if headers:
        response_headers.update(headers)
    return {
        "statusCode": status_code,
        "headers": response_headers,
        "body": json.dumps(body, separators=(",", ":"), default=str),
    }


def _error(status_code, code, message, trace_id, headers=None):
    body = {"error": {"code": code, "message": message, "trace_id": trace_id}}
    response_headers = {"X-Trace-Id": trace_id}
    if headers:
        response_headers.update(headers)
    return _json_response(status_code, body, response_headers)


def _headers(event):
    return {str(key).lower(): value for key, value in (event.get("headers") or {}).items()}


def _trace_id(event):
    supplied = _headers(event).get("x-trace-id")
    return str(supplied) if supplied else f"tr_{uuid.uuid4().hex}"


def _request_body(event):
    body = event.get("body")
    if event.get("isBase64Encoded"):
        try:
            body = base64.b64decode(body or "", validate=True).decode("utf-8")
        except (TypeError, ValueError, UnicodeDecodeError) as exc:
            raise RequestValidationError("body must be valid base64-encoded JSON") from exc
    if isinstance(body, dict):
        parsed = body
    else:
        try:
            parsed = json.loads(body) if isinstance(body, str) else None
        except (json.JSONDecodeError, TypeError) as exc:
            raise RequestValidationError("body must be valid JSON") from exc
    if not isinstance(parsed, dict):
        raise RequestValidationError("body must be a JSON object")
    return parsed


def _validate_request(body, headers):
    unknown = set(body) - _PAYMENT_FIELDS
    if unknown:
        raise RequestValidationError(f"unknown request fields: {', '.join(sorted(unknown))}")

    seller_id = body.get("seller_id")
    if not isinstance(seller_id, str) or not seller_id.strip():
        raise RequestValidationError("seller_id must be a non-empty string")

    amount = body.get("amount_minor")
    if (
        not isinstance(amount, int)
        or isinstance(amount, bool)
        or not 1 <= amount <= 99_999_999
    ):
        raise RequestValidationError("amount_minor must be an integer between 1 and 99999999")

    currency = body.get("currency")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise RequestValidationError("currency must be a three-letter uppercase code")

    payment_method = body.get("payment_method")
    if not isinstance(payment_method, dict):
        raise RequestValidationError("payment_method must be an object")
    if set(payment_method) - {"token", "country"}:
        raise RequestValidationError("payment_method contains unsupported fields")
    token = payment_method.get("token")
    if not isinstance(token, str) or not token.strip():
        raise RequestValidationError("payment_method.token must be a non-empty string")
    country = payment_method.get("country")
    if "country" in payment_method and (
        not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country)
    ):
        raise RequestValidationError("payment_method.country must be a two-letter uppercase code")

    description = body.get("description")
    if "description" in body and (
        not isinstance(description, str) or len(description) > 200
    ):
        raise RequestValidationError("description must be a string of at most 200 characters")

    idempotency_key = headers.get("idempotency-key")
    if not isinstance(idempotency_key, str) or not 8 <= len(idempotency_key) <= 64:
        raise RequestValidationError("Idempotency-Key must contain between 8 and 64 characters")

    return idempotency_key


def _payment_id():
    timestamp_ms = int(time.time() * 1000)
    value = (timestamp_ms << 80) | secrets.randbits(80)
    encoded = []
    for _ in range(26):
        encoded.append(_CROCKFORD[value & 31])
        value >>= 5
    return "pay_" + "".join(reversed(encoded))


def _request_hash(body):
    normalized = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _ddb_value(value):
    if isinstance(value, bool):
        return {"BOOL": value}
    if isinstance(value, int):
        return {"N": str(value)}
    return {"S": str(value)}


def _ddb_item(item):
    result = {}
    for key, value in item.items():
        if "S" in value:
            result[key] = value["S"]
        elif "N" in value:
            result[key] = int(value["N"])
        elif "BOOL" in value:
            result[key] = value["BOOL"]
    return result


def _conditional_failure(exc):
    return (
        getattr(exc, "response", {})
        .get("Error", {})
        .get("Code")
        == "ConditionalCheckFailedException"
    )


def _reserve_idempotency(idempotency_key, request_hash, trace_id, payment_id=None):
    table_name = os.environ["TABLE_IDEMPOTENCY"]
    item_key = idempotency_key
    payment_id = payment_id or _payment_id()
    now = int(time.time())

    try:
        table = aws.client("dynamodb")
        table.put_item(
            TableName=table_name,
            Item={
                "idempotency_key": {"S": item_key},
                "request_hash": {"S": request_hash},
                "state": {"S": "in_progress"},
                "payment_id": {"S": payment_id},
                "lease_expires_at": {"N": str(now + _IDEMPOTENCY_LEASE_SECONDS)},
                "expires_at": {"N": str(now + _IDEMPOTENCY_TTL_SECONDS)},
            },
            ConditionExpression="attribute_not_exists(idempotency_key)",
        )
        return None, item_key, payment_id
    except Exception as exc:
        if not _conditional_failure(exc):
            log("ERROR", "Could not reserve idempotency key", trace_id=trace_id, error=str(exc))
            return _error(
                503, "service_unavailable", "Idempotency service unavailable", trace_id,
                {"Retry-After": "5"},
            ), item_key, payment_id

    try:
        existing = table.get_item(
            TableName=table_name,
            Key={"idempotency_key": {"S": item_key}},
            ConsistentRead=True,
        ).get("Item")
    except Exception as exc:
        log("ERROR", "Could not read idempotency record", trace_id=trace_id, error=str(exc))
        return _error(
            503, "service_unavailable", "Idempotency service unavailable", trace_id,
            {"Retry-After": "5"},
        ), item_key, payment_id

    if not existing:
        return _error(
            503, "service_unavailable", "Could not verify idempotency key", trace_id,
            {"Retry-After": "5"},
        ), item_key, payment_id

    record = _ddb_item(existing)
    if record.get("request_hash") != request_hash:
        return _error(409, "idempotency_conflict", "Idempotency-Key was used with a different request", trace_id), item_key, payment_id
    if record.get("state") == "completed":
        try:
            replay_body = json.loads(record["response_body"])
            status = int(record["response_status"])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            log("ERROR", "Completed idempotency record is invalid", trace_id=trace_id, error=str(exc))
            return _error(503, "service_unavailable", "Could not replay payment response", trace_id), item_key, payment_id
        log("INFO", "Replaying idempotent payment response", trace_id=trace_id, payment_id=record.get("payment_id"))
        return _json_response(
            status,
            replay_body,
            {"Idempotent-Replayed": "true", "X-Trace-Id": trace_id},
        ), item_key, record.get("payment_id", payment_id)

    lease_expires_at = record.get("lease_expires_at")
    if lease_expires_at is None and isinstance(record.get("expires_at"), int):
        created_at = record["expires_at"] - _IDEMPOTENCY_TTL_SECONDS
        lease_expires_at = created_at + _IDEMPOTENCY_LEASE_SECONDS
    if not isinstance(lease_expires_at, int) or lease_expires_at > now:
        retry_after = max(1, lease_expires_at - now) if isinstance(lease_expires_at, int) else 5
        return _error(
            409,
            "idempotency_conflict",
            "request in progress",
            trace_id,
            {"Retry-After": str(retry_after)},
        ), item_key, record.get("payment_id", payment_id)

    return _recover_abandoned_request(
        table, table_name, item_key, request_hash, record, payment_id, trace_id
    )


def _recover_abandoned_request(table, table_name, item_key, request_hash, record, payment_id, trace_id):
    payment_id = record.get("payment_id", payment_id)
    now = int(time.time())
    try:
        table.update_item(
            TableName=table_name,
            Key={"idempotency_key": {"S": item_key}},
            UpdateExpression="SET lease_expires_at = :lease, payment_id = :payment_id",
            ConditionExpression=(
                "#state = :state AND request_hash = :request_hash AND "
                "(lease_expires_at <= :now OR attribute_not_exists(lease_expires_at))"
            ),
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={
                ":state": {"S": "in_progress"},
                ":request_hash": {"S": request_hash},
                ":now": {"N": str(now)},
                ":lease": {"N": str(now + _IDEMPOTENCY_LEASE_SECONDS)},
                ":payment_id": {"S": payment_id},
            },
        )
    except Exception as exc:
        if _conditional_failure(exc):
            return _error(
                409, "idempotency_conflict", "request in progress", trace_id,
                {"Retry-After": "1"},
            ), item_key, payment_id
        log("ERROR", "Could not reclaim abandoned idempotency key", trace_id=trace_id, error=str(exc))
        return _error(
            503, "service_unavailable", "Idempotency service unavailable", trace_id,
            {"Retry-After": "5"},
        ), item_key, payment_id

    try:
        recovered = _recover_payment_state(item_key, trace_id)
    except db.DatabaseUnavailableError as exc:
        log("ERROR", "Could not inspect abandoned payment", trace_id=trace_id, error=str(exc))
        return _error(
            503, "service_unavailable", "Payment database unavailable", trace_id,
            {"Retry-After": str(_IDEMPOTENCY_LEASE_SECONDS)},
        ), item_key, payment_id
    except PaymentRecoveryError as exc:
        log("ERROR", "Abandoned payment state is inconsistent", trace_id=trace_id, error=str(exc))
        return _error(
            503, "service_unavailable", "Could not reconcile abandoned payment", trace_id,
            {"Retry-After": str(_IDEMPOTENCY_LEASE_SECONDS)},
        ), item_key, payment_id

    if recovered is not None:
        row, event, sent = recovered
        payment_id = row[0]
        response_body = _payment_response_from_row(row)
        status_code = 402 if row[4] == "failed" else 201
        if not sent:
            _publish_event(event, trace_id)
        try:
            _complete_idempotency(
                item_key, request_hash, payment_id, status_code, response_body, trace_id
            )
        except IdempotencyStoreUnavailableError:
            return _error(
                503,
                "service_unavailable",
                "Could not save recovered payment response; retry with the same key",
                trace_id,
                {"Retry-After": "5"},
            ), item_key, payment_id
        log(
            "INFO",
            "Recovered abandoned payment from PostgreSQL",
            trace_id=trace_id,
            payment_id=payment_id,
            event_id=event["event_id"],
            status=response_body["status"],
        )
        return _json_response(
            status_code,
            response_body,
            {"Idempotent-Replayed": "true", "X-Trace-Id": trace_id},
        ), item_key, payment_id

    log("WARNING", "Reclaimed abandoned payment reservation", trace_id=trace_id, payment_id=payment_id)
    return None, item_key, payment_id


def _recover_payment_state(scoped_key, trace_id):
    with db.transaction() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                """
                SELECT p.payment_id, p.seller_id, p.amount_minor, p.currency, p.status,
                       p.failure_reason, p.fraud_decision, p.fraud_score, p.fraud_fallback,
                       p.bank_reference, p.trace_id, p.created_at, p.updated_at,
                       o.event_id, o.payload, o.sent_at
                  FROM payments p
                  LEFT JOIN outbox o ON o.payment_id = p.payment_id
                 WHERE p.idempotency_key = %s
                 FOR UPDATE OF p
                """,
                (scoped_key,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            row = tuple(row)

            if row[4] == "processing":
                event_id = str(uuid.uuid4())
                occurred_at = datetime.now(timezone.utc)
                event = {
                    "event_id": event_id,
                    "event_type": "payment.pending",
                    "schema_version": 1,
                    "payment_id": row[0],
                    "seller_id": row[1],
                    "amount_minor": row[2],
                    "currency": row[3].strip(),
                    "status": "pending",
                    "failure_reason": None,
                    "occurred_at": _isoformat(occurred_at),
                    "trace_id": row[10],
                }
                cursor.execute(
                    """
                    UPDATE payments
                       SET status = 'pending', updated_at = now()
                     WHERE payment_id = %s AND status = 'processing'
                    RETURNING updated_at
                    """,
                    (row[0],),
                )
                updated_at = cursor.fetchone()
                if updated_at is None:
                    raise PaymentRecoveryError(f"Payment {row[0]} changed during recovery")
                cursor.execute(
                    """
                    INSERT INTO outbox (event_id, payment_id, event_type, payload)
                    VALUES (%s::uuid, %s, %s, CAST(%s AS JSONB))
                    """,
                    (event_id, row[0], event["event_type"], json.dumps(event, separators=(",", ":"))),
                )
                row = (
                    row[:4]
                    + ("pending", None)
                    + row[6:12]
                    + (updated_at[0], event_id, event, None)
                )
            elif row[13] is None or row[14] is None:
                raise PaymentRecoveryError(f"Final payment {row[0]} has no outbox event")
            else:
                event = row[14]
                if isinstance(event, str):
                    try:
                        event = json.loads(event)
                    except json.JSONDecodeError as exc:
                        raise PaymentRecoveryError(
                            f"Outbox event for payment {row[0]} is not valid JSON"
                        ) from exc
                if not isinstance(event, dict):
                    raise PaymentRecoveryError(
                        f"Outbox event for payment {row[0]} is not a JSON object"
                    )
                row = row[:14] + (event,) + row[15:]
        finally:
            cursor.close()

    sent = row[15] is not None
    return row, event, sent


def _payment_response_from_row(row):
    response_body = {
        "payment_id": row[0],
        "seller_id": row[1],
        "amount_minor": row[2],
        "currency": row[3].strip(),
        "status": row[4],
        "failure_reason": row[5],
        "trace_id": row[10],
        "created_at": _isoformat(row[11]),
        "updated_at": _isoformat(row[12]),
    }
    if row[6] is not None:
        response_body["fraud"] = {
            "decision": row[6],
            "score": float(row[7]) if row[7] is not None else None,
            "fallback_used": row[8],
        }
    return response_body


def _release_idempotency(item_key, request_hash, trace_id):
    try:
        aws.client("dynamodb").delete_item(
            TableName=os.environ["TABLE_IDEMPOTENCY"],
            Key={"idempotency_key": {"S": item_key}},
            ConditionExpression="#state = :state AND request_hash = :request_hash",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={
                ":state": {"S": "in_progress"},
                ":request_hash": {"S": request_hash},
            },
        )
    except Exception as exc:
        log("ERROR", "Could not release idempotency reservation", trace_id=trace_id, error=str(exc))


def _complete_idempotency(item_key, request_hash, payment_id, status, body, trace_id):
    try:
        aws.client("dynamodb").update_item(
            TableName=os.environ["TABLE_IDEMPOTENCY"],
            Key={"idempotency_key": {"S": item_key}},
            UpdateExpression=(
                "SET #state = :completed, payment_id = :payment_id, "
                "response_status = :status, response_body = :body "
                "REMOVE lease_expires_at"
            ),
            ConditionExpression="#state = :in_progress AND request_hash = :request_hash",
            ExpressionAttributeNames={"#state": "state"},
            ExpressionAttributeValues={
                ":completed": {"S": "completed"},
                ":in_progress": {"S": "in_progress"},
                ":request_hash": {"S": request_hash},
                ":payment_id": {"S": payment_id},
                ":status": {"N": str(status)},
                ":body": {"S": json.dumps(body, separators=(",", ":"), default=str)},
            },
        )
    except Exception as exc:
        log("ERROR", "Could not complete idempotency record", trace_id=trace_id, payment_id=payment_id, error=str(exc))
        raise IdempotencyStoreUnavailableError("Could not save idempotent response") from exc


def _sdk_config(read_timeout):
    from botocore.config import Config

    return Config(
        connect_timeout=min(2, read_timeout),
        read_timeout=read_timeout,
        retries={"max_attempts": 0},
    )


def _invoke(function_name, payload, read_timeout):
    response = aws.client("lambda", config=_sdk_config(read_timeout)).invoke(
        FunctionName=function_name,
        InvocationType="RequestResponse",
        Payload=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
    )
    if response.get("FunctionError"):
        raise RuntimeError(f"Lambda {function_name} returned {response['FunctionError']}")
    result = json.loads(response["Payload"].read())
    if not isinstance(result, dict):
        raise ValueError(f"Lambda {function_name} returned a non-object response")
    return result


def _is_timeout(exc):
    return isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower()


def _fraud_decision(payload, trace_id):
    try:
        if os.environ.get("FRAUD_MODE") == "local":
            from fraud_scoring.handler import handler as fraud_handler

            result = fraud_handler(payload, None)
        else:
            result = _invoke(os.environ["FRAUD_FN"], payload, 0.3)
        if result.get("decision") not in {"allow", "review", "block"}:
            raise ValueError("Fraud response has an invalid decision")
        return {
            "decision": result["decision"],
            "score": float(result["score"]),
            "fallback_used": bool(result.get("fallback_used", False)),
        }
    except Exception as exc:
        decision = "allow" if payload["amount_minor"] < 50_000 else "review"
        log(
            "WARNING",
            "Fraud scoring failed; fallback policy applied",
            trace_id=trace_id,
            payment_id=payload["payment_id"],
            fallback_decision=decision,
            error=str(exc),
        )
        return {"decision": decision, "score": 0.0, "fallback_used": True}


def _bank_result(payload, trace_id):
    timeout_ms = int(os.environ.get("BANK_TIMEOUT_MS", "3000"))
    request = {**payload, "timeout_ms": timeout_ms}
    try:
        if os.environ.get("BANK_MODE") == "local":
            from bank_sim.handler import handler as bank_handler

            result = bank_handler(request, None)
        else:
            result = _invoke(os.environ["BANK_FN"], request, max(0.001, timeout_ms / 1000))
        if result.get("status") not in {"approved", "declined", "error", "timeout"}:
            raise ValueError("Bank response has an invalid status")
        return result
    except Exception as exc:
        if _is_timeout(exc):
            log("WARNING", "Bank call timed out", trace_id=trace_id, payment_id=payload["payment_id"])
            return {"status": "timeout", "bank_reference": None, "decline_code": None}
        log("ERROR", "Bank call failed", trace_id=trace_id, payment_id=payload["payment_id"], error=str(exc))
        return {"status": "error", "bank_reference": None, "decline_code": None}


def _payment_outcome(fraud, bank):
    if fraud["decision"] == "block":
        return "failed", "fraud_blocked", 402, None
    if fraud["decision"] == "review":
        return "requires_review", None, 201, None
    if bank["status"] == "approved":
        return "authorized", None, 201, bank.get("bank_reference")
    if bank["status"] == "declined":
        return "failed", "card_declined", 402, None
    if bank["status"] == "timeout":
        return "pending", None, 201, None
    return "failed", "bank_error", 402, None


def _isoformat(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _persist_payment_result(payment_id, body, trace_id, fraud, outcome):
    status, failure_reason, http_status, bank_reference = outcome
    event_id = str(uuid.uuid4())
    occurred_at = datetime.now(timezone.utc)
    event = {
        "event_id": event_id,
        "event_type": f"payment.{status}",
        "schema_version": 1,
        "payment_id": payment_id,
        "seller_id": body["seller_id"],
        "amount_minor": body["amount_minor"],
        "currency": body["currency"],
        "status": status,
        "failure_reason": failure_reason,
        "occurred_at": _isoformat(occurred_at),
        "trace_id": trace_id,
    }

    with db.transaction() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                """
                UPDATE payments
                   SET status = %s, failure_reason = %s, fraud_decision = %s,
                       fraud_score = %s, fraud_fallback = %s, bank_reference = %s,
                       updated_at = now()
                 WHERE payment_id = %s
                RETURNING created_at, updated_at
                """,
                (
                    status,
                    failure_reason,
                    fraud["decision"],
                    fraud["score"],
                    fraud["fallback_used"],
                    bank_reference,
                    payment_id,
                ),
            )
            timestamps = cursor.fetchone()
            if timestamps is None:
                raise RuntimeError(f"Payment {payment_id} disappeared before finalization")
            cursor.execute(
                """
                INSERT INTO outbox (event_id, payment_id, event_type, payload)
                VALUES (%s::uuid, %s, %s, CAST(%s AS JSONB))
                """,
                (event_id, payment_id, event["event_type"], json.dumps(event, separators=(",", ":"))),
            )
        finally:
            cursor.close()

    response_body = {
        "payment_id": payment_id,
        "seller_id": body["seller_id"],
        "amount_minor": body["amount_minor"],
        "currency": body["currency"],
        "status": status,
        "failure_reason": failure_reason,
        "fraud": fraud,
        "trace_id": trace_id,
        "created_at": _isoformat(timestamps[0]),
        "updated_at": _isoformat(timestamps[1]),
    }
    return http_status, response_body, event


def _publish_event(event, trace_id):
    try:
        queue = aws.client("sqs", config=_sdk_config(2))
        queue.send_message(
            QueueUrl=os.environ["QUEUE_EVENTS_URL"],
            MessageBody=json.dumps(event, separators=(",", ":")),
        )
    except Exception as exc:
        log(
            "WARNING",
            "Event remains in outbox for relay after SQS publish failure",
            trace_id=trace_id,
            payment_id=event["payment_id"],
            event_id=event["event_id"],
            error=str(exc),
        )
        return

    try:
        with db.transaction() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "UPDATE outbox SET sent_at = now() WHERE event_id = %s::uuid",
                    (event["event_id"],),
                )
            finally:
                cursor.close()
    except db.DatabaseUnavailableError as exc:
        log(
            "WARNING",
            "Event was published but outbox could not be marked sent",
            trace_id=trace_id,
            payment_id=event["payment_id"],
            event_id=event["event_id"],
            error=str(exc),
        )


def _insert_processing(payment_id, body, scoped_key, trace_id):
    with db.transaction() as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO payments (
                    payment_id, idempotency_key, seller_id, amount_minor, currency,
                    status, trace_id
                ) VALUES (%s, %s, %s, %s, %s, 'processing', %s)
                """,
                (
                    payment_id,
                    scoped_key,
                    body["seller_id"],
                    body["amount_minor"],
                    body["currency"],
                    trace_id,
                ),
            )
        finally:
            cursor.close()


def _create_payment(body, idempotency_key, trace_id):
    request_hash = _request_hash(body)
    scoped_key = f"{body['seller_id']}#{idempotency_key}"
    payment_id = _payment_id()
    reservation_response, item_key, payment_id = _reserve_idempotency(
        scoped_key, request_hash, trace_id, payment_id
    )
    if reservation_response is not None:
        return reservation_response

    try:
        _insert_processing(payment_id, body, scoped_key, trace_id)
    except db.DatabaseUnavailableError as exc:
        log("ERROR", "Could not create processing payment", trace_id=trace_id, payment_id=payment_id, error=str(exc))
        _release_idempotency(item_key, request_hash, trace_id)
        return _error(
            503, "service_unavailable", "Payment database unavailable", trace_id,
            {"Retry-After": "5"},
        )

    fraud_input = {
        "payment_id": payment_id,
        "seller_id": body["seller_id"],
        "amount_minor": body["amount_minor"],
        "currency": body["currency"],
        "country": body["payment_method"].get("country"),
        "token": body["payment_method"]["token"],
        "trace_id": trace_id,
    }
    fraud = _fraud_decision(fraud_input, trace_id)
    bank = None
    if fraud["decision"] == "allow":
        bank = _bank_result(
            {
                "payment_id": payment_id,
                "token": body["payment_method"]["token"],
                "amount_minor": body["amount_minor"],
                "currency": body["currency"],
                "trace_id": trace_id,
            },
            trace_id,
        )
    outcome = _payment_outcome(fraud, bank or {})

    try:
        http_status, response_body, event = _persist_payment_result(
            payment_id, body, trace_id, fraud, outcome
        )
    except db.DatabaseUnavailableError as exc:
        log(
            "ERROR",
            "Could not atomically finalize payment and outbox event",
            trace_id=trace_id,
            payment_id=payment_id,
            error=str(exc),
        )
        return _error(
            503, "service_unavailable", "Payment database unavailable", trace_id,
            {"Retry-After": "5"},
        )

    _publish_event(event, trace_id)
    try:
        _complete_idempotency(
            item_key, request_hash, payment_id, http_status, response_body, trace_id
        )
    except IdempotencyStoreUnavailableError:
        return _error(
            503, "service_unavailable", "Could not save payment response; retry with the same key", trace_id,
            {"Retry-After": "5"},
        )

    log(
        "INFO",
        "Payment completed",
        trace_id=trace_id,
        payment_id=payment_id,
        event_id=event["event_id"],
        status=response_body["status"],
    )
    return _json_response(http_status, response_body, {"X-Trace-Id": trace_id})


def _get_payment(payment_id, trace_id):
    try:
        with db.transaction() as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    """
                    SELECT payment_id, seller_id, amount_minor, currency, status,
                           failure_reason, fraud_decision, fraud_score, fraud_fallback,
                           trace_id, created_at, updated_at
                      FROM payments
                     WHERE payment_id = %s
                    """,
                    (payment_id,),
                )
                row = cursor.fetchone()
            finally:
                cursor.close()
    except db.DatabaseUnavailableError as exc:
        log("ERROR", "Could not read payment", trace_id=trace_id, payment_id=payment_id, error=str(exc))
        return _error(
            503, "service_unavailable", "Payment database unavailable", trace_id,
            {"Retry-After": "5"},
        )

    if row is None:
        return _error(404, "not_found", "Payment not found", trace_id)

    response_body = {
        "payment_id": row[0],
        "seller_id": row[1],
        "amount_minor": row[2],
        "currency": row[3].strip(),
        "status": row[4],
        "failure_reason": row[5],
        "trace_id": row[9],
        "created_at": _isoformat(row[10]),
        "updated_at": _isoformat(row[11]),
    }
    if row[6] is not None:
        response_body["fraud"] = {
            "decision": row[6],
            "score": float(row[7]) if row[7] is not None else None,
            "fallback_used": row[8],
        }
    return _json_response(200, response_body, {"X-Trace-Id": trace_id})


def handler(event, context):
    """Route API Gateway proxy events to payment creation or lookup."""
    trace_id = _trace_id(event)
    request_context = event.get("requestContext") or {}
    method = (
        (request_context.get("http") or {}).get("method")
        or event.get("httpMethod")
        or ""
    ).upper()
    path = event.get("rawPath") or event.get("path") or ""

    if method == "POST" and path.rstrip("/") == "/v1/payments":
        try:
            body = _request_body(event)
            idempotency_key = _validate_request(body, _headers(event))
        except RequestValidationError as exc:
            return _error(400, "invalid_request", str(exc), trace_id)
        return _create_payment(body, idempotency_key, trace_id)

    if method == "GET":
        match = re.fullmatch(r"/v1/payments/([^/]+)/?", path)
        if match:
            return _get_payment(unquote(match.group(1)), trace_id)

    return _error(404, "not_found", "Route not found", trace_id)
