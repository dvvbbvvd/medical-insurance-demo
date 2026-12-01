"""TF-IDF 逻辑回归意图模型的训练、选择、评估与发布。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sklearn.pipeline import Pipeline

from medical_insurance.intent_baseline import classify_keyword
from medical_insurance.intent_data import check_group_leakage
from medical_insurance.intent_labels import INTENT_LABEL_ORDER
from medical_insurance.models import IntentLabel, IntentSample, SplitName
from medical_insurance.text_processing import tokenize

MODEL_VERSION = "tfidf-logreg-v1"
CANDIDATE_C = (0.1, 1.0, 10.0)
DEFAULT_RANDOM_STATE = 42
_LABEL_VALUES = tuple(label.value for label in INTENT_LABEL_ORDER)
_LABEL_TO_INDEX = {label: index for index, label in enumerate(_LABEL_VALUES)}
_ERROR_CASE_COLUMNS = (
    "sample_id",
    "question",
    "expected",
    "predicted",
    "confidence",
)


@dataclass(frozen=True)
class SelectionResult:
    """验证集模型选择结果，不在选择阶段接触测试集。"""

    selected_c: float
    validation_metrics: dict[str, Any]
    pipeline: Pipeline


@dataclass(frozen=True)
class EvaluationResult:
    """一次数据划分上的固定标签顺序评估结果。"""

    accuracy: float
    macro_f1: float
    confusion_matrix: list[list[int]]
    classification_report: list[dict[str, Any]]
    error_cases: list[dict[str, Any]]


@dataclass(frozen=True)
class TrainingReport:
    """训练命令可打印、发布产物可审计的摘要。"""

    model_version: str
    selected_c: float
    data_sha256: str
    validation_metrics: dict[str, Any]
    test_metrics: dict[str, Any]
    keyword_baseline_metrics: dict[str, Any]
    model_path: Path
    artifact_dir: Path


def build_pipeline(
    C: float,
    random_state: int = DEFAULT_RANDOM_STATE,
) -> Pipeline:
    """构造冻结参数的中文 TF-IDF 逻辑回归管道。"""

    return Pipeline(
        steps=[
            (
                "tfidf",
                TfidfVectorizer(
                    tokenizer=tokenize,
                    token_pattern=None,
                    lowercase=False,
                    ngram_range=(1, 2),
                    min_df=1,
                    max_features=5000,
                    sublinear_tf=True,
                ),
            ),
            (
                "logreg",
                LogisticRegression(
                    C=C,
                    solver="lbfgs",
                    max_iter=1000,
                    class_weight="balanced",
                    random_state=random_state,
                ),
            ),
        ]
    )


def select_pipeline(
    train: list[IntentSample] | tuple[IntentSample, ...],
    validation: list[IntentSample] | tuple[IntentSample, ...],
    random_state: int = DEFAULT_RANDOM_STATE,
) -> SelectionResult:
    """仅根据验证集 macro-F1 选择正则强度，并列时取较小 C。"""

    _validate_samples(train, "训练集")
    _validate_samples(validation, "验证集")
    questions_train = [sample.question for sample in train]
    labels_train = [sample.intent_label.value for sample in train]
    questions_validation = [sample.question for sample in validation]
    labels_validation = [sample.intent_label.value for sample in validation]

    candidates: list[dict[str, Any]] = []
    fitted: dict[float, Pipeline] = {}
    for candidate in CANDIDATE_C:
        pipeline = build_pipeline(C=candidate, random_state=random_state)
        pipeline.fit(questions_train, labels_train)
        predicted = pipeline.predict(questions_validation)
        candidates.append(
            {
                "candidate": candidate,
                "accuracy": float(accuracy_score(labels_validation, predicted)),
                "macro_f1": float(
                    f1_score(
                        labels_validation,
                        predicted,
                        labels=list(_LABEL_VALUES),
                        average="macro",
                        zero_division=0,
                    )
                ),
            }
        )
        fitted[candidate] = pipeline

    selected = min(
        candidates,
        key=lambda row: (-float(row["macro_f1"]), float(row["candidate"])),
    )
    return SelectionResult(
        selected_c=float(selected["candidate"]),
        validation_metrics={
            "candidate": float(selected["candidate"]),
            "accuracy": float(selected["accuracy"]),
            "macro_f1": float(selected["macro_f1"]),
            "candidates": candidates,
        },
        pipeline=fitted[float(selected["candidate"])],
    )


def evaluate_pipeline(
    pipeline: Pipeline,
    samples: list[IntentSample] | tuple[IntentSample, ...],
) -> EvaluationResult:
    """按固定六类标签顺序评估一次模型预测。"""

    _validate_samples(samples, "评估集")
    questions = [sample.question for sample in samples]
    expected = [sample.intent_label.value for sample in samples]
    predicted = [str(value) for value in pipeline.predict(questions)]
    probabilities = pipeline.predict_proba(questions)
    confidence = [float(max(row)) for row in probabilities]

    matrix = confusion_matrix(
        expected,
        predicted,
        labels=list(_LABEL_VALUES),
    )
    precision, recall, f1, support = precision_recall_fscore_support(
        expected,
        predicted,
        labels=list(_LABEL_VALUES),
        zero_division=0,
    )
    macro_precision, macro_recall, macro_f1, _ = precision_recall_fscore_support(
        expected,
        predicted,
        labels=list(_LABEL_VALUES),
        average="macro",
        zero_division=0,
    )
    weighted_precision, weighted_recall, weighted_f1, _ = (
        precision_recall_fscore_support(
            expected,
            predicted,
            labels=list(_LABEL_VALUES),
            average="weighted",
            zero_division=0,
        )
    )
    report = [
        {
            "label": label,
            "precision": float(precision[index]),
            "recall": float(recall[index]),
            "f1_score": float(f1[index]),
            "support": int(support[index]),
        }
        for index, label in enumerate(_LABEL_VALUES)
    ]
    report.extend(
        [
            {
                "label": "macro_avg",
                "precision": float(macro_precision),
                "recall": float(macro_recall),
                "f1_score": float(macro_f1),
                "support": len(samples),
            },
            {
                "label": "weighted_avg",
                "precision": float(weighted_precision),
                "recall": float(weighted_recall),
                "f1_score": float(weighted_f1),
                "support": len(samples),
            },
        ]
    )
    errors = [
        {
            "sample_id": sample.sample_id,
            "question": sample.question,
            "expected": expected[index],
            "predicted": predicted[index],
            "confidence": confidence[index],
        }
        for index, sample in enumerate(samples)
        if expected[index] != predicted[index]
    ]
    return EvaluationResult(
        accuracy=float(accuracy_score(expected, predicted)),
        macro_f1=float(
            f1_score(
                expected,
                predicted,
                labels=list(_LABEL_VALUES),
                average="macro",
                zero_division=0,
            )
        ),
        confusion_matrix=matrix.tolist(),
        classification_report=report,
        error_cases=errors,
    )


def run_training(
    processed_path: Path,
    model_path: Path,
    artifact_dir: Path,
    random_state: int = DEFAULT_RANDOM_STATE,
) -> TrainingReport:
    """读取固定划分，选择模型，最终评估一次并写出全部训练产物。"""

    data_sha256 = hashlib.sha256(processed_path.read_bytes()).hexdigest()
    samples = _load_samples(processed_path)
    check_group_leakage(samples)
    splits = {
        split: [sample for sample in samples if sample.split == split]
        for split in SplitName
    }
    selection = select_pipeline(
        splits[SplitName.train],
        splits[SplitName.validation],
        random_state=random_state,
    )
    test_result = evaluate_pipeline(selection.pipeline, splits[SplitName.test])
    keyword_result = _evaluate_keyword_baseline(splits[SplitName.test])
    trained_at = datetime.now(UTC).isoformat()
    dependency_versions = {
        "scikit-learn": sklearn.__version__,
        "joblib": version("joblib"),
        "pandas": pd.__version__,
    }

    artifact_dir.mkdir(parents=True, exist_ok=True)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(test_result.classification_report).to_csv(
        artifact_dir / "classification_report.csv",
        index=False,
        encoding="utf-8-sig",
        lineterminator="\n",
    )
    pd.DataFrame(test_result.confusion_matrix).to_csv(
        artifact_dir / "confusion_matrix.csv",
        index=False,
        header=False,
        encoding="utf-8-sig",
        lineterminator="\n",
    )
    pd.DataFrame(test_result.error_cases, columns=_ERROR_CASE_COLUMNS).to_csv(
        artifact_dir / "error_cases.csv",
        index=False,
        encoding="utf-8-sig",
        lineterminator="\n",
    )
    test_metrics = {
        "accuracy": test_result.accuracy,
        "macro_f1": test_result.macro_f1,
        "sample_count": len(splits[SplitName.test]),
    }
    metrics = {
        "format_version": 1,
        "model_version": MODEL_VERSION,
        "trained_at": trained_at,
        "random_state": random_state,
        "data_sha256": data_sha256,
        "dependency_versions": dependency_versions,
        "label_order": list(_LABEL_VALUES),
        "split_counts": {
            split.value: len(split_samples)
            for split, split_samples in splits.items()
        },
        "keyword_baseline": keyword_result,
        "validation": selection.validation_metrics,
        "test": test_metrics,
    }
    (artifact_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    joblib.dump(
        {
            "format_version": 1,
            "model_version": MODEL_VERSION,
            "trained_at": trained_at,
            "random_state": random_state,
            "label_order": list(_LABEL_VALUES),
            "data_sha256": data_sha256,
            "dependency_versions": dependency_versions,
            "validation_metrics": selection.validation_metrics,
            "pipeline": selection.pipeline,
        },
        model_path,
    )
    return TrainingReport(
        model_version=MODEL_VERSION,
        selected_c=selection.selected_c,
        data_sha256=data_sha256,
        validation_metrics=selection.validation_metrics,
        test_metrics=test_metrics,
        keyword_baseline_metrics=keyword_result,
        model_path=model_path,
        artifact_dir=artifact_dir,
    )


def _load_samples(processed_path: Path) -> list[IntentSample]:
    required_columns = {
        "sample_id",
        "question",
        "normalized_question",
        "template_key",
        "intent_label",
        "label_note",
        "source",
        "annotator",
        "reviewed",
        "split",
    }
    data = pd.read_csv(
        processed_path,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    missing = required_columns.difference(data.columns)
    if missing:
        raise ValueError(f"处理后 CSV 缺少字段：{', '.join(sorted(missing))}")
    samples = [IntentSample.model_validate(row) for row in data.to_dict("records")]
    name_splits: dict[SplitName, list[IntentSample]] = {
        split: [] for split in SplitName
    }
    for sample in samples:
        if sample.split is None:
            raise ValueError(f"样本 {sample.sample_id} 缺少 split")
        name_splits[sample.split].append(sample)
    for split, split_samples in name_splits.items():
        _validate_samples(split_samples, split.value)
    return samples


def _validate_samples(
    samples: list[IntentSample] | tuple[IntentSample, ...],
    name: str,
) -> None:
    if not samples:
        raise ValueError(f"{name}不能为空")
    present = {sample.intent_label for sample in samples}
    missing = set(IntentLabel).difference(present)
    if missing:
        values = "、".join(label.value for label in sorted(missing))
        raise ValueError(f"{name}缺少类别：{values}")


def _evaluate_keyword_baseline(samples: list[IntentSample]) -> dict[str, Any]:
    expected = [sample.intent_label.value for sample in samples]
    predicted = [classify_keyword(sample.question).intent.value for sample in samples]
    return {
        "method": "keyword",
        "sample_count": len(samples),
        "accuracy": float(accuracy_score(expected, predicted)),
        "macro_f1": float(
            f1_score(
                expected,
                predicted,
                labels=list(_LABEL_VALUES),
                average="macro",
                zero_division=0,
            )
        ),
    }
