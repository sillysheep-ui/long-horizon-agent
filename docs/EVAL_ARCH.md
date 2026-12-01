# 评测架构（L3：可重放、可比较、可审计）

> 状态：已实现。目标态（Task 对象、元评测、判定器分家）见 [`EVAL_ARCH_V2.md`](EVAL_ARCH_V2.md)。

这份文档描述测评基础设施，不描述产品流水线。目标是：**任何一次评测结论，都能用同一份
records 复现，并追溯到数据、口径和裁判版本。**

## 一次评测拆成三段

```
生成（runner） → records.jsonl → 判分（grader） → 报告（reporter）
```

| 段 | 命令 | 产物 | 依赖 |
|---|---|---|---|
| 生成 | `--records-only` | `records.jsonl` | 模型 + 工具（沙盒或联网） |
| 判分 | `--from-records PATH` | `report.md` / `report.json` | 只读 records（+ 裁判 API） |
| 报告 | 判分同一条命令 | 报告 + run registry | — |

生成阶段不做裁判、不写报告；判分阶段不重新生成行程。因此换裁判、改口径、补人工标注，
都只需要重跑判分。

## records.jsonl

一行一条（每次 trial 一条），是评测的唯一事实源：

```json
{
  "id": "static-chengdu-03",
  "trial": 0,
  "case": {"id": "...", "query": "...", "days": 2, "cities": ["成都"], "pool": "sandbox"},
  "raw": {"status": "complete", "days": [...], "evidence": [...], "constraints": {...}},
  "checks": {"complete": true, "no_overlap": false},
  "check_details": {"no_overlap": {"class": "static", "status": "judged", "ok": false}},
  "judge": {"rubric": 0.8, "fabrication": false},
  "score": 0.82,
  "score_signal": 0.79,
  "elapsed": 16.2,
  "record_version": 1
}
```

`raw` 保留完整行程与证据，判分只读它，不回头调用产品内部。

## run registry

默认 `results/registry/runs.jsonl`，每次运行追加一行：

| 字段 | 用途 |
|---|---|
| `run_id` | 时间戳 + 随机后缀 |
| `kind` | `records` / `grade` |
| `parent_run_id` | 从 records 判分时指向生成 run |
| `commit` / `dirty` | 代码版本；dirty=true 表示有未提交改动 |
| `dataset` / `dataset_sha` | 用例文件与内容哈希 |
| `split` / `pool` / `static` | 切片与环境 |
| `judge_backend` / `judge_model` | 裁判版本 |
| `score_version` / `constraint_set` | 打分口径与约束集版本 |
| `records_path` / `report_path` | 产物位置 |
| `summary` | 关键指标（全过数、可交付、rubric、综合分） |

查询示例：

```bash
python3 - <<'PY'
from evaluation import registry
for run in registry.read_all():
    print(run["run_id"], run["kind"], run["commit"], run["summary"].get("all_checks_passed"))
PY
```

## 打分口径

所有公式在 `evaluation/scoring.py`，`SCORE_VERSION` 随之升级：

- `combined_score`：0.6×硬检查 + 0.4×rubric − 0.2×编造；
- `combined_score_v2`：门槛检查只封顶，分数由信号检查与 rubric 决定；
- `is_deliverable`：全硬检查过 + rubric≥0.7 + 无编造。

`product_checks.py` 只做兼容性导出，不再定义第二份公式。

## 命令

```bash
# 只生成 records（不判分、不写报告）
python3 -m evaluation.product_eval --static --cases evaluation/static_cases.json \
  --split test --records-out results/records/static-test.jsonl --records-only \
  --registry results/registry/runs.jsonl

# 从 records 判分并出报告
python3 -m evaluation.product_eval --static --cases evaluation/static_cases.json \
  --from-records results/records/static-test.jsonl --registry results/registry/runs.jsonl

# 完整跑（生成 + 判分 + 报告，同时落 records）
python3 -m evaluation.product_eval --spec evaluation/specs/static.yaml --static
```

## 三条不变量

1. **生成与判分分离**：`records.jsonl` 是唯一事实源，判分可离线重跑；
2. **口径版本化**：报告写明 `score_version`/`constraint_set`，改口径能重算旧 records；
3. **运行可追溯**：每次 run 有 commit、数据哈希、裁判版本与产物路径。

## 还没有做的（L4 方向）

- harness 仍是同进程（直接 import `AgentWorkflow`），未改成 HTTP 黑盒；
- records 里没有逐阶段 trace 的完整快照（只有耗时汇总）；
- 裁判结果未做本地缓存，复判仍要调 API；
- 没有数据集 schema 校验与 dataset card。

这些是下一步，不阻塞“同输入可复现”。
