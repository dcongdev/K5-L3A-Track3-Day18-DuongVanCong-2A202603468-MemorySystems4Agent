from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import LabConfig, load_config
from memory_store import CompactMemoryManager, UserProfileStore


def make_config(tmp_path: Path) -> LabConfig:
    return replace(
        load_config(tmp_path), state_dir=tmp_path / "state", live_mode=False,
        compact_threshold_tokens=180, compact_keep_messages=2,
    )


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path)
    assert store.read_text("reader") == ""
    path = store.write_text("reader", "Hội An, Hội An")
    store.write_text("Reader", "Bắc Ninh")
    assert path.name == "User.md"
    assert store.edit_text("reader", "Hội An", "Vĩnh Long")
    assert not store.edit_text("reader", "Huế", "Đà Lạt")
    reopened = UserProfileStore(tmp_path)
    assert reopened.read_text("reader") == "Vĩnh Long, Hội An"
    assert reopened.read_text("Reader") == "Bắc Ninh"
    assert reopened.file_size("reader") == len("Vĩnh Long, Hội An".encode("utf-8"))


def test_compact_trigger(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    manager = CompactMemoryManager(config.compact_threshold_tokens, config.compact_keep_messages)
    manager.append("demo", "user", "Tôi tên là Thanh Vân.")
    assert manager.compaction_count("demo") == 0
    recent = [f"Lượt {i}: " + "Phân tích tiến độ dự án. " * 45 for i in range(8)]
    for message in recent:
        manager.append("demo", "user", message)
    context = manager.context("demo")
    assert context["compactions"] > 1
    assert "Thanh Vân" in context["summary"]
    assert context["messages"] == [{"role": "user", "content": text} for text in recent[-2:]]
    assert manager.compaction_count("other") == 0


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for agent in (baseline, advanced):
        agent.reply("reader", "learn", "Tôi tên là Thanh Vân. Tôi sống ở Hội An. Tôi nuôi mèo.")
        agent.reply("reader", "learn", "Tôi không còn ở Hội An, giờ tôi sống ở Vĩnh Long.")
    question = "Tên tôi là gì và tôi sống ở đâu?"
    assert "Vĩnh Long" in baseline.reply("reader", "learn", question)["response"]
    assert "Thanh Vân" not in baseline.reply("reader", "fresh", question)["response"]
    restarted = AdvancedAgent(config, force_offline=True)
    answer = restarted.reply("reader", "fresh", question)["response"]
    assert "Thanh Vân" in answer and "Vĩnh Long" in answer
    assert "Hội An" not in answer
    assert "mèo" in restarted.reply("reader", "fresh", "Nhắc lại giúp mình: tên, và tôi nuôi con gì.")["response"]
    assert "mèo" in AdvancedAgent(config, force_offline=True).reply(
        "reader", "another", "Tôi nuôi con gì?"
    )["response"]
    assert "Thanh Vân" not in restarted.reply("other", "fresh", question)["response"]


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    baseline = BaselineAgent(config, force_offline=True)
    advanced = AdvancedAgent(config, force_offline=True)
    for index in range(20):
        message = f"Lượt {index}: " + "Thử nghiệm trên luồng dữ liệu dài. " * 35
        for agent in (baseline, advanced):
            agent.reply("reader", "long", message)
    assert advanced.compaction_count("long") > 0
    assert 0 < advanced.prompt_token_usage("long") < baseline.prompt_token_usage("long")
    assert advanced.token_usage("long") == baseline.token_usage("long")
