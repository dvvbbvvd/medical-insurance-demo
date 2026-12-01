import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.pipeline import Pipeline

from medical_insurance.model_training import (
    build_pipeline,
    evaluate_pipeline,
    run_training,
    select_pipeline,
)
from medical_insurance.text_processing import normalize_text


def test_pipeline_parameters_are_frozen() -> None:
    pipeline = build_pipeline(C=1.0)

    assert isinstance(pipeline, Pipeline)
    assert pipeline.named_steps["tfidf"].get_params()["ngram_range"] == (1, 2)
    assert pipeline.named_steps["tfidf"].get_params()["max_features"] == 5000
    assert pipeline.named_steps["logreg"].get_params()["random_state"] == 42


def test_selection_keeps_test_data_out_of_interface(valid_intent_splits) -> None:
    train, validation, _test = valid_intent_splits
    result = select_pipeline(train, validation)

    assert result.selected_c in {0.1, 1.0, 10.0}
    assert set(result.validation_metrics) >= {
        "candidate",
        "accuracy",
        "macro_f1",
    }


def test_test_only_token_never_enters_tfidf_vocabulary(valid_intent_splits) -> None:
    train, validation, _test = valid_intent_splits
    result = select_pipeline(train, validation)
    vocabulary = result.pipeline.named_steps["tfidf"].vocabulary_

    assert "zzzztestonlytoken" not in vocabulary


def test_fixed_seed_reproduces_validation_and_predictions(
    valid_intent_splits,
) -> None:
    train, validation, _test = valid_intent_splits

    first = select_pipeline(train, validation)
    second = select_pipeline(train, validation)

    assert first.validation_metrics == second.validation_metrics
    assert first.pipeline.predict([sample.question for sample in validation]).tolist() == (
        second.pipeline.predict([sample.question for sample in validation]).tolist()
    )


def test_evaluation_exposes_confusion_and_error_cases(valid_intent_splits) -> None:
    train, validation, test = valid_intent_splits
    selected = select_pipeline(train, validation)

    result = evaluate_pipeline(selected.pipeline, test)

    assert 0.0 <= result.accuracy <= 1.0
    assert 0.0 <= result.macro_f1 <= 1.0
    assert len(result.confusion_matrix) == 6
    assert all(len(row) == 6 for row in result.confusion_matrix)


def test_training_writes_reproducible_artifacts(
    tmp_path: Path,
    valid_intent_splits,
) -> None:
    train, validation, test = valid_intent_splits
    processed_path = tmp_path / "questions.csv"
    pd.DataFrame(
        [
            {
                "sample_id": sample.sample_id,
                "question": sample.question,
                "normalized_question": normalize_text(sample.question),
                "template_key": sample.template_key,
                "intent_label": sample.intent_label.value,
                "label_note": sample.label_note,
                "source": sample.source,
                "annotator": sample.annotator,
                "reviewed": sample.reviewed,
                "split": sample.split.value,
            }
            for sample in [*train, *validation, *test]
        ]
    ).to_csv(processed_path, index=False, encoding="utf-8-sig")
    model_path = tmp_path / "intent_classifier.joblib"
    artifact_dir = tmp_path / "artifacts"

    report = run_training(processed_path, model_path, artifact_dir)

    metrics = json.loads((artifact_dir / "metrics.json").read_text(encoding="utf-8"))
    confusion = pd.read_csv(artifact_dir / "confusion_matrix.csv", header=None)
    classifier_report = pd.read_csv(artifact_dir / "classification_report.csv")
    error_cases = pd.read_csv(artifact_dir / "error_cases.csv")
    bundle = joblib.load(model_path)

    assert report.test_metrics["accuracy"] == metrics["test"]["accuracy"]
    assert {"keyword_baseline", "validation", "test"} <= set(metrics)
    assert confusion.shape == (6, 6)
    assert not classifier_report.empty
    assert {"sample_id", "question", "expected", "predicted"} <= set(
        error_cases.columns
    )
    assert {
        "format_version",
        "model_version",
        "trained_at",
        "random_state",
        "label_order",
        "data_sha256",
        "dependency_versions",
        "validation_metrics",
        "pipeline",
    } <= set(bundle)
