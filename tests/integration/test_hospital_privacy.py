from __future__ import annotations

import logging
import sqlite3
from datetime import date
from pathlib import Path

import pytest

import medical_insurance.ui.runtime as runtime
from medical_insurance.history import HistoryRepository
from medical_insurance.recommendation import RecommendationRequest

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def hospital_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "privacy-runtime.db"
    runtime.bootstrap_policy_database(
        db_path,
        runtime.DEFAULT_POLICIES_DIR,
        runtime.DEFAULT_RULES_DIR,
    )
    monkeypatch.setattr(runtime, "DEFAULT_DB_PATH", db_path)

    application_runtime = runtime.get_runtime()
    assert application_runtime.hospital_recommender is not None
    return application_runtime


def test_condition_is_not_written_to_history_or_logs(
    hospital_runtime,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    condition = "最近胸闷心慌-unique-privacy-marker"
    caplog.set_level(logging.DEBUG)
    assert hospital_runtime.hospital_recommender is not None

    response = hospital_runtime.hospital_recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description=condition,
            as_of=date(2026, 12, 5),
        )
    )

    assert condition not in response.model_dump_json()
    assert condition not in caplog.text

    db_path = tmp_path / "history.db"
    HistoryRepository(db_path)
    connection = sqlite3.connect(db_path)
    try:
        rows = connection.execute(
            "SELECT input_json, result_json FROM calculation_history"
        ).fetchall()
    finally:
        connection.close()
    assert condition not in repr(rows)
