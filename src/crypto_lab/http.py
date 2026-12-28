"""Utilitário de retry para clientes REST da Binance (HTTP 429 e 418 com Retry-After)."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable

import requests

RATE_LIMIT_STATUSES = (429, 418)


def parse_retry_after(
    header_value: str | None,
    *,
    default_seconds: float = 1.0,
    max_seconds: float = 60.0,
) -> float:
    """Converte o cabeçalho HTTP Retry-After (segundos ou data RFC 7231) em segundos."""
    if not header_value:
        return min(default_seconds, max_seconds)
    raw = str(header_value).strip()
    try:
        secs = float(raw)
        return max(0.0, min(secs, max_seconds))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(delta, max_seconds))
    except (TypeError, ValueError):
        return min(default_seconds, max_seconds)


def request_with_rate_limit(
    request_fn: Callable[[], requests.Response],
    *,
    max_attempts: int = 4,
    base_backoff: float = 1.0,
    max_wait: float = 60.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> requests.Response:
    """Executa uma requisição REST tratando HTTP 429 e 418 com Retry-After."""
    last_resp: requests.Response | None = None
    for attempt in range(max_attempts):
        resp = request_fn()
        last_resp = resp
        if resp.status_code not in RATE_LIMIT_STATUSES:
            return resp
        if attempt + 1 >= max_attempts:
            return resp
        default_wait = base_backoff * (2 ** attempt)
        wait = parse_retry_after(
            resp.headers.get("Retry-After"),
            default_seconds=default_wait,
            max_seconds=max_wait,
        )
        sleep_fn(wait)
    assert last_resp is not None
    return last_resp
