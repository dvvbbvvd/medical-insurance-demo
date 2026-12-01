"""意图数据清洗、近重复分组和固定比例划分。"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field
from sklearn.model_selection import StratifiedGroupKFold

from medical_insurance.intent_labels import INTENT_LABEL_ORDER
from medical_insurance.models import IntentLabel, IntentSample, SplitName
from medical_insurance.text_processing import normalize_text

REQUIRED_COLUMNS = {
    "sample_id",
    "question",
    "template_key",
    "intent_label",
    "label_note",
    "source",
    "annotator",
    "reviewed",
}
OUTPUT_COLUMNS = [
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
]
MIN_SAMPLES_PER_CLASS = 20
MIN_REVIEWED_RATIO = 0.20
FOLD_SPLITS = {
    0: SplitName.train,
    1: SplitName.train,
    2: SplitName.train,
    3: SplitName.validation,
    4: SplitName.test,
}


class DatasetSummary(BaseModel):
    """一份可复现意图数据集的质量摘要。"""

    model_config = ConfigDict(extra="forbid")

    sample_count: int = Field(ge=0)
    split_counts: dict[str, int]
    label_counts: dict[str, int]
    reviewed_count: int = Field(ge=0)
    reviewed_ratio: float = Field(ge=0.0, le=1.0)
    output_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def prepare_intent_dataset(
    raw_path: Path,
    processed_path: Path,
    report_path: Path,
    random_state: int = 42,
) -> DatasetSummary:
    """清洗原始问题，按近重复组固定划分并写出处理后 CSV。"""

    raw = pd.read_csv(raw_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing_columns = REQUIRED_COLUMNS.difference(raw.columns)
    if missing_columns:
        raise ValueError(f"原始 CSV 缺少字段：{', '.join(sorted(missing_columns))}")

    data = raw.copy()
    data.insert(0, "row_number", range(2, len(data) + 2))
    data["question"] = data["question"].str.strip()
    data["template_key"] = data["template_key"].str.strip()
    data["intent_label"] = data["intent_label"].str.strip()
    data["normalized_question"] = data["question"].map(normalize_text)
    data["reviewed"] = data["reviewed"].map(_parse_bool)

    _validate_raw_rows(data)
    _validate_group_keys_and_duplicates(data)
    _validate_label_counts(data)
    _validate_review_ratio(data)

    data["group_key"] = [
        f"template:{template_key}"
        if template_key
        else f"question:{normalized_question}"
        for template_key, normalized_question in zip(
            data["template_key"], data["normalized_question"], strict=True
        )
    ]
    data["split"] = _assign_splits(data, random_state=random_state)
    samples = _dataframe_to_samples(data)
    validate_final_dataset(samples)

    processed = data[OUTPUT_COLUMNS].copy()
    processed_path.parent.mkdir(parents=True, exist_ok=True)
    processed.to_csv(
        processed_path,
        index=False,
        encoding="utf-8-sig",
        lineterminator="\n",
    )

    split_counts = Counter(sample.split.value for sample in samples if sample.split)
    label_counts = Counter(sample.intent_label.value for sample in samples)
    reviewed_count = sum(sample.reviewed for sample in samples)
    summary = DatasetSummary(
        sample_count=len(samples),
        split_counts={
            split.value: split_counts[split.value]
            for split in (SplitName.train, SplitName.validation, SplitName.test)
        },
        label_counts={
            label.value: label_counts[label.value] for label in INTENT_LABEL_ORDER
        },
        reviewed_count=reviewed_count,
        reviewed_ratio=reviewed_count / len(samples),
        output_sha256=hashlib.sha256(processed_path.read_bytes()).hexdigest(),
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(summary.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def validate_final_dataset(samples: Sequence[IntentSample]) -> None:
    """检查最终数据集是否满足训练前置条件。"""

    if not samples:
        raise ValueError("意图数据集不能为空")
    if any(sample.split is None for sample in samples):
        raise ValueError("最终数据集必须为每条样本写入 split")

    label_counts = Counter(sample.intent_label for sample in samples)
    undersized = [
        label.value
        for label in INTENT_LABEL_ORDER
        if label_counts[label] < MIN_SAMPLES_PER_CLASS
    ]
    if undersized:
        raise ValueError(
            f"类别 {', '.join(undersized)} 的样本数至少 20 条，"
            f"当前分别为 {[label_counts[label] for label in undersized]}"
        )

    reviewed_ratio = sum(sample.reviewed for sample in samples) / len(samples)
    if reviewed_ratio < MIN_REVIEWED_RATIO:
        raise ValueError("已复核样本比例低于 20%")

    check_group_leakage(samples)
    split_labels: dict[SplitName, set[IntentLabel]] = {
        split: set() for split in SplitName
    }
    split_counts: Counter[SplitName] = Counter()
    for sample in samples:
        split_labels[sample.split].add(sample.intent_label)
        split_counts[sample.split] += 1
    for split, labels in split_labels.items():
        missing = set(IntentLabel) - labels
        if missing:
            names = "、".join(label.value for label in sorted(missing))
            raise ValueError(f"划分 {split.value} 缺少类别：{names}")

    total = len(samples)
    if not 0.45 <= split_counts[SplitName.train] / total <= 0.75:
        raise ValueError("训练集比例不在约 60% 的可接受范围内")
    for split in (SplitName.validation, SplitName.test):
        if not 0.10 <= split_counts[split] / total <= 0.30:
            raise ValueError(f"{split.value} 比例不在约 20% 的可接受范围内")


def check_group_leakage(samples: Sequence[IntentSample]) -> None:
    """拒绝同模板或同规范化问题跨数据划分。"""

    grouped_splits: dict[str, set[str]] = {}
    question_splits: dict[str, set[str]] = {}
    for sample in samples:
        if sample.split is None:
            continue
        group_key = (
            f"template:{sample.template_key}"
            if sample.template_key
            else f"question:{sample.normalized_question}"
        )
        grouped_splits.setdefault(group_key, set()).add(sample.split.value)
        question_splits.setdefault(sample.normalized_question, set()).add(
            sample.split.value
        )

    for group_key, splits in grouped_splits.items():
        if len(splits) > 1:
            raise ValueError(f"近重复组 {group_key} 跨越了多个数据划分：{sorted(splits)}")
    for question, splits in question_splits.items():
        if len(splits) > 1:
            raise ValueError(f"规范化问题 question:{question} 跨越了多个数据划分")


def _parse_bool(value: object) -> bool:
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n", ""}:
        return False
    raise ValueError(f"reviewed 字段无法解析为布尔值：{value}")


def _validate_raw_rows(data: pd.DataFrame) -> None:
    empty_rows = data.index[data["question"] == ""].tolist()
    if empty_rows:
        rows = ", ".join(str(data.loc[index, "row_number"]) for index in empty_rows)
        raise ValueError(f"问题不能为空，CSV 行号：{rows}")

    valid_labels = {label.value for label in IntentLabel}
    unknown_rows = data.index[
        ~data["intent_label"].isin(valid_labels)
    ].tolist()
    if unknown_rows:
        details = ", ".join(
            f"第 {data.loc[index, 'row_number']} 行={data.loc[index, 'intent_label']}"
            for index in unknown_rows
        )
        raise ValueError(f"发现未知意图标签：{details}")

    duplicated_ids = data.index[data["sample_id"].duplicated(keep=False)].tolist()
    if duplicated_ids:
        ids = sorted(set(data.loc[duplicated_ids, "sample_id"]))
        raise ValueError(f"sample_id 必须唯一，重复值：{', '.join(ids)}")


def _validate_group_keys_and_duplicates(data: pd.DataFrame) -> None:
    duplicate_questions = data.groupby("normalized_question", sort=False)
    for question, rows in duplicate_questions:
        if rows["intent_label"].nunique() > 1:
            row_numbers = ", ".join(str(value) for value in rows["row_number"])
            raise ValueError(f"相同问题存在冲突标签，CSV 行号：{row_numbers}")
        template_keys = set(rows["template_key"])
        effective_keys = {
            f"template:{key}" if key else f"question:{question}" for key in template_keys
        }
        if len(effective_keys) > 1:
            row_numbers = ", ".join(str(value) for value in rows["row_number"])
            raise ValueError(f"相同问题被放入不同近重复组，CSV 行号：{row_numbers}")


def _validate_label_counts(data: pd.DataFrame) -> None:
    counts = data["intent_label"].value_counts()
    undersized = [
        label.value
        for label in INTENT_LABEL_ORDER
        if int(counts.get(label.value, 0)) < MIN_SAMPLES_PER_CLASS
    ]
    if undersized:
        raise ValueError(
            f"类别 {', '.join(undersized)} 至少 20 条，"
            f"当前分别为 {[int(counts.get(label, 0)) for label in undersized]}"
        )


def _validate_review_ratio(data: pd.DataFrame) -> None:
    ratio = float(data["reviewed"].mean())
    if ratio < MIN_REVIEWED_RATIO:
        raise ValueError(f"已复核样本比例低于 20%，当前为 {ratio:.1%}")


def _assign_splits(data: pd.DataFrame, *, random_state: int) -> list[str]:
    splitter = StratifiedGroupKFold(
        n_splits=5,
        shuffle=True,
        random_state=random_state,
    )
    fold_by_group: dict[str, int] = {}
    for fold, (_, holdout_indices) in enumerate(
        splitter.split(
        data,
        y=data["intent_label"],
        groups=data["group_key"],
        )
    ):
        for index in holdout_indices:
            fold_by_group[data.iloc[index]["group_key"]] = fold

    missing_groups = set(data["group_key"]).difference(fold_by_group)
    if missing_groups:
        raise ValueError(f"近重复组未被划分：{sorted(missing_groups)}")
    return [FOLD_SPLITS[fold_by_group[group]].value for group in data["group_key"]]


def _dataframe_to_samples(data: pd.DataFrame) -> list[IntentSample]:
    rows = data[
        [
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
        ]
    ].to_dict(orient="records")
    return [IntentSample.model_validate(row) for row in rows]
