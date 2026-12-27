"""API integration tests for active session listing and logout-all-devices."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from scripts.seed import seed_database


@pytest.fixture(autouse=True)
async def _seed_data(db_session: AsyncSession) -> None:
    await seed_database(db_session)


@pytest.mark.asyncio
async def test_list_sessions_and_logout_all_revokes_every_device(
    client: AsyncClient,
) -> None:
    """GET /auth/sessions lists active sessions and POST /auth/logout-all revokes all of them."""
    # Register user (Device 1)
    reg_res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "multisession@example.com",
            "username": "multi_session_user",
            "password": "StrongPassword123!",
        },
    )
    assert reg_res.status_code == 201
    access_token_1 = reg_res.json()["access_token"]
    refresh_cookie_1 = reg_res.cookies.get("refresh_token")
    assert refresh_cookie_1

    # Login again from a second device (Device 2)
    login_res = await client.post(
        "/api/v1/auth/login",
        json={
            "identifier": "multi_session_user",
            "password": "StrongPassword123!",
        },
    )
    assert login_res.status_code == 200
    access_token_2 = login_res.json()["access_token"]
    refresh_cookie_2 = login_res.cookies.get("refresh_token")
    csrf_token_2 = login_res.headers.get("X-CSRF-Token")
    assert refresh_cookie_2
    assert csrf_token_2

    # List active sessions using Device 2's token & refresh cookie
    sessions_res = await client.get(
        "/api/v1/auth/sessions",
        headers={
            "Authorization": f"Bearer {access_token_2}",
            "Cookie": f"refresh_token={refresh_cookie_2}",
        },
    )
    assert sessions_res.status_code == 200
    body = sessions_res.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2
    assert sum(1 for item in body["items"] if item["is_current"]) == 1

    # Revoke all sessions via /auth/logout-all
    logout_all_res = await client.post(
        "/api/v1/auth/logout-all",
        headers={
            "Authorization": f"Bearer {access_token_2}",
            "X-CSRF-Token": csrf_token_2,
            "Cookie": f"refresh_token={refresh_cookie_2}",
        },
    )
    assert logout_all_res.status_code == 200
    assert logout_all_res.json()["revoked_sessions"] == 2

    # Active sessions list is now empty
    after_res = await client.get(
        "/api/v1/auth/sessions",
        headers={"Authorization": f"Bearer {access_token_1}"},
    )
    assert after_res.status_code == 200
    assert after_res.json()["total"] == 0

    # Refreshing with Device 1's old refresh token must fail with 401
    refresh_1_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"Cookie": f"refresh_token={refresh_cookie_1}"},
    )
    assert refresh_1_res.status_code == 401
