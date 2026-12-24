"""Public API routes (no authentication required)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import catalog_cache, get_catalog_cache_ttl
from app.core.deps import get_db
from app.models.disease import Disease
from app.models.symptom import Symptom

router = APIRouter(prefix="/public", tags=["public"])

_PUBLIC_CACHE_HEADER = "public, max-age=60, stale-while-revalidate=300"


class SystemStatsResponse(BaseModel):
    """Public system statistics."""

    total_diseases: int
    total_symptoms: int
    published_diseases: int


@router.get(
    "/stats",
    response_model=SystemStatsResponse,
    summary="Get public system statistics",
)
async def get_system_stats(
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SystemStatsResponse:
    """Get real-time counts of diseases and symptoms in a single SQL query.

    This endpoint is public and does not require authentication.
    Used for the homepage statistics display.
    """
    response.headers["Cache-Control"] = _PUBLIC_CACHE_HEADER

    ttl = get_catalog_cache_ttl()
    cache_key = "public:stats"
    if ttl > 0:
        cached = catalog_cache.get(cache_key)
        if isinstance(cached, SystemStatsResponse):
            return cached

    symptom_count_subq = select(func.count(Symptom.id)).scalar_subquery()
    stmt = select(
        func.count(Disease.id).label("total_diseases"),
        func.coalesce(
            func.sum(case((Disease.is_published.is_(True), 1), else_=0)),
            0,
        ).label("published_diseases"),
        symptom_count_subq.label("total_symptoms"),
    )
    row = (await db.execute(stmt)).one()

    result = SystemStatsResponse(
        total_diseases=int(row.total_diseases or 0),
        total_symptoms=int(row.total_symptoms or 0),
        published_diseases=int(row.published_diseases or 0),
    )
    if ttl > 0:
        catalog_cache.set(cache_key, result, ttl)
    return result
