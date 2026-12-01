# 异地就医医保政策解读、检索与报销测算系统实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个可离线运行、可测试、可复现、适合 Python 初学者课堂展示的异地就医政策检索、意图分类、政策解读与报销测算系统。

**Architecture:** 采用单体 Streamlit 应用，按“页面层 → 服务层 → 纯业务层 → SQLite/JSON 数据层”分离。检索、意图分类、规则匹配、金额计算和 Excel 导出都能脱离 Streamlit 独立测试；模型只影响检索排序，不参与医保金额核定。

**Tech Stack:** Python 3.11+、Streamlit、Pandas、Pydantic 2、标准库 `sqlite3`/`decimal`、jieba、rank-bm25、scikit-learn、joblib、Plotly、OpenPyXL、pytest、Streamlit AppTest、Ruff、Git。

**Spec:** `docs/superpowers/specs/2026-11-29-medical-insurance-demo-design.md`

## Global Constraints

- Python 运行版本必须不低于 3.11。
- Python 模块和关键业务分支使用中文注释；测试函数与技术标识使用英文，页面错误提示使用中文。
- 应用必须能在 Windows 上按 README 离线启动；课堂演示不得依赖公网、大模型 API 或付费服务。
- 页面使用 Streamlit；业务计算代码不得导入 Streamlit。
- 所有金额在模型、计算和数据库中一律使用整数“分”；比例使用 `Decimal`，最终按 `ROUND_HALF_UP` 四舍五入到分。
- 随机种子固定为 `42`；TF-IDF 只能在训练集上拟合。
- 意图数据使用六类：`filing`、`benefits`、`settlement`、`directory`、`emergency`、`other`。
- 意图训练/验证/测试固定为 60%/20%/20%，同一近重复组不得跨划分，测试集只能在模型冻结后评估一次。
- 目标指标为测试集 accuracy ≥ 0.75、macro-F1 ≥ 0.70、macro-F1 不低于关键词基线、五个核心类至少四类 recall ≥ 0.60；未达到时保留真实结果并分析，不得修改测试数据迎合指标。
- 模型置信度低于 `0.55`、预测为 `other`、使用关键词回退或用户手动选择类型时，不得对检索结果做类型加权。
- 模型预测只对已有 BM25 关键词证据的结果乘 `1.15`，不得把无关键词命中的政策加入结果。
- 用户手动选择政策类型时执行硬过滤，并优先于模型预测。
- 真实政策必须有官方来源、发布日期和生效日期；开发阶段若使用虚构政策，必须明确标注“虚构演示”，不得冒用真实机构。
- 历史记录只保存在本机 SQLite，不保存姓名、身份证、手机号、病历号或检索问题正文。
- 所有用户可见结论必须同时展示课程演示免责声明，不把估算值称为正式报销结论。

## Review Focus

1. **金额输入**：空值、负数、超过两位小数或两类自付合计超过总费用时，必须在字段层拒绝，页面不得生成结果卡。
2. **日期边界**：结算日等于起付规则生效日时必须有效，等于失效日时必须无效；同日多版本必须稳定选出版本。
3. **检索证据**：模型不得加入没有关键词命中的政策，也不得在低置信度、`other`、关键词回退或手动类型下改变基础排名。
4. **模型故障**：模型缺失、损坏、格式版本不符或输出未知标签时，检索必须继续使用关键词回退并显示提示。
5. **数据泄漏**：完全重复问题和相同 `template_key` 的近重复样本不得跨训练、验证、测试集。

---

## 文件结构

```text
.
├─ app.py                              # 首页、免责声明、政策包元数据
├─ pages/
│  ├─ 1_政策检索.py                    # 检索、意图识别、结果解释、政策详情
│  ├─ 2_报销测算.py                    # 表单、规则匹配、计算、图表、Excel
│  └─ 3_测算记录.py                    # 匿名历史查看和删除
├─ src/medical_insurance/
│  ├─ __init__.py                      # 包版本与公开版本常量
│  ├─ config.py                        # 路径、免责声明、阈值和标签常量
│  ├─ models.py                        # Pydantic 领域模型与受控枚举
│  ├─ policy_loader.py                 # JSON 加载与政策包交叉校验
│  ├─ database.py                      # SQLite 连接、DDL 和事务辅助
│  ├─ policy_repository.py             # 政策包原子导入、文档/段落/规则读取
│  ├─ text_processing.py               # 规范化、同义词、停用词与分词
│  ├─ search.py                        # BM25、过滤、解释和意图加权
│  ├─ intent_labels.py                 # 标签顺序、中文名称和基线词表
│  ├─ intent_baseline.py               # 可复现关键词分类器
│  ├─ intent_data.py                   # CSV 校验、清洗、分组与固定划分
│  ├─ model_training.py                # Pipeline 构建、调参、评估和产物
│  ├─ intent_classifier.py             # 模型加载、手动纠正和故障回退
│  ├─ rules.py                         # 规则筛选、日期边界和版本选择
│  ├─ calculator.py                    # 纯函数报销计算
│  ├─ interpretation.py                # 四段模板化政策解读
│  ├─ report_excel.py                  # 三工作表 Excel 测算单
│  ├─ history.py                       # 匿名历史快照读写
│  └─ ui/
│     ├─ runtime.py                    # 页面级资源装配和空库提示
│     ├─ formatting.py                 # 元/分转换、中文格式和标签
│     └─ charts.py                     # 费用构成 Plotly 图
├─ data/
│  ├─ policies/
│  │  ├─ metadata.json                # 政策包名称、版本、地区和数据性质
│  │  └─ *.json                       # 每份政策一个 UTF-8 文件
│  ├─ rules/*.json                     # 可计算规则
│  └─ intents/
│     ├─ raw/questions.csv             # 原始人工标注问题
│     └─ processed/questions.csv       # 清洗、分组和固定划分后的问题
├─ models/intent_classifier.joblib     # 可重建模型包
├─ artifacts/intent/                   # 指标、分类报告、混淆矩阵和错误样例
├─ scripts/
│  ├─ import_policy_package.py         # 导入政策包
│  ├─ prepare_intent_data.py           # 生成清洗与固定划分数据
│  ├─ train_intent_model.py            # 训练、冻结并评估模型
│  └─ package_submission.py            # 生成课程提交压缩包
├─ tests/
│  ├─ conftest.py                       # 各任务逐步补充的共享工厂夹具
│  ├─ unit/
│  ├─ integration/
│  ├─ ui/
│  ├─ course/
│  └─ fixtures/
├─ docs/
│  ├─ data-dictionary.md
│  ├─ demo-script.md
│  └─ course-checklist.md
├─ deliverables/
│  ├─ research-report/研究报告.md
│  ├─ presentation/课程答辩.pptx
│  ├─ presentation/答辩视频.mp4
│  └─ submission-manifest.md
├─ pyproject.toml
├─ requirements-lock.txt
├─ README.md
└─ .gitignore
```

`data/demo.db`、虚拟环境、缓存、模型临时文件和提交压缩包均为可重建产物，不提交 Git。JSON 政策、原始/处理后意图数据、训练脚本和评估产物共同构成可复现事实来源。

---

### Task 1: 项目脚手架、配置与领域契约

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `src/medical_insurance/__init__.py`
- Create: `src/medical_insurance/config.py`
- Create: `src/medical_insurance/models.py`
- Create: `tests/conftest.py`
- Test: `tests/unit/test_models.py`

**Interfaces:**
- Consumes: 无。
- Produces: `PolicyType`、`IntentLabel`、`RegionRole`、`InsuranceType`、`PersonCategory`、`FilingType`、`HospitalLevel`、`SplitName` 等 `str, Enum`。
- Produces: `PolicyDocument`、`PolicySection`、`InterpretationPoint`、`PolicyInterpretation`、`PolicyRule`、`PolicyPackageManifest`、`PolicyPackage`、`PolicyPackageInfo`、`SearchUnit`、`CalculationInput`、`CalculationStep`、`CalculationResult`、`IntentSample`、`IntentPrediction`。
- Produces: `config.DEMO_DISCLAIMER`、`DEFAULT_DB_PATH`、`DEFAULT_MODEL_PATH`、`RANDOM_STATE=42`、`MIN_INTENT_CONFIDENCE=0.55`、`INTENT_BOOST=1.15`、`POLICY_TYPE_LABELS`。
- Produces: `tests/conftest.py` 的 `make_input(**overrides)`、`make_rule(**overrides)`、`make_document(**overrides)` 工厂夹具；默认 ID 固定，允许测试按字段覆盖。

- [ ] **Step 1: 写失败测试，固定枚举、金额边界和比例校验**

```python
import pytest
from pydantic import ValidationError

from medical_insurance.models import CalculationInput, PolicyRule


def test_calculation_input_rejects_negative_and_inconsistent_amounts() -> None:
    base = dict(
        insured_region_code="DEMO-A",
        treatment_region_code="DEMO-B",
        insurance_type="employee",
        person_category="active_employee",
        filing_type="long_term",
        hospital_level="secondary",
        settlement_date="2026-11-29",
        total_cost_fen=100,
        full_self_pay_fen=70,
        partial_first_self_pay_fen=40,
        remaining_cap_fen=None,
    )
    with pytest.raises(ValidationError):
        CalculationInput(**base)
    with pytest.raises(ValidationError):
        CalculationInput(**{**base, "full_self_pay_fen": -1})


def test_policy_rule_rejects_rate_outside_zero_to_one() -> None:
    with pytest.raises(ValidationError):
        PolicyRule.model_validate(
            {
                "id": "r1",
                "source_document_id": "d1",
                "source_anchor": "a1",
                "insured_region_code": "DEMO-A",
                "treatment_region_code": "DEMO-B",
                "insurance_type": "employee",
                "person_category": "active_employee",
                "filing_type": "long_term",
                "hospital_level": "secondary",
                "deductible_fen": 50000,
                "reimbursement_rate": "1.01",
                "annual_cap_fen": None,
                "effective_from": "2026-01-01",
                "effective_to": None,
                "version": "1.0.0",
                "notes": "",
            }
        )
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_models.py -v`

Expected: FAIL；`medical_insurance.models` 尚不存在。

- [ ] **Step 3: 实现配置与 Pydantic 模型**

`CalculationInput` 使用 `model_validator(mode="after")` 同时校验所有金额非负、`full_self_pay_fen + partial_first_self_pay_fen <= total_cost_fen`、`remaining_cap_fen` 为空或非负。`PolicyRule` 校验 `0 <= reimbursement_rate <= Decimal("1")`。所有枚举值使用设计文档中的稳定英文值，中文只放在 `POLICY_TYPE_LABELS` 等显示映射中。

- [ ] **Step 4: 运行模型测试、静态检查和完整测试**

Run: `python -m pytest tests/unit/test_models.py -v`

Expected: PASS。

Run: `python -m ruff check src/medical_insurance tests/unit/test_models.py`

Expected: `All checks passed!`。

- [ ] **Step 5: 提交**

```bash
git add pyproject.toml .gitignore src/medical_insurance/__init__.py src/medical_insurance/config.py src/medical_insurance/models.py tests/conftest.py tests/unit/test_models.py
git commit -m "feat: add project scaffold and domain models"
```

如果 Git 提示缺少 `user.email`，停止并要求用户提供课程邮箱；不得编造个人邮箱。

### Task 2: 政策 JSON、规则 JSON 与交叉校验

**Files:**
- Create: `src/medical_insurance/policy_loader.py`
- Create: `data/policies/metadata.json`
- Create: `data/policies/fictional_demo_filing.json`
- Create: `data/policies/fictional_demo_benefits.json`
- Create: `data/policies/fictional_demo_settlement.json`
- Create: `data/rules/fictional_demo_long_term.json`
- Create: `data/rules/fictional_demo_no_filing.json`
- Create: `data/rules/fictional_demo_cap.json`
- Test: `tests/unit/test_policy_loader.py`
- Test fixture: `tests/fixtures/policy_package/`

**Interfaces:**
- Consumes: Task 1 的 `PolicyDocument`、`PolicyRule`、`PolicyPackageManifest`。
- Produces: `load_policy_package(policy_dir: Path, rules_dir: Path) -> PolicyPackage`。
- Produces: `validate_policy_package(package: PolicyPackage) -> None`。

开发数据固定为明确标注的虚构演示包，地区代码使用 `DEMO-A`/`DEMO-B`，发布机构统一以“虚构演示”开头，不使用真实机构名称。政策包至少覆盖长期备案、未备案和年度限额三组场景，并为三个政策文件提供规则。

- [ ] **Step 1: 写失败测试，固定 anchor 追溯、唯一 ID 和引用完整性**

```python
from pathlib import Path
import pytest

from medical_insurance.policy_loader import load_policy_package


def test_demo_package_loads_three_documents_and_rules() -> None:
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    assert len(package.documents) >= 3
    assert len(package.rules) >= 3
    assert package.manifest.source_kind == "fictional_demo"


def test_rule_with_unknown_anchor_is_rejected(tmp_path: Path) -> None:
    import json
    import shutil

    policies = tmp_path / "policies"
    rules = tmp_path / "rules"
    shutil.copytree(Path("tests/fixtures/policy_package/policies"), policies)
    shutil.copytree(Path("tests/fixtures/policy_package/rules"), rules)
    broken = rules / "broken.json"
    broken.write_text(
        json.dumps(
            {
                "id": "broken-rule",
                "source_document_id": "demo-filing",
                "source_anchor": "missing-anchor",
                "insured_region_code": "DEMO-A",
                "treatment_region_code": "DEMO-B",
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
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_policy_loader.py -v`

Expected: FAIL；加载器不存在。

- [ ] **Step 3: 实现政策包加载和交叉校验**

逐文件调用 `TypeAdapter(list[PolicyRule]).validate_json()` 或 `PolicyRule.model_validate_json()`；错误信息增加文件名。校验文档 ID、规则 ID 唯一，区域和日期合法，规则引用的文档与 anchor 存在，interpretation 的全部 anchor 存在，且 `fictional_demo` 中的发布机构明确标注虚构。任一条失败时整体不返回部分 `PolicyPackage`。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_policy_loader.py -v`

Expected: PASS，包括现有三份文档和三组规则的完整性检查。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/policy_loader.py data/policies data/rules tests/unit/test_policy_loader.py tests/fixtures/policy_package
git commit -m "feat: validate and load policy package"
```

### Task 3: SQLite 数据层与政策仓库

**Files:**
- Create: `src/medical_insurance/database.py`
- Create: `src/medical_insurance/policy_repository.py`
- Create: `scripts/import_policy_package.py`
- Test: `tests/integration/test_policy_repository.py`

**Interfaces:**
- Consumes: Task 2 的 `load_policy_package(...) -> PolicyPackage`。
- Produces: `connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection`。
- Produces: `initialize_database(db_path: Path = DEFAULT_DB_PATH) -> None`。
- Produces: `PolicyRepository(db_path: Path)`，方法为 `import_package(package: PolicyPackage) -> ImportSummary`、`get_document(document_id: str) -> PolicyDocument | None`、`list_search_units() -> list[SearchUnit]`、`list_rules() -> list[PolicyRule]`、`get_package_info() -> PolicyPackageInfo | None`。

- [ ] **Step 1: 写失败测试，固定导入、读取和原子替换**

```python
from pathlib import Path

from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository


def test_imported_package_can_be_read_back(tmp_path: Path) -> None:
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    repo = PolicyRepository(tmp_path / "demo.db")
    summary = repo.import_package(package)
    assert summary.document_count == len(package.documents)
    assert summary.rule_count == len(package.rules)
    assert len(repo.list_search_units()) >= len(package.documents)
    assert repo.get_package_info().version == package.manifest.version


def test_second_import_replaces_package_without_losing_sections(tmp_path: Path) -> None:
    from medical_insurance.policy_loader import load_policy_package

    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    repo = PolicyRepository(tmp_path / "demo.db")
    repo.import_package(package)
    first_counts = (
        len(repo.list_search_units()),
        len(repo.list_rules()),
    )
    repo.import_package(package)
    second_counts = (
        len(repo.list_search_units()),
        len(repo.list_rules()),
    )
    assert second_counts == first_counts
    assert repo.get_package_info().version == package.manifest.version
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/integration/test_policy_repository.py -v`

Expected: FAIL；数据库与仓库尚不存在。

- [ ] **Step 3: 实现 DDL、事务化替换和命令行导入**

建立 `policy_package`、`policy_documents`、`policy_sections`、`policy_rules` 表；元数据和完整对象保存为 JSON，同时保存检索、匹配所需的索引列。`import_package` 在单事务中清空并重写政策相关表，异常时回滚。`scripts/import_policy_package.py` 打印导入数量、版本和数据库绝对路径。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/integration/test_policy_repository.py -v`

Expected: PASS；重复导入不产生重复行。

Run: `python scripts/import_policy_package.py --db data/demo.db`

Expected: 输出不少于 3 份文档和 3 条规则，命令退出码为 0。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/database.py src/medical_insurance/policy_repository.py scripts/import_policy_package.py tests/integration/test_policy_repository.py
git commit -m "feat: persist policy package in sqlite"
```

### Task 4: 中文预处理与 BM25 政策检索

**Files:**
- Create: `src/medical_insurance/text_processing.py`
- Create: `src/medical_insurance/search.py`
- Create: `tests/unit/test_text_processing.py`
- Create: `tests/unit/test_search.py`
- Modify: `tests/conftest.py`

**Interfaces:**
- Consumes: `SearchUnit`、`PolicyType`、`IntentPrediction`。
- Produces: `normalize_text(text: str) -> str`、`tokenize(text: str) -> list[str]`。
- Produces: `SearchResult` 模型和 `PolicySearchService(units: Sequence[SearchUnit])`。
- Produces: `PolicySearchService.search(query: str, insured_region_code: str | None = None, treatment_region_code: str | None = None, manual_policy_type: PolicyType | None = None, intent_preference: IntentPrediction | None = None, include_general: bool = True, published_from: date | None = None, published_to: date | None = None, as_of: date | None = None, limit: int = 10) -> list[SearchResult]`。
- Produces: `make_search_units()` 工厂夹具，包含参保地、就医地、通用政策、同义词和可匹配关键词的最小稳定样本。

- [ ] **Step 1: 写失败测试，固定同义词、地区并集、解释和空结果**

```python
from datetime import date

from medical_insurance.models import SearchUnit
from medical_insurance.search import PolicySearchService


def test_synonym_hit_and_region_union(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    results = service.search(
        "起付标准",
        insured_region_code="DEMO-A",
        treatment_region_code="DEMO-B",
        as_of=date(2026, 11, 29),
    )
    assert results[0].matched_terms
    assert {"参保地政策", "就医地政策"} <= {label for item in results for label in item.region_labels}
    assert all(len(item.excerpt) <= 160 for item in results)


def test_unmatched_query_returns_empty_list(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    assert service.search("完全不存在的词", as_of=date(2026, 11, 29)) == []
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_text_processing.py tests/unit/test_search.py -v`

Expected: FAIL；预处理和检索模块不存在。

- [ ] **Step 3: 实现规范化、分词、过滤、BM25 和解释**

查询和段落用同一 `tokenize`；同义词通过领域词典映射到规范词。先做地区、手动类型、发布日期硬过滤，再计算 BM25、标题命中加成和标签命中加成。空查询返回按发布日期和标题稳定排序的最近段落。过期文档保留并设置 `is_expired=True`。该任务只实现基础排序，不实现模型加权。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_text_processing.py tests/unit/test_search.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/text_processing.py src/medical_insurance/search.py tests/conftest.py tests/unit/test_text_processing.py tests/unit/test_search.py
git commit -m "feat: add chinese bm25 policy search"
```

### Task 5: 关键词意图基线与统一预测契约

**Files:**
- Create: `src/medical_insurance/intent_labels.py`
- Create: `src/medical_insurance/intent_baseline.py`
- Create: `tests/unit/test_intent_baseline.py`

**Interfaces:**
- Consumes: `IntentLabel`、`IntentPrediction`、`tokenize(...)`。
- Produces: `INTENT_LABEL_ORDER`、`INTENT_LABELS_ZH`、`BASELINE_TERMS`。
- Produces: `classify_keyword(question: str) -> IntentPrediction`。

基线词表权重固定为：备案/起付线/起付标准/比例/封顶线/最高支付/直接结算/手工报销/医保目录/诊疗项目/急诊/抢救/急救 = 2；其余设计文档列出的关键词 = 1。并列最高分时使用 `emergency > filing > benefits > settlement > directory > other`。

- [ ] **Step 1: 写失败测试，固定六类代表句、置信度和并列裁决**

```python
from medical_insurance.intent_baseline import classify_keyword


def test_keyword_baseline_covers_six_labels() -> None:
    cases = {
        "异地就医备案要什么材料": "filing",
        "异地住院起付线是多少": "benefits",
        "可以直接结算吗": "settlement",
        "这个药在医保目录里吗": "directory",
        "突发病情需要急诊抢救": "emergency",
        "你好": "other",
    }
    for question, expected in cases.items():
        prediction = classify_keyword(question)
        assert prediction.intent.value == expected
        assert prediction.method == "keyword"
        assert 0.0 <= prediction.confidence <= 1.0


def test_emergency_has_fixed_tie_priority() -> None:
    assert classify_keyword("急诊备案").intent.value == "emergency"
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_intent_baseline.py -v`

Expected: FAIL；基线模块不存在。

- [ ] **Step 3: 实现稳定打分与解释证据**

每个命中词只计一次权重；`confidence = top_score / sum(matched_scores)`，无命中时为 0.0。`evidence` 保存命中的原始词，`tokens` 保存问题分词，`model_version="keyword-baseline-v1"`。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_intent_baseline.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/intent_labels.py src/medical_insurance/intent_baseline.py tests/unit/test_intent_baseline.py
git commit -m "feat: add reproducible keyword intent baseline"
```

### Task 6: 标注数据清洗、近重复分组与固定划分

**Files:**
- Create: `src/medical_insurance/intent_data.py`
- Create: `scripts/prepare_intent_data.py`
- Create: `data/intents/raw/questions.csv`
- Create: `data/intents/processed/questions.csv`
- Create: `tests/unit/test_intent_data.py`
- Create: `tests/fixtures/intents/raw.csv`
- Modify: `tests/conftest.py`

**Interfaces:**
- Consumes: `IntentSample`、`normalize_text(...)`。
- Produces: `prepare_intent_dataset(raw_path: Path, processed_path: Path, report_path: Path, random_state: int = 42) -> DatasetSummary`。
- Produces: `validate_final_dataset(samples: Sequence[IntentSample]) -> None`。
- Produces: `check_group_leakage(samples: Sequence[IntentSample]) -> None`。
- Produces: `underfilled_csv(tmp_path: Path) -> Path` 夹具，生成所有类别覆盖但某一类不足 20 条的无效 CSV。

组键固定为：有 `template_key` 时使用 `template:<template_key>`；否则使用 `question:<normalized_question>`。使用 `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)`，四个折预先固定映射为训练/验证/测试中的 3/1/1。每个划分必须覆盖六类，并分别约占 60%/20%/20%。

- [ ] **Step 1: 写失败测试，固定重复分组、类别覆盖和最小样本规则**

```python
from pathlib import Path

import pandas as pd
import pytest

from medical_insurance.intent_data import prepare_intent_dataset


def test_template_group_never_crosses_splits(tmp_path: Path) -> None:
    raw = Path("tests/fixtures/intents/raw.csv")
    output = tmp_path / "processed.csv"
    summary = prepare_intent_dataset(raw, output, tmp_path / "summary.json")
    data = pd.read_csv(output)
    for column in ("template_key", "normalized_question"):
        for _, group in data.dropna(subset=[column]).groupby(column):
            assert group["split"].nunique() == 1
    assert set(data["intent_label"]) == {
        "filing", "benefits", "settlement", "directory", "emergency", "other"
    }
    assert summary.split_counts["train"] > summary.split_counts["test"]


def test_class_below_twenty_is_rejected(underfilled_csv: Path) -> None:
    with pytest.raises(ValueError, match="至少 20"):
        prepare_intent_dataset(underfilled_csv, underfilled_csv, underfilled_csv)
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_intent_data.py -v`

Expected: FAIL；数据准备模块不存在。

- [ ] **Step 3: 实现清洗、分组、划分和最终数据校验**

创建至少 200 条人工编写问题，每类至少 20 条，第二人复核比例至少 20%。原始 CSV 保留录入状态；处理后 CSV 写入 `split` 并保留 `label_note`、`annotator`、`reviewed`。完全重复但标签冲突、未知标签、空问题、复核不足、类别不足、组跨划分均中止并报告行号/组键。

处理文件生成后运行：

```bash
python scripts/prepare_intent_data.py --raw data/intents/raw/questions.csv --processed data/intents/processed/questions.csv --report artifacts/intent/dataset_summary.json
```

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_intent_data.py -v`

Expected: PASS；固定种子的两次输出哈希相同，且无组跨划分。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/intent_data.py scripts/prepare_intent_data.py data/intents tests/conftest.py tests/unit/test_intent_data.py tests/fixtures/intents
git commit -m "feat: prepare leakage-safe intent dataset"
```

### Task 7: TF-IDF 逻辑回归训练、验证、测试与产物

**Files:**
- Create: `src/medical_insurance/model_training.py`
- Create: `scripts/train_intent_model.py`
- Create: `artifacts/intent/metrics.json`
- Create: `artifacts/intent/classification_report.csv`
- Create: `artifacts/intent/confusion_matrix.csv`
- Create: `artifacts/intent/error_cases.csv`
- Create: `models/intent_classifier.joblib`
- Test: `tests/unit/test_model_training.py`
- Modify: `tests/conftest.py`

**Interfaces:**
- Consumes: Task 6 的最终 `IntentSample` 和 `tokenize(...)`。
- Produces: `build_pipeline(C: float, random_state: int = 42) -> Pipeline`。
- Produces: `select_pipeline(train: Sequence[IntentSample], validation: Sequence[IntentSample]) -> SelectionResult`。
- Produces: `evaluate_pipeline(pipeline: Pipeline, samples: Sequence[IntentSample]) -> EvaluationResult`。
- Produces: `run_training(processed_path: Path, model_path: Path, artifact_dir: Path) -> TrainingReport`。
- Produces: `valid_intent_splits()` 夹具，返回覆盖六类且无近重复泄漏的 `(train, validation, test)`；测试集故意包含只在测试出现的词项。
- `SelectionResult` 至少包含 `selected_c`、`validation_metrics` 和已拟合的 `pipeline`。
- 模型包固定键：`format_version=1`、`model_version`、`trained_at`、`random_state`、`label_order`、`data_sha256`、`dependency_versions`、`validation_metrics`、`pipeline`。

- [ ] **Step 1: 写失败测试，固定 Pipeline 参数、只用验证集调参和产物内容**

```python
from sklearn.pipeline import Pipeline

from medical_insurance.model_training import build_pipeline, select_pipeline


def test_pipeline_parameters_are_frozen() -> None:
    pipeline = build_pipeline(C=1.0)
    assert isinstance(pipeline, Pipeline)
    assert pipeline.named_steps["tfidf"].get_params()["ngram_range"] == (1, 2)
    assert pipeline.named_steps["tfidf"].get_params()["max_features"] == 5000
    assert pipeline.named_steps["logreg"].get_params()["random_state"] == 42


def test_selection_keeps_test_data_out_of_interface(valid_intent_splits) -> None:
    train, validation, _test = valid_intent_splits
    result = select_pipeline(train, validation)
    assert result.selected_c in {0.1, 1.0, 10.0}
    assert set(result.validation_metrics) >= {"candidate", "accuracy", "macro_f1"}


def test_test_only_token_never_enters_tfidf_vocabulary(valid_intent_splits) -> None:
    train, validation, _test = valid_intent_splits
    result = select_pipeline(train, validation)
    vocabulary = result.pipeline.named_steps["tfidf"].vocabulary_
    assert "zzzztestonlytoken" not in vocabulary
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_model_training.py -v`

Expected: FAIL；训练模块不存在。

- [ ] **Step 3: 实现冻结的 Pipeline 和一次性最终评估**

使用中文分词函数和 `TfidfVectorizer(ngram_range=(1,2), min_df=1, max_features=5000, sublinear_tf=True)`；分类器使用 `LogisticRegression(solver="lbfgs", max_iter=1000, class_weight="balanced", random_state=42)`。对 `C ∈ {0.1, 1.0, 10.0}` 只按验证集 macro-F1 选择，并列取较小 `C`。验证完成并保存选择结果后，才调用一次测试评估，写出四类产物。若依赖版本或输入 SHA-256 变化，重新训练，不复用旧指标。

重点测试：只在测试集中出现的特征词不得进入训练后的 `idf_` 词表；同一数据和种子重新训练时预测与指标一致。

- [ ] **Step 4: 运行训练命令并确认测试与产物**

Run: `python scripts/train_intent_model.py --processed data/intents/processed/questions.csv --model models/intent_classifier.joblib --artifacts artifacts/intent`

Expected: 退出码 0；四个产物存在，混淆矩阵为 6×6，`metrics.json` 同时包含 keyword baseline、validation 和 test。

Run: `python -m pytest tests/unit/test_model_training.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/model_training.py scripts/train_intent_model.py tests/conftest.py tests/unit/test_model_training.py artifacts/intent models/intent_classifier.joblib
git commit -m "feat: train and evaluate intent classifier"
```

### Task 8: 模型加载、手动纠正与故障回退

**Files:**
- Create: `src/medical_insurance/intent_classifier.py`
- Test: `tests/unit/test_intent_classifier.py`

**Interfaces:**
- Consumes: Task 7 的模型包、Task 5 的 `classify_keyword(...)`。
- Produces: `IntentClassifierService(model_path: Path, baseline: Callable[[str], IntentPrediction] = classify_keyword)`。
- Produces: `IntentClassifierService.classify(question: str, manual_intent: PolicyType | None = None) -> IntentPrediction`。

- [ ] **Step 1: 写失败测试，固定手动优先、模型概率和故障回退**

```python
from medical_insurance.intent_classifier import IntentClassifierService


def test_manual_intent_overrides_broken_model(tmp_path) -> None:
    service = IntentClassifierService(tmp_path / "missing.joblib")
    prediction = service.classify("异地就医怎么办", manual_intent="benefits")
    assert prediction.intent.value == "benefits"
    assert prediction.method == "manual"
    assert prediction.confidence == 1.0


def test_missing_and_corrupt_models_fall_back_without_raising(tmp_path) -> None:
    corrupt = tmp_path / "broken.joblib"
    corrupt.write_bytes(b"not-a-model")
    prediction = IntentClassifierService(corrupt).classify("异地住院起付线是多少")
    assert prediction.intent.value == "benefits"
    assert prediction.method in {"keyword", "fallback"}
    assert prediction.model_version == "keyword-baseline-v1"
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_intent_classifier.py -v`

Expected: FAIL；分类服务不存在。

- [ ] **Step 3: 实现模型包校验、概率预测和可解释证据**

仅接受 `format_version == 1` 和设计规定的完整标签顺序。任何加载/预测/未知标签异常都只记录异常类型名，不记录问题正文，并调用关键词基线。模型证据从预测类别的正系数与当前 TF-IDF 权重乘积中取前 5 个特征。空问题直接走基线。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_intent_classifier.py -v`

Expected: PASS；三类损坏模型测试均不抛到调用方。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/intent_classifier.py tests/unit/test_intent_classifier.py
git commit -m "feat: add resilient intent classifier service"
```

### Task 9: 检索与意图偏好联动

**Files:**
- Modify: `src/medical_insurance/search.py`
- Test: `tests/unit/test_search_intent.py`

**Interfaces:**
- Consumes: Task 4 的 `PolicySearchService`，Task 8 返回的 `IntentPrediction`。
- Produces: 在已有 `search(...)` 中实现 `manual_policy_type` 硬过滤和 `intent_preference` 温和加权。
- `SearchResult` 增加 `type_boosted: bool`、`intent_method: str`、`intent_likely_changed_order: bool`。

- [ ] **Step 1: 写失败测试，固定模型只加权已有候选**

```python
from medical_insurance.models import IntentPrediction
from medical_insurance.search import PolicySearchService


def test_type_boost_never_adds_unmatched_document(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    baseline = service.search("起付线", as_of=DATE)
    boosted = service.search(
        "起付线",
        intent_preference=IntentPrediction(
            intent="filing", confidence=0.9, method="model",
            model_version="m1", tokens=[], evidence=[]
        ),
        as_of=DATE,
    )
    assert {r.document_id for r in boosted} <= {r.document_id for r in baseline}


def test_low_confidence_other_keyword_and_manual_filters_do_not_boost(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    baseline = service.search("异地就医", as_of=DATE)
    ineligible = [
        IntentPrediction(
            intent="filing", confidence=0.54, method="model",
            model_version="m1", tokens=[], evidence=[]
        ),
        IntentPrediction(
            intent="other", confidence=0.90, method="model",
            model_version="m1", tokens=[], evidence=[]
        ),
        IntentPrediction(
            intent="filing", confidence=0.90, method="keyword",
            model_version="keyword-baseline-v1", tokens=[], evidence=[]
        ),
    ]
    for prediction in ineligible:
        actual = service.search(
            "异地就医",
            intent_preference=prediction,
            as_of=DATE,
        )
        assert [(r.document_id, r.base_score) for r in actual] == [
            (r.document_id, r.base_score) for r in baseline
        ]
    manual = service.search(
        "异地就医",
        manual_policy_type="filing",
        intent_preference=ineligible[0],
        as_of=DATE,
    )
    assert manual
    assert {r.policy_type.value for r in manual} == {"filing"}
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_search_intent.py -v`

Expected: FAIL；当前服务尚未处理意图偏好。

- [ ] **Step 3: 实现 `base_score × 1.15` 的限定加权**

仅当 `method == "model"`、`confidence >= 0.55`、`intent != other`、未设置 `manual_policy_type` 且结果类型等于预测类型时乘 `1.15`。先在 BM25 候选集上计算 `base_score`，再排序；禁止先扩展候选集。记录加权是否改变顺序，供“识别过程”区域展示。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_search.py tests/unit/test_search_intent.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/search.py tests/unit/test_search_intent.py
git commit -m "feat: add intent-aware policy ranking"
```

### Task 10: 规则匹配、日期边界和版本选择

**Files:**
- Create: `src/medical_insurance/rules.py`
- Test: `tests/unit/test_rules.py`

**Interfaces:**
- Consumes: `PolicyRule`、`CalculationInput`。
- Produces: `RuleMatchStatus` 枚举：`matched`、`expired_only`、`not_found`。
- Produces: `RuleMatch` 模型，字段为 `status`、`rule`、`candidate_rule_ids`、`warning`。
- Produces: `match_policy_rule(data: CalculationInput, rules: Sequence[PolicyRule]) -> RuleMatch`。

有效区间固定为 `effective_from <= settlement_date < effective_to`；`effective_to=None` 表示无明确失效日。版本必须为点分数字（如 `2.0.1`），排序键固定为 `(version_tuple, effective_from)` 的降序。

- [ ] **Step 1: 写失败测试，固定日期边界、过期和多版本选择**

```python
from medical_insurance.rules import match_policy_rule


def test_effective_from_is_inclusive_and_effective_to_is_exclusive(make_rule, make_input) -> None:
    rule = make_rule(effective_from="2026-01-01", effective_to="2026-12-31", version="1.0.0")
    assert match_policy_rule(make_input(settlement_date="2026-01-01"), [rule]).status.value == "matched"
    result = match_policy_rule(make_input(settlement_date="2026-12-31"), [rule])
    assert result.status.value == "expired_only"


def test_highest_version_wins_and_is_reported(make_rule, make_input) -> None:
    rules = [make_rule(version="1.9.0"), make_rule(version="2.0.0")]
    result = match_policy_rule(make_input(), rules)
    assert result.rule.version == "2.0.0"
    assert result.warning
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_rules.py -v`

Expected: FAIL；规则模块不存在。

- [ ] **Step 3: 实现完整条件筛选和稳定版本排序**

先匹配地区、保险类型、人员类别、备案类型、医院等级；再按日期分成有效候选与过期候选。无有效候选但有过期候选时返回 `expired_only` 和已过期规则，供页面解释“为什么未采用”；完全没有相同条件时返回 `not_found`。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_rules.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/rules.py tests/unit/test_rules.py
git commit -m "feat: match policy rules by date and version"
```

### Task 11: 纯函数报销计算与边界测试

**Files:**
- Create: `src/medical_insurance/calculator.py`
- Test: `tests/unit/test_calculator.py`
- Modify: `tests/conftest.py`

**Interfaces:**
- Consumes: `CalculationInput`、有效 `PolicyRule`。
- Produces: `calculate_reimbursement(data: CalculationInput, rule: PolicyRule) -> CalculationResult`。
- Produces: 固定五至六个 `CalculationStep`，名称依次为“政策范围内费用”“起付线”“可支付基数”“比例计算”“限额修正”“基本医保支付”。
- Produces: `make_result_bundle()` 夹具，用稳定输入、规则、结果和文档返回 `(data, result, rule, document)`。

- [ ] **Step 1: 写失败测试，固定公式、半分四舍五入、限额和个人负担恒等式**

```python
from decimal import Decimal

from medical_insurance.calculator import calculate_reimbursement


def test_half_fen_rounds_up(make_rule, make_input) -> None:
    rule = make_rule(deductible_fen=0, reimbursement_rate=Decimal("0.5"), annual_cap_fen=None)
    result = calculate_reimbursement(
        make_input(total_cost_fen=1, full_self_pay_fen=0, partial_first_self_pay_fen=0),
        rule,
    )
    assert result.uncapped_payment_fen == 1
    assert result.basic_payment_fen == 1


def test_cap_and_personal_burden_identity(make_rule, make_input) -> None:
    rule = make_rule(deductible_fen=50000, reimbursement_rate="0.7", annual_cap_fen=100000)
    result = calculate_reimbursement(make_input(total_cost_fen=500000), rule)
    assert result.basic_payment_fen == 100000
    components = (
        result.full_self_pay_fen
        + result.partial_first_self_pay_fen
        + result.deductible_applied_fen
        + result.coinsurance_fen
        + result.cap_limited_fen
    )
    assert components == result.personal_total_fen
    assert result.personal_total_fen == 400000
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_calculator.py -v`

Expected: FAIL；计算模块不存在。

- [ ] **Step 3: 实现逐步计算**

严格按设计公式计算。`remaining_cap_fen` 优先；为空时使用规则 `annual_cap_fen` 并加“本年度尚未使用基本医保额度”警告；两者都为空时不截断并加“未配置年度限额”。比例乘积用 `Decimal` 和 `ROUND_HALF_UP` 量化到整数分。每步引用规则 ID，页面与 Excel 共用该步骤列表。

- [ ] **Step 4: 运行边界测试和完整单元测试**

Run: `python -m pytest tests/unit/test_calculator.py -v`

Expected: PASS；覆盖零费用、起付线前后、非整数分比例、限额未到/刚好/截断、无限额。

Run: `python -m pytest tests/unit -v`

Expected: 全部 PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/calculator.py tests/conftest.py tests/unit/test_calculator.py
git commit -m "feat: calculate reimbursement with exact fen arithmetic"
```

### Task 12: 模板化、可追溯政策解读

**Files:**
- Create: `src/medical_insurance/interpretation.py`
- Test: `tests/unit/test_interpretation.py`

**Interfaces:**
- Consumes: `PolicyDocument`、`PolicyRule`。
- Produces: `InterpretationView` 模型，固定四段：`applicable_conditions`、`filing_tips`、`benefit_points`、`cautions`。
- Produces: `render_interpretation(document: PolicyDocument, rules: Sequence[PolicyRule]) -> InterpretationView`。

- [ ] **Step 1: 写失败测试，固定缺省文案与来源规则**

```python
from medical_insurance.interpretation import render_interpretation


def test_empty_sections_use_exact_missing_copy(make_document) -> None:
    view = render_interpretation(make_document(empty_interpretation=True), [])
    assert view.applicable_conditions == ["政策原文未说明"]
    assert view.filing_tips == ["政策原文未说明"]
    assert view.benefit_points == ["政策原文未说明"]
    assert view.cautions == ["政策原文未说明"]


def test_related_rules_are_traceable(make_document, make_rule) -> None:
    document = make_document()
    view = render_interpretation(document, [make_rule(source_document_id=document.id)])
    assert view.related_rules[0].rule_id == make_rule().id
    assert view.related_rules[0].source_anchor in {s.anchor for s in document.sections}
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_interpretation.py -v`

Expected: FAIL；解读模块不存在。

- [ ] **Step 3: 实现确定性渲染**

只将已校验的 `InterpretationPoint.text` 放入四段列表；空列表原样转为“政策原文未说明”。金额和比例只从该文档的 `PolicyRule` 结构化字段生成“相关规则”表，不拼接自然语言金额，不调用任何生成模型。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_interpretation.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/interpretation.py tests/unit/test_interpretation.py
git commit -m "feat: render traceable policy interpretation"
```

### Task 13: 三工作表 Excel 测算单

**Files:**
- Create: `src/medical_insurance/report_excel.py`
- Test: `tests/unit/test_report_excel.py`

**Interfaces:**
- Consumes: `CalculationInput`、`CalculationResult`、`PolicyRule`、`PolicyDocument`。
- Produces: `build_calculation_workbook(data: CalculationInput, result: CalculationResult, rule: PolicyRule, document: PolicyDocument) -> bytes`。

- [ ] **Step 1: 写失败测试，固定工作表、免责声明和公式一致性**

```python
from io import BytesIO
from openpyxl import load_workbook

from medical_insurance.report_excel import build_calculation_workbook


def test_workbook_contains_required_sheets_and_disclaimer(make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    workbook = load_workbook(BytesIO(build_calculation_workbook(data, result, rule, document)))
    assert workbook.sheetnames == ["测算结果", "计算过程", "政策依据"]
    assert "课程演示" in workbook["测算结果"]["A1"].value
    exported_steps = [row[1].value for row in workbook["计算过程"].iter_rows(min_row=2)]
    assert exported_steps == [step.name for step in result.steps]
    assert workbook["政策依据"]["B2"].value == rule.source_document_id
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/unit/test_report_excel.py -v`

Expected: FAIL；导出模块不存在。

- [ ] **Step 3: 实现内存工作簿生成**

金额按元显示但保留两位小数，原始数据仍以分保存；步骤来自 `result.steps`，政策依据包含规则 ID、政策文号、生效日期、来源链接、适用条件和演示规则版本。返回 `bytes`，不依赖用户文件路径。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/unit/test_report_excel.py -v`

Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/report_excel.py tests/unit/test_report_excel.py
git commit -m "feat: export calculation workbook"
```

### Task 14: 匿名测算历史

**Files:**
- Create: `src/medical_insurance/history.py`
- Modify: `src/medical_insurance/database.py`
- Test: `tests/integration/test_history.py`

**Interfaces:**
- Consumes: `CalculationInput`、`CalculationResult`、规则和文档版本。
- Produces: `HistoryRecord` 模型。
- Produces: `HistoryRepository(db_path: Path)`，方法为 `save(data, result, rule_id, policy_version, created_at=None) -> int`、`list_records() -> list[HistoryRecord]`、`delete(record_id: int) -> None`、`clear() -> None`。

- [ ] **Step 1: 写失败测试，固定快照、匿名字段和删除不影响政策库**

```python
from medical_insurance.history import HistoryRepository


def test_history_round_trip_and_clear(tmp_path, make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    repo = HistoryRepository(tmp_path / "demo.db")
    record_id = repo.save(data, result, rule.id, document.version)
    records = repo.list_records()
    assert records[0].record_id == record_id
    assert records[0].result.basic_payment_fen == result.basic_payment_fen
    repo.delete(record_id)
    assert repo.list_records() == []


def test_history_schema_has_no_question_or_identity_columns(tmp_path) -> None:
    import sqlite3

    db_path = tmp_path / "demo.db"
    HistoryRepository(db_path)
    with sqlite3.connect(db_path) as connection:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(calculation_history)")
        }
    assert not {"question", "name", "id_card", "phone"} & columns
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/integration/test_history.py -v`

Expected: FAIL；历史模块不存在。

- [ ] **Step 3: 实现快照持久化**

`calculation_history` 保存自增 ID、UTC 时间、输入 JSON、结果 JSON、规则 ID、政策版本。禁止保存检索问题、预测文本、姓名和身份字段。数据库写入失败由调用页面捕获，业务结果对象不改动。

- [ ] **Step 4: 运行测试并确认通过**

Run: `python -m pytest tests/integration/test_history.py -v`

Expected: PASS；删除历史后政策表行数不变。

- [ ] **Step 5: 提交**

```bash
git add src/medical_insurance/database.py src/medical_insurance/history.py tests/integration/test_history.py
git commit -m "feat: save anonymous calculation history"
```

### Task 15: 首页、检索页与机器学习解释区域

**Files:**
- Create: `app.py`
- Create: `pages/1_政策检索.py`
- Create: `src/medical_insurance/ui/runtime.py`
- Create: `src/medical_insurance/ui/formatting.py`
- Test: `tests/ui/test_home.py`
- Test: `tests/ui/test_search_page.py`

**Interfaces:**
- Consumes: Task 3、Task 4、Task 8、Task 9、Task 12。
- Produces: `get_runtime()`，缓存 `PolicyRepository`、`PolicySearchService`、`IntentClassifierService`，并提供 `RuntimeUnavailable` 中文错误。
- Produces: `format_fen(fen: int) -> str`、`policy_type_zh(value: PolicyType) -> str`。

页面控件键固定：`query`、`insured_region`、`treatment_region`、`manual_policy_type`、`include_general`、`search`；搜索按钮标签固定为“搜索政策”。

- [ ] **Step 1: 写失败页面测试，固定免责声明、检索控件和模型解释**

```python
from streamlit.testing.v1 import AppTest


def test_home_shows_package_and_disclaimer() -> None:
    app = AppTest.from_file("app.py").run()
    assert not app.exception
    assert "课程演示" in "\n".join(item.value for item in app.markdown)


def test_search_shows_intent_and_policy_detail() -> None:
    app = AppTest.from_file("pages/1_政策检索.py").run()
    app.text_input(key="query").set_value("异地就医备案要准备什么")
    app.button(key="search").click().run()
    assert "识别过程" in "\n".join(item.value for item in app.expander)
    assert not app.exception
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/ui/test_home.py tests/ui/test_search_page.py -v`

Expected: FAIL；页面不存在。

- [ ] **Step 3: 实现首页和检索页**

首页显示固定免责声明、政策包名称、数据更新时间、覆盖地区、版本和数据性质。检索页在手动类型存在时跳过模型；否则调用分类服务。显示模型/关键词/手动/回退方式、置信度、模型版本、分词、基线依据、模型证据和是否改变排序。预测只通过 `intent_preference` 传入检索。空库时显示导入命令，而不是抛出堆栈。提供“带此政策去测算”按钮，使用查询参数预填地区和类型，不预填费用或比例。

- [ ] **Step 4: 运行页面测试并确认通过**

Run: `python -m pytest tests/ui/test_home.py tests/ui/test_search_page.py -v`

Expected: PASS。

Run: `streamlit run app.py`

Expected: 浏览器可打开首页并通过侧栏进入检索页；控制台无未处理异常。

- [ ] **Step 5: 提交**

```bash
git add app.py pages/1_政策检索.py src/medical_insurance/ui/runtime.py src/medical_insurance/ui/formatting.py tests/ui/test_home.py tests/ui/test_search_page.py
git commit -m "feat: add home and policy search pages"
```

### Task 16: 报销测算页、图表、导出与历史页

**Files:**
- Create: `pages/2_报销测算.py`
- Create: `pages/3_测算记录.py`
- Create: `src/medical_insurance/ui/charts.py`
- Test: `tests/ui/test_calculation_page.py`
- Test: `tests/ui/test_history_page.py`

**Interfaces:**
- Consumes: Task 10、Task 11、Task 13、Task 14、`format_fen(...)`。
- Produces: `parse_yuan_to_fen(value: str) -> int`，只接受非负、最多两位小数的十进制元金额，非法时抛带中文字段消息的 `ValueError`。
- Produces: `build_cost_breakdown_chart(result: CalculationResult) -> plotly.graph_objects.Figure`。

- [ ] **Step 1: 写失败测试，固定默认演示、非法金额、下载和历史确认**

```python
def test_default_demo_calculates_without_exception() -> None:
    app = AppTest.from_file("pages/2_报销测算.py").run()
    app.button(key="calculate").click().run()
    assert not app.exception
    assert app.session_state["calculation_result"].basic_payment_fen >= 0
    assert "个人负担合计" in "\n".join(item.value for item in app.markdown)


def test_invalid_amount_does_not_show_result() -> None:
    app = AppTest.from_file("pages/2_报销测算.py").run()
    app.text_input(key="total_cost_yuan").set_value("-1")
    app.button(key="calculate").click().run()
    assert "金额不能为负" in "\n".join(item.value for item in app.error)
    assert "calculation_result" not in app.session_state


def test_history_clear_requires_confirmation() -> None:
    app = AppTest.from_file("pages/3_测算记录.py").run()
    assert app.checkbox(key="confirm_clear").value is False
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/ui/test_calculation_page.py tests/ui/test_history_page.py -v`

Expected: FAIL；测算和历史页面不存在。

- [ ] **Step 3: 实现表单、结果、图表、导出和历史交互**

表单默认使用明确标记为“演示”的数值。金额控件先保留字符串，只有 `parse_yuan_to_fen` 成功后才构造 `CalculationInput`。结果区显示结论卡、公共步骤、Plotly 费用构成、政策依据、警告和免责声明；“查看相关政策原文”带政策 ID 跳回检索页。成功计算后尝试保存历史；数据库失败时结果仍保留并显示“历史记录未保存”。Excel 使用内存 `bytes` 下载。历史页提供单条删除、二次确认后的全部清空和“将政策库与历史分开”的提示。

- [ ] **Step 4: 运行页面测试并确认通过**

Run: `python -m pytest tests/ui/test_calculation_page.py tests/ui/test_history_page.py -v`

Expected: PASS。

Run: `streamlit run app.py`

Expected: 完成默认测算，切换页面后历史存在，可下载并重新打开 Excel。

- [ ] **Step 5: 提交**

```bash
git add pages/2_报销测算.py pages/3_测算记录.py src/medical_insurance/ui/charts.py tests/ui/test_calculation_page.py tests/ui/test_history_page.py
git commit -m "feat: add reimbursement calculation and history pages"
```

### Task 17: 全链路、模型失效与质量门禁

**Files:**
- Create: `tests/integration/test_full_chain.py`
- Create: `tests/ui/test_model_fallback_page.py`
- Create: `tests/integration/test_demo_scenarios.py`
- Modify: `src/medical_insurance/ui/runtime.py`
- Modify: `tests/ui/test_search_page.py`
- Modify: `tests/conftest.py`

**Interfaces:**
- Consumes: 所有前序模块。
- Produces: 一组可从“问题 → 分类 → 检索 → 规则 → 计算 → 导出 → 历史”执行的集成测试。
- Produces: `runtime_services()` 夹具，装配临时数据库、政策包、检索、模型回退和默认测算输入。
- 环境变量 `MEDICAL_INSURANCE_MODEL_PATH` 可覆盖模型路径，用于故障演示。

- [ ] **Step 1: 写失败的全链路和模型失效测试**

```python
from io import BytesIO
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest


def test_full_chain_search_calculate_export_and_history(tmp_path, runtime_services) -> None:
    prediction = runtime_services.classifier.classify("异地就医备案要准备什么")
    results = runtime_services.search.search("异地就医备案要准备什么", intent_preference=prediction)
    assert results[0].policy_type.value == "filing"
    data = runtime_services.calculation_input
    matched = match_policy_rule(data, runtime_services.repository.list_rules())
    result = calculate_reimbursement(data, matched.rule)
    workbook_bytes = build_calculation_workbook(
        data,
        result,
        matched.rule,
        runtime_services.repository.get_document(matched.rule.source_document_id),
    )
    assert load_workbook(BytesIO(workbook_bytes)).sheetnames == [
        "测算结果", "计算过程", "政策依据"
    ]
    history = HistoryRepository(tmp_path / "history.db")
    history.save(data, result, matched.rule.id, matched.rule.version)
    assert history.list_records()[0].result.basic_payment_fen == result.basic_payment_fen


def test_missing_model_keeps_search_working(monkeypatch) -> None:
    monkeypatch.setenv("MEDICAL_INSURANCE_MODEL_PATH", "Z:/missing/intent.joblib")
    app = AppTest.from_file("pages/1_政策检索.py").run()
    app.text_input(key="query").set_value("异地住院起付线是多少")
    app.button(key="search").click().run()
    assert not app.exception
    assert "关键词" in "\n".join(item.value for item in app.markdown)
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/integration/test_full_chain.py tests/ui/test_model_fallback_page.py -v`

Expected: FAIL；资源装配尚未支持环境覆盖或端到端接口未闭环。

- [ ] **Step 3: 实现资源装配和三项固定测算场景**

固定场景数据为“普通备案”“未备案”“达到支付限额”，断言每次输入输出完全一致。页面装配使模型路径环境变量只用于测试/课堂故障演示；发生模型异常时显示“已使用关键词规则”，不展示问题正文日志。补充“零费用、自付合计等于总费用”和“过期规则不计算”的集成断言。

- [ ] **Step 4: 运行全量质量门禁**

Run: `python -m pytest --cov=medical_insurance --cov-report=term-missing`

Expected: 所有单元、集成和 AppTest 通过；业务模块覆盖率至少 80%，页面脚本不要求计入覆盖率。

Run: `python -m ruff check .`

Expected: `All checks passed!`。

- [ ] **Step 5: 提交**

```bash
git add tests/conftest.py tests/integration tests/ui src/medical_insurance/ui/runtime.py
git commit -m "test: verify end-to-end and model fallback flows"
```

### Task 18: 课程可复现材料、报告、PPT 与提交包

**Files:**
- Create: `README.md`
- Create: `requirements-lock.txt`
- Create: `docs/data-dictionary.md`
- Create: `docs/demo-script.md`
- Create: `docs/course-checklist.md`
- Create: `deliverables/research-report/研究报告.md`
- Create: `deliverables/presentation/课程答辩.pptx`
- Create: `deliverables/presentation/答辩视频.mp4`
- Create: `deliverables/submission-manifest.md`
- Create: `scripts/package_submission.py`
- Create: `tests/course/test_submission_package.py`

**Interfaces:**
- Consumes: 全部代码、数据、模型和实验产物。
- Produces: `package_submission(group: str, title: str, source_root: Path, output_dir: Path) -> Path`。
- Produces: 一个会拒绝占位值 `X`、缺失报告/PPT/视频、包含 `.git`、`.venv`、缓存、`demo.db` 或真实个人信息的提交包。

- [ ] **Step 1: 写失败的课程交付物测试**

```python
from pathlib import Path

from scripts.package_submission import package_submission


def test_submission_package_has_required_files_and_excludes_rebuildables(tmp_path) -> None:
    archive = package_submission("第7组", "异地就医医保政策解读、检索与报销测算系统", Path("."), tmp_path)
    names = set(__import__("zipfile").ZipFile(archive).namelist())
    assert any(name.endswith("研究报告.md") for name in names)
    assert any(name.endswith("课程答辩.pptx") for name in names)
    assert any(name.endswith(".py") for name in names)
    assert not any("/.git/" in name or "/.venv/" in name or name.endswith("demo.db") for name in names)
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `python -m pytest tests/course/test_submission_package.py -v`

Expected: FAIL；打包脚本和交付物尚不存在。

- [ ] **Step 3: 完成文档、锁定环境和四人课程材料**

README 使用 Windows PowerShell 写出从创建虚拟环境、`pip install -e ".[dev]"`、导入政策、启动应用、运行测试到训练模型的命令，并明确离线演示步骤。`requirements-lock.txt` 由实际测试通过的虚拟环境生成。

研究报告必须包含：问题与背景、任务描述与边界、四人姓名/学号/分工、政策与意图数据采集清洗、BM25/TF-IDF/逻辑回归方法、真实指标与混淆矩阵、三组测算场景、至少一个数据问题/算法问题/工程问题及解决方法、局限、免责声明和复现命令。

使用 `presentations` 技能生成 8-10 页、面向 5 分钟展示的 `课程答辩.pptx`；内容按“问题、数据、算法、业务、工程、四人分工、局限”组织，所有数字来自同一冻结版本。录制 3 分钟纯讲解加 5 分钟完整演示的答辩视频，使 `答辩视频.mp4` 非空且能播放。

如果最终仍使用虚构演示政策，必须在报告和 PPT 中显著说明；完成课程提交前，应由成员 A 用有官方来源、发布日期和生效日期的政策替换虚构包并重新导入、测算和截图。

- [ ] **Step 4: 生成冻结版本、运行最终门禁并打开验收**

Run: `python -m pytest -v`

Expected: 全部 PASS。

Run: `python scripts/train_intent_model.py --processed data/intents/processed/questions.csv --model models/intent_classifier.joblib --artifacts artifacts/intent`

Expected: 训练成功；指标文件记录真实结果和是否达到目标。

Run: `python scripts/package_submission.py --group "第7组" --title "异地就医医保政策解读、检索与报销测算系统" --output "deliverables"`

Expected: 生成 `第7组+异地就医医保政策解读、检索与报销测算系统+实验报告+数据+代码+PPT.zip`。

上述 `第7组` 只是可执行测试值；正式生成提交包前必须替换为用户提供的实际组号。脚本必须拒绝 `X`、空组号以及不匹配“第<阿拉伯数字>组”格式的组号。

人工打开压缩包中的报告、Excel、PPT 和视频并逐项确认可读；按课程 PPT 指定邮箱分别发送提交包和视频。

- [ ] **Step 5: 提交**

```bash
git add README.md requirements-lock.txt docs deliverables scripts/package_submission.py tests/course/test_submission_package.py
git commit -m "docs: add reproducible course deliverables"
```

---

## 最终验收清单

- [ ] 首页、检索、测算、历史和跨页联动均可在离线 Windows 环境运行。
- [ ] 至少三份政策、三组规则、200 条六类标注问题、处理前后数据和固定划分均存在。
- [ ] 模型实验有真实 accuracy、macro-F1、分类报告、6×6 混淆矩阵和至少五个错误样例分析。
- [ ] 普通备案、未备案、达到限额三组场景结果稳定并可解释。
- [ ] 金额逐步公式、政策依据与 Excel 内容来自同一结果对象。
- [ ] 模型缺失、损坏、错误版本和未知标签都能回退关键词检索。
- [ ] 近重复组无跨划分；测试集只在冻结后评估一次。
- [ ] 页面、Excel 和报告均展示免责声明；历史无身份字段和检索问题正文。
- [ ] 报告与 PPT 同时包含任务、四人分工、数据采集处理、难题与改进过程。
- [ ] 全量 pytest、Ruff、训练命令和提交包测试通过。
- [ ] 提交压缩包和答辩视频已实际打开检查，且不含 `.git`、虚拟环境、缓存或 `demo.db`。
