# 文档索引

一页找到该看的文档。按“现在要做什么”分组，不按字母排。

## 先看这三篇

| 文档 | 回答什么问题 |
|---|---|
| [STATUS.md](STATUS.md) | 现在能跑什么、数字是什么口径、还差什么 |
| [PROJECT_MAP.md](PROJECT_MAP.md) | 代码地图：模块在哪、一次请求怎么走 |
| [METRICS.md](METRICS.md) | 冻结的评测标准：报哪些数、怎么算、哪些不能对外 |

## 评测口径

- [METRICS.md](METRICS.md)：核心 6 指标 + 诊断层，**FROZEN**
- [METRICS_SURVEY.md](METRICS_SURVEY.md)：每个指标的出处与原文定义
- [SCORING.md](SCORING.md)：可交付、门槛、编造标记的具体算法
- [CALIBRATION.md](CALIBRATION.md)：裁判与代理复核的一致率结论
- [STATIC_EVAL.md](STATIC_EVAL.md)：静态模式（禁外网、快照指纹、判了/未知）

## 评测运行

- [EVAL_ARCH.md](EVAL_ARCH.md)：已实现的 L3（records、registry、离线重判）
- [EVAL_ARCH_V2.md](EVAL_ARCH_V2.md)：目标架构（五面、Task 对象、元评测），未完全实现
- [EVAL_LOOP.md](EVAL_LOOP.md)：跑批 → 分诊 → 修正记录 → replay 的闭环
- [EVAL_MATRIX.md](EVAL_MATRIX.md)：六套评测的全量结果与统一裁判口径
- [EVAL_SPEC.md](EVAL_SPEC.md)：`evaluation/specs/*.yaml` 的字段与 grader 状态
- [PRODUCT_EVAL.md](PRODUCT_EVAL.md)：主集 172 条的用法与历史基线
- [SANDBOX.md](SANDBOX.md)：ChinaTravel 沙盒的数据、下载与局限

## 产品与架构

- [ARCHITECTURE_REVIEW.md](ARCHITECTURE_REVIEW.md)：单一校验入口、地点级证据与迁移顺序
- [CONSTRAINTS.md](CONSTRAINTS.md)：声明式约束引擎与 20 条规则
- [MEMORY.md](MEMORY.md)：记忆 P1–P2（检索、笔记、注入）
- [MEMORY_EVOLUTION.md](MEMORY_EVOLUTION.md)：P3 dreaming、P4 记忆评测设计

## 运行与复现

- [REPRODUCE.md](REPRODUCE.md)：别人 clone 后能复现到什么程度
- [DEPLOY.md](DEPLOY.md)：Docker / Lima 部署

## 训练线

- [TOOL_DAG_GUIDE.md](TOOL_DAG_GUIDE.md)：Tool DAG 的编译与调度
- [RUN_TOOL_LOOP_STUDY_GUIDE.md](RUN_TOOL_LOOP_STUDY_GUIDE.md)：ReAct 推理循环逐段说明
- [TRAIN_RL_STUDY_GUIDE.md](TRAIN_RL_STUDY_GUIDE.md)：GRPO 训练脚本逐行说明
- [CODEX_INTEGRATION.md](CODEX_INTEGRATION.md)：把自包含任务派给 Codex CLI

## 归档

这些是历史方案，当前口径不再以它们为准，索引见 [archive/README.md](archive/README.md)。

- `archive/AGENT_DESIGN.md`
- `archive/EVAL_PLAN.md`
- `archive/EVAL_STAGES.md`
- `archive/PI_SPIKE.md`
- `archive/功能增强说明.md`
