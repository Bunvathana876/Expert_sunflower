"""Tests for GZip compression, HTTP Cache-Control headers, query consolidation, and TTL caching."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import TTLCache, catalog_cache, invalidate_catalog_cache
from app.core.config import get_settings
from app.core.security import create_access_token
from app.models.auth import Role, User
from app.models.disease import Disease
from app.models.enums import PathogenType
from app.models.symptom import Symptom, SymptomCategory
from app.models.translation import Translation
from scripts.seed import seed_database


@pytest.fixture(autouse=True)
async def _seed_and_clear_cache(db_session: AsyncSession) -> None:
    invalidate_catalog_cache()
    await seed_database(db_session)


def test_ttl_cache_hit_expiry_and_eviction() -> None:
    cache = TTLCache(max_entries=2)
    cache.set("a", 1, ttl_seconds=60)
    cache.set("b", 2, ttl_seconds=60)
    assert cache.get("a") == 1  # refreshes LRU order so 'b' is oldest
    cache.set("c", 3, ttl_seconds=60)

    assert cache.get("b") is None  # evicted
    assert cache.get("a") == 1
    assert cache.get("c") == 3

    cache.clear()
    assert cache.get("a") is None


@pytest.mark.asyncio
async def test_public_stats_consolidated_query_and_cache_headers(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """GET /public/stats returns accurate counts with public Cache-Control header."""
    cat = (await db_session.execute(select(SymptomCategory).limit(1))).scalar_one()
    db_session.add_all(
        [
            Disease(slug="pub-one", pathogen_type=PathogenType.FUNGAL, is_published=True),
            Disease(slug="draft-one", pathogen_type=PathogenType.VIRAL, is_published=False),
            Symptom(code="perf_sym_1", category_id=cat.id, is_environmental=False),
            Symptom(code="perf_sym_2", category_id=cat.id, is_environmental=True),
        ]
    )
    await db_session.commit()

    res = await client.get("/api/v1/public/stats")
    assert res.status_code == 200
    assert "public" in res.headers.get("cache-control", "")
    assert "max-age=60" in res.headers.get("cache-control", "")
    body = res.json()
    assert body["total_diseases"] == 2
    assert body["published_diseases"] == 1
    assert body["total_symptoms"] == 2


@pytest.mark.asyncio
async def test_gzip_compression_and_catalog_cache_headers(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Large catalog responses are GZip-compressed and carry appropriate Cache-Control headers."""
    cat = (await db_session.execute(select(SymptomCategory).limit(1))).scalar_one()

    # Seed enough symptoms so JSON exceeds GZip minimum_size (500 bytes)
    symptoms = [
        Symptom(code=f"gzip_symptom_{i:02d}", category_id=cat.id, is_environmental=False)
        for i in range(20)
    ]
    db_session.add_all(symptoms)

    pub_disease = Disease(slug="pub-gzip", pathogen_type=PathogenType.FUNGAL, is_published=True)
    draft_disease = Disease(
        slug="draft-gzip",
        pathogen_type=PathogenType.FUNGAL,
        is_published=False,
    )
    db_session.add_all([pub_disease, draft_disease])
    await db_session.flush()
    db_session.add(
        Translation(
            entity_type="disease",
            entity_id=pub_disease.id,
            locale="en",
            field="name",
            value="Published GZip Disease",
        )
    )
    await db_session.commit()

    sym_res = await client.get("/api/v1/symptoms", headers={"Accept-Encoding": "gzip"})
    assert sym_res.status_code == 200
    assert sym_res.headers.get("content-encoding") == "gzip"
    assert "public" in sym_res.headers.get("cache-control", "")

    pub_res = await client.get("/api/v1/diseases/pub-gzip")
    assert pub_res.status_code == 200
    assert "public" in pub_res.headers.get("cache-control", "")

    draft_res = await client.get("/api/v1/diseases/draft-gzip")
    assert draft_res.status_code == 200
    assert "no-store" in draft_res.headers.get("cache-control", "")


@pytest.mark.asyncio
async def test_catalog_cache_invalidated_on_disease_mutation(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """When production TTL caching is enabled, mutations immediately invalidate cached stats."""
    role = (await db_session.execute(select(Role).where(Role.name == "agronomist"))).scalar_one()
    user = User(
        email="cache_agro@example.com",
        username="cache_agro",
        password_hash="fakehash",
        role_id=role.id,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    token, _ = create_access_token(
        user_id=user.id,
        role="agronomist",
        permissions=["disease:create"],
    )

    settings = get_settings()
    with patch.object(settings, "CATALOG_CACHE_TTL_SEC", 60):
        invalidate_catalog_cache()
        first = await client.get("/api/v1/public/stats")
        assert first.status_code == 200
        assert first.json()["total_diseases"] == 0
        assert catalog_cache.get("public:stats") is not None

        # Create a new disease -> must invalidate cache
        create_res = await client.post(
            "/api/v1/diseases",
            json={
                "slug": "cached-invalidation-test",
                "pathogen_type": "fungal",
                "is_published": True,
                "name_en": "Cached Invalidation Test",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert create_res.status_code == 201
        assert catalog_cache.get("public:stats") is None

        second = await client.get("/api/v1/public/stats")
        assert second.status_code == 200
        assert second.json()["total_diseases"] == 1
        assert second.json()["published_diseases"] == 1

    invalidate_catalog_cache()
