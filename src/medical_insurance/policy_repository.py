"""SQLite 政策仓库与原子替换导入。"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from medical_insurance.database import connect, initialize_database
from medical_insurance.models import (
    PolicyDocument,
    PolicyPackage,
    PolicyPackageInfo,
    PolicyRule,
    Region,
    RuleGap,
    SearchUnit,
)


@dataclass(frozen=True, slots=True)
class ImportSummary:
    """一次政策包导入的记录数量。"""

    document_count: int
    rule_count: int
    section_count: int
    region_count: int
    rule_gap_count: int


class PolicyRepository:
    """提供政策包导入和页面所需只读查询。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        initialize_database(self.db_path)

    def import_package(self, package: PolicyPackage) -> ImportSummary:
        """在一个事务中全量替换政策包，失败时保留旧数据。"""

        section_count = sum(len(document.sections) for document in package.documents)
        connection = connect(self.db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DELETE FROM policy_rule_gaps")
            connection.execute("DELETE FROM policy_package_regions")
            connection.execute("DELETE FROM policy_rules")
            connection.execute("DELETE FROM policy_sections")
            connection.execute("DELETE FROM policy_documents")
            connection.execute("DELETE FROM policy_package")
            connection.execute("DELETE FROM regions")

            manifest = package.manifest
            connection.execute(
                """
                INSERT INTO policy_package (
                    id, name, version, data_updated_at, data_checked_at, source_kind,
                    regions_json, description, manifest_json
                )
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    manifest.name,
                    manifest.version,
                    manifest.data_updated_at.isoformat(),
                    (
                        package.data_checked_at.isoformat()
                        if package.data_checked_at is not None
                        else None
                    ),
                    manifest.source_kind,
                    json.dumps(manifest.regions, ensure_ascii=False),
                    manifest.description,
                    manifest.model_dump_json(),
                ),
            )

            for position, region in enumerate(package.regions):
                self._insert_region(connection, region)
                connection.execute(
                    """
                    INSERT INTO policy_package_regions (
                        package_id, region_code, position
                    )
                    VALUES (1, ?, ?)
                    """,
                    (region.code, position),
                )
            for document in package.documents:
                self._insert_document(connection, document)
            for rule in package.rules:
                self._insert_rule(connection, rule)
            for position, gap in enumerate(package.rule_gaps):
                self._insert_rule_gap(connection, gap, position)

            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

        return ImportSummary(
            document_count=len(package.documents),
            rule_count=len(package.rules),
            section_count=section_count,
            region_count=len(package.regions),
            rule_gap_count=len(package.rule_gaps),
        )

    @staticmethod
    def _insert_region(
        connection: sqlite3.Connection,
        region: Region,
    ) -> None:
        connection.execute(
            """
            INSERT INTO regions (
                code, name, level, parent_code, aliases_json, region_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                region.code,
                region.name,
                region.level.value,
                region.parent_code,
                json.dumps(region.aliases, ensure_ascii=False),
                region.model_dump_json(),
            ),
        )

    @staticmethod
    def _insert_document(
        connection: sqlite3.Connection,
        document: PolicyDocument,
    ) -> None:
        connection.execute(
            """
            INSERT INTO policy_documents (
                id, title, region_code, policy_type,
                effective_from, effective_to, document_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                document.id,
                document.title,
                document.region_code,
                document.policy_type.value,
                (
                    document.effective_from.isoformat()
                    if document.effective_from is not None
                    else ""
                ),
                document.effective_to.isoformat() if document.effective_to else None,
                document.model_dump_json(),
            ),
        )

        for position, section in enumerate(document.sections):
            search_unit = SearchUnit(
                document_id=document.id,
                document_title=document.title,
                document_number=document.document_number,
                issuer=document.issuer,
                published_at=document.published_at,
                effective_from=document.effective_from,
                effective_to=document.effective_to,
                effective_date_status=document.effective_date_status,
                region_code=document.region_code,
                region_name=document.region_name,
                region_codes=document.region_codes,
                region_role=document.region_role,
                policy_type=document.policy_type,
                source_url=document.source_url,
                version=document.version,
                tags=document.tags,
                summary=document.summary,
                heading=section.heading,
                text=section.text,
                anchor=section.anchor,
            )
            connection.execute(
                """
                INSERT INTO policy_sections (
                    document_id, anchor, position, heading, text,
                    region_code, region_role, policy_type, published_at,
                    effective_from, effective_to, search_unit_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document.id,
                    section.anchor,
                    position,
                    section.heading,
                    section.text,
                    document.region_code,
                    document.region_role.value,
                    document.policy_type.value,
                    document.published_at.isoformat(),
                    (
                        document.effective_from.isoformat()
                        if document.effective_from is not None
                        else ""
                    ),
                    document.effective_to.isoformat() if document.effective_to else None,
                    search_unit.model_dump_json(),
                ),
            )

    @staticmethod
    def _insert_rule(connection: sqlite3.Connection, rule: PolicyRule) -> None:
        primary_evidence = rule.evidence[0] if rule.evidence else None
        source_document_id = (
            rule.source_document_id
            or (primary_evidence.document_id if primary_evidence else "")
        )
        source_anchor = (
            rule.source_anchor
            or (primary_evidence.anchor if primary_evidence else "")
        )
        connection.execute(
            """
            INSERT INTO policy_rules (
                id, source_document_id, source_anchor,
                insured_region_code, treatment_region_code, insurance_type,
                person_category, filing_type, hospital_level,
                effective_from, effective_to, version, rule_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rule.id,
                source_document_id,
                source_anchor,
                rule.insured_region_code,
                rule.treatment_region_code,
                rule.insurance_type.value,
                rule.person_category.value,
                (
                    rule.filing_type.value
                    if rule.filing_type is not None
                    else (
                        rule.filing_scenario.value
                        if rule.filing_scenario is not None
                        else ""
                    )
                ),
                rule.hospital_level.value,
                rule.effective_from.isoformat(),
                rule.effective_to.isoformat() if rule.effective_to else None,
                rule.version,
                rule.model_dump_json(),
            ),
        )

    @staticmethod
    def _insert_rule_gap(
        connection: sqlite3.Connection,
        gap: RuleGap,
        position: int,
    ) -> None:
        connection.execute(
            """
            INSERT INTO policy_rule_gaps (
                region_code, position, missing_fields_json,
                missing_conditions_json, gap_json
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                gap.region_code,
                position,
                json.dumps(gap.missing_fields, ensure_ascii=False),
                json.dumps(gap.missing_conditions, ensure_ascii=False),
                gap.model_dump_json(),
            ),
        )

    def get_document(self, document_id: str) -> PolicyDocument | None:
        """按稳定 ID 读取完整政策文档。"""

        connection = connect(self.db_path)
        try:
            row = connection.execute(
                "SELECT document_json FROM policy_documents WHERE id = ?",
                (document_id,),
            ).fetchone()
        finally:
            connection.close()
        return (
            PolicyDocument.model_validate_json(row["document_json"])
            if row is not None
            else None
        )

    def list_search_units(self) -> list[SearchUnit]:
        """按文档和段落顺序返回检索单元。"""

        connection = connect(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT search_unit_json
                FROM policy_sections
                ORDER BY document_id, position
                """
            ).fetchall()
        finally:
            connection.close()
        return [
            SearchUnit.model_validate_json(row["search_unit_json"])
            for row in rows
        ]

    def list_rules(self) -> list[PolicyRule]:
        """返回全部可计算规则。"""

        connection = connect(self.db_path)
        try:
            rows = connection.execute(
                "SELECT rule_json FROM policy_rules ORDER BY id"
            ).fetchall()
        finally:
            connection.close()
        return [PolicyRule.model_validate_json(row["rule_json"]) for row in rows]

    def list_regions(self) -> list[Region]:
        """按政策包中的展示顺序返回地区目录。"""

        connection = connect(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT regions.region_json
                FROM policy_package_regions
                JOIN regions ON regions.code = policy_package_regions.region_code
                WHERE policy_package_regions.package_id = 1
                ORDER BY policy_package_regions.position
                """
            ).fetchall()
        finally:
            connection.close()
        return [Region.model_validate_json(row["region_json"]) for row in rows]

    def list_rule_gaps(self) -> list[RuleGap]:
        """按导入顺序返回不可计算的规则缺口。"""

        connection = connect(self.db_path)
        try:
            rows = connection.execute(
                """
                SELECT gap_json
                FROM policy_rule_gaps
                ORDER BY position, region_code
                """
            ).fetchall()
        finally:
            connection.close()
        return [RuleGap.model_validate_json(row["gap_json"]) for row in rows]

    def get_package_info(self) -> PolicyPackageInfo | None:
        """读取当前政策包摘要。"""

        connection = connect(self.db_path)
        try:
            row = connection.execute(
                """
                SELECT name, version, data_updated_at, data_checked_at, source_kind,
                       regions_json, description
                FROM policy_package
                WHERE id = 1
                """
            ).fetchone()
        finally:
            connection.close()

        if row is None:
            return None
        return PolicyPackageInfo.model_validate(
            {
                "name": row["name"],
                "version": row["version"],
                "data_updated_at": row["data_updated_at"],
                "data_checked_at": row["data_checked_at"],
                "source_kind": row["source_kind"],
                "regions": json.loads(row["regions_json"]),
                "description": row["description"],
            }
        )
