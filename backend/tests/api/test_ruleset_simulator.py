"""API tests for the dry-run What-If Ruleset Simulator."""

from __future__ import annotations

from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import create_access_token
from app.models.auth import Role, User
from app.models.diagnosis import DiagnosisSession
from app.models.disease import Disease, DiseaseSymptom
from app.models.ruleset import Ruleset
from app.models.symptom import Symptom, SymptomCategory
from app.models.translation import Translation
from scripts.seed import seed_database


@pytest.fixture(autouse=True)
async def _seed_data(db_session: AsyncSession) -> None:
    await seed_database(db_session)

    category = (await db_session.execute(select(SymptomCategory).limit(1))).scalar_one()
    s1 = Symptom(code="sim_white_mold", category_id=category.id, is_environmental=False)
    s2 = Symptom(code="sim_stem_rot", category_id=category.id, is_environmental=False)
    s3 = Symptom(code="sim_leaf_rust", category_id=category.id, is_environmental=False)
    db_session.add_all([s1, s2, s3])
    await db_session.flush()

    d1 = Disease(slug="sim-white-mold", pathogen_type="fungal", is_published=True)
    d2 = Disease(slug="sim-rust", pathogen_type="fungal", is_published=True)
    db_session.add_all([d1, d2])
    await db_session.flush()

    db_session.add_all(
        [
            Translation(
                entity_type="disease",
                entity_id=d1.id,
                locale="en",
                field="name",
                value="White Mold",
            ),
            Translation(
                entity_type="disease", entity_id=d2.id, locale="en", field="name", value="Rust"
            ),
            DiseaseSymptom(
                disease_id=d1.id, symptom_id=s1.id, weight=Decimal("0.60"), is_pathognomonic=True
            ),
            DiseaseSymptom(
                disease_id=d1.id, symptom_id=s2.id, weight=Decimal("0.40"), is_required=False
            ),
            DiseaseSymptom(
                disease_id=d2.id, symptom_id=s2.id, weight=Decimal("0.20"), is_required=False
            ),
            DiseaseSymptom(
                disease_id=d2.id, symptom_id=s3.id, weight=Decimal("0.80"), is_required=False
            ),
        ]
    )
    await db_session.commit()


async def _create_user_with_token(
    db_session: AsyncSession,
    username: str,
    role_name: str,
) -> tuple[User, str]:
    role = (
        await db_session.execute(
            select(Role).options(selectinload(Role.permissions)).where(Role.name == role_name)
        )
    ).scalar_one()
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
        permissions=[p.code for p in role.permissions],
    )
    return user, token


@pytest.mark.asyncio
async def test_ruleset_simulator_rbac_and_zero_writes(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Agronomists and admins can simulate without DB writes; growers are denied."""
    _, grower_token = await _create_user_with_token(db_session, "sim_grower", "grower")
    _, agronomist_token = await _create_user_with_token(db_session, "sim_expert", "agronomist")
    _, admin_token = await _create_user_with_token(db_session, "sim_admin", "admin")

    active_ruleset = (
        await db_session.execute(select(Ruleset).where(Ruleset.is_active == True))  # noqa: E712
    ).scalar_one()
    s1 = (
        await db_session.execute(select(Symptom).where(Symptom.code == "sim_white_mold"))
    ).scalar_one()
    s2 = (
        await db_session.execute(select(Symptom).where(Symptom.code == "sim_stem_rot"))
    ).scalar_one()
    answers = {str(s1.id): "yes", str(s2.id): "yes"}

    # 1. Grower is denied both listing and simulation
    assert (
        await client.get(
            "/api/v1/admin/rulesets",
            headers={"Authorization": f"Bearer {grower_token}"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/admin/rulesets/{active_ruleset.id}/simulate",
            json={"answers": answers, "locale": "en"},
            headers={"Authorization": f"Bearer {grower_token}"},
        )
    ).status_code == 403

    # 2. Agronomist can list and simulate, but cannot activate
    list_resp = await client.get(
        "/api/v1/admin/rulesets",
        headers={"Authorization": f"Bearer {agronomist_token}"},
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()) >= 1

    act_denied = await client.post(
        f"/api/v1/admin/rulesets/{active_ruleset.id}/activate",
        headers={"Authorization": f"Bearer {agronomist_token}"},
    )
    assert act_denied.status_code == 403

    sessions_before = await db_session.scalar(select(func.count(DiagnosisSession.id))) or 0

    # 3. Baseline simulation matches active output exactly (White Mold = 1.0, Rust = 0.20 < 0.35)
    sim_resp = await client.post(
        f"/api/v1/admin/rulesets/{active_ruleset.id}/simulate",
        json={"answers": answers, "locale": "en"},
        headers={"Authorization": f"Bearer {agronomist_token}"},
    )
    assert sim_resp.status_code == 200
    data = sim_resp.json()
    assert data["active_ruleset_version"] == active_ruleset.version
    assert data["simulated_ruleset_version"] == active_ruleset.version
    assert data["active_params"] == data["simulated_params"]
    assert len(data["active_results"]) == 1
    assert data["active_results"][0]["disease"]["slug"] == "sim-white-mold"
    assert all(d["status"] == "unchanged" for d in data["rank_deltas"])

    # 4. Lowering min_confidence surfaces Rust (score 0.20) as "added"
    loose_resp = await client.post(
        f"/api/v1/admin/rulesets/{active_ruleset.id}/simulate",
        json={
            "answers": answers,
            "locale": "en",
            "param_overrides": {"min_confidence": 0.15},
        },
        headers={"Authorization": f"Bearer {agronomist_token}"},
    )
    assert loose_resp.status_code == 200
    loose_data = loose_resp.json()
    assert len(loose_data["simulated_results"]) == 2
    statuses = {d["disease"]["slug"]: d["status"] for d in loose_data["rank_deltas"]}
    assert statuses["sim-white-mold"] == "unchanged"
    assert statuses["sim-rust"] == "added"

    # 5. Raising min_confidence above 0.85 drops White Mold when only s1 is observed
    strict_resp = await client.post(
        f"/api/v1/admin/rulesets/{active_ruleset.id}/simulate",
        json={
            "answers": {str(s1.id): "yes"},
            "locale": "en",
            "param_overrides": {"min_confidence": 0.95, "pathognomonic_floor": 0.70},
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert strict_resp.status_code == 200
    strict_data = strict_resp.json()
    assert strict_data["active_outcome"] == "matched"
    assert strict_data["simulated_outcome"] == "no_match"
    assert strict_data["rank_deltas"][0]["status"] == "dropped"

    # 6. Zero DB writes confirmed
    sessions_after = await db_session.scalar(select(func.count(DiagnosisSession.id))) or 0
    assert sessions_after == sessions_before

    # 7. Missing ruleset returns 404
    missing_resp = await client.post(
        "/api/v1/admin/rulesets/999999/simulate",
        json={"answers": answers, "locale": "en"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert missing_resp.status_code == 404
