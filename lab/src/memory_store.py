from __future__ import annotations

import re

from dataclasses import dataclass, field
from pathlib import Path

from vi_text import normalize_text, split_sentences

# Schema gợi ý (CHO SẴN): các field mà câu hỏi recall trong `lab/raw-data/` cần tới.
# Không bắt buộc lưu đúng dạng key-value này (lưu câu khẳng định nguyên văn rồi truy xuất
# theo từ khoá cũng được); tách fact thành field có cấu trúc là hướng bonus "Entity extraction".
PROFILE_FIELDS = {
    "name": "Tên",
    "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại",
    "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật",
    "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích",
    "pet": "Thú cưng",
}


def estimate_tokens(text: str) -> int:
    """Approximate tokens by rounding up one token per four characters."""
    return (len(text.strip()) + 3) // 4


@dataclass
class UserProfileStore:
    """Store each user's profile in a separate UTF-8 Markdown file."""

    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        encoded_id = user_id.encode("utf-8")
        if not encoded_id or len(encoded_id) > 125:
            raise ValueError("User ID must be between 1 and 125 UTF-8 bytes")

        # Hex preserves case distinctions on case-insensitive filesystems.
        root = self.root_dir.resolve()
        path = root / f"user-{encoded_id.hex()}" / "User.md"
        if path.resolve() != path:
            raise ValueError("Profile path must resolve to its own directory")
        return self.root_dir / path.relative_to(root)

    def read_text(self, user_id: str) -> str:
        try:
            with self.path_for(user_id).open(encoding="utf-8", newline="") as profile:
                return profile.read()
        except FileNotFoundError:
            return ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        content = self.read_text(user_id)
        if not search_text or search_text not in content:
            return False
        self.write_text(user_id, content.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        try:
            return self.path_for(user_id).stat().st_size
        except FileNotFoundError:
            return 0


_SUBJECT = r"(?:mình|tôi|tớ|em)"
_FACT_PATTERNS = {
    "name": rf"(?:{_SUBJECT} tên(?: là)?|tên {_SUBJECT} là)",
    "location": (
        rf"(?:(?:{_SUBJECT} )?(?:hiện(?: tại)?|đang) (?:sống )?ở"
        rf"|{_SUBJECT} (?:vẫn )?(?:sống )?ở"
        rf"|(?:{_SUBJECT} )?(?:chuyển|dọn) (?:sang sống ở|đến|về))"
    ),
    "profession": rf"(?:(?:{_SUBJECT} )?(?:đang )?làm(?: nghề)?|nghề(?: nghiệp)? (?:hiện tại|của {_SUBJECT})(?: thì)? (?:vẫn )?là|(?:{_SUBJECT} )?(?:đã )?chuyển sang)",
    "response_style": rf"(?:{_SUBJECT} (?:vẫn )?muốn (?:bạn trả lời|câu trả lời|style trả lời)|hãy trả lời|{_SUBJECT} thích cách (?:giải thích|trả lời))",
    "interests": rf"(?:{_SUBJECT} (?:vẫn )?thích|{_SUBJECT} (?:đang )?quan tâm(?: nhiều)? đến)",
    "favorite_drink": rf"(?:đồ uống yêu thích(?: của {_SUBJECT})? là)",
    "favorite_food": rf"(?:món ăn yêu thích(?: của {_SUBJECT})? là)",
    "pet": rf"(?:{_SUBJECT} (?:đang )?nuôi)",
}
_FACT_PATTERNS = {
    field: re.compile(rf"^{pattern}\s+(?P<value>.+)$", re.IGNORECASE)
    for field, pattern in _FACT_PATTERNS.items()
}
_CLAUSE_START = re.compile(
    rf"(?:[,;:]\s*|\bvà\s+)(?=(?:giờ\b|nhưng\b|{_SUBJECT}\b|"
    r"hiện (?:tại )?ở\b|đang (?:làm|sống)\b|nghề(?: nghiệp)?\b|hãy trả lời\b))",
    re.IGNORECASE,
)
_LEADING_WORDS = re.compile(
    r"^(?:(?:nhưng|thực ra|giờ|bây giờ)\s+|thứ (?:nhất|hai|ba),\s*"
    r"|(?:bạn )?nhớ(?: giúp mình)? là\s+)+",
    re.IGNORECASE,
)
_VALUE_END = re.compile(
    r"\s+(?:chứ không\b|dù trước đó\b|chỉ là\b|để tiện\b)",
    re.IGNORECASE,
)
_UNSTABLE_VALUE = re.compile(
    r"\b(?:ở đâu|là gì|con gì|như thế nào|phải không|không nhỉ|đi họp|câu đùa)\b",
    re.IGNORECASE,
)
_RECALL_REQUEST = re.compile(r"^(?:hãy\s+)?(?:nhắc lại|tóm tắt)\b", re.IGNORECASE)


def extract_profile_updates(message: str) -> dict[str, str]:
    """Extract stable facts from first-person statements and corrections."""
    updates: dict[str, str] = {}
    for sentence in split_sentences(message):
        if sentence.endswith("?") or _RECALL_REQUEST.match(sentence):
            continue

        for clause in _CLAUSE_START.split(sentence):
            clause = _LEADING_WORDS.sub("", clause.strip())
            for field, pattern in _FACT_PATTERNS.items():
                match = pattern.match(clause)
                if not match:
                    continue

                value = match["value"].strip(" .!,;:")
                if _UNSTABLE_VALUE.search(value):
                    break
                value = _VALUE_END.split(value, maxsplit=1)[0].strip()
                if field == "profession":
                    value = re.split(r"\s+cho\s+", value, maxsplit=1)[0]
                    if re.match(r"^(?:việc|thế nào|gì)\b", value, re.IGNORECASE):
                        break
                if field == "location":
                    value = re.split(r"\s+(?:để|trong giai đoạn)\b", value, maxsplit=1)[0]
                    if re.match(r"^(?:đâu|đó|đây|quán|nhà)\b", value, re.IGNORECASE):
                        break
                if field == "response_style":
                    value = re.sub(r"\bbullet ngắn\b(?!\s+gọn\b)", "bullet ngắn gọn", value, flags=re.IGNORECASE)
                if value and len(value) <= 160:
                    updates[field] = value
                break
    return updates


def _merge_summary(
    summary: str, messages: list[dict[str, str]], max_items: int
) -> str:
    facts: dict[str, str] = {}
    excerpts: list[str] = []
    for line in summary.splitlines():
        field, _, value = line.partition(": ")
        if field in PROFILE_FIELDS:
            facts[field] = value
        elif line.startswith("- "):
            excerpts.append(line)

    for message in messages:
        content = normalize_text(message["content"])
        if not content:
            continue
        if message["role"] == "user":
            updates = extract_profile_updates(content)
            if updates:
                facts.update(updates)
                continue
        excerpt = content if len(content) <= 72 else content[:71].rstrip() + "…"
        line = f"- {excerpt}"
        if line not in excerpts:
            excerpts.append(line)

    recent_excerpts = excerpts[-max_items:] if max_items > 0 else []
    return "\n".join([*(f"{field}: {value}" for field, value in facts.items()), *recent_excerpts])


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Summarize older messages using stable facts and short excerpts."""
    return _merge_summary("", messages, max_items)


@dataclass
class CompactMemoryManager:
    """Keep recent messages and merge older history into a per-thread summary."""

    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def append(self, thread_id: str, role: str, content: str) -> None:
        thread = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = thread["messages"]
        messages.append({"role": role, "content": content})

        older_count = len(messages) - max(0, self.keep_messages)
        if older_count <= 0:
            return

        tokens = estimate_tokens(thread["summary"]) + sum(
            estimate_tokens(message["content"]) for message in messages
        )
        if tokens <= self.threshold_tokens:
            return

        thread["summary"] = _merge_summary(thread["summary"], messages[:older_count], 6)
        del messages[:older_count]
        thread["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        thread = self.state.get(thread_id)
        if thread is None:
            return {"messages": [], "summary": "", "compactions": 0}
        return {
            "messages": [message.copy() for message in thread["messages"]],
            "summary": thread["summary"],
            "compactions": thread["compactions"],
        }

    def compaction_count(self, thread_id: str) -> int:
        thread = self.state.get(thread_id)
        return thread["compactions"] if thread is not None else 0
