from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from medical_insurance.calculator import (
    calculate_reimbursement_range,
    calculate_rough_reimbursement_range,
)
from medical_insurance.history import (
    HistoryRepository,
    SessionHistoryRepository,
    SQLiteHistoryRepository,
    create_history_repository,
)
from medical_insurance.models import (
    ReimbursementRange,
    RoughReimbursementEstimate,
)
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository


def _make_range_bundle(make_input, make_rule, make_document):
    data = make_input()
    high = make_rule(id="range-high", reimbursement_rate="0.90")
    low = make_rule(id="range-low", reimbursement_rate="0.60")
    result = calculate_reimbursement_range(
        data,
        [high, low],
        {"demo-filing": make_document()},
        missing_conditions=["缴费档次"],
    )
    return data, result, high, make_document()


def test_history_round_trip_and_clear(tmp_path, make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    repo = HistoryRepository(tmp_path / "demo.db")

    record_id = repo.save(data, result, rule.id, document.version)
    records = repo.list_records()

    assert records[0].record_id == record_id
    assert records[0].result.basic_payment_fen == result.basic_payment_fen
    repo.delete(record_id)
    assert repo.list_records() == []


def test_range_history_round_trip_keeps_candidates_and_amounts(
    tmp_path,
    make_input,
    make_rule,
    make_document,
) -> None:
    data, result, high, document = _make_range_bundle(
        make_input,
        make_rule,
        make_document,
    )
    repo = HistoryRepository(tmp_path / "demo.db")

    repo.save(data, result, high, document)

    record = repo.list_records()[0]
    assert isinstance(record.result, ReimbursementRange)
    assert [candidate.rule_id for candidate in record.result.candidate_results] == [
        "range-high",
        "range-low",
    ]
    assert record.result.fund_payment_min_fen == 21_000
    assert record.result.fund_payment_max_fen == 31_500
    assert record.result.personal_total_min_fen == 68_500
    assert record.result.personal_total_max_fen == 79_000
    assert record.rule_snapshot is not None
    assert record.rule_snapshot.id == "range-high"


def test_session_history_round_trip_keeps_range_result(
    make_input,
    make_rule,
    make_document,
) -> None:
    data, result, high, document = _make_range_bundle(
        make_input,
        make_rule,
        make_document,
    )
    namespace: dict[str, object] = {}
    repo = SessionHistoryRepository(namespace)

    repo.save(data, result, high, document)

    record = repo.list_records()[0]
    assert isinstance(record.result, ReimbursementRange)
    assert record.result.candidate_results[1].result.personal_total_fen == 79_000


def test_sqlite_history_round_trip_keeps_rough_result_without_rule(
    tmp_path,
    make_input,
) -> None:
    data = make_input(
        total_cost_fen=1_200_000,
        full_self_pay_fen=120_000,
        partial_first_self_pay_fen=60_000,
    )
    result = calculate_rough_reimbursement_range(data)
    repo = HistoryRepository(tmp_path / "demo.db")

    repo.save(data, result, rule=None, document=None)

    record = repo.list_records()[0]
    assert isinstance(record.result, RoughReimbursementEstimate)
    assert record.result.fund_payment_min_fen == 408_000
    assert record.result.fund_payment_max_fen == 714_000
    assert record.result.personal_total_min_fen == 486_000
    assert record.result.personal_total_max_fen == 792_000
    assert record.rule_id == ""
    assert record.rule_snapshot is None
    assert record.document_snapshot is None


def test_session_history_round_trip_keeps_rough_result_without_rule(
    make_input,
) -> None:
    data = make_input(
        total_cost_fen=1_200_000,
        full_self_pay_fen=120_000,
        partial_first_self_pay_fen=60_000,
    )
    result = calculate_rough_reimbursement_range(data)
    namespace: dict[str, object] = {}
    repo = SessionHistoryRepository(namespace)

    repo.save(data, result, rule=None, document=None)

    record = repo.list_records()[0]
    assert isinstance(record.result, RoughReimbursementEstimate)
    assert record.result.policy_scope_fen == 1_020_000
    assert record.rule_snapshot is None
    assert record.document_snapshot is None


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


def test_session_history_is_isolated_between_namespaces(
    make_input,
    make_result,
    make_rule,
    make_document,
) -> None:
    alice = {}
    bob = {}

    SessionHistoryRepository(alice).save(
        make_input(),
        make_result(),
        make_rule(),
        make_document(),
    )

    assert len(SessionHistoryRepository(alice).list_records()) == 1
    assert SessionHistoryRepository(bob).list_records() == []


def test_history_keeps_rule_and_document_snapshot(
    tmp_path,
    make_input,
    make_result,
    make_rule,
    make_document,
) -> None:
    from medical_insurance.history import SQLiteHistoryRepository

    repository = SQLiteHistoryRepository(tmp_path / "history.db")
    repository.save(
        make_input(),
        make_result(),
        make_rule(),
        make_document(),
    )

    record = repository.list_records()[0]
    assert record.rule_snapshot is not None
    assert record.rule_snapshot.id == make_rule().id
    assert record.document_snapshot is not None
    assert record.document_snapshot.id == make_document().id


def test_history_repository_defaults_to_isolated_session(tmp_path: Path) -> None:
    repository = create_history_repository(
        "default",
        db_path=tmp_path / "history.db",
        session_namespace={},
    )

    assert isinstance(repository, SessionHistoryRepository)


def test_history_repository_can_explicitly_use_local_sqlite(tmp_path: Path) -> None:
    repository = create_history_repository(
        "local",
        tmp_path / "history.db",
        {},
    )

    assert isinstance(repository, SQLiteHistoryRepository)


def test_legacy_history_migration_keeps_records_and_marks_demo(
    tmp_path: Path,
    make_input,
    make_result,
) -> None:
    import sqlite3

    db_path = tmp_path / "legacy.db"
    data = make_input()
    result = make_result()
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """
            CREATE TABLE calculation_history (
                record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                input_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                rule_id TEXT NOT NULL,
                policy_version TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO calculation_history (
                created_at, input_json, result_json, rule_id, policy_version
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "2026-11-30T10:00:00",
                data.model_dump_json(),
                result.model_dump_json(),
                "demo-long-term",
                "1.0.0",
            ),
        )

    records = SQLiteHistoryRepository(db_path).list_records()

    assert len(records) == 1
    assert records[0].data == data
    assert records[0].result == result
    assert records[0].legacy_demo is True
    assert records[0].rule_snapshot is None
    assert records[0].document_snapshot is None
