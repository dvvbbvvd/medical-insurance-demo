"""可复现的关键词意图分类基线。"""

from __future__ import annotations

from medical_insurance.intent_labels import BASELINE_TERMS, INTENT_LABEL_ORDER
from medical_insurance.models import IntentLabel, IntentPrediction
from medical_insurance.text_processing import normalize_text, tokenize

MODEL_VERSION = "keyword-baseline-v1"
_TIE_PRIORITY: tuple[IntentLabel, ...] = (
    IntentLabel.emergency,
    IntentLabel.filing,
    IntentLabel.benefits,
    IntentLabel.settlement,
    IntentLabel.directory,
    IntentLabel.other,
)


def classify_keyword(question: str) -> IntentPrediction:
    """按固定词表和并列优先级返回六类意图预测。"""

    normalized = normalize_text(question)
    scores: dict[IntentLabel, int] = {}
    matched_terms: list[str] = []
    for label in INTENT_LABEL_ORDER:
        matched = [
            term for term in BASELINE_TERMS[label] if term in normalized
        ]
        scores[label] = sum(BASELINE_TERMS[label][term] for term in matched)
        matched_terms.extend(matched)

    matched_terms.sort(key=lambda term: (normalized.find(term), -len(term), term))
    total_score = sum(scores.values())
    top_score = max(scores.values(), default=0)
    intent = (
        next(label for label in _TIE_PRIORITY if scores[label] == top_score)
        if top_score
        else IntentLabel.other
    )
    confidence = top_score / total_score if total_score else 0.0

    return IntentPrediction(
        intent=intent,
        confidence=confidence,
        method="keyword",
        model_version=MODEL_VERSION,
        evidence=matched_terms,
        tokens=tokenize(question),
    )
