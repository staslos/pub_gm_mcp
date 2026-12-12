"""Briefing tokens and the budgeted briefing that orients a fresh conversation."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .library import read_json, write_json_atomic

from .reply import Refusal

DEFAULT_BUDGET_TOKENS = 4000


class BriefingTokens:
    """One live briefing per campaign. A new open_table makes older ones stale.

    With a folder function the current token is kept on disk next to the campaign, so
    separate processes (the MCP server, the shell runner) agree on which one is live.
    """

    def __init__(self, folder: Callable[[str], Path] | None = None) -> None:
        self._live: dict[str, str] = {}
        self._folder = folder

    def _path(self, campaign_id: str) -> Path | None:
        return self._folder(campaign_id) / "briefing.json" if self._folder else None

    def issue(self, campaign_id: str) -> str:
        token = f"br_{secrets.token_hex(6)}"
        self._live[campaign_id] = token
        path = self._path(campaign_id)
        if path is not None:
            write_json_atomic(path, {"briefing_id": token})
        return token

    def current(self, campaign_id: str) -> str | None:
        path = self._path(campaign_id)
        if path is not None:
            return read_json(path).get("briefing_id") if path.exists() else None
        return self._live.get(campaign_id)

    def check(self, campaign_id: str, token: str | None) -> None:
        live = self.current(campaign_id)
        if not token or live is None:
            raise Refusal("No briefing for this campaign in this conversation.",
                          f"Call open_table(campaign_id='{campaign_id}') first and pass its "
                          "briefing_id.")
        if token != live:
            raise Refusal("This briefing is stale: the campaign was opened again since.",
                          f"Call open_table(campaign_id='{campaign_id}') to get the current "
                          "state and a new briefing_id.")


@dataclass
class Section:
    title: str
    lines: list[str] = field(default_factory=list)
    keep: int = 1  # lines that are never trimmed
    trimmed: int = 0


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


def render_sections(sections: list[Section]) -> str:
    out = []
    for section in sections:
        out.append(f"## {section.title}")
        out.extend(f"- {line}" for line in section.lines)
        if section.trimmed:
            out.append(f"- ({section.trimmed} more not shown; use history or the lookup tools)")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def compose(header: str, sections: list[Section],
            budget_tokens: int = DEFAULT_BUDGET_TOKENS) -> str:
    """Render the briefing, trimming lines from the ends of the longest sections first."""
    while estimate_tokens(header + render_sections(sections)) > budget_tokens:
        candidates = [s for s in sections if len(s.lines) > s.keep]
        if not candidates:
            break
        longest = max(candidates, key=lambda s: len(s.lines) - s.keep)
        longest.lines.pop()
        longest.trimmed += 1
    return header + "\n\n" + render_sections(sections)
