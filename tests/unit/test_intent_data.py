from pathlib import Path

import pandas as pd
import pytest

from medical_insurance.intent_data import (
    check_group_leakage,
    prepare_intent_dataset,
)


def test_template_group_never_crosses_splits(tmp_path: Path) -> None:
    raw = Path("tests/fixtures/intents/raw.csv")
    output = tmp_path / "processed.csv"
    summary = prepare_intent_dataset(raw, output, tmp_path / "summary.json")
    data = pd.read_csv(output)
    for column in ("template_key", "normalized_question"):
        for _, group in data.dropna(subset=[column]).groupby(column):
            assert group["split"].nunique() == 1
    assert set(data["intent_label"]) == {
        "filing",
        "benefits",
        "settlement",
        "directory",
        "emergency",
        "other",
    }
    assert summary.split_counts["train"] > summary.split_counts["test"]


def test_class_below_twenty_is_rejected(underfilled_csv: Path) -> None:
    with pytest.raises(ValueError, match="至少 20"):
        prepare_intent_dataset(underfilled_csv, underfilled_csv, underfilled_csv)


def test_fixed_seed_produces_identical_processed_data(tmp_path: Path) -> None:
    raw = Path("tests/fixtures/intents/raw.csv")
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"

    prepare_intent_dataset(raw, first, tmp_path / "first.json")
    prepare_intent_dataset(raw, second, tmp_path / "second.json")

    assert first.read_bytes() == second.read_bytes()


def test_group_leakage_is_reported(tmp_path: Path) -> None:
    raw = Path("tests/fixtures/intents/raw.csv")
    output = tmp_path / "processed.csv"
    prepare_intent_dataset(raw, output, tmp_path / "summary.json")
    data = pd.read_csv(output, dtype=str)
    first_group = data.loc[data["template_key"].notna(), "template_key"].iloc[0]
    group_rows = data.index[data["template_key"] == first_group]
    assert len(group_rows) > 1
    data.loc[group_rows[0], "split"] = (
        "validation" if data.loc[group_rows[0], "split"] == "test" else "test"
    )

    from medical_insurance.models import IntentSample

    samples = [
        IntentSample.model_validate(row)
        for row in data.where(pd.notna(data), None).to_dict(orient="records")
    ]
    with pytest.raises(ValueError, match="template:"):
        check_group_leakage(samples)
