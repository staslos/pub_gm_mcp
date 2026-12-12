"""WorldView: the world skeleton merged with what a campaign created and changed."""

from __future__ import annotations

import re

from .campaign import CampaignState
from .world import Entity, Link, Place, Questline, WorldSkeleton

PASSABLE = {"open", "closed", "broken"}


class WorldView:
    def __init__(self, world: WorldSkeleton, state: CampaignState,
                 bestiary: list | None = None):
        self.world = world
        self.state = state
        self.bestiary = bestiary
        self.places: dict[str, Place] = {p.id: p for p in world.places}
        self.places.update({k: Place.model_validate(c.data)
                            for k, c in state.created_places.items()})
        self.links: dict[str, Link] = {lk.id: lk for lk in world.links}
        self.links.update({k: Link.model_validate(c.data)
                           for k, c in state.created_links.items()})
        self.entities: dict[str, Entity] = {e.id: e for e in world.entities}
        self.entities.update({k: Entity.model_validate(c.data)
                              for k, c in state.created_entities.items()})
        self.questlines: dict[str, Questline] = {q.id: q for q in world.questlines}
        self.questlines.update({k: Questline.model_validate(c.data)
                                for k, c in state.created_questlines.items()})
        # corrections made in play are layered over the imported data, in order
        self.corrected: dict[str, list[str]] = {}
        tables = {"place": (self.places, Place), "link": (self.links, Link),
                  "entity": (self.entities, Entity), "questline": (self.questlines, Questline)}
        for c in state.corrections:
            if c.promoted:
                continue  # already part of the world file
            table, model = tables[c.kind]
            if c.target in table:
                table[c.target] = model.model_validate({**table[c.target].model_dump(),
                                                        **c.changes})
                self.corrected.setdefault(c.target, []).append(
                    f"{', '.join(c.changes)} ({c.reason})")
        # creatures that only name a stat block take its numbers from the ruleset's bestiary
        self.stats_from: dict[str, str] = {}
        self.missing_stats: dict[str, str] = {}
        for eid, entity in list(self.entities.items()):
            if entity.kind not in ("creature", "person"):
                continue
            key = entity.stats.get("stat_block") or entity.stats.get("bestiary")
            ref = entity.stats.get("ref")
            if not key and not (ref and "hp" not in entity.stats):
                continue
            creature = _match_creature(bestiary or [], key, ref)
            if creature is None:
                if "hp" not in entity.stats:
                    self.missing_stats[eid] = str(key or ref)
                continue
            merged = {**creature.stats, **entity.stats}   # the entity's own numbers win
            self.entities[eid] = entity.model_copy(update={"stats": merged})
            self.stats_from[eid] = f"{creature.name}" + (f" ({creature.ref})"
                                                        if creature.ref else "")

    def again(self, state: CampaignState) -> WorldView:
        """The same world and bestiary over a newer campaign state."""
        return WorldView(self.world, state, self.bestiary)

    # -- identity ------------------------------------------------------------
    def is_created(self, item_id: str) -> bool:
        s = self.state
        return any(item_id in d for d in (s.created_places, s.created_links,
                                          s.created_entities, s.created_questlines))

    def kind_of(self, item_id: str) -> str | None:
        for kind, table in (("place", self.places), ("link", self.links),
                            ("entity", self.entities), ("questline", self.questlines)):
            if item_id in table:
                return kind
        if item_id in self.state.threads:
            return "thread"
        if item_id in self.state.characters:
            return "character"
        return None

    # -- places --------------------------------------------------------------
    def chain(self, place_id: str) -> list[Place]:
        out, seen = [], set()
        current = self.places.get(place_id)
        while current and current.id not in seen:
            out.append(current)
            seen.add(current.id)
            current = self.places.get(current.parent) if current.parent else None
        return list(reversed(out))

    def is_closed(self, place_id: str) -> bool:
        return any(p.closed for p in self.chain(place_id))

    def visible_place(self, place: Place) -> bool:
        st = self.state.places.get(place.id)
        return not place.hidden or bool(st and st.found)

    def is_inside(self, place_id: str, ancestor_id: str) -> bool:
        return any(p.id == ancestor_id for p in self.chain(place_id)[:-1])

    def children(self, place_id: str) -> list[Place]:
        return [p for p in self.places.values() if p.parent == place_id]

    # -- links ---------------------------------------------------------------
    def link_status(self, link: Link) -> str:
        override = self.state.links.get(link.id)
        if override and override.state:
            return override.state
        return "locked" if link.locked else "open"

    def visible_link(self, link: Link) -> bool:
        return not link.hidden or (link.id in self.state.links and
                                   self.state.links[link.id].found)

    def links_from(self, place_id: str) -> list[tuple[Link, str]]:
        out = []
        for link in self.links.values():
            if link.a == place_id:
                out.append((link, link.b))
            elif link.b == place_id and not link.one_way:
                out.append((link, link.a))
        return out

    def ways_on(self, place_id: str, include_hidden: bool = False) -> list[dict]:
        """Every way out of a place: links, the parent, and child places."""
        ways = []
        for link, other in self.links_from(place_id):
            if include_hidden or self.visible_link(link):
                seen_from_b = link.b == place_id and link.a != place_id
                label = side_label(link, seen_from_b)
                ways.append({"to": other, "via": link.id, "label": label,
                             "status": self.link_status(link), "hidden": link.hidden,
                             "found": self.visible_link(link), "length": link.length})
        linked = {other for _, other in self.links_from(place_id)}
        linked |= {lk.a for lk in self.links.values() if lk.b == place_id}
        here = self.places.get(place_id)
        # parent and children are reachable directly unless explicit links join them
        # areas (a dungeon's rooms) are only entered and left through their links: walking
        # the corridors is the point, so there is no implicit way in or out of them
        # regions are not places to stand in, so nothing steps implicitly in or out of one
        if here and here.parent and here.parent in self.places and here.parent not in linked \
                and here.kind != "area" and self.places[here.parent].kind != "region":
            ways.append({"to": here.parent, "via": "out", "label": "back out",
                         "status": "open", "hidden": False, "found": True, "length": None})
        for child in self.children(place_id):
            if child.id in linked or child.kind == "area" or (here and here.kind == "region"):
                continue
            if include_hidden or self.visible_place(child):
                ways.append({"to": child.id, "via": "in", "label": child.name, "status": "open",
                             "hidden": child.hidden, "found": self.visible_place(child),
                             "length": None})
        return ways

    # -- entities ------------------------------------------------------------
    def location_of(self, entity_id: str) -> str | None:
        st = self.state.entities.get(entity_id)
        if st and st.location:
            return st.location
        e = self.entities.get(entity_id)
        return e.home if e else None

    def status_of(self, entity_id: str) -> str:
        st = self.state.entities.get(entity_id)
        return (st.status if st and st.status else "present")

    def visible_entity(self, entity: Entity) -> bool:
        return not entity.hidden or (entity.id in self.state.entities and
                                     self.state.entities[entity.id].found)

    GONE = ("absent", "fled", "hidden")

    def at(self, place_id: str, include_hidden: bool = False) -> list[Entity]:
        """Who and what is here. Without include_hidden: only what the party could see now."""
        return [e for e in self.entities.values()
                if self.location_of(e.id) == place_id
                and (include_hidden or (self.visible_entity(e)
                                        and self.status_of(e.id) not in self.GONE))]

    def carried(self) -> list[Entity]:
        return [e for e in self.entities.values()
                if e.kind == "item" and self.location_of(e.id) == "party"]

    def display_name(self, entity: Entity) -> str:
        st = self.state.entities.get(entity.id)
        if st and st.name_known:
            return entity.name
        if entity.kind == "item":
            return entity.first_impression or entity.name
        return entity.first_impression or f"an unknown {entity.kind}"

    @staticmethod
    def public_name(place: Place) -> str:
        """A place's name as players hear it: without the book's key numbers ("7. Pool")."""
        return re.sub(r"^\s*\d+[a-z]?[.):]\s*", "", place.name) or place.name

    def glance_label(self, place: Place, limit: int = 70) -> str:
        """How an unvisited place looks from outside: its first impression, shortened."""
        text = (place.at_a_glance or "").strip()
        first = text.split(". ")[0].rstrip(".")
        if not first:
            return f"a {place.kind}"
        return first if len(first) <= limit else first[:limit].rsplit(" ", 1)[0] + "…"

    def visited(self, place_id: str) -> bool:
        st = self.state.places.get(place_id)
        return bool(st and st.visited)

    # -- search --------------------------------------------------------------
    def find(self, text: str) -> list[tuple[str, str, str]]:
        """(kind, id, name) for everything whose name, title or id contains text."""
        needle = text.lower().strip()
        out = []
        for kind, table, attr in (("place", self.places, "name"),
                                  ("entity", self.entities, "name"),
                                  ("questline", self.questlines, "title")):
            for item in table.values():
                if needle in item.id.lower() or needle in getattr(item, attr).lower():
                    out.append((kind, item.id, getattr(item, attr)))
        for t in self.state.threads.values():
            if needle in t.id.lower() or needle in t.title.lower():
                out.append(("thread", t.id, t.title))
        for fact in self.state.canon:
            if needle in fact.fact.lower():
                out.append(("canon", fact.event_id, fact.fact))
        return out


def side_label(link: Link, from_b: bool) -> str:
    """How a way looks from this side. Imported labels like 'east (or west)' are split; a
    one-sided label seen from its far end is marked, never read backwards."""
    a_text, b_text = link.label, link.label_b
    m = re.match(r"^(.*?)\s*\(or ([^)]*)\)\s*$", a_text or "")
    if m and not b_text:
        a_text, b_text = m.group(1).strip(), m.group(2).strip()
    if not from_b:
        return a_text or link.kind
    if b_text:
        return b_text
    return f"the far end of the {link.kind}" + (f" ({a_text})" if a_text else "")


def _match_creature(bestiary: list, key: str | None, ref: str | None):
    """Find a bestiary creature by stat-block name (singular or plural) or by its page ref."""
    def norm(text: str) -> str:
        t = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
        return t[:-1] if t.endswith("s") and len(t) > 3 else t
    if key:
        wanted = norm(str(key))
        for c in bestiary:
            if norm(c.id.replace("_", " ")) == wanted or norm(c.name) == wanted:
                return c
            # "rat_giant" style ids: same words in another order
            if set(norm(c.id.replace("_", " ")).split()) == set(wanted.split()):
                return c
    if ref:
        for c in bestiary:
            if c.ref and c.ref == ref:
                return c
    return None
