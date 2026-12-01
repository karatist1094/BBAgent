from __future__ import annotations

import asyncio

import pytest
from fastapi import status
from httpx import ASGITransport, AsyncClient

from app.common.configs.application import application_config


class TestHandlersTimeoutAndLimiting:
    """Integration tests for validation handlers, timeout middleware, and slowapi limiting."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_request_validation_error_uses_custom_envelope_without_leaking_input(
        self,
        client: AsyncClient,
    ) -> None:
        response = await client.post(
            "/api/v1/users/create",
            json={
                "username": "bad",
                "email": "not-an-email",
                "password": "super-secret-password",
            },
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        body = response.json()
        assert body["title"] == "ValidationError"
        assert body["path"] == "/api/v1/users/create"
        assert "request-id" in body
        assert "super-secret-password" not in response.text

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_timeout_middleware_returns_custom_504_with_request_id(
        self,
        app,
    ) -> None:
        @app.get("/_test/slow")
        async def slow_endpoint() -> dict[str, bool]:
            await asyncio.sleep(0.2)
            return {"ok": True}

        original_timeout = application_config.APP_TIMEOUT
        application_config.APP_TIMEOUT = 0.05  # type: ignore[assignment]
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://test",
                timeout=5,
            ) as test_client:
                response = await test_client.get("/_test/slow")
        finally:
            application_config.APP_TIMEOUT = original_timeout

        assert response.status_code == status.HTTP_504_GATEWAY_TIMEOUT
        body = response.json()
        assert body["title"] == "EndpointTimeoutError"
        assert body["path"] == "/_test/slow"
        assert "X-Request-ID" in response.headers

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_rate_limiter_enforces_429_and_injects_headers(
        self,
        app,
        client: AsyncClient,
    ) -> None:
        app.state.limiter.enabled = True
        try:
            statuses = []
            last_response = None
            for _ in range(7):
                last_response = await client.patch(
                    "/api/v1/users/set-password",
                    json={"email": "unknown@example.com"},
                )
                statuses.append(last_response.status_code)
        finally:
            app.state.limiter.enabled = False

        assert status.HTTP_429_TOO_MANY_REQUESTS in statuses
        assert last_response is not None
        assert last_response.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        body = last_response.json()
        assert body["title"] == "RateLimitExceededError"
        assert "X-RateLimit-Limit" in last_response.headers
