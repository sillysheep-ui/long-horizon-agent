"""P1 记忆：transcript 检索、笔记写入与注入块。"""

import pytest

from product import memory_notes
from product.store import Store


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(memory_notes, "WIKI_DIR", tmp_path / "wiki")
    monkeypatch.setattr(memory_notes, "INDEX_PATH", tmp_path / "MEMORY.md")
    monkeypatch.setenv("MEMORY_NOTES", "1")
    return Store(str(tmp_path / "agent.db"))


def test_search_transcripts_finds_chinese_substring(store):
    conversation = store.create_conversation("杭州")["conversation_id"]
    store.append_message(conversation, "user", "上次去杭州西湖人很多，早上八点前人少")
    hits = memory_notes.search_transcripts(store, "杭州西湖")
    assert hits
    assert "杭州" in hits[0]["content"]


def test_add_note_and_dedupe(store):
    note = memory_notes.add_note(
        store, scope="city", key="杭州", value="灵隐寺周一闭馆", kind="lesson",
        evidence_kind="trip", evidence_id="t1")
    assert note["id"] and note["scope"] == "city"
    again = memory_notes.add_note(
        store, scope="city", key="杭州", value="灵隐寺周一闭馆", kind="lesson",
        evidence_kind="trip", evidence_id="t1")
    assert again["id"] == note["id"]
    assert len(memory_notes.list_notes(store, scope="city")) == 1


def test_note_requires_evidence(store):
    with pytest.raises(ValueError):
        memory_notes.add_note(store, scope="city", key="杭州", value="x", kind="lesson",
                              evidence_kind="", evidence_id="")


def test_user_note_supersedes_with_prev_value(store):
    memory_notes.add_note(store, scope="user", key="pace", value="relaxed",
                          kind="preference", evidence_kind="message", evidence_id="1")
    latest = memory_notes.add_note(store, scope="user", key="pace", value="packed",
                                   kind="preference", evidence_kind="message", evidence_id="2")
    assert latest["prev_value"] == "relaxed"
    rows = memory_notes.list_notes(store, scope="user", status=None)
    statuses = {row["value"]: row["status"] for row in rows}
    assert statuses == {"relaxed": "superseded", "packed": "confirmed"}


def test_memory_block_includes_wiki_and_notes(store):
    memory_notes.WIKI_DIR.mkdir(parents=True)
    (memory_notes.WIKI_DIR / "杭州.md").write_text("# 杭州\n- 西湖早 8 点前人少", encoding="utf-8")
    memory_notes.add_note(store, scope="city", key="杭州", value="灵隐寺周一闭馆",
                          kind="lesson", evidence_kind="trip", evidence_id="t1")
    text, stats = memory_notes.memory_block(store, {"destinations": ["杭州"]})
    assert "西湖早 8 点" in text
    assert "灵隐寺周一闭馆" in text
    assert stats["wiki"] == 1 and stats["notes"] == 1
    assert len(text) <= memory_notes.DEFAULT_BUDGET


def test_memory_block_respects_budget(store):
    for index in range(20):
        memory_notes.add_note(store, scope="city", key="杭州", value="经验" * 40,
                              kind="lesson", evidence_kind="trip", evidence_id=str(index))
    text, _ = memory_notes.memory_block(store, {"destinations": ["杭州"]}, budget=200)
    assert 0 < len(text) <= 200


def test_render_index_contains_confirmed_fact(store):
    store.add_fact({"key": "food.avoid", "value": "辣", "confidence": 0.9,
                    "importance": 8, "status": "confirmed"})
    path = memory_notes.write_index(store)
    content = path.read_text(encoding="utf-8")
    assert "# 记忆索引" in content
    assert "辣" in content


def test_memory_disabled(store, monkeypatch):
    monkeypatch.setenv("MEMORY_NOTES", "0")
    text, stats = memory_notes.memory_block(store, {"destinations": ["杭州"]})
    assert text == "" and stats == {}


def test_search_memory_merges_sources(store):
    memory_notes.WIKI_DIR.mkdir(parents=True)
    (memory_notes.WIKI_DIR / "杭州.md").write_text("- 西湖早去", encoding="utf-8")
    memory_notes.add_note(store, scope="city", key="杭州", value="灵隐寺周一闭馆",
                          kind="lesson", evidence_kind="trip", evidence_id="t1")
    conversation = store.create_conversation("杭州")["conversation_id"]
    store.append_message(conversation, "user", "上次在杭州吃片儿川")
    result = memory_notes.search_memory(store, {"destinations": ["杭州"]}, "上次去杭州")
    assert result["wiki"]["杭州"]
    assert len(result["notes"]) == 1
    assert result["transcripts"]
