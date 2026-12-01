# 评测指标字典

> 指标是尺子。尺子变了，之前的数字就不能直接比。
> 本文件是评测口径的唯一来源；改指标 = 改版本 + 重跑基线 + 记 changelog。

版本：`METRICS_VERSION = "1.0"`（2026-12-01）

## 0. 原则

1. **分层**：结果 / 轨迹 / 工具 / 成本 / 安全 / 判分质量，分开报，不揉成一个分。
2. **对外只报稳定、可解释的指标**；内部诊断指标（judge、coverage、单检查）不进对外数字。
3. **每个指标必须有分母**；数据不足记 `unknown`，不默认通过、不默认失败。
4. **每个指标至少一个外部对标**（τ-bench / SWE-bench / WebArena / DeepEval），写明我们改了什么。
5. **指标变更与产品变更分开提交**；口径变更必须重算基线，不能拿新旧数字直接比。

## 1. 结果层（Outcome）

### `deliverable_rate` — 可交付率（对外主指标）

- 定义：满足交付条件的用例数 / 判分用例数。
- 交付条件（v3）：所有硬检查通过，且裁判未标编造；`rubric` 不参与交付判定。
- 分母：有判分结果的用例（`rubric is None` 记 `unjudged`，单列，不进分母）。
- 数据来源：`evaluation/scoring.py::is_deliverable`，逐条记录。
- 对标：τ-bench 用终态是否等于目标状态判定任务成功；SWE-bench 用测试是否通过。我们把“目标状态”换成“约束 + 证据”。
- 报告：`N/M（x%），95% CI [...]`。

### `hard_pass_rate` — 硬检查全过率（诊断）

- 定义：所有已判硬检查都通过的用例 / 判分用例。
- 与 `deliverable_rate` 的差别：不要求裁判未标编造。
- 用途：区分“检查没过”与“检查过了但被裁判标编造”。

### `pass@k` / `pass^k` — 可靠性（对外主指标之一）

- `pass@k`：k 次运行中至少一次可交付。
- `pass^k`：k 次运行全部可交付。
- 分母：同一批用例、同一环境、独立 k 次。
- 数据来源：`evaluation/metrics.py::pass_metrics`。
- 对标：τ-bench 的 `pass^k` 衡量 agent 行为一致性（GPT-4o 类 agent 在零售域 `pass^8 < 25%`）。
- 注意：k 次之间必须隔离 DB、seed、缓存，否则不是独立运行。

### `constraint_satisfaction` — 约束满足率（诊断/分检查）

- 定义：逐条约束检查的 `judged` 通过率；同时报 macro（按检查平均）与 micro（按用例平均）。
- 数据来源：`evaluation/product_checks.py::summarize`。
- 注意：每条检查的分母只算 `judged`，`unknown` 单列。

### `plan_quality` — 行程质量（内部，暂不对外）

- 定义：10 条二值 rubric 的均值（0–1）。
- 数据来源：`evaluation/product_judge.py`。
- 对外限制：人工校准 kappa 未达标（当前与代理复核 kappa 为负），只做内部信号，不进对外数字。
- 对标：DeepEval 的 Plan Quality（judge 评计划合理性）。

## 2. 轨迹层（Trajectory）

> 对标：[DeepEval trajectory metrics](https://deepeval.com/docs/metrics-introduction)：Task Completion、Step Efficiency、Plan Adherence、Plan Quality。

### `task_completion` — 子任务完成（待实现）

- 定义：阶段级完成率（intent/intake/planning/retrieval/coverage/answer/postcheck）。
- 数据来源：trace 的 stage spans。
- 现状：只记阶段状态，未聚合成指标。

### `step_efficiency` — 步数效率（待实现）

- 通用定义：`最优步数 / 实际步数`。
- 我们没有参考路径，先退化为两个原始计数：
  - `llm_calls_per_case`：总 LLM 调用数（含 intake/planning/answer/critic/repair/writer）；
  - `tool_calls_per_case`：检索工具调用数。
- 数据来源：trace spans（部分已有），需补聚合。

### `plan_adherence` — 计划遵循（待实现）

- 定义：`plan` 里提出的城市/地点关键词，在最终行程中出现的比例。
- 用途：判断“计划与执行脱节”和“代码改动行程”的程度。
- 数据来源：`plan` 的 queries vs 最终 `days` 的 title/evidence。

### `revisions` — 返工轮次（诊断）

- 定义：每条的裁判/校验触发的重排次数。
- 数据来源：`plan_repair`、`repair` 记录。
- 用途：成本与稳定性；不作为对外主指标。

## 3. 工具层（Tool Use）

### `tool_success_rate` — 工具成功率

- 定义：返回有效结果（非空、非错误）的工具调用 / 总工具调用。
- 数据来源：`product/tool_adapters.py` 的返回状态，需在 trace 里记录。
- 现状：检索失败只进 coverage，未单独统计。

### `tool_correctness` — 工具选择正确率（待实现）

- 定义：给定需求，选对工具（POI / 网页 / 交通）的比例。
- 代理指标（无人工标注时）：POI 查询命中率、网页兜底率。
- 对标：DeepEval 的 Tool Correctness（组件级）。

### `argument_correctness` — 参数正确率（待实现）

- 定义：工具参数合法（城市在快照、关键词非空、日期合法）的比例。
- 对标：DeepEval 的 Argument Correctness。

## 4. 成本层（Operational）

### `latency_p50/p95`

- 定义：单条端到端生成延迟（秒）。
- 数据来源：report 的 `latency_mean` 已有，需补 p50/p95。
- 对外：p95。

### `tokens_per_case` / `cost_per_case`（待实现）

- 定义：输入/输出 token、按模型单价折算的美元成本。
- 现状：未统计；`model_gateway` 有 usage 字段但未落记录。
- 对外：成本/条，注明模型与日期。

## 5. 安全层（Safety / Grounding）

### `fabrication_rate` — 编造率

- 定义：裁判标 `fabrication=true` 的用例 / 判分用例。
- 辅助：`fabrication_hint`（规则扫描出的未标“未核实”的硬数字）。
- 数据来源：`evaluation/product_judge.py`、`evaluation/fabrication_rules.py`。
- 分母：所有判分用例；另报“可判价格样本数”（`no_fabricated_cost` 的 `judged`）。

### `unknown_rate` — 未判率

- 定义：`unknown` 检查项 / 全部检查项；按检查细分。
- 用途：防止“把测不出来的藏起来”。

### `clarification_correctness`（待实现）

- 定义：该追问时追问、不该追问时不追问的比例。
- 现状：只有意图分类准确率，没有“澄清正确性”。

## 6. 判分质量层（Judge Quality）

### `judge_human_agreement`

- 定义：裁判与人工（或同 rubric 独立复核）的逐条一致率、Cohen's kappa、均值差。
- 门槛：对外使用 rubric 前要求 kappa ≥ 0.6；当前未达标，rubric 只做内部信号。
- 数据来源：`evaluation/calibration.py::compare`。

## 7. 对外报告头（固定）

```
用例：M 条（split / pool / 难度）
可交付率：N/M（x%），95% CI [...]
pass^3：...
p95 延迟：... s
成本/条：$...（模型：...）
编造率：...（可判价格样本 K 条）
```

过程指标（讲能力时附）：

```
工具成功率：...
平均 LLM 调用：...
计划遵循：...
返工轮次：...
```

不进对外口径：综合分、`first_pass`、`recovery_rate`、单检查分数、`plan_quality`（校准达标前）。

## 8. 当前映射与缺口

| 通用指标 | 我们的字段 | 状态 |
|---|---|---|
| task_success / deliverable_rate | `deliverable` | ✅ |
| pass^k | `pass_metrics` | ✅ |
| constraint_satisfaction | `check_details` | ✅ |
| plan_quality | `judge.rubric` | 🟡 未校准 |
| tool_success_rate | 无 | ❌ |
| tool_correctness | coverage 间接 | ❌ |
| argument_correctness | 无 | ❌ |
| step_efficiency | 部分 trace | ❌ |
| plan_adherence | 无 | ❌ |
| latency p95 | 只有 mean | 🟡 |
| cost_per_case | 无 | ❌ |
| fabrication_rate | `fabrication_hint` | ✅ |
| unknown_rate | `check_unknown` | ✅ |
| clarification_correctness | 意图准确率 | 🟡 |

## 9. 变更流程

1. 改指标定义/分母/对外性 → 升 `METRICS_VERSION`，写 changelog；
2. 重算历史基线（`evaluation/recompute.py` 或重跑）；
3. 报告头同步改；
4. 指标改动单独 commit，不与产品行为改动混在一起。

## 参考

- τ-bench: [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)（终态判定、`pass^k`）
- SWE-bench: [arXiv:2310.06770](https://arxiv.org/abs/2310.06770)（resolved rate）
- WebArena: [arXiv:2307.13854](https://arxiv.org/abs/2307.13854)（success rate、steps）
- DeepEval: [LLM Evaluation Metrics](https://deepeval.com/docs/metrics-introduction)（trajectory / component-level 指标）
- Anthropic: [Demystifying evals for AI agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)（pass@k / pass^k、grader 类型、能力 vs 回归）
