"""Ruleset skills: the primer and topic files Claude reads during play, built into a zip."""

from __future__ import annotations

import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from .library import Library, read_json, slugify, write_json_atomic
from .reply import Refusal
from .ruleset import Rulesets

INSTALL_HELP = (
    "To install: in Claude Desktop, open Settings → Capabilities, make sure code execution is "
    "on, and upload the zip under Skills. In Claude Code, link the folder into "
    "~/.claude/skills/. The skill is for the user's own account only: keep it private and "
    "never share it with an organisation or anyone else."
)


def skill_name_for(ruleset_id: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", f"{ruleset_id}-rules".lower()).strip("-")[:64]


class Skills:
    def __init__(self, library: Library, rulesets: Rulesets):
        self.library = library
        self.rulesets = rulesets

    def _root(self, ruleset_id: str) -> Path:
        self.rulesets.load(ruleset_id)  # must exist
        return self.library.dir("rulesets", ruleset_id)

    def _index_path(self, ruleset_id: str) -> Path:
        return self._root(ruleset_id) / "skill_index.json"

    def _index(self, ruleset_id: str) -> dict:
        path = self._index_path(ruleset_id)
        return read_json(path) if path.exists() else {"description": "", "topics": {}}

    def save_primer(self, ruleset_id: str, description: str, text: str) -> Path:
        if not (description or "").strip() or not (text or "").strip():
            raise Refusal("The primer needs a description and text.")
        if "not this system" not in text.lower():
            raise Refusal("The primer has no 'Not this system' section.",
                          "Add one: rules commonly brought in from other games by mistake, "
                          "each stated as this game's actual rule with a ref.")
        index = self._index(ruleset_id)
        index["description"] = " ".join(description.split())[:1000]
        write_json_atomic(self._index_path(ruleset_id), index)
        folder = self._root(ruleset_id) / "skill"
        folder.mkdir(exist_ok=True)
        path = folder / "primer.md"
        path.write_text(text.strip() + "\n", encoding="utf-8")
        return path

    def save_topic(self, ruleset_id: str, topic: str, when_to_read: str, text: str) -> str:
        if not (topic or "").strip() or not (text or "").strip():
            raise Refusal("A topic needs a name and text.")
        slug = slugify(topic).replace("_", "-")
        if slug in ("primer", "skill"):
            raise Refusal("Use save_skill_primer for the primer.")
        index = self._index(ruleset_id)
        index["topics"][slug] = " ".join((when_to_read or f"when {topic} comes up").split())
        write_json_atomic(self._index_path(ruleset_id), index)
        folder = self._root(ruleset_id) / "skill"
        folder.mkdir(exist_ok=True)
        (folder / f"{slug}.md").write_text(f"# {topic.strip()}\n\n{text.strip()}\n",
                                           encoding="utf-8")
        return slug

    def status(self, ruleset_id: str) -> dict:
        ruleset = self.rulesets.load(ruleset_id)
        root = self._root(ruleset_id)
        index = self._index(ruleset_id)
        pending = sorted(p.stem for p in (root / "pending_notes").glob("*.md")) \
            if (root / "pending_notes").is_dir() else []
        return {"skill_name": ruleset.skill_name or skill_name_for(ruleset_id),
                "version": ruleset.skill_version,
                "zip": str(root / f"skill-{ruleset.skill_version}.zip")
                if ruleset.skill_version else None,
                "has_primer": (root / "skill" / "primer.md").exists(),
                "topics": index["topics"], "pending_notes": pending,
                "house_rulings": len(ruleset.house_rulings)}

    def build(self, ruleset_id: str) -> tuple[Path, int, list[str]]:
        ruleset = self.rulesets.load(ruleset_id)
        root = self._root(ruleset_id)
        folder = root / "skill"
        primer = folder / "primer.md"
        if not primer.exists():
            raise Refusal("There is no primer yet.", "save_skill_primer first.")
        index = self._index(ruleset_id)
        version = ruleset.skill_version + 1
        name = ruleset.skill_name or skill_name_for(ruleset_id)

        # fold pending notes into a topic file and archive them
        pending_dir = root / "pending_notes"
        folded = []
        if pending_dir.is_dir():
            notes = sorted(pending_dir.glob("*.md"))
            if notes:
                stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                existing = folder / "notes-from-play.md"
                body = existing.read_text(encoding="utf-8") if existing.exists() else \
                    "# Notes from play\n"
                body += f"\n\n## Folded in version {version} ({stamp})\n"
                archive = pending_dir / "folded" / f"v{version}"
                archive.mkdir(parents=True, exist_ok=True)
                for note in notes:
                    body += "\n" + note.read_text(encoding="utf-8").strip() + "\n"
                    folded.append(note.stem)
                    shutil.move(str(note), archive / note.name)
                existing.write_text(body, encoding="utf-8")
                index["topics"]["notes-from-play"] = "for rulings and clarifications found " \
                                                     "during play"
                write_json_atomic(self._index_path(ruleset_id), index)

        lines = ["---", f"name: {name}",
                 f"description: {index['description'] or ruleset.name + ' rules primer'}",
                 "---", "", primer.read_text(encoding="utf-8").strip(), ""]
        if index["topics"]:
            lines += ["## Topic files", "Read the file when it applies:"]
            lines += [f"- `{slug}.md`: {when}" for slug, when in sorted(index["topics"].items())]
            lines.append("")
        if ruleset.house_rulings:
            lines += ["## House rulings"] + [f"- {r}" for r in ruleset.house_rulings] + [""]
        added = [c for c in ruleset.bestiary if c.origin != "import"]
        if added:
            lines += ["## Creatures added in play"] + [
                f"- {c.name} ({c.origin}{', ' + c.ref if c.ref else ''}): "
                + ", ".join(f"{k} {v}" for k, v in c.stats.items())[:200] for c in added] + [""]
        lines += ["## Source", f"{ruleset.source or ruleset.name}. Personal copy: for the "
                  "owner's own play only; never share."]
        skill_md = "\n".join(lines) + "\n"

        zip_path = root / f"skill-{version}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{name}/SKILL.md", skill_md)
            for topic in sorted(folder.glob("*.md")):
                if topic.name not in ("primer.md", "SKILL.md"):
                    zf.write(topic, f"{name}/{topic.name}")
        (folder / "SKILL.md").write_text(skill_md, encoding="utf-8")
        ruleset.skill_name, ruleset.skill_version = name, version
        self.rulesets.write(ruleset)
        return zip_path, version, folded
