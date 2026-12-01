# 指标出处调研（METRICS v2.0 的依据）

> 本文件只回答一件事：每个指标是从哪来的、原文怎么定义、我们改了什么。
> 标 **【出处】** 的可以直接引用；标 **【推断】** 的是我们的设计判断，不冒充行业标准。

调研日期：2026-12-01。范围：agent benchmark ×4、评测框架 ×2、安全框架 ×1、工程指南 ×2。

## 1. 任务成功（Outcome）

### τ-bench 【出处】

- 论文：Yao et al., *τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains*, [arXiv:2406.12045](https://arxiv.org/abs/2406.12045)
- 定义：任务奖励 `r = r_action × r_output`。`r_action` 检查 agent 发出的动作是否合法（数据库写入、工具调用参数），`r_output` 在对话结束后把**数据库终态**与唯一目标态比对。
- 关键点：不看回答文本像不像，看环境最终状态对不对；用户由 LLM 模拟，agent 要遵守 domain policy。
- `pass^k`：k 次独立试验全部成功的概率，估计式 `mean_i C(c_i, k) / C(n_i, k)`；`pass@k = 1 - C(n-c, k) / C(n, k)`。
- 结果：GPT-4o 在 retail 成功率 <50%，pass^8 <25%；agent 在重复运行时不稳定。
- 我们采用：终态思想 → 我们的“终态”是行程 JSON 通过全部可判约束且无编造；`pass^k` 公式原样采用（k=3）。

### SWE-bench 【出处】

- 论文：Jimenez et al., *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?*, [arXiv:2310.06770](https://arxiv.org/abs/2310.06770)
- 定义：2,294 个真实 GitHub issue；指标 `resolved rate` = 补丁使仓库测试从 fail 变 pass 的比例。
- 我们采用：只用“可执行判定”的思想——成功由外部检查决定，不由模型自评。

### WebArena 【出处】

- 论文：Zhou et al., *WebArena: A Realistic Web Environment for Building Autonomous Agents*, [arXiv:2307.13854](https://arxiv.org/abs/2307.13854)
- 定义：`functional correctness`（功能正确性）任务成功率；最佳 GPT-4 agent 14.41%，人类 78.24%。
- 我们采用：成功率作为唯一 headline outcome；同时报告环境/快照版本。

### AgentBench 【出处】

- 论文：Liu et al., *AgentBench: Evaluating LLMs as Agents*, [arXiv:2308.03688](https://arxiv.org/abs/2308.03688)
- 定义：8 个交互环境（OS、DB、KG、卡牌、家居、电商、网页等），按环境分别报成功率/分数。
- 我们采用：分套件、分 pool 报，不把不同环境揉成一个总分。

### Anthropic, *Building effective agents* 【出处】

- 文章：<https://www.anthropic.com/engineering/building-effective-agents>
- 定义：workflow 是“预定义代码路径编排 LLM 与工具”；agent 是“LLM 自己决定流程与工具使用，在环境反馈中循环”。
- 工具设计（ACI）：工具接口要像给初级工程师写文档——参数含义、边界、示例、错误语义。
- 我们采用：承认当前产品是 workflow（固定十阶段），因此评测要评“这个 workflow + 模型决策”的整体，而不是宣称自主 agent。

## 2. 质量与忠实度

### Ragas Faithfulness 【出处】

- 文档：<https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/>
- 定义：把回答拆成 claim，`faithfulness = 被 context 支持的 claim 数 / 总 claim 数`。
- 我们采用：编造判定按“claim 是否有证据”而不是整段文本像不像；我们的 `no_fabricated_cost` 与 `fabrication_rules` 是它的规则化版本（价格/营业时间/班次三类硬数字）。

### DeepEval（agent 指标）【出处】

- 文档：<https://deepeval.com/docs/metrics-introduction>
- 轨迹级：Task Completion、Step Efficiency、Plan Adherence、Plan Quality。
- 组件级：Tool Correctness、Argument Correctness。
- 说明：DeepEval 多数指标是 LLM-as-judge；`Plan Adherence` 检查“计划里的步骤有没有被实际执行”。
- 我们采用：`plan_coverage`（计划中的城市/地点在终稿中的覆盖率）对应 Plan Adherence；`tool_correctness`/`argument_correctness` 对应组件级；`step_efficiency` 因无参考路径，只报原始计数，不报比值。

### Anthropic, *Demystifying evals for AI agents* 【出处】

- 文章：<https://www.anthropic.com/research/demystifying-evals-for-ai-agents>
- 要点：task/trial/grader/transcript/outcome/harness；能力评测与回归评测分开；`pass@k` vs `pass^k`；grader 分代码/LLM/人工；用 transcript 分诊。
- 我们采用：capability 与 regression 两套 spec；`pass^k` 作稳定性主指标；triage 读 transcript/records。

## 3. 安全

### OWASP GenAI / LLM Top 10 【出处】

- 项目：<https://genai.owasp.org/llm-top-10/>（OWASP Top 10 for LLM Applications, 2025）
- 相关风险：Prompt Injection、Insecure Output Handling、Excessive Agency、Sensitive Information Disclosure 等。
- 我们采用：安全套件至少覆盖“工具返回内容注入”“越权写操作”“PII 泄露”三类；当前未建，v2.0 中列为 gate 前置条件。

## 4. 我们自己的设计（标【推断】）

| 指标/规则 | 为什么这么定 | 依据强度 |
|---|---|---|
| `judged_coverage ≥ 0.7` 才允许报 TSR | 防止“只测能测的”把分母做小 | 【推断】治理规则，无直接论文 |
| `unknown` 不算失败、单列 | 数据缺失时既不奖也不罚 | 【推断】与 τ-bench 的“可执行判定”精神一致 |
| `tool_error_rate` 与 `empty_result_rate` 分开 | 工具报错是环境问题，空结果是覆盖问题，修法不同 | 【推断】 |
| `intervention_rate` + assisted/raw 双报 | 代码替模型改产物时必须可见 | 【推断】 |
| quality_score 在 kappa<0.6 时不对外 | 未校准的 judge 不能当尺子 | 【推断】+ Anthropic grader 校准建议 |
| 不用 AEC / 不做到字节级证据链 | 我们的领域没有条款级引用需求 | 【推断】 |

## 5. 没采用的东西（明确不装）

- AEC 覆盖、拒答 2×2、混淆矩阵：面向“问答/合规判定”场景，我们不是。
- 证据链到原始字节：沙盒数据是结构化 JSONL，字节级溯源没有增量价值。
- 综合分（0.6/0.4/0.2）：不可解释，已退出对外口径（保留在内部 signal）。
- first_pass 作为对外指标：只在代码生成 pass@1 / 单轮消融里用；我们评的是含反馈的完整过程。

## 6. 参考清单

1. τ-bench — <https://arxiv.org/abs/2406.12045>
2. SWE-bench — <https://arxiv.org/abs/2310.06770>
3. WebArena — <https://arxiv.org/abs/2307.13854>
4. AgentBench — <https://arxiv.org/abs/2308.03688>
5. Anthropic, Building effective agents — <https://www.anthropic.com/engineering/building-effective-agents>
6. Anthropic, Demystifying evals for AI agents — <https://www.anthropic.com/research/demystifying-evals-for-ai-agents>
7. DeepEval metrics — <https://deepeval.com/docs/metrics-introduction>
8. Ragas faithfulness — <https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/>
9. OWASP LLM Top 10 — <https://genai.owasp.org/llm-top-10/>
