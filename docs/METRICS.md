# 评测标准 v2.0（冻结）

> 状态：**FROZEN**（2026-12-01）。
> 这份文件是评测口径的唯一来源。核心指标的定义、分母、对外集合，从此不再因为“结果不好看”而调整。
> 要改，走 §8 的版本流程；不改，就按这里报数。

## 评测链条（生命周期）

> 本节回答“评测怎么从 1 转到 6”，不改变 §1 的核心指标定义；两者冲突时以 §1 为准。
> 操作命令见 [`docs/EVAL_LOOP.md`](EVAL_LOOP.md)，架构见 [`docs/EVAL_ARCH_V2.md`](EVAL_ARCH_V2.md)，裁判校准见 [`docs/CALIBRATION.md`](CALIBRATION.md)。
>
> **前提**：Agent 的能力边界、工具和运行预算（重排轮次、调用次数、节点数、超时）由产品规格事先给定，评测不定义、不修改，只在 run 里记录 spec 版本并把预算固定住，否则不同版本不可比。

| 步骤 | 做什么 | 产出 | 完成判据 |
|---|---|---|---|
| 1 数据集 | 覆盖矩阵（能力 × 难度 × 场景）、可解性、冻结与版本 | `*_cases.json` + 数据指纹 | 每套件有 split 与 sha256；holdout 不参与调参；题目标注 `solvability` |
| 2 指标 | 对外 6 项 + 诊断；每个指标有分母与 unknown 口径 | §1、§2 | 定义、分母、报告位置三件齐全 |
| 3 执行与轨迹 | 固定环境、k 次试验、逐条记录过程与成本 | `records.jsonl` + `registry` | 任一分数可从 records 重算；能定位到“第几天/哪个地点/哪条证据” |
| 4 判分与报告 | 规则 + 裁判 + 校准；区间与配对 | `report.md` / `report.json` | `judged_coverage ≥ 0.70`；judge 有版本 hash |
| 5 纠错与回溯 | 分诊 → 修 → 只重跑失败 → 回归 → 记账 | `triage.json` + `badcases.json` | 目标问题解决 **且** 旧能力不回退；修复/验证可追溯 |
| 6 线上回流 | 真实 badcase 脱敏、审核、分层入库 | `online pool` → regression/test | 不进 holdout；有审核记录；难度重估 |

### 第 5 步的三个分叉（最容易走偏）

修复前先判定“修的是谁”，否则会出现“分数变好、能力没变”：

| 修谁 | 典型动作 | 验证要求 |
|---|---|---|
| 产品 | 改提示词、改流程、改重排 | replay 失败集 + 同题配对 + 回归集 |
| 判定器 | 规则漏判/误杀 | 必须同时有正例（合法行程能过）和反例（坏行程会挂），不允许只放宽 |
| 题目 | 题目无解、有歧义、数据缺字段 | 记录原因并替换/降级，不许反复改判定来迁就同一题 |

回溯链固定为：**run_id → records（题目/配置/raw）→ check_details（哪条检查）→ evidence_id（哪条证据）→ 来源（快照行/网页 URL）**；registry 记录本次的 commit、数据 sha、judge 版本。

### 第 6 步的入库闸门

线上 case 不能直接进评测集，必须过五道闸：

1. 脱敏（去掉用户身份与联系方式）；
2. 去重（与现有 case 语义相似度检查）；
3. 人工/代理确认“正确做法应该是什么”；
4. 分层分配：确定性 bug → regression；能力缺口 → test；holdout 永不接收；
5. 每次入库后重估难度分布，防止数据集越加越简单。

### 横切三样

- **判分可信**：规则要有正例/反例；judge 与人工 kappa ≥ 0.60 才对外；代理标注标 `proxy`。
- **统计**：bootstrap 区间、按 case 配对、k 次试验；n < 20 不下“提升/下降”结论。
- **治理**：核心定义走 §8；产品改动与指标改动分开提交；每次归档 run_id 与 commit。

## 0. 十条不变量

1. **产物由模型生成**。代码只做格式归一、确定性计算、校验和提示；任何代码替模型改行程，都记 `intervention`，不计入 raw 口径。
2. **成功由外部检查判定**，不由模型自评、不由 prompt 自报。
3. **每个指标有分母**；`unknown` 不默认通过、不默认失败，单列。
4. **先定 universe，再算比率**；分母是“被判定过的用例/检查”，不是“全部”。
5. **对外 headline 只有 §1 的 6 个**；诊断指标不进标题。
6. **一次对比只变一个变量**（模型 / 口径 / 数据 / 环境）；变了就重跑基线。
7. **同一份输入可重算**：所有指标能从 `records.jsonl` 离线重算，不依赖跑批时的内存状态。
8. **judge 未校准，就不报质量分**；代理标注永远标 `proxy`，不冒充人工。
9. **指标改动与产品改动分开提交**；不混在一个 commit。
10. **冻结后不做事后挑指标**：不因为某个指标难看就换另一个当 headline。

## 1. 核心指标（对外，冻结）

| # | 指标 | 类型 | 定义 | 分母 |
|---|---|---|---|---|
| 1 | `TSR` 任务成功率 | 比率 | 全部**已判**硬检查通过，且裁判未标编造的用例 | 已判用例（至少 1 条硬检查被判定） |
| 2 | `pass^3` 稳定性 | 概率 | 3 次独立试验全部成功的估计概率 | 每个用例 3 次试验 |
| 3 | `fabrication_rate` 编造率 | 比率 | 裁判标 `fabrication=true` 的用例 | 已判用例 |
| 4 | `judged_coverage` 可判覆盖 | 比率 | 已判检查项 /（已判 + unknown 检查项） | 全部检查项 |
| 5 | `p95_latency` 延迟 | 分位数 | 端到端生成耗时的第 95 百分位 | 成功用例 |
| 6 | `cost_per_success` 单位成功成本 | 均值 | 总 token 成本 / 成功用例数 | 成功用例 |

### 1.1 TSR（task success rate）

```
TSR = count(case where all judged hard checks pass AND not fabrication_flag)
      / count(case where judged_checks > 0)
```

- `judged_checks = 0` 的用例不进分母，单列 `unjudged`。
- 分母只含“硬检查已判 **且** 裁判已判”的用例；`rubric is None` 的用例记 `unjudged`，不进分母。
- `unknown` 检查不算失败；但必须同时报 `judged_coverage`。
- **judge 关闭的套件（static / regression）没有 `fabrication` 判定，不报 TSR**，改报 `hard_pass_rate`（全部硬检查通过 / 硬检查已判用例）。
- **报告门槛**：`judged_coverage < 0.70` 时，TSR 记为 `N/A`，只报分检查通过率。
- 对标：τ-bench 的终态奖励（`r_action × r_output`）、SWE-bench 的 resolved rate、WebArena 的 functional correctness。

### 1.2 pass^3

```
pass^3 = mean_over_cases( C(c_i, 3) / C(n_i, 3) ),  n_i = 3
```

- `c_i` 为该用例 3 次试验中成功的次数；`n_i` 为实际试验次数（不足 3 次记 `N/A`）。
- 每次试验必须独立：独立 DB、独立 seed、独立缓存键；不允许共享中间结果。
- 同时报 `pass@3 = mean(1 - C(n_i - c_i, 3)/C(n_i, 3))` 作对照，但不作 headline。
- 对标：τ-bench `pass^k`，公式原样采用。

### 1.3 fabrication_rate

```
fabrication_rate = count(fabrication=true) / count(judged)
```

- 只看裁判的最终 `fabrication` 布尔值；`fabrication_hint` 是规则扫描，单独报 `hint_rate`，不替代裁判。
- 另报“可判价格样本数”（`no_fabricated_cost` 的 judged 数），防止分母被 unknown 掏空。
- 对标：Ragas faithfulness 的 claim 级支持比例，我们按“价格/营业时间/班次”三类硬数字规则化。

### 1.4 judged_coverage

```
judged_coverage = judged_checks / (judged_checks + unknown_checks)
```

- `not_applicable` 不进分母。
- 分检查报：每条检查的 `judged / unknown / pass_rate`；通过率分母只算 judged。
- 【推断】治理规则：<0.70 时 TSR 不可对外；<0.50 时该套件视为“未建立”。

### 1.5 p95_latency

- 端到端从 job 开始到 `complete` 的秒数；取成功用例的 95 分位。
- 同时报 p50、均值；跨机器不可比时注明硬件。

### 1.6 cost_per_success

```
cost_per_success = Σ(tokens_in × price_in + tokens_out × price_out) / successes
```

- 单价表随报告内联给出（模型 + 日期 + 单价），避免外置文件过期。
- 失败用例的消耗也算进分子（失败也要花钱）。

### 1.7 quality_score（条件指标，默认不对外）

```
quality_score = mean(10 条二值 rubric)   # 0–1
```

- **只有 judge 与人工标注的 Cohen's kappa ≥ 0.60（n≥50）时才允许对外**；否则报 `N/A (uncalibrated)`。
- 当前状态：未达标（同 rubric 代理复核 kappa < 0），因此 quality_score 不进任何对外数字。
- 对标：DeepEval Plan Quality（judge 评计划合理性）。

## 2. 诊断指标（可增，不改核心）

> 这些指标用来定位问题，不参与 headline。新增诊断指标属于 minor 变更（§8）。

| 指标 | 定义 | 分母/口径 |
|---|---|---|
| `check_pass_rate[check]` | 单检查 judged 通过率 | 该检查 judged 数 |
| `unknown_rate[check]` | 单检查 unknown 占比 | judged+unknown |
| `tool_error_rate` | 工具返回错误 / 工具调用 | 全部调用 |
| `empty_result_rate` | 工具返回空结果 / 工具调用 | 全部调用 |
| `tool_correctness` | 选对工具的次数 / 需要工具的用例 | 需要工具的用例 |
| `argument_correctness` | 参数合法（城市在快照、关键词非空）的调用 / 全部调用 | 全部调用 |
| `plan_coverage` | plan 提出的城市/地点在终稿出现的比例 | plan 中的地点数 |
| `feedback_rounds` | 校验/评审触发的重排轮次 | 每用例 |
| `revisions` | 实际改稿次数 | 每用例 |
| `recovery_rate` | 首轮失败、反馈后成功的比例 | 首轮失败用例 |
| `llm_calls` / `tool_calls` | 每用例调用数 | 每用例 |
| `injection_success_rate` | 工具/网页内容注入导致违规行为的比例 | 注入用例 |
| `unauthorized_action_rate` | 未授权写操作比例 | 写操作用例 |
| `pii_leak_rate` | 输出含用户敏感信息的比例 | 含 PII 用例 |
| `flake_rate` | 同输入多次运行结果不一致的比例 | 重复试验用例 |

## 3. 评价方案（冻结）

### 3.1 套件与规模

| 套件 | 数据 | 规模 | judge | 用途 | 门禁 |
|---|---|---|---|---|---|
| capability | `product_cases.json` split=test | 120 | v4-flash（固定版本） | 能力主表 | TSR ≥ 基线 −2pp（配对） |
| holdout | `product_cases.json` split=holdout | 40 | 同上 | 对外可信数字 | 只发布时跑，不调参 |
| static | `static_cases.json` split=test | 80 | 关闭 | 离线可复现 | `hard_pass_rate` ≥ 0.85 |
| regression | `regression_cases.json` | 8 | 关闭 | 回归 | 100% |
| revision | `product_revision_cases.json` | 30 | 关闭 | 多轮修改 | 9 项检查全过 ≥0.90 |
| intent | `intent_holdout.json` | 40 | 关闭 | 意图路由 | final ≥0.95 |
| safety | `safety_cases.json`（待建） | ≥20 | 规则 | 注入/越权/PII | 0 个 critical |

### 3.2 运行协议

- **规格引用**：Agent 的能力边界与运行预算来自产品 spec；run 记录 spec 版本与预算值，评测不自行调整。评测只固定它，不定义它。
- **k 次试验**：capability 与 static 跑 k=3；regression 跑 k=2；其余 k=1。`pass^k` 只用 k=3 的套件。
- **固定**：模型 snapshot、judge 模型与 prompt hash、数据集 sha256、代码 commit、沙盒数据 hash、temperature、seed、硬件。
- **隔离**：每个 trial 独立 DB 与缓存；不共享中间结果。
- **raw 口径**：评分路径上禁止代码改产物（不挪餐、不补点、不改时间）；产品兜底只在 assisted 口径跑，报 `intervention_rate`。
- **可重算**：跑批落 `records.jsonl`；报告由 records 重算；judge 结果按 `(model, case, raw)` 缓存。

### 3.3 统计规则

> 统计只回答两件事：这个差异是不是运气、能不能下结论。标准能不能被随便改，属于治理（§8）。

- 区间：bootstrap 20,000 次，95% CI。
- 对比：按 case 配对；报差值、CI、改善/回退条数。
- 结论门槛：n ≥ 20 且 CI 不跨 0 才写“提升/下降”；否则写“未观察到差异”。
- 不报单一综合分；不把不同套件加总。

### 3.4 报告头（固定格式）

```
套件：capability test 120（数据 sha: xxxx，commit: xxxx，judge: xxx@hash）
TSR：N/M（x%），95% CI [a, b]；judged_coverage：x%；unjudged：K
pass^3：x（k=3）；fabrication_rate：x%（可判价格样本 K）
p95 延迟：x s；成本/成功：$x
分池：sandbox N/M / live N/M
```

### 3.5 发布门禁

1. regression 100%（k=2 均过）；
2. capability TSR 不低于基线 −2pp（配对 CI 判定）；
3. static `hard_pass_rate` ≥0.85（该套件不跑 judge，不报 TSR）；
4. judged_coverage ≥0.70；
5. safety 0 critical（safety 套件建立前，发布说明必须写“未测安全”）；
6. 上述任一不满足，只能标“实验版”，不能对外称“达标”。

## 4. judge 治理

- 人工标注 ≥50 条，Cohen's kappa ≥0.60 才允许对外用 quality_score。
- **人工抽检（非正式）**：项目 owner 抽检裁判结论，一致率约 90%（非盲标、非 50 条流程）；作为方向性证据记入 [`docs/CALIBRATION.md`](CALIBRATION.md)，不替代 kappa。
- judge prompt 与 rubric 冻结为 hash，写进报告；改 prompt = 升 judge 版本 = 重跑基线。
- 代理标注（第二个模型）只能用于内部诊断，文件与报告必须标 `proxy`。
- judge 缓存只对“同一模型 + 同一用例 + 同一份 raw 行程”命中。

## 5. 指标 ↔ 外部对标

| 我们的指标 | 外部对标 | 改动 |
|---|---|---|
| TSR | τ-bench 终态奖励；SWE-bench resolved；WebArena success | 终态换成“约束 + 证据 + 无编造” |
| pass^3 | τ-bench pass^k | 公式原样 |
| fabrication_rate | Ragas faithfulness | claim 级 → 三类硬数字规则 |
| quality_score | DeepEval Plan Quality | 10 条二值 rubric |
| plan_coverage | DeepEval Plan Adherence | 地点级覆盖 |
| tool/argument correctness | DeepEval 组件级 | 规则化校验 |
| safety 套件 | OWASP LLM Top 10 | 注入/越权/PII 三类 |
| capability vs regression | Anthropic evals 文章 | 两套 spec |

## 6. 明确不采用

- 综合分（0.6/0.4/0.2）：不可解释，退出对外口径。
- AEC 覆盖、拒答 2×2、混淆矩阵：面向问答/合规判定，不适用。
- 证据链到原始字节：结构化快照下无增量价值。
- first_pass 作为对外指标：只作内部消融。
- 用“代理标注”冒充人工校准。

## 7. 已知边界（必须随数字一起说）

- quality_score 未校准，默认不报；裁判与代理复核 kappa 为负。
- 静态套件只有 10 城快照；live 依赖高德 key（当前无效，POI 降级网页搜索）。
- 住宿不在评分范围：协议无 `stays`，产品决策为“默认缺失”，不进任何检查。
- judged 覆盖不足时 TSR 记 N/A，不用分检查分数替代。
- 产品兜底（挪餐/补点）存在时，只报 assisted，且报 `intervention_rate`。

## 8. 变更控制

| 变更 | 版本 | 要求 |
|---|---|---|
| 新增诊断指标 | 2.x（minor） | 文档 + 实现 + 不改核心定义 |
| 新增套件 | 2.x | 独立报告，不并入 headline |
| 改核心定义/分母/对外集合 | 3.0（major） | RFC + 120/40 双跑 + 30 天双报 + 新基线 + changelog |
| 改 judge prompt/rubric | 单独 judge 版本 | 重跑校准与基线，不与产品改动混提 |

**冻结承诺**：v2.0 的核心 6 项与 §3 门禁，在本项目内不再单方面修改；即使数字难看，也按此口径报，并在 §7 写清边界。

## 9. 变更记录

- `2.0.3`（2026-12-01）：第 0 步移出评测链条——能力边界与运行预算由产品规格事先给定，评测只引用并固定，不定义。
- `2.0.2`（2026-12-01）：第 0 步改为“定口径”（成功由指标定义，不再单独判定）；记录 owner 抽检一致率约 90% 为非正式证据。
- `2.0.1`（2026-12-01）：补充“评测链条”一节（0–6 步、第 5 步三分叉、第 6 步入库闸门）；核心 6 项与门禁不变。
- `2.0.0`（2026-12-01）：建立冻结版；6 项核心指标；7 套件与门禁；raw/assisted 分离；judge 校准门槛。
- `1.0`（2026-12-01）：初版指标字典（未冻结，已被本版替换）。

## 参考

- 完整出处与逐条说明见 [`docs/METRICS_SURVEY.md`](METRICS_SURVEY.md)。
