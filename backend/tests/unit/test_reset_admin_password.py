"""Admin password reset must not fall back to a published password."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts import reset_admin_password


@pytest.mark.asyncio
async def test_reset_admin_requires_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        reset_admin_password,
        "get_settings",
        lambda: SimpleNamespace(
            ADMIN_EMAIL="admin@example.com", ADMIN_USERNAME="admin", ADMIN_PASSWORD=""
        ),
    )
    session = AsyncMock()

    with pytest.raises(RuntimeError, match="ADMIN_PASSWORD environment variable is empty"):
        await reset_admin_password.reset_admin(session)

    session.execute.assert_not_called()
    session.commit.assert_not_called()
