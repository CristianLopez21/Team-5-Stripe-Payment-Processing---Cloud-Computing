"""HTTP helpers for the public payment API contract."""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class ApiResponse:
    status_code: int
    headers: dict
    body: dict


def request_json(base_url, method, path, body=None, headers=None, timeout=30):
    request_headers = dict(headers or {})
    payload = None
    if body is not None:
        payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
        request_headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=payload,
        headers=request_headers,
        method=method,
    )
    try:
        response = urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        response = error

    with response:
        raw_body = response.read()
        try:
            decoded_body = json.loads(raw_body) if raw_body else {}
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError(
                f"API returned non-JSON body for HTTP {response.status}: "
                f"{raw_body[:500]!r}"
            ) from error
        if not isinstance(decoded_body, dict):
            raise ValueError(f"API returned a non-object JSON body: {decoded_body!r}")
        return ApiResponse(
            status_code=response.status,
            headers={key.lower(): value for key, value in response.headers.items()},
            body=decoded_body,
        )
