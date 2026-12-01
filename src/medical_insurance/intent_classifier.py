"""带故障回退与可解释证据的意图分类服务。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
from sklearn.pipeline import Pipeline

from medical_insurance.intent_baseline import classify_keyword
from medical_insurance.intent_labels import INTENT_LABEL_ORDER
from medical_insurance.models import IntentLabel, IntentPrediction, PolicyType
from medical_insurance.text_processing import tokenize

logger = logging.getLogger(__name__)

_EXPECTED_LABEL_ORDER = tuple(label.value for label in INTENT_LABEL_ORDER)
_REQUIRED_BUNDLE_KEYS = {
    "format_version",
    "model_version",
    "trained_at",
    "random_state",
    "label_order",
    "data_sha256",
    "dependency_versions",
    "validation_metrics",
    "pipeline",
}


class IntentClassifierService:
    """优先使用已发布模型，并保证任何模型故障都不会阻断分类入口。"""

    def __init__(
        self,
        model_path: Path,
        baseline: Callable[[str], IntentPrediction] = classify_keyword,
    ) -> None:
        self.model_path = Path(model_path)
        self.baseline = baseline
        self._bundle: dict[str, Any] | None = None

    def classify(
        self,
        question: str,
        manual_intent: PolicyType | None = None,
    ) -> IntentPrediction:
        """手动类别优先，否则执行模型预测，异常时回退关键词基线。"""

        if manual_intent is not None:
            label = IntentLabel(str(manual_intent))
            return IntentPrediction(
                intent=label,
                confidence=1.0,
                method="manual",
                model_version="manual-v1",
                evidence=[],
                tokens=tokenize(question),
                probabilities={label.value: 1.0},
            )

        if not question.strip():
            return self._classify_with_baseline(question)

        try:
            bundle = self._load_bundle()
            return self._predict(bundle, question)
        except Exception as exc:
            self._log_failure("模型不可用，已回退关键词基线", exc)
            return self._classify_with_baseline(question)

    def _load_bundle(self) -> dict[str, Any]:
        if self._bundle is None:
            loaded = joblib.load(self.model_path)
            bundle = _validate_bundle(loaded)
            self._bundle = bundle
        return self._bundle

    def _predict(
        self,
        bundle: dict[str, Any],
        question: str,
    ) -> IntentPrediction:
        pipeline = bundle["pipeline"]
        predicted = pipeline.predict([question])
        if len(predicted) != 1:
            raise ValueError("模型预测数量异常")
        predicted_label = str(predicted[0])
        if predicted_label not in _EXPECTED_LABEL_ORDER:
            raise ValueError("模型返回未知意图标签")

        raw_probabilities = pipeline.predict_proba([question])[0]
        classes = pipeline.named_steps["logreg"].classes_
        probability_by_label = {
            str(label): float(probability)
            for label, probability in zip(classes, raw_probabilities, strict=True)
        }
        if set(probability_by_label) != set(_EXPECTED_LABEL_ORDER):
            raise ValueError("模型概率类别不完整")
        probabilities = {
            label: probability_by_label[label] for label in _EXPECTED_LABEL_ORDER
        }

        return IntentPrediction(
            intent=IntentLabel(predicted_label),
            confidence=probabilities[predicted_label],
            method="model",
            model_version=str(bundle["model_version"]),
            evidence=_positive_evidence(pipeline, question, predicted_label),
            tokens=tokenize(question),
            probabilities=probabilities,
        )

    def _classify_with_baseline(self, question: str) -> IntentPrediction:
        try:
            prediction = self.baseline(question)
            if not isinstance(prediction, IntentPrediction):
                raise TypeError("关键词基线返回类型异常")
            return prediction
        except Exception as exc:
            self._log_failure("关键词基线不可用，已使用安全兜底", exc)
            return IntentPrediction(
                intent=IntentLabel.other,
                confidence=0.0,
                method="fallback",
                model_version="safe-fallback-v1",
                evidence=[],
                tokens=tokenize(question),
                probabilities={},
            )

    @staticmethod
    def _log_failure(message: str, exc: Exception) -> None:
        logger.warning("%s：%s", message, type(exc).__name__)


def _validate_bundle(loaded: object) -> dict[str, Any]:
    if not isinstance(loaded, dict):
        raise ValueError("模型包不是字典")
    missing = _REQUIRED_BUNDLE_KEYS.difference(loaded)
    if missing:
        raise ValueError("模型包字段不完整")
    if loaded["format_version"] != 1:
        raise ValueError("模型包格式版本不受支持")
    if tuple(loaded["label_order"]) != _EXPECTED_LABEL_ORDER:
        raise ValueError("模型包标签顺序不匹配")
    pipeline = loaded["pipeline"]
    if not isinstance(pipeline, Pipeline):
        raise ValueError("模型包缺少有效 Pipeline")
    if not {"tfidf", "logreg"} <= set(pipeline.named_steps):
        raise ValueError("Pipeline 步骤不完整")
    if not hasattr(pipeline, "predict_proba"):
        raise ValueError("Pipeline 不支持概率预测")
    if not str(loaded["model_version"]):
        raise ValueError("模型版本为空")
    return loaded


def _positive_evidence(
    pipeline: Pipeline,
    question: str,
    predicted_label: str,
) -> list[str]:
    vectorizer = pipeline.named_steps["tfidf"]
    classifier = pipeline.named_steps["logreg"]
    matrix = vectorizer.transform([question]).getrow(0)
    class_index = next(
        index
        for index, label in enumerate(classifier.classes_)
        if str(label) == predicted_label
    )
    coefficients = classifier.coef_[class_index]
    feature_names = vectorizer.get_feature_names_out()
    contributions = [
        (float(matrix.data[position]) * float(coefficients[feature_index]), str(name))
        for position, feature_index in enumerate(matrix.indices)
        for name in [feature_names[feature_index]]
        if matrix.data[position] > 0 and coefficients[feature_index] > 0
    ]
    contributions.sort(key=lambda item: (-item[0], item[1]))
    return [name for _score, name in contributions[:5]]
