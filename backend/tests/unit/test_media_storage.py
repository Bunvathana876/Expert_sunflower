"""Unit & integration tests for hardened media upload, Supabase Storage, and S3/R2 backends."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError
from app.core.security import create_access_token
from app.models.auth import Role, User
from app.services.media.service import MediaService
from app.services.media.storage import (
    LocalDiskBackend,
    S3MediaBackend,
    SupabaseStorageBackend,
    build_media_backend,
)
from scripts.seed import seed_database


@pytest.mark.asyncio
async def test_local_disk_backend_blocks_path_traversal(tmp_path: Path) -> None:
    backend = LocalDiskBackend(root_dir=str(tmp_path), public_base_url="/media")

    with pytest.raises(ValueError, match="Invalid storage key"):
        await backend.save("../escape.png", b"data", "image/png")

    with pytest.raises(ValueError, match="Invalid storage key"):
        await backend.delete("../../etc/passwd")

    url = await backend.save("abc123.png", b"hello", "image/png")
    assert url == "/media/abc123.png"
    assert (tmp_path / "abc123.png").read_bytes() == b"hello"

    await backend.delete("abc123.png")
    assert not (tmp_path / "abc123.png").exists()


@pytest.mark.asyncio
async def test_supabase_storage_backend_save_url_and_delete() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"Key": "sunflower-media/img1.png"})
        if request.method == "DELETE":
            return httpx.Response(200, json={"message": "Deleted"})
        return httpx.Response(404)

    backend = SupabaseStorageBackend(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_secret_test_key",
        bucket_name="sunflower-media",
        transport=httpx.MockTransport(handler),
    )

    url = await backend.save("img1.png", b"\x89PNGtest", "image/png")
    assert url == "https://demo.supabase.co/storage/v1/object/public/sunflower-media/img1.png"
    assert len(captured) == 1
    assert captured[0].method == "POST"
    assert captured[0].headers["authorization"] == "Bearer sb_secret_test_key"
    assert captured[0].headers["apikey"] == "sb_secret_test_key"
    assert captured[0].headers["x-upsert"] == "true"

    await backend.delete("img1.png")
    assert len(captured) == 2
    assert captured[1].method == "DELETE"


@pytest.mark.asyncio
async def test_supabase_storage_backend_raises_503_on_upstream_error() -> None:
    backend = SupabaseStorageBackend(
        supabase_url="https://demo.supabase.co",
        service_role_key="sb_secret_test_key",
        bucket_name="sunflower-media",
        transport=httpx.MockTransport(lambda _req: httpx.Response(500, text="boom")),
    )

    with pytest.raises(ServiceUnavailableError):
        await backend.save("fail.png", b"bytes", "image/png")


@pytest.mark.asyncio
async def test_s3_media_backend_sigv4_put_and_delete_custom_endpoint() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    backend = S3MediaBackend(
        bucket_name="sunflower-r2",
        region="auto",
        public_cdn_url="https://cdn.sunflower.example",
        access_key_id="AKIA_TEST_KEY",
        secret_access_key="SECRET_TEST_KEY",
        endpoint_url="https://acct123.r2.cloudflarestorage.com",
        transport=httpx.MockTransport(handler),
    )

    url = await backend.save("photo.jpg", b"\xff\xd8\xffdata", "image/jpeg")
    assert url == "https://cdn.sunflower.example/photo.jpg"
    assert len(captured) == 1
    req = captured[0]
    assert req.method == "PUT"
    assert str(req.url) == "https://acct123.r2.cloudflarestorage.com/sunflower-r2/photo.jpg"
    assert req.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIA_TEST_KEY/")
    assert "x-amz-date" in req.headers
    assert "x-amz-content-sha256" in req.headers
    assert req.headers["content-type"] == "image/jpeg"

    await backend.delete("photo.jpg")
    assert len(captured) == 2
    assert captured[1].method == "DELETE"
    assert captured[1].headers["authorization"].startswith("AWS4-HMAC-SHA256 ")


def test_build_media_backend_factory_selects_configured_provider() -> None:
    base_kwargs = {
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "JWT_SECRET": "a" * 32,
    }

    s3_settings = Settings(
        **base_kwargs,
        MEDIA_BACKEND="s3",
        S3_BUCKET="my-bucket",
        S3_REGION="us-east-1",
        S3_ACCESS_KEY_ID="ak",
        S3_SECRET_ACCESS_KEY="sk",
        MEDIA_PUBLIC_URL="https://cdn.example.com",
    )
    assert isinstance(build_media_backend(s3_settings), S3MediaBackend)

    sb_settings = Settings(
        **base_kwargs,
        MEDIA_BACKEND="supabase",
        SUPABASE_URL="https://proj.supabase.co",
        SUPABASE_SERVICE_ROLE_KEY="srk",
        SUPABASE_STORAGE_BUCKET="media",
    )
    assert isinstance(build_media_backend(sb_settings), SupabaseStorageBackend)

    local_settings = Settings(**base_kwargs, MEDIA_BACKEND="local", MEDIA_ROOT="/tmp/sf_media_test")
    assert isinstance(build_media_backend(local_settings), LocalDiskBackend)


@pytest.mark.asyncio
async def test_media_upload_streaming_enforces_size_limit(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """POST /media aborts oversized uploads with 422 before exhausting memory."""
    await seed_database(db_session)
    role = (await db_session.execute(select(Role).where(Role.name == "agronomist"))).scalar_one()
    user = User(
        email="size_limit@example.com",
        username="size_limit_user",
        password_hash="fakehash",
        role_id=role.id,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    token, _ = create_access_token(user_id=user.id, role="agronomist", permissions=[])

    # Create a tiny valid PNG larger than patched 256-byte limit
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(10, 200, 30)).save(buf, format="PNG")
    png_bytes = buf.getvalue()
    assert len(png_bytes) > 100

    settings = get_settings()
    with patch.object(settings, "MEDIA_MAX_BYTES", 100):
        res = await client.post(
            "/api/v1/media",
            files={"file": ("too_big.png", png_bytes, "image/png")},
            headers={"Authorization": f"Bearer {token}"},
        )

    assert res.status_code == 422
    assert "exceeds maximum allowed size" in res.json()["detail"].lower()


@pytest.mark.asyncio
async def test_media_service_cleans_up_main_object_if_thumbnail_save_fails(
    db_session: AsyncSession,
) -> None:
    """If thumbnail upload fails, MediaService attempts to delete the already-uploaded main file."""
    deleted_keys: list[str] = []

    class FlakyBackend(LocalDiskBackend):
        def __init__(self) -> None:
            self.calls = 0

        async def save(self, storage_key: str, data: bytes, content_type: str) -> str:
            self.calls += 1
            if self.calls == 2:
                raise ServiceUnavailableError(detail="thumb failed")
            return f"https://cdn.example/{storage_key}"

        async def delete(self, storage_key: str) -> None:
            deleted_keys.append(storage_key)

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(255, 255, 0)).save(buf, format="PNG")

    service = MediaService(db_session, backend=FlakyBackend())
    with pytest.raises(ServiceUnavailableError):
        await service.upload(buf.getvalue(), "test.png", user=None)

    assert len(deleted_keys) == 1
    assert deleted_keys[0].endswith(".png")
