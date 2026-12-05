"""政策包 JSON 加载与引用完整性校验。"""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from medical_insurance.models import (
    PolicyCoverage,
    PolicyDocument,
    PolicyPackage,
    PolicyPackageManifest,
    PolicyRule,
)
from medical_insurance.regions import RegionCatalog

ModelT = TypeVar("ModelT", bound=BaseModel)


def _load_model(path: Path, model_type: type[ModelT]) -> ModelT:
    """加载单个 JSON 模型，并把校验错误定位到具体文件。"""

    try:
        return model_type.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def _load_rules(path: Path) -> list[PolicyRule]:
    """加载规则对象或规则数组，文件内任一规则无效时拒绝整份文件。"""

    adapter = TypeAdapter(PolicyRule | list[PolicyRule])
    try:
        loaded = adapter.validate_json(path.read_text(encoding="utf-8"))
        return [loaded] if isinstance(loaded, PolicyRule) else loaded
    except (OSError, ValidationError, ValueError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def _validate_unique(
    values: list[str],
    *,
    label: str,
) -> None:
    duplicates = sorted(value for value, count in Counter(values).items() if count > 1)
    if duplicates:
        raise ValueError(f"{label}必须唯一，发现重复值：{', '.join(duplicates)}")


def _evidence_checksum(document: PolicyDocument, cited_anchors: set[str]) -> str:
    """按文档顺序拼接被引用段落，再计算稳定的 UTF-8 SHA-256。"""

    text = "\n".join(
        section.text
        for section in document.sections
        if section.anchor in cited_anchors
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate_policy_package(
    package: PolicyPackage,
    rule_files: dict[str, str] | None = None,
) -> None:
    """校验所有跨文件引用；错误中包含足够的追溯信息。"""

    rule_files = rule_files or {}
    manifest = package.manifest
    manifest_regions = set(manifest.regions)

    _validate_unique([document.id for document in package.documents], label="政策文档 ID")
    _validate_unique([rule.id for rule in package.rules], label="规则 ID")
    _validate_unique([region.code for region in package.regions], label="地区代码")

    region_catalog: RegionCatalog | None = None
    if package.regions:
        region_catalog = RegionCatalog(package.regions)
        missing_manifest_regions = {
            code
            for code in manifest_regions - set(region.code for region in package.regions)
            if code.isdigit()
        }
        if missing_manifest_regions:
            raise ValueError(
                "manifest.regions 引用了地区目录中不存在的代码："
                + "、".join(sorted(missing_manifest_regions))
            )

    cited_anchors_by_document: dict[str, set[str]] = {}
    for rule in package.rules:
        for evidence in rule.evidence:
            cited_anchors_by_document.setdefault(
                evidence.document_id,
                set(),
            ).add(evidence.anchor)

    documents_by_id: dict[str, PolicyDocument] = {}
    for document in package.documents:
        documents_by_id[document.id] = document
        if document.region_code not in manifest_regions:
            raise ValueError(
                f"政策文档 {document.id} 的地域 {document.region_code} 未列在 manifest.regions"
            )
        if region_catalog is not None:
            unknown_document_regions = {
                code
                for code in set(document.region_codes)
                - set(region.code for region in package.regions)
                if code.isdigit()
            }
            if unknown_document_regions:
                raise ValueError(
                    f"政策文档 {document.id} 引用了地区目录中不存在的代码："
                    + "、".join(sorted(unknown_document_regions))
                )

        section_anchors = {section.anchor for section in document.sections}
        _validate_unique([section.anchor for section in document.sections], label="段落 anchor")

        if document.interpretation is not None:
            points = [
                point
                for point_list in (
                    document.interpretation.applicable_conditions,
                    document.interpretation.filing_tips,
                    document.interpretation.benefit_points,
                    document.interpretation.cautions,
                )
                for point in point_list
            ]
            missing_points = sorted(
                {point.anchor for point in points if point.anchor not in section_anchors}
            )
            if missing_points:
                raise ValueError(
                    f"政策文档 {document.id} 的解读引用了不存在的 anchor："
                    f"{', '.join(missing_points)}"
                )

        is_fictional = document.issuer.startswith("虚构演示")
        if manifest.source_kind == "fictional_demo" and not is_fictional:
            raise ValueError(
                f"政策文档 {document.id} 属于虚构演示包，发布机构必须以“虚构演示”开头"
            )
        if manifest.source_kind == "official" and is_fictional:
            raise ValueError(
                f"政策文档 {document.id} 属于官方政策包，不能使用虚构演示发布机构"
            )
        if (
            manifest.source_kind in {"official", "mixed"}
            and not is_fictional
            and not document.source_url.startswith(("https://", "http://"))
        ):
            raise ValueError(
                f"政策文档 {document.id} 属于官方政策，source_url 必须提供 "
                "http(s) 官方来源链接"
            )

    for rule in package.rules:
        origin = rule_files.get(rule.id)
        context = f"{origin}: " if origin else ""

        if (
            rule.insured_region_code
            and rule.insured_region_code not in manifest_regions
        ):
            raise ValueError(
                f"{context}规则 {rule.id} 的参保地 {rule.insured_region_code} "
                "未列在 manifest.regions"
            )
        if (
            rule.treatment_region_code
            and rule.treatment_region_code not in manifest_regions
        ):
            raise ValueError(
                f"{context}规则 {rule.id} 的就医地 {rule.treatment_region_code} "
                "未列在 manifest.regions"
            )
        if rule.payment_tiers and not rule.region_code:
            raise ValueError(
                f"{context}规则 {rule.id} 使用分层证据规则时必须填写 region_code"
            )
        if region_catalog is not None and rule.payment_tiers:
            if rule.region_code not in manifest_regions:
                raise ValueError(
                    f"{context}规则 {rule.id} 的参保城市 {rule.region_code} "
                    "未列在 manifest.regions"
                )
            region = region_catalog.get(rule.region_code)
            child_codes = region_catalog.search_codes(region.code) - {region.code}
            if region.level.value == "province" and child_codes:
                raise ValueError(
                    f"{context}规则 {rule.id} 的金额规则必须归属具体城市，"
                    f"不能使用省级代码 {region.code} 代替城市"
                )

        rule_documents: dict[str, PolicyDocument] = {}
        if rule.source_document_id or rule.source_anchor:
            document = documents_by_id.get(rule.source_document_id)
            if document is None:
                raise ValueError(
                    f"{context}规则 {rule.id} 引用了不存在的政策文档 "
                    f"{rule.source_document_id}"
                )

            anchors = {section.anchor for section in document.sections}
            if rule.source_anchor not in anchors:
                raise ValueError(
                    f"{context}规则 {rule.id} 引用了不存在的 anchor "
                    f"{rule.source_anchor}"
                )
            rule_documents[document.id] = document

        for evidence in rule.evidence:
            evidence_document = documents_by_id.get(evidence.document_id)
            if evidence_document is None:
                raise ValueError(
                    f"{context}规则 {rule.id} 的证据 {evidence.evidence_id} "
                    f"引用了不存在的政策文档 {evidence.document_id}"
                )
            sections_by_anchor = {
                section.anchor: section for section in evidence_document.sections
            }
            cited_section = sections_by_anchor.get(evidence.anchor)
            if cited_section is None:
                raise ValueError(
                    f"{context}规则 {rule.id} 的证据 {evidence.evidence_id} "
                    f"引用了不存在的 anchor {evidence.anchor}"
                )
            if evidence.quoted_text not in cited_section.text:
                raise ValueError(
                    f"{context}规则 {rule.id} 的证据 {evidence.evidence_id} "
                    "的 quoted_text 不是引用段落的子串"
                )
            rule_documents[evidence_document.id] = evidence_document

        if not rule_documents:
            raise ValueError(
                f"{context}规则 {rule.id} 必须提供来源政策或字段级证据"
            )

        for document in rule_documents.values():
            if document.effective_from is None:
                raise ValueError(
                    f"{context}规则 {rule.id} 不能以待核验生效日期的政策为依据"
                )
            if rule.effective_from < document.effective_from:
                raise ValueError(
                    f"{context}规则 {rule.id} 的生效日期早于来源政策"
                )
            if (
                document.effective_to is not None
                and (
                    rule.effective_to is None
                    or rule.effective_to > document.effective_to
                )
            ):
                raise ValueError(
                    f"{context}规则 {rule.id} 的失效日期晚于来源政策"
                )

    for document in package.documents:
        cited_anchors = cited_anchors_by_document.get(document.id, set())
        if document.evidence_checksum and cited_anchors:
            actual_checksum = _evidence_checksum(document, cited_anchors)
            if actual_checksum != document.evidence_checksum:
                raise ValueError(
                    f"政策文档 {document.id} 的 evidence_checksum 与引用正文不一致"
                )

    for gap in package.rule_gaps:
        if region_catalog is not None:
            region_catalog.get(gap.region_code)
        missing_documents = set(gap.policy_document_ids) - set(documents_by_id)
        if missing_documents:
            raise ValueError(
                f"规则缺口 {gap.region_code} 引用了不存在的政策文档："
                + "、".join(sorted(missing_documents))
            )


def validate_policy_package(package: PolicyPackage) -> None:
    """校验唯一 ID、地域、日期和文档/anchor 引用。"""

    _validate_policy_package(package)


def load_policy_package(policy_dir: Path, rules_dir: Path) -> PolicyPackage:
    """加载政策包；所有文件通过校验后才返回完整对象。"""

    policy_dir = Path(policy_dir)
    rules_dir = Path(rules_dir)
    metadata_path = policy_dir / "metadata.json"
    if not metadata_path.is_file():
        raise ValueError(f"缺少政策包元数据文件：{metadata_path}")
    if not rules_dir.is_dir():
        raise ValueError(f"规则目录不存在：{rules_dir}")

    manifest = _load_model(metadata_path, PolicyPackageManifest)
    policy_paths = sorted(
        path for path in policy_dir.glob("*.json") if path.name != metadata_path.name
    )
    rule_paths = sorted(rules_dir.glob("*.json"))
    if not policy_paths:
        raise ValueError(f"政策目录中没有政策 JSON：{policy_dir}")

    documents = [_load_model(path, PolicyDocument) for path in policy_paths]
    rules: list[PolicyRule] = []
    rule_files: dict[str, str] = {}
    for path in rule_paths:
        loaded_rules = _load_rules(path)
        for rule in loaded_rules:
            previous = rule_files.get(rule.id)
            if previous is not None:
                raise ValueError(f"规则 ID {rule.id} 重复出现在 {previous} 和 {path.name}")
            rules.append(rule)
            rule_files[rule.id] = path.name

    package_root = policy_dir.parent
    region_path = package_root / "regions.json"
    if not region_path.is_file():
        region_path = package_root / "catalog" / "regions.json"
    regions = (
        RegionCatalog.from_file(region_path).all()
        if region_path.is_file()
        else []
    )

    coverage_path = package_root / "coverage.json"
    if not coverage_path.is_file():
        coverage_path = package_root / "catalog" / "coverage.json"
    rule_gaps = []
    data_checked_at = None
    if coverage_path.is_file():
        coverage = _load_model(coverage_path, PolicyCoverage)
        rule_gaps = coverage.rule_gaps
        data_checked_at = coverage.data_checked_at

    package = PolicyPackage(
        manifest=manifest,
        documents=documents,
        rules=rules,
        regions=regions,
        rule_gaps=rule_gaps,
        data_checked_at=data_checked_at,
    )
    _validate_policy_package(package, rule_files)
    return package
