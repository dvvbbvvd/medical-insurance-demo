from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from medical_insurance.history import HistoryRepository
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository


def test_history_round_trip_and_clear(tmp_path, make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    repo = HistoryRepository(tmp_path / "demo.db")

    record_id = repo.save(data, result, rule.id, document.version)
    records = repo.list_records()

    assert records[0].record_id == record_id
    assert records[0].result.basic_payment_fen == result.basic_payment_fen
    repo.delete(record_id)
    assert repo.list_records() == []


def test_history_schema_has_no_question_or_identity_columns(tmp_path) -> None:
    import sqlite3

    db_path = tmp_path / "demo.db"
    HistoryRepository(db_path)
    with sqlite3.connect(db_path) as connection:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(calculation_history)")
        }
    assert not {"question", "name", "id_card", "phone"} & columns


def test_clear_keeps_policy_library_intact(tmp_path: Path, make_result_bundle) -> None:
    import sqlite3

    db_path = tmp_path / "demo.db"
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    policy_repo = PolicyRepository(db_path)
    policy_repo.import_package(package)
    history_repo = HistoryRepository(db_path)
    data, result, rule, document = make_result_bundle()
    history_repo.save(data, result, rule.id, document.version)

    with sqlite3.connect(db_path) as connection:
        before = connection.execute(
            "SELECT COUNT(*) FROM policy_documents"
        ).fetchone()[0]
    history_repo.clear()
    with sqlite3.connect(db_path) as connection:
        after = connection.execute(
            "SELECT COUNT(*) FROM policy_documents"
        ).fetchone()[0]

    assert before == after == len(package.documents)
    assert history_repo.list_records() == []


def test_created_at_is_normalized_to_utc(tmp_path, make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    repo = HistoryRepository(tmp_path / "demo.db")
    shanghai_time = datetime(
        2026,
        11,
        29,
        16,
        30,
        tzinfo=timezone(timedelta(hours=8)),
    )

    record_id = repo.save(
        data,
        result,
        rule.id,
        document.version,
        created_at=shanghai_time,
    )

    record = repo.list_records()[0]
    assert record.record_id == record_id
    assert record.created_at == datetime(2026, 11, 29, 8, 30, tzinfo=UTC)
    assert record.created_at.utcoffset() == timedelta(0)


def test_saved_snapshots_keep_inputs_and_trace_metadata(
    tmp_path, make_result_bundle
) -> None:
    data, result, rule, document = make_result_bundle()
    repo = HistoryRepository(tmp_path / "demo.db")

    repo.save(data, result, rule.id, "policy-version-7")

    record = repo.list_records()[0]
    assert record.data == data
    assert record.result == result
    assert record.rule_id == rule.id
    assert record.policy_version == "policy-version-7"
