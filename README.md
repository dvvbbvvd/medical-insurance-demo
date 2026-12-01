# 异地就医医保政策解读、检索与报销测算系统

这是《Python 程序设计》课程大作业的离线演示系统。用户在网页中输入医保问题，系统先识别问题类型，再用 BM25 检索内置政策段落；报销测算页按照版本化规则计算政策范围内费用、起付线、基本医保支付和个人负担，并展示公式、政策依据和 Excel 测算单。

> 北京、浙江条目摘录医保部门公开政策正文，并保留官方原文链接，供课程检索与溯源。报销测算只执行 `DEMO-A`、`DEMO-B` 的虚构演示规则；所有比例、金额和测算结果均不代表北京、浙江的真实待遇，也不能作为实际报销依据。

## 功能

- 中文政策检索：jieba 分词、同义词扩展、BM25 排序、地区与类型筛选，内置北京、浙江官方政策摘录。
- 问题类型识别：TF-IDF + 逻辑回归识别备案、待遇、结算、目录、急诊和其他六类问题。
- 可解释测算：金额统一用整数“分”，比例用 `Decimal`，最终按 `ROUND_HALF_UP` 取整。
- 结果追溯：每一步计算都带规则 ID，结果页可查看对应政策段落。
- 模型回退：模型缺失或损坏时，页面改用关键词规则，检索仍可使用。
- 本地记录与导出：匿名保存测算记录，并导出三工作表 Excel。
- 可复现实验：固定随机种子 `42`，保留原始数据、处理后数据、指标和错误样例。

## 快速开始

在 Windows PowerShell 中进入项目根目录：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python scripts\import_policy_package.py
streamlit run app.py
```

浏览器通常打开 `http://localhost:8501`。课堂演示不依赖公网、大模型 API 或付费服务。

如果 PowerShell 阻止激活脚本，可只对当前进程执行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 五分钟演示

1. 首页说明官方政策检索与虚构测算规则的边界。
2. 在检索页输入“异地就医备案要准备什么”，展开“识别过程”，说明问题类型、分词、基线、模型概率和最终采用的方法。
3. 再输入“北京 异地就医备案”，展示官方政策标签、原文摘录、文号、生效日期和官方来源链接。
4. 依次展示普通备案、未备案、达到支付限额三组虚构规则测算。
5. 下载 Excel，并说明“测算结果”“计算过程”“政策依据”三张工作表。
6. 最后展示真实实验指标、错误样例和项目局限。

完整时间轴见 [docs/demo-script.md](docs/demo-script.md)。

## 数据与复现

主要数据文件：

| 路径 | 用途 |
|---|---|
| `data/intents/raw/questions.csv` | 240 条原始意图问题 |
| `data/intents/processed/questions.csv` | 清洗、复核并固定划分后的数据 |
| `data/policies/*.json` | 北京、浙江官方政策摘录及版本化虚构演示政策 |
| `data/rules/*.json` | 可计算规则，与政策文本分开保存 |
| `models/intent_classifier.joblib` | 已训练模型 |
| `artifacts/intent/` | 指标、分类报告、混淆矩阵和错误样例 |

重新训练：

```powershell
.\.venv\Scripts\python.exe scripts\train_intent_model.py `
  --processed data\intents\processed\questions.csv `
  --model models\intent_classifier.joblib `
  --artifacts artifacts\intent
```

冻结实验结果：

| 评估 | Accuracy | Macro-F1 |
|---|---:|---:|
| 验证集逻辑回归，`C=1.0` | 0.7674 | 0.7738 |
| 测试集逻辑回归 | 0.6735 | 0.6571 |
| 测试集关键词基线 | 0.7347 | 0.7010 |

测试集上关键词基线优于逻辑回归。报告和 PPT 均保留这一结果，并用类别边界重叠和 `settlement` 召回率偏低解释错误，不把模型表述为已达标。

## 测试与质量门禁

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pytest --cov=medical_insurance --cov-report=term-missing
.\.venv\Scripts\python.exe -m ruff check .
```

最近一次冻结结果：`128 passed`，业务模块覆盖率 `93%`，Ruff 检查通过。课程提交测试会在此基础上继续增加。

模型故障演示：

```powershell
$env:MEDICAL_INSURANCE_MODEL_PATH = "Z:\missing\intent.joblib"
streamlit run app.py
```

页面应显示“关键词回退 / 本次未使用模型”，且检索仍能返回结果。演示结束后可用以下命令清除环境变量：

```powershell
Remove-Item Env:MEDICAL_INSURANCE_MODEL_PATH
```

## 项目结构

```text
app.py                      Streamlit 首页
pages/                      检索、测算和历史页面
src/medical_insurance/      业务模型、检索、分类、计算、数据库与界面服务
scripts/                    数据准备、模型训练、政策导入和提交包脚本
data/                       原始数据、处理后数据、政策与规则
artifacts/intent/           冻结实验产物
models/                     已训练模型
tests/                      单元、集成、界面和课程交付测试
docs/                       数据字典、演示脚本和课程检查表
deliverables/               研究报告、PPT 和提交材料
```

## 常见问题

**页面提示没有政策包。** 先执行 `python scripts\import_policy_package.py`。

**模型加载失败。** 检查 `models\intent_classifier.joblib` 是否存在。即使模型不可用，检索也会使用关键词基线。

**测算结果与北京或浙江真实医保待遇不一致。** 这是预期的。项目只执行 `DEMO-A`、`DEMO-B` 的内置虚构规则；北京、浙江当前只提供政策检索，不提供真实金额测算，也不覆盖目录、DRG/DIP、大病保险和医疗救助。

**如何更换政策？** 按 `docs/data-dictionary.md` 的字段准备 JSON，再运行导入脚本。真实政策必须保留官方来源、发布日期和生效日期，并在导入、测算和截图后重新核对。

## 提交

正式提交前需要真实组号、四位成员信息、实际分工和可播放的答辩视频。自动打包命令：

```powershell
.\.venv\Scripts\python.exe scripts\package_submission.py `
  --group "第7组" `
  --title "异地就医医保政策解读、检索与报销测算系统" `
  --output deliverables
```

其中 `第7组` 只是测试值。正式材料齐备后必须替换为实际组号。打包器会拒绝空组号、`X`、缺少报告/PPT/视频、身份证号、手机号、邮箱、实名联系人以及缓存和数据库泄漏。
