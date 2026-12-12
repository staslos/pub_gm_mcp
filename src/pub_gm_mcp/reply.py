"""The reply layout every play tool uses, and the refusal it uses when it says no."""

from __future__ import annotations

from dataclasses import dataclass, field


class Refusal(Exception):
    """Raised when a call would make the record wrong. Carries the reason and the fix."""

    def __init__(self, reason: str, fix: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix


@dataclass
class Reply:
    player_facing: list[str] = field(default_factory=list)
    gm_only: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    due: list[str] = field(default_factory=list)
    allowed: list[str] = field(default_factory=list)

    def render(self) -> str:
        return "\n".join(
            [
                _section("PLAYER-FACING", self.player_facing),
                _section("GM-ONLY", self.gm_only),
                _section("CHANGED", self.changed),
                _section("DUE", self.due),
                _section("ALLOWED NOW", [", ".join(self.allowed)] if self.allowed else []),
            ]
        )


def render_refusal(refusal: Refusal, due: list[str] | None = None,
                   allowed: list[str] | None = None) -> str:
    lines = [f"REFUSED: {refusal.reason}"]
    if refusal.fix:
        lines.append(f"FIX: {refusal.fix}")
    lines.append("Nothing was changed.")
    lines.append(_section("DUE", due or []))
    lines.append(_section("ALLOWED NOW", [", ".join(allowed)] if allowed else []))
    return "\n".join(lines)


def _section(title: str, lines: list[str]) -> str:
    if not lines:
        return f"{title}: none"
    body = "\n".join(f"  {line}" for line in lines)
    return f"{title}:\n{body}"
