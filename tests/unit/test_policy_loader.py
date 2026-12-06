import json
import shutil
from pathlib import Path

import pytest

from medical_insurance.policy_loader import load_policy_package


def copy_package(tmp_path: Path) -> Path:
    package = tmp_path / "package"
    shutil.copytree(Path("tests/fixtures/policy_package"), package)
    return package


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def test_product_package_loads_official_sources_rules_and_rule_gaps() -> None:
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    assert len(package.documents) == 14
    assert len(package.rules) == 174
    assert len(package.rule_gaps) == 8
    assert package.manifest.source_kind == "official"
    assert package.data_checked_at.isoformat() == "2026-12-06"

    documents = {document.id: document for document in package.documents}
    beijing = documents["beijing-ybj-2022-41"]
    guangzhou = documents["guangzhou-employee-benefits-2022"]
    zhejiang = documents["zhejiang-ybj-2022-17"]

    assert beijing.region_code == "110000"
    assert beijing.source_url.startswith("https://ybj.beijing.gov.cn/")
    assert guangzhou.region_code == "440100"
    assert guangzhou.source_url.startswith("https://www.gz.gov.cn/")
    assert zhejiang.region_code == "330000"
    assert zhejiang.source_url.startswith("https://ybj.zj.gov.cn/")

    assert {document.id for document in package.documents} == {
        beijing.id,
        "beijing-resident-benefits-2017",
        "chongqing-ybj-2022-26",
        "guangdong-hsa-2024-10",
        "guangzhou-employee-benefits-2022",
        "hangzhou-benefits-2025",
        "heilongjiang-ybj-2023-self-referral",
        "jiangsu-ybj-2024-56",
        "shaanxi-nhsa-2022-22",
        "shanghai-ybj-2022-cross-province",
        "shanghai-resident-benefits-2025",
        "tianjin-ybj-2022-5",
        "tianjin-resident-benefits-2025",
        zhejiang.id,
    }


def test_rule_with_unknown_anchor_is_rejected(tmp_path: Path) -> None:
    policies = tmp_path / "policies"
    rules = tmp_path / "rules"
    shutil.copytree(Path("tests/fixtures/policy_package/policies"), policies)
    shutil.copytree(Path("tests/fixtures/policy_package/rules"), rules)
    broken = rules / "broken.json"
    broken.write_text(
        json.dumps(
            {
                "id": "broken-rule",
                "source_document_id": "guangdong-cross-province-fixture",
                "source_anchor": "missing-anchor",
                "insured_region_code": "440100",
                "treatment_region_code": "440100",
                "insurance_type": "employee",
                "person_category": "active_employee",
                "filing_type": "long_term",
                "hospital_level": "secondary",
                "deductible_fen": 50000,
                "reimbursement_rate": "0.7",
                "annual_cap_fen": None,
                "effective_from": "2026-01-01",
                "effective_to": None,
                "version": "1.0.0",
                "notes": "测试错误引用",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"broken\.json.*missing-anchor"):
        load_policy_package(policies, rules)


def test_mixed_package_requires_source_url_for_official_document(
    tmp_path: Path,
) -> None:
    policies = tmp_path / "policies"
    rules = tmp_path / "rules"
    shutil.copytree(Path("tests/fixtures/policy_package/policies"), policies)
    shutil.copytree(Path("tests/fixtures/policy_package/rules"), rules)

    metadata_path = policies / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["source_kind"] = "mixed"
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False),
        encoding="utf-8",
    )

    document_path = policies / "filing.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["issuer"] = "某地医疗保障局"
    document["source_url"] = ""
    document_path.write_text(
        json.dumps(document, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="必须提供 http\\(s\\) 官方来源链接"):
        load_policy_package(policies, rules)


def test_loader_rejects_evidence_quote_not_in_anchor(tmp_path: Path) -> None:
    package = copy_package(tmp_path)
    policy_dir = package / "policies"
    rules_dir = package / "rules"
    rule_path = rules_dir / "valid.json"
    rule_data = load_json(rule_path)
    assert isinstance(rule_data, list)
    rule = rule_data[0]
    rule["evidence"][0]["quoted_text"] = "原文不存在的比例"
    save_json(rule_path, rule_data)

    with pytest.raises(ValueError, match="quoted_text.*不是引用段落的子串"):
        load_policy_package(policy_dir, rules_dir)


def test_loader_requires_every_official_document_to_have_source_url(
    tmp_path: Path,
) -> None:
    package = copy_package(tmp_path)
    policy_path = package / "policies" / "filing.json"
    policy_data = load_json(policy_path)
    policy_data["source_url"] = ""
    save_json(policy_path, policy_data)

    with pytest.raises(ValueError, match="官方政策.*source_url"):
        load_policy_package(
            package / "policies",
            package / "rules",
        )


def test_loader_rejects_evidence_checksum_mismatch(tmp_path: Path) -> None:
    package = copy_package(tmp_path)
    policy_path = package / "policies" / "filing.json"
    policy_data = load_json(policy_path)
    policy_data["evidence_checksum"] = "0" * 64
    save_json(policy_path, policy_data)

    with pytest.raises(ValueError, match="evidence_checksum.*不一致"):
        load_policy_package(package / "policies", package / "rules")


def test_loader_rejects_rule_for_province_that_needs_city_amount(
    tmp_path: Path,
) -> None:
    package = copy_package(tmp_path)
    rule_path = package / "rules" / "valid.json"
    rule_data = load_json(rule_path)
    assert isinstance(rule_data, list)
    rule_data[0]["region_code"] = "440000"
    save_json(rule_path, rule_data)

    with pytest.raises(ValueError, match="金额规则.*具体城市"):
        load_policy_package(package / "policies", package / "rules")


def test_loader_loads_regions_and_rule_gaps(tmp_path: Path) -> None:
    package = copy_package(tmp_path)

    loaded = load_policy_package(package / "policies", package / "rules")

    assert {region.code for region in loaded.regions} == {"440000", "440100"}
    assert len(loaded.rule_gaps) == 1
    assert loaded.rule_gaps[0].region_code == "440100"


def test_official_package_with_only_rule_gaps_is_loadable(tmp_path: Path) -> None:
    package = copy_package(tmp_path)
    for rule_path in (package / "rules").glob("*.json"):
        rule_path.unlink()

    loaded = load_policy_package(package / "policies", package / "rules")

    assert loaded.manifest.source_kind == "official"
    assert loaded.documents
    assert loaded.rules == []
    assert loaded.rule_gaps


def test_loader_rejects_rule_backed_by_pending_effective_date(
    tmp_path: Path,
) -> None:
    package = copy_package(tmp_path)
    policy_path = package / "policies" / "filing.json"
    policy_data = load_json(policy_path)
    policy_data["effective_from"] = None
    policy_data["effective_to"] = None
    policy_data["effective_date_status"] = "pending_verification"
    save_json(policy_path, policy_data)

    with pytest.raises(
        ValueError,
        match="规则 .*不能以待核验生效日期的政策为依据",
    ):
        load_policy_package(package / "policies", package / "rules")


def test_loader_accepts_canonical_rule_without_legacy_region_fields(
    tmp_path: Path,
) -> None:
    package = copy_package(tmp_path)
    rule_path = package / "rules" / "valid.json"
    rule_data = load_json(rule_path)
    assert isinstance(rule_data, list)
    legacy_fields = ("insured_region_code", "treatment_region_code")
    for field in legacy_fields:
        rule_data[0].pop(field)
    save_json(rule_path, rule_data)

    loaded = load_policy_package(package / "policies", package / "rules")

    assert loaded.rules[0].region_code == "440100"
    assert loaded.rules[0].insured_region_code == ""
    assert loaded.rules[0].treatment_region_code == ""


def test_loader_accepts_canonical_rule_without_legacy_source_fields(
    tmp_path: Path,
) -> None:
    package = copy_package(tmp_path)
    rule_path = package / "rules" / "valid.json"
    rule_data = load_json(rule_path)
    assert isinstance(rule_data, list)
    legacy_fields = ("source_document_id", "source_anchor")
    for field in legacy_fields:
        rule_data[0].pop(field)
    save_json(rule_path, rule_data)

    loaded = load_policy_package(package / "policies", package / "rules")

    assert loaded.rules[0].source_document_id == ""
    assert loaded.rules[0].source_anchor == ""
    assert loaded.rules[0].evidence[0].document_id == "guangdong-cross-province-fixture"
