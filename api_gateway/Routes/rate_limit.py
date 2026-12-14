"""Fixed-window, in-memory rate limiting per client.

Good for a single gateway instance; counts are not shared between replicas.
"""
import os
import time
from typing import Dict, Tuple

from fastapi import Depends, HTTPException, Request

ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
# Only enable behind a reverse proxy you control (e.g. Caddy): the header is
# otherwise whatever the client chooses to send.
TRUST_PROXY = os.getenv("TRUST_PROXY_HEADERS", "false").lower() == "true"
WINDOW_SECONDS = 60

_windows: Dict[Tuple[str, str], Tuple[int, int]] = {}


def _client_key(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def limit(bucket: str, per_minute: int):
    def check(request: Request) -> None:
        if not ENABLED:
            return
        window = int(time.time() // WINDOW_SECONDS)
        key = (bucket, _client_key(request))
        started, count = _windows.get(key, (window, 0))
        if started != window:
            count = 0
        if count >= per_minute:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please wait a minute and try again.",
                headers={"Retry-After": str(WINDOW_SECONDS)},
            )
        _windows[key] = (window, count + 1)
        if len(_windows) > 10_000:
            for stale in [k for k, (w, _) in _windows.items() if w != window]:
                del _windows[stale]

    return Depends(check)
