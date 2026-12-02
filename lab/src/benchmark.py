from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from typing import Any

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def _matched_count(answer: str, expected: list[str]) -> int:
    normalized_answer = unicodedata.normalize("NFC", answer).casefold()
    return sum(
        unicodedata.normalize("NFC", item).casefold() in normalized_answer for item in expected
    )


def recall_points(answer: str, expected: list[str]) -> float:
    matched = _matched_count(answer, expected)
    if matched == 0:
        return 0.0
    return 1.0 if matched == len(expected) else 0.5


def heuristic_quality(answer: str, expected: list[str]) -> float:
    return 5 * _matched_count(answer, expected) / len(expected) if expected else 0.0


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {conversation["user_id"] for conversation in conversations}
    initial_bytes = sum(agent.memory_file_size(user_id) for user_id in users)
    threads: list[str] = []
    recall_scores: list[float] = []
    quality_scores: list[float] = []
    for index, conversation in enumerate(conversations):
        user_id = conversation["user_id"]
        training_thread = f"train-{index}"
        threads.append(training_thread)
        for message in conversation["turns"]:
            agent.reply(user_id, training_thread, message)

        for question_index, item in enumerate(conversation["recall_questions"]):
            recall_thread = f"recall-{index}-{question_index}"
            threads.append(recall_thread)
            answer = agent.reply(user_id, recall_thread, item["question"])["response"]
            expected = item["expected_contains"]
            recall_scores.append(recall_points(answer, expected))
            quality_scores.append(heuristic_quality(answer, expected))

    return BenchmarkRow(
        agent_name=agent_name,
        agent_tokens_only=sum(agent.token_usage(thread) for thread in threads),
        prompt_tokens_processed=sum(agent.prompt_token_usage(thread) for thread in threads),
        recall_score=mean(recall_scores) if recall_scores else 0.0,
        response_quality=mean(quality_scores) if quality_scores else 0.0,
        memory_growth_bytes=sum(agent.memory_file_size(user_id) for user_id in users) - initial_bytes,
        compactions=sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    headers = (
        "Agent", "Agent tokens only", "Prompt tokens processed", "Cross-session recall",
        "Response quality", "Memory growth (bytes)", "Compactions",
    )
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        cells = (
            row.agent_name, str(row.agent_tokens_only), str(row.prompt_tokens_processed),
            f"{row.recall_score:.3f}", f"{row.response_quality:.3f}",
            str(row.memory_growth_bytes), str(row.compactions),
        )
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    config = load_config(Path(__file__).resolve().parents[2])
    suites = (
        ("Standard", "conversations.json"),
        ("Long-Context Stress", "advanced_long_context.json"),
    )
    for title, filename in suites:
        conversations = load_conversations(config.data_dir / filename)
        rows = []
        for name, agent_type in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
            with TemporaryDirectory(prefix="memory-lab-") as state:
                isolated_config = replace(config, state_dir=Path(state), live_mode=False)
                agent = agent_type(isolated_config, force_offline=True)
                rows.append(run_agent_benchmark(name, agent, conversations, isolated_config))
        print(f"## {title}")
        print(format_rows(rows))
        print()


if __name__ == "__main__":
    main()
