"""Media storage abstraction and backends (local disk, Supabase Storage, S3/R2)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote, urlsplit

import httpx
import structlog

from app.core.errors import ServiceUnavailableError

if TYPE_CHECKING:
    from app.core.config import Settings

log = structlog.get_logger(__name__)

_STORAGE_TIMEOUT_SEC = 15.0


def _sanitize_storage_key(storage_key: str) -> str:
    """Reject traversal segments and normalize leading slashes in storage keys."""
    cleaned = storage_key.strip().lstrip("/")
    if not cleaned or ".." in Path(cleaned).parts or "\\" in cleaned:
        raise ValueError(f"Invalid storage key: {storage_key!r}")
    return cleaned


class MediaBackend(ABC):
    """Abstract storage backend for uploaded images and thumbnails."""

    @abstractmethod
    async def save(self, storage_key: str, data: bytes, content_type: str) -> str:
        """Persist media bytes and return its public URL."""
        ...

    @abstractmethod
    async def get_url(self, storage_key: str) -> str:
        """Resolve public URL for a given storage key."""
        ...

    @abstractmethod
    async def delete(self, storage_key: str) -> None:
        """Remove media asset from storage."""
        ...


class LocalDiskBackend(MediaBackend):
    """Local filesystem storage implementation with path-traversal protection."""

    def __init__(self, root_dir: str, public_base_url: str) -> None:
        self.root_path = Path(root_dir)
        self.public_base_url = public_base_url.rstrip("/")
        try:
            self.root_path.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            self.root_path = Path("/tmp/sunflower_media")  # noqa: S108
            self.root_path.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_key: str) -> Path:
        safe_key = _sanitize_storage_key(storage_key)
        base = self.root_path.resolve()
        target = (base / safe_key).resolve()
        try:
            target.relative_to(base)
        except ValueError as exc:
            raise ValueError(f"Storage key escapes media root: {storage_key!r}") from exc
        return target

    @staticmethod
    def _write_file(file_path: Path, data: bytes) -> None:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(data)

    @staticmethod
    def _delete_file(file_path: Path) -> None:
        if file_path.exists():
            os.remove(file_path)

    async def save(self, storage_key: str, data: bytes, content_type: str) -> str:
        """Write file to local disk off the event loop and return public URL."""
        file_path = self._resolve_safe_path(storage_key)
        await asyncio.to_thread(self._write_file, file_path, data)
        return await self.get_url(storage_key)

    async def get_url(self, storage_key: str) -> str:
        """Build public URL pointing to local serving mount."""
        safe_key = _sanitize_storage_key(storage_key)
        return f"{self.public_base_url}/{safe_key}"

    async def delete(self, storage_key: str) -> None:
        """Delete local file if it exists."""
        file_path = self._resolve_safe_path(storage_key)
        await asyncio.to_thread(self._delete_file, file_path)


class SupabaseStorageBackend(MediaBackend):
    """Supabase Storage REST API backend (zero extra SDK dependencies)."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket_name: str,
        public_base_url: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not supabase_url or not service_role_key or not bucket_name:
            raise ValueError(
                "Supabase storage requires SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, "
                "and SUPABASE_STORAGE_BUCKET."
            )
        self.supabase_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key
        self.bucket_name = bucket_name.strip("/")
        self._transport = transport

        cleaned_public = public_base_url.rstrip("/")
        if cleaned_public.startswith(("http://", "https://")):
            self.public_base_url = cleaned_public
        else:
            self.public_base_url = (
                f"{self.supabase_url}/storage/v1/object/public/{self.bucket_name}"
            )

    def _object_url(self, storage_key: str) -> str:
        safe_key = _sanitize_storage_key(storage_key)
        encoded_key = quote(safe_key, safe="/-_.~")
        return f"{self.supabase_url}/storage/v1/object/{self.bucket_name}/{encoded_key}"

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }

    async def save(self, storage_key: str, data: bytes, content_type: str) -> str:
        """Upload object to Supabase Storage bucket."""
        headers = {
            **self._auth_headers(),
            "Content-Type": content_type,
            "x-upsert": "true",
            "cache-control": "31536000",
        }
        try:
            async with httpx.AsyncClient(
                timeout=_STORAGE_TIMEOUT_SEC,
                transport=self._transport,
            ) as client:
                resp = await client.post(
                    self._object_url(storage_key),
                    content=data,
                    headers=headers,
                )
        except httpx.HTTPError as exc:
            log.error("media.supabase.upload_network_error", error_type=type(exc).__name__)
            raise ServiceUnavailableError(detail="Media storage temporarily unavailable") from exc

        if resp.status_code not in (200, 201):
            log.error("media.supabase.upload_failed", status_code=resp.status_code)
            raise ServiceUnavailableError(detail="Failed to persist media to cloud storage")

        return await self.get_url(storage_key)

    async def get_url(self, storage_key: str) -> str:
        """Resolve public CDN/storage URL for a stored key."""
        safe_key = _sanitize_storage_key(storage_key)
        return f"{self.public_base_url}/{safe_key}"

    async def delete(self, storage_key: str) -> None:
        """Delete object from Supabase Storage bucket (ignores 404)."""
        try:
            async with httpx.AsyncClient(
                timeout=_STORAGE_TIMEOUT_SEC,
                transport=self._transport,
            ) as client:
                resp = await client.delete(
                    self._object_url(storage_key),
                    headers=self._auth_headers(),
                )
        except httpx.HTTPError as exc:
            log.warning("media.supabase.delete_network_error", error_type=type(exc).__name__)
            return

        if resp.status_code not in (200, 204, 404):
            log.warning("media.supabase.delete_failed", status_code=resp.status_code)


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


class S3MediaBackend(MediaBackend):
    """S3-compatible object storage backend (AWS S3, Cloudflare R2, MinIO, Supabase S3).

    Uses AWS Signature Version 4 over `httpx.AsyncClient` so production containers stay
    lean without installing `botocore`/`boto3`.
    """

    def __init__(
        self,
        bucket_name: str,
        region: str,
        public_cdn_url: str,
        access_key_id: str = "",
        secret_access_key: str = "",
        endpoint_url: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not bucket_name:
            raise ValueError("S3 storage requires S3_BUCKET to be configured.")
        self.bucket_name = bucket_name.strip("/")
        self.region = (region or "auto").strip()
        self.public_cdn_url = public_cdn_url.rstrip("/")
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.endpoint_url = endpoint_url.rstrip("/")
        self._transport = transport

    def _build_request_url(self, storage_key: str) -> tuple[str, str, str]:
        """Return (full_url, host_header, canonical_uri) for path-style or virtual-host S3."""
        safe_key = _sanitize_storage_key(storage_key)
        encoded_key = quote(safe_key, safe="/-_.~")

        if self.endpoint_url:
            parsed = urlsplit(self.endpoint_url)
            base_path = parsed.path.rstrip("/")
            canonical_uri = f"{base_path}/{self.bucket_name}/{encoded_key}"
            full_url = f"{parsed.scheme}://{parsed.netloc}{canonical_uri}"
            return full_url, parsed.netloc, canonical_uri

        host = f"{self.bucket_name}.s3.{self.region}.amazonaws.com"
        canonical_uri = f"/{encoded_key}"
        return f"https://{host}{canonical_uri}", host, canonical_uri

    def _sign_headers(
        self,
        method: str,
        host: str,
        canonical_uri: str,
        payload: bytes,
        content_type: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, str]:
        if not self.access_key_id or not self.secret_access_key:
            raise ValueError(
                "S3 storage requires S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY to be configured."
            )

        ts = now or datetime.now(UTC)
        amz_date = ts.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = ts.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()

        canonical_headers = (
            f"host:{host}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            [
                method,
                canonical_uri,
                "",  # canonical query string
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )

        algorithm = "AWS4-HMAC-SHA256"
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                algorithm,
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )

        k_date = _hmac_sha256(f"AWS4{self.secret_access_key}".encode(), date_stamp)
        k_region = _hmac_sha256(k_date, self.region)
        k_service = _hmac_sha256(k_region, "s3")
        k_signing = _hmac_sha256(k_service, "aws4_request")
        signature = hmac.new(
            k_signing,
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        auth_header = (
            f"{algorithm} Credential={self.access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        headers: dict[str, str] = {
            "Host": host,
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": auth_header,
        }
        if content_type:
            headers["Content-Type"] = content_type
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return headers

    async def save(self, storage_key: str, data: bytes, content_type: str) -> str:
        """Upload object using AWS SigV4 PUT request."""
        full_url, host, canonical_uri = self._build_request_url(storage_key)
        headers = self._sign_headers("PUT", host, canonical_uri, data, content_type=content_type)
        try:
            async with httpx.AsyncClient(
                timeout=_STORAGE_TIMEOUT_SEC,
                transport=self._transport,
            ) as client:
                resp = await client.put(full_url, content=data, headers=headers)
        except httpx.HTTPError as exc:
            log.error("media.s3.upload_network_error", error_type=type(exc).__name__)
            raise ServiceUnavailableError(detail="Media storage temporarily unavailable") from exc

        if resp.status_code not in (200, 201, 204):
            log.error("media.s3.upload_failed", status_code=resp.status_code)
            raise ServiceUnavailableError(detail="Failed to persist media to cloud storage")

        return await self.get_url(storage_key)

    async def get_url(self, storage_key: str) -> str:
        """Resolve public CDN URL for a given storage key."""
        safe_key = _sanitize_storage_key(storage_key)
        if self.public_cdn_url:
            return f"{self.public_cdn_url}/{safe_key}"
        full_url, _, _ = self._build_request_url(safe_key)
        return full_url

    async def delete(self, storage_key: str) -> None:
        """Delete object using AWS SigV4 DELETE request (ignores 404)."""
        full_url, host, canonical_uri = self._build_request_url(storage_key)
        headers = self._sign_headers("DELETE", host, canonical_uri, b"")
        try:
            async with httpx.AsyncClient(
                timeout=_STORAGE_TIMEOUT_SEC,
                transport=self._transport,
            ) as client:
                resp = await client.delete(full_url, headers=headers)
        except httpx.HTTPError as exc:
            log.warning("media.s3.delete_network_error", error_type=type(exc).__name__)
            return

        if resp.status_code not in (200, 204, 404):
            log.warning("media.s3.delete_failed", status_code=resp.status_code)


def build_media_backend(settings: Settings) -> MediaBackend:
    """Create the configured MediaBackend instance from application settings."""
    backend_name = settings.MEDIA_BACKEND.strip().lower()
    if backend_name == "supabase":
        return SupabaseStorageBackend(
            supabase_url=settings.SUPABASE_URL,
            service_role_key=settings.SUPABASE_SERVICE_ROLE_KEY,
            bucket_name=settings.SUPABASE_STORAGE_BUCKET,
            public_base_url=settings.MEDIA_PUBLIC_URL,
        )
    if backend_name == "s3":
        return S3MediaBackend(
            bucket_name=settings.S3_BUCKET,
            region=settings.S3_REGION,
            public_cdn_url=settings.MEDIA_PUBLIC_URL,
            access_key_id=settings.S3_ACCESS_KEY_ID,
            secret_access_key=settings.S3_SECRET_ACCESS_KEY,
            endpoint_url=settings.S3_ENDPOINT_URL,
        )
    return LocalDiskBackend(
        root_dir=settings.MEDIA_ROOT,
        public_base_url=settings.MEDIA_PUBLIC_URL,
    )
