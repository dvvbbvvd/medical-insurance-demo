from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.history import HistoryRepository
from medical_insurance.report_excel import build_calculation_workbook
from medical_insurance.rules import match_policy_rule


def test_full_chain_search_calculate_export_and_history(
    tmp_path: Path,
    runtime_services,
) -> None:
    question = "异地就医备案要准备什么"
    prediction = runtime_services.classifier.classify(question)
    results = runtime_services.search.search(
        question,
        intent_preference=prediction,
    )

    assert prediction.method == "keyword"
    assert any(result.policy_type.value == "filing" for result in results)

    data = runtime_services.calculation_input
    matched = match_policy_rule(data, runtime_services.repository.list_rules())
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
