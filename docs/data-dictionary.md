# 数据字典

所有文本文件使用 UTF-8。政策与规则是两类数据：政策文本供检索和展示，规则供确定性计算。检索命中的文字不能直接当作可执行公式。

## 1. 意图问题数据

文件：

- `data/intents/raw/questions.csv`：保存清洗前采集结果。
- `data/intents/processed/questions.csv`：保存规范化、复核和固定划分结果。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `sample_id` | 字符串 | 是 | 稳定唯一编号 |
| `question` | 字符串 | 是 | 用户问题原文 |
| `normalized_question` | 字符串 | 处理后必填 | 统一全半角、空白与标点后的检索文本 |
| `template_key` | 字符串 | 否 | 近重复模板组；独立问题为空 |
| `intent_label` | 枚举 | 是 | 六类主标签之一 |
| `label_note` | 字符串 | 否 | 标注边界或复核理由 |
| `source` | 枚举 | 是 | `self_written`、`course_demo` 或 `public_example` |
| `annotator` | 字符串 | 是 | 匿名成员编号 `A`–`D` |
| `reviewed` | 布尔 | 是 | 是否由第二位成员复核 |
| `split` | 枚举 | 处理后必填 | `train`、`validation` 或 `test` |

标签定义：

| 标签 | 中文含义 | 典型问题 |
|---|---|---|
| `filing` | 备案 | 备案渠道、材料、时限、类型、未备案补救 |
| `benefits` | 待遇 | 起付线、支付比例、限额、待遇差异 |
| `settlement` | 结算 | 直接结算、手工报销、凭证、流程 |
| `directory` | 目录 | 药品、诊疗项目、耗材是否在目录内 |
| `emergency` | 急诊 | 急诊抢救、视同备案和特殊材料 |
| `other` | 其他 | 问候、界面请求、无法判断或跨类且无主次 |

固定数据摘要：

- 总数：240 条。
- 每类：40 条。
- 复核：240 条，复核率 100%。
- 划分：训练 148、验证 43、测试 49。
- 随机种子：42。
- 规范化数据 SHA-256：`df38d72d8d5983e886fba6f9cd136c71e73b20d428fe55f18aa37138a33db5b2`。

## 2. 政策文档

文件：`data/policies/<document_id>.json`，一个文件保存一份政策。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | 稳定唯一 ID |
| `title` | 字符串 | 政策标题 |
| `document_number` | 字符串 | 文号，无文号可为空 |
| `issuer` | 字符串 | 发布机构 |
| `published_at` | ISO 日期 | 发布日期 |
| `effective_from` | ISO 日期 | 生效日期 |
| `effective_to` | ISO 日期或 `null` | 失效日期 |
| `region_code` | 字符串 | 地区代码 |
| `region_name` | 字符串 | 地区显示名 |
| `region_role` | 枚举 | `insured`、`treatment`、`both` 或 `general` |
| `policy_type` | 枚举 | `filing`、`benefits`、`settlement`、`directory`、`emergency` |
| `source_url` | 字符串 | 官方来源；虚构文档可为空，`official` 或 `mixed` 包中的非虚构文档必须是 `http(s)` 链接 |
| `retrieved_at` | ISO 日期 | 数据整理日期 |
| `version` | 字符串 | 数据版本 |
| `tags` | 字符串数组 | 检索标签和同义词 |
| `summary` | 字符串 | 人工摘要，不补写原文没有的事实 |
| `sections` | 数组 | 可检索段落，至少一段 |
| `interpretation` | 对象或 `null` | 模板化解读的结构化依据 |

`sections` 元素：

| 字段 | 类型 | 说明 |
|---|---|---|
| `heading` | 字符串 | 段落标题 |
| `text` | 字符串 | 段落原文或课程演示文本 |
| `anchor` | 字符串 | 文档内稳定锚点，必须唯一 |

`interpretation` 的四个列表均为 `{text, anchor}` 数组：

- `applicable_conditions`：适用条件。
- `filing_tips`：办理提示。
- `benefit_points`：待遇要点。
- `cautions`：注意事项。

## 3. 可计算规则

文件：`data/rules/<group>.json`，每个文件保存一个规则数组。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | 稳定唯一规则 ID |
| `source_document_id` | 字符串 | 关联政策文档 |
| `source_anchor` | 字符串 | 关联政策段落 |
| `insured_region_code` | 字符串 | 参保地 |
| `treatment_region_code` | 字符串 | 就医地 |
| `insurance_type` | 枚举 | `employee` 或 `resident` |
| `person_category` | 枚举 | 人员类别 |
| `filing_type` | 枚举 | `long_term`、`referral`、`emergency` 或 `none` |
| `hospital_level` | 枚举 | `primary`、`secondary` 或 `tertiary` |
| `deductible_fen` | 非负整数 | 起付线，单位分 |
| `reimbursement_rate` | 十进制字符串 | 支付比例，范围 `0` 到 `1` |
| `annual_cap_fen` | 非负整数或 `null` | 年度限额，单位分 |
| `effective_from` | ISO 日期 | 规则生效日 |
| `effective_to` | ISO 日期或 `null` | 规则失效日 |
| `version` | 字符串 | 规则版本 |
| `notes` | 字符串 | 适用范围及演示说明 |

## 4. 测算输入与结果

`CalculationInput` 的金额字段：

| 字段 | 单位 | 含义 |
|---|---:|---|
| `total_cost_fen` | 分 | 医疗总费用 |
| `full_self_pay_fen` | 分 | 目录外全自费 |
| `partial_first_self_pay_fen` | 分 | 乙类先自付 |
| `remaining_cap_fen` | 分或 `null` | 本年度基本医保剩余限额 |

输入校验要求：

- 所有金额不能为负。
- 目录外全自费和乙类先自付之和不能超过总费用。
- 人员类别应与保险类型匹配。
- 结算日期必须命中有效规则；只有过期规则时不出估算结果。

核心公式：

```text
政策范围内费用 = max(总费用 - 目录外全自费 - 乙类先自付, 0)
实际起付线 = min(政策范围内费用, 规则起付线)
可支付基数 = max(政策范围内费用 - 实际起付线, 0)
未封顶支付额 = ROUND_HALF_UP(可支付基数 × 支付比例)
基本医保支付 = min(未封顶支付额, 可用限额)
限额损失 = 未封顶支付额 - 基本医保支付
个人负担合计 = 总费用 - 基本医保支付
```

## 5. 实验产物

| 文件 | 内容 |
|---|---|
| `artifacts/intent/metrics.json` | 数据哈希、划分、候选 `C`、验证/测试指标和基线 |
| `artifacts/intent/classification_report.csv` | 每类 precision、recall、F1、support |
| `artifacts/intent/confusion_matrix.csv` | 六类混淆矩阵，行是真实标签，列是预测标签 |
| `artifacts/intent/error_cases.csv` | 测试集错误问题、真实标签、预测标签和置信度 |
| `artifacts/intent/dataset_summary.json` | 样本数、类别数、复核比例和输出哈希 |

标签顺序固定为：

```text
filing, benefits, settlement, directory, emergency, other
```

## 6. 医院推荐证据包

文件：`data/hospitals/<city_code>.json`，每个文件保存一个城市的医院证据数组。医院、专科、医生和评价汇总都必须来自可核验的公开页面，不能用虚构机构或模拟患者评论填充。

`HospitalEvidence` 主要字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `hospital_id` | 字符串 | 稳定唯一医院 ID |
| `name` | 字符串 | 医院名称 |
| `city_code` | 六位字符串 | 只允许推荐该城市内的医院 |
| `address` | 字符串 | 官方页面披露的地址 |
| `hospital_level` | 枚举 | `tertiary` 等医院等级 |
| `emergency_department` | 布尔 | 官方页面是否明确披露急诊能力 |
| `official_site_url` | HTTPS URL | 医院官方网站 |
| `grade_sources` | 非空数组 | 医院等级来源 |
| `specialties` | 非空数组 | 科室和重点专科证据 |
| `doctors` | 非空数组 | 与科室匹配的医生官方简介 |
| `reviews` | 数组 | 可核验评价汇总；缺失时为空数组 |
| `checked_at` | ISO 日期 | 本字段包核验日期 |
| `next_review_at` | ISO 日期 | 下次复核日期 |

`SourceEvidence` 字段：`source_id`、`institution`、`url`、`title`、`published_at`、`checked_at`。`published_at` 只有页面明确给出时才填写；无法确认发布日期时留空，不能猜测。

`SpecialtyEvidence` 字段：`department_code`、`department_name`、`designation`、`source`。`designation` 只能使用模型声明的国家/省级重点专科或政府认可类别。

`DoctorEvidence` 字段：`doctor_id`、`name`、`professional_title`、`department_code`、`specialty`、`official_profile_url`、`source_checked_at`。医生资料超过 365 天未核验时，不得进入当前推荐排序。

`ReviewEvidence` 字段：`platform`、`source_url`、`rating`、`rating_scale`、`review_count`、`collected_at`、`scope`、`department_code`。当前只保存评价总数等聚合数字，不保存患者评论和个人信息。

评价规则配置文件是 `data/catalog/review_sources.json`：

| 字段 | 当前值 | 含义 |
|---|---:|---|
| `minimum_review_count` | 20 | 少于该数量显示“证据不足” |
| `prior_weight` | 20 | 贝叶斯平滑的先验权重 |
| `prior_mean` | 0.7 | 贝叶斯平滑的先验均值 |
| `half_life_days` | 365 | 评价时间衰减半衰期 |
| `allowed_platforms` | `dianping`、`haodf` | 允许作为证据的公开平台白名单 |

推荐服务先把病情文本在本地映射为科室；映射不唯一或无法判断时要求用户手动确认科室。急症关键词优先于普通推荐。评分只用于同一城市、同一科室内的透明比较，并分别展示医院等级、重点专科、医生匹配和评价证据，不生成诊断或治疗建议。

## 7. 匿名历史记录

SQLite 表 `calculation_history` 保存：

- 自增记录 ID。
- UTC 创建时间。
- 测算输入与结果快照 JSON。
- 规则 ID 和政策版本。

该表不保存病情原文、检索问题正文、姓名、身份证号、手机号或病历。公开部署默认使用 Streamlit `session_state`，不把历史写入服务器共享 SQLite。数据库文件 `demo.db` 是本机运行产物，不进入提交包。

## 8. 当前真实数据边界

当前政策包：

- 名称：异地就医政策检索与演示测算包。
- 版本：`1.5.0`。
- 地区：4 个直辖市、5 个省级地区及其首批城市，共 14 个行政区划代码。
- 政策：14 份带官方来源的政策正文摘录。
- 金额规则：174 条真实住院规则；其中广州职工医保 48 条、北京居民医保 24 条、天津居民医保 48 条、上海居民医保 24 条、杭州职工和居民医保 30 条。
- 证据缺口：8 条官方证据 `RuleGap`。
- 医院：9 个城市的 18 家已核验医院；评价汇总只出现在有公开聚合数字的医院。
- 数据性质：`official`；产品目录中不再包含虚构地区、虚构政策和虚构金额规则。

所有政策文档必须保留 `source_url`、发布机构、文号（有则填）、发布日期和生效日期。上海、重庆等页面未明确给出正式施行日期时，`effective_date_status` 保持 `pending_verification`，不能猜测日期。

省级政策用于检索和解释，不能自动当作全省统一金额规则。广东、江苏、黑龙江、陕西和浙江的省级条目负责政策检索；首批城市分别为广州、南京、哈尔滨、西安和杭州。当前可计算的真实规则覆盖北京居民医保、天津居民医保、上海居民医保、广州职工医保、杭州职工和居民医保。重庆、南京、哈尔滨、西安以及其他证据不足险种继续显示“条件不足”。计算引擎支持同一规则内的第二支付层，但当前政策包尚未纳入完整的上海职工住院规则。

规则匹配到唯一合法候选时显示精确金额；只缺年龄、缴费档次、退休批次或医院子类型等可选条件时，系统汇总合法候选并显示报销范围，同时说明形成上下界的条件。起付线、支付比例、年度限额范围或备案条件等核心证据缺失时，不得补零、插值、借用相邻城市数据或输出金额，只能保留 `RuleGap`。杭州 40 万元/30 万元是统筹基金参与支付的最高医疗费用限额，不是固定基金支付封顶。

新增或更新真实地区时，应逐项核对官方来源、适用范围、人员类别、医院等级、备案类型、年度限额和有效期；只有完成结构化规则审核和回归测试后，才能开放该地区的金额测算。医院推荐和金额测算是两个独立状态：医院可推荐不代表金额可计算。
