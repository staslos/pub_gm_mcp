"""The world: layered places, links, entities, factions, questlines and tables.

A world skeleton is imported once (from a setting book, the user's notes, or derived from an
adventure) and never rewritten in play. What a campaign creates or changes lives in the
campaign state; WorldView merges the two.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .library import Library, read_json, write_json_atomic
from .reply import Refusal

LOCAL_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}$")

PlaceKind = Literal["region", "settlement", "district", "poi", "site", "hex", "area"]
EntityKind = Literal["person", "creature", "faction", "item"]
LinkKind = str  # free text: road, river, pass, door, stairs, passage, street, sea lane…


def _check_local_id(value: str) -> str:
    if not LOCAL_ID.match(value or ""):
        raise ValueError(f"'{value}' is not a valid id (lowercase letters, digits, _ . -)")
    return value


class Anchor(BaseModel):
    """Where something is described in the source: a page ref and the heading it starts at."""
    ref: str                       # src:<source_id>#p13 or #p13-14
    heading: str | None = None     # e.g. "5. SHRINE"; the passage runs to the next heading
    end_heading: str | None = None # optional explicit end


class Clock(BaseModel):
    size: int = Field(ge=1, le=20)
    filled: int = Field(default=0, ge=0)
    label: str = ""


class Place(BaseModel):
    id: str
    name: str
    kind: PlaceKind
    parent: str | None = None
    at_a_glance: str = ""          # what hits the senses on arrival (player-facing)
    details: list[str] = Field(default_factory=list)   # revealed one at a time by search
    secrets: list[str] = Field(default_factory=list)   # GM-only
    summary: str = ""              # GM-only overview (culture, ruler, troubles…)
    hidden: bool = False           # must be found before it can be entered
    closed: bool = False           # published adventure content: nothing may be added inside
    tags: list[str] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)
    anchor: Anchor | None = None   # the book's text for this location
    inferred: bool = False

    _id = field_validator("id")(_check_local_id)


class Link(BaseModel):
    id: str
    a: str
    b: str
    kind: LinkKind = "path"
    label: str = ""                # how it appears from a: "north door", "road east"
    label_b: str = ""              # how it appears from b (defaults to label)
    hidden: bool = False
    locked: bool = False
    one_way: bool = False          # only from a to b
    length: str | None = None      # "2 miles", "1 day", "30 ft"
    refs: list[str] = Field(default_factory=list)

    _id = field_validator("id")(_check_local_id)


class Entity(BaseModel):
    id: str
    name: str
    kind: EntityKind
    home: str | None = None        # place id at any layer
    faction: str | None = None
    role: str = ""
    first_impression: str = ""     # what the party sees before they know the name
    telltale: str = ""             # a hint at their nature
    goal: str = ""
    seeds: list[str] = Field(default_factory=list)
    knowledge: list[str] = Field(default_factory=list)
    secrets: list[str] = Field(default_factory=list)
    disposition: str = "neutral"
    stats: dict[str, Any] = Field(default_factory=dict)
    hidden: bool = False
    # factions
    wants: str = ""
    means: str = ""
    obstacle: str = ""
    clock: Clock | None = None
    refs: list[str] = Field(default_factory=list)
    anchor: Anchor | None = None   # the book's text for this actor
    inferred: bool = False

    _id = field_validator("id")(_check_local_id)


class Questline(BaseModel):
    id: str
    title: str
    owner: str | None = None       # entity or faction behind it
    goal: str = ""
    obstacle: str = ""
    stages: list[str] = Field(default_factory=list)
    places: list[str] = Field(default_factory=list)
    people: list[str] = Field(default_factory=list)
    clock: Clock | None = None
    rewards: str = ""
    consequences: str = ""
    refs: list[str] = Field(default_factory=list)
    anchor: Anchor | None = None

    _id = field_validator("id")(_check_local_id)


class TableEntry(BaseModel):
    min: int
    max: int
    result: str


class Table(BaseModel):
    id: str
    name: str
    dice: str                      # e.g. "d6", "2d6", "d100"
    scope: str | None = None       # place id it belongs to (inherited by children)
    entries: list[TableEntry]
    refs: list[str] = Field(default_factory=list)

    _id = field_validator("id")(_check_local_id)


class Boundaries(BaseModel):
    not_in_world: list[str] = Field(default_factory=list)
    tone: str = ""
    technology_and_magic: str = ""


class WorldSkeleton(BaseModel):
    id: str
    name: str
    origin: Literal["personal_use", "original", "open_licence"]
    source: str | None = None
    licence: str | None = None
    pocket: bool = False           # derived from a single adventure
    truths: list[str] = Field(default_factory=list)
    common_knowledge: list[str] = Field(default_factory=list)
    boundaries: Boundaries = Field(default_factory=Boundaries)
    peoples: list[str] = Field(default_factory=list)
    calendar: str = ""
    start_place: str | None = None
    places: list[Place] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    questlines: list[Questline] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> WorldSkeleton:
        problems = consistency_problems(self.places, self.links, self.entities,
                                        self.questlines, self.tables)
        if self.start_place and self.start_place not in {p.id for p in self.places}:
            problems.append(f"start_place '{self.start_place}' is not a place")
        if problems:
            raise ValueError("; ".join(problems[:10]))
        return self


def consistency_problems(places: list[Place], links: list[Link], entities: list[Entity],
                         questlines: list[Questline], tables: list[Table]) -> list[str]:
    problems: list[str] = []
    ids: dict[str, str] = {}
    for kind, items in (("place", places), ("link", links), ("entity", entities),
                        ("questline", questlines), ("table", tables)):
        for item in items:
            if item.id in ids:
                problems.append(f"id '{item.id}' used twice ({ids[item.id]} and {kind})")
            ids[item.id] = kind
    place_ids = {p.id for p in places}
    for p in places:
        if p.parent and p.parent not in place_ids:
            problems.append(f"place '{p.id}' has unknown parent '{p.parent}'")
    for link in links:
        for end in (link.a, link.b):
            if end not in place_ids:
                problems.append(f"link '{link.id}' points to unknown place '{end}'")
    entity_ids = {e.id for e in entities}
    for e in entities:
        if e.home and e.home not in place_ids:
            problems.append(f"entity '{e.id}' has unknown home '{e.home}'")
        if e.faction and e.faction not in entity_ids:
            problems.append(f"entity '{e.id}' has unknown faction '{e.faction}'")
    for t in tables:
        if t.scope and t.scope not in place_ids:
            problems.append(f"table '{t.id}' has unknown scope '{t.scope}'")
    return problems


class Worlds:
    def __init__(self, library: Library):
        self.library = library
        self._cache: dict[str, tuple[float, WorldSkeleton]] = {}

    def path(self, world_id: str):
        return self.library.dir("worlds", world_id) / "skeleton.json"

    def save(self, data: dict[str, Any]) -> WorldSkeleton:
        try:
            world = WorldSkeleton.model_validate(data)
        except Exception as exc:  # pydantic ValidationError and our own ValueErrors
            raise Refusal(f"The world skeleton has problems: {exc}",
                          "Fix the listed ids and references and save again.") from exc
        self.library.dir("worlds", world.id)  # id check
        write_json_atomic(self.path(world.id), world.model_dump(mode="json"))
        self._cache.pop(world.id, None)
        return world

    def load(self, world_id: str) -> WorldSkeleton:
        path = self.path(world_id)
        if not path.exists():
            raise Refusal(f"No world '{world_id}' in the library.",
                          "Import a world first (see get_import_guidelines).")
        mtime = path.stat().st_mtime
        cached = self._cache.get(world_id)
        if cached and cached[0] == mtime:
            return cached[1]
        world = WorldSkeleton.model_validate(read_json(path))
        self._cache[world_id] = (mtime, world)
        return world


def upsert_items(world: WorldSkeleton, items: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Merge new or replacement items (matched by id) into a world, returning the new data."""
    data = world.model_dump(mode="json")
    for key in ("places", "links", "entities", "questlines", "tables"):
        incoming = items.get(key) or []
        if not incoming:
            continue
        by_id = {item["id"]: item for item in data[key]}
        for item in incoming:
            if not isinstance(item, dict) or "id" not in item:
                raise Refusal(f"Every item in {key} needs an id.")
            by_id[item["id"]] = item
        data[key] = list(by_id.values())
    return data
