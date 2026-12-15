"""GameMaster: the tool logic, independent of the MCP transport so it can be tested directly.

Every public method returns the text the tool replies with. Play tools go through _play(),
which checks the briefing, turns refusals into the standard refusal layout, and fills in
DUE and ALLOWED NOW.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from pydantic import ValidationError
from pathlib import Path
from typing import Any

from .briefing import BriefingTokens, Section, compose, newest
from .campaign import SETTING_KEYS, Campaigns, CampaignState, now, retconned_ids
from .guidelines import FIRST_RUN, GUIDELINES_VERSION, RUNNING_GUIDELINES
from .library import Library, resolve_data_dir
from .notes import Notes
from .reply import Refusal, Reply, render_refusal
from .sources import Sources, compress_ranges, make_ref, origin_note, parse_pages, parse_ref
from .ruleset import Rulesets
from .skill import INSTALL_HELP, Skills
from .tools_companions import CompanionTools
from .tools_play import PlayTools
from .tools_world import WorldTools
from .view import WorldView
from .world import Worlds, upsert_items

RESOURCES = Path(__file__).parent / "resources"
GUIDE_KINDS = ("ruleset", "world", "character")

BASE_TOOLS = ["set_campaign_setting", "history", "refusal_log", "retcon", "log_exchange", "close_chapter",
              "roll", "resolve_check", "contest", "oracle", "record_player_roll", "reroll",
              "roll_history", "list_tables", "roll_table", "begin_character",
              "set_character_field", "finalize_character", "import_character",
              "get_character", "update_character", "party_status", "resolve_alert",
              "add_ruling", "get_rulings", "add_bestiary_entry", "advance_time", "add_timer", "remove_timer",
              "set_avatar", "set_companion", "companion_view", "request", "companion_decides",
              "companion_intent", "adjust_loyalty"]
SETUP_TOOLS = ["start_at", "lookup", "npc_gm_view"]
WORLD_TOOLS = ["look", "read_location", "move", "search", "reveal_hidden", "set_link_state", "take_item",
               "drop_item", "area_gm_view", "npc_gm_view", "lookup", "observe_npc",
               "introduce_npc", "ask", "reveal_knowledge", "set_entity", "update_entity", "split_group",
               "npc_remembers",
               "create_place", "create_link", "create_entity", "create_questline",
               "advance_questline", "questline_gm_view", "create_thread", "update_thread", "record_canon",
               "propose_fact", "summarize_place", "correct_world", "promote_corrections"]
PLAY_TOOLS = BASE_TOOLS + SETUP_TOOLS + WORLD_TOOLS
# The briefing has no overall budget. What grows with the campaign is capped here; the
# present (where things stand, the summary and last recap) is always shown whole.
RECENT_EVENTS_IN_BRIEFING = 12
CAP_THREADS = 8
CAP_QUESTLINES = 8
CAP_CANON = 5
CAP_RULING_TITLES = 30
RULINGS_IN_FULL_CHARS = 2400   # above this, the briefing lists rulings by title
DICE_PROSE_CHARS = 300


def ruling_title(text: str) -> str:
    """A short handle for a ruling: its lead-in before the first colon, without asides."""
    head = text.split(":", 1)[0] if ":" in text[:90] else text
    head = re.sub(r"\s*\([^)]*\)", "", head).strip()
    return head if len(head) <= 60 else head[:57].rstrip() + "…"


def allowed_tools(state: CampaignState | None) -> list[str]:
    if state is None:
        return ["open_table"]
    if not state.settings.world_id:
        return list(BASE_TOOLS)
    if not state.current_place:
        return BASE_TOOLS + SETUP_TOOLS
    return BASE_TOOLS + WORLD_TOOLS


class GameMaster(WorldTools, PlayTools, CompanionTools):
    def __init__(self, data_dir: str | Path | None = None):
        self.library = Library(resolve_data_dir(data_dir))
        self.library.ensure()
        self.campaigns = Campaigns(self.library)
        self.sources = Sources(self.library)
        self.notes = Notes(self.library)
        self.worlds = Worlds(self.library)
        self.rulesets = Rulesets(self.library)
        self.skills = Skills(self.library, self.rulesets)
        self.tokens = BriefingTokens(lambda cid: self.library.dir("campaigns", cid))

    # -- orientation ---------------------------------------------------------
    def open_table(self, campaign_id: str | None = None) -> str:
        try:
            if campaign_id is None:
                return self._library_overview()
            state = self.campaigns.load(campaign_id)
        except Refusal as exc:
            return render_refusal(exc, allowed=["open_table"])
        token = self.tokens.issue(state.campaign_id)
        return self._briefing(state, token)

    def _library_overview(self) -> str:
        lines = [f"Library: {self.library.root}"]
        if self.library.is_empty():
            return "\n".join(lines + [""] + FIRST_RUN)
        for kind in ("rulesets", "worlds", "adventures", "characters", "sources"):
            ids = self.library.list_ids(kind)
            lines.append(f"{kind}: {', '.join(ids) if ids else 'none'}")
        campaigns = self.campaigns.list()
        lines.append("campaigns: " + (", ".join(f"{cid} ({name})" for cid, name in campaigns)
                                       if campaigns else "none"))
        lines.append("")
        lines.append("To play: open_table(campaign_id=...) to resume, or create_campaign to start.")
        lines.append("Imported content is for the user's personal play only and stays local.")
        return "\n".join(lines)

    def _briefing(self, state: CampaignState, token: str) -> str:
        s = state.settings
        events = self.campaigns.events(state.campaign_id)
        undone = retconned_ids(events)
        recent = [e for e in events if e.id not in undone and e.type != "rolled"
                  ][-RECENT_EVENTS_IN_BRIEFING:]
        header = (f"# Briefing: {state.name} ({state.campaign_id})\n"
                  f"briefing_id: {token}  (pass it to every play tool)\n"
                  f"guidelines: {GUIDELINES_VERSION}")
        world_lines, where, story = [], [f"Chapter {state.chapter}."], []
        view = None
        if s.world_id:
            try:
                view = WorldView(self.worlds.load(s.world_id), state)
            except Refusal:
                world_lines.append(f"World '{s.world_id}' is missing from the library.")
        if view:
            w = view.world
            world_lines.append(f"{w.name} ({w.id}, {w.origin}"
                               f"{', pocket world' if w.pocket else ''})")
            primer = self._world_primer(w.id)
            world_lines.append(f"Primer: {primer}" if primer else
                               "No world primer saved yet.")
            if w.boundaries.not_in_world:
                world_lines.append("Not in this world: " + "; ".join(w.boundaries.not_in_world))
            if w.boundaries.tone:
                world_lines.append(f"Tone: {w.boundaries.tone}")
            if s.boundaries:
                world_lines.append("Campaign boundaries: " + "; ".join(s.boundaries))
            if state.current_place and state.current_place in view.places:
                chain = view.chain(state.current_place)
                here = chain[-1]
                glance = here.at_a_glance[:200]
                where.append(f"Here: {here.kind} {here.name} ({here.id})"
                             + (f": {glance}" if glance else ""))
                if len(chain) > 1:
                    where.append("Within: " + " < ".join(f"{p.name} ({p.id})"
                                                        for p in reversed(chain[:-1])))
                present = [f"{view.display_name(e)} [{e.id}]"
                           + (f" ({view.status_of(e.id)})"
                              if view.status_of(e.id) != "present" else "")
                           for e in view.at(state.current_place) if e.kind != "item"]
                where.append("Present: " + (", ".join(present) or "nobody"))
                carried = [e.name for e in view.carried()]
                if carried:
                    where.append("Party carries: " + ", ".join(carried))
            else:
                start = f" The world suggests starting at {w.start_place}." \
                    if w.start_place else ""
                where.append("The party isn't placed yet: call start_at." + start)
        party = self._party_line(state)
        where.append(party[0].upper() + party[1:])
        where += self._companion_summary(state)
        for ch in state.characters.values():
            if ch.status == "active":
                lists = [f"{k}: {', '.join(v)}" for k, v in ch.fields.items()
                         if isinstance(v, list) and v]
                cond = ", ".join(c.name for c in ch.conditions)
                if lists or cond:
                    where.append(f"{ch.name} ({ch.id}) — " + "; ".join(
                        lists + ([f"conditions: {cond}"] if cond else [])))
        where += self._time_lines(state)
        for item in self._all_due(state):
            where.append(f"DUE {item}")
        older = 0
        if view:
            threads, n = newest([f"thread {t.id}: {t.title}"
                                 + (f" — stakes: {t.stakes}" if t.stakes else "")
                                 for t in state.threads.values() if t.status == "open"],
                                CAP_THREADS)
            older += n
            quests = []
            for qid, q in state.quests.items():
                if q.known_to_party and qid in view.questlines:
                    ql = view.questlines[qid]
                    complete = ql.stages and len(q.done) >= len(ql.stages)
                    quests.append(f"questline {qid}: {ql.title} "
                                  + ("(COMPLETE)" if complete else
                                     f"({len(q.done)}/{len(ql.stages)} stages)"))
            quests, n = newest(quests, CAP_QUESTLINES)
            older += n
            canon, n = newest([f"canon: {f.fact}" for f in state.canon
                               if not f.fact.startswith("Ruling: ")], CAP_CANON)
            older += n
            story += threads + quests + canon
        if state.chapter_recaps:
            story.insert(0, f"Last chapter: {state.chapter_recaps[-1]}")
        if state.campaign_summary:
            story.insert(0, f"Campaign so far: {state.campaign_summary}")
        story += [e.one_line() for e in reversed(recent)]
        older += max(0, len([e for e in events if e.id not in undone and e.type != "rolled"])
                     - RECENT_EVENTS_IN_BRIEFING)
        sections = [
            Section("How to run the game", list(RUNNING_GUIDELINES)),
            Section("Settings", [f"{k}: {getattr(s, k)}" for k in SETTING_KEYS]),
            Section("Ruleset and rulings", self._ruleset_lines(state)),
            Section("World", world_lines or [
                "No world set yet. Nothing about places or people may be narrated until one "
                "is imported and set with set_campaign_setting(key='world_id')."]),
            Section("Where things stand", where),
            Section("Story so far", story or ["Nothing has happened yet."], trimmed=older),
            Section("What to do next", [
                f"Allowed now: {', '.join(allowed_tools(state))}.",
                "Greet the player, say where things stand, and ask what they do.",
            ]),
        ]
        return compose(header, sections)

    def _ruleset_lines(self, state: CampaignState) -> list[str]:
        house, campaign = self._rulings(state)
        lines = self._ruleset_core(state)
        if len("".join(house + campaign)) <= RULINGS_IN_FULL_CHARS:
            return (lines + [f"House ruling: {r}" for r in house]
                    + [f"Campaign ruling: {r}" for r in campaign])
        lines.append("Rulings are listed by title; read the full text with get_rulings(topic) "
                     "whenever a situation one of them covers comes up.")
        for kind, items in (("House", house), ("Campaign", campaign)):
            if items:
                shown, n = newest([ruling_title(r) for r in items], CAP_RULING_TITLES)
                lines.append(f"{kind} rulings ({len(items)}): " + "; ".join(shown)
                             + (f"; and {n} older" if n else ""))
        return lines

    def _rulings(self, state: CampaignState) -> tuple[list[str], list[str]]:
        """(house rulings of the ruleset, rulings made in this campaign), full text."""
        house: list[str] = []
        if state.settings.ruleset_id:
            try:
                house = list(self.rulesets.load(state.settings.ruleset_id).house_rulings)
            except Refusal:
                pass
        campaign = [f.fact[len("Ruling: "):] for f in state.canon
                    if f.fact.startswith("Ruling: ")]
        return house, campaign

    def get_rulings(self, campaign_id: str, briefing_id: str, topic: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            house, campaign = self._rulings(state)
            items = [("House ruling", r) for r in house] + \
                [("Campaign ruling", r) for r in campaign]
            words = [w for w in re.findall(r"[a-z0-9]+", (topic or "").lower()) if len(w) > 2]
            if words:
                items = [(k, r) for k, r in items if any(w in r.lower() for w in words)]
            if not items:
                return Reply(gm_only=[f"No rulings{' about ' + topic if topic else ''}."
                                      " If the rules leave it open, rule and record it with "
                                      "add_ruling."])
            return Reply(gm_only=[f"{k}: {r}" for k, r in items])
        return self._play(campaign_id, briefing_id, body)

    def _ruleset_core(self, state: CampaignState) -> list[str]:
        s = state.settings
        if not s.ruleset_id:
            return ["No ruleset set yet. Don't resolve anything mechanically until one is "
                    "imported and set with set_campaign_setting(key='ruleset_id')."]
        try:
            r = self.rulesets.load(s.ruleset_id)
        except Refusal:
            return [f"Ruleset '{s.ruleset_id}' is missing from the library."]
        lines = [f"{r.name} {r.edition}".strip() + f" ({r.id})"]
        if r.skill_name:
            lines.append(f"Load the skill '{r.skill_name}' (version {r.skill_version}) now; its "
                         "SKILL.md is the rules primer. Read its topic files when a rule "
                         "comes up.")
            lines.append("If that skill isn't installed, read the primer with "
                         f"read_note(owner_kind='rulesets', owner_id='{r.id}', topic='primer').")
        else:
            lines.append("No ruleset skill built yet; rules come from read_source on the "
                         "rulebook and the ruleset notes.")
        pending = self.notes.topics("rulesets", r.id)
        if pending:
            lines.append("Notes not yet in the skill: " + ", ".join(pending))
        if r.dice:
            dice = r.dice if len(r.dice) <= DICE_PROSE_CHARS else \
                r.dice[:DICE_PROSE_CHARS].rsplit(" ", 1)[0] + " … (the rest is in the primer)"
            lines.append(f"Dice: {dice}")
        if r.check_templates:
            lines.append("Check templates: " + ", ".join(
                f"{t.id} ({t.expression})" for t in r.check_templates))
        return lines

    # -- campaigns -----------------------------------------------------------
    def create_campaign(self, name: str, world_id: str | None = None,
                        ruleset_id: str | None = None,
                        settings: dict[str, Any] | None = None, **more: Any) -> str:
        merged = dict(settings or {})
        merged.update({k: v for k, v in more.items() if v is not None})
        if world_id is not None:
            merged["world_id"] = world_id
        if ruleset_id is not None:
            merged["ruleset_id"] = ruleset_id
        try:
            state = self.campaigns.create(name, merged)
        except Refusal as exc:
            return render_refusal(exc, allowed=["open_table", "create_campaign"])
        return (f"Created campaign '{state.name}' with id {state.campaign_id}.\n"
                f"Call open_table(campaign_id='{state.campaign_id}') to get the briefing.")

    # -- play tools ----------------------------------------------------------
    def set_campaign_setting(self, campaign_id: str, briefing_id: str, key: str, value: Any,
                             reason: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            before = getattr(state.settings, key, None) if key in SETTING_KEYS else None
            event, _ = self.campaigns.append(campaign_id, "setting_changed",
                                             {"key": key, "value": value}, reason=reason)
            return Reply(changed=[f"{event.id}: {key} {before} → {value}"])

        return self._play(campaign_id, briefing_id, body)

    def history(self, campaign_id: str, briefing_id: str, target: str | None = None,
                limit: int = 20) -> str:
        def body(state: CampaignState) -> Reply:
            events = self.campaigns.events(campaign_id)
            undone = retconned_ids(events)
            if target:
                events = [e for e in events if e.id == target or _mentions(e.data, target)]
            shown = events[-max(1, min(limit, 200)):]
            lines = [e.one_line() + ("  [retconned]" if e.id in undone else "") for e in shown]
            return Reply(gm_only=lines or [f"No events mention '{target}'."])

        return self._play(campaign_id, briefing_id, body)

    def retcon(self, campaign_id: str, briefing_id: str, event_id: str, reason: str) -> str:
        def body(state: CampaignState) -> Reply:
            event, _ = self.campaigns.retcon(campaign_id, event_id, reason)
            return Reply(changed=[f"{event.id}: undid {event_id} — {event.reason}"])

        return self._play(campaign_id, briefing_id, body)

    def log_exchange(self, campaign_id: str, briefing_id: str, speaker: str, text: str) -> str:
        def body(state: CampaignState) -> Reply:
            if not (speaker or "").strip() or not (text or "").strip():
                raise Refusal("An exchange needs a speaker and text.")
            self.campaigns.append_transcript(campaign_id, {
                "t": now().isoformat(), "chapter": state.chapter,
                "speaker": speaker.strip(), "text": text})
            return Reply(changed=["transcript: 1 exchange logged"])

        return self._play(campaign_id, briefing_id, body)

    # -- sources (content tools: no briefing needed) ---------------------------
    def register_source(self, path: str, title: str, origin: str, source: str | None = None,
                        licence: str | None = None) -> str:
        def body() -> str:
            manifest, existed = self.sources.register_file(path, title, origin, source, licence)
            if existed:
                return (f"Already registered as {manifest['id']} ('{manifest['title']}'). "
                        "Nothing was copied again.")
            return (f"Registered {manifest['id']}: '{manifest['title']}', {manifest['format']}, "
                    f"{manifest['page_count']} pages. Copied into the library at "
                    f"{self.library.dir('sources', manifest['id'])}.\n{origin_note(origin)}\n"
                    f"Next: source_outline(source_id='{manifest['id']}') to survey it.")
        return self._content(body)

    def add_source_text(self, title: str, text: str, origin: str, source: str | None = None,
                        licence: str | None = None) -> str:
        def body() -> str:
            manifest = self.sources.add_text(title, text, origin, source, licence)
            return (f"Saved {manifest['id']}: '{manifest['title']}', "
                    f"{manifest['page_count']} pages.\n{origin_note(origin)}")
        return self._content(body)

    def list_sources(self) -> str:
        items = self.sources.list()
        if not items:
            return "No sources yet. register_source(path=...) adds a file you own."
        return "\n".join(f"{m['id']}: '{m['title']}' ({m['format']}, {m['page_count']} pages, "
                         f"{m['origin']})" for m in items)

    def source_outline(self, source_id: str, start_page: int = 1, end_page: int = 40) -> str:
        def body() -> str:
            m = self.sources.manifest(source_id)
            lines = [f"{m['id']}: '{m['title']}' — {m['format']}, {m['page_count']} pages, "
                     f"origin {m['origin']}" + (f", {m['source']}" if m.get("source") else ""),
                     f"Pages with little or no text (maps, art, scans — use view_source_page): "
                     f"{compress_ranges(m['low_text_pages'])}"]
            if m.get("import_status"):
                lines.append(f"Import status: {m['import_status']}")
            entries = [e for e in m["outline"] if e.get("level", 0) >= 0]
            labels = next((e["labels"] for e in m["outline"] if e.get("level") == -1), None)
            if labels:
                lines.append("Printed page numbers differ from PDF pages; refs use PDF pages. "
                             "Examples: " + ", ".join(f"pdf {k} = printed {v}"
                                                      for k, v in list(labels.items())[:5]))
            if entries:
                lines.append("Outline:")
                lines += [f"{'  ' * e['level']}- {e['title']} (p{e['page']})" for e in entries]
            else:
                first, last = max(1, start_page), min(m["page_count"], end_page)
                lines.append(f"No built-in outline. First line of pages {first}–{last}:")
                for n in range(first, last + 1):
                    text = self.sources.page_text(source_id, n).strip()
                    head = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
                    lines.append(f"p{n}: {head[:90] or '(no text)'}")
                if last < m["page_count"]:
                    lines.append(f"More: source_outline(start_page={last + 1}).")
            return "\n".join(lines)
        return self._content(body)

    def read_source(self, source_id: str | None = None, pages: str | None = None,
                    ref: str | None = None, max_chars: int = 20000) -> str:
        def body() -> str:
            sid, spec = (parse_ref(ref) if ref else (source_id, pages))
            if not sid or not spec:
                raise Refusal("Say what to read.", "Pass source_id and pages, or a ref.")
            text, used = self.sources.read(sid, spec, max(1000, min(max_chars, 60000)))
            asked = len(parse_pages(spec, self.sources.manifest(sid)["page_count"]))
            if len(used) < asked:
                text += (f"\n\n(stopped at page {used[-1]} to stay under {max_chars} "
                         f"characters; read on from page {used[-1] + 1})")
            return text
        return self._content(body)

    def preview_passage(self, ref: str, heading: str | None = None,
                        end_heading: str | None = None) -> str:
        def body() -> str:
            text, found = self.sources.passage(ref, heading, end_heading)
            note = "" if found else (f"\n\n(heading \"{heading}\" not found on those pages; "
                                     "this is the whole page)")
            return f"{len(text)} characters\n\n{text}{note}"
        return self._content(body)

    def search_source(self, query: str, source_id: str | None = None, limit: int = 10) -> str:
        def body() -> str:
            hits = self.sources.search(query, source_id, limit)
            if not hits:
                return f"No page contains all of: {query}"
            return "\n".join(f"{h['ref']}: {h['snippet']}" for h in hits)
        return self._content(body)

    def view_source_page(self, source_id: str, page: int,
                         crop: list[float] | None = None) -> tuple[str, bytes | None]:
        try:
            box = tuple(crop) if crop else None
            if box is not None and len(box) != 4:
                raise Refusal("crop needs four numbers: x0, y0, x1, y1.")
            data = self.sources.render_page(source_id, page, box)  # type: ignore[arg-type]
        except Refusal as exc:
            return render_refusal(exc), None
        return f"{make_ref(source_id, page)}" + (f" crop {list(box)}" if box else ""), data

    # -- GM guide --------------------------------------------------------------
    def get_gm_guide(self, section: str | None = None) -> str:
        text = (RESOURCES / "gm_guide.md").read_text(encoding="utf-8")
        if not section:
            return text
        parts = text.split("\n## ")
        hits = [p for p in parts[1:] if section.lower() in p.split("\n", 1)[0].lower()]
        if not hits:
            titles = ", ".join(p.split("\n", 1)[0] for p in parts[1:])
            return render_refusal(Refusal(f"No section '{section}'.", f"Sections: {titles}."))
        return "\n\n".join("## " + h for h in hits)

    # -- import ----------------------------------------------------------------
    def get_import_guidelines(self, kind: str) -> str:
        if kind not in GUIDE_KINDS:
            return render_refusal(Refusal(f"No guidelines for '{kind}'.",
                                          f"Use one of: {', '.join(GUIDE_KINDS)}."))
        common = (RESOURCES / "import_common.md").read_text(encoding="utf-8")
        specific = (RESOURCES / f"import_{kind}.md").read_text(encoding="utf-8")
        return f"{common}\n\n{specific}"

    def check_site(self, world_id: str, site_id: str, ruleset_id: str | None = None) -> str:
        def body() -> str:
            from .checks import check_site
            world = self.worlds.load(world_id)
            if site_id not in {p.id for p in world.places}:
                raise Refusal(f"No place '{site_id}' in world {world_id}.")
            bestiary = self.rulesets.load(ruleset_id).bestiary if ruleset_id else None
            problems, warnings, ok = check_site(world, site_id, self.sources, bestiary)
            lines = [f"check_site {world_id}/{site_id}: {len(problems)} problems, "
                     f"{len(warnings)} warnings"]
            lines += [f"PROBLEM: {p}" for p in problems]
            lines += [f"WARNING: {w}" for w in warnings]
            lines += [f"OK: {o}" for o in ok]
            if not ruleset_id:
                lines.append("(pass ruleset_id to check creatures against its bestiary)")
            return "\n".join(lines)
        return self._content(body)

    def save_ruleset_skeleton(self, skeleton: dict[str, Any]) -> str:
        def body() -> str:
            r = self.rulesets.save(skeleton)
            return (f"Saved ruleset {r.id} '{r.name}': {len(r.check_templates)} check templates, "
                    f"{len(r.character_fields)} sheet fields, {len(r.procedures)} procedures, "
                    f"{len(r.tables)} tables, {len(r.bestiary)} creatures.\n"
                    f"{origin_note(r.origin)}\nNext: save_skill_primer and save_skill_topic, "
                    "then build_skill.")
        return self._content(body)

    def save_skill_primer(self, ruleset_id: str, description: str, text: str) -> str:
        def body() -> str:
            self.skills.save_primer(ruleset_id, description, text)
            return f"Saved the primer for {ruleset_id} ({len(text)} characters)."
        return self._content(body)

    def save_skill_topic(self, ruleset_id: str, topic: str, when_to_read: str,
                         text: str) -> str:
        def body() -> str:
            slug = self.skills.save_topic(ruleset_id, topic, when_to_read, text)
            return f"Saved topic {slug}.md for {ruleset_id} ({len(text)} characters)."
        return self._content(body)

    def build_skill(self, ruleset_id: str) -> str:
        def body() -> str:
            path, version, folded = self.skills.build(ruleset_id)
            lines = [f"Built {path.name} (version {version}) at {path}."]
            if folded:
                lines.append("Folded in pending notes: " + ", ".join(folded))
            lines.append(INSTALL_HELP)
            return "\n".join(lines)
        return self._content(body)

    def skill_status(self, ruleset_id: str) -> str:
        def body() -> str:
            st = self.skills.status(ruleset_id)
            return "\n".join([
                f"skill {st['skill_name']}, version {st['version'] or 'not built yet'}",
                f"zip: {st['zip'] or 'none'}",
                f"primer: {'yes' if st['has_primer'] else 'missing'}",
                "topics: " + (", ".join(st["topics"]) or "none"),
                "pending notes: " + (", ".join(st["pending_notes"]) or "none"),
                f"house rulings: {st['house_rulings']}"])
        return self._content(body)

    def upsert_world_items(self, world_id: str, places: list[dict] | None = None,
                           links: list[dict] | None = None, entities: list[dict] | None = None,
                           questlines: list[dict] | None = None,
                           tables: list[dict] | None = None) -> str:
        def body() -> str:
            world = self.worlds.load(world_id)
            data = upsert_items(world, {"places": places, "links": links, "entities": entities,
                                        "questlines": questlines, "tables": tables})
            saved = self.worlds.save(data)
            added = sum(len(x or []) for x in (places, links, entities, questlines, tables))
            return (f"World {saved.id}: {added} items saved. Now {len(saved.places)} places, "
                    f"{len(saved.links)} links, {len(saved.entities)} entities, "
                    f"{len(saved.questlines)} questlines, {len(saved.tables)} tables.")
        return self._content(body)

    def import_report(self, source_id: str, kind: str, target_id: str,
                      captured: list[str], deferred: list[str] | None = None,
                      uncertain: list[str] | None = None,
                      questions: list[str] | None = None) -> str:
        def body() -> str:
            manifest = self.sources.manifest(source_id)
            if kind not in ("ruleset", "world", "adventure", "character"):
                raise Refusal("kind is ruleset, world, adventure or character.")
            report = {"kind": kind, "target_id": target_id, "captured": captured,
                      "deferred": deferred or [], "uncertain": uncertain or [],
                      "questions": questions or [], "at": now().isoformat()}
            self.sources.set_import_status(source_id, f"{kind}:{target_id}", report)
            out = [f"Import report: {manifest['title']} → {kind} {target_id}"]
            for title, items in (("Captured", captured), ("Left for later", deferred),
                                 ("Uncertain", uncertain), ("Questions for you", questions)):
                if items:
                    out.append(f"{title}:")
                    out += [f"  - {i}" for i in items]
            out.append(origin_note(manifest["origin"]))
            return "\n".join(out)
        return self._content(body)

    # -- import: worlds and primers -----------------------------------------
    def save_world_skeleton(self, skeleton: dict[str, Any]) -> str:
        def body() -> str:
            world = self.worlds.save(skeleton)
            counts = (f"{len(world.places)} places, {len(world.links)} links, "
                      f"{len(world.entities)} entities, {len(world.questlines)} questlines, "
                      f"{len(world.tables)} tables")
            unlinked = [p.id for p in world.places
                        if not p.parent and not any(p.id in (lk.a, lk.b) for lk in world.links)]
            lines = [f"Saved world {world.id} '{world.name}': {counts}.",
                     origin_note(world.origin)]
            if len(unlinked) > 1:
                lines.append("Note: these top-level places have no links or parent: "
                             + ", ".join(unlinked[:10]))
            if not world.start_place:
                lines.append("Note: no start_place set; campaigns will need start_at.")
            return "\n".join(lines)
        return self._content(body)

    def save_primer(self, owner_kind: str, owner_id: str, text: str) -> str:
        def body() -> str:
            if owner_kind not in ("worlds", "adventures"):
                raise Refusal("Primers belong to worlds or adventures here; a ruleset's primer "
                              "is its skill's SKILL.md.")
            folder = self.library.dir(owner_kind, owner_id)
            if not folder.is_dir():
                raise Refusal(f"No {owner_kind[:-1]} '{owner_id}'.")
            if not (text or "").strip():
                raise Refusal("The primer is empty.")
            (folder / "primer.md").write_text(text.strip() + "\n", encoding="utf-8")
            return f"Saved the primer for {owner_kind[:-1]} {owner_id} ({len(text)} characters)."
        return self._content(body)

    # -- notes ---------------------------------------------------------------
    def save_note(self, owner_kind: str, owner_id: str, topic: str, text: str,
                  refs: list[str] | None = None, append: bool = False) -> str:
        def body() -> str:
            for r in refs or []:
                parse_ref(r)
            slug, _ = self.notes.save(owner_kind, owner_id, topic, text, refs, append)
            where = "pending notes (folded into the skill later)" if owner_kind == "rulesets" \
                else "notes"
            return f"Saved note '{slug}' in {owner_kind[:-1]} {owner_id} {where}."
        return self._content(body)

    def read_note(self, owner_kind: str, owner_id: str, topic: str | None = None) -> str:
        def body() -> str:
            if topic:
                return self.notes.read(owner_kind, owner_id, topic)
            topics = self.notes.topics(owner_kind, owner_id)
            return "Notes: " + (", ".join(topics) if topics else "none yet")
        return self._content(body)

    # -- plumbing ------------------------------------------------------------
    def _content(self, body: Callable[[], str]) -> str:
        try:
            return body()
        except Refusal as exc:
            return render_refusal(exc)
        except (TypeError, ValueError, KeyError, AttributeError, ValidationError) as exc:
            return render_refusal(_as_refusal(exc))

    def _play(self, campaign_id: str, briefing_id: str,
              body: Callable[[CampaignState], Reply]) -> str:
        try:
            self.tokens.check(campaign_id, briefing_id)
            state = self.campaigns.load(campaign_id)
            reply = body(state)
        except (Refusal, TypeError, ValueError, KeyError, AttributeError,
                ValidationError) as raw:
            exc = raw if isinstance(raw, Refusal) else _as_refusal(raw)
            self._log_refusal(campaign_id, body, exc)
            if not self._has_briefing(campaign_id, briefing_id):
                return render_refusal(exc, allowed=["open_table"])
            state = self.campaigns.load(campaign_id)
            return render_refusal(exc, due=self._all_due(state), allowed=allowed_tools(state))
        state = self.campaigns.load(campaign_id)
        reply.due = self._all_due(state)
        reply.allowed = allowed_tools(state)
        return reply.render()

    def _log_refusal(self, campaign_id: str, body: Callable[..., Any], exc: Refusal) -> None:
        """Keep every refusal next to the campaign, so play can be reviewed later."""
        try:
            folder = self.library.dir("campaigns", campaign_id)
        except Refusal:
            return
        if not (folder / "events.jsonl").exists():
            return
        tool = body.__qualname__.split(".<locals>")[0].split(".")[-1]
        record = {"t": now().isoformat(), "tool": tool, "reason": exc.reason, "fix": exc.fix}
        with (folder / "refusals.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def refusal_log(self, campaign_id: str, briefing_id: str, limit: int = 20) -> str:
        def body(state: CampaignState) -> Reply:
            path = self.library.dir("campaigns", campaign_id) / "refusals.jsonl"
            if not path.exists():
                return Reply(gm_only=["No refusals recorded."])
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip()][-max(1, min(limit, 200)):]
            return Reply(gm_only=[f"{r['t'][:19]} {r['tool']}: {r['reason']}" for r in rows])
        return self._play(campaign_id, briefing_id, body)

    def _all_due(self, state: CampaignState) -> list[str]:
        return self._play_due(state) + self._world_due(state) + self._companion_due(state)

    def _has_briefing(self, campaign_id: str, briefing_id: str) -> bool:
        try:
            self.tokens.check(campaign_id, briefing_id)
            return True
        except Refusal:
            return False



def _as_refusal(exc: Exception) -> Refusal:
    """An unexpected error from bad arguments: refuse cleanly; nothing was recorded."""
    if isinstance(exc, ValidationError):
        err = exc.errors()[0]
        detail = f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
    else:
        detail = f"{type(exc).__name__}: {exc}"
    return Refusal(f"The arguments didn't fit ({detail}).",
                   "Check the argument types against the tool description and try again.")


def _mentions(data: Any, target: str) -> bool:
    return target in json.dumps(data, ensure_ascii=False, default=str)
