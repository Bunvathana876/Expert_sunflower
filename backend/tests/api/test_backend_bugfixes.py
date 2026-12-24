"""Regression tests for backend API and repository bug fixes."""

from __future__ import annotations

import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai.config import ai_config
from app.core.security import create_access_token
from app.models.auth import Role, User
from app.models.diagnosis import DiagnosisSelectedSymptom, DiagnosisSession
from app.models.disease import Disease, DiseaseSymptom
from app.models.enums import DiagnosisAnswer, DiagnosisOutcome, PathogenType
from app.models.ruleset import Ruleset
from app.models.symptom import Symptom, SymptomCategory
from app.models.translation import Translation
from scripts.seed import seed_database


@pytest.fixture(autouse=True)
async def _seed_data(db_session: AsyncSession) -> None:
    await seed_database(db_session)


async def _create_user_with_token(
    db_session: AsyncSession,
    username: str,
    role_name: str,
    permissions: list[str],
) -> tuple[User, str]:
    role_res = await db_session.execute(select(Role).where(Role.name == role_name))
    role = role_res.scalar_one()

    user = User(
        email=f"{username}@example.com",
        username=username,
        password_hash="fakehash",
        role_id=role.id,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    token, _ = create_access_token(
        user_id=user.id,
        role=role_name,
        permissions=permissions,
    )
    return user, token


@pytest.mark.asyncio
async def test_diseases_filter_by_category_code_and_numeric_id(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """GET /diseases?category=... works with both category code and numeric category ID."""
    cat_res = await db_session.execute(select(SymptomCategory).order_by(SymptomCategory.id))
    categories = list(cat_res.scalars().all())
    cat_a, cat_b = categories[0], categories[1]

    s_a = Symptom(code="bugfix_sym_a", category_id=cat_a.id, is_environmental=False)
    s_b = Symptom(code="bugfix_sym_b", category_id=cat_b.id, is_environmental=False)
    d_a = Disease(slug="bugfix-disease-a", pathogen_type=PathogenType.FUNGAL, is_published=True)
    d_b = Disease(slug="bugfix-disease-b", pathogen_type=PathogenType.BACTERIAL, is_published=True)
    db_session.add_all([s_a, s_b, d_a, d_b])
    await db_session.flush()

    db_session.add_all(
        [
            DiseaseSymptom(disease_id=d_a.id, symptom_id=s_a.id, weight=Decimal("0.80")),
            DiseaseSymptom(disease_id=d_b.id, symptom_id=s_b.id, weight=Decimal("0.80")),
        ]
    )
    await db_session.commit()

    # Filter by category code
    res_code = await client.get(f"/api/v1/diseases?category={cat_a.code}")
    assert res_code.status_code == 200
    assert [item["slug"] for item in res_code.json()["items"]] == ["bugfix-disease-a"]

    # Filter by numeric category ID (previously raised ArgumentError from .cast(str))
    res_id = await client.get(f"/api/v1/diseases?category={cat_b.id}")
    assert res_id.status_code == 200
    assert [item["slug"] for item in res_id.json()["items"]] == ["bugfix-disease-b"]


@pytest.mark.asyncio
async def test_analytics_top_symptoms_prefers_requested_locale(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """GET /analytics/overview deterministically prefers requested locale over English."""
    user, token = await _create_user_with_token(
        db_session, "agro_locale", "agronomist", ["analytics:read"]
    )
    cat = (await db_session.execute(select(SymptomCategory).limit(1))).scalar_one()
    ruleset = (await db_session.execute(select(Ruleset).limit(1))).scalar_one()

    sym = Symptom(code="locale_test_sym", category_id=cat.id, is_environmental=False)
    db_session.add(sym)
    await db_session.flush()

    # Insert Khmer first, English second to expose naive dict-comprehension overwrite bugs
    db_session.add_all(
        [
            Translation(
                entity_type="symptom",
                entity_id=sym.id,
                locale="km",
                field="label",
                value="ស្នាមពណ៌លឿងលើស្លឹក",
            ),
            Translation(
                entity_type="symptom",
                entity_id=sym.id,
                locale="en",
                field="label",
                value="Yellow leaf spots",
            ),
        ]
    )

    session = DiagnosisSession(
        id=uuid.uuid4(),
        user_id=user.id,
        ruleset_id=ruleset.id,
        locale="km",
        symptom_count=1,
        outcome=DiagnosisOutcome.NO_MATCH,
    )
    db_session.add(session)
    await db_session.flush()
    db_session.add(
        DiagnosisSelectedSymptom(
            session_id=session.id,
            symptom_id=sym.id,
            answer=DiagnosisAnswer.YES,
        )
    )
    await db_session.commit()

    res = await client.get(
        "/api/v1/analytics/overview",
        headers={"Authorization": f"Bearer {token}", "Accept-Language": "km"},
    )
    assert res.status_code == 200
    top_symptoms = res.json()["top_symptoms"]
    assert len(top_symptoms) == 1
    assert top_symptoms[0]["label"] == "ស្នាមពណ៌លឿងលើស្លឹក"


@pytest.mark.asyncio
async def test_admin_users_pagination_bounds_and_role_refresh(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """GET /admin/users validates pagination bounds and PATCH reflects updated role name."""
    _admin, admin_token = await _create_user_with_token(
        db_session, "admin_bounds", "admin", ["user:manage"]
    )
    target, _ = await _create_user_with_token(db_session, "role_change_user", "grower", [])
    agro_role = (
        await db_session.execute(select(Role).where(Role.name == "agronomist"))
    ).scalar_one()

    # Invalid pagination parameters rejected with 422
    bad_page = await client.get(
        "/api/v1/admin/users?page=0",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_page.status_code == 422

    bad_size = await client.get(
        "/api/v1/admin/users?size=500",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_size.status_code == 422

    # Updating role_id returns the new role name immediately (not stale 'grower')
    patch_res = await client.patch(
        f"/api/v1/admin/users/{target.id}",
        json={"role_id": agro_role.id},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["role_id"] == agro_role.id
    assert patch_res.json()["role"] == "agronomist"


@pytest.mark.asyncio
async def test_admin_activate_ruleset_returns_publisher_username(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """POST /admin/rulesets/{id}/activate returns the activating admin's username."""
    _admin, admin_token = await _create_user_with_token(
        db_session, "publisher_admin", "admin", ["ruleset:manage"]
    )
    rs = Ruleset(
        version="v2.1-bugfix",
        algorithm="weighted_normalized_v2",
        params={"lambda_absent": 0.5, "min_confidence": 0.35},
        is_active=False,
    )
    db_session.add(rs)
    await db_session.commit()

    res = await client.post(
        f"/api/v1/admin/rulesets/{rs.id}/activate",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == 200
    assert res.json()["published_by"] == "publisher_admin"


@pytest.mark.asyncio
async def test_disease_invalid_media_id_returns_422(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Creating or updating a disease with nonexistent image_media_id returns 422."""
    _agro, token = await _create_user_with_token(
        db_session, "agro_media", "agronomist", ["disease:create", "disease:update"]
    )

    create_res = await client.post(
        "/api/v1/diseases",
        json={
            "slug": "missing-media-disease",
            "pathogen_type": "fungal",
            "image_media_id": 999999,
            "name_en": "Missing Media Disease",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert create_res.status_code == 422
    assert create_res.headers["content-type"] == "application/problem+json"

    valid_res = await client.post(
        "/api/v1/diseases",
        json={
            "slug": "valid-media-disease",
            "pathogen_type": "fungal",
            "name_en": "Valid Media Disease",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert valid_res.status_code == 201
    disease_id = valid_res.json()["id"]

    patch_res = await client.patch(
        f"/api/v1/diseases/{disease_id}",
        json={"image_media_id": 999999},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert patch_res.status_code == 422


@pytest.mark.asyncio
async def test_feedback_invalid_diagnosis_session_returns_422(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """POST /feedback rejects malformed or nonexistent diagnosis_session_id with 422."""
    bad_uuid = await client.post(
        "/api/v1/feedback",
        json={
            "subject": "Bad UUID",
            "message": "Testing malformed session ID",
            "diagnosis_session_id": "not-a-uuid",
        },
    )
    assert bad_uuid.status_code == 422

    missing_session = await client.post(
        "/api/v1/feedback",
        json={
            "subject": "Missing session",
            "message": "Testing nonexistent session ID",
            "diagnosis_session_id": str(uuid.uuid4()),
        },
    )
    assert missing_session.status_code == 422


@pytest.mark.asyncio
async def test_diagnosis_history_uses_localized_disease_name(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """GET /diagnosis/sessions returns translated disease name in the session's locale."""
    user, token = await _create_user_with_token(
        db_session, "history_km_user", "grower", ["diagnosis:read_own"]
    )
    ruleset = (await db_session.execute(select(Ruleset).limit(1))).scalar_one()

    disease = Disease(
        slug="downy-mildew-test",
        pathogen_type=PathogenType.FUNGAL,
        is_published=True,
    )
    db_session.add(disease)
    await db_session.flush()
    db_session.add_all(
        [
            Translation(
                entity_type="disease",
                entity_id=disease.id,
                locale="en",
                field="name",
                value="Downy Mildew",
            ),
            Translation(
                entity_type="disease",
                entity_id=disease.id,
                locale="km",
                field="name",
                value="ជំងឺផ្សិតស្លឹក",
            ),
        ]
    )

    session = DiagnosisSession(
        id=uuid.uuid4(),
        user_id=user.id,
        ruleset_id=ruleset.id,
        locale="km",
        symptom_count=2,
        top_disease_id=disease.id,
        top_confidence=Decimal("0.850"),
        outcome=DiagnosisOutcome.MATCHED,
    )
    db_session.add(session)
    await db_session.commit()

    res = await client.get(
        "/api/v1/diagnosis/sessions",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) == 1
    assert items[0]["top_disease"]["name"] == "ជំងឺផ្សិតស្លឹក"


@pytest.mark.asyncio
async def test_ai_admin_chat_does_not_leak_internal_errors(
    app_instance: FastAPI,
    db_session: AsyncSession,
) -> None:
    """Unexpected errors in /ai/admin/chat return sanitized problem+json without raw trace text."""
    _admin, admin_token = await _create_user_with_token(
        db_session, "ai_err_admin", "admin", ["disease:read"]
    )
    secret_boom = RuntimeError("postgresql://secret_user:top_secret_pw@db/prod crashed")

    transport = ASGITransport(app=app_instance, raise_app_exceptions=False)  # type: ignore[arg-type]
    async with AsyncClient(transport=transport, base_url="http://test") as no_raise_client:
        with (
            patch.object(ai_config, "AI_ENABLED", True),
            patch(
                "ai.services.admin_chat_service.AdminChatService.handle_admin_chat",
                new=AsyncMock(side_effect=secret_boom),
            ),
        ):
            res = await no_raise_client.post(
                "/api/v1/ai/admin/chat",
                json={"message": "List all diseases"},
                headers={"Authorization": f"Bearer {admin_token}"},
            )

    assert res.status_code == 500
    assert res.headers["content-type"] == "application/problem+json"
    body = res.json()
    assert "top_secret_pw" not in body["detail"]
    assert body["detail"] == "An unexpected internal error occurred."
