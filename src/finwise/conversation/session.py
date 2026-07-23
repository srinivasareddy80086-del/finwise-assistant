"""
Phase 8 — session state: a simple in-memory list of turns.

Deliberately not persisted to disk/DB: scope.md commits to single-user, and
a session is a single conversational exchange (matches the FastAPI /chat
endpoint's "message + session id" shape planned for Phase 12). Persistence
across process restarts isn't a stated requirement anywhere in the plan --
if it becomes one, this is the module to extend, not redesign.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Turn:
    user_message: str
    resolved_question: str        # standalone form actually answered (== user_message if standalone)
    resolution_type: str          # 'standalone' | 'followup_resolved' | 'ambiguous'
    interpreted_summary: str | None   # from the query engine, None if this turn was a clarification request
    answer_text: str


@dataclass
class Session:
    turns: list[Turn] = field(default_factory=list)

    def add_turn(self, turn: Turn) -> None:
        self.turns.append(turn)

    def history_text(self, max_turns: int = 6) -> str:
        """Formatted for the resolver's prompt: recent turns, oldest first.
        Capped at max_turns so a very long conversation doesn't blow up the
        prompt -- recent context matters far more than turn 1 of a long chat."""
        recent = self.turns[-max_turns:]
        if not recent:
            return "(no prior turns -- this is the first message)"
        lines = []
        for i, t in enumerate(recent, start=1):
            lines.append(f"Turn {i} user: {t.user_message}")
            if t.resolution_type == "ambiguous":
                lines.append(f"Turn {i} bot: (asked for clarification: {t.answer_text})")
            else:
                lines.append(f"Turn {i} bot understood this as: {t.resolved_question}")
                lines.append(f"Turn {i} bot answered: {t.answer_text}")
        return "\n".join(lines)
