from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.history import HistoryRepository
from medical_insurance.report_excel import build_calculation_workbook
from medical_insurance.rules import match_policy_rule


def test_product_data_contains_no_fictional_regions_or_issuers() -> None:
    contents = "\n".join(
        path.read_text(encoding="utf-8")
        for path in Path("data").rglob("*.json")
        if "tests" not in path.parts
    )
    assert "DEMO-A" not in contents
    assert "DEMO-B" not in contents
    assert "虚构演示" not in contents


def test_full_chain_search_calculate_export_and_history(
    tmp_path: Path,
    runtime_services,
) -> None:
    question = "异地转诊直接结算怎么办理"
    prediction = runtime_services.classifier.classify(question)
    results = runtime_services.search.search(
        question,
        intent_preference=prediction,
    )

    assert prediction.method == "keyword"
    assert any(result.policy_type.value == "settlement" for result in results)

    data = runtime_services.calculation_input
    matched = match_policy_rule(
        data,
        runtime_services.repository.list_rules(),
        runtime_services.repository.list_rule_gaps(),
        runtime_services.regions,
    )
    assert matched.rule is not None
    result = calculate_reimbursement(data, matched.rule)
    document = runtime_services.repository.get_document(
        matched.rule.source_document_id
    )
    assert document is not None

    workbook_bytes = build_calculation_workbook(
        data,
        result,
        matched.rule,
        document,
    )
    assert load_workbook(BytesIO(workbook_bytes)).sheetnames == [
        "测算结果",
        "计算过程",
        "政策依据",
        "规则缺口",
    ]

    history = HistoryRepository(tmp_path / "history.db")
    record_id = history.save(
        data,
        result,
        matched.rule.id,
        matched.rule.version,
    )
    record = history.list_records()[0]
    assert record.record_id == record_id
    assert record.result.basic_payment_fen == result.basic_payment_fen
    assert record.rule_id == matched.rule.id
