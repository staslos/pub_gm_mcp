"""Ruleset skeleton: only what the tools need. The rules themselves live in the skill."""

from __future__ import annotations

import re as _re

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .characters import CharacterField
from .library import Library, read_json, write_json_atomic
from .reply import Refusal
from .world import Table, _check_local_id


def ruleset_sources(ruleset: RulesetSkeleton) -> set[str]:
    """The source ids this ruleset was imported from, read off its refs."""
    return set(_re.findall(r"src:([a-z0-9][a-z0-9_-]*)#", ruleset.model_dump_json()))


class CheckTemplate(BaseModel):
    id: str
    name: str
    expression: str                       # e.g. "d20", "2d6", "d100"
    read: dict[str, Any] | None = None    # {compare, target?} | {bands} | {successes}
    modifiers_hint: str = ""              # what usually adds in, e.g. "stat modifier"
    ref: str | None = None

    _id = field_validator("id")(_check_local_id)


class Procedure(BaseModel):
    id: str
    name: str
    when: str = ""
    summary: str = ""
    time_unit: str | None = None
    blocks: list[str] = Field(default_factory=list)
    timers: list[dict[str, Any]] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)

    _id = field_validator("id")(_check_local_id)


class RuleCondition(BaseModel):
    name: str
    summary: str = ""
    ref: str | None = None


class Creature(BaseModel):
    id: str
    name: str
    stats: dict[str, Any] = Field(default_factory=dict)
    ref: str | None = None
    origin: str = "import"         # import | book (added in play) | adventure | ruling
    note: str = ""                 # who added it in play, and why

    _id = field_validator("id")(_check_local_id)


class RulesetSkeleton(BaseModel):
    id: str
    name: str
    edition: str = ""
    origin: Literal["personal_use", "original", "open_licence"]
    source: str | None = None
    licence: str | None = None
    terms: dict[str, str] = Field(default_factory=dict)
    dice: str = ""                        # prose: how results are read in this game
    check_templates: list[CheckTemplate] = Field(default_factory=list)
    character_fields: list[CharacterField] = Field(default_factory=list)
    creation_summary: str = ""            # how characters are made, with refs
    time_units: list[str] = Field(default_factory=list)
    procedures: list[Procedure] = Field(default_factory=list)
    conditions: list[RuleCondition] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    bestiary: list[Creature] = Field(default_factory=list)
    house_rulings: list[str] = Field(default_factory=list)
    skill_name: str | None = None
    skill_version: int = 0
    refs: list[str] = Field(default_factory=list)

    _id = field_validator("id")(_check_local_id)

    @model_validator(mode="after")
    def _unique(self) -> RulesetSkeleton:
        seen: set[str] = set()
        for group in (self.check_templates, self.procedures, self.tables, self.bestiary):
            for item in group:
                if item.id in seen:
                    raise ValueError(f"id '{item.id}' used twice")
                seen.add(item.id)
        names = [f.name for f in self.character_fields]
        if len(names) != len(set(names)):
            raise ValueError("character field names must be unique")
        for f in self.character_fields:
            if f.max_field and f.max_field not in names:
                raise ValueError(f"field '{f.name}' takes its max from unknown '{f.max_field}'")
        return self


class Rulesets:
    def __init__(self, library: Library):
        self.library = library

    def path(self, ruleset_id: str):
        return self.library.dir("rulesets", ruleset_id) / "skeleton.json"

    def save(self, data: dict[str, Any], keep_skill: bool = True) -> RulesetSkeleton:
        try:
            ruleset = RulesetSkeleton.model_validate(data)
        except Exception as exc:
            raise Refusal(f"The ruleset skeleton has problems: {exc}",
                          "Fix the listed fields and save again.") from exc
        self.library.dir("rulesets", ruleset.id)
        if keep_skill and self.path(ruleset.id).exists():
            old = read_json(self.path(ruleset.id))
            ruleset.skill_name = ruleset.skill_name or old.get("skill_name")
            ruleset.skill_version = max(ruleset.skill_version, old.get("skill_version", 0))
            ruleset.house_rulings = ruleset.house_rulings or old.get("house_rulings", [])
        write_json_atomic(self.path(ruleset.id), ruleset.model_dump(mode="json"))
        return ruleset

    def load(self, ruleset_id: str) -> RulesetSkeleton:
        path = self.path(ruleset_id)
        if not path.exists():
            raise Refusal(f"No ruleset '{ruleset_id}' in the library.",
                          "Import one first (see get_import_guidelines).")
        return RulesetSkeleton.model_validate(read_json(path))

    def write(self, ruleset: RulesetSkeleton) -> None:
        write_json_atomic(self.path(ruleset.id), ruleset.model_dump(mode="json"))
