# 真实地区、政策规则与测算 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove fictional product rules, add nine official policy regions, and replace simplified reimbursement rules with evidence-backed region, scope, filing, tier, and limit rules.

**Architecture:** Extend the existing Pydantic/JSON/SQLite pipeline with a canonical region catalog, citation-to-field evidence, explicit `RuleGap` records, and a deterministic rule engine. Policy search may inherit from province to city; monetary calculation is available only for a concrete insured city with a complete verified rule.

**Tech Stack:** Python 3.11+, Streamlit, Pydantic 2, SQLite, pytest, Ruff, openpyxl, Plotly.

**Spec:** `docs/superpowers/specs/2026-12-05-real-rules-hospital-recommendation-design.md`

## Global Constraints

- Product data must never contain `DEMO-A`, `DEMO-B`, fictional policies, or fictional reimbursement amounts.
- Policy search covers all nine provincial-level regions and their curated cities; every monetary result identifies a concrete insured city.
- Every rule field that changes applicability or money must cite an official document section and anchor.
- An incomplete or conflicting rule becomes a `RuleGap`, never a computable rule and never a fallback to a more general rate.
- Amounts are integer fen. Rates use `Decimal`; each final per-tier amount rounds with `ROUND_HALF_UP`.
- Runtime code must not download policies or depend on an external model/API.
- `public` history mode must not persist any visitor data on the shared server; `local` mode may use SQLite.
- Existing `DEMO-A`/`DEMO-B` history records are retained and marked as legacy; they are not rewritten or silently deleted.
- Page modules contain controls and presentation only; matching and calculations remain Streamlit-free.
- Use 01 January / 31 December only as dates when those exact dates are supported by official evidence; do not infer dates.

## Review Focus

- A province selected in search but no city selected for calculation must not produce a province-wide amount.
- A policy that computes pre-fund self-pay after the deductible instead of before it must not be forced through the project's default order.
- An old fictional history record must remain readable and visibly marked, rather than disappearing after the new policy import.
- Public deployment must not allow two visitors to see the same SQLite history.
- A rule missing one tier rate, the annual-limit scope, or a filing adjustment must display the missing evidence instead of borrowing it from another rule.

---

### Task 1: Canonical Region Catalog

**Files:**
- Create: `src/medical_insurance/regions.py`
- Create: `data/catalog/regions.json`
- Modify: `src/medical_insurance/models.py`
- Create: `tests/unit/test_regions.py`

**Interfaces:**
- Produces: `RegionLevel`, `TreatmentScope`, `Region`, `RegionCatalog`.
- Produces: `RegionCatalog.from_file(path: Path) -> RegionCatalog`.
- Produces: `RegionCatalog.get(code: str) -> Region`.
- Produces: `RegionCatalog.search_codes(selected_code: str) -> frozenset[str]`.
- Produces: `RegionCatalog.settlement_scope(insured_city_code: str, treatment_city_code: str) -> TreatmentScope`.

- [ ] **Step 1: Write the failing region tests**

```python
from pathlib import Path

import pytest

from medical_insurance.regions import RegionCatalog


REGIONS = Path("data/catalog/regions.json")


def test_guangdong_search_includes_guangzhou_but_not_zhejiang() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    assert catalog.search_codes("440000") == frozenset({"440000", "440100"})
    assert "330100" not in catalog.search_codes("440000")


def test_city_search_includes_its_province() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    assert catalog.search_codes("440100") == frozenset({"440100", "440000"})


def test_settlement_scope_uses_city_province_relationship() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    assert catalog.settlement_scope("440100", "440100").value == "within_province"
    assert catalog.settlement_scope("440100", "320100").value == "cross_province"
    assert catalog.settlement_scope("110000", "110000").value == "within_province"


def test_unknown_region_is_rejected() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    with pytest.raises(KeyError, match="999999"):
        catalog.get("999999")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_regions.py -v`  
Expected: FAIL because `medical_insurance.regions` does not exist.

- [ ] **Step 3: Add the region models and catalog**

Define the exact codes and hierarchy from spec section 5.1. `search_codes` returns a city plus its province, or a province plus its curated cities. `settlement_scope` compares the nearest province ancestor; municipalities are both province and city.

- [ ] **Step 4: Run the region tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_regions.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/models.py src/medical_insurance/regions.py data/catalog/regions.json tests/unit/test_regions.py
git commit -m "feat: add canonical region catalog"
```

---

### Task 2: Evidence-Backed Rule Models

**Files:**
- Modify: `src/medical_insurance/models.py`
- Modify: `tests/unit/test_models.py`

**Interfaces:**
- Produces: `FilingScenario(long_term, referral, emergency, other_temporary, unfiled)`.
- Produces: `HospitalLevel(primary, secondary, tertiary, all)`.
- Produces: `PaymentTier(lower_fen, upper_fen, rate, label, evidence_ids)`.
- Produces: `RuleEvidence(evidence_id, document_id, anchor, supports, quoted_text, derivation, checked_by, checked_at)`.
- Produces: `PolicyRule` with `region_code`, `treatment_scope`, `filing_scenario`, `deductible_fen`, `pre_fund_self_pay_rate`, `rate_adjustment_points`, `payment_tiers`, `annual_limit_fen`, `annual_limit_scope`, `calculation_component`, `evidence`, `required_inputs`, `notes`.
- Produces: `RuleGap(region_code, policy_document_ids, missing_fields, missing_conditions, explanation)`.

- [ ] **Step 1: Write failing model validation tests**

```python
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from medical_insurance.models import PaymentTier, PolicyRule, RuleEvidence


def valid_rule():
    return {
        "id": "guangzhou-cross-referral-tertiary-1",
        "version": "1.0.0",
        "effective_from": "2026-01-01",
        "effective_to": None,
        "region_code": "440100",
        "insurance_type": "employee",
        "person_category": "active_employee",
        "treatment_scope": "cross_province",
        "filing_scenario": "referral",
        "hospital_level": "tertiary",
        "deductible_fen": 100000,
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": Decimal("-10"),
        "payment_tiers": [
            {
                "lower_fen": 0,
                "upper_fen": 300000,
                "rate": "0.80",
                "label": "起付线以上至30万元",
                "evidence_ids": ["rate-tier-1"],
            },
            {
                "lower_fen": 300000,
                "upper_fen": None,
                "rate": "0.85",
                "label": "30万元以上",
                "evidence_ids": ["rate-tier-2"],
            },
        ],
        "annual_limit_fen": None,
        "annual_limit_scope": None,
        "calculation_component": "基本医保统筹基金",
        "evidence": [
            {
                "evidence_id": "deductible",
                "document_id": "guangzhou-example",
                "anchor": "deductible",
                "supports": ["deductible_fen"],
                "quoted_text": "起付标准",
                "derivation": "原文数值直接映射",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
            {
                "evidence_id": "rate-tier-1",
                "document_id": "guangzhou-example",
                "anchor": "rates",
                "supports": ["payment_tiers[0].rate"],
                "quoted_text": "30万元以下支付比例为80%",
                "derivation": "原文比例直接映射",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
            {
                "evidence_id": "rate-tier-2",
                "document_id": "guangzhou-example",
                "anchor": "rates",
                "supports": ["payment_tiers[1].rate"],
                "quoted_text": "30万元以上支付比例为85%",
                "derivation": "原文比例直接映射",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
        ],
        "required_inputs": ["total_cost_fen", "full_self_pay_fen"],
        "notes": "",
    }


def test_tiers_must_be_contiguous() -> None:
    payload = valid_rule()
    payload["payment_tiers"][1]["lower_fen"] = 400000
    with pytest.raises(ValidationError, match="支付段必须连续"):
        PolicyRule.model_validate(payload)


def test_rule_requires_evidence_for_each_unique_id() -> None:
    payload = valid_rule()
    payload["evidence"] = []
    with pytest.raises(ValidationError, match="规则必须包含证据"):
        PolicyRule.model_validate(payload)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_models.py -v`  
Expected: FAIL because the new fields and validators do not exist.

- [ ] **Step 3: Implement the new models and validators**

Reject non-finite rates, out-of-range rates, non-contiguous tiers, duplicate evidence IDs, unsupported evidence references, and invalid date ranges. Keep old field names only where the design explicitly retains them; migrate all product callsites in later tasks.

- [ ] **Step 4: Run the model tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_models.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/models.py tests/unit/test_models.py
git commit -m "feat: model cited multi-tier reimbursement rules"
```

---

### Task 3: Policy Loader with Evidence and Gap Validation

**Files:**
- Modify: `src/medical_insurance/policy_loader.py`
- Modify: `src/medical_insurance/models.py`
- Modify: `tests/unit/test_policy_loader.py`
- Modify: `tests/fixtures/policy_package/policies/metadata.json`
- Create: `tests/fixtures/policy_package/regions.json`
- Create: `tests/fixtures/policy_package/coverage.json`

**Interfaces:**
- Produces: `PolicyPackage.regions: list[Region]`.
- Produces: `PolicyPackage.rule_gaps: list[RuleGap]`.
- Produces: `load_policy_package(policy_dir: Path, rules_dir: Path) -> PolicyPackage`.
- Validates: evidence anchor exists, quoted text is a substring of the cited section, checksum matches, every official document has an HTTP(S) source, and a rule never falls back across cities.

- [ ] **Step 1: Write failing loader tests**

```python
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


def test_loader_rejects_evidence_quote_not_in_anchor(tmp_path: Path) -> None:
    package = copy_package(tmp_path)
    policy_dir = package / "policies"
    rules_dir = package / "rules"
    rule_path = rules_dir / "valid.json"
    rule_data = load_json(rule_path)
    rule = rule_data[0] if isinstance(rule_data, list) else rule_data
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_policy_loader.py -v`  
Expected: FAIL because coverage/evidence files are not loaded and quotes are not checked.

- [ ] **Step 3: Implement fixture and loader validation**

Make the fixture use one official document, one complete city rule, one `RuleGap`, and two regions with a parent relationship. Compute the evidence checksum from the concatenated cited section text with a stable UTF-8 SHA-256 function.

- [ ] **Step 4: Run the loader tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_policy_loader.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/models.py src/medical_insurance/policy_loader.py tests/unit/test_policy_loader.py tests/fixtures/policy_package
git commit -m "feat: validate policy citations and rule gaps"
```

---

### Task 4: Database Migration and Atomic Repository

**Files:**
- Modify: `src/medical_insurance/database.py`
- Modify: `src/medical_insurance/policy_repository.py`
- Modify: `tests/integration/test_policy_repository.py`
- Modify: `tests/conftest.py`

**Interfaces:**
- Adds tables `regions`, `policy_package_regions`, and `policy_rule_gaps`.
- Replaces old `policy_rules` JSON parsing with the evidence-backed `PolicyRule`.
- Keeps `calculation_history` and legacy records intact across `initialize_database`.
- Produces: `PolicyRepository.list_regions() -> list[Region]`.
- Produces: `PolicyRepository.list_rule_gaps() -> list[RuleGap]`.

- [ ] **Step 1: Write the failing migration test**

```python
from pathlib import Path

from medical_insurance.database import connect, initialize_database
from medical_insurance.policy_repository import PolicyRepository


def test_reinitialization_keeps_legacy_history(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    initialize_database(db_path)
    connection = connect(db_path)
    connection.execute(
        "INSERT INTO calculation_history "
        "(created_at, input_json, result_json, rule_id, policy_version) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            "2026-11-30T10:00:00",
            '{"legacy_fixture": true}',
            '{"legacy_fixture": true}',
            "demo-long-term",
            "1.0.0",
        ),
    )
    connection.commit()
    connection.close()

    initialize_database(db_path)
    connection = connect(db_path)
    row = connection.execute(
        "SELECT rule_id FROM calculation_history"
    ).fetchone()
    connection.close()

    assert row["rule_id"] == "demo-long-term"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_policy_repository.py::test_reinitialization_keeps_legacy_history -v`  
Expected: FAIL because re-running `initialize_database` removes the previously
inserted `calculation_history` row instead of preserving it across migration.

- [ ] **Step 3: Implement schema creation and repository methods**

Use `CREATE TABLE IF NOT EXISTS` and additive migrations only. Import must replace policy/rule/region/gap tables in one transaction and roll back on any error.

- [ ] **Step 4: Run repository tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_policy_repository.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/database.py src/medical_insurance/policy_repository.py tests/integration/test_policy_repository.py tests/conftest.py
git commit -m "feat: persist regions and rule gaps without losing history"
```

---

### Task 5: Deterministic Scope-Aware Rule Matching

**Files:**
- Modify: `src/medical_insurance/rules.py`
- Modify: `tests/unit/test_rules.py`
- Modify: `tests/conftest.py`

**Interfaces:**
- Produces: `RuleMatchStatus(matched, condition_insufficient, not_found, expired_only)`.
- Produces: `match_policy_rule(data, rules, gaps, regions) -> RuleMatch`.
- Matching includes insured city, insurance type, person category, computed settlement scope, filing scenario, hospital level/exact-or-all, and effective date.
- `RuleMatch.gap: RuleGap | None` identifies why calculation stopped.

- [ ] **Step 1: Write failing matching tests**

```python
from medical_insurance.regions import RegionCatalog
from medical_insurance.rules import RuleMatchStatus, match_policy_rule


def test_cross_province_rule_does_not_match_within_province(
    make_input, make_rule, region_catalog
) -> None:
    rule = make_rule(treatment_scope="cross_province")
    data = make_input(insured_region_code="440100", treatment_region_code="440100")
    result = match_policy_rule(data, [rule], [], region_catalog)
    assert result.status is RuleMatchStatus.not_found


def test_hospital_level_all_matches_tertiary(make_input, make_rule, region_catalog) -> None:
    rule = make_rule(hospital_level="all")
    data = make_input(insured_region_code="440100", treatment_region_code="320100")
    assert match_policy_rule(data, [rule], [], region_catalog).rule is rule


def test_rule_gap_returns_condition_insufficient(
    make_input, make_gap, region_catalog
) -> None:
    result = match_policy_rule(
        make_input(insured_region_code="320100"),
        [],
        [make_gap(region_code="320100", missing_fields=["payment_tiers[0].rate"])],
        region_catalog,
    )
    assert result.status is RuleMatchStatus.condition_insufficient
    assert result.gap.missing_fields == ["payment_tiers[0].rate"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_rules.py -v`  
Expected: FAIL because the matcher still treats insured and treatment regions as equal.

- [ ] **Step 3: Implement specificity and gap matching**

Order exact hospital level before `all`; then choose the highest dotted numeric version and latest effective date. Never merge fields from several rules. Return the most relevant city `RuleGap` when no complete rule exists.

- [ ] **Step 4: Run matching tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_rules.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/rules.py tests/unit/test_rules.py tests/conftest.py
git commit -m "feat: match real rules by city scope and evidence gaps"
```

---

### Task 6: Multi-Tier Reimbursement Calculator

**Files:**
- Modify: `src/medical_insurance/calculator.py`
- Modify: `src/medical_insurance/models.py`
- Modify: `tests/unit/test_calculator.py`

**Interfaces:**
- Extends `CalculationStep` with `evidence_ids: list[str]`.
- Extends `CalculationResult` with `pre_fund_self_pay_fen`, `tier_breakdown`, `effective_rate_notes`, and `annual_limit_applied_fen`.
- Produces: `calculate_reimbursement(data, rule) -> CalculationResult`.

- [ ] **Step 1: Write failing calculator tests**

```python
from decimal import Decimal

from medical_insurance.calculator import calculate_reimbursement


def test_two_tiers_and_rate_adjustment(make_input, make_rule) -> None:
    rule = make_rule(
        deductible_fen=100000,
        rate_adjustment_points=Decimal("-10"),
        payment_tiers=[
            {"lower_fen": 0, "upper_fen": 300000, "rate": "0.80",
             "label": "30万元以下", "evidence_ids": ["rate-1"]},
            {"lower_fen": 300000, "upper_fen": None, "rate": "0.85",
             "label": "30万元以上", "evidence_ids": ["rate-2"]},
        ],
    )
    result = calculate_reimbursement(make_input(total_cost_fen=500000), rule)
    assert result.basic_payment_fen == 273750
    assert result.personal_total_fen == 226250


def test_pre_fund_self_pay_precedes_deductible(make_input, make_rule) -> None:
    rule = make_rule(
        deductible_fen=10000,
        pre_fund_self_pay_rate="0.10",
        payment_tiers=[
            {"lower_fen": 0, "upper_fen": None, "rate": "0.70",
             "label": "全部", "evidence_ids": ["rate"]},
        ],
    )
    result = calculate_reimbursement(
        make_input(total_cost_fen=100000, full_self_pay_fen=0,
                   partial_first_self_pay_fen=0),
        rule,
    )
    assert result.pre_fund_self_pay_fen == 10000
    assert result.basic_payment_fen == 56000
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_calculator.py -v`  
Expected: FAIL because the calculator supports only one flat rate.

- [ ] **Step 3: Implement the bounded calculation pipeline**

Apply user-provided category-B self-pay, pre-fund self-pay, deductible, contiguous tiers, rate-point adjustment, and annual-limit cap in that order. Record the original rate, adjustment, effective rate, evidence IDs, and capped amount in every relevant step.

- [ ] **Step 4: Run calculator tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_calculator.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/calculator.py src/medical_insurance/models.py tests/unit/test_calculator.py
git commit -m "feat: calculate cited multi-tier reimbursement rules"
```

---

### Task 7: Province-to-City Policy Search

**Files:**
- Modify: `src/medical_insurance/search.py`
- Modify: `src/medical_insurance/models.py`
- Modify: `tests/unit/test_search.py`
- Modify: `tests/unit/test_search_intent.py`
- Modify: `tests/conftest.py`
- Modify: `src/medical_insurance/ui/runtime.py`
- Modify: `tests/integration/test_runtime_bootstrap.py`
- Modify: `tests/ui/test_search_page.py`

**Interfaces:**
- `PolicySearchService(units: Sequence[SearchUnit], regions: RegionCatalog)`.
- `search(..., region_code: str | None, ...) -> list[SearchResult]` accepts province or city selection.
- `SearchUnit.region_codes` may include the policy jurisdiction and explicitly covered child regions.

- [ ] **Step 1: Write failing search-scope tests**

```python
from medical_insurance.search import PolicySearchService


def test_city_search_includes_province_policy(region_catalog, make_search_unit) -> None:
    city = make_search_unit(region_code="440100", region_codes=["440100"])
    province = make_search_unit(region_code="440000", region_codes=["440000"])
    service = PolicySearchService([city, province], region_catalog)
    ids = {r.document_id for r in service.search("异地就医", region_code="440100")}
    assert ids == {city.document_id, province.document_id}


def test_guangdong_does_not_return_zhejiang(region_catalog, make_search_unit) -> None:
    zhejiang = make_search_unit(region_code="330000", region_codes=["330000"])
    service = PolicySearchService([zhejiang], region_catalog)
    assert service.search("异地就医", region_code="440000") == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_search.py -v`  
Expected: FAIL because search uses exact `region_code` equality.

- [ ] **Step 3: Implement hierarchy-aware filtering**

Resolve the selected code with `RegionCatalog.search_codes`, intersect with each unit's `region_codes`, and keep general policies controlled by the existing switch. Preserve BM25 and intent boosting.

- [ ] **Step 4: Run search tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_search.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/search.py src/medical_insurance/models.py tests/unit/test_search.py
git commit -m "feat: search policies across city and province scopes"
```

---

### Task 8: Safe History Storage Modes and Citation Snapshots

**Files:**
- Modify: `src/medical_insurance/config.py`
- Modify: `src/medical_insurance/history.py`
- Modify: `src/medical_insurance/models.py`
- Modify: `tests/integration/test_history.py`

**Interfaces:**
- Produces: `HistoryRecord` containing `input_json`, `result_json`, `rule_snapshot_json`, `document_snapshot_json`, `evidence_summary_json`, and `legacy_demo`.
- Produces: `SQLiteHistoryRepository.save(data, result, rule, document) -> int`.
- Produces: `SessionHistoryRepository(session_namespace: MutableMapping[str, object])` with the same save/list/delete/clear surface.
- Produces: `create_history_repository(mode: str, db_path: Path, session_namespace) -> HistoryRepositoryProtocol`; default mode is `session`.

- [ ] **Step 1: Write failing history tests**

```python
from medical_insurance.history import SessionHistoryRepository


def test_session_history_is_isolated_between_namespaces(
    make_input, make_result, make_rule, make_document
) -> None:
    alice = {}
    bob = {}
    SessionHistoryRepository(alice).save(
        make_input(), make_result(), make_rule(), make_document()
    )
    assert len(SessionHistoryRepository(alice).list_records()) == 1
    assert SessionHistoryRepository(bob).list_records() == []


def test_history_keeps_rule_and_document_snapshot(
    tmp_path, make_input, make_result, make_rule, make_document
) -> None:
    from medical_insurance.history import SQLiteHistoryRepository

    repository = SQLiteHistoryRepository(tmp_path / "history.db")
    repository.save(make_input(), make_result(), make_rule(), make_document())
    record = repository.list_records()[0]
    assert record.rule_snapshot.id == make_rule().id
    assert record.document_snapshot.id == make_document().id
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_history.py -v`  
Expected: FAIL because only the shared SQLite repository exists.

- [ ] **Step 3: Implement both history repositories**

Use `session_namespace.setdefault("medical_insurance_history", [])` for session records. SQLite writes snapshots transactionally. Read legacy rows without snapshots and set `legacy_demo=True` when the rule ID or input starts with `demo-`/`DEMO-`.

- [ ] **Step 4: Run history tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_history.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/medical_insurance/config.py src/medical_insurance/history.py src/medical_insurance/models.py tests/integration/test_history.py
git commit -m "feat: isolate public history and snapshot rule evidence"
```

---

### Task 9: Calculation UI States and Evidence Display

**Files:**
- Modify: `pages/2_报销测算.py`
- Modify: `src/medical_insurance/report_excel.py`
- Modify: `tests/ui/test_calculation_page.py`
- Modify: `tests/unit/test_report_excel.py`

**Interfaces:**
- Consumes: `RegionCatalog`, `RuleMatchStatus`, `match_policy_rule`, `HistoryRecord`.
- Produces UI behavior for `可计算`, `条件不足`, `暂无规则`, `仅可检索`, and `规则已失效`.
- Excel sheets become `测算结果`, `计算过程`, `政策依据`, `规则缺口`.

- [ ] **Step 1: Write failing page tests**

```python
def test_condition_insufficient_hides_result_and_shows_missing_field(app) -> None:
    app.selectbox(key="insured_region_code").select("320100（南京市）")
    app.date_input(key="settlement_date").set_value("2026-12-05")
    app.button(key="calculate").click().run(timeout=10)
    assert "条件不足" in app.warning[0].value
    visible_text = "\n".join(block.value for block in app.markdown)
    assert "payment_tiers[0].rate" in visible_text
    assert "基本医保基金估算支付" not in "".join(
        block.value for block in app.markdown
    )


def test_public_history_notice_is_visible(app) -> None:
    info_text = "\n".join(block.value for block in app.info)
    assert "刷新后可能丢失" in info_text
```

- [ ] **Step 2: Run page tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/ui/test_calculation_page.py -v`  
Expected: FAIL because the page still defaults to `DEMO-A`/`DEMO-B`.

- [ ] **Step 3: Replace the form and result rendering**

Load cities from `RegionCatalog`, show the legal covered treatment cities, use the new input enum names, instantiate `create_history_repository`, and render evidence cards plus each tier's original/adjusted/effective rate. Do not render a result or download control in non-computable states.

- [ ] **Step 4: Run page and export tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/ui/test_calculation_page.py tests/unit/test_report_excel.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add pages/2_报销测算.py src/medical_insurance/report_excel.py tests/ui/test_calculation_page.py tests/unit/test_report_excel.py
git commit -m "feat: show cited calculation states and safe history"
```

---

### Task 10: Policy Search UI with Province and City Filters

**Files:**
- Modify: `pages/1_政策检索.py`
- Modify: `tests/ui/test_search_page.py`

**Interfaces:**
- Consumes: `RegionCatalog.search_codes`.
- Shows search scope labels `城市政策`, `省级政策`, and `国家通用政策`.
- Shows rule coverage label `可测算`, `条件不足`, or `仅可检索`.

- [ ] **Step 1: Write failing page test**

```python
def test_guangdong_search_offers_guangzhou_and_policy_scope(monkeypatch) -> None:
    # Build the AppTest with a Guangdong province policy and Guangzhou city rule.
    assert any(option == "广东省" for option in app.selectbox("省级地区").options)
    assert any(option == "广州市" for option in app.selectbox("城市（可选）").options)
    assert "省级政策" in "".join(block.value for block in app.markdown)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/ui/test_search_page.py -v`  
Expected: FAIL because the page has only one flat region selector.

- [ ] **Step 3: Implement the cascading selectors and coverage labels**

Keep query parameters stable for carry-over links. When only a province is selected, do not offer a calculation button.

- [ ] **Step 4: Run search page tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/ui/test_search_page.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add pages/1_政策检索.py tests/ui/test_search_page.py
git commit -m "feat: add province and city policy search"
```

---

### Task 11: Municipality Data Packages

**Files:**
- Create: `data/catalog/coverage.json`
- Create: `data/policies/beijing-*.json`
- Create: `data/policies/shanghai-*.json`
- Create: `data/policies/tianjin-*.json`
- Create: `data/policies/chongqing-*.json`
- Create: `data/rules/beijing-*.json`
- Create: `data/rules/shanghai-*.json`
- Create: `data/rules/tianjin-*.json`
- Create: `data/rules/chongqing-*.json`
- Create: `tests/integration/test_official_data.py`

**Interfaces:**
- Produces at least one official searchable cross-province direct-settlement policy per municipality.
- Produces at least one complete, officially cited reimbursement rule per municipality, or a `RuleGap` if the exact required combination cannot be verified.
- Produces one hand-calculated acceptance case per computable rule.

- [ ] **Step 1: Write failing official-data tests**

```python
import pytest

from medical_insurance.policy_loader import load_policy_package


@pytest.mark.parametrize("region_code", ["110000", "120000", "310000", "500000"])
def test_municipality_has_searchable_official_policy(region_code: str) -> None:
    package = load_policy_package("data/policies", "data/rules")
    docs = [d for d in package.documents if region_code in d.region_codes]
    assert docs
    assert all(d.source_url.startswith(("https://", "http://")) for d in docs)


def test_coverage_marks_every_municipality_as_computable_or_gapped() -> None:
    package = load_policy_package("data/policies", "data/rules")
    coverage = {
        item["region_code"]: item
        for item in json.loads(
            Path("data/catalog/coverage.json").read_text(encoding="utf-8")
        )["regions"]
    }
    municipality_codes = {"110000", "120000", "310000", "500000"}
    for region_code in municipality_codes:
        item = coverage[region_code]
        rules = [rule for rule in package.rules if rule.region_code == region_code]
        gaps = [
            gap for gap in package.rule_gaps if gap.region_code == region_code
        ]
        assert item["status"] in {"computable", "gap"}
        if item["status"] == "computable":
            assert rules
            assert not gaps
            for rule in rules:
                supported = {
                    field
                    for evidence in rule.evidence
                    for field in evidence.supports
                }
                assert "deductible_fen" in supported
                assert any(
                    field.startswith("payment_tiers[") for field in supported
                )
        else:
            assert gaps
            assert not rules
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_official_data.py -k municipality -v`  
Expected: FAIL because the municipality packages do not exist.

- [ ] **Step 3: Curate the four municipality packages from official sources**

For each rule, record the official source, dates, applicability, each field's anchor, derivation, checker, and checked date. If a municipality cannot support the exact example combination, add the corresponding `RuleGap` and change the parametrized computable case to a verified combination; do not invent values to satisfy the test.

- [ ] **Step 4: Run municipality data tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_official_data.py -k municipality -v`  
Expected: PASS, with every computable rule backed by complete evidence and every uncovered case recorded as a gap.

- [ ] **Step 5: Commit**

```powershell
git add data/catalog/coverage.json data/policies data/rules tests/integration/test_official_data.py
git commit -m "data: add cited municipality policy rules"
```

---

### Task 12: Guangdong, Jiangsu, Heilongjiang, Shaanxi, and Zhejiang Data Packages

**Files:**
- Create: `data/policies/guangdong-*.json`
- Create: `data/policies/jiangsu-*.json`
- Create: `data/policies/heilongjiang-*.json`
- Create: `data/policies/shaanxi-*.json`
- Create: `data/policies/zhejiang-*.json`
- Create: `data/rules/guangzhou-*.json`
- Create: `data/rules/nanjing-*.json`
- Create: `data/rules/harbin-*.json`
- Create: `data/rules/xian-*.json`
- Create: `data/rules/hangzhou-*.json`
- Modify: `data/catalog/coverage.json`
- Modify: `tests/integration/test_official_data.py`

**Interfaces:**
- Province policies are searchable by province and by their curated child city.
- Calculation rules use the child-city code (`440100`, `320100`, `230100`, `610100`, `330100`), never a province code as a proxy.
- Each computing case has a checked official source and a hand-calculation test.

- [ ] **Step 1: Write failing province/city tests**

```python
@pytest.mark.parametrize(
    ("province_code", "city_code"),
    [
        ("440000", "440100"),
        ("320000", "320100"),
        ("230000", "230100"),
        ("610000", "610100"),
        ("330000", "330100"),
    ],
)
def test_city_inherits_searchable_province_policy(
    province_code: str, city_code: str
) -> None:
    package = load_policy_package("data/policies", "data/rules")
    assert any(province_code in document.region_codes for document in package.documents)
    assert any(rule.region_code == city_code for rule in package.rules) or any(
        gap.region_code == city_code for gap in package.rule_gaps
    )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_official_data.py -k province -v`  
Expected: FAIL because the new city packages do not exist.

- [ ] **Step 3: Curate the five provincial packages and city rules**

Retain the existing verified Zhejiang official document, but add the Hangzhou city rule only if its official conditions and amounts can be verified. Use `RuleGap` for conditions that cannot be established from official text. Record every card in `coverage.json`.

- [ ] **Step 4: Run the data tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_official_data.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add data/catalog/coverage.json data/policies data/rules tests/integration/test_official_data.py
git commit -m "data: add cited provincial and city policy rules"
```

---

### Task 13: Remove Fictional Product Data and Migrate History

**Files:**
- Delete: `data/policies/fictional_demo_benefits.json`
- Delete: `data/policies/fictional_demo_filing.json`
- Delete: `data/policies/fictional_demo_settlement.json`
- Delete: `data/rules/fictional_demo_cap.json`
- Delete: `data/rules/fictional_demo_long_term.json`
- Delete: `data/rules/fictional_demo_no_filing.json`
- Modify: `data/policies/metadata.json`
- Modify: `scripts/import_policy_package.py`
- Modify: `tests/integration/test_demo_scenarios.py`
- Modify: `tests/integration/test_full_chain.py`

**Interfaces:**
- Product import rejects any fictional issuer or `DEMO-` region.
- Tests that need fictional organizations use local test fixtures, never `data/`.
- The import command outputs policies, regions, complete rules, gaps, and data-check date.

- [ ] **Step 1: Write a failing product-data test**

```python
from pathlib import Path


def test_product_data_contains_no_fictional_regions_or_issuers() -> None:
    contents = "\n".join(
        path.read_text(encoding="utf-8")
        for path in Path("data").rglob("*.json")
        if "tests" not in path.parts
    )
    assert "DEMO-A" not in contents
    assert "DEMO-B" not in contents
    assert "虚构演示" not in contents
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_full_chain.py::test_product_data_contains_no_fictional_regions_or_issuers -v`  
Expected: FAIL while fictional JSON remains.

- [ ] **Step 3: Remove product fixtures and migrate the real package**

Update manifest regions to exactly the nine province/municipality codes plus curated city codes. Import into `data/insurance.db`; keep an untouched legacy SQLite backup outside the submission package, and do not treat that backup as current policy data.

- [ ] **Step 4: Run import and regression tests**

Run: `.\.venv\Scripts\python.exe scripts\import_policy_package.py --db data\insurance.db`  
Expected: import summary reports nonzero official documents and rules and no fictional entries.

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_full_chain.py tests/integration/test_demo_scenarios.py -v`  
Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add -A data/policies data/rules scripts/import_policy_package.py tests/integration
git commit -m "data: remove fictional regions from product"
```

---

### Task 14: Documentation, Deployment Configuration, and Full Verification

**Files:**
- Modify: `README.md`
- Modify: `.streamlit/config.toml`
- Modify: `docs/demo-script.md`
- Modify: `tests/course/test_submission_package.py`

**Interfaces:**
- README explains `MEDICAL_INSURANCE_HISTORY_MODE=session` for public and `=local` for single-machine use.
- README lists the nine regions, calculation coverage, rule sources, privacy boundaries, and reproducible commands.
- Public deployment gates: package import succeeds, full test suite passes, Ruff passes, no fictional data, and a real rule plus a `RuleGap` scenario have been manually exercised.

- [ ] **Step 1: Write failing documentation checks**

```python
def test_readme_explains_history_and_rule_gap_boundaries() -> None:
    text = Path("README.md").read_text(encoding="utf-8")
    assert "MEDICAL_INSURANCE_HISTORY_MODE" in text
    assert "条件不足" in text
    assert "不代表最终结算结果" in text
```

- [ ] **Step 2: Run the check to verify it fails**

Run: `.\.venv\Scripts\python.exe -m pytest tests/course/test_submission_package.py -v`  
Expected: FAIL because the old README still describes fictional calculation.

- [ ] **Step 3: Update docs and verify the whole branch**

Replace the old screenshots/demo script references to `DEMO-A`/`DEMO-B`. Document the source audit fields and how to add a city without guessing missing values.

- [ ] **Step 4: Run all quality gates**

Run: `.\.venv\Scripts\python.exe -m pytest -v`  
Expected: all tests pass.

Run: `.\.venv\Scripts\python.exe -m ruff check .`  
Expected: no findings.

Run: `.\.venv\Scripts\python.exe -m pytest --cov=medical_insurance --cov-report=term-missing`  
Expected: no untested critical rule, matcher, calculator, or history branch.

- [ ] **Step 5: Commit**

```powershell
git add README.md .streamlit/config.toml docs/demo-script.md tests/course/test_submission_package.py
git commit -m "docs: document real-rule coverage and public privacy mode"
```

---

## Sequential Dependency

The hospital recommendation subsystem is planned separately in
`docs/superpowers/plans/2026-12-05-hospital-recommendation.md`. Execute this
plan first; the hospital plan consumes `PolicyDocument` citations, region
catalog, session history policy, and public deployment conventions established
here.
