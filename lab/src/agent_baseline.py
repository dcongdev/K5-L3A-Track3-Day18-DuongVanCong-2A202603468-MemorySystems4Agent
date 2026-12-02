from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from config import LabConfig, load_config
from memory_store import PROFILE_FIELDS, estimate_tokens, extract_profile_updates
from vi_text import normalize_text


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


_RECALL_FIELDS = {
    "name": r"\btên\b|là ai",
    "location": r"nơi (?:ở|.+?sống)|ở đâu|\b(?:sống|đang|còn) ở\b",
    "profession": r"\bnghề\b|làm công việc gì|công việc hiện tại",
    "response_style": r"\bstyle\b|kiểu trả lời|cách (?:trả lời|giải thích)|trả lời (?:mình thích|như thế nào)",
    "interests": r"mối quan tâm|quan tâm đến gì|sở thích",
    "favorite_drink": r"đồ uống|thức uống",
    "favorite_food": r"món ăn|món gì",
    "pet": r"thú cưng|\bnuôi\b",
}


def offline_response(message: str, facts: dict[str, str]) -> str:
    query = normalize_text(message).casefold()
    requested = [
        key for key, pattern in _RECALL_FIELDS.items() if re.search(pattern, query)
    ]
    if not requested and re.search(r"tóm tắt.+(?:về )?mình|nhắc lại.+về mình", query):
        requested = list(PROFILE_FIELDS)
    if ("?" in query or re.search(r"nhắc lại|tóm tắt", query)) and requested:
        parts = [f"{PROFILE_FIELDS[key]}: {facts[key]}" for key in requested if key in facts]
        if parts:
            return "; ".join(parts) + "."
        return "Mình chưa có thông tin này."
    return "Mình đã nhận được thông tin."


def user_thread_key(user_id: str, thread_id: str) -> str:
    return f"{len(user_id)}:{user_id}{thread_id}"


class BaselineAgent:
    """An offline agent with in-memory history for each user and thread."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self._sessions_by_thread: dict[str, set[str]] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        session_id = user_thread_key(user_id, thread_id)
        self._sessions_by_thread.setdefault(thread_id, set()).add(session_id)
        return self._reply_offline(session_id, message)

    def token_usage(self, thread_id: str) -> int:
        return sum(
            self.sessions[key].token_usage for key in self._sessions_by_thread.get(thread_id, ())
        )

    def prompt_token_usage(self, thread_id: str) -> int:
        return sum(
            self.sessions[key].prompt_tokens_processed
            for key in self._sessions_by_thread.get(thread_id, ())
        )

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        session = self.sessions.setdefault(thread_id, SessionState())
        session.messages.append({"role": "user", "content": message})
        facts: dict[str, str] = {}
        for entry in session.messages:
            if entry["role"] == "user":
                facts.update(extract_profile_updates(entry["content"]))

        prompt_tokens = sum(estimate_tokens(entry["content"]) for entry in session.messages)
        answer = offline_response(message, facts)
        session.messages.append({"role": "assistant", "content": answer})
        session.token_usage += estimate_tokens(message) + estimate_tokens(answer)
        session.prompt_tokens_processed += prompt_tokens
        return {"response": answer, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _maybe_build_langchain_agent(self):
        raise NotImplementedError("Live mode is optional")
