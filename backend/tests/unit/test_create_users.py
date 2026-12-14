"""Sample user creation requires caller supplied passwords."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts import create_users


@pytest.mark.asyncio
async def test_create_users_requires_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        create_users,
        "get_settings",
        lambda: SimpleNamespace(EXPERT_PASSWORD="", GROWER_PASSWORD=""),
    )
    session = AsyncMock()

    with pytest.raises(RuntimeError, match="EXPERT_PASSWORD and GROWER_PASSWORD are required"):
        await create_users.create_users(session)

    session.execute.assert_not_called()
    session.commit.assert_not_called()
