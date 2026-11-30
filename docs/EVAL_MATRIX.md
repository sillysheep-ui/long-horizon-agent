# 全量评测矩阵（2026-11-30，v3 口径）

同一天、同一版代码下六套评测的全量结果。报告在 `results/`（gitignored），本文只记录结论与命令。

## 结果

| 套件 | 用例 | 全过 | 主指标 | rubric | 可交付 | 未判 | 编造标记 | 平均耗时 | 裁判 |
|---|---|---|---|---|---|---|---|---|---|
| 单轮 test | 120 | 104（86.7%） | macro 0.867 | 0.834 | 80（66.7%） | 8 | 21 | 24.25s | `deepseek-chat` |
| 静态 test | 80 | 77（96.3%） | macro 0.963 | 0.729 | 34（42.5%） | 2 | 43 | 19.21s | `deepseek-v4-flash` |
| 回归 | 8 | 8（100%） | macro 1.000 | 0.783 | 4（50%） | 2 | 2 | 14.68s | `deepseek-v4-flash` |
| 能力 holdout | 40 | 36（90.0%） | macro 0.900 | 0.718 | 18（45%） | 1 | 19 | 26.52s | `deepseek-v4-flash` |
| 多轮修改 | 30 | 29（96.7%） | `all_passed_rate 0.967` | — | — | — | — | 19.81s + 11.18s | — |
| 意图 | 40 | — | `final_accuracy 1.000` | — | — | — | — | 13.25s | — |

多轮细项：`kept_days 0.938`、`targeted_with_change 17/27`、其余检查 1.0。
意图细项：规则准确率 0.875、模型兜底率 0.30。
静态细项：`static_coverage 0.991`、unknown 12 项次（`opening_hours` 8、`no_fabricated_cost` 4）。

## 命令

```bash
python3 -m evaluation.product_eval --spec evaluation/specs/travel_plan.yaml --out results/product_eval/v3-test120-chat
python3 -m evaluation.product_eval --spec evaluation/specs/static.yaml --static --out results/product_eval/v3-static80
python3 -m evaluation.product_eval --spec evaluation/specs/regression.yaml --out results/product_eval/v3-regression8
python3 -m evaluation.product_eval --spec evaluation/specs/capability.yaml --out results/product_eval/v3-capability40
python3 -m evaluation.revision_eval --out results/revision/v3-30
python3 -m evaluation.intent_eval --out results/intent/v3-40
python3 -m evaluation.combined results/product_eval/v3-*/report.json results/revision/v3-30/report.json results/intent/v3-40/report.json
```

## 读这张表时必须注意

1. **裁判模型不一致**：单轮用 `deepseek-chat`，其余用 `deepseek-v4-flash`。同一版行程，两个裁判的编造标记差一个数量级（静态 43/80 vs 单轮 21/110），所以“可交付”不能跨套件横向比。
2. **`judge: disabled` 没被遵守**：`regression.yaml` 写的是关闭裁判，但 `product_eval` 仍跑了裁判并计入可交付；这是实现与 spec 不一致，需要修。
3. **可交付低不等于检查失败**：静态/能力/回归的可交付被裁判编造标记压住，硬检查本身是 96%/90%/100%。
4. 静态 2 条、能力 1 条裁判输出截断，rubric 缺失。
5. `combined.py` 把 test/regression/capability 都归为 `single_turn`，联合表里三行同名，需要按 dataset 区分。

## 待办（按优先级）

1. 统一裁判配置：跑批入口显式指定裁判模型，或让 spec 的 `judge` 段生效；否则矩阵不可比。
2. 裁判校准：50 条人工/代理同 rubric 复核，先定“编造”判据再谈可交付。
3. 修 `judge: disabled` 未生效。
4. 产品侧失败：单轮编造提示 21、静态 `opening_hours` 1、能力 `density/free_time` 2、多轮 `kept_days` 2。
5. `combined.py` 按 `dataset` 命名行，避免三行同名。
