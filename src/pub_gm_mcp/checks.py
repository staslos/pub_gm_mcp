"""check_site: the checks an importer runs on a dungeon before anyone plays it."""

from __future__ import annotations

import re
from collections import defaultdict

from .sources import Sources
from .view import _match_creature
from .world import WorldSkeleton

MAX_PASSAGE = 4000


def check_site(world: WorldSkeleton, site_id: str, sources: Sources,
               bestiary: list | None = None) -> tuple[list[str], list[str], list[str]]:
    """Return (problems, warnings, ok) for one site: anchors, reachability, labels, actors."""
    places = {p.id: p for p in world.places}
    site = places[site_id]
    rooms = {p.id: p for p in world.places if p.parent == site_id and p.kind == "area"}
    problems: list[str] = []
    warnings: list[str] = []
    ok: list[str] = []
    if not rooms:
        return ([f"{site_id} has no rooms (kind 'area' with parent '{site_id}')."], [], [])

    # anchors: every keyed room's passage starts at its heading and stays a sensible length
    unanchored = []
    for rid, room in sorted(rooms.items()):
        if room.anchor is None:
            if not room.inferred:
                unanchored.append(rid)
            continue
        try:
            text, found = sources.passage(room.anchor.ref, room.anchor.heading,
                                          room.anchor.end_heading)
        except Exception as exc:  # unreadable ref
            problems.append(f"{rid}: anchor {room.anchor.ref} can't be read ({exc}).")
            continue
        if not found:
            problems.append(f"{rid}: heading \"{room.anchor.heading}\" not found on "
                            f"{room.anchor.ref}.")
        elif len(text) > MAX_PASSAGE:
            warnings.append(f"{rid}: passage is {len(text)} characters; it may run into the "
                            "next room (add end_heading).")
        elif len(text) < 40:
            warnings.append(f"{rid}: passage is only {len(text)} characters.")
    if unanchored:
        warnings.append("keyed rooms without an anchor: " + ", ".join(unanchored))
    else:
        ok.append(f"anchors: {len(rooms)} rooms, every passage found")

    # links: entrances, reachability, labels
    inside = set(rooms) | {site_id}
    adj: dict[str, list] = defaultdict(list)
    entrances = []
    labels_missing, labels_leaky = [], []
    names = {re.sub(r"^\s*\d+[a-z]?[.)]\s*", "", p.name).lower() for p in rooms.values()}
    for link in world.links:
        a_in, b_in = link.a in rooms, link.b in rooms
        if not (a_in or b_in):
            continue
        adj[link.a].append((link.b, link))
        if not link.one_way:
            adj[link.b].append((link.a, link))
        if a_in != b_in:
            entrances.append(link)
        if not link.label or (not link.label_b and not re.search(r"\(or ", link.label)):
            labels_missing.append(link.id)
        for text in (link.label, link.label_b):
            low = (text or "").lower()
            if re.search(r"\barea\s*\d+|\b#\d+", low) or any(n and len(n) > 4 and n in low
                                                              for n in names):
                labels_leaky.append(link.id)
                break
    if not entrances:
        problems.append("no link leads into the rooms from outside (link the site or its hex "
                        "to the entrance room).")
    starts = [link.a if link.b in rooms else link.b for link in entrances]

    def reach(allow_closed: bool) -> set[str]:
        seen = set(starts)
        todo = list(starts)
        while todo:
            cur = todo.pop()
            for nxt, link in adj[cur]:
                if nxt in seen or (not allow_closed and (link.hidden or link.locked)):
                    continue
                seen.add(nxt)
                todo.append(nxt)
        return seen

    open_ = reach(False) & set(rooms)
    every = reach(True) & set(rooms)
    if set(rooms) - every:
        problems.append("rooms that can't be reached at all: "
                        + ", ".join(sorted(set(rooms) - every)))
    if every - open_:
        warnings.append("rooms only behind hidden or locked ways (check the book agrees): "
                        + ", ".join(sorted(every - open_)))
    if entrances and not (set(rooms) - every):
        ok.append(f"reachability: all {len(rooms)} rooms reachable from "
                  f"{len(entrances)} entrance(s)")
    if labels_missing:
        warnings.append("links without a label from both sides: " + ", ".join(labels_missing))
    if labels_leaky:
        warnings.append("link labels that may name a room or its number (players see them): "
                        + ", ".join(sorted(set(labels_leaky))))

    # actors and loot
    actors = [e for e in world.entities if e.home in inside and e.kind in ("creature", "person")]
    statless = []
    for e in actors:
        if "hp" in e.stats:
            continue
        key = e.stats.get("stat_block") or e.stats.get("bestiary")
        if _match_creature(bestiary or [], key, e.stats.get("ref")) is None:
            statless.append(f"{e.id} ({key or 'no stat_block'})")
    if statless:
        warnings.append("creatures with no numbers (not in the bestiary either): "
                        + ", ".join(statless))
    elif actors:
        ok.append(f"actors: {len(actors)}, all with numbers")
    items = [e for e in world.entities if e.home in inside and e.kind == "item"]
    coins = [e.id for e in items if re.search(r"\bcoins?\b|\b\d*d?\d+\s*(gp|sp|cp)\b",
                                               f"{e.name} {e.first_impression}", re.I)]
    if coins:
        warnings.append("items that look like coins (coins stay in the book as money): "
                        + ", ".join(coins))
    ok.append(f"items: {len(items)}")
    if not site.summary:
        warnings.append("the site has no summary (danger level, what completing it means).")
    if not any(site_id in q.places for q in world.questlines):
        warnings.append("no questline lists this site in its places (its goal).")
    return problems, warnings, ok
