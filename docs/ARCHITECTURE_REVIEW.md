# 架构复盘：单一校验入口与地点级证据

这份文档只处理两条已确认的架构债：

1. 运行时和评测各有一套校验器、阈值不一致；
2. `evidence_id` 是“查询组”级，不是“地点”级。

目标是让校验只有一个引擎入口，让每个地点有稳定身份；分两步做，每步可独立回滚。

## 一、现状

### 1.1 两套校验器

| 位置 | 内容 | 调用方 |
|---|---|---|
| `product/plan_rules.py::validate_plan` | 12 类：`too_many`、`unknown_place`、`bad_time`、`too_early`、`day_end`、`overlap`、`closed`、`transit_short`、`missing_meal`、`missing_lunch`、`missing_dinner`、`meal_far` | `product/workflow.py` 运行时 |
| `product/constraints/sets/v1.json` | 20 条声明式检查（时间/餐食/预算/地点/证据） | 评测 `evaluation/product_checks.py` |
| `product/constraints/sets/runtime.json` | 5 条：`too_many`、`order`、`overlap`、`over_hours`、`bad_time` | `product/plancheck.py` |

冲突示例：

- `overlap`：plan_rules 把餐和活动放同一条时间线；`v1.json` 的 `no_overlap` 曾经 `include_meals=false`（已改 true），但 `runtime.json` 仍是旧语义；
- `day_end`：plan_rules 判“结束晚于 21:00”，`over_hours` 判“总时长超上限”，两者都会报但不互相替代；
- 餐：plan_rules 有 `missing_lunch/missing_dinner/meal_far`，评测侧没有对应检查，所以运行时发现的问题不会进入报告；
- 地点：plan_rules 用 `clean_place_name` 比对标题，评测的 `opening_hours` 也按标题取证据，两边清洗规则一旦漂移就出现“运行时过、评测挂”。

### 1.2 证据粒度

当前证据结构：

```json
{"id": "d1-p1", "tool": "poi", "query": "成都 熊猫基地", "status": "ok",
 "items": [{"name": "成都大熊猫繁育研究基地", "coordinates": [104.15, 30.73]},
           {"name": "熊猫谷", "coordinates": [103.59, 30.90]}]}
```

问题：

- `evidence_id` 指向一组 1–3 个地点，模型可以拿同一个 id 排两个不同地点；
- 清洗 `match_activity` 按标题在组内找，标题对不上时静默替换/丢弃（`postprocess.py:144`）；
- 校验按标题查证据，同名/别名/带后缀会漂移；
- provenance 只能记到组，不能回答“这条事实来自哪个地点”。

## 二、目标

### 2.1 一个引擎、一个入口、两套集合

- 所有校验都走 `product/constraints/engine.py::evaluate`；
- 两个声明式集合：`runtime.json`（运行时，决定是否重排/报错）与 `v1.json`（评测，20 条）；
- 对外入口：
  - `product/validator.py::validate_runtime(days, evidence, constraints) -> list[Issue]`（运行时）
  - `evaluation/product_checks.py::check_details(case, result)`（评测，内部同一引擎）
- `plan_rules.py` 先保留为薄适配器并标 deprecated，双跑一致后删除。

### 2.2 地点级证据

- 组 id 保留（`d1-p1`），组内每个 item 增加 `item_id = f"{group_id}#{index}"`；
- 回答协议增加可选 `evidence_item_id`；模型优先引用它；
- 匹配顺序：`evidence_item_id` → `(group_id, clean_title)` → `clean_title`，并记录 `matched_by`；
- 校验、provenance、去重都按 item 级；
- 历史数据没有 `item_id` 时回退到标题匹配，并记 `legacy_match=true`。

## 三、迁移步骤

### 第 1 步：双跑对照（不改行为）

1. 新建 `product/validator.py`：内部 `build_view` + `engine.evaluate(runtime_set)`，把 `Finding` 转成 `{day, code, name, detail}`；
2. 先只覆盖 `runtime.json` 现有 5 条 + `plan_rules` 的 12 类，输出合并结果（按 `(day, code, name)` 去重）；
3. 加 `tests/test_validator_parity.py`：同一批 fixture 跑旧 `validate_plan` 与新 `validate_runtime`，断言 issues 集合一致；
4. **不切换 workflow**，只加对比测试与 trace。

### 第 2 步：把 plan_rules 的规则搬进 ops

在 `product/constraints/ops.py` 增加算子：

- `transit_short`：相邻活动直线距离 / 20km/h + 10 分钟缓冲；
- `meal_window`：午餐 11:00–14:30、晚餐 17:00–21:00；可参数化 `which=noon|evening`；
- `meal_far`：餐到当天最近活动 >15km；
- `unknown_place`、`bad_time`、`early_start`、`day_end`、`too_many`：复用现有坐标/时间解析。

扩展 `runtime.json` 到 12 条，阈值与 plan_rules 保持一致。
`validator.validate_runtime` 改为只走 `engine.evaluate`；`plan_rules` 变适配器。
测试：现有 `tests/test_plan_rules.py` 全部保留通过（适配器输出不变）。

### 第 3 步：workflow 切换

`product/workflow.py` 的 `validate_plan(...)` 调用改为 `validate_runtime(...)`；`_rule_violations` 改读 `Issue.code`。
跑沙盒 3 条 + test 20 条，确认 `plan_rules.issues` 数量与旧一致；不一致的逐条对照。
旧 `plan_rules.py` 删除（或保留一个版本用于回退）。

### 第 4 步：item_id 协议

1. `product/workflow.py` 构造证据时给每个 item 加 `item_id`；
2. `product/prompts.py` 的 answer 协议增加 `evidence_item_id`（可选），提示词要求“优先引用 item_id”；
3. `product/schemas.py` 的 `Activity`/`Meal` 增加字段；
4. `product/postprocess.match_activity` 按三级顺序匹配并记录 `matched_by`；
5. `provenance.py` 记录 item 级来源。

### 第 5 步：校验切 item 级

- `plan_rules`/新算子里的地点解析改 `evidence_item_id`；
- `opening_hours`、`no_fabricated_cost`、`unknown_place` 都按 item 取字段；
- `evaluation/product_checks.py` 的 `title_matches_evidence` 改 item 级；
- 历史 records（无 item_id）走标题回退，重判时记 `legacy_match`。

### 第 6 步：收尾

- 删除标题兜底（或保留但 trace 告警）；
- 文档：`docs/PROJECT_MAP.md`、`docs/PRODUCT_EVAL.md` 更新；
- 评测：test 120 重跑一次，确认无行为变化阶段分数变化 <0.5pp。

## 四、验收

- `pytest` 全绿；`tests/test_validator_parity.py` 在过渡期必须存在；
- 真实沙盒 3 条：`plan_rules.issues` 与旧实现逐条一致；
- 新证据协议下，随机 20 条行程里 ≥95% 的活动能解析到唯一 `item_id`，其余走 fallback 并有记录；
- 评测报告里 `unknown` 不因这次改造增加；
- 每一步一个 commit，可单独回退。

## 五、风险

- 算子搬家会改阈值细节（例如 `over_hours` 与 `day_end` 的边界），必须用 fixture 对照；
- item_id 进协议会改模型输出分布，需要 A/B 看 rubric 与检查通过率；
- 历史 records 不含 item_id，离线重判只能走标题回退，不能直接比较新旧证据匹配率。

## 六、排期

| 步骤 | 估时 |
|---|---|
| 1 双跑对照 | 0.5 天 |
| 2 规则搬 ops | 1 天 |
| 3 workflow 切换 | 0.5 天 |
| 4 item_id 协议 | 1 天 |
| 5 校验切 item 级 | 1 天 |
| 6 收尾 + 重跑 | 0.5 天 |
