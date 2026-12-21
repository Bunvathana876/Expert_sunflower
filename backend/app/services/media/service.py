"""Media service handling magic-byte validation, EXIF stripping, and thumbnail generation."""

from __future__ import annotations

import asyncio
import contextlib
import io
import uuid
from typing import ClassVar

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ValidationFailedError
from app.models.auth import User
from app.repositories.media import MediaRepository
from app.schemas.content import MediaResponse
from app.services.media.storage import MediaBackend, build_media_backend

# Guard against decompression bombs (~25 megapixels max for field photos)
MAX_IMAGE_PIXELS = 25_000_000


def _sanitize_and_thumbnail(raw_bytes: bytes, pil_format: str) -> tuple[int, int, bytes, bytes]:
    """Decode image, strip EXIF, and create 300x300 thumbnail in a worker thread."""
    with Image.open(io.BytesIO(raw_bytes)) as image:
        width, height = image.size
        if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
            raise ValueError("Image dimensions exceed maximum allowed pixel limit")

        image.load()

        clean_img: Image.Image = image
        if pil_format == "JPEG" and image.mode in ("RGBA", "P", "LA"):
            clean_img = image.convert("RGB")

        clean_buf = io.BytesIO()
        clean_img.save(clean_buf, format=pil_format)
        clean_bytes = clean_buf.getvalue()

        thumb_img = clean_img.copy()
        thumb_img.thumbnail((300, 300))
        thumb_buf = io.BytesIO()
        thumb_img.save(thumb_buf, format=pil_format)
        thumb_bytes = thumb_buf.getvalue()

    return width, height, clean_bytes, thumb_bytes


class MediaService:
    """Processes uploaded images, enforces magic-byte constraints, and delegates storage."""

    # Magic byte signatures
    PNG_SIGNATURE: ClassVar[bytes] = b"\x89PNG\r\n\x1a\n"
    JPEG_SIGNATURE: ClassVar[bytes] = b"\xff\xd8\xff"
    RIFF_HEADER: ClassVar[bytes] = b"RIFF"
    WEBP_SIGNATURE: ClassVar[bytes] = b"WEBP"

    def __init__(
        self,
        session: AsyncSession,
        backend: MediaBackend | None = None,
    ) -> None:
        self.session = session
        self.repository = MediaRepository(session)
        self.settings = get_settings()
        self.backend: MediaBackend = backend or build_media_backend(self.settings)

    def _detect_mime_and_format(self, data: bytes) -> tuple[str, str, str]:
        """Detect MIME type, file extension, and PIL format from magic bytes.

        Raises:
            ValidationFailedError: if magic bytes do not match png, jpeg, or webp.
        """
        if len(data) < 12:
            raise ValidationFailedError(
                detail="File content too short to determine format",
                errors=[{"field": "file", "message": "File is empty or corrupted"}],
            )

        if data.startswith(self.PNG_SIGNATURE):
            return "image/png", "png", "PNG"

        if data.startswith(self.JPEG_SIGNATURE):
            return "image/jpeg", "jpg", "JPEG"

        if data.startswith(self.RIFF_HEADER) and data[8:12] == self.WEBP_SIGNATURE:
            return "image/webp", "webp", "WEBP"

        raise ValidationFailedError(
            detail="Unsupported or fraudulent image format",
            errors=[
                {
                    "field": "file",
                    "message": "File magic bytes do not match allowed formats (PNG, JPEG, WebP).",
                }
            ],
        )

    async def upload(
        self,
        raw_bytes: bytes,
        filename: str | None,
        user: User | None,
    ) -> MediaResponse:
        """Validate, strip EXIF, generate thumbnail, persist to storage, and record DB entity."""
        if len(raw_bytes) > self.settings.MEDIA_MAX_BYTES:
            max_bytes = self.settings.MEDIA_MAX_BYTES
            raise ValidationFailedError(
                detail=f"File exceeds maximum allowed size of {max_bytes} bytes",
                errors=[{"field": "file", "message": "File size exceeds maximum allowed limit"}],
            )

        mime_type, ext, pil_format = self._detect_mime_and_format(raw_bytes)

        try:
            width, height, clean_bytes, thumb_bytes = await asyncio.to_thread(
                _sanitize_and_thumbnail,
                raw_bytes,
                pil_format,
            )
        except (Image.DecompressionBombError, ValueError) as exc:
            raise ValidationFailedError(
                detail="Image dimensions exceed safe limits or payload is invalid",
                errors=[{"field": "file", "message": str(exc)}],
            ) from exc
        except Exception as exc:
            raise ValidationFailedError(
                detail="Corrupted or unreadable image payload",
                errors=[{"field": "file", "message": "Image decoder failed"}],
            ) from exc

        unique_id = uuid.uuid4().hex
        main_key = f"{unique_id}.{ext}"
        thumb_key = f"{unique_id}_thumb.{ext}"

        main_url = await self.backend.save(main_key, clean_bytes, mime_type)
        try:
            await self.backend.save(thumb_key, thumb_bytes, mime_type)
        except Exception:
            with contextlib.suppress(Exception):
                await self.backend.delete(main_key)
            raise

        media = await self.repository.create(
            storage_key=main_key,
            mime_type=mime_type,
            bytes_count=len(clean_bytes),
            width=width,
            height=height,
            uploaded_by_id=user.id if user else None,
        )

        return MediaResponse(
            id=media.id,
            url=main_url,
            width=media.width,
            height=media.height,
        )
