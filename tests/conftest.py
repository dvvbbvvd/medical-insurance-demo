import csv
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.intent_classifier import IntentClassifierService
from medical_insurance.models import (
    CalculationInput,
    IntentLabel,
    IntentSample,
    InterpretationPoint,
    PolicyDocument,
    PolicyInterpretation,
    PolicyRule,
    PolicySection,
    RuleGap,
    SearchUnit,
    SplitName,
)
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.regions import RegionCatalog
from medical_insurance.search import PolicySearchService
from medical_insurance.text_processing import normalize_text

_INTENT_QUESTIONS: dict[IntentLabel, dict[SplitName, list[str]]] = {
    IntentLabel.filing: {
        SplitName.train: [
            "异地长期居住备案需要准备哪些材料",
            "跨省转诊备案流程应该怎么办理",
            "备案类型选错后如何修改登记信息",
            "异地就医备案能否由家人代办",
        ],
        SplitName.validation: [
            "长期居住备案需要居住证明吗",
            "转诊备案可以补办吗",
        ],
        SplitName.test: [
            "临时外出备案要填写什么信息 zzzztestonlytoken",
            "备案地变化以后要重新登记吗",
        ],
    },
    IntentLabel.benefits: {
        SplitName.train: [
            "异地住院起付线是多少",
            "异地就医支付比例按什么标准计算",
            "年度限额用完后还能不能报销",
            "备案后待遇标准是否与本地相同",
        ],
        SplitName.validation: [
            "住院待遇的起付线怎么算",
            "异地就医报销金额受支付比例影响吗",
        ],
        SplitName.test: [
            "起付线和年度限额分别是什么意思",
            "居民医保异地住院待遇有多少",
        ],
    },
    IntentLabel.settlement: {
        SplitName.train: [
            "异地就医可以直接结算吗",
            "手工报销需要提交发票原件吗",
            "出院结算单丢了还能补办吗",
            "先垫付医疗费后怎么申请报销",
        ],
        SplitName.validation: [
            "直接结算需要带社保卡吗",
            "发票和结算单有什么用途",
        ],
        SplitName.test: [
            "手工报销材料应该交给哪个窗口",
            "出院时没有直接结算怎么办",
        ],
    },
    IntentLabel.directory: {
        SplitName.train: [
            "这个药在医保目录里面吗",
            "诊疗项目是否属于医保支付范围",
            "医用耗材的目录编码怎么查",
            "甲类和乙类药品有什么区别",
        ],
        SplitName.validation: [
            "医保目录里的药品如何查询",
            "乙类耗材先自付多少",
        ],
        SplitName.test: [
            "目录外的诊疗项目能报销吗",
            "甲类药品和目录范围有什么关系",
        ],
    },
    IntentLabel.emergency: {
        SplitName.train: [
            "突发疾病需要急诊抢救怎么办",
            "异地急救费用可以先就医吗",
            "急诊没有提前备案能结算吗",
            "抢救期间家属要补办什么手续",
        ],
        SplitName.validation: [
            "急诊留观以后去哪里报销",
            "突发急诊来不及备案怎么办",
        ],
        SplitName.test: [
            "急救住院费用需要补办备案吗",
            "抢救费用能不能直接结算",
        ],
    },
    IntentLabel.other: {
        SplitName.train: [
            "你好请介绍一下你自己",
            "今天天气怎么样",
            "帮我算一道加法题",
            "营业时间是几点",
        ],
        SplitName.validation: [
            "你是谁",
            "给我讲个笑话",
        ],
        SplitName.test: [
            "身份信息应该如何填写",
            "你能提供离线服务吗",
        ],
    },
}


@pytest.fixture
def valid_intent_splits() -> tuple[
    list[IntentSample], list[IntentSample], list[IntentSample]
]:
    splits = {
        split: [
            IntentSample(
                sample_id=f"{label.value}-{split.value}-{index:02d}",
                question=question,
                normalized_question=normalize_text(question),
                template_key=f"{label.value}-{split.value}-{index:02d}",
                intent_label=label,
                label_note="测试用课程演示标注",
                source="course_demo",
                annotator="A",
                reviewed=True,
                split=split,
            )
            for label in IntentLabel
            for index, question in enumerate(_INTENT_QUESTIONS[label][split])
        ]
        for split in SplitName
    }
    return splits[SplitName.train], splits[SplitName.validation], splits[SplitName.test]


@pytest.fixture
def underfilled_csv(tmp_path: Path) -> Path:
    path = tmp_path / "underfilled.csv"
    fieldnames = [
        "sample_id",
        "question",
        "template_key",
        "intent_label",
        "label_note",
        "source",
        "annotator",
        "reviewed",
    ]
    labels = ["filing", "benefits", "settlement", "directory", "emergency", "other"]
    rows: list[dict[str, object]] = []
    for label in labels:
        count = 19 if label == "filing" else 20
        for index in range(count):
            rows.append(
                {
                    "sample_id": f"{label}-{index:03d}",
                    "question": f"{label} 课程演示问题 {index}",
                    "template_key": f"{label}-template-{index}",
                    "intent_label": label,
                    "label_note": "课程演示标注",
                    "source": "course_demo",
                    "annotator": "A",
                    "reviewed": "true",
                }
            )
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture
def make_input() -> Callable[..., CalculationInput]:
    def factory(**overrides: object) -> CalculationInput:
        values: dict[str, object] = {
            "insured_region_code": "DEMO-A",
            "treatment_region_code": "DEMO-B",
            "insurance_type": "employee",
            "person_category": "active_employee",
            "filing_type": "long_term",
            "hospital_level": "secondary",
            "settlement_date": "2026-11-29",
            "total_cost_fen": 100_000,
            "full_self_pay_fen": 10_000,
            "partial_first_self_pay_fen": 5_000,
            "remaining_cap_fen": None,
        }
        values.update(overrides)
        return CalculationInput.model_validate(values)

    return factory


@pytest.fixture
def make_rule() -> Callable[..., PolicyRule]:
    def factory(**overrides: object) -> PolicyRule:
        values: dict[str, object] = {
            "id": "rule-long-term-secondary",
            "source_document_id": "demo-filing",
            "source_anchor": "filing-long-term",
            "insured_region_code": "DEMO-A",
            "treatment_region_code": "DEMO-B",
            "insurance_type": "employee",
            "person_category": "active_employee",
            "filing_type": "long_term",
            "hospital_level": "secondary",
            "deductible_fen": 50_000,
            "reimbursement_rate": "0.70",
            "annual_cap_fen": None,
            "effective_from": "2026-01-01",
            "effective_to": None,
            "version": "1.0.0",
            "region_code": "440100",
            "notes": "虚构演示规则",
        }
        values.update(overrides)
        return PolicyRule.model_validate(values)

    return factory


@pytest.fixture
def make_gap() -> Callable[..., RuleGap]:
    def factory(**overrides: object) -> RuleGap:
        values: dict[str, object] = {
            "region_code": "440100",
            "policy_document_ids": ["demo-filing"],
            "missing_fields": ["deductible_fen"],
            "missing_conditions": [],
            "explanation": "政策正文尚未公布该项完整计算参数。",
        }
        values.update(overrides)
        return RuleGap.model_validate(values)

    return factory


@pytest.fixture
def region_catalog() -> RegionCatalog:
    return RegionCatalog.from_file(Path("data/catalog/regions.json"))


@pytest.fixture
def make_document() -> Callable[..., PolicyDocument]:
    def factory(**overrides: object) -> PolicyDocument:
        empty_interpretation = bool(overrides.pop("empty_interpretation", False))
        values: dict[str, object] = {
            "id": "demo-filing",
            "title": "虚构演示异地就医备案政策",
            "document_number": "虚构演示〔2026〕1号",
            "issuer": "虚构演示医保管理部门",
            "published_at": "2026-01-01",
            "effective_from": "2026-01-01",
            "effective_to": None,
            "region_code": "DEMO-A",
            "region_name": "演示参保地甲",
            "region_role": "insured",
            "policy_type": "filing",
            "source_url": "https://example.invalid/demo-filing",
            "retrieved_at": "2026-11-29",
            "version": "1.0.0",
            "tags": ["异地就医", "备案"],
            "summary": "用于课程演示的虚构备案政策。",
            "sections": [
                PolicySection(
                    heading="长期备案",
                    text="异地长期居住人员可办理长期备案，具体材料以演示政策为准。",
                    anchor="filing-long-term",
                )
            ],
            "interpretation": PolicyInterpretation(
                applicable_conditions=[
                    InterpretationPoint(
                        text="异地长期居住人员适用。",
                        anchor="filing-long-term",
                    )
                ],
                filing_tips=[],
                benefit_points=[],
                cautions=[],
            ),
        }
        if empty_interpretation:
            values["interpretation"] = PolicyInterpretation()
        values.update(overrides)
        return PolicyDocument.model_validate(values)

    return factory


@pytest.fixture
def make_result_bundle(
    make_input: Callable[..., CalculationInput],
    make_rule: Callable[..., PolicyRule],
    make_document: Callable[..., PolicyDocument],
):
    def factory():
        data = make_input()
        rule = make_rule()
        result = calculate_reimbursement(data, rule)
        document = make_document()
        return data, result, rule, document

    return factory


@pytest.fixture
def make_result(
    make_input: Callable[..., CalculationInput],
    make_rule: Callable[..., PolicyRule],
):
    def factory(**overrides: object):
        return calculate_reimbursement(make_input(), make_rule(**overrides))

    return factory


@pytest.fixture
def make_search_units() -> Callable[[], list[SearchUnit]]:
    def factory() -> list[SearchUnit]:
        common = {
            "document_number": "虚构演示〔2026〕1号",
            "issuer": "虚构演示医保政策编写组",
            "published_at": "2026-01-10",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
            "source_url": "",
            "version": "1.0.0",
            "summary": "检索测试用虚构政策。",
        }
        return [
            SearchUnit.model_validate(
                {
                    **common,
                    "document_id": "insured-policy",
                    "document_title": "参保地备案与起付标准",
                    "region_code": "DEMO-A",
                    "region_name": "演示参保地 A",
                    "region_role": "insured",
                    "policy_type": "filing",
                    "tags": ["异地备案", "起付标准"],
                    "heading": "备案待遇",
                    "text": "办理异地长期备案后，起付线为虚构演示金额，支付比例按备案类型确定。",
                    "anchor": "insured-deductible",
                }
            ),
            SearchUnit.model_validate(
                {
                    **common,
                    "document_id": "treatment-policy",
                    "document_title": "就医地结算说明",
                    "region_code": "DEMO-B",
                    "region_name": "演示就医地 B",
                    "region_role": "treatment",
                    "policy_type": "settlement",
                    "tags": ["直接结算"],
                    "heading": "结算待遇",
                    "text": "就医地直接结算同样使用起付线、支付比例和年度限额等演示参数。",
                    "anchor": "treatment-deductible",
                }
            ),
            SearchUnit.model_validate(
                {
                    **common,
                    "document_id": "general-policy",
                    "document_title": "通用急诊提示",
                    "region_code": "DEMO-A",
                    "region_name": "全国通用（虚构演示）",
                    "region_role": "general",
                    "policy_type": "emergency",
                    "tags": ["急诊", "抢救"],
                    "heading": "急诊流程",
                    "text": "虚构演示中的急诊抢救应先就医后补办流程。",
                    "anchor": "general-emergency",
                }
            ),
            SearchUnit.model_validate(
                {
                    **common,
                    "document_id": "tag-only-policy",
                    "document_title": "医保目录说明",
                    "region_code": "DEMO-A",
                    "region_name": "演示参保地 A",
                    "region_role": "both",
                    "policy_type": "directory",
                    "tags": ["医保目录", "起付标准"],
                    "heading": "目录范围",
                    "text": "本段只用于核对标签加分。",
                    "anchor": "directory-tag",
                }
            ),
        ]

    return factory


@pytest.fixture
def make_search_unit() -> Callable[..., SearchUnit]:
    def factory(**overrides: object) -> SearchUnit:
        values: dict[str, object] = {
            "document_id": "hierarchy-policy",
            "document_title": "异地就医政策",
            "document_number": "测试〔2026〕1号",
            "issuer": "测试医保部门",
            "published_at": "2026-01-10",
            "effective_from": "2026-01-01",
            "effective_to": None,
            "region_code": "440100",
            "region_name": "广州市",
            "region_role": "insured",
            "policy_type": "filing",
            "source_url": "https://example.invalid/hierarchy-policy",
            "version": "1.0.0",
            "tags": ["异地就医"],
            "summary": "层级检索测试政策。",
            "heading": "适用范围",
            "text": "异地就医政策按地区适用范围执行。",
            "anchor": "applicable-region",
        }
        values.update(overrides)
        return SearchUnit.model_validate(values)

    return factory


@dataclass(frozen=True, slots=True)
class RuntimeServices:
    """端到端测试使用的真实业务服务组合。"""

    repository: PolicyRepository
    search: PolicySearchService
    classifier: IntentClassifierService
    calculation_input: CalculationInput
    regions: RegionCatalog


@pytest.fixture
def runtime_services(
    tmp_path: Path,
    make_input: Callable[..., CalculationInput],
) -> RuntimeServices:
    """装配测试夹具政策库、关键词回退分类器和默认测算输入。"""

    db_path = tmp_path / "runtime-services.db"
    package_root = Path("tests/fixtures/policy_package")
    package = load_policy_package(
        package_root / "policies",
        package_root / "rules",
    )
    repository = PolicyRepository(db_path)
    repository.import_package(package)
    regions = RegionCatalog.from_file(Path("data/catalog/regions.json"))
    return RuntimeServices(
        repository=repository,
        search=PolicySearchService(
            repository.list_search_units(),
            regions,
        ),
        classifier=IntentClassifierService(tmp_path / "missing-model.joblib"),
        calculation_input=make_input(
            insured_region_code="440100",
            treatment_region_code="320100",
            filing_type="referral",
            hospital_level="tertiary",
            settlement_date="2026-12-05",
            total_cost_fen=1_000_000,
        ),
        regions=regions,
    )
