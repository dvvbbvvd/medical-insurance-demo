"""匿名测算历史的 SQLite 快照持久化。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from pydantic import Field, field_validator

from medical_insurance.database import connect, initialize_database
from medical_insurance.models import (
    CalculationInput,
    CalculationResult,
    DomainModel,
)

LOGGER = logging.getLogger(__name__)


class HistoryRecord(DomainModel):
    """从数据库重新构造的一条匿名测算快照。"""

    record_id: int = Field(gt=0)
    created_at: datetime
    data: CalculationInput
    result: CalculationResult
    rule_id: str = Field(min_length=1)
    policy_version: str = Field(min_length=1)

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def _utc_timestamp(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class HistoryRepository:
    """保存、读取和删除仅用于课程演示的测算快照。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        initialize_database(self.db_path)

    def save(
        self,
        data: CalculationInput,
        result: CalculationResult,
        rule_id: str,
        policy_version: str,
        created_at: datetime | None = None,
    ) -> int:
        timestamp = _utc_timestamp(created_at)
        connection = connect(self.db_path)
        try:
            cursor = connection.execute(
                """
                INSERT INTO calculation_history (
                    created_at, input_json, result_json, rule_id, policy_version
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    timestamp.isoformat(),
                    data.model_dump_json(),
                    result.model_dump_json(),
                    rule_id,
                    policy_version,
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            LOGGER.exception(
                "匿名测算快照保存失败；数据库路径=%s",
                self.db_path,
            )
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
                       rule_id, policy_version
                FROM calculation_history
                ORDER BY created_at DESC, record_id DESC
                """
            ).fetchall()
        finally:
            connection.close()

        return [
            HistoryRecord(
                record_id=row["record_id"],
                created_at=datetime.fromisoformat(row["created_at"]),
                data=CalculationInput.model_validate_json(row["input_json"]),
                result=CalculationResult.model_validate_json(row["result_json"]),
                rule_id=row["rule_id"],
                policy_version=row["policy_version"],
            )
            for row in rows
        ]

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
