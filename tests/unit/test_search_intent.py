from datetime import date

import pytest

from medical_insurance.models import IntentPrediction
from medical_insurance.search import PolicySearchService

DATE = date(2026, 11, 29)


def test_type_boost_never_adds_unmatched_document(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    baseline = service.search("起付线", as_of=DATE)
    boosted = service.search(
        "起付线",
        intent_preference=IntentPrediction(
            intent="filing",
            confidence=0.9,
            method="model",
            model_version="m1",
            tokens=[],
            evidence=[],
        ),
        as_of=DATE,
    )

    assert {result.document_id for result in boosted} <= {
        result.document_id for result in baseline
    }


def test_low_confidence_other_keyword_and_manual_filters_do_not_boost(
    make_search_units,
) -> None:
    service = PolicySearchService(make_search_units())
    baseline = service.search("异地就医", as_of=DATE)
    ineligible = [
        IntentPrediction(
            intent="filing",
            confidence=0.54,
            method="model",
            model_version="m1",
            tokens=[],
            evidence=[],
        ),
        IntentPrediction(
            intent="other",
            confidence=0.90,
            method="model",
            model_version="m1",
            tokens=[],
            evidence=[],
        ),
        IntentPrediction(
            intent="filing",
            confidence=0.90,
            method="keyword",
            model_version="keyword-baseline-v1",
            tokens=[],
            evidence=[],
        ),
    ]
    for prediction in ineligible:
        actual = service.search(
            "异地就医",
            intent_preference=prediction,
            as_of=DATE,
        )
        assert [(result.document_id, result.base_score) for result in actual] == [
            (result.document_id, result.base_score) for result in baseline
        ]
        assert actual == baseline

    manual = service.search(
        "异地就医",
        manual_policy_type="filing",
        intent_preference=ineligible[0],
        as_of=DATE,
    )
    assert manual
    assert {result.policy_type.value for result in manual} == {"filing"}
    assert all(not result.type_boosted for result in manual)


def test_eligible_model_boosts_only_matching_base_candidates(
    make_search_units,
) -> None:
    service = PolicySearchService(make_search_units())
    baseline = service.search("起付线", as_of=DATE)
    prediction = IntentPrediction(
        intent="filing",
        confidence=0.8,
        method="model",
        model_version="m1",
        tokens=[],
        evidence=[],
    )

    boosted = service.search(
        "起付线",
        intent_preference=prediction,
        as_of=DATE,
    )
    boosted_by_anchor = {result.anchor: result for result in boosted}
    baseline_by_anchor = {result.anchor: result for result in baseline}

    for anchor, result in boosted_by_anchor.items():
        assert result.base_score == baseline_by_anchor[anchor].base_score
        if result.policy_type.value == "filing":
            assert result.type_boosted
            assert result.score == pytest.approx(result.base_score * 1.15)
        else:
            assert not result.type_boosted
            assert result.score == result.base_score
        assert result.intent_method == "model"
        assert isinstance(result.intent_likely_changed_order, bool)
