# 全量评测矩阵（2026-12-01，统一裁判，v3 口径）

同一版代码下六套评测的全量结果。报告在 `results/`（gitignored），本文只记录结论与命令。

裁判口径：单轮与能力集用 `deepseek-v4-flash`；静态与回归按 spec 关闭裁判。每一行的 `judge_status` 都写在报告里。

## 结果

| 套件 | 用例 | 全过 | 主指标 | rubric | 可交付 | 未判 | 编造提示 | 平均耗时 | 裁判 |
|---|---|---|---|---|---|---|---|---|---|
| 单轮 test | 120 | 97（80.8%） | macro 0.808 | 0.741 | 44（36.7%） | 10 | 16 | 23.29s | `deepseek-v4-flash` |
| 静态 test | 80 | 72（90.0%） | macro 0.900 | — | — | 72 | 0 | 19.87s | 关闭 |
| 回归 | 8 | 8（100%） | macro 1.000 | — | — | 8 | 0 | 13.25s | 关闭 |
| 能力 holdout | 40 | 36（90.0%） | macro 0.900 | 0.718 | 18（45%） | 1 | 19 | 26.52s | `deepseek-v4-flash` |
| 多轮修改 | 30 | 29（96.7%） | `all_passed_rate 0.967` | — | — | — | — | 19.81s + 11.18s | — |
| 意图 | 40 | — | `final_accuracy 1.000` | — | — | — | — | 13.25s | — |

多轮细项：`kept_days 0.938`、`targeted_with_change 17/27`、其余检查 1.0。
意图细项：规则准确率 0.875、模型兜底率 0.30。
静态细项：`static_coverage 0.993`、unknown 9 项次（`opening_hours` 4、`no_fabricated_cost` 5）；失败 8 条：`opening_hours` 5、`density`/`day_load`/`periods`/`free_time` 各 3。
单轮细项：`no_fabricated_cost` 9、`density` 5、`day_load`/`free_time`/`periods` 各 4、`no_overlap` 1、`city_coverage` 1。

## 命令

```bash
python3 -m evaluation.product_eval --spec evaluation/specs/travel_plan.yaml --out results/product_eval/v3-test120-v4flash
python3 -m evaluation.product_eval --spec evaluation/specs/static.yaml --static --out results/product_eval/v3-static80-nojudge2
python3 -m evaluation.product_eval --spec evaluation/specs/regression.yaml --out results/product_eval/v3-regression8-nojudge2
python3 -m evaluation.product_eval --spec evaluation/specs/capability.yaml --out results/product_eval/v3-capability40
python3 -m evaluation.revision_eval --out results/revision/v3-30
python3 -m evaluation.intent_eval --out results/intent/v3-40
python3 -m evaluation.combined results/product_eval/v3-*/report.json results/revision/v3-30/report.json results/intent/v3-40/report.json
```

## 读这张表时必须注意

1. **单轮没过 spec 门槛**：`travel_plan.yaml` 的 `score_min` 是 0.80，统一裁判后综合分 0.79，跑批以退出码 1 结束。这是真实信号，不能换裁判把它“调过线”。
2. **裁判口径决定可交付**：同一批 120 条，`deepseek-chat` 判 104/120 全过、80 条可交付；`deepseek-v4-flash` 判 97/120 全过、44 条可交付。分数差异主要来自 rubric 与编造标记，不是产品两版之间的差异。
3. **静态/回归关闭裁判**：按 spec 只卡确定性检查，可交付与 rubric 不适用（表中记“—”）；不要拿这两行的“未判”去比其它套件的可交付。
4. **回归曾出现 1 条不稳定**：上一轮 `eastchina-3d` 报 `no_overlap`，重跑 8/8。回归门禁是 100%，这条要按 flaky 记录并复现，而不是改阈值。
5. **`report.json` 与 `report.md` 指标不一致**：静态套件用 `--from-records` 重判后，json 里 macro 0.938、md 里 0.95，重判路径的汇总口径待查。
6. **2026-12-01 并发事故**：两个评测共用默认 SQLite，72 条记录空检查被当通过，出现假 80/80；已修为按输出目录隔离 + `all_checks_passed` 要求非空（`8ddf544`），表中静态/回归为修复后重跑。
6. `combined.py` 把 test/regression/capability 都归为 `single_turn`，联合表里三行同名，需要按 dataset 区分。

## 待办（按优先级）

1. 修 `--from-records` 重判后的汇总口径，保证 json/md 一致。
2. 判分可信：50 条同 rubric 复核（v4-flash），先定“编造”判据，再谈可交付。
3. 产品侧真实失败：单轮编造提示 16、`density`/`day_load`/`free_time`/`periods` 的节奏类失败、静态 `opening_hours`。
4. 回归 flaky 复现：`eastchina-3d` 的 `no_overlap`。
5. `combined.py` 按 `dataset` 命名行。
