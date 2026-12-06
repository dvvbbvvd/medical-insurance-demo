"""匿名测算历史：会话隔离存储与可审计的 SQLite 快照。"""

from __future__ import annotations

import json
import logging
from collections.abc import MutableMapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from pydantic import Field, TypeAdapter, field_validator

from medical_insurance.config import HISTORY_STORAGE_MODE
from medical_insurance.database import connect, initialize_database
from medical_insurance.models import (
    CalculationInput,
    DomainModel,
    HistoryResult,
    PolicyDocument,
    PolicyRule,
    ReimbursementRange,
)

LOGGER = logging.getLogger(__name__)
SESSION_HISTORY_KEY = "medical_insurance_history"
_HISTORY_RESULT_ADAPTER = TypeAdapter(HistoryResult)


class HistoryRecord(DomainModel):
    """一条独立于后续政策导入的匿名测算快照。"""

    record_id: int = Field(gt=0)
    created_at: datetime
    input_json: str = Field(min_length=2)
    result_json: str = Field(min_length=2)
    rule_snapshot_json: str = ""
    document_snapshot_json: str = ""
    evidence_summary_json: str = ""
    rule_id: str = ""
    policy_version: str = ""
    legacy_demo: bool = False
    data: CalculationInput
    result: HistoryResult
    rule_snapshot: PolicyRule | None = None
    document_snapshot: PolicyDocument | None = None

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class HistoryRepositoryProtocol(Protocol):
    def save(
        self,
        data: CalculationInput,
        result: HistoryResult,
        rule: PolicyRule | None = None,
        document: PolicyDocument | None = None,
        created_at: datetime | None = None,
    ) -> int: ...

    def list_records(self) -> list[HistoryRecord]: ...

    def delete(self, record_id: int) -> None: ...

    def clear(self) -> None: ...


def _utc_timestamp(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _evidence_summary(rule: PolicyRule, document: PolicyDocument) -> str:
    return json.dumps(
        {
            "rule_id": rule.id,
            "rule_version": rule.version,
            "document_id": document.id,
            "document_number": document.document_number,
            "source_url": document.source_url,
            "source_checked_at": (
                document.source_checked_at.isoformat()
                if document.source_checked_at
                else None
            ),
            "evidence": [
                evidence.model_dump(mode="json") for evidence in rule.evidence
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def _make_record(
    *,
    record_id: int,
    created_at: datetime,
    data: CalculationInput,
    result: HistoryResult,
    rule: PolicyRule | None = None,
    document: PolicyDocument | None = None,
    rule_id: str = "",
    policy_version: str = "",
    legacy_demo: bool = False,
) -> HistoryRecord:
    if rule is None and isinstance(result, ReimbursementRange):
        rule = result.candidate_results[0].rule
    input_json = data.model_dump_json()
    result_json = result.model_dump_json()
    rule_snapshot_json = rule.model_dump_json() if rule is not None else ""
    document_snapshot_json = (
        document.model_dump_json() if document is not None else ""
    )
    evidence_summary_json = (
        _evidence_summary(rule, document)
        if rule is not None and document is not None
        else ""
    )
    return HistoryRecord(
        record_id=record_id,
        created_at=created_at,
        input_json=input_json,
        result_json=result_json,
        rule_snapshot_json=rule_snapshot_json,
        document_snapshot_json=document_snapshot_json,
        evidence_summary_json=evidence_summary_json,
        rule_id=rule_id or (rule.id if rule is not None else ""),
        policy_version=policy_version or (
            document.version if document is not None else ""
        ),
        legacy_demo=legacy_demo,
        data=data,
        result=result,
        rule_snapshot=rule,
        document_snapshot=document,
    )


class SessionHistoryRepository:
    """只把历史保存在当前浏览器会话，避免公网访客串库。"""

    def __init__(self, session_namespace: MutableMapping[str, object]) -> None:
        self._session = session_namespace

    def _items(self) -> list[HistoryRecord]:
        value = self._session.setdefault(SESSION_HISTORY_KEY, [])
        if not isinstance(value, list):
            raise TypeError("会话历史数据格式无效")
        return value

    def save(
        self,
        data: CalculationInput,
        result: HistoryResult,
        rule: PolicyRule | None = None,
        document: PolicyDocument | None = None,
        created_at: datetime | None = None,
    ) -> int:
        items = self._items()
        record_id = max((item.record_id for item in items), default=0) + 1
        items.append(
            _make_record(
                record_id=record_id,
                created_at=_utc_timestamp(created_at),
                data=data,
                result=result,
                rule=rule,
                document=document,
            )
        )
        return record_id

    def list_records(self) -> list[HistoryRecord]:
        return sorted(
            self._items(),
            key=lambda item: (item.created_at, item.record_id),
            reverse=True,
        )

    def delete(self, record_id: int) -> None:
        items = self._items()
        items[:] = [item for item in items if item.record_id != record_id]

    def clear(self) -> None:
        self._items().clear()


class SQLiteHistoryRepository:
    """仅在本地模式下使用的匿名 SQLite 快照仓库。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        initialize_database(self.db_path)

    def save(
        self,
        data: CalculationInput,
        result: HistoryResult,
        rule: PolicyRule | str | None = None,
        document: PolicyDocument | str | None = None,
        created_at: datetime | None = None,
    ) -> int:
        """保存快照；字符串参数用于兼容迁移前的调用。"""

        timestamp = _utc_timestamp(created_at)
        rule_snapshot = rule if isinstance(rule, PolicyRule) else None
        document_snapshot = document if isinstance(document, PolicyDocument) else None
        record = _make_record(
            record_id=1,
            created_at=timestamp,
            data=data,
            result=result,
            rule=rule_snapshot,
            document=document_snapshot,
            rule_id=(
                rule
                if isinstance(rule, str)
                else rule.id
                if rule is not None
                else ""
            ),
            policy_version=document if isinstance(document, str) else "",
        )
        connection = connect(self.db_path)
        try:
            cursor = connection.execute(
                """
                INSERT INTO calculation_history (
                    created_at, input_json, result_json, rule_id, policy_version,
                    rule_snapshot_json, document_snapshot_json,
                    evidence_summary_json, legacy_demo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp.isoformat(),
                    record.input_json,
                    record.result_json,
                    record.rule_id,
                    record.policy_version,
                    record.rule_snapshot_json,
                    record.document_snapshot_json,
                    record.evidence_summary_json,
                    int(record.legacy_demo),
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            LOGGER.exception("匿名测算快照保存失败；数据库路径=%s", self.db_path)
            raise
        finally:
            connection.close()

        if cursor.lastrowid is None:
            raise RuntimeError("测算历史写入后未返回记录 ID")
        return int(cursor.lastrowid)

    def list_records(self) -> list[HistoryRecord]:
        connection = connect(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT record_id, created_at, input_json, result_json,
                       rule_id, policy_version, rule_snapshot_json,
                       document_snapshot_json, evidence_summary_json, legacy_demo
                FROM calculation_history
                ORDER BY created_at DESC, record_id DESC
                """
            ).fetchall()
        finally:
            connection.close()

        records: list[HistoryRecord] = []
        for row in rows:
            data = CalculationInput.model_validate_json(row["input_json"])
            result = _HISTORY_RESULT_ADAPTER.validate_json(row["result_json"])
            rule_snapshot = (
                PolicyRule.model_validate_json(row["rule_snapshot_json"])
                if row["rule_snapshot_json"]
                else None
            )
            document_snapshot = (
                PolicyDocument.model_validate_json(row["document_snapshot_json"])
                if row["document_snapshot_json"]
                else None
            )
            legacy_demo = bool(row["legacy_demo"]) or row["rule_id"].startswith(
                ("demo-", "DEMO-")
            ) or data.insured_region_code.startswith(("demo-", "DEMO-"))
            records.append(
                HistoryRecord(
                    record_id=row["record_id"],
                    created_at=datetime.fromisoformat(row["created_at"]),
                    input_json=row["input_json"],
                    result_json=row["result_json"],
                    rule_snapshot_json=row["rule_snapshot_json"],
                    document_snapshot_json=row["document_snapshot_json"],
                    evidence_summary_json=row["evidence_summary_json"],
                    rule_id=row["rule_id"],
                    policy_version=row["policy_version"],
                    legacy_demo=legacy_demo,
                    data=data,
                    result=result,
                    rule_snapshot=rule_snapshot,
                    document_snapshot=document_snapshot,
                )
            )
        return records

    def delete(self, record_id: int) -> None:
        connection = connect(self.db_path)
        try:
            connection.execute(
                "DELETE FROM calculation_history WHERE record_id = ?",
                (record_id,),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def clear(self) -> None:
        connection = connect(self.db_path)
        try:
            connection.execute("DELETE FROM calculation_history")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


HistoryRepository = SQLiteHistoryRepository


def create_history_repository(
    mode: str,
    db_path: Path,
    session_namespace: MutableMapping[str, object],
) -> HistoryRepositoryProtocol:
    normalized = (mode or "session").strip().lower()
    if normalized == "default":
        normalized = HISTORY_STORAGE_MODE.strip().lower()
    if normalized == "local":
        return SQLiteHistoryRepository(db_path)
    if normalized in {"session", "public"}:
        return SessionHistoryRepository(session_namespace)
    raise ValueError("MEDICAL_INSURANCE_HISTORY_MODE 只能是 session、public 或 local")
