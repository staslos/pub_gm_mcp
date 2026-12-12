"""World play tools, mixed into GameMaster: moving, looking, people, creating, memory."""

from __future__ import annotations

import re
import secrets
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from .campaign import CampaignState
from .library import read_json, slugify
from .reply import Refusal, Reply
from .view import PASSABLE, WorldView
from .world import Entity, Link, Place, Questline

if TYPE_CHECKING:
    from .app import GameMaster

AUTHORS = ("gm", "player", "oracle", "table", "event")
ENTITY_STATUSES = ("present", "wounded", "dead", "fled", "captured", "charmed", "absent",
                   "destroyed", "hidden", "asleep", "unconscious", "bound", "paralyzed",
                   "stunned", "surrendered", "friendly", "hostile")
LINK_STATES = ("open", "closed", "locked", "broken", "blocked")
CHAPTER_SUGGEST_AFTER = 80


COINS = re.compile(r"\bcoins?\b|\b\d*d?\d+\s*(gp|sp|cp)\b|\bgold pieces\b|\bsilver pieces\b",
                   re.I)

STOPWORDS = {"the", "and", "for", "with", "from", "into", "onto", "under", "over", "near",
             "this", "that", "around", "look", "search", "check", "examine", "room", "area"}


def _words(text: str) -> set[str]:
    out = set()
    for w in "".join(c.lower() if c.isalnum() else " " for c in text).split():
        if len(w) > 2 and w not in STOPWORDS:
            out.add(w[:-1] if w.endswith("s") and len(w) > 3 else w)
    return out


def _as_list(value: Any) -> list[str]:
    """Accept one id or text where a list is expected."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [str(v) for v in value]


def _gear_label(view: WorldView, item: Entity) -> str:
    """A short gear-list name: the true name once known, else its look, trimmed."""
    est = view.state.entities.get(item.id)
    if (est and est.name_known) or not item.first_impression:
        return item.name
    text = item.first_impression.strip().rstrip(".")
    for sep in (" among ", " lying", " leaning", " propped", " resting", " hanging",
                " tucked", " half-", " buried", " on the ", " in the ", " under ", " behind ",
                " beside ", ",", ";"):
        text = text.split(sep)[0]
    text = text[0].upper() + text[1:] if text else item.name
    return text if len(text) <= 50 else text[:50].rsplit(" ", 1)[0] + "…"


def check_basis(basis: str | None, what: str) -> str:
    """A change that isn't a roll needs its source: the rule or fact behind it."""
    text = (basis or "").strip()
    cites = re.search(r"\bp\.?\s?\d+|src:\S+|\br_\d+|\brul(e|ing)\b", text, re.I)
    if not cites and (len(text) < 12 or len(text.split()) < 3):
        raise Refusal(f"Where does '{what}' come from?",
                      "Pass the roll_id of the server roll, or basis naming the rule or fact "
                      "(e.g. 'falling 1d6 per 10 ft rolled as r_000123', 'torch oil: 1 damage, "
                      "p.39').")
    return text


def new_local_id(name: str) -> str:
    return f"{slugify(name)[:40]}-c{secrets.token_hex(2)}"


class WorldTools:
    """Methods use self._play / self.worlds / self.campaigns from GameMaster."""

    # -- helpers -------------------------------------------------------------
    def _view(self: GameMaster, state: CampaignState) -> WorldView:
        if not state.settings.world_id:
            raise Refusal("This campaign has no world yet.",
                          "Import a world, then set_campaign_setting(key='world_id').")
        ruleset = self._ruleset(state)
        return WorldView(self.worlds.load(state.settings.world_id), state,
                         ruleset.bestiary if ruleset else None)

    def _here(self: GameMaster, view: WorldView) -> Place:
        pid = view.state.current_place
        if not pid or pid not in view.places:
            raise Refusal("The party isn't anywhere yet.",
                          "Call start_at(place_id) to put the party in the world.")
        return view.places[pid]

    def _entity(self: GameMaster, view: WorldView, entity_id: str) -> Entity:
        if entity_id not in view.entities:
            raise Refusal(f"No entity '{entity_id}' in this world or campaign.",
                          "Use lookup to find it, or create_entity if it truly is new.")
        return view.entities[entity_id]

    def _place(self: GameMaster, view: WorldView, place_id: str) -> Place:
        if place_id not in view.places:
            raise Refusal(f"No place '{place_id}' in this world or campaign.",
                          "Use lookup to find it, or create_place if it truly is new.")
        return view.places[place_id]

    def _record(self: GameMaster, campaign_id: str, event_type: str, data: dict[str, Any],
                reason: str | None = None, actor: str = "gm",
                roll_id: str | None = None) -> tuple[str, CampaignState]:
        event, state = self.campaigns.append(campaign_id, event_type, data, reason=reason,
                                             actor=actor, roll_id=roll_id)
        return event.id, state

    def _check_author(self: GameMaster, state: CampaignState, author: str) -> None:
        if author not in AUTHORS:
            raise Refusal(f"'{author}' is not an author.", f"Use one of: {', '.join(AUTHORS)}.")
        if author == "player" and state.settings.player_authorship == "none":
            raise Refusal("This campaign's player_authorship is 'none': the player doesn't "
                          "create facts.", "Record it as the GM's creation, or change the "
                          "setting with the player's agreement.")

    def _book_lines(self: GameMaster, item: Place | Entity | Questline,
                    label: str = "From the book") -> list[str]:
        """The source passage for an anchored location or actor, for the GM to run from."""
        anchor = getattr(item, "anchor", None)
        if anchor is None:
            return []
        try:
            text, found = self.sources.passage(anchor.ref, anchor.heading, anchor.end_heading)
        except Refusal as exc:
            return [f"{label}: the anchor {anchor.ref} can't be read ({exc.reason}); fix it "
                    "with correct_world."]
        head = f"{label} ({anchor.ref}" + (f', "{anchor.heading}"' if anchor.heading else "") \
            + "): run this location from the author's text; reveal only what is earned."
        lines = [head, text]
        if not found:
            lines.append(f"(the heading \"{anchor.heading}\" wasn't found on those pages: "
                         "the text above is the whole page; fix the anchor with "
                         "correct_world)")
        return lines

    def read_location(self: GameMaster, campaign_id: str, briefing_id: str,
                      target: str | None = None) -> str:
        """The book's passage for the current place (or a given place, actor or questline)."""
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            item_id = target or self._here(view).id
            kind = view.kind_of(item_id)
            table = {"place": view.places, "entity": view.entities,
                     "questline": view.questlines}.get(kind or "")
            if table is None:
                raise Refusal(f"'{item_id}' isn't a place, actor or questline.")
            item = table[item_id]
            lines = self._book_lines(item)
            if not lines:
                refs = getattr(item, "refs", [])
                raise Refusal(f"{item_id} has no anchor into the book.",
                              ("Its refs: " + ", ".join(refs) + " (read_source), then add an "
                               "anchor with correct_world.") if refs else
                              "Find it with search_source and add an anchor with correct_world.")
            if kind == "place":
                for e in view.at(item_id, include_hidden=True):
                    if e.anchor and e.anchor != item.anchor:
                        lines.append(f"also anchored here: {e.id} ({e.anchor.ref}) — "
                                     f"read_location(target='{e.id}')")
            return Reply(gm_only=lines)
        return self._play(campaign_id, briefing_id, body)

    def _boundaries_reminder(self: GameMaster, view: WorldView) -> list[str]:
        b = view.world.boundaries
        lines = []
        if b.not_in_world:
            lines.append("Not in this world: " + "; ".join(b.not_in_world))
        if view.state.settings.boundaries:
            lines.append("Campaign boundaries: " + "; ".join(view.state.settings.boundaries))
        return lines

    # -- describing a place ----------------------------------------------------
    def _describe(self: GameMaster, view: WorldView, place: Place) -> Reply:
        pst = view.state.places.get(place.id)
        reply = Reply()
        chain = " › ".join(view.public_name(p) for p in view.chain(place.id))
        reply.player_facing.append(f"{chain}")
        if place.at_a_glance:
            reply.player_facing.append(place.at_a_glance)
        for i in (pst.revealed_details if pst else []):
            reply.player_facing.append(f"(found earlier) {place.details[i]}")
        ways = [w for w in view.ways_on(place.id) if w["to"] in view.places]
        if ways:
            def way_text(w: dict) -> str:
                # name the destination only where the party has been, or it is plain to see
                target = view.places[w["to"]]
                known = view.visited(w["to"]) or w["via"] == "out"
                dest = view.public_name(target)
                if w["via"] in ("in", "out"):
                    label = dest if known else view.glance_label(target)
                else:
                    label = w["label"]
                text = label + (f" → {dest}" if known and label != dest else "")
                if w["status"] != "open":
                    text += f" [{w['status']}]"
                return text + (f" ({w['length']})" if w["length"] else "")
            reply.player_facing.append("Ways on (complete list): "
                                       + "; ".join(way_text(w) for w in ways))
        else:
            reply.player_facing.append("There is no visible way on from here.")
        present = [e for e in view.at(place.id) if e.kind != "item"]
        items = [e for e in view.at(place.id) if e.kind == "item"]
        reply.player_facing.append("Here (complete list): " + (
            "; ".join(f"{view.display_name(e)}"
                      + (f" ({view.status_of(e.id)})" if view.status_of(e.id) != "present"
                         else "") for e in present) or "nobody"))
        if items:
            reply.player_facing.append("Items in sight: " + "; ".join(
                view.display_name(e) for e in items))
        # GM-only
        gm = reply.gm_only
        gm.append(f"place: {place.id} ({place.kind})" + (" [created in play]"
                                                         if view.is_created(place.id) else ""))
        if place.summary:
            gm.append(f"summary: {place.summary}")
        if pst and pst.summary:
            gm.append(f"what happened here: {pst.summary}")
        if place.kind == "site" and not any(c.kind == "area" for c in view.children(place.id)):
            pages = ", ".join(place.refs) or "see search_source"
            gm.append("NOT IMPORTED YET: this site has no rooms in the data, so it can't be "
                      f"explored room by room. Its pages: {pages}. Tell the player it needs "
                      "preparing, then import it in a separate conversation "
                      "(get_import_guidelines kind 'world'); or, for a small site, run it from "
                      "read_source and record what matters with create_place/record_canon.")
        hidden_details = len(place.details) - len(pst.revealed_details if pst else [])
        gm.append(f"details not yet found: {hidden_details}")
        gm.append("ways (for move): " + "; ".join(
            f"{w['label']} → {w['to']} via {w['via']}" for w in ways) if ways else "no ways")
        for e in items:
            gm.append(f"item {e.id}: {e.name}")
        for secret in place.secrets:
            gm.append(f"secret: {secret}")
        for w in view.ways_on(place.id, include_hidden=True):
            if w["hidden"] and not w["found"]:
                gm.append(f"hidden way (not found): {w['label']} → {w['to']} (id {w['via']}"
                          f"{'' if w['via'] not in ('in', 'out') else ' place ' + w['to']})")
        for e in view.at(place.id, include_hidden=True):
            est = view.state.entities.get(e.id)
            bits = [f"{e.id} {e.name}"]
            if e.hidden and not view.visible_entity(e):
                bits.append("HIDDEN")
            if est and est.attitude:
                bits.append(f"attitude {est.attitude}")
            if est and est.intent:
                bits.append(f"intent: {est.intent}")
            if e.id in view.missing_stats:
                bits.append(f"NO STATS ('{view.missing_stats[e.id]}' not in the bestiary: "
                            "find its stat block, then add_bestiary_entry, before a fight)")
            gm.append("present: " + ", ".join(bits))
        if place.refs:
            gm.append("refs: " + ", ".join(place.refs))
        for fix in view.corrected.get(place.id, []):
            gm.append(f"corrected in play: {fix}")
        gm.append("If anything here contradicts the source or itself, check read_source and "
                  "fix it with correct_world, then carry on.")
        return reply

    # -- moving and looking ----------------------------------------------------
    def start_at(self: GameMaster, campaign_id: str, briefing_id: str, place_id: str,
                 reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            active = [c for c in state.characters.values() if c.status == "active"]
            if state.current_place and (active or not state.characters):
                raise Refusal("The party is already in the world.",
                              "Use move to go somewhere. start_at is for the start, or for a "
                              "new party once nobody in the old one is active.")
            place = self._place(view, place_id)
            first_visit = not view.visited(place.id)
            eid, state = self._record(campaign_id, "party_placed", {"place": place.id},
                                      reason=reason)
            reply = self._describe(view.again(state), place)
            if first_visit:
                reply.gm_only += self._book_lines(place)
            reply.changed.append(f"{eid}: the party starts at {place.name}")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def look(self: GameMaster, campaign_id: str, briefing_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            return self._describe(view, self._here(view))
        return self._play(campaign_id, briefing_id, body)

    def move(self: GameMaster, campaign_id: str, briefing_id: str, to: str,
             via: str | None = None, leaving_summary: str | None = None,
             time_amount: int | None = None, time_unit: str | None = None,
             override_reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            target = self._place(view, to)
            options = [w for w in view.ways_on(here.id, include_hidden=True) if w["to"] == to]
            if via:
                wanted = via.lower().strip()
                options = [w for w in options
                           if w["via"] == via or w["label"].lower().strip() == wanted]
            visible = [w for w in options if w["found"]]
            if (override_reason or "").strip():
                # the GM rules the move possible (climbing, a way the data missed)
                if time_amount is not None and (time_amount < 1 or not time_unit):
                    raise Refusal("To spend travel time give time_amount ≥ 1 and time_unit.")
                eid, state = self._record(campaign_id, "party_moved", {
                    "from": here.id, "to": target.id, "via": "override",
                    "leaving_summary": (leaving_summary or "").strip() or None},
                    reason=f"GM override: {override_reason.strip()}")
                reply = self._describe(view.again(state), target)
                if not view.visited(target.id):
                    reply.gm_only += self._book_lines(target)
                reply.changed.append(f"{eid}: moved {here.name} → {target.name} by GM "
                                     f"override ({override_reason.strip()})")
                reply.gm_only.append("If this way really exists, add it with create_link (or "
                                     "fix a wrong link with correct_world).")
                if time_amount:
                    spent = self._advance(campaign_id, self.campaigns.load(campaign_id),
                                          time_amount, time_unit, f"travel to {target.name}")
                    reply.changed += spent.changed
                    reply.gm_only += spent.gm_only
                return reply
            if not visible:
                known = ", ".join(f"{w['to']} (via {w['via']})" for w in view.ways_on(here.id))
                raise Refusal(f"There is no known way from {here.name} to {target.name}.",
                              f"Known ways on: {known or 'none'}. Hidden ways must be found "
                              "first (reveal_hidden). If the fiction allows it (climbing, "
                              "a way the data missed), pass override_reason; if a link is "
                              "wrong, fix it with correct_world.")
            passable = [w for w in visible if w["status"] in PASSABLE]
            if not passable:
                w = visible[0]
                raise Refusal(f"The way to {target.name} ({w['label']}) is {w['status']}.",
                              "Resolve it in play, then set_link_state(link_id="
                              f"'{w['via']}', state='open'|'broken') before moving.")
            going_deeper = view.is_inside(target.id, here.id)
            if time_amount is not None and (time_amount < 1 or not time_unit):
                raise Refusal("To spend travel time give time_amount ≥ 1 and time_unit.")
            if state.activity_since_arrival > 0 and not going_deeper and \
                    not (leaving_summary or "").strip():
                raise Refusal(f"A summary of what happened at {here.name} is owed before "
                              "leaving.", "Pass leaving_summary: a few lines on what the party "
                              "did and found here.")
            way = passable[0]
            eid, state = self._record(campaign_id, "party_moved", {
                "from": here.id, "to": target.id, "via": way["via"],
                "leaving_summary": (leaving_summary or "").strip() or None})
            reply = self._describe(view.again(state), target)
            if not view.visited(target.id):
                reply.gm_only += self._book_lines(target)
            elif target.anchor:
                reply.gm_only.append(f"Back at an anchored location: read_location for the "
                                     f"book's text ({target.anchor.ref}).")
            reply.changed.append(f"{eid}: moved {here.name} → {target.name} via {way['label']}")
            if time_amount:
                if not time_unit:
                    raise Refusal("time_amount needs time_unit.")
                spent = self._advance(campaign_id, self.campaigns.load(campaign_id),
                                      time_amount, time_unit, f"travel to {target.name}")
                reply.changed += spent.changed
                reply.gm_only += spent.gm_only
            elif way["length"]:
                reply.gm_only.append(f"This way is {way['length']}: spend the time "
                                     "(time_amount/time_unit on move, or advance_time).")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def search(self: GameMaster, campaign_id: str, briefing_id: str,
               focus: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            pst = state.places.get(here.id)
            done = set(pst.revealed_details if pst else [])
            remaining = [i for i in range(len(here.details)) if i not in done]
            total_left = len(remaining)
            if focus:
                wanted = _words(focus)
                scored = []
                for i in remaining:
                    head, _, rest = here.details[i].partition(":")
                    score = 2 * len(wanted & _words(head)) + len(wanted & _words(rest or head))
                    if score:
                        scored.append((score, i))
                hidden_hits = [e for e in view.at(here.id, include_hidden=True)
                               if not view.visible_entity(e)
                               and wanted & _words(f"{e.name} {e.first_impression}")]
                hint = [f"A hidden {e.kind} here may match: {e.id} ({e.name}). If the search "
                        "earns it, reveal_hidden." for e in hidden_hits]
                if not scored:
                    return Reply(player_facing=[f"Searching {focus} turns up nothing new."]
                                 if not hint else [],
                                 gm_only=hint + [f"{total_left} details remain here; they need "
                                                 "a different focus."])
                best = max(sc for sc, _ in scored)
                remaining = [i for sc, i in scored if sc == best]
            if not remaining:
                reply = Reply(player_facing=["Nothing more turns up from looking around here."])
                hidden = [w for w in view.ways_on(here.id, include_hidden=True)
                          if w["hidden"] and not w["found"]]
                hidden_e = [e for e in view.at(here.id, include_hidden=True)
                            if not view.visible_entity(e)]
                if hidden or hidden_e:
                    reply.gm_only.append("Hidden things remain here; finding them takes a "
                                         "specific action and usually a roll "
                                         "(then reveal_hidden).")
                return reply
            index = remaining[0]
            eid, _ = self._record(campaign_id, "detail_revealed",
                                  {"place": here.id, "index": index})
            return Reply(player_facing=[here.details[index]],
                         changed=[f"{eid}: detail {index + 1}/{len(here.details)} revealed"],
                         gm_only=[f"{total_left - 1} more details here"])
        return self._play(campaign_id, briefing_id, body)

    def reveal_hidden(self: GameMaster, campaign_id: str, briefing_id: str, target: str,
                      how: str, roll_id: str | None = None,
                      override_reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            kind = view.kind_of(target)
            # peeking through an open way counts as being able to perceive the next place
            near = {here.id} | {w["to"] for w in view.ways_on(here.id)
                                if w["found"] and w["status"] in PASSABLE}
            if (override_reason or "").strip() and kind in ("link", "place", "entity"):
                eid, _ = self._record(campaign_id, "hidden_found",
                                      {"target": target, "target_kind": kind},
                                      reason=f"{how} (GM override: {override_reason.strip()})",
                                      roll_id=roll_id)
                return Reply(changed=[f"{eid}: found hidden {kind} {target} by GM override"])
            if kind == "link":
                link = view.links[target]
                if here.id not in (link.a, link.b):
                    raise Refusal("That hidden way doesn't start here.")
                if not link.hidden or view.visible_link(link):
                    raise Refusal("That way isn't hidden or is already found.")
            elif kind == "place":
                place = view.places[target]
                if place.parent != here.id:
                    raise Refusal("That hidden place isn't inside the current place.")
                if not place.hidden or view.visible_place(place):
                    raise Refusal("That place isn't hidden or is already found.")
            elif kind == "entity":
                ent = view.entities[target]
                if view.location_of(target) not in near:
                    raise Refusal("That isn't here or in sight through an open way.",
                                  "If the fiction lets them perceive it anyway, pass "
                                  "override_reason.")
                if not ent.hidden or view.visible_entity(ent):
                    raise Refusal("That isn't hidden or is already found.")
            else:
                raise Refusal(f"'{target}' isn't a hidden link, place or entity.")
            eid, _ = self._record(campaign_id, "hidden_found",
                                  {"target": target, "target_kind": kind}, reason=how,
                                  roll_id=roll_id)
            return Reply(changed=[f"{eid}: found hidden {kind} {target}"],
                         gm_only=["Describe the discovery; look shows it from now on."])
        return self._play(campaign_id, briefing_id, body)

    def set_link_state(self: GameMaster, campaign_id: str, briefing_id: str, link_id: str,
                       state_name: str, reason: str, roll_id: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            if link_id not in view.links:
                raise Refusal(f"No link '{link_id}'.")
            if state_name not in LINK_STATES:
                raise Refusal(f"'{state_name}' isn't a link state.",
                              f"Use one of: {', '.join(LINK_STATES)}.")
            if not (reason or "").strip():
                raise Refusal("Say how it happened (reason).")
            before = view.link_status(view.links[link_id])
            eid, _ = self._record(campaign_id, "link_state",
                                  {"link": link_id, "state": state_name}, reason=reason,
                                  roll_id=roll_id)
            return Reply(changed=[f"{eid}: {link_id} {before} → {state_name}"])
        return self._play(campaign_id, briefing_id, body)

    # -- items -----------------------------------------------------------------
    def take_item(self: GameMaster, campaign_id: str, briefing_id: str, item_id: str,
                  by: str = "party", label: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            item = self._entity(view, item_id)
            if item.kind != "item":
                raise Refusal(f"{item.name} isn't an item.")
            if view.location_of(item_id) != here.id or not view.visible_entity(item):
                raise Refusal(f"{item.name} isn't here in plain sight.",
                              "It must be at the party's place and found.")
            if COINS.search(f"{item.name} {item.first_impression}") and \
                    not item.stats.get("not_coins"):
                raise Refusal(f"{view.display_name(item)} looks like coins, and coins are money, "
                              "not gear.", "Roll the amount if needed and add it with "
                              "update_character (e.g. gold or silver), then set the item's "
                              "status to 'taken' with set_entity.")
            if by != "party" and by not in state.characters:
                raise Refusal(f"'{by}' isn't the party or a character.",
                              "Use by='party' or a character id from party_status.")
            eid, _ = self._record(campaign_id, "item_moved", {"entity": item_id, "to": by})
            reply = Reply(player_facing=[f"Taken: {view.display_name(item)}."],
                          changed=[f"{eid}: {item.name} now with {by}"])
            if by in state.characters:
                reply.changed += self._sheet_item(campaign_id, by,
                                                  label or _gear_label(view, item), add=True)
            return reply
        return self._play(campaign_id, briefing_id, body)

    def drop_item(self: GameMaster, campaign_id: str, briefing_id: str, item_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            item = self._entity(view, item_id)
            if item.kind != "item" or view.location_of(item_id) in (None, here.id) or \
                    view.location_of(item_id) in view.places:
                raise Refusal(f"The party doesn't carry {item.name}.")
            holder = view.location_of(item_id)
            eid, _ = self._record(campaign_id, "item_moved", {"entity": item_id, "to": here.id})
            reply = Reply(player_facing=[f"Left here: {view.display_name(item)}."],
                          changed=[f"{eid}: {item.name} left at {here.name}"])
            if holder in state.characters:
                reply.changed += self._sheet_item(campaign_id, holder, _gear_label(view, item),
                                                  add=False)
            return reply
        return self._play(campaign_id, briefing_id, body)

    def _sheet_item(self: GameMaster, campaign_id: str, character_id: str, label: str,
                    add: bool) -> list[str]:
        """Keep a character's gear list in step with items they pick up or put down."""
        state = self.campaigns.load(campaign_id)
        ch = state.characters[character_id]
        gear_field = next((f.name for f in self._fields(state)
                           if f.type == "list" and f.name in ("gear", "equipment", "inventory")),
                          None)
        if gear_field is None:
            return []
        items = list(ch.fields.get(gear_field, []))
        if add:
            items.append(label)
        elif label in items:
            items.remove(label)
        else:
            return []
        fields = dict(ch.fields)
        fields[gear_field] = items
        eid, _ = self._record(campaign_id, "character_updated", {
            "character": character_id, "fields": fields,
            "conditions": [c.model_dump() for c in ch.conditions],
            "described": [f"{gear_field} {'+' if add else '-'}{label}"], "status": None})
        return [f"{eid}: {ch.name} {gear_field} {'+' if add else '-'}{label}"]

    # -- GM views --------------------------------------------------------------
    def area_gm_view(self: GameMaster, campaign_id: str, briefing_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            reply = self._describe(view, here)
            reply.gm_only.append("all details: " + " | ".join(
                f"{i + 1}. {d}" for i, d in enumerate(here.details)) if here.details else
                "no details")
            reply.gm_only += self._boundaries_reminder(view)
            reply.player_facing = ["(GM view only — nothing here is narrated)"]
            return reply
        return self._play(campaign_id, briefing_id, body)

    def npc_gm_view(self: GameMaster, campaign_id: str, briefing_id: str,
                    entity_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            est = state.entities.get(entity_id)
            gm = [f"{e.id}: {e.name} ({e.kind}){' [created in play]' if view.is_created(e.id) else ''}",
                  f"where: {view.location_of(e.id)}; status: {view.status_of(e.id)}"]
            for label, value in (("role", e.role), ("faction", e.faction), ("goal", e.goal),
                                 ("disposition", e.disposition),
                                 ("first impression", e.first_impression),
                                 ("telltale", e.telltale), ("wants", e.wants),
                                 ("means", e.means), ("obstacle", e.obstacle)):
                if value:
                    gm.append(f"{label}: {value}")
            if e.seeds:
                gm.append("seeds: " + "; ".join(e.seeds))
            for i, k in enumerate(e.knowledge):
                known = est and i in est.revealed
                gm.append(f"knows [{i}]{' (told the party)' if known else ''}: {k}")
            for s in e.secrets:
                gm.append(f"secret: {s}")
            if e.stats:
                gm.append(f"stats: {e.stats}")
            if e.id in view.stats_from:
                gm.append(f"stats filled from the bestiary: {view.stats_from[e.id]}")
            if e.id in view.missing_stats:
                gm.append(f"no numbers yet: its stat block '{view.missing_stats[e.id]}' isn't in "
                          "the ruleset's bestiary. Before the fight: search_source the rulebook "
                          "for it (it may have been missed at import, or filed under another "
                          "name), then add_bestiary_entry with what you find — or, for this "
                          "creature only, correct_world its stats.")
            if est and est.current:
                gm.append("tracked: " + ", ".join(f"{k} {v}" for k, v in est.current.items()))
            if est:
                if est.attitude:
                    gm.append(f"attitude: {est.attitude}")
                if est.intent:
                    gm.append(f"intent: {est.intent}")
                gm.append(f"name known to party: {est.name_known}")
                for m in est.memories:
                    gm.append(f"remembers: {m}")
            if e.refs:
                gm.append("refs: " + ", ".join(e.refs))
            if e.anchor:
                gm.append(f"in the book: {e.anchor.ref}"
                          + (f' "{e.anchor.heading}"' if e.anchor.heading else "")
                          + f" — read_location(target='{e.id}')")
            return Reply(gm_only=gm)
        return self._play(campaign_id, briefing_id, body)

    def lookup(self: GameMaster, campaign_id: str, briefing_id: str, name: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            hits = view.find(name)
            if not hits:
                return Reply(gm_only=[
                    f"Nothing called '{name}' in the world or this campaign.",
                    "Check search_source before creating anything. If it is new, create it "
                    "within the boundaries (roll where you would otherwise choose) and record "
                    "it with a create_ tool."] + self._boundaries_reminder(view))
            lines = []
            for kind, item_id, label in hits[:25]:
                origin = "created in play" if view.is_created(item_id) else (
                    "canon" if kind == "canon" else "world")
                lines.append(f"{kind} {item_id}: {label} ({origin})")
            return Reply(gm_only=lines)
        return self._play(campaign_id, briefing_id, body)

    # -- people ----------------------------------------------------------------
    def observe_npc(self: GameMaster, campaign_id: str, briefing_id: str,
                    entity_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            here = self._here(view)
            e = self._entity(view, entity_id)
            if view.location_of(entity_id) != here.id or not view.visible_entity(e):
                raise Refusal(f"{view.display_name(e)} isn't here to observe.")
            lines = [f"{view.display_name(e)}: {e.first_impression or e.name}"]
            if e.telltale:
                lines.append(e.telltale)
            return Reply(player_facing=lines)
        return self._play(campaign_id, briefing_id, body)

    def introduce_npc(self: GameMaster, campaign_id: str, briefing_id: str,
                      entity_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            eid, _ = self._record(campaign_id, "name_learned", {"entity": entity_id})
            return Reply(player_facing=[f"Their name: {e.name}."],
                         changed=[f"{eid}: the party knows {e.name}'s name"])
        return self._play(campaign_id, briefing_id, body)

    def ask(self: GameMaster, campaign_id: str, briefing_id: str, entity_id: str,
            topic: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            if view.status_of(entity_id) in ("dead", "destroyed"):
                raise Refusal(f"{e.name} is {view.status_of(entity_id)}.")
            words = {w for w in topic.lower().split() if len(w) > 2}
            matches = [(i, k) for i, k in enumerate(e.knowledge)
                       if words & set(k.lower().replace(",", " ").split())]
            gm = [f"[{i}] {k}" for i, k in matches] or ["Nothing they know matches that topic."]
            if view.is_created(entity_id) or not e.refs:
                gm.append("If they know more, it may be created within the boundaries and "
                          "recorded with record_canon.")
            else:
                gm.append(f"Published character: check the source first ({', '.join(e.refs)}); "
                          "if it is silent they know only what their role implies and reveal "
                          "nothing new about the world.")
            gm.append("When they tell the party something, call reveal_knowledge.")
            return Reply(gm_only=gm)
        return self._play(campaign_id, briefing_id, body)

    def reveal_knowledge(self: GameMaster, campaign_id: str, briefing_id: str,
                         entity_id: str, index: int) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            if not 0 <= index < len(e.knowledge):
                raise Refusal(f"{e.name} has no knowledge item [{index}].")
            eid, _ = self._record(campaign_id, "knowledge_revealed",
                                  {"entity": entity_id, "index": index})
            return Reply(changed=[f"{eid}: the party learned from {e.name}: "
                                  f"{e.knowledge[index]}"])
        return self._play(campaign_id, briefing_id, body)

    def set_entity(self: GameMaster, campaign_id: str, briefing_id: str, entity_id: str,
                   field: str, value: str, reason: str | None = None,
                   roll_id: str | None = None) -> str:
        """status, attitude, intent or location of an entity."""
        types = {"status": "entity_status", "attitude": "attitude", "intent": "intent",
                 "location": "entity_moved", "name": "entity_text",
                 "first_impression": "entity_text", "telltale": "entity_text"}

        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            if field not in types:
                raise Refusal(f"'{field}' can't be set here.",
                              "Use status, attitude, intent or location.")
            if field == "status" and value not in ENTITY_STATUSES:
                if not re.fullmatch(r"[a-z][a-z ,'-]{1,40}", str(value)):
                    raise Refusal(f"'{value}' isn't a usable status.",
                                  f"Common ones: {', '.join(ENTITY_STATUSES)}; or a short "
                                  "lowercase word.")
            est = state.entities.get(entity_id)
            hp = est.current.get("hp") if est else None
            if field == "status" and value in ("dead", "destroyed") and hp and \
                    not (reason or "").strip():
                raise Refusal(f"{e.name} still has {hp} hp tracked.",
                              "Bring hp to 0 with update_entity first, or give the reason "
                              "(e.g. 'killed outright by the trap, p.118').")
            if field == "location":
                self._place(view, value)
            if types.get(field) == "entity_text":
                if not view.is_created(entity_id):
                    raise Refusal(f"{e.name} comes from the published text; its {field} isn't "
                                  "rewritten.", "Only things created in play (including group "
                                  "members) can be renamed or redescribed.")
                eid, _ = self._record(campaign_id, "entity_text",
                                      {"entity": entity_id, "field": field, "value": value},
                                      reason=reason)
                return Reply(changed=[f"{eid}: {e.name} {field} → {value}"])
            key = "to" if field == "location" else field
            eid, _ = self._record(campaign_id, types[field], {"entity": entity_id, key: value},
                                  reason=reason, roll_id=roll_id)
            return Reply(changed=[f"{eid}: {e.name} {field} → {value}"])
        return self._play(campaign_id, briefing_id, body)

    def update_entity(self: GameMaster, campaign_id: str, briefing_id: str, entity_id: str,
                      field: str, op: str, value: int, reason: str,
                      roll_id: str | None = None, basis: str | None = None) -> str:
        """Track a number for a creature or NPC (hp, morale…), starting from its stats."""
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            est = state.entities.get(entity_id)
            base = e.stats.get(field)
            current = (est.current.get(field) if est else None)
            if current is None and op == "set":
                current = 0
            if current is None:
                if not isinstance(base, int) or isinstance(base, bool):
                    raise Refusal(f"{e.name} has no number '{field}' in its stats.",
                                  "Stats: " + (", ".join(f"{k}={v}" for k, v in e.stats.items())
                                               or "none") + ". Use op 'set' to start tracking.")
                current = base
            if op not in ("add", "sub", "set"):
                raise Refusal("op is add, sub or set.")
            amount = int(value)
            if amount < 0:
                raise Refusal("Amounts are positive; use add or sub for the direction.")
            if op in ("add", "sub") and not roll_id:
                check_basis(basis, f"{op} {amount} {field}")
            if roll_id:
                roll = self._check_roll(state, roll_id)
                if roll is not None and amount != roll.total:
                    raise Refusal(f"The change is {amount}, but roll {roll_id} was {roll.total}.",
                                  "Use the roll's total.")
            new = amount if op == "set" else (current + amount if op == "add"
                                              else max(0, current - amount))
            eid, _ = self._record(campaign_id, "entity_updated",
                                  {"entity": entity_id, "field": field, "value": new},
                                  reason=reason, roll_id=roll_id)
            reply = Reply(changed=[f"{eid}: {e.name} {field} {current} → {new}"])
            if new == 0 and op == "sub":
                reply.gm_only.append(f"{e.name} is at 0 {field}: apply the rules, then "
                                     "set_entity status (dead, fled…).")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def split_group(self: GameMaster, campaign_id: str, briefing_id: str, entity_id: str,
                    count: int, hp: list[int] | int, reason: str,
                    roll_ids: list[str] | None = None, member_name: str | None = None,
                    first_impression: str | None = None, all_members: bool = True) -> str:
        """Turn a group entry ('d6+1 goblins') into individual members with their own hp."""
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            group = self._entity(view, entity_id)
            if group.kind not in ("creature", "person"):
                raise Refusal("Only groups of creatures or people can be split.")
            if not 1 <= count <= 30:
                raise Refusal("count must be 1–30.")
            hp_list = [hp] * count if isinstance(hp, int) else list(hp)
            if len(hp_list) != count or any(int(h) < 0 for h in hp_list):
                raise Refusal(f"Give one hp value per member ({count}).")
            for r in roll_ids or []:
                if r not in state.rolls:
                    raise Refusal(f"No roll '{r}'.")
            changed = []
            for n in range(1, count + 1):
                member = group.model_copy(deep=True)
                member.id = new_local_id(f"{group.id}-{n}")
                member.name = f"{member_name or group.name} #{n}"
                member.first_impression = first_impression or \
                    f"one of the {(member_name or group.name).lower()}"
                member.telltale = ""
                member.stats = {k: v for k, v in group.stats.items()
                                if k not in ("count", "number")}
                member.stats["hp"] = int(hp_list[n - 1])
                member.hidden = False
                eid, _ = self._record(campaign_id, "entity_created", {
                    "entity": member.model_dump(mode="json"), "author": "group",
                    "cause": f"split from {group.id}", "roll_ids": roll_ids or []})
                st_loc = view.location_of(group.id)
                if st_loc and st_loc != member.home:
                    self._record(campaign_id, "entity_moved", {"entity": member.id, "to": st_loc})
                changed.append(f"{eid}: {member.id} '{member.name}' hp {hp_list[n - 1]}")
            known_total = group.stats.get("count")
            if isinstance(known_total, int) and count < known_total:
                return Reply(changed=changed, gm_only=[
                    f"{count} of {known_total} split out; the group still holds the other "
                    f"{known_total - count} (split them too when they act)."])
            if not isinstance(known_total, int) and not all_members:
                return Reply(changed=changed, gm_only=[
                    f"{count} split out. The group's count was '{known_total}': if these are "
                    "all of them, split again with all_members=true or set the group's "
                    "status to absent."])
            eid, _ = self._record(campaign_id, "entity_status",
                                  {"entity": group.id, "status": "absent"},
                                  reason=f"split into {count} members: {reason}")
            changed.append(f"{eid}: group {group.id} now tracked as its members")
            return Reply(changed=changed)
        return self._play(campaign_id, briefing_id, body)

    def npc_remembers(self: GameMaster, campaign_id: str, briefing_id: str, entity_id: str,
                      memory: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            e = self._entity(view, entity_id)
            if not (memory or "").strip():
                raise Refusal("A memory needs text.")
            eid, _ = self._record(campaign_id, "npc_memory", {"entity": entity_id,
                                                              "memory": memory.strip()})
            return Reply(changed=[f"{eid}: {e.name} will remember: {memory.strip()}"])
        return self._play(campaign_id, briefing_id, body)

    # -- creating within boundaries --------------------------------------------
    def create_place(self: GameMaster, campaign_id: str, briefing_id: str, name: str,
                     kind: str, parent: str | None, at_a_glance: str,
                     details: list[str] | None = None, secrets: list[str] | None = None,
                     summary: str = "", hidden: bool = False, author: str = "gm",
                     link_from: str | None = None, link_kind: str = "path",
                     link_label: str = "", link_length: str | None = None,
                     roll_ids: list[str] | None = None,
                     override_reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            self._check_author(state, author)
            if parent is not None:
                self._place(view, parent)
                if view.is_closed(parent) and not (override_reason or "").strip():
                    raise Refusal(f"{view.places[parent].name} is published adventure content; "
                                  "nothing may be added inside it.")
            try:
                place = Place(id=new_local_id(name), name=name, kind=kind, parent=parent,
                              at_a_glance=at_a_glance, details=details or [],
                              secrets=secrets or [], summary=summary, hidden=hidden)
            except ValidationError as exc:
                raise Refusal(f"That place isn't valid: {exc.errors()[0]['msg']}",
                              "kind is one of region, settlement, district, poi, site, hex, "
                              "area.") from exc
            if link_from is not None:
                self._place(view, link_from)
                if view.is_closed(link_from) and not (override_reason or "").strip():
                    raise Refusal("Can't add a way out of published adventure content.")
            eid, state = self._record(campaign_id, "place_created",
                                      {"place": place.model_dump(mode="json"), "author": author,
                                       "roll_ids": roll_ids or []})
            changed = [f"{eid}: created {kind} {place.id} '{name}' (by {author})"]
            if link_from is not None:
                link = Link(id=new_local_id(f"{link_from}-{name}"), a=link_from, b=place.id,
                            kind=link_kind, label=link_label or name, length=link_length)
                lid, _ = self._record(campaign_id, "link_created",
                                      {"link": link.model_dump(mode="json"), "author": author})
                changed.append(f"{lid}: linked {link_from} → {place.id} ({link.kind})")
            return Reply(changed=changed, gm_only=self._boundaries_reminder(view))
        return self._play(campaign_id, briefing_id, body)

    def create_link(self: GameMaster, campaign_id: str, briefing_id: str, a: str, b: str,
                    kind: str = "path", label: str = "", hidden: bool = False,
                    locked: bool = False, one_way: bool = False, length: str | None = None,
                    author: str = "gm", override_reason: str | None = None,
                    label_b: str = "") -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            self._check_author(state, author)
            for end in (a, b):
                self._place(view, end)
                if view.is_closed(end) and not view.is_created(end) and \
                        not (override_reason or "").strip():
                    raise Refusal(f"{view.places[end].name} is published adventure content; no "
                                  "new ways may be added to it.")
            link = Link(id=new_local_id(f"{a}-{b}"), a=a, b=b, kind=kind, label=label,
                        label_b=label_b, hidden=hidden, locked=locked, one_way=one_way,
                        length=length)
            eid, _ = self._record(campaign_id, "link_created",
                                  {"link": link.model_dump(mode="json"), "author": author})
            return Reply(changed=[f"{eid}: created link {link.id} {a} → {b} ({kind})"])
        return self._play(campaign_id, briefing_id, body)

    def create_entity(self: GameMaster, campaign_id: str, briefing_id: str, name: str,
                      kind: str, home: str | None = None, role: str = "",
                      first_impression: str = "", telltale: str = "", goal: str = "",
                      seeds: list[str] | None = None, knowledge: list[str] | None = None,
                      secrets: list[str] | None = None, faction: str | None = None,
                      stats: dict[str, Any] | None = None, hidden: bool = False,
                      author: str = "gm", roll_ids: list[str] | None = None,
                      cause: str | None = None, override_reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            self._check_author(state, author)
            if author == "event" and not (cause or "").strip():
                raise Refusal("author 'event' needs the cause: what happened in play that "
                              "made this exist.")
            if home is not None:
                self._place(view, home)
                allowed = (author == "table" and roll_ids) or author == "event" or \
                    bool((override_reason or "").strip())
                if view.is_closed(home) and not allowed:
                    raise Refusal("Published adventure content: no new people or things may be "
                                  "added inside it.", "Allowed there: random encounters rolled "
                                  "on a table (author='table' with roll_ids) and consequences "
                                  "of play (author='event' with cause, e.g. a raised corpse, a "
                                  "dropped item).")
            if faction is not None:
                self._entity(view, faction)
            try:
                entity = Entity(id=new_local_id(name), name=name, kind=kind, home=home, role=role,
                                first_impression=first_impression, telltale=telltale, goal=goal,
                                seeds=seeds or [], knowledge=knowledge or [],
                                secrets=secrets or [], faction=faction, stats=stats or {},
                                hidden=hidden)
            except ValidationError as exc:
                raise Refusal(f"That entity isn't valid: {exc.errors()[0]['msg']}",
                              "kind is one of person, creature, faction, item.") from exc
            eid, _ = self._record(campaign_id, "entity_created",
                                  {"entity": entity.model_dump(mode="json"), "author": author,
                                   "roll_ids": roll_ids or [], "cause": cause})
            return Reply(changed=[f"{eid}: created {kind} {entity.id} '{name}' (by {author})"],
                         gm_only=self._boundaries_reminder(view))
        return self._play(campaign_id, briefing_id, body)

    def create_questline(self: GameMaster, campaign_id: str, briefing_id: str, title: str,
                         goal: str, obstacle: str, stages: list[str],
                         owner: str | None = None, places: list[str] | None = None,
                         people: list[str] | None = None, rewards: str = "",
                         consequences: str = "", author: str = "gm") -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            self._check_author(state, author)
            if owner is not None:
                self._entity(view, owner)
            for p in places or []:
                self._place(view, p)
            for person in people or []:
                self._entity(view, person)
            quest = Questline(id=new_local_id(title), title=title, owner=owner, goal=goal,
                              obstacle=obstacle, stages=stages, places=places or [],
                              people=people or [], rewards=rewards, consequences=consequences)
            eid, _ = self._record(campaign_id, "questline_created",
                                  {"questline": quest.model_dump(mode="json"), "author": author})
            return Reply(changed=[f"{eid}: created questline {quest.id} '{title}'"])
        return self._play(campaign_id, briefing_id, body)

    def advance_questline(self: GameMaster, campaign_id: str, briefing_id: str,
                          questline_id: str, note: str, by: str, stage_done: bool = False,
                          known_to_party: bool = False, stage: int | None = None) -> str:
        """stage: the 1-based number of the stage finished (see questline_gm_view)."""
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            if questline_id not in view.questlines:
                raise Refusal(f"No questline '{questline_id}'.", "Use lookup to find it.")
            q = view.questlines[questline_id]
            progress = state.quests.get(questline_id)
            done = set(progress.done if progress else [])
            index = None
            if stage is not None:
                if not 1 <= stage <= len(q.stages):
                    raise Refusal(f"{q.title} has stages 1–{len(q.stages)}.",
                                  "See questline_gm_view.")
                index = stage - 1
                if index in done:
                    raise Refusal(f"Stage {stage} is already done.")
            elif stage_done:
                index = next((i for i in range(len(q.stages)) if i not in done), None)
                if index is None:
                    raise Refusal("Every stage of this questline is already done.")
            eid, _ = self._record(campaign_id, "questline_advanced", {
                "questline": questline_id, "note": note, "by": by,
                "stage": index, "known_to_party": known_to_party})
            reply = Reply(changed=[f"{eid}: {q.title} — {note}"
                                   + (f"; stage {index + 1} done: {q.stages[index]}"
                                      if index is not None and q.stages else "")])
            if index is not None and len(done | {index}) == len(q.stages):
                reply.changed.append(f"{q.title} is COMPLETE. Consequences: "
                                     f"{q.consequences or 'see the questline'}")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def questline_gm_view(self: GameMaster, campaign_id: str, briefing_id: str,
                          questline_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            if questline_id not in view.questlines:
                raise Refusal(f"No questline '{questline_id}'.", "Use lookup to find it.")
            q = view.questlines[questline_id]
            progress = state.quests.get(questline_id)
            done = set(progress.done if progress else [])
            gm = [f"{q.id}: {q.title}" + (" (COMPLETE)" if q.stages and
                                          len(done) == len(q.stages) else "")]
            for label, value in (("owner", q.owner), ("goal", q.goal),
                                 ("obstacle", q.obstacle), ("rewards", q.rewards),
                                 ("consequences", q.consequences)):
                if value:
                    gm.append(f"{label}: {value}")
            for i, st in enumerate(q.stages):
                gm.append(f"stage {i + 1} [{'x' if i in done else ' '}]: {st}")
            if q.places:
                gm.append("places: " + ", ".join(q.places))
            if q.people:
                gm.append("people: " + ", ".join(q.people))
            if progress:
                gm.append(f"known to the party: {progress.known_to_party}")
                gm += [f"log: {entry}" for entry in progress.log[-10:]]
            if q.refs:
                gm.append("refs: " + ", ".join(q.refs))
            return Reply(gm_only=gm)
        return self._play(campaign_id, briefing_id, body)

    def create_thread(self: GameMaster, campaign_id: str, briefing_id: str, title: str,
                      stakes: str = "", known: list[str] | None = None,
                      involved: list[str] | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            for item in _as_list(involved):
                if view.kind_of(item) is None:
                    raise Refusal(f"'{item}' isn't anything in this world or campaign.")
            tid = new_local_id(title)
            eid, _ = self._record(campaign_id, "thread_created", {"thread": {
                "id": tid, "title": title, "stakes": stakes, "known": _as_list(known),
                "involved": _as_list(involved)}})
            return Reply(changed=[f"{eid}: new thread {tid} '{title}'"])
        return self._play(campaign_id, briefing_id, body)

    def update_thread(self: GameMaster, campaign_id: str, briefing_id: str, thread_id: str,
                      known: str | list[str] | None = None, note: str | None = None,
                      status: str | None = None, involved: list[str] | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            if thread_id not in state.threads:
                raise Refusal(f"No thread '{thread_id}'.")
            if status and status not in ("open", "resolved", "abandoned"):
                raise Refusal("status is open, resolved or abandoned.")
            if not any([known, note, status, involved]):
                raise Refusal("Nothing to update.")
            eid, _ = self._record(campaign_id, "thread_updated", {
                "thread": thread_id, "known": known, "note": note, "status": status,
                "involved": involved or []})
            return Reply(changed=[f"{eid}: thread {thread_id} updated"])
        return self._play(campaign_id, briefing_id, body)

    def record_canon(self: GameMaster, campaign_id: str, briefing_id: str, fact: str,
                     about: list[str] | None = None, improvised: bool = True,
                     author: str = "gm") -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            self._check_author(state, author)
            if not (fact or "").strip():
                raise Refusal("A fact needs text.")
            for item in _as_list(about):
                if view.kind_of(item) is None:
                    raise Refusal(f"'{item}' isn't anything in this world or campaign.")
            eid, _ = self._record(campaign_id, "canon_recorded", {
                "fact": fact.strip(), "about": _as_list(about), "author": author,
                "improvised": improvised})
            return Reply(changed=[f"{eid}: canon: {fact.strip()}"])
        return self._play(campaign_id, briefing_id, body)

    def propose_fact(self: GameMaster, campaign_id: str, briefing_id: str, fact: str,
                     decision: str, final_fact: str | None = None,
                     about: list[str] | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            mode = state.settings.player_authorship
            if mode == "none":
                raise Refusal("player_authorship is 'none': the player doesn't add facts.")
            if decision not in ("accepted", "adjusted", "rejected"):
                raise Refusal("decision is accepted, adjusted or rejected.")
            if decision == "adjusted" and not final_fact:
                raise Refusal("An adjusted fact needs final_fact.")
            if decision == "rejected":
                eid, _ = self._record(campaign_id, "canon_recorded", {
                    "fact": f"(rejected player proposal) {fact}", "about": about or [],
                    "author": "player", "improvised": False})
                return Reply(changed=[f"{eid}: proposal rejected and noted"])
            text = final_fact if decision == "adjusted" else fact
            eid, _ = self._record(campaign_id, "fact_proposed", {
                "fact": text, "about": about or [], "author": "player", "improvised": True})
            return Reply(changed=[f"{eid}: player fact recorded ({decision}): {text}"])
        return self._play(campaign_id, briefing_id, body)

    # -- correcting the world in play -------------------------------------------
    def correct_world(self: GameMaster, campaign_id: str, briefing_id: str, target: str,
                      changes: dict[str, Any], reason: str, ref: str | None = None) -> str:
        """Fix imported data that turns out wrong in play: a backwards label, wrong terrain,
        missing stats, a link to the wrong place. Layered over the world; nothing is lost."""
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            kind = view.kind_of(target)
            models = {"place": Place, "link": Link, "entity": Entity, "questline": Questline}
            if kind not in models:
                raise Refusal(f"'{target}' isn't a place, link, entity or questline.",
                              "Use lookup to find the id; to add something new, use a "
                              "create_ tool.")
            if not changes or "id" in changes:
                raise Refusal("Give the fields to change (the id can't change).")
            if not (reason or "").strip():
                raise Refusal("Say what was wrong (reason), ideally after checking the source.")
            table = {"place": view.places, "link": view.links, "entity": view.entities,
                     "questline": view.questlines}[kind]
            current = table[target]
            unknown = [k for k in changes if k not in models[kind].model_fields]
            if unknown:
                raise Refusal(f"{kind} has no field(s) {', '.join(unknown)}.",
                              f"Fields: {', '.join(models[kind].model_fields)}.")
            try:
                fixed = models[kind].model_validate({**current.model_dump(), **changes})
            except ValidationError as exc:
                err = exc.errors()[0]
                raise Refusal(f"That correction isn't valid: {err['loc']}: {err['msg']}") from exc
            if kind == "link":
                for end in (fixed.a, fixed.b):
                    self._place(view, end)
            if kind == "place" and fixed.parent:
                self._place(view, fixed.parent)
            if kind == "entity" and fixed.home:
                self._place(view, fixed.home)
            note = "created in play" if view.is_created(target) else "imported"
            eid, _ = self._record(campaign_id, "world_corrected", {
                "kind": kind, "target": target, "changes": changes, "ref": ref},
                reason=reason.strip())
            before = {k: getattr(current, k) for k in changes}
            return Reply(changed=[f"{eid}: corrected {kind} {target} ({note}): "
                                  + "; ".join(f"{k}: {before[k]!r} → {changes[k]!r}"
                                              for k in changes)],
                         gm_only=["Applies at once in this campaign. promote_corrections "
                                  "writes corrections into the world for future campaigns."])
        return self._play(campaign_id, briefing_id, body)

    def promote_corrections(self: GameMaster, campaign_id: str, briefing_id: str,
                            only: list[str] | None = None) -> str:
        """Write this campaign's corrections to imported data into the world file. only: the
        correction event ids to promote (fixes to the data), leaving out what belongs to this
        game alone (results rolled in play, state changed by play)."""
        def body(state: CampaignState) -> Reply:
            from .world import upsert_items
            view = self._view(state)
            pending = [c for c in state.corrections if not c.promoted
                       and not view.is_created(c.target)]
            if only is not None:
                unknown = set(only) - {c.event_id for c in pending}
                if unknown:
                    raise Refusal("Not pending corrections here: " + ", ".join(sorted(unknown)),
                                  "See history for world_corrected events.")
                pending = [c for c in pending if c.event_id in only]
            if not pending:
                return Reply(gm_only=["No corrections waiting to be promoted."])
            key = {"place": "places", "link": "links", "entity": "entities",
                   "questline": "questlines"}
            items: dict[str, list[dict[str, Any]]] = {k: [] for k in key.values()}
            originals = {"place": view.world.places, "link": view.world.links,
                         "entity": view.world.entities, "questline": view.world.questlines}
            merged: dict[str, dict[str, Any]] = {}
            for c in pending:
                if c.target not in merged:
                    base = next(x for x in originals[c.kind] if x.id == c.target)
                    merged[c.target] = base.model_dump(mode="json")
                    items[key[c.kind]].append(merged[c.target])
                merged[c.target].update(c.changes)   # only what each promoted fix changed
            seen = set(merged)
            self.worlds.save(upsert_items(view.world, items))
            eid, _ = self._record(campaign_id, "corrections_promoted",
                                  {"events": [c.event_id for c in pending]})
            return Reply(changed=[f"{eid}: {len(pending)} corrections written into world "
                                  f"{view.world.id} ({len(seen)} items)"])
        return self._play(campaign_id, briefing_id, body)

    # -- memory ----------------------------------------------------------------
    def summarize_place(self: GameMaster, campaign_id: str, briefing_id: str, place_id: str,
                        summary: str) -> str:
        def body(state: CampaignState) -> Reply:
            view = self._view(state)
            place = self._place(view, place_id)
            if not (summary or "").strip():
                raise Refusal("A summary needs text.")
            eid, _ = self._record(campaign_id, "place_summary",
                                  {"place": place_id, "summary": summary.strip()})
            return Reply(changed=[f"{eid}: summary of {place.name} updated"])
        return self._play(campaign_id, briefing_id, body)

    def close_chapter(self: GameMaster, campaign_id: str, briefing_id: str, recap: str,
                      campaign_summary: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            if not (recap or "").strip():
                raise Refusal("A chapter recap is required.",
                              "Write a few lines on what happened this chapter.")
            eid, new = self._record(campaign_id, "chapter_closed", {
                "recap": recap.strip(), "campaign_summary": (campaign_summary or "").strip()
                or None})
            return Reply(changed=[f"{eid}: chapter {state.chapter} closed; now chapter "
                                  f"{new.chapter}"],
                         player_facing=["That's the end of this chapter. Start a new "
                                        "conversation and say \"continue\" to pick up from "
                                        "here."])
        return self._play(campaign_id, briefing_id, body)

    # -- obligations and briefing parts ------------------------------------------
    def _world_due(self: GameMaster, state: CampaignState) -> list[str]:
        due = []
        if state.current_place and state.activity_since_arrival > 0:
            due.append(f"(blocking move) summary owed for {state.current_place} before "
                       "leaving: pass leaving_summary to move")
        if state.events_this_chapter >= CHAPTER_SUGGEST_AFTER:
            due.append("(advisory) a lot has happened this chapter: consider close_chapter "
                       "and a fresh conversation")
        return due

    def _world_primer(self: GameMaster, world_id: str, limit: int = 1500) -> str | None:
        path = self.library.dir("worlds", world_id) / "primer.md"
        if not path.exists():
            return None
        text = path.read_text(encoding="utf-8").strip()
        return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " … " \
            "(read_note or the world primer for the rest)"

    def _world_manifest(self: GameMaster, world_id: str) -> dict[str, Any] | None:
        path = self.library.dir("worlds", world_id) / "skeleton.json"
        return read_json(path) if path.exists() else None
