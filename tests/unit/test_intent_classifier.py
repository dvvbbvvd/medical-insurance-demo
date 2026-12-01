import logging
from pathlib import Path

import joblib
import pytest

from medical_insurance.intent_classifier import IntentClassifierService
from medical_insurance.models import IntentPrediction

MODEL_PATH = Path("models/intent_classifier.joblib")


def test_manual_intent_overrides_broken_model(tmp_path: Path) -> None:
    service = IntentClassifierService(tmp_path / "missing.joblib")
    prediction = service.classify("异地就医怎么办", manual_intent="benefits")

    assert prediction.intent.value == "benefits"
    assert prediction.method == "manual"
    assert prediction.confidence == 1.0


def test_missing_and_corrupt_models_fall_back_without_raising(
    tmp_path: Path,
) -> None:
    corrupt = tmp_path / "broken.joblib"
    corrupt.write_bytes(b"not-a-model")

    missing_prediction = IntentClassifierService(
        tmp_path / "missing.joblib"
    ).classify("异地住院起付线是多少")
    corrupt_prediction = IntentClassifierService(corrupt).classify(
        "异地住院起付线是多少"
    )

    for prediction in (missing_prediction, corrupt_prediction):
        assert prediction.intent.value == "benefits"
        assert prediction.method in {"keyword", "fallback"}
        assert prediction.model_version == "keyword-baseline-v1"


def test_incomplete_model_bundle_is_rejected(tmp_path: Path) -> None:
    model_path = tmp_path / "wrong-format.joblib"
    joblib.dump(
        {
            "format_version": 2,
            "label_order": [
                "filing",
                "benefits",
                "settlement",
                "directory",
                "emergency",
                "other",
            ],
        },
        model_path,
    )

    prediction = IntentClassifierService(model_path).classify("可以急诊抢救吗")

    assert prediction.intent.value == "emergency"
    assert prediction.method == "keyword"


def test_model_prediction_exposes_probabilities_and_ranked_evidence() -> None:
    prediction = IntentClassifierService(MODEL_PATH).classify(
        "异地住院起付线和支付比例是多少"
    )

    assert prediction.intent.value == "benefits"
    assert prediction.method == "model"
    assert prediction.model_version == "tfidf-logreg-v1"
    assert set(prediction.probabilities) == {
        "filing",
        "benefits",
        "settlement",
        "directory",
        "emergency",
        "other",
    }
    assert sum(prediction.probabilities.values()) == pytest.approx(1.0)
    assert 0 < len(prediction.evidence) <= 5
    assert prediction.tokens


def test_empty_question_uses_baseline_without_loading_model(tmp_path: Path) -> None:
    prediction = IntentClassifierService(tmp_path / "missing.joblib").classify("  ")

    assert prediction.intent.value == "other"
    assert prediction.method == "keyword"
    assert prediction.confidence == 0.0


def test_model_error_log_contains_only_exception_type(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    corrupt = tmp_path / "broken.joblib"
    corrupt.write_bytes(b"not-a-model")
    question = "这段问题正文绝不能进入失败日志"
    caplog.set_level(logging.WARNING, logger="medical_insurance.intent_classifier")

    IntentClassifierService(corrupt).classify(question)

    assert question not in caplog.text
    assert any(record.exc_info is None for record in caplog.records)
    assert "UnpicklingError" in caplog.text or "Error" in caplog.text


def test_baseline_failure_returns_safe_other_prediction(tmp_path: Path) -> None:
    def broken_baseline(_question: str) -> IntentPrediction:
        raise RuntimeError("baseline unavailable")

    prediction = IntentClassifierService(
        tmp_path / "missing.joblib",
        baseline=broken_baseline,
    ).classify("异地就医")

    assert prediction.intent.value == "other"
    assert prediction.method == "fallback"
    assert prediction.confidence == 0.0
