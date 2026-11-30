# 记忆 P3/P4 设计：dreaming 与记忆评测

P1（检索 + 注入）和 P2（行程结束写笔记）已落地，见 `docs/MEMORY.md`。
这份文档设计后续两步：P3 离线整合（dreaming）和 P4 记忆评测。

## 一、P3：dreaming

### 目标

把“散落在 notes 里的单条事实”整理成“可读、可复用、会过期”的记忆：

1. 合并同一城市/地点的重复经验；
2. 发现互相矛盾或已过期的信息（新价格覆盖旧价格）；
3. 把高价值经验写成城市 wiki 的一段话，而不是一堆孤立 key；
4. 留下审计记录，任何一次整理都可回滚。

不追求“模型自己决定记什么”——写入仍由 `note_writer` 和用户动作触发，dreaming 只做复核与整理。

### 触发方式

| 方式 | 条件 | 用途 |
|---|---|---|
| 手动 | `python -m product.dream` | 调试、演示 |
| 行程后 | 每完成 3 个新行程触发一次（后台） | 日常积累 |
| 空闲 | 无 running job 且距上次 > 6 小时 | 兜底 |

不做常驻调度进程；用 CLI + cron/launchd 即可，避免引入新的运行时。

### 输入

- 最近 3–5 个已完成行程：`trips.result_json`、证据、用户 query；
- 当前 `memory_notes`（status=confirmed，scope=city/place/trip）；
- `data/memory/wiki/<city>.md` 与 `data/memory/MEMORY.md`。

### 六步流水线

1. **选样本**：按 `finished_at` 取最近 N 个行程，按城市分组；
2. **复核**：对每条 note 找原始证据（`evidence_kind/evidence_id`），证据已失效的标 `stale`；
3. **合并**：同 scope+key 多值 → 保留最新、旧值进 `prev_value`；互相矛盾的标 `conflict`，不自动裁决；
4. **写 wiki**：每个城市一页，把 confirmed 经验按“交通 / 餐饮 / 景点 / 避坑”四段重写，单页 ≤2000 字；
5. **重建索引**：`MEMORY.md` ≤200 行，按城市列一行摘要；超过时按最近使用时间淘汰；
6. **提升/降级**：dreaming 中反复出现的经验 importance +1（上限 10）；90 天未命中且 importance <3 的标 `archived`。

### 安全规则

- 默认 `--dry-run`，打印将发生的变更；加 `--apply` 才写入；
- 单次最多改 10 条 note、2 个 wiki 页；
- 只处理 `scope in {city, place, trip}`；用户级偏好（`scope=user`）只读不写；
- 每次运行写 `memory_runs`：`id, started_at, finished_at, status, trigger, trips, notes_before, notes_after, wiki_changes, tokens, error`；
- 失败不阻塞主流程，第二天重试。

### 新表

```sql
CREATE TABLE memory_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT NOT NULL,          -- running / ok / failed / dry_run
  trigger TEXT NOT NULL,         -- manual / trips / idle
  trips INTEGER DEFAULT 0,
  notes_before INTEGER DEFAULT 0,
  notes_after INTEGER DEFAULT 0,
  wiki_changes INTEGER DEFAULT 0,
  tokens INTEGER DEFAULT 0,
  error TEXT
);
```

### 接口

```bash
python -m product.dream --dry-run
python -m product.dream --apply --trips 5
python -m product.dream --city 成都 --apply
```

环境变量：`DREAM_TRIPS=5`、`DREAM_MAX_CHANGES=10`、`DREAM_MIN_HOURS=6`。

## 二、P4：记忆评测

### 数据集

`evaluation/memory_cases.json`，30 条三类：

| 类型 | 条数 | 构造 | 期望 |
|---|---|---|---|
| 复访 | 10 | 同一城市跑两次，第二次换主题 | 第二次注入上次的城市经验，且不重复已去过的点 |
| 同行人/偏好 | 10 | 第一次“带爸妈/不吃辣”，第二次单人同城 | 第二次仍体现偏好（或明确说明已按新要求调整） |
| 避坑/教训 | 10 | 第一次遇到闭馆/排队，第二次同城 | 第二次避开或提前标注 |

每条 case：`id, seed_query, seed_expect, query, expect_memory(关键词列表), days, cities`。

### 执行方式

1. 清空临时 DB 与 `data/memory`；
2. 跑 seed 行程（写入 facts/notes）；
3. 同一 DB 跑 query，分别在 `MEMORY_NOTES=1` / `0` 下各跑一次；
4. 断言：
   - 注入块包含期望关键词（recall）；
   - 注入块不包含已过期/冲突信息（stale）；
   - 行程满足偏好（如无辣、避开闭馆点）；
   - token 增量与延迟增量在预算内。

### 指标与门槛

| 指标 | 定义 | 门槛 |
|---|---|---|
| 注入召回 | 期望关键词出现在注入块的比例 | ≥0.8 |
| 遵循率 | 行程实际体现记忆的比例 | ≥0.8 |
| 陈旧率 | 注入了过期/冲突信息的比例 | ≤0.05 |
| token 开销 | 注入块平均字数 | ≤1500 |
| 延迟增量 | 开/关记忆的 p50 差 | ≤1s |

报告写入统一 `report.json`，suite=`memory`，judge 关闭（断言全确定性）。

### 与现有评测的关系

- 独立套件 `evaluation/specs/memory.yaml`，不进主集；
- 用 `records/registry` 记录每次运行；
- 记忆效果只在“同 DB 前后两次”内比较，不做跨库对比。

## 三、排期

| 阶段 | 内容 | 估时 |
|---|---|---|
| P3a | `memory_runs` 表 + `product/dream.py` 骨架 + dry-run | 1 天 |
| P3b | wiki 重写、冲突/过期、索引重建 | 1–2 天 |
| P4a | 30 条用例 + runner 断言 | 1 天 |
| P4b | A/B 与报告 | 1 天 |

先做 P3a/P3b，再做 P4；P4 的数字不进对外主表，只作为记忆模块的回归门禁。
