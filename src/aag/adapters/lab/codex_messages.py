"""Reconcile the pinned SDK's message stream in memory for one turn only."""

from dataclasses import dataclass, field

_LIMIT = 1_000_000


@dataclass
class _Message:
    phase: str | None = None
    initial: str = ""
    deltas: list[str] = field(default_factory=list)
    completed: str | None = None
    terminal: str | None = None
    ambiguous: bool = False

    def observe(self, method, item):
        if item.phase is not None:
            phase = item.phase.value
            if self.phase is not None and self.phase != phase:
                self.ambiguous = True
            self.phase = phase
        if method == "item/started":
            # An initial snapshot is not a completed answer.
            self.initial = item.text
        elif method == "item/completed":
            if self.completed is not None:
                self.ambiguous = True
            self.completed = item.text
        else:
            if self.terminal is not None:
                self.ambiguous = True
            self.terminal = item.text

    def answer(self):
        # Equal deltas are positions in a stream, not duplicate snapshots.
        versions = [self.completed, self.terminal]
        if self.deltas:
            versions.append("".join(self.deltas))
        texts = {text for text in versions if text is not None}
        if not texts:
            return "", "final_answer_missing"
        text = texts.pop()
        if texts or not text.startswith(self.initial):
            return "", "conflicting_message_content"
        if not text.strip():
            return "", "final_answer_missing"
        return text, "explicit_final" if self.phase else "single_unphased"


class Messages:
    def __init__(self):
        self._messages = {}
        self._other = set()

    def _message(self, key):
        if key not in self._messages:
            self._messages[key] = _Message()
        return self._messages[key]

    def delta(self, key, text):
        self._message(key).deltas.append(text)

    def observe(self, method, item):
        if item.type == "agentMessage":
            self._message(item.id).observe(method, item)
        else:
            self._other.add(item.id)

    @property
    def valid_identity(self):
        return self._other.isdisjoint(self._messages)

    def select(self):
        messages = self._messages.values()
        candidates = [m for m in messages if m.phase not in {"commentary", "partial_answer"}]
        if len(messages) > _LIMIT or len(candidates) > 1 or any(m.ambiguous for m in messages):
            answer, strategy = "", "final_answer_ambiguous"
        elif not candidates:
            answer, strategy = "", "final_answer_missing"
        else:
            answer, strategy = candidates[0].answer()
        return answer, dict(
            strategy=strategy,
            text_items=min(len(messages), _LIMIT),
            intermediate_items=min(len(messages) - len(candidates), _LIMIT),
            final_items=min(sum(m.phase == "final_answer" for m in candidates), _LIMIT),
        )
