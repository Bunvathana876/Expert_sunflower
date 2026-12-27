"""Diagnosis runner and persistence service.

This is the only module in the engine package allowed to interact with the database.
Connects the pure engine functions to repository loading and persistence.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy.exc import IntegrityError

from app.core.cache import catalog_cache, get_catalog_cache_ttl
from app.core.errors import ConflictError, NotFoundError
from app.models.auth import User
from app.models.diagnosis import (
    DiagnosisResult,
    DiagnosisSelectedSymptom,
    DiagnosisSession,
)
from app.models.enums import (
    DiagnosisAnswer,
    DiagnosisOutcome,
)
from app.models.ruleset import Ruleset
from app.repositories.diagnosis import DiagnosisRepository
from app.schemas.admin import (
    RulesetParamOverrides,
    RulesetRankDelta,
    RulesetSimulateResponse,
)
from app.schemas.diagnosis import (
    AnswerType,
    DiagnosisRequest,
    DiagnosisResponse,
    DiagnosisResultDTO,
    DiagnosisSessionDetailResponse,
    DiagnosisSessionListResponse,
    DiagnosisSessionSummaryDTO,
    DiseaseRef,
    EvidenceDTO,
    EvidenceSymptomDTO,
    NextQuestionDTO,
    SelectedSymptomDTO,
)
from app.services.engine.explain import build_evidence
from app.services.engine.next_question import next_best_questions
from app.services.engine.scoring import (
    DiseaseRule,
    EngineParams,
    SymptomWeight,
    rank,
)


@dataclass(frozen=True)
class _EngineContext:
    """Immutable, session-free snapshot of active ruleset and published disease rules."""

    ruleset_id: int
    ruleset_version: str
    params: EngineParams
    rules: tuple[DiseaseRule, ...]
    disease_names: dict[int, str]
    symptom_codes: dict[int, str]


class DiagnosisRunner:
    """Orchestrates diagnosis rule evaluation, evidence building, and database persistence."""

    def __init__(self, repository: DiagnosisRepository) -> None:
        self.repository = repository

    async def _load_engine_context(self, locale: str) -> _EngineContext:
        """Fetch active ruleset and published disease rules (with optional production TTL cache)."""
        ttl = get_catalog_cache_ttl()
        cache_key = f"diagnosis_engine_ctx:{locale}"
        if ttl > 0:
            cached = catalog_cache.get(cache_key)
            if isinstance(cached, _EngineContext):
                return cached

        ruleset = await self.repository.get_active_ruleset()
        if ruleset is None:
            raise NotFoundError(detail="No active ruleset configured")

        params_dict = ruleset.params or {}
        params = EngineParams(
            lambda_absent=float(params_dict.get("lambda_absent", 0.5)),
            min_confidence=float(params_dict.get("min_confidence", 0.35)),
            pathognomonic_floor=float(params_dict.get("pathognomonic_floor", 0.85)),
            required_missing_penalty=float(params_dict.get("required_missing_penalty", 0.25)),
        )

        diseases = await self.repository.get_published_diseases_with_rules()
        disease_names = await self.repository.get_disease_names(locale=locale)
        symptom_code_map = await self.repository.get_symptom_code_map()

        disease_rules: list[DiseaseRule] = []
        for d in diseases:
            sweights: list[SymptomWeight] = []
            for ds in d.disease_symptoms:
                sweights.append(
                    SymptomWeight(
                        symptom_id=ds.symptom_id,
                        weight=float(ds.weight),
                        is_required=ds.is_required,
                        is_pathognomonic=ds.is_pathognomonic,
                    )
                )
                if ds.symptom and ds.symptom.code:
                    symptom_code_map[ds.symptom_id] = ds.symptom.code

            disease_rules.append(
                DiseaseRule(
                    disease_id=d.id,
                    slug=d.slug,
                    symptoms=tuple(sweights),
                )
            )

        ctx = _EngineContext(
            ruleset_id=ruleset.id,
            ruleset_version=ruleset.version,
            params=params,
            rules=tuple(disease_rules),
            disease_names=disease_names,
            symptom_codes=symptom_code_map,
        )
        if ttl > 0:
            catalog_cache.set(cache_key, ctx, ttl)
        return ctx

    def _evaluate(
        self,
        ctx: _EngineContext,
        answers: Mapping[int, AnswerType],
        locale: str,
    ) -> tuple[
        DiagnosisOutcome,
        list[DiagnosisResultDTO],
        list[NextQuestionDTO],
        str | None,
    ]:
        """Pure evaluation generating ranked results, evidence, and next questions."""
        ranked_scores = rank(ctx.rules, answers, ctx.params)
        rule_map = {r.disease_id: r for r in ctx.rules}

        results: list[DiagnosisResultDTO] = []
        for i, score_item in enumerate(ranked_scores, start=1):
            rule = rule_map[score_item.disease_id]
            explanation = build_evidence(rule, answers)

            disease_name = ctx.disease_names.get(
                score_item.disease_id,
                score_item.slug.replace("-", " ").title(),
            )

            evidence_dto = EvidenceDTO(
                supporting=[
                    EvidenceSymptomDTO(
                        symptom=ctx.symptom_codes.get(item.symptom_id, str(item.symptom_id)),
                        weight=item.weight,
                    )
                    for item in explanation.supporting
                ],
                against=[
                    EvidenceSymptomDTO(
                        symptom=ctx.symptom_codes.get(item.symptom_id, str(item.symptom_id)),
                        weight=item.weight,
                    )
                    for item in explanation.against
                ],
                missing_key=[
                    EvidenceSymptomDTO(
                        symptom=ctx.symptom_codes.get(item.symptom_id, str(item.symptom_id)),
                        weight=item.weight,
                    )
                    for item in explanation.missing_key
                ],
            )

            results.append(
                DiagnosisResultDTO(
                    rank=i,
                    disease=DiseaseRef(
                        id=score_item.disease_id,
                        slug=score_item.slug,
                        name=disease_name,
                    ),
                    score=round(score_item.score, 3),
                    confidence=round(score_item.confidence, 3),
                    evidence=evidence_dto,
                )
            )

        next_questions_raw = next_best_questions(ctx.rules, answers, ctx.params, k=3)
        next_questions: list[NextQuestionDTO] = [
            NextQuestionDTO(
                symptom=ctx.symptom_codes.get(q.symptom_id, str(q.symptom_id)),
                information_gain=q.information_gain,
            )
            for q in next_questions_raw
        ]

        if results:
            outcome = DiagnosisOutcome.MATCHED
            feedback_prompt = None
        else:
            outcome = DiagnosisOutcome.NO_MATCH
            feedback_prompt = (
                "មិនមានជំងឺដែលត្រូវគ្នានឹងរោគសញ្ញាទាំងនេះទេ។ លោកអ្នកអាចផ្ញើមតិកែលម្អ ឬពិគ្រោះជាមួយអ្នកជំនាញកសិកម្ម។"
                if locale == "km"
                else (
                    "No matching disease identified with the observed symptoms. "
                    "You can submit feedback with crop photos or contact an "
                    "agronomist for guidance."
                )
            )

        return outcome, results, next_questions, feedback_prompt

    async def preview(self, req: DiagnosisRequest) -> DiagnosisResponse:
        """Stateless preview evaluation with zero database writes."""
        ctx = await self._load_engine_context(req.locale)
        outcome, results, next_questions, feedback_prompt = self._evaluate(
            ctx=ctx,
            answers=req.answers,
            locale=req.locale,
        )

        return DiagnosisResponse(
            session_id=None,
            ruleset_version=ctx.ruleset_version,
            outcome=outcome,
            results=results,
            next_best_questions=next_questions,
            feedback_prompt=feedback_prompt,
        )

    async def simulate(
        self,
        *,
        target_ruleset: Ruleset,
        answers: Mapping[int, AnswerType],
        locale: str = "en",
        param_overrides: RulesetParamOverrides | None = None,
    ) -> RulesetSimulateResponse:
        """Compare active ruleset against candidate parameters with zero DB writes."""
        active_ctx = await self._load_engine_context(locale)
        active_outcome, active_results, _, _ = self._evaluate(
            ctx=active_ctx,
            answers=answers,
            locale=locale,
        )

        base = target_ruleset.params or {}
        overrides = param_overrides.model_dump(exclude_none=True) if param_overrides else {}
        merged_params = EngineParams(
            lambda_absent=float(overrides.get("lambda_absent", base.get("lambda_absent", 0.5))),
            min_confidence=float(overrides.get("min_confidence", base.get("min_confidence", 0.35))),
            pathognomonic_floor=float(
                overrides.get("pathognomonic_floor", base.get("pathognomonic_floor", 0.85))
            ),
            required_missing_penalty=float(
                overrides.get(
                    "required_missing_penalty",
                    base.get("required_missing_penalty", 0.25),
                )
            ),
        )

        sim_ctx = _EngineContext(
            ruleset_id=target_ruleset.id,
            ruleset_version=target_ruleset.version,
            params=merged_params,
            rules=active_ctx.rules,
            disease_names=active_ctx.disease_names,
            symptom_codes=active_ctx.symptom_codes,
        )
        sim_outcome, sim_results, _, _ = self._evaluate(
            ctx=sim_ctx,
            answers=answers,
            locale=locale,
        )

        active_by_slug = {r.disease.slug: r for r in active_results}
        sim_by_slug = {r.disease.slug: r for r in sim_results}
        ordered_slugs = [r.disease.slug for r in sim_results] + [
            r.disease.slug for r in active_results if r.disease.slug not in sim_by_slug
        ]

        rank_deltas: list[RulesetRankDelta] = []
        for slug in ordered_slugs:
            act = active_by_slug.get(slug)
            sim = sim_by_slug.get(slug)
            disease_ref = sim.disease if sim else act.disease  # type: ignore[union-attr]

            status: Literal["unchanged", "moved_up", "moved_down", "added", "dropped"]
            rank_change: int | None = None
            if act is None and sim is not None:
                status = "added"
            elif act is not None and sim is None:
                status = "dropped"
            elif act is not None and sim is not None:
                rank_change = act.rank - sim.rank
                if rank_change > 0:
                    status = "moved_up"
                elif rank_change < 0:
                    status = "moved_down"
                else:
                    status = "unchanged"
            else:
                continue

            rank_deltas.append(
                RulesetRankDelta(
                    disease=disease_ref,
                    active_rank=act.rank if act else None,
                    simulated_rank=sim.rank if sim else None,
                    rank_change=rank_change,
                    status=status,
                    active_score=act.score if act else None,
                    simulated_score=sim.score if sim else None,
                    active_confidence=act.confidence if act else None,
                    simulated_confidence=sim.confidence if sim else None,
                )
            )

        return RulesetSimulateResponse(
            active_ruleset_version=active_ctx.ruleset_version,
            simulated_ruleset_version=target_ruleset.version,
            active_params=asdict(active_ctx.params),
            simulated_params=asdict(merged_params),
            active_outcome=active_outcome,
            simulated_outcome=sim_outcome,
            active_results=active_results,
            simulated_results=sim_results,
            rank_deltas=rank_deltas,
        )

    async def create_session(
        self,
        req: DiagnosisRequest,
        user: User | None,
    ) -> DiagnosisResponse:
        """Evaluate diagnosis and persist the session, selected symptoms, and ranked results."""
        session_id = (
            uuid.uuid5(uuid.NAMESPACE_URL, f"sunflower-diagnosis:{user.id}:{req.client_request_id}")
            if user and req.client_request_id
            else uuid.uuid4()
        )
        if req.client_request_id:
            existing = await self.repository.get_session_by_id(session_id)
            if existing is not None:
                return await self._replay_session(req, user, session_id, existing)

        ctx = await self._load_engine_context(req.locale)
        outcome, results, next_questions, feedback_prompt = self._evaluate(
            ctx=ctx,
            answers=req.answers,
            locale=req.locale,
        )

        top_disease_id = results[0].disease.id if results else None
        top_confidence = Decimal(f"{results[0].confidence:.3f}") if results else None

        session = DiagnosisSession(
            id=session_id,
            user_id=user.id if user else None,
            ruleset_id=ctx.ruleset_id,
            locale=req.locale,
            symptom_count=len(req.answers),
            top_disease_id=top_disease_id,
            top_confidence=top_confidence,
            outcome=outcome,
        )

        # Selected symptoms
        for symptom_id, ans in req.answers.items():
            session.selected_symptoms.append(
                DiagnosisSelectedSymptom(
                    session_id=session_id,
                    symptom_id=symptom_id,
                    answer=DiagnosisAnswer(ans),
                )
            )

        # Ranked results with evidence JSONB snapshot
        for r in results:
            session.results.append(
                DiagnosisResult(
                    session_id=session_id,
                    rank=r.rank,
                    disease_id=r.disease.id,
                    disease_name_snapshot=r.disease.name,
                    score=Decimal(f"{r.score:.3f}"),
                    confidence=Decimal(f"{r.confidence:.3f}"),
                    evidence=r.evidence.model_dump(),
                )
            )

        if req.client_request_id:
            try:
                async with self.repository.session.begin_nested():
                    await self.repository.save_session(session)
            except IntegrityError:
                existing = await self.repository.get_session_by_id(session_id)
                if existing is None:
                    raise
                return await self._replay_session(req, user, session_id, existing)
        else:
            await self.repository.save_session(session)

        return DiagnosisResponse(
            session_id=session.id,
            ruleset_version=ctx.ruleset_version,
            outcome=outcome,
            results=results,
            next_best_questions=next_questions,
            feedback_prompt=feedback_prompt,
        )

    async def _replay_session(
        self,
        req: DiagnosisRequest,
        user: User | None,
        session_id: uuid.UUID,
        existing: DiagnosisSession,
    ) -> DiagnosisResponse:
        """Return a saved submission only when its owner and answers match the retry."""
        saved_answers = {item.symptom_id: item.answer.value for item in existing.selected_symptoms}
        if (
            user is None
            or existing.user_id != user.id
            or existing.locale != req.locale
            or saved_answers != req.answers
        ):
            raise ConflictError(detail="Request ID was already used for a different diagnosis")

        detail = await self.get_session(session_id, user)
        return DiagnosisResponse(
            session_id=detail.session_id,
            ruleset_version=detail.ruleset_version,
            outcome=detail.outcome,
            results=detail.results,
            next_best_questions=detail.next_best_questions,
            feedback_prompt=detail.feedback_prompt,
        )

    async def get_history(
        self,
        user_id: int,
        page: int = 1,
        size: int = 20,
    ) -> DiagnosisSessionListResponse:
        """Fetch paginated history of diagnosis sessions for a grower."""
        sessions, total = await self.repository.get_user_sessions(
            user_id=user_id,
            page=page,
            size=size,
        )

        top_disease_ids = [s.top_disease.id for s in sessions if s.top_disease is not None]
        session_locales = [s.locale for s in sessions]
        localized_names = await self.repository.get_disease_names_by_ids(
            top_disease_ids,
            session_locales,
        )

        items: list[DiagnosisSessionSummaryDTO] = []
        for s in sessions:
            top_ref = None
            if s.top_disease:
                fallback_name = s.top_disease.slug.replace("-", " ").title()
                display_name = (
                    localized_names.get((s.top_disease.id, s.locale))
                    or localized_names.get((s.top_disease.id, "en"))
                    or fallback_name
                )
                top_ref = DiseaseRef(
                    id=s.top_disease.id,
                    slug=s.top_disease.slug,
                    name=display_name,
                )

            items.append(
                DiagnosisSessionSummaryDTO(
                    id=s.id,
                    created_at=s.created_at,
                    locale=s.locale,
                    symptom_count=s.symptom_count,
                    outcome=s.outcome,
                    top_disease=top_ref,
                    top_confidence=float(s.top_confidence)
                    if s.top_confidence is not None
                    else None,
                )
            )

        return DiagnosisSessionListResponse(
            items=items,
            total=total,
            page=page,
            size=size,
        )

    async def get_session(
        self,
        session_id: uuid.UUID,
        current_user: User,
    ) -> DiagnosisSessionDetailResponse:
        """Retrieve full details of a diagnosis session.

        Enforces privacy: non-owner without 'diagnosis:read_all' gets 404 (not 403),
        preventing session existence leaks.
        """
        session = await self.repository.get_session_by_id(session_id)
        if session is None:
            raise NotFoundError(detail="Diagnosis session not found")

        # Privacy check: must be owner or have diagnosis:read_all
        is_owner = session.user_id == current_user.id
        has_read_all = current_user.has_permission("diagnosis:read_all")

        if not is_owner and not has_read_all:
            # Do NOT leak existence with 403; raise 404
            raise NotFoundError(detail="Diagnosis session not found")

        # Reconstruct response DTO
        selected_symptoms: list[SelectedSymptomDTO] = []
        for sel in session.selected_symptoms:
            code = sel.symptom.code if sel.symptom else str(sel.symptom_id)
            selected_symptoms.append(
                SelectedSymptomDTO(
                    symptom_id=sel.symptom_id,
                    symptom_code=code,
                    answer=sel.answer,
                )
            )

        results_dto: list[DiagnosisResultDTO] = []
        for r in session.results:
            slug = r.disease.slug if r.disease else "unknown"
            results_dto.append(
                DiagnosisResultDTO(
                    rank=r.rank,
                    disease=DiseaseRef(
                        id=r.disease_id,
                        slug=slug,
                        name=r.disease_name_snapshot,
                    ),
                    score=float(r.score),
                    confidence=float(r.confidence),
                    evidence=EvidenceDTO.model_validate(r.evidence),
                )
            )

        feedback_prompt = None
        if session.outcome == DiagnosisOutcome.NO_MATCH:
            feedback_prompt = (
                "មិនមានជំងឺដែលត្រូវគ្នានឹងរោគសញ្ញាទាំងនេះទេ។ លោកអ្នកអាចផ្ញើមតិកែលម្អ ឬពិគ្រោះជាមួយអ្នកជំនាញកសិកម្ម។"
                if session.locale == "km"
                else (
                    "No matching disease identified with the observed symptoms. "
                    "You can submit feedback with crop photos or contact an "
                    "agronomist for guidance."
                )
            )

        return DiagnosisSessionDetailResponse(
            session_id=session.id,
            ruleset_version=session.ruleset.version if session.ruleset else "unknown",
            outcome=session.outcome,
            locale=session.locale,
            created_at=session.created_at,
            symptom_count=session.symptom_count,
            selected_symptoms=selected_symptoms,
            results=results_dto,
            next_best_questions=[],
            feedback_prompt=feedback_prompt,
        )
