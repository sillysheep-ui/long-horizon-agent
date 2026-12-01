# 评测闭环：定位 → 恢复 → 修正记录

一次跑批不再只是"出个分数"，而是留下可以复查、可以续跑、可以追踪的事实。

```
跑批（逐条落盘） → 分诊（triage） → 修（按归因选动作）
      ↑                                      ↓
      └──── 只重跑失败用例（replay） ←── badcase 台账
```

## 1. 跑批：逐条落盘，随时可续

每条用例跑完立即 append 到 `records.jsonl`（含 `raw`、`checks`、`check_details`、`judge`），`kill -9` 只丢当前这一条。

```bash
# 正常跑
python3 -m evaluation.product_eval --spec evaluation/specs/travel_plan.yaml \
  --out results/product_eval/20261201-test120

# 中断后续跑：跳过已完成的 (case, trial)
python3 -m evaluation.product_eval --spec evaluation/specs/travel_plan.yaml \
  --resume results/product_eval/20261201-test120/records.jsonl \
  --out results/product_eval/20261201-test120-r2

# 只重跑检查没全过的
python3 -m evaluation.product_eval --spec evaluation/specs/travel_plan.yaml \
  --resume results/product_eval/20261201-test120/records.jsonl --retry-failed \
  --out results/product_eval/20261201-test120-fix

# 只重跑 triage 里失败的用例
python3 -m evaluation.product_eval --spec evaluation/specs/travel_plan.yaml \
  --replay results/triage/20261201-1400/triage.json \
  --out results/product_eval/20261201-replay
```

裁判结果按 `(模型, 用例, 行程内容哈希)` 缓存在 `results/judge_cache/`；`--no-judge-cache` 可关闭。同一份行程重判不再花第二次 API 钱。

## 2. 分诊：失败落到"第几天、哪个点、哪条证据、归因"

```bash
python3 -m evaluation.triage results/product_eval/20261201-test120/records.jsonl
# → results/triage/<时间戳>/triage.json + triage.md
```

归因类别（`evaluation/triage.py`）：

| 归因 | 判据 | 动作 |
|---|---|---|
| `checker_ignores_marker` | 价格写了"未核实/参考"仍被判编造 | 修 `cost_grounded` |
| `cleaned_dropped` | `trace.answer.dropped > 0` 且节奏类失败 | 清洗丢点补位 |
| `duplicate_place` | 同一天两个高度相似的地名 | 去重改为包含/公共子串 |
| `time_overlap` | 活动与餐时间重叠且地点不同 | 挪餐/重新排期 |
| `web_title` | 标题带"吗/攻略/官网/…" | 检索标题归一 |
| `snapshot_missing_city` | 城市不在快照 | 补数据或 intake 拦截 |
| `unknown_place` | 地点不在证据里 | 收紧匹配/重排 |
| `model_pace` | 节奏类失败且没有丢点 | 提示词/重排 |
| `judge` | 硬检查全过但裁判标编造 | 先校准裁判，不改产品 |

每条还有 `location`（从约束引擎的 `actual` 取"第 N 天「XX」…"）、`evidence_id`、`suggested action`。

## 3. 修正记录：badcase 台账

```bash
# 登记
python3 -m evaluation.badcases add --case dali-3d --check no_fabricated_cost \
  --cause checker_ignores_marker --action "识别未核实标记"

# 修完验证后关闭
python3 -m evaluation.badcases close bc-20261201-01 --commit <sha> --verify-run <run_id>
```

台账在 `evaluation/badcases.json`，跟用例一起进版本库。修完后用 `--replay` 只跑受影响的用例，再 `python3 -m evaluation.compare <旧报告> <新报告>` 看配对区间，最后跑回归集门禁。

## 判定"修复完成"的标准

1. `triage` 里该归因的条数归零（或消失）；
2. replay 的失败用例配对区间跨过 0；
3. 回归集 8/8；
4. badcase 记录里有 `fix_commit` 和 `verify_run`。
