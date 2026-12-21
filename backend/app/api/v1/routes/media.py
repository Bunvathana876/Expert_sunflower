"""Media API route handling bounded image uploads with magic-byte validation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_user, get_db
from app.core.errors import ValidationFailedError
from app.models.auth import User
from app.schemas.content import MediaResponse
from app.services.media.service import MediaService

router = APIRouter(prefix="/media", tags=["media"])

_UPLOAD_CHUNK_BYTES = 65_536  # 64 KB


async def _read_bounded_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Stream upload in fixed chunks and abort immediately if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValidationFailedError(
                detail=f"File exceeds maximum allowed size of {max_bytes} bytes",
                errors=[{"field": "file", "message": "File size exceeds maximum allowed limit"}],
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "",
    response_model=MediaResponse,
    summary="Upload image media (PNG, JPEG, WebP)",
)
async def upload_media(
    file: Annotated[UploadFile, File(...)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MediaResponse:
    """Upload an image asset.

    Enforces bounded memory streaming, validates magic bytes, strips EXIF metadata,
    generates a thumbnail, and returns asset metadata with public URL.
    """
    max_bytes = get_settings().MEDIA_MAX_BYTES
    data = await _read_bounded_upload(file, max_bytes)
    service = MediaService(db)
    return await service.upload(
        raw_bytes=data,
        filename=file.filename,
        user=current_user,
    )
