"""Briefing tokens and the briefing that orients a fresh conversation."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .library import read_json, write_json_atomic

from .reply import Refusal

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
    trimmed: int = 0  # older items left out by a cap


def newest(items: list[str], cap: int) -> tuple[list[str], int]:
    """The last `cap` items, and how many older ones were left out."""
    return (items[-cap:] if cap else []), max(0, len(items) - cap)


def render_sections(sections: list[Section]) -> str:
    out = []
    for section in sections:
        out.append(f"## {section.title}")
        out.extend(f"- {line}" for line in section.lines)
        if section.trimmed:
            out.append(f"- ({section.trimmed} older not shown; use history or the lookup "
                       "tools)")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def compose(header: str, sections: list[Section]) -> str:
    """Render the briefing. There is no overall budget: the present is always shown whole,
    and only what grows with the campaign (events, canon, threads, rulings) is capped where
    it is gathered."""
    return header + "\n\n" + render_sections(sections)
