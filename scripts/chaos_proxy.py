from __future__ import annotations

import random

import httpx
from fastapi import FastAPI, Request, Response

from app.config import get_settings


def create_chaos_proxy(
    target_base_url: str,
    *,
    fail_500_prob: float = 0.25,
    rate_429_prob: float = 0.15,
    drop_write_prob: float = 0.25,
) -> FastAPI:
    """Fault-injecting reverse proxy for demonstrating TMS retries and idempotency."""
    app = FastAPI(title="Dellivery TMS Chaos Proxy")
    rng = random.Random(42)
    client = httpx.AsyncClient(base_url=target_base_url.rstrip("/"), timeout=15.0)

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def proxy(path: str, request: Request) -> Response:
        roll = rng.random()
        if roll < rate_429_prob:
            return Response(
                content='{"error":"chaos_429"}',
                status_code=429,
                headers={"Retry-After": "1", "Content-Type": "application/json"},
            )
        if roll < rate_429_prob + fail_500_prob:
            return Response(
                content='{"error":"chaos_500"}',
                status_code=500,
                headers={"Content-Type": "application/json"},
            )

        body = await request.body()
        headers = {
            k: v
            for k, v in request.headers.items()
            if k.lower() not in {"host", "content-length"}
        }
        upstream = await client.request(
            request.method,
            f"/{path}",
            params=dict(request.query_params),
            content=body,
            headers=headers,
        )

        # Simulate "write succeeded on TMS, HTTP response dropped" on POSTs.
        if (
            request.method == "POST"
            and upstream.status_code < 400
            and rng.random() < drop_write_prob
        ):
            return Response(
                content='{"error":"chaos_dropped_response_after_commit"}',
                status_code=502,
                headers={"Content-Type": "application/json"},
            )

        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            media_type=upstream.headers.get("content-type", "application/json"),
        )

    return app


app = create_chaos_proxy(get_settings().tms_base_url)
