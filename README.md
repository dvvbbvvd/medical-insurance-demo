# 异地就医医保政策解读、检索与报销测算系统

这是《Python 程序设计》课程大作业。项目用 Streamlit 提供中文网页，用 Python 完成政策检索、问题分类、规则匹配、测算过程展示和 Excel 导出。目标不是生成一段看似合理的医保答案，而是让页面明确回答三件事：

1. 找到了哪一条公开政策；
2. 这条政策能不能支持当前条件的金额测算；
3. 如果不能，具体缺少哪些条件或证据。

> **当前数据状态（2026-12-05）：** 已收录 9 份官方政策、9 个省级地区及 5 个首批城市，共 14 个地区代码。目前没有完整可计算规则，9 个城市/直辖市均以“条件不足”的规则缺口呈现。页面保留真实测算引擎和导出能力，但不会为了演示而补造比例、起付线或限额。任何测算结果都只是课堂估算，不代表最终结算结果，也不替代医保经办机构核定。

## 已收录地区

| 省级地区 | 首批城市 | 政策检索 | 金额测算状态 |
|---|---|---|---|
| 北京市 | 北京市 | 支持 | 条件不足 |
| 天津市 | 天津市 | 支持 | 条件不足 |
| 上海市 | 上海市 | 支持 | 条件不足 |
| 重庆市 | 重庆市 | 支持 | 条件不足 |
| 广东省 | 广州市 | 支持 | 条件不足 |
| 江苏省 | 南京市 | 支持 | 条件不足 |
| 黑龙江省 | 哈尔滨市 | 支持 | 条件不足 |
| 陕西省 | 西安市 | 支持 | 条件不足 |
| 浙江省 | 杭州市 | 支持 | 条件不足 |

省级地区用于政策检索；金额测算必须落到具体参保统筹城市。省级文件不能自动当作全省统一比例。当前缺口主要涉及险种、人员类别、医院等级、起付标准、分段比例和年度限额等完整证据。

## 功能

- 中文政策检索：jieba 分词、同义词扩展和 BM25 排序，可按省级地区、城市、政策类型和日期筛选。
- 意图识别：TF-IDF + 逻辑回归识别备案、待遇、结算、目录、急诊和其他问题；模型不可用时回退关键词方法。
- 可追溯数据：政策保留发布机构、文号、发布日期、官方链接、正文段落、核验日期和证据校验值。
- 状态化测算：区分“可计算”“条件不足”“暂无规则”“仅可检索”和“规则已失效”，只有完整规则才显示金额。
- 确定性计算：金额使用整数“分”，比例使用 `Decimal`，最终按 `ROUND_HALF_UP` 取整，并列出分段计算步骤。
- 隐私边界：公开部署默认只在当前浏览器会话保存历史，不让不同访客共享 SQLite 记录。
- 课程实验：保留 240 条意图数据、训练脚本、混淆矩阵、错误样例和模型与关键词基线对比。

## 快速开始

在 Windows PowerShell 中进入项目根目录：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python scripts\import_policy_package.py --db data\demo.db
streamlit run app.py
```

浏览器通常打开 `http://localhost:8501`。政策检索、规则匹配和页面显示不需要外部大模型或付费 API。

如果 PowerShell 阻止激活脚本，可只对当前终端进程放行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## 历史记录与隐私

程序通过环境变量选择历史保存方式，默认值为 `session`：

```powershell
$env:MEDICAL_INSURANCE_HISTORY_MODE = "session"
streamlit run app.py
```

- `session`：适合公网多人访问。历史只留在当前 Streamlit 会话，刷新或会话结束后可能丢失，不会把访客记录写进共享服务器数据库。
- `local`：适合单机课堂演示。历史写入 SQLite，可在一台电脑上保留记录。

单机持久化示例：

```powershell
$env:MEDICAL_INSURANCE_HISTORY_MODE = "local"
$env:MEDICAL_INSURANCE_DB_PATH = "data\demo.db"
streamlit run app.py
```

Streamlit Community Cloud 的公开地址也应在应用 Secrets 或环境变量中设置：

```toml
MEDICAL_INSURANCE_HISTORY_MODE = "session"
```

公开演示时不要使用 `local`。不同访客不能共享同一个 SQLite 数据库中的测算记录；`.streamlit/config.toml` 同时关闭了 Streamlit 使用统计上报和详细错误回显。

## 数据与覆盖边界

主要数据文件：

| 路径 | 用途 |
|---|---|
| `data/catalog/regions.json` | 地区代码、名称、层级和父子关系的唯一来源 |
| `data/catalog/coverage.json` | 每个地区的政策检索、规则和医院资料完成状态 |
| `data/policies/*.json` | 官方政策正文摘录及来源信息 |
| `data/rules/*.json` | 仅在条件、金额和证据完整时才保存的可计算规则 |
| `data/demo.db` | 已导入当前政策包的本地 SQLite 演示库 |
| `data/intents/` | 意图分类的原始与处理后数据 |
| `models/intent_classifier.joblib` | 已训练的问题分类模型 |
| `artifacts/intent/` | 指标、分类报告、混淆矩阵和错误样例 |

每个会影响金额或适用条件的规则字段都应有 `RuleEvidence`，并记录：

- 政策文档 ID；
- 正文段落 `anchor`；
- 与段落完全一致的 `quoted_text`；
- 从原文到结构化字段的 `derivation`；
- 核验人和核验日期。

如果缺少起付线、支付段、年度限额范围或备案条件，导入器不能自动补零、插值或借用相邻城市数据，而应生成 `RuleGap`。这会让页面显示“条件不足”，而不是显示一个容易被误认为真实报销结果的数字。

### 新增一个城市

1. 在 `data/catalog/regions.json` 中加入国家标准行政区划代码和父级关系；
2. 从医保局、政府门户等官方页面摘录政策正文，并记录 URL、文号、发布日期和核验日期；
3. 逐项建立证据，确认险种、人员类别、医院等级、备案情形、结算范围、有效期和金额字段；
4. 只有全部字段可核验时才建立规则；否则在 `coverage.json` 中记录 `RuleGap`；
5. 用人工算例复算，再运行全量测试和导入脚本。

不得从新闻摘要、相邻城市比例或常识推断金额。官方正文暂时打不开、文号与正文冲突或有效日期不明时，该地区仍可检索或标记为缺口，但不能变成“可计算”。

## 五分钟演示

1. 首页展示政策包 `1.2.0`、14 个地区代码和数据核验日期，说明“政策可检索”不等于“金额可计算”。
2. 在检索页搜索“广东 异地就医备案”和“北京 异地就医备案”，展示省级政策、官方链接、正文段落和检索排序。
3. 展开“识别过程”，解释分词、关键词基线、逻辑回归概率和最终采用结果。
4. 进入测算页，选择广州市、医院等级和备案情形，展示具体 `RuleGap`：缺少广州市起付标准、基础支付段和年度限额证据。
5. 说明系统没有生成猜测金额；展示证据字段、核验日期和无共享历史的公网模式。
6. 展示意图分类的真实测试指标和错误样例，说明模型是辅助工具，不是政策结论来源。

完整讲稿见 [docs/demo-script.md](docs/demo-script.md)。

## 模型实验与复现

重新训练意图分类模型：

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

测试集上关键词基线更好。项目保留这个结果并在报告中分析类别边界重叠和 `settlement` 召回率偏低的问题，不把模型包装成高准确率产品。

模型故障演示：

```powershell
$env:MEDICAL_INSURANCE_MODEL_PATH = "Z:\missing\intent.joblib"
streamlit run app.py
```

页面应显示关键词回退，政策检索仍可使用。演示后清理变量：

```powershell
Remove-Item Env:MEDICAL_INSURANCE_MODEL_PATH
```

## 测试与质量门禁

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest --cov=medical_insurance --cov-report=term-missing
```

公网部署前至少确认：

- 政策包导入成功，地区、文档和规则缺口数量符合 `coverage.json`；
- 产品数据中不存在虚构地区、虚构机构或虚构政策；
- 全量测试和 Ruff 通过；
- 条件不足时不显示金额卡和下载按钮；
- `MEDICAL_INSURANCE_HISTORY_MODE=session`；
- 页面能展示一条政策证据和一个规则缺口。

当前没有完整可计算规则，因此部署演示必须展示“条件不足”，不能声称已经完成真实金额测算。新增经核验的完整规则后，还必须补充人工算例并重新执行全量测试。

## 项目结构

```text
app.py                      Streamlit 首页
pages/                      政策检索、报销测算和历史页面
src/medical_insurance/      模型、地区、检索、规则、计算、存储和界面服务
scripts/                    数据准备、模型训练、政策导入和提交包脚本
data/                       地区目录、覆盖矩阵、政策、规则和意图数据
artifacts/intent/           冻结实验产物
models/                     已训练模型
tests/                      单元、集成、界面和课程交付测试
docs/                       数据字典、演示脚本和课程检查表
deliverables/               研究报告、PPT 和提交材料
```

## 常见问题

**页面提示没有政策包。** 先执行 `python scripts\import_policy_package.py --db data\demo.db`。

**为什么很多地区不能算金额？** 官方检索政策没有同时给出具体城市的险种、人员、医院等级、起付线、分段比例和限额。系统选择显示缺口，不用虚构数字填空。

**为什么页面没有显示金额？** 这是“条件不足”或“暂无规则”状态。只有完整、有效且唯一匹配的规则才显示金额和 Excel 下载按钮。

**测算结果能直接拿去报销吗？** 不能。页面只用于课程演示和政策理解，结果不代表最终结算结果，也不覆盖医保目录匹配、DRG/DIP、大病保险、医疗救助和商业保险。

**模型加载失败怎么办？** 检查 `models\intent_classifier.joblib`。模型不可用时，检索会回退关键词方法。

## 提交

正式提交前需要真实组号、成员信息、实际分工和可播放的答辩视频。自动打包命令：

```powershell
.\.venv\Scripts\python.exe scripts\package_submission.py `
  --group "第7组" `
  --title "异地就医医保政策解读、检索与报销测算系统" `
  --output deliverables
```

其中 `第7组` 只是测试值，正式材料必须替换为真实组号。打包器会拒绝空组号、`X`、缺少报告/PPT/视频、身份证号、手机号、邮箱、实名联系人以及缓存和数据库泄漏。
