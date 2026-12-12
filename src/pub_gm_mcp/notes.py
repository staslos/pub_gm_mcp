"""Notes: understanding written by Claude, attached to a source, world, adventure or ruleset."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .library import Library, slugify
from .reply import Refusal

OWNER_KINDS = ("sources", "worlds", "adventures", "rulesets")


class Notes:
    def __init__(self, library: Library):
        self.library = library

    def _folder(self, owner_kind: str, owner_id: str) -> Path:
        if owner_kind not in OWNER_KINDS:
            raise Refusal(f"Notes can't belong to '{owner_kind}'.",
                          f"Use one of: {', '.join(OWNER_KINDS)}.")
        folder = self.library.dir(owner_kind, owner_id)
        if not folder.is_dir():
            raise Refusal(f"No {owner_kind[:-1]} '{owner_id}'.")
        sub = "pending_notes" if owner_kind == "rulesets" else "notes"
        return folder / sub

    def save(self, owner_kind: str, owner_id: str, topic: str, text: str,
             refs: list[str] | None = None, append: bool = False) -> tuple[str, Path]:
        if not (topic or "").strip() or not (text or "").strip():
            raise Refusal("A note needs a topic and text.")
        folder = self._folder(owner_kind, owner_id)
        folder.mkdir(parents=True, exist_ok=True)
        slug = slugify(topic)
        path = folder / f"{slug}.md"
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        ref_line = f"refs: {', '.join(refs)}\n" if refs else ""
        if append and path.exists():
            body = path.read_text(encoding="utf-8").rstrip() + f"\n\n({stamp}) {ref_line}{text}\n"
        else:
            body = f"# {topic.strip()}\n{ref_line}updated: {stamp}\n\n{text.strip()}\n"
        path.write_text(body, encoding="utf-8")
        return slug, path

    def topics(self, owner_kind: str, owner_id: str) -> list[str]:
        """Notes; for rulesets, the pending notes not yet folded into the skill."""
        folder = self._folder(owner_kind, owner_id)
        return sorted(p.stem for p in folder.glob("*.md")) if folder.is_dir() else []

    def skill_topics(self, ruleset_id: str) -> list[str]:
        skill = self.library.dir("rulesets", ruleset_id) / "skill"
        return sorted(p.stem for p in skill.glob("*.md") if p.name != "SKILL.md") \
            if skill.is_dir() else []

    def read(self, owner_kind: str, owner_id: str, topic: str) -> str:
        folder = self._folder(owner_kind, owner_id)
        path = folder / f"{slugify(topic)}.md"
        if owner_kind == "rulesets" and not path.exists():
            skill = folder.parent / "skill"
            slug = slugify(topic).replace("_", "-")
            for candidate in ((skill / "SKILL.md", skill / "primer.md") if slug == "primer"
                              else (skill / f"{slug}.md",)):
                if candidate.exists():
                    path = candidate
                    break
        if not path.exists():
            raise Refusal(f"No note '{topic}' here.",
                          "Call read_note without a topic to list the notes.")
        return path.read_text(encoding="utf-8")
