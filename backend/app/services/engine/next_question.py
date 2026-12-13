"""Select questions that best distinguish disease rules by simulated answers."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.services.engine.scoring import Answer, DiseaseRule, EngineParams, score_disease


@dataclass(frozen=True)
class NextQuestion:
    """Suggested symptom question with a score-separation estimate in bits."""

    symptom_id: int
    information_gain: float


def calculate_entropy(confidences: Sequence[float]) -> float:
    """Calculate Shannon entropy of a confidence distribution in bits.

    H(P) = - Σ p_i * log2(p_i) for p_i > 0
    """
    total = sum(confidences)
    if total <= 0.0:
        return 0.0

    h = 0.0
    for c in confidences:
        if c > 0.0:
            p = c / total
            h -= p * math.log2(p)
    return h


def next_best_questions(
    rules: Sequence[DiseaseRule],
    answers: Mapping[int, Answer],
    params: EngineParams,
    k: int = 3,
) -> list[NextQuestion]:
    """Suggest unanswered symptoms that best separate the disease rules.

    Use all rule scores for question selection. The result ranking's confidence
    cutoff would otherwise discard candidates before a useful question is asked.
    """
    if not rules or k <= 0:
        return []

    def score_distribution(candidate_answers: Mapping[int, Answer]) -> list[float]:
        # A small baseline keeps diseases with no positive evidence in the comparison.
        scores = [score_disease(rule, candidate_answers, params).score + 0.01 for rule in rules]
        total = sum(scores)
        return [score / total for score in scores]

    symptom_max_weight: dict[int, float] = {}
    for rule in rules:
        for sw in rule.symptoms:
            symptom_max_weight[sw.symptom_id] = max(
                symptom_max_weight.get(sw.symptom_id, 0.0), sw.weight
            )

    scored_questions: list[NextQuestion] = []
    for symptom_id in symptom_max_weight:
        if answers.get(symptom_id) in ("yes", "no"):
            continue
        yes_distribution = score_distribution({**answers, symptom_id: "yes"})
        no_distribution = score_distribution({**answers, symptom_id: "no"})
        midpoint = [
            (yes + no) / 2 for yes, no in zip(yes_distribution, no_distribution, strict=True)
        ]
        # Jensen-Shannon divergence measures how differently yes/no rank the rules.
        gain = calculate_entropy(midpoint) - (
            calculate_entropy(yes_distribution) + calculate_entropy(no_distribution)
        ) / 2
        scored_questions.append(
            NextQuestion(
                symptom_id=symptom_id,
                information_gain=round(max(0.0, gain), 4),
            )
        )

    # Weight resolves ties when a single rule remains plausible.
    scored_questions.sort(
        key=lambda q: (-q.information_gain, -symptom_max_weight[q.symptom_id], q.symptom_id)
    )

    return scored_questions[:k]
