# 归档文档

这里的文档描述的是**当时的方案或决策**，现在的实现已经往前走过了；保留是为了查历史，不要当作当前口径。

| 文档 | 归档原因 |
|---|---|
| [AGENT_DESIGN.md](AGENT_DESIGN.md) | 产品 Agent v1 设计。当时表格里的“现状”是旧的，规划/调度/校验/后处理后来都在 `product/workflow.py` 与 `product/` 下落了地；架构请看 [../ARCHITECTURE_REVIEW.md](../ARCHITECTURE_REVIEW.md)。 |
| [EVAL_PLAN.md](EVAL_PLAN.md) | 评测规划稿，含 110 条时代的基线与“还没做”清单；现由冻结的 [../METRICS.md](../METRICS.md)、[../EVAL_ARCH_V2.md](../EVAL_ARCH_V2.md) 和 [../EVAL_MATRIX.md](../EVAL_MATRIX.md) 取代。 |
| [EVAL_STAGES.md](EVAL_STAGES.md) | 分阶段/分支评测设计 v2；阶段检查、trace 与 triage 已经落地，现见 [../EVAL_LOOP.md](../EVAL_LOOP.md)。 |
| [PI_SPIKE.md](PI_SPIKE.md) | Pi 会话外壳的可行性验证记录；最终产品走的是本仓库的 FastAPI + React，Pi 没有进入主线。 |
| [功能增强说明.md](功能增强说明.md) | 早期功能清单（工具扩展 + 追问交互），内容已并入 README 与代码结构。 |

归档文档里的链接可能指向旧路径或已删除文件。
