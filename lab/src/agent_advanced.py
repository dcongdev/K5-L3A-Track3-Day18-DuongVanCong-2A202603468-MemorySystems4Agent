from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_baseline import offline_response, user_thread_key
from config import LabConfig, load_config
from memory_store import (
    PROFILE_FIELDS,
    CompactMemoryManager,
    UserProfileStore,
    estimate_tokens,
    extract_profile_updates,
)


@dataclass
class AgentContext:
    user_id: str
    memory_path: str


def _read_facts(text: str) -> dict[str, str]:
    facts = {}
    for line in text.splitlines():
        field, _, value = line.removeprefix("- ").partition(": ")
        if field in PROFILE_FIELDS and value:
            facts[field] = value
    return facts


class AdvancedAgent:
    """An offline agent with persistent profiles and compact thread history."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.profile_store = UserProfileStore(self.config.state_dir / "profiles")
        self.compact_memory = CompactMemoryManager(
            threshold_tokens=self.config.compact_threshold_tokens,
            keep_messages=self.config.compact_keep_messages,
        )
        self.thread_tokens: dict[str, int] = {}
        self.thread_prompt_tokens: dict[str, int] = {}
        self._sessions_by_thread: dict[str, set[str]] = {}
        self.langchain_agent = None

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        return self._reply_offline(user_id, thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        return self.thread_tokens.get(thread_id, 0)

    def prompt_token_usage(self, thread_id: str) -> int:
        return self.thread_prompt_tokens.get(thread_id, 0)

    def memory_file_size(self, user_id: str) -> int:
        return self.profile_store.file_size(user_id)

    def compaction_count(self, thread_id: str) -> int:
        return sum(
            self.compact_memory.compaction_count(key)
            for key in self._sessions_by_thread.get(thread_id, ())
        )

    def _reply_offline(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        session_id = user_thread_key(user_id, thread_id)
        profile = self.profile_store.read_text(user_id)
        updates = extract_profile_updates(message)
        stored = _read_facts(profile)
        if any(stored.get(field) != value for field, value in updates.items()):
            stored.update(updates)
            notes = [
                line for line in profile.splitlines()
                if line != "# User profile" and not _read_facts(line)
            ]
            lines = [f"- {key}: {value}" for key, value in stored.items()]
            self.profile_store.write_text(
                user_id, "\n".join(["# User profile", *notes, *lines]) + "\n"
            )

        message_tokens = estimate_tokens(message)
        prompt_tokens = self._estimate_prompt_context_tokens(user_id, thread_id) + message_tokens
        answer = self._offline_response(user_id, thread_id, message)
        self.compact_memory.append(session_id, "user", message)
        self.compact_memory.append(session_id, "assistant", answer)
        self._sessions_by_thread.setdefault(thread_id, set()).add(session_id)
        self.thread_tokens[thread_id] = self.token_usage(thread_id) + message_tokens + estimate_tokens(answer)
        self.thread_prompt_tokens[thread_id] = self.prompt_token_usage(thread_id) + prompt_tokens
        return {"response": answer, "prompt_tokens": prompt_tokens, "mode": "offline"}

    def _estimate_prompt_context_tokens(self, user_id: str, thread_id: str) -> int:
        context = self.compact_memory.context(user_thread_key(user_id, thread_id))
        return (
            estimate_tokens(self.profile_store.read_text(user_id))
            + estimate_tokens(context["summary"])
            + sum(estimate_tokens(entry["content"]) for entry in context["messages"])
        )

    def _offline_response(self, user_id: str, thread_id: str, message: str) -> str:
        context = self.compact_memory.context(user_thread_key(user_id, thread_id))
        facts = _read_facts(context["summary"])
        for entry in context["messages"]:
            if entry["role"] == "user":
                facts.update(extract_profile_updates(entry["content"]))
        facts.update(_read_facts(self.profile_store.read_text(user_id)))
        return offline_response(message, facts)

    def _maybe_build_langchain_agent(self):
        raise NotImplementedError("Live mode is optional")
