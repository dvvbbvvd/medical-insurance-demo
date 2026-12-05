"""SQLite 连接与数据库结构。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from medical_insurance.config import DEFAULT_DB_PATH

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS policy_package (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    data_updated_at TEXT NOT NULL,
    data_checked_at TEXT,
    source_kind TEXT NOT NULL,
    regions_json TEXT NOT NULL,
    description TEXT NOT NULL,
    manifest_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS regions (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    level TEXT NOT NULL,
    parent_code TEXT REFERENCES regions(code),
    aliases_json TEXT NOT NULL,
    region_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_package_regions (
    package_id INTEGER NOT NULL
        REFERENCES policy_package(id) ON DELETE CASCADE,
    region_code TEXT NOT NULL
        REFERENCES regions(code) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (package_id, region_code)
);

CREATE TABLE IF NOT EXISTS policy_documents (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    region_code TEXT NOT NULL,
    policy_type TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    document_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS policy_sections (
    document_id TEXT NOT NULL REFERENCES policy_documents(id) ON DELETE CASCADE,
    anchor TEXT NOT NULL,
    position INTEGER NOT NULL,
    heading TEXT NOT NULL,
    text TEXT NOT NULL,
    region_code TEXT NOT NULL,
    region_role TEXT NOT NULL,
    policy_type TEXT NOT NULL,
    published_at TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    search_unit_json TEXT NOT NULL,
    PRIMARY KEY (document_id, anchor)
);

CREATE TABLE IF NOT EXISTS policy_rules (
    id TEXT PRIMARY KEY,
    source_document_id TEXT NOT NULL REFERENCES policy_documents(id),
    source_anchor TEXT NOT NULL,
    insured_region_code TEXT NOT NULL,
    treatment_region_code TEXT NOT NULL,
    insurance_type TEXT NOT NULL,
    person_category TEXT NOT NULL,
    filing_type TEXT NOT NULL,
    hospital_level TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    version TEXT NOT NULL,
    rule_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sections_region_type
ON policy_sections(region_code, policy_type);

CREATE INDEX IF NOT EXISTS idx_rules_match_conditions
ON policy_rules(
    insured_region_code,
    treatment_region_code,
    insurance_type,
    person_category,
    filing_type,
    hospital_level,
    effective_from,
    effective_to
);

CREATE TABLE IF NOT EXISTS policy_rule_gaps (
    region_code TEXT NOT NULL REFERENCES regions(code) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    missing_fields_json TEXT NOT NULL,
    missing_conditions_json TEXT NOT NULL,
    gap_json TEXT NOT NULL,
    PRIMARY KEY (region_code, position)
);

CREATE TABLE IF NOT EXISTS calculation_history (
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    input_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    rule_snapshot_json TEXT NOT NULL DEFAULT '',
    document_snapshot_json TEXT NOT NULL DEFAULT '',
    evidence_summary_json TEXT NOT NULL DEFAULT '',
    legacy_demo INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_history_created_at
ON calculation_history(created_at DESC, record_id DESC);
"""


def connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """打开数据库并启用外键和便于页面读取的行对象。"""

    resolved_path = Path(db_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(resolved_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def initialize_database(db_path: Path = DEFAULT_DB_PATH) -> None:
    """幂等创建政策库和匿名测算历史表。"""

    connection = connect(db_path)
    try:
        connection.executescript(SCHEMA_SQL)
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(calculation_history)"
            ).fetchall()
        }
        additions = {
            "rule_snapshot_json": "TEXT NOT NULL DEFAULT ''",
            "document_snapshot_json": "TEXT NOT NULL DEFAULT ''",
            "evidence_summary_json": "TEXT NOT NULL DEFAULT ''",
            "legacy_demo": "INTEGER NOT NULL DEFAULT 0",
        }
        for name, declaration in additions.items():
            if name not in columns:
                connection.execute(
                    f"ALTER TABLE calculation_history ADD COLUMN {name} {declaration}"
                )
        package_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(policy_package)"
            ).fetchall()
        }
        if "data_checked_at" not in package_columns:
            connection.execute(
                "ALTER TABLE policy_package ADD COLUMN data_checked_at TEXT"
            )
        connection.commit()
    finally:
        connection.close()
