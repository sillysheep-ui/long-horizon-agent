# 记忆系统（P1–P2）

参考 [Anthropic: components of agent memory](https://www.anthropic.com/research/components-of-agent-memory) 的四层
（transcripts / notes / representations / injected context）与 dreaming，但我们的流水线是确定性的，
所以不做“模型自由读写记忆”，只做**离线写入 + 请求时注入**。

## 现在有什么

| 层 | 实现 | 位置 |
|---|---|---|
| transcripts | `messages` 的 FTS5 trigram 索引，随消息插入/更新/删除自动同步；不可用时退化为 `LIKE` | `memory_fts` 表 |
| memory notes | `memory_notes` 表：scope、kind、证据、置信度、过期、`prev_value`、status | `product/memory_notes.py` |
| representations | 每个城市一个 Markdown 页 + 总索引 | `data/memory/wiki/<city>.md`、`data/memory/MEMORY.md` |
| injected context | planning 注入 ≤1500 字，answer 只注入用户偏好 ≤400 字 | `product/workflow.py` |
| notes 写入 | 行程完成后 `note_writer` 让模型提炼 ≤5 条，代码校验 scope/kind/证据后写库 | `product/workflow.py::_write_notes` |

`memory_notes` 写入必须带证据（`evidence_kind` + `evidence_id`），否则抛 `ValueError`；
用户级同 key 的新值会覆盖旧值，旧值标 `superseded`，新值记 `prev_value`。

## 怎么用

```bash
# 重建 MEMORY.md（人工查看/表示层，不参与注入）
python -m product.memory_notes index

# 按城市检索笔记、wiki 与“上次”类历史对话
python -m product.memory_notes search "上次去杭州" --city 杭州
```

环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `MEMORY_NOTES` | `1` | 设为 `0` 关闭注入（用于 A/B） |
| `MEMORY_DIR` | `data/memory` | wiki 与 `MEMORY.md` 的根目录 |
| `MEMORY_WRITER` | `1` | 设为 `0` 关闭行程结束写笔记（用于 A/B） |

注入块固定带一句“记忆可能过时；与本次明确要求或工具证据冲突时，以本次为准。”

## 当前边界

- `note_writer` 只在主流程完成后跑一次；证据 id 是证据组 id（如 `d1-p1`），
  笔记指向证据组而不是单条 item；同一 `scope + key` 单批最多 2 条；
- 没有 dreaming：不自动复核/合并/wiki 生成（P3）；
- `user_facts` 未迁移进 `memory_notes`，两套并存；
- `user_facts` 没有 `user_id`，单用户 Demo 假设；
- 没有记忆评测集（P4）；
- FTS5 不可用时退回 `LIKE`，中文只支持子串匹配，不排序。

## 下一步

1. P2（已完成）：行程完成后写笔记，`template` 归一为 `plan`，同 key 限流；
2. P3：`product/dream.py`，按水位回放、复核、合并、更新 wiki、重建索引、写 `memory_runs` 审计；
3. P4：`evaluation/memory_cases.json` 三类各 10 条，开/关 A/B 看注入准确率、遵循率、陈旧率与 token 成本。
