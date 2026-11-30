"""P1 记忆：可检索的历史对话、结构化笔记与请求时注入块。

四层里只先落三件：
- transcripts：messages 的 FTS5 索引（中文用 trigram；不可用时退化为 LIKE）；
- memory notes：memory_notes 表，带证据、作用域与过期时间；
- representations：data/memory/wiki/<city>.md 与 data/memory/MEMORY.md。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MEMORY_DIR = Path(os.getenv("MEMORY_DIR", "data/memory"))
WIKI_DIR = MEMORY_DIR / "wiki"
INDEX_PATH = MEMORY_DIR / "MEMORY.md"
DEFAULT_BUDGET = 1500
NOTE_MAX_CHARS = 120
CAVEAT = "记忆可能过时；与本次明确要求或工具证据冲突时，以本次为准。"

NOTE_WRITER_SYSTEM_PROMPT = """你是行程复盘助手。根据本次已完成的行程、证据和用户需求，提炼最多 5 条以后可复用的笔记。
规则：
- 只写可复用的信息：城市经验、地点教训、行程模板；不写一次性安排、天气或未核实的价格。
- 每条必须带 evidence_id，只能从给定证据 id 里选。
- scope 只能是 city（key=城市名）、place（key=地点名）、trip（key=行程主题）。
- value 不超过 120 字，写事实加建议，不写“很好/一般”这类空评价。
- 没有值得记的就返回 {"notes": []}。
只返回 JSON：{"notes":[{"scope":"city","key":"杭州","value":"...","kind":"lesson","evidence_id":"e1","importance":5}]}
"""
SCOPES = ("user", "city", "place", "trip")
KINDS = ("preference", "constraint", "lesson", "plan", "fact")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def memory_enabled() -> bool:
    return os.getenv("MEMORY_NOTES", "1").strip().lower() not in ("0", "false", "off", "no")


def _connect(store: Any) -> sqlite3.Connection:
    return store._connect()


def fts_ready(store: Any) -> bool:
    return bool(getattr(store, "fts_enabled", False))


def _clean(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _message(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "message_id": row["id"],
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "content": _clean(row["content"], 160),
        "created_at": row["created_at"],
    }


def search_transcripts(store: Any, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """按中文子串检索历史对话；FTS5 不可用时退化为 LIKE。"""
    text = _clean(query, 60)
    if not text:
        return []
    with _connect(store) as db:
        if fts_ready(store) and len(text) >= 3:
            match = '"' + text.replace('"', '""') + '"'
            try:
                rows = db.execute(
                    "SELECT m.id, m.conversation_id, m.role, m.content, m.created_at "
                    "FROM memory_fts JOIN messages m ON m.id = memory_fts.message_id "
                    "WHERE memory_fts MATCH ? ORDER BY bm25(memory_fts) LIMIT ?",
                    (match, int(limit))).fetchall()
                return [_message(row) for row in rows]
            except sqlite3.OperationalError:
                pass
        rows = db.execute(
            "SELECT id, conversation_id, role, content, created_at FROM messages "
            "WHERE content LIKE ? ORDER BY id DESC LIMIT ?",
            (f"%{text}%", int(limit))).fetchall()
    return [_message(row) for row in rows]


def _note(store: Any, note_id: int) -> dict[str, Any]:
    with _connect(store) as db:
        row = db.execute("SELECT * FROM memory_notes WHERE id=?", (int(note_id),)).fetchone()
    return dict(row) if row else {}


def add_note(store: Any, *, scope: str, key: str, value: str, kind: str,
             evidence_kind: str, evidence_id: str, confidence: float = 0.8,
             importance: int = 5, expires_at: str | None = None,
             status: str = "confirmed") -> dict[str, Any]:
    """写一条笔记。必须带证据；用户级同 key 的新值会覆盖旧值并保留 prev_value。"""
    if scope not in SCOPES:
        raise ValueError(f"未知 scope: {scope}")
    if kind not in KINDS:
        raise ValueError(f"未知 kind: {kind}")
    if not evidence_kind or not str(evidence_id):
        raise ValueError("笔记必须带证据（evidence_kind/evidence_id）")
    key_text, value_text = _clean(key, 60), _clean(value, NOTE_MAX_CHARS)
    if not key_text or not value_text:
        raise ValueError("笔记的 key/value 不能为空")
    now = _now()
    previous: str | None = None
    with _connect(store) as db:
        if scope == "user":
            old = db.execute(
                "SELECT id, value FROM memory_notes WHERE scope='user' AND key=? "
                "AND status='confirmed' ORDER BY importance DESC, id DESC LIMIT 1",
                (key_text,)).fetchone()
            if old and old["value"] != value_text:
                previous = old["value"]
                db.execute("UPDATE memory_notes SET status='superseded', updated_at=? WHERE id=?",
                           (now, old["id"]))
        duplicate = db.execute(
            "SELECT id FROM memory_notes WHERE scope=? AND key=? AND value=? AND status='confirmed'",
            (scope, key_text, value_text)).fetchone()
        if duplicate:
            db.execute("UPDATE memory_notes SET updated_at=?, confidence=MAX(confidence,?), "
                       "importance=MAX(importance,?) WHERE id=?",
                       (now, float(confidence), int(importance), duplicate["id"]))
            return _note(store, duplicate["id"])
        cursor = db.execute(
            "INSERT INTO memory_notes(scope,key,value,kind,confidence,importance,status,"
            "evidence_kind,evidence_id,prev_value,expires_at,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (scope, key_text, value_text, kind, float(confidence), int(importance), status,
             evidence_kind, str(evidence_id), previous, expires_at, now, now))
    return _note(store, int(cursor.lastrowid))


def list_notes(store: Any, *, scope: str | None = None, key: str | None = None,
               status: str | None = "confirmed", include_expired: bool = False,
               limit: int = 50) -> list[dict[str, Any]]:
    query = "SELECT * FROM memory_notes WHERE 1=1"
    params: list[Any] = []
    if scope:
        query += " AND scope=?"
        params.append(scope)
    if key:
        query += " AND key=?"
        params.append(key)
    if status:
        query += " AND status=?"
        params.append(status)
    if not include_expired:
        query += " AND (expires_at IS NULL OR expires_at > ?)"
        params.append(_now())
    query += " ORDER BY importance DESC, updated_at DESC, id DESC LIMIT ?"
    params.append(int(limit))
    with _connect(store) as db:
        rows = db.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def search_notes(store: Any, terms: list[str], *, limit: int = 10) -> list[dict[str, Any]]:
    cleaned = [term for term in (_clean(item, 40) for item in terms) if term]
    if not cleaned:
        return []
    clauses = " OR ".join("(key LIKE ? OR value LIKE ?)" for _ in cleaned)
    params: list[Any] = []
    for term in cleaned:
        params.extend([f"%{term}%", f"%{term}%"])
    params.extend([_now(), int(limit)])
    with _connect(store) as db:
        rows = db.execute(
            f"SELECT * FROM memory_notes WHERE status='confirmed' AND {clauses} "
            "AND (expires_at IS NULL OR expires_at > ?) "
            "ORDER BY importance DESC, updated_at DESC LIMIT ?", params).fetchall()
    return [dict(row) for row in rows]


def _slug(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff-]+", "-", text.strip()).strip("-") or "unknown"


def load_wiki(city: str, *, max_chars: int = 800) -> str:
    path = WIKI_DIR / f"{_slug(city)}.md"
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8").strip()[: int(max_chars)]
    except OSError:
        return ""


def wiki_pages() -> list[str]:
    if not WIKI_DIR.is_dir():
        return []
    return sorted(path.stem for path in WIKI_DIR.glob("*.md"))[:20]


def render_index(store: Any, *, max_lines: int = 200) -> str:
    """生成 MEMORY.md 的正文；只放索引与短句，不放全文。"""
    try:
        from product.profile import LABELS
    except Exception:  # noqa: BLE001 - 标签缺失不影响索引
        LABELS = {}
    lines = ["# 记忆索引", ""]
    facts = store.list_facts(status="confirmed")[:8]
    if facts:
        lines.append("## 用户")
        for fact in facts:
            label = LABELS.get(fact["key"], fact["key"])
            lines.append(f"- {label}：{_clean(fact['value'], 40)}")
        lines.append("")
    city_notes = list_notes(store, scope="city", limit=12)
    if city_notes:
        lines.append("## 城市")
        for note in city_notes:
            lines.append(f"- {note['key']}：{_clean(note['value'], 60)}")
        lines.append("")
    pages = wiki_pages()
    if pages:
        lines.append("## 城市 wiki")
        lines.extend(f"- [{city}](wiki/{city}.md)" for city in pages[:10])
        lines.append("")
    with _connect(store) as db:
        trips = db.execute("SELECT query, created_at FROM trips ORDER BY created_at DESC LIMIT 3").fetchall()
    if trips:
        lines.append("## 最近行程")
        for trip in trips:
            lines.append(f"- {trip['created_at'][:10]}：{_clean(trip['query'], 40)}")
        lines.append("")
    return "\n".join(lines[: int(max_lines)]).rstrip() + "\n"


def write_index(store: Any, path: Path | None = None) -> Path:
    target = path or INDEX_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_index(store), encoding="utf-8")
    return target


def _facts_block(store: Any, limit: int = 6) -> str:
    try:
        from product.profile import LABELS
    except Exception:  # noqa: BLE001
        LABELS = {}
    rows = store.list_facts(status="confirmed")[: int(limit)]
    if not rows:
        return ""
    return "\n".join(f"- {LABELS.get(row['key'], row['key'])}：{_clean(row['value'], 40)}" for row in rows)


def _transcript_hits(store: Any, query: str, cities: list[str], *, limit: int = 3) -> list[dict[str, Any]]:
    """按城市与查询片段检索历史对话，去重后返回。"""
    if not re.search(r"上次|之前|以前|还记得|上次去", query or ""):
        return []
    hits: list[dict[str, Any]] = []
    seen: set[int] = set()
    for term in [*cities, (query or "")[:20]]:
        term = _clean(term, 20)
        if not term:
            continue
        for hit in search_transcripts(store, term, limit=limit):
            if hit["message_id"] not in seen:
                seen.add(hit["message_id"])
                hits.append(hit)
    return hits[: int(limit)]


def search_memory(store: Any, constraints: dict[str, Any], query: str = "",
                  *, limit: int = 8) -> dict[str, Any]:
    """只读记忆检索：城市 wiki、相关笔记与（需要的）历史对话片段。"""
    cities = [str(city) for city in (constraints.get("destinations") or []) if str(city).strip()][:2]
    terms = cities + [str(item) for item in (constraints.get("preferences") or []) if str(item).strip()][:4]
    wiki = {city: text for city in cities if (text := load_wiki(city, max_chars=600))}
    transcripts = _transcript_hits(store, query, cities, limit=3)
    return {
        "cities": cities,
        "wiki": wiki,
        "notes": search_notes(store, terms, limit=limit) if terms else [],
        "transcripts": transcripts,
    }


def memory_block(store: Any, constraints: dict[str, Any], query: str = "", *,
                 budget: int = DEFAULT_BUDGET, include_wiki: bool = True,
                 include_transcripts: bool = True) -> tuple[str, dict[str, Any]]:
    """拼请求时注入块；返回 (文本, 统计)。空记忆返回空串。"""
    if not memory_enabled():
        return "", {}
    cities = [str(city) for city in (constraints.get("destinations") or []) if str(city).strip()][:2]
    sections: list[str] = []
    stats: dict[str, Any] = {"cities": cities, "facts": 0, "notes": 0, "wiki": 0, "transcripts": 0}

    facts = _facts_block(store)
    if facts:
        sections.append("### 用户偏好\n" + facts)
        stats["facts"] = facts.count("\n") + 1

    if include_wiki:
        for city in cities:
            wiki = load_wiki(city, max_chars=600)
            if wiki:
                sections.append(f"### 城市经验：{city}\n{wiki}")
                stats["wiki"] += 1

    note_terms = cities + [
        str(item) for item in (constraints.get("preferences") or []) if str(item).strip()
    ][:4]
    notes = search_notes(store, note_terms, limit=6) if note_terms else []
    if notes:
        body = "\n".join(
            f"- [{note['scope']}/{note['key']}] {note['value']}" for note in notes)
        sections.append("### 相关笔记\n" + body)
        stats["notes"] = len(notes)

    if include_transcripts:
        hits = _transcript_hits(store, query, cities, limit=3)
        if hits:
            body = "\n".join(
                f"- {hit['created_at'][:10]} {hit['role']}：{hit['content'][:80]}" for hit in hits)
            sections.append("### 历史对话\n" + body)
            stats["transcripts"] = len(hits)

    if not sections:
        return "", stats

    header = f"## 记忆\n{CAVEAT}"
    text, used = header, len(header)
    for section in sections:
        addition = "\n\n" + section
        if used + len(addition) > budget:
            remaining = max(0, budget - used - 4)
            if remaining > 40:
                text += "\n\n" + section[:remaining] + "…"
            break
        text += addition
        used += len(addition)
    stats["chars"] = len(text)
    return text, stats


def main(argv: list[str] | None = None) -> int:
    """重建 MEMORY.md 或检索记忆：python -m product.memory_notes index|search。"""
    import argparse
    import json as _json

    from product.store import Store

    parser = argparse.ArgumentParser(description="P1 记忆工具")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="重建 data/memory/MEMORY.md")
    search = sub.add_parser("search", help="检索笔记与历史对话")
    search.add_argument("text")
    search.add_argument("--city", action="append", default=[])
    args = parser.parse_args(argv)

    store = Store()
    if args.command == "index":
        print(write_index(store))
        return 0
    constraints = {"destinations": args.city}
    print(_json.dumps(search_memory(store, constraints, args.text),
                      ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _default_expiry(scope: str) -> str | None:
    from datetime import timedelta

    days = {"city": 180, "place": 180, "trip": 90}.get(scope)
    if not days:
        return None
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def _note_exists(store: Any, scope: str, key: str, value: str) -> bool:
    with _connect(store) as db:
        row = db.execute(
            "SELECT 1 FROM memory_notes WHERE scope=? AND key=? AND value=? AND status='confirmed' LIMIT 1",
            (scope, key, value)).fetchone()
    return row is not None


def evidence_ids(evidence: list[dict[str, Any]]) -> set[str]:
    """证据组的 id 集合；兼容 evidence_id 字段。"""
    ids: set[str] = set()
    for item in evidence or []:
        if not isinstance(item, dict):
            continue
        ident = item.get("id") or item.get("evidence_id")
        if ident:
            ids.add(str(ident))
    return ids


def build_note_writer_prompt(query: str, constraints: dict[str, Any], days: list[dict[str, Any]],
                             evidence: list[dict[str, Any]], existing: list[dict[str, Any]],
                             *, limit: int = 5) -> str:
    """给 note_writer 的输入：需求、行程、可用证据、已有笔记。"""
    lines = [f"需求：{_clean(query, 300)}"]
    keep = {key: constraints.get(key) for key in
            ("destinations", "days", "people", "pace", "companions", "preferences") if constraints.get(key)}
    lines.append("条件：" + _clean(json.dumps(keep, ensure_ascii=False), 400))
    for day in days[:10]:
        titles = []
        for item in (day.get("activities") or [])[:6]:
            title = _clean(item.get("title"), 40)
            if title:
                titles.append(f"{title} {_clean(item.get('start'), 5)}".strip())
        if titles:
            lines.append(f"第{day.get('day')}天：" + "；".join(titles))
    evidence_items = [item for item in evidence if isinstance(item, dict)][:20]
    if evidence_items:
        lines.append("可用证据：")
        for item in evidence_items:
            ident = item.get("id") or item.get("evidence_id")
            names = "、".join(_clean(entry.get("name"), 20)
                             for entry in (item.get("items") or [])[:6] if isinstance(entry, dict))
            lines.append(f"- {ident}（{_clean(item.get('city'), 10)}）: {names or _clean(item.get('name'), 30)}")
    if existing:
        lines.append("已有笔记（避免重复）：")
        for note in existing[:10]:
            lines.append(f"- [{note['scope']}/{note['key']}] {_clean(note['value'], 60)}")
    lines.append(f"最多输出 {limit} 条，没有就返回空列表。")
    return "\n".join(lines)


def write_notes(store: Any, candidates: Any, *, allowed_evidence: set[str],
                source: str = "trip", limit: int = 5) -> dict[str, Any]:
    """校验并写入 note_writer 的候选笔记；证据不在给定集合里的一律丢弃。"""
    written: list[int] = []
    skipped: list[str] = []
    per_key: dict[tuple[str, str], int] = {}
    if not isinstance(candidates, list):
        return {"written": 0, "skipped": ["notes 不是列表"], "note_ids": []}
    for item in candidates[: int(limit)]:
        if not isinstance(item, dict):
            skipped.append("条目不是对象")
            continue
        scope = str(item.get("scope") or "").strip()
        kind = str(item.get("kind") or "lesson").strip()
        if kind == "template":
            kind = "plan"
        evidence_id = str(item.get("evidence_id") or "").strip()
        key, value = _clean(item.get("key"), 60), _clean(item.get("value"), NOTE_MAX_CHARS)
        if scope not in ("city", "place", "trip"):
            skipped.append(f"scope 不允许：{scope}")
            continue
        if kind not in KINDS:
            skipped.append(f"kind 不允许：{kind}")
            continue
        if evidence_id not in allowed_evidence:
            skipped.append(f"证据不存在：{evidence_id}")
            continue
        if not key or not value:
            skipped.append("key/value 为空")
            continue
        if per_key.get((scope, key), 0) >= 2:
            skipped.append("同一 key 的笔记过多")
            continue
        if _note_exists(store, scope, key, value):
            skipped.append("重复")
            continue
        try:
            note = add_note(
                store, scope=scope, key=key, value=value, kind=kind,
                evidence_kind=source, evidence_id=evidence_id,
                confidence=float(item.get("confidence") or 0.8),
                importance=max(1, min(9, int(item.get("importance") or 5))),
                expires_at=_default_expiry(scope))
        except (ValueError, TypeError) as exc:
            skipped.append(str(exc)[:60])
            continue
        per_key[(scope, key)] = per_key.get((scope, key), 0) + 1
        written.append(int(note["id"]))
    return {"written": len(written), "skipped": skipped[:6], "note_ids": written}
