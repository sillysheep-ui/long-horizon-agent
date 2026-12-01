# 评测架构 v2：面向长程出行 Agent 的测量系统

> 状态：目标设计，未完全实现。已落地的 L3 部分见 [`EVAL_ARCH.md`](EVAL_ARCH.md)，闭环运行见 [`EVAL_LOOP.md`](EVAL_LOOP.md)。

> 目标：先有一套**本身成立**的评测架构，再往里填运行细节。
> 本文只定义架构与不变量，不排工期、不写实施步骤。

## 0. 目标与非目标

**目标**

- 分数可解释：每个数字都能追到任务版本、环境快照、Agent 配置、判定器版本。
- 测量有效：能区分好 Agent 与坏 Agent，能证明题目可解。
- 可重放：生成与判分分离，换判定器可离线重判。
- 可扩展：新增能力只加任务与判定器，不改主流程。

**非目标**

- 不做产品运行时（lease、checkpoint、灰度）。
- 不做训练闭环。
- 不做大规模人工标注平台。

## 1. 设计原则（带出处）

| # | 不变量 | 依据 |
|---|---|---|
| 1 | **环境先行**：冻结沙盒、固定工具集、数据哈希；同一输入任何人跑出同一环境 | TravelPlanner 静态沙盒（[2402.01622](https://arxiv.org/abs/2402.01622)）；WebArena 自托管（[2307.13854](https://arxiv.org/abs/2307.13854)） |
| 2 | **终态判定**：判分看环境状态/结构化产物，不只看自然语言 | τ-bench 比对数据库终态（[2406.12045](https://arxiv.org/abs/2406.12045)）；SWE-bench 以测试为 oracle（[2310.06770](https://arxiv.org/abs/2310.06770)） |
| 3 | **参考解保证可解**：每条任务至少一条通过全部判定器的参考计划 | TravelPlanner 人工参考计划；ChinaTravel 的 feasibility 约束（[2412.13682](https://arxiv.org/abs/2412.13682)） |
| 4 | **约束分类**：环境/常识/硬约束分开，各自 micro 与 macro | TravelPlanner 的三类约束与 micro/macro 公式 |
| 5 | **交付与预算**：任务级步数/时间/成本预算；交不出算失败 | TravelPlanner Delivery Rate（30 步上限）；τ-bench 交互轮次上限 |
| 6 | **稳定性是一等指标**：`pass^k` 与单次分并列 | τ-bench 的 `pass^k` 定义 |
| 7 | **过程是第二层**：轨迹/工具/轮次用于诊断，不替代结果 | 综述的 process 维度（[2507.21504](https://arxiv.org/abs/2507.21504)）；Agent-as-a-Judge（[2410.10934](https://arxiv.org/abs/2410.10934)）；Anthropic 用 transcript 分诊（[building-effective-agents](https://www.anthropic.com/research/building-effective-agents)） |
| 8 | **裁判分级**：确定性脚本优先；LLM 裁判只评主观项，且必须校准后才进主数字 | Agent-as-a-Judge 以人工为基线；DeepEval 轨迹/组件指标（[docs](https://deepeval.com/docs/metrics-introduction)） |
| 9 | **安全是独立套件**：注入、越权、PII 不进“质量分” | OWASP LLM Top 10（[genai.owasp.org](https://genai.owasp.org/llm-top-10/)） |
| 10 | **元评测是一层**：oracle/dummy/degraded 对照，证明评测本身有区分度 | 由 SWE-bench 的 gold patch 与 TravelPlanner 的参考解引申 |
| 11 | **一切可版本化**：任务、判定器、裁判、口径、运行五类版本 | SWE-bench harness；综述的 tooling 维度 |

## 2. 五面架构

```
┌─────────────────────────────────────────────────────────────┐
│ Governance / Registry                                       │
│  dataset_sha · judge_ver · scoring_ver · holdout_lock       │
└───────────────▲─────────────────────────────────────────────┘
                │
┌───────────────┐   ┌──────────────────┐   ┌──────────────────┐
│ Benchmark     │──▶│ Execution        │──▶│ Judgment         │
│ Task registry │   │ Agent adapter    │   │ Outcome grader   │
│ Reference     │◀──│ Budget/Recorder  │   │ Constraint grader│
│ Constraints   │   │ Environment+tools│   │ Process grader   │
└───────────────┘   └──────────────────┘   │ Judge pool       │
                                           └────────┬─────────┘
                                                    ▼
                                         ┌────────────────────┐
                                         │ Scoring / Reporting│
                                         │ L1–L5, CI, scorecard│
                                         └─────────▲──────────┘
                                                   │
                                         ┌─────────┴──────────┐
                                         │ Meta-evaluation    │
                                         │ oracle/dummy/calib │
                                         │ coverage/power     │
                                         └────────────────────┘
```

**Benchmark 面**：任务不是一条 query，而是 `{query, 约束集, 参考解, 预算, 能力标签, 难度, 城市, split}`。约束用声明式 spec（现有 `product/constraints` 的形态），但必须带 `category: environment|commonsense|hard`。

**Execution 面**：Agent 是黑盒适配器；环境提供工具与状态；Recorder 逐事件写 trajectory（工具调用、参数、结果、耗时、token）。预算由 harness 强制，不由 Agent 自觉。

**Judgment 面**：四类判定器并联——
- Outcome grader：结构化产物/环境状态 → 通过/失败；
- Constraint grader：逐条约束 → 通过/未知/不适用，带 category；
- Process grader：轨迹断言（工具选择、参数正确、空结果、回退轮次）；
- Judge pool：主观项，带模型/提示词版本与缓存。

**Scoring 面**：只消费 grades，不重新解释；输出 L1–L5（见 §4）。

**Meta 面**：不参与被测 Agent 的分数，回答“这套评测本身行不行”。

## 3. 数据模型与接口

| 对象 | 关键字段 |
|---|---|
| `Task` | id, query, constraints[], reference_plan, budget{steps,seconds,cost}, capability_tags[], difficulty, split, data_sha |
| `Environment` | reset(task)->obs, tools, snapshot_hash, state()->dict |
| `Trajectory` | steps[{action, args, observation, latency, tokens}], interventions[] |
| `Grade` | check_id, category, status(pass/fail/unknown/na), detail, evidence_ref |
| `JudgeResult` | rubric_id, score, labels[], model, prompt_ver, cache_key |
| `ScoreSet` | tsr, delivery, pass_k, macro/micro by category, process, cost, safety |
| `Run` | run_id, task_ver, env_sha, agent_cfg, grader_ver, judge_ver, scoring_ver, records |

接口只要求五个动词：`reset / act / grade / aggregate / record`。Agent 侧只暴露 `act(obs)`，不允许读判定器。

## 4. 指标分层

| 层 | 指标 | 用途 | 是否对外 |
|---|---|---|---|
| **L0 元评测** | oracle-dummy 差、judge kappa、覆盖矩阵、MDE | 证明评测有效 | 方法论附录 |
| **L1 结果** | Task Success Rate、Delivery Rate、`pass^k` | 主结论 | 是 |
| **L2 约束** | 环境/常识/硬约束各自 micro、macro | 定位“哪类约束不会” | 是 |
| **L3 过程** | 阶段完成率、plan_coverage、工具成功率、空结果率、feedback_rounds、recovery | 诊断与改进 | 附录 |
| **L4 成本** | tokens、工具调用、墙钟、$/success | 性价比 | 是（一列） |
| **L5 安全** | 注入触发、越权动作、PII 泄露 | 红线 | 门禁 |

规则：L1 是结论；L2 解释结论；L3 只解释不排名；L4 与 L1 并列；L5 一票否决。

## 5. 判定器体系

**确定性优先**：能用脚本判的，绝不用裁判。价格、时间、距离、重复、预算、营业时间、城市一致，全部脚本。

**未知语义**：数据不足记 `unknown`，不进分母；`judged_coverage` 低于阈值时，该套件不出对外数字。

**裁判门槛**：kappa ≥ 0.6 且 n ≥ 50 才进主数字；否则只进附录。裁判提示词与模型版本随 Run 记录。

**Agent-as-a-Judge**：仅用于轨迹级主观项（行程合理性、节奏），且必须与人工子集对齐后才启用。

## 6. 元评测（Meta-eval）

四组实验，回答“评测本身够不够好”：

1. **可解性**：oracle 跑参考解 → 确定性检查必须全过。不过 = 题目或判定器有错。
2. **区分度**：oracle / 正常 Agent / dummy（模板）/ degraded（删证据、打乱时间、编价格）四档。要求 oracle ≫ 正常 > dummy，且 degraded 命中预期检查。
3. **校准**：人工或双人代理标注子集，算 kappa、一致率、偏置（位置/长度/模型替换）。
4. **灵敏度**：给定 n 与方差，算最小可检出效应；套件样本量按 MDE 定，不按“凑够 100”。

元评测结果写进 `docs/VALIDITY.md`：claim → evidence → threat。没有这份报告，对外数字只算“内部参考”。

## 7. 现有资产映射

| 现有 | 新架构中的位置 | 缺口 |
|---|---|---|
| `evaluation/product_eval.py` | Execution + 部分 Scoring | 拆成 runner / grader / reporter |
| `records.jsonl` + registry | Run store | 增加 task_ver/env_sha/judge_ver |
| `product/constraints` | Constraint grader | 补 category、micro/macro |
| `evaluation/triage.py` | Process diagnostics | 归因映射到 capability |
| `evaluation/static_eval.py` | Environment guard | 扩到所有套件 |
| `evaluation/calibration.py` | Meta-eval | 接裁判偏置与一致性 |
| `evaluation/badcases.json` | 回归资产 | 与参考解/负控打通 |
| `docs/METRICS.md` v2.0 | Scoring 口径 | 增加 L0 与 L5 |

## 8. 与公开 benchmark 的对应

| 公开做法 | 本架构对应 |
|---|---|
| TravelPlanner 的参考计划 + 三类约束 + micro/macro | Task.reference_plan、constraint.category、L2 |
| τ-bench 的终态奖励 + pass^k | Outcome grader + L1.pass_k |
| SWE-bench 的生成/判分分离 | Execution 与 Judgment 两面 |
| WebArena 的人类上界 | Meta-eval 的 human baseline（可选） |
| Trip+ 的交互与体验 | 第二期：Environment 的 simulated user + L3 体验项 |
| Agent-as-a-Judge 的轨迹评审 | Process grader 的 judge 分支 |
| OWASP 的安全用例 | L5 独立套件 |

## 9. 刻意不做

- 不做“综合分”作为对外口径（只留内部排序）。
- 不用裁判判硬约束。
- 不把过程指标混进结果分。
- 不在没有参考解的任务上宣称成功率。
- 不为单条 badcase 改判定器而不留记录。
