# 远行：长程出行规划 Agent

[![CI](https://github.com/sillysheep-ui/long-horizon-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/sillysheep-ui/long-horizon-agent/actions/workflows/ci.yml)
[![Python](docs/images/badge-python.svg)](https://www.python.org/downloads/)
[![License](docs/images/badge-license.svg)](LICENSE)

> 一句话生成多天行程：每条事实可追溯、每条约束可校验、每次评测可复现。研究线用 SFT → GRPO → OPD 优化长程工具决策。

出行规划要求模型串联天气、景点、交通、住宿、餐饮与路线等多源信息，并在工具失败或信息缺失时动态调整动作。单轮问答模型在该场景下有三类结构性缺陷：未取证先作答、过程行为无约束、推理成本刚性。本项目围绕这三点完成数据、训练、执行与评测闭环。

## 仓库地图

| 你想看 | 去哪里 |
|---|---|
| 产品怎么跑（一句话 → 行程） | [`product/`](product/)、[`web/`](web/) |
| 评测怎么做（题目/判分/分诊） | [`evaluation/`](evaluation/)、[`docs/METRICS.md`](docs/METRICS.md) |
| 训练线（SFT → GRPO → OPD） | [`training/`](training/)、[`inference/`](inference/)、[`training/data_pipeline/`](training/data_pipeline/) |
| 全部文档 | [`docs/README.md`](docs/README.md) |
| 复现步骤 | [`docs/REPRODUCE.md`](docs/REPRODUCE.md) |

> 产品线与训练线共用工具、提示词和 Tool DAG，但评测口径分开；两套数字不可直接比较。


---

## 目录

- [项目结论摘要](#项目结论摘要)
- [产品评测现状](#产品评测现状2026-12-01)
- [训练线：数据 / 训练 / 结果](#完整技术路线)
- [Agent 系统](#agent-系统)
- [工具与运行时](#工具与运行时)
- [恢复与可靠性](#恢复与可靠性)
- [评测方法](#评测方法)
- [快速开始](#快速开始)
- [仓库结构](#仓库结构)
- [当前边界](#当前边界)
- [文档索引](docs/README.md)

---

## 项目结论摘要

项目通过 SFT 冷启动建立工具调用范式，再通过多轮 GRPO 优化工具决策与方案质量。

80 题双向配对 LLM Judge 结果：

| 对比 | 参考 | 本模型 | 增量 |
|---|---:|---:|---:|
| SFT 冷启动 vs Instruct 基线 | 6.23 | 6.51 | +0.28 |
| 多轮 GRPO vs SFT 冷启动 | 6.31 | 6.85 | +0.54 |
| 多轮 GRPO vs Instruct 基线 | 6.12 | 6.94 | +0.82 |
| 多轮 GRPO vs Qwen3-14B | 5.86 | 6.88 | +1.02 |
| Gemini 第三方裁判交叉验证 | 7.80 | 8.34 | +0.54 |

独立 Judge 重跑进一步验证：

```text
GRPO vs SFT = 6.781 -> 7.308
delta = +0.527
95% CI = [0.149, 0.912]
```

逐题结果见 [`results/original_protocol/`](results/original_protocol/README.md)。

主要结论：

- SFT 冷启动能够稳定工具调用协议；
- 多轮 GRPO 在过程奖励约束下进一步提升方案质量和工具决策；
- 4B GRPO 在同条件 Judge 评测中超过 Qwen3-14B；
- 提升同时来自答案质量、阶段行为和调用效率，而不是单纯增加工具调用次数。

## 产品评测现状（2026-12-01）

训练线的 80 题 Judge 评的是模型策略；产品线另有一套可复现的评测，评的是"一句话到行程"的完整链路。两者不可直接比较。

| 套件 | 规模 | 结果 | 说明 |
|---|---:|---|---|
| 静态（沙盒快照、禁外网） | 80 test + 20 holdout | **72/80（90.0%）**，micro 0.988，可判覆盖 99.3%，19.9s | 裁判关闭，只看确定性约束；20 条 holdout 冻结 |
| 回归（历史 bug） | 8 | **8/8**，13.3s | 每次改动必须先过 |
| 主集（联网） | 120 | 97/120，可交付 44，rubric 0.741，23.3s | 裁判 `deepseek-v4-flash`；综合分 0.79，低于 0.80 门槛 |
| 多轮修改 | 30 | 29/30 | 改天/顺延/追问 |
| 意图路由 | 40 | 100% | 规则兜底 87.5% |

对外口径只报：约束满足率、pass^3、编造率、可判覆盖率、p95 延迟、每次成功成本；rubric 未校准前不进对外数字，综合分只做内部诊断。定义见 [`docs/METRICS.md`](docs/METRICS.md)，当前边界见 [`docs/STATUS.md`](docs/STATUS.md)。

---

<details>
<summary><b>训练线：技术路线 / 数据构造 / 模型训练</b>（点击展开）</summary>

## 完整技术路线

下图是研究线的训练与评测链路；产品线的推理链路见 [Agent 系统](#agent-系统)，评测链路见 [产品评测](#产品评测与训练线分开)。

```mermaid
flowchart LR
    RAW["教师轨迹 1,835"] --> F1["格式 + 可执行过滤"]
    F1 --> F2["质量 + 去重"]
    F2 --> SFT["SFT<br/>1,698 训练 / 86 测试"]
    SFT --> RL["多轮 GRPO<br/>1,000 任务 · 6 采样<br/>过程奖励"]
    RL --> OPD["OPD / GKD 蒸馏<br/>教师 Top-64 软标签"]
    OPD --> EV["80 题双向配对<br/>+0.53 · CI [0.149, 0.912]"]

    classDef data fill:#e3edf8,stroke:#7d9fc4,color:#1c2f45;
    classDef code fill:#e4efe6,stroke:#7fa98a,color:#1f3a2c;
    classDef model fill:#f8e7d2,stroke:#d79b5b,color:#3d2b1a;
    classDef out fill:#22453b,stroke:#22453b,color:#ffffff;

    class RAW data;
    class F1,F2 code;
    class SFT,RL,OPD model;
    class EV out;
```

> 橙色为模型训练，绿色为数据过滤，蓝色为数据，深绿为评测结果。

---

## 数据构造

### 数据漏斗

| 阶段 | 规模 |
|---|---:|
| 种子问题 | 306 |
| 教师轨迹 | 1835 |
| 三级漏斗过滤后训练集 | 1698 |
| 独立测试集 | 86 |

### 数据内容

- 天气、POI、交通、酒店、餐饮与路线工具调用；
- 多轮工具依赖和参数传递；
- 工具失败、空结果和重试轨迹；
- 证据不足时的拒答与澄清；
- 多约束行程规划与最终方案生成。

### 数据质量检查

- 工具调用格式是否可解析；
- 参数是否满足 Tool Schema；
- 工具返回和最终答案是否一致；
- 是否存在未取证先作答；
- 是否存在重复调用和无效循环；
- 最终方案是否完整满足用户约束。

---

## 模型训练

### SFT 冷启动

| 参数 | 配置 |
|---|---|
| 基座 | Qwen3-4B-Instruct |
| 训练集/验证集 | 850 / 31 |
| 方法 | LoRA 监督微调 |
| LoRA rank | 128 |
| 上下文长度 | 32K |

SFT 的目标是让模型学会：

- 结构化 Tool Call；
- 先检索再回答；
- 工具参数标准化；
- `<answer>` 输出协议；
- 基础的多轮任务拆解。

### 多轮 GRPO

| 参数 | 配置 |
|---|---|
| 起点 | SFT merged checkpoint |
| Rollout | vLLM 在线多轮，最多 13 轮 |
| 训练方法 | GRPO + DeepSpeed ZeRO-3 |
| 训练任务 | 1000 条多约束任务 |
| 采样 | 每个 prompt 6 条轨迹 |
| 温度 | 0.9 |
| KL 系数 | 0.04 |
| 学习率 | 1e-6 |
| 最大训练步数 | 200 |

### 六维课程式奖励

```text
R = w1 * R_process
  + w2 * R_schema
  + w3 * R_answer
  + w4 * R_stage
  + w5 * R_efficiency
  + w6 * R_judge
```

| 分量 | 约束目标 |
|---|---|
| 过程质量 | 中间推理与工具选择是否合理 |
| 协议格式 | Tool Call 是否可解析、字段是否合法 |
| 答案质量 | 方案是否满足用户约束 |
| 阶段行为 | 是否遵循先检索后作答 |
| 调用效率 | 是否存在冗余检索与重复调用 |
| LLM Judge | 与参考答案的语义一致性 |

三个阶段权重会逐步从格式合规转向答案质量与语义一致性。

</details>

---

## Agent 系统

```mermaid
flowchart LR
    Q["用户一句话<br/>成都三天 · 预算 2000"] --> R{"意图路由"}
    R -->|新行程| I["需求抽取<br/>天数 / 城市 / 人数 / 预算"]
    R -->|改行程| M["修订解析<br/>只重排目标日"]
    I --> P["逐天计划<br/>城市 / 片区 / 查询词"]
    P --> T["Tool DAG 检索<br/>4 路并发 · 超时 / 重试"]
    SD[("静态快照<br/>10 城 · 3,413 景点")] -.-> T
    T --> G["覆盖核验<br/>每天是否有证据"]
    G -->|缺口| T
    G --> A["行程生成<br/>选点 / 排序 / 时间 / 餐"]
    A --> V["契约 + 约束校验<br/>时间 / 证据 / 预算 / 营业"]
    V -->|违规| F["反馈重排<br/>≤ 1 轮 · 模型改"]
    F --> V
    V -->|通过| CR["评审 + 后处理<br/>critic · 去重 / 顺延"]
    CR -->|低分| F
    CR --> O["行程 + 证据链<br/>每个点绑 item_id"]
    O --> W["记忆写入<br/>trip / city 笔记"]
    M --> V

    classDef model fill:#f8e7d2,stroke:#d79b5b,color:#3d2b1a;
    classDef code fill:#e4efe6,stroke:#7fa98a,color:#1f3a2c;
    classDef data fill:#e3edf8,stroke:#7d9fc4,color:#1c2f45;
    classDef out fill:#22453b,stroke:#22453b,color:#ffffff;

    class R,I,M,P,A,F model;
    class T,G,V,CR,W code;
    class SD data;
    class Q,O out;
```

> 橙色为模型决策（路由、抽取、计划、生成、重排），绿色为代码执行与校验（检索、覆盖、约束、后处理），蓝色为快照数据，深绿为输入输出。

核心模块：

- Planner：任务拆解与 Tool DAG 生成；
- Scheduler：依赖感知的工具并发；
- Verifier：计划校验、证据校验和定向修复；
- Answerer：汇总工具证据并生成最终方案；
- ReAct Fallback：处理解析异常和调度失败。

研究线用 Planner / Scheduler / Verifier / Answerer 命名同一批角色；产品线把 ReAct 回退收敛为“校验失败 → 反馈重排”（最多一轮），并增加覆盖核验、评审与后处理。

---

## 工具与运行时

项目注册 11 个工具：

- 网页搜索与网页访问；
- 天气查询；
- POI 搜索；
- 周边搜索；
- 路线规划；
- 火车票与航班查询；
- 酒店、餐饮和距离矩阵。

运行时包含：

- Tool Call 解析与工具分发；
- 工具结果回注；
- 异常恢复；
- 重复调用抑制；
- 轮数约束和强制收束；
- 完整消息轨迹保存。

---

## 恢复与可靠性

执行循环对四类失效模式具有显式防护：

| 失效模式 | 处理 |
|---|---|
| 工具调用未闭合 | 解析失败后要求模型自我修正 |
| 连续无效输出 | 达到阈值后终止并记录失败 |
| 相同调用重复触发 | 注入反馈并禁止继续循环 |
| 轮数耗尽未收敛 | 强制进入最终回答阶段 |

评测同时区分：

- 流程是否完成；
- 工具是否可用；
- 事实是否被证据支持；
- 是否存在安全或协议违规。

---

## 评测方法

采用原项目双向配对 LLM Judge 协议：

- 80 道同条件配对题；
- 同一题目、工具集和固定日期；
- LLM-as-a-Judge，0-10 分；
- 交换候选位置重复评分，降低位置偏差；
- 对逐题差值执行 20,000 次配对 Bootstrap；
- 保留完整轨迹并区分流程、工具与事实状态；
- 20 题用于迭代校验，60 题隐藏集用于最终验证。

评测维度包括：

- 任务相关性；
- 完整性；
- 事实安全；
- 工具调用合理性；
- 格式质量。


### 产品评测（与训练线分开）

- 数据集：静态 100（80 test + 20 holdout，10 城快照）、主集 172（test 120 / holdout 40 / dev 12）、回归 8、多轮 30、意图 60；
- 判分：20 条确定性约束 + 10 条二值 rubric + 编造标记；每条检查分 `judged / unknown / not_applicable`，通过率分母只算 judged；
- 可交付 = 硬检查全过且裁判未标编造；rubric 不参与单条判定；
- 静态模式强制沙盒、禁外网、带数据指纹，保证同输入可复现；
- 生成与判分分离：records 可离线重判，失败用例用 `evaluation.triage` 归因、`--replay` 只重跑失败项。

```mermaid
flowchart LR
    D1["静态 100<br/>80 test / 20 holdout"]
    D2["主集 172<br/>test 120 / holdout 40"]
    D3["回归 8 · 多轮 30 · 意图 60"]
    D1 --> RUN["Runner<br/>隔离 DB · 逐条落盘"]
    D2 --> RUN
    D3 --> RUN
    RUN --> REC[("records.jsonl<br/>raw · trace · check_details")]
    REC --> C1["确定性检查<br/>20 条约束"]
    REC --> C2["裁判<br/>10 条二值 rubric"]
    REC --> C3["编造规则<br/>价格 / 时间 / 班次"]
    C1 --> SUM["汇总<br/>可交付 · 可判覆盖 · pass^k"]
    C2 --> SUM
    C3 --> SUM
    SUM --> REP["报告 + registry<br/>run_id · commit · 数据指纹"]
    REP --> TRI["triage 归因<br/>检查 → 天 / 地点 / 证据"]
    TRI --> BC[("badcase 台账")]
    BC --> RP["replay 只跑失败"]
    RP --> RUN
    REP --> GATE{"门禁<br/>回归 100% · 主集区间"}

    classDef data fill:#e3edf8,stroke:#7d9fc4,color:#1c2f45;
    classDef code fill:#e4efe6,stroke:#7fa98a,color:#1f3a2c;
    classDef model fill:#f8e7d2,stroke:#d79b5b,color:#3d2b1a;
    classDef out fill:#22453b,stroke:#22453b,color:#ffffff;

    class D1,D2,D3,REC,BC data;
    class RUN,C1,C3,SUM,TRI,RP code;
    class C2 model;
    class REP,GATE out;
```

> 判分分三条线：确定性约束、裁判 rubric、编造规则；任何失败都能回到“第几天、哪个地点、哪条证据”，再重跑修复。

```bash
python3 -m evaluation.product_eval --spec evaluation/specs/static.yaml --static --out results/static_eval/latest
python3 -m evaluation.product_eval --spec evaluation/specs/regression.yaml --out results/product_eval/regression
python3 -m evaluation.triage results/static_eval/latest/records.jsonl
```

详细口径见 [`docs/STATIC_EVAL.md`](docs/STATIC_EVAL.md)、[`docs/EVAL_ARCH.md`](docs/EVAL_ARCH.md)、[`docs/EVAL_LOOP.md`](docs/EVAL_LOOP.md)。

---

<details>
<summary><b>训练线核心结果</b>（点击展开）</summary>

## 核心结果

| 对比 | 参考 | 本模型 | 增量 |
|---|---:|---:|---:|
| SFT 冷启动 vs Instruct 基线 | 6.23 | 6.51 | +0.28 |
| 多轮 GRPO vs SFT 冷启动 | 6.31 | 6.85 | +0.54 |
| 多轮 GRPO vs Instruct 基线 | 6.12 | 6.94 | +0.82 |
| 多轮 GRPO vs Qwen3-14B | 5.86 | 6.88 | +1.02 |
| Gemini 裁判交叉验证 | 7.80 | 8.34 | +0.54 |

独立 Judge 重跑：

| 对比 | 参考 | 目标 | 增量 | 95% CI |
|---|---:|---:|---:|---:|
| GRPO vs SFT | 6.781 | 7.308 | +0.527 | [0.149, 0.912] |
| GRPO vs Instruct | 6.728 | 7.461 | +0.734 | [0.373, 1.090] |
| GRPO vs Qwen3-14B | 6.796 | 7.286 | +0.489 | [0.023, 0.947] |
| SFT vs Instruct | 6.936 | 7.103 | +0.166 | [-0.239, 0.571] |

### 教师准入

| 指标 | 4B GRPO | 14B GRPO 教师 | 变化 |
|---|---:|---:|---:|
| 裁判均分 | 0.315 | 0.425 | +0.110 |
| 平均工具调用 | 10.95 | 3.20 | -71% |
| 流程格式合格 | 20/20 | 20/20 | 持平 |

教师模型以更少调用完成复杂任务，说明方案质量差异主要来自决策定位精度，而不是检索数量。

</details>

---

## 产品化 Demo

`product/` 与 `web/` 是同一套 Agent 的网页入口：对话式多轮、按天行程、来源与核实级别、覆盖度提示。

- 启动方式、会话接口与模型路由：`product/README.md`
- 行程质量评测（172 条固定场景：test 120 / holdout 40 / dev 12；另有 100 条静态沙盒套件）：`docs/PRODUCT_EVAL.md`、`docs/STATIC_EVAL.md`
- 评测标准（冻结指标与口径）：`docs/METRICS.md`；全量结果：`docs/EVAL_MATRIX.md`；全部文档：`docs/README.md`
- Docker 部署：`docs/DEPLOY.md`（`docker compose up -d --build`）

```bash
python3 -m evaluation.product_eval --profile api_only --split test     # 单次规划质量（联网）
python3 scripts/fetch_sandbox.py                                       # 下载 10 城快照
python3 -m evaluation.product_eval --spec evaluation/specs/static.yaml --static   # 静态可复现评测
python3 -m evaluation.product_eval --spec evaluation/specs/regression.yaml        # 历史 bug 回归
python3 -m evaluation.revision_eval --profile api_only                  # 多轮修改
```

## 快速开始

安装依赖：

```bash
pip install -r requirements.txt
```

运行测试与静态检查：

```bash
python3 -m pytest tests -q
ruff check .
```

Python 版本见 `pyproject.toml`（3.12），lint 规则也在那里配置。

推理：

```bash
bash scripts/infer.sh
```

SFT：

```bash
bash scripts/train_sft.sh
```

多轮 GRPO：

```bash
bash scripts/train_rl.sh
```

运行前需要根据 [`.env.example`](.env.example) 配置模型与工具服务。

复现范围（哪些能复现、哪些不能）与环境要求见 [`docs/REPRODUCE.md`](docs/REPRODUCE.md)。

开发辅助（可选）：把自包含的编码任务派给 Codex CLI，产出与改动落盘后人工审查。

```bash
python3 scripts/codex_task.py "为 utils/text.py 补单元测试，只新增 tests/test_text_utils.py"
python3 scripts/codex_task.py --mode review --uncommitted "重点看异常处理"
python3 scripts/codex_task.py --mode plan --reasoning-effort xhigh "重构评测聚合逻辑"
```

实现与环境坑位见 [`docs/CODEX_INTEGRATION.md`](docs/CODEX_INTEGRATION.md)。

---

## 仓库结构

```text
product/                    在线产品：API、流水线、约束引擎、记忆、静态模式
web/                        对话式前端（React + Vite）
inference/                  ReAct、Tool DAG、Verifier 与交互式对话
prompts/                    系统提示词、数据质检与 Judge Prompt
tools/                      11 个旅行工具
utils/                      地图、地理计算、日志与文本工具
training/data_pipeline/     轨迹蒸馏、AgentPRM、OPD 与数据清洗
evaluation/                 评测套件、records/triage/badcase、静态评测与 Judge
training/                   SFT / GRPO / OPD 训练，含数据构造与 notebook
scripts/                    训练、推理和 rollout 入口
tests/                      单元测试与无 GPU 回归
docs/                       评测口径、架构复盘与模块说明
results/original_protocol/  原协议逐题 Judge 分数与汇总
```

---

## 当前边界

- 仓库不包含模型权重、训练数据和运行产物；
- 真实工具调用需要自行配置 API Key；
- 训练需要 GPU、vLLM、DeepSpeed 和 ms-swift 环境；
- Judge 评测需要外部裁判模型服务；
- 训练数据与模型权重不随仓库分发，复现边界见 [`docs/REPRODUCE.md`](docs/REPRODUCE.md)。
- 结果来自 80 题双向配对评测，不代表任意线上流量分布；
- 产品评测中，静态套件只覆盖 10 城快照，主集联网池受高德 key 影响；
- 裁判尚未与人工盲标校准（kappa 未达 0.6），rubric 不进对外数字；
- CI 的 eval smoke 因仓库缺 `DEEPSEEK_API_KEY` secret 仍处于跳过状态。

离线评测数据：[docs/SANDBOX.md](docs/SANDBOX.md)
