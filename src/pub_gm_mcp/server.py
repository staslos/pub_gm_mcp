"""MCP transport: registers GameMaster methods as tools on a FastMCP server."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP, Image

from .app import GameMaster
from .guidelines import SERVER_INSTRUCTIONS


def build_server(data_dir: str | Path | None = None) -> tuple[FastMCP, GameMaster]:
    gm = GameMaster(data_dir)
    mcp = FastMCP("pub-gm-mcp", instructions=SERVER_INSTRUCTIONS)

    @mcp.tool()
    def open_table(campaign_id: str | None = None) -> str:
        """Always call this first. With no campaign_id: shows the library (rulesets, worlds,
        adventures, campaigns) or the first-run notice. With a campaign_id: returns the
        briefing (how to run, settings, where things stand, story so far) and a briefing_id
        that every play tool requires. Calling it again makes older briefing_ids stale."""
        return gm.open_table(campaign_id)

    @mcp.tool()
    def get_gm_guide(section: str | None = None) -> str:
        """How to run the game well: neutral refereeing, running locations from the book,
        earned information, telegraphed danger, rulings and disputes, dice, keeping the
        books, narration, dungeons, wilderness, settlements. Read it once per conversation;
        section returns one part."""
        return gm.get_gm_guide(section)

    @mcp.tool()
    def create_campaign(name: str, world_id: str | None = None, ruleset_id: str | None = None,
                        settings: dict[str, Any] | None = None, steering: str | None = None,
                        control_mode: str | None = None,
                        player_authorship: str | None = None,
                        player_rolls: str | None = None) -> str:
        """Start a new campaign (one play-through). world_id and ruleset_id must already be
        in the library if given. settings may set: steering (free|guided|scripted),
        player_authorship (none|suggest|shared), boundaries (list of text),
        control_mode (party|avatar|avatar_loose), player_rolls (server|physical),
        companion_depth (light|full), gm_override_allowed (bool).
        Then call open_table with the new campaign_id."""
        return gm.create_campaign(name, world_id, ruleset_id, settings, steering=steering,
                                  control_mode=control_mode,
                                  player_authorship=player_authorship,
                                  player_rolls=player_rolls)

    @mcp.tool()
    def set_campaign_setting(campaign_id: str, briefing_id: str, key: str, value: Any,
                             reason: str | None = None) -> str:
        """Change one campaign setting (see create_campaign for keys and values). Recorded as
        an event. Refused for unknown keys, invalid values, or a world/ruleset not in the
        library."""
        return gm.set_campaign_setting(campaign_id, briefing_id, key, value, reason)

    @mcp.tool()
    def history(campaign_id: str, briefing_id: str, target: str | None = None,
                limit: int = 20) -> str:
        """What actually happened, from the event log (GM-only). With target: only events
        that mention that id (an event, place, person or item). Retconned events are marked.
        Use this instead of recalling from memory."""
        return gm.history(campaign_id, briefing_id, target, limit)

    @mcp.tool()
    def refusal_log(campaign_id: str, briefing_id: str, limit: int = 20) -> str:
        """GM-only: the most recent refusals in this campaign (tool and reason), for checking
        what got in the way of play."""
        return gm.refusal_log(campaign_id, briefing_id, limit)

    @mcp.tool()
    def retcon(campaign_id: str, briefing_id: str, event_id: str, reason: str) -> str:
        """Undo a recorded event that was a mistake. Appends a retcon event; nothing is
        deleted. Needs a reason. Refused for the campaign's creation, for retcons, and when
        later events depend on the one being undone (retcon those first)."""
        return gm.retcon(campaign_id, briefing_id, event_id, reason)

    @mcp.tool()
    def log_exchange(campaign_id: str, briefing_id: str, speaker: str, text: str) -> str:
        """Append one exchange to the campaign transcript (speaker 'GM', 'Player', or a
        character's name). The transcript is never in the briefing but can be searched."""
        return gm.log_exchange(campaign_id, briefing_id, speaker, text)

    # -- sources ---------------------------------------------------------------
    @mcp.tool()
    def register_source(path: str, title: str, origin: str, source: str | None = None,
                        licence: str | None = None) -> str:
        """Add one of the user's own files (PDF, text, Markdown, PNG/JPEG/WebP) to their
        personal library: it is copied in and indexed page by page. origin is personal_use
        (a book or file they own), original (their own writing) or open_licence (name the
        licence). source = book title, edition, publisher. Tell the user that personal_use
        content is for their own play only and is never committed or shared."""
        return gm.register_source(path, title, origin, source, licence)

    @mcp.tool()
    def add_source_text(title: str, text: str, origin: str, source: str | None = None,
                        licence: str | None = None) -> str:
        """Save pasted or attached text (e.g. the user's world notes) as a source."""
        return gm.add_source_text(title, text, origin, source, licence)

    @mcp.tool()
    def list_sources() -> str:
        """List the sources in the library."""
        return gm.list_sources()

    @mcp.tool()
    def source_outline(source_id: str, start_page: int = 1, end_page: int = 40) -> str:
        """Survey a source: page count, pages with little text (maps, art, scans), and its
        outline (bookmarks or headings), or the first line of each page when it has none."""
        return gm.source_outline(source_id, start_page, end_page)

    @mcp.tool()
    def read_source(source_id: str | None = None, pages: str | None = None,
                    ref: str | None = None, max_chars: int = 20000) -> str:
        """Read source text by pages ('12', '12-14', '3,5,9-10') or by ref
        ('src:<id>#p12-14'). Use it to check anything the skeleton or primers don't cover,
        instead of relying on memory. Page numbers are PDF page positions."""
        return gm.read_source(source_id, pages, ref, max_chars)

    @mcp.tool()
    def check_site(world_id: str, site_id: str, ruleset_id: str | None = None) -> str:
        """Check an imported dungeon before play: every room's anchor cuts a clean passage,
        every room is reachable from an entrance (and which only through hidden or locked
        ways), links are labelled from both sides without naming rooms, creatures have numbers
        (with ruleset_id, counting the bestiary), no coins as items, a goal is recorded. Run it
        after importing a site and fix what it reports."""
        return gm.check_site(world_id, site_id, ruleset_id)

    @mcp.tool()
    def preview_passage(ref: str, heading: str | None = None,
                        end_heading: str | None = None) -> str:
        """Show exactly the passage an anchor cuts from the book (ref + heading, to the next
        numbered heading or end_heading). Use it while importing to check anchors."""
        return gm.preview_passage(ref, heading, end_heading)

    @mcp.tool()
    def search_source(query: str, source_id: str | None = None, limit: int = 10) -> str:
        """Find pages containing all the words of query, in one source or all of them.
        Returns refs and snippets; follow up with read_source."""
        return gm.search_source(query, source_id, limit)

    @mcp.tool()
    def view_source_page(source_id: str, page: int, crop: list[float] | None = None):
        """See a page as an image: maps, scanned pages, tables, character sheets. crop is
        [x0, y0, x1, y1] as fractions of the page from the top left, to zoom into part."""
        caption, data = gm.view_source_page(source_id, page, crop)
        if data is None:
            return caption
        return [caption, Image(data=data, format="jpeg")]

    # -- notes -----------------------------------------------------------------
    @mcp.tool()
    def save_note(owner_kind: str, owner_id: str, topic: str, text: str,
                  refs: list[str] | None = None, append: bool = False) -> str:
        """Save understanding worth keeping (owner_kind: sources, worlds, adventures,
        rulesets). Include refs to source pages. Ruleset notes are pending until folded into
        the ruleset skill."""
        return gm.save_note(owner_kind, owner_id, topic, text, refs, append)

    @mcp.tool()
    def read_note(owner_kind: str, owner_id: str, topic: str | None = None) -> str:
        """Read a note, or list the notes when topic is omitted."""
        return gm.read_note(owner_kind, owner_id, topic)

    # -- world import ----------------------------------------------------------
    @mcp.tool()
    def save_world_skeleton(skeleton: dict[str, Any]) -> str:
        """Save (or replace) a world skeleton built from the user's files: id, name, origin,
        source, truths, common_knowledge, boundaries {not_in_world, tone,
        technology_and_magic}, peoples, calendar, start_place, and layered places (region,
        settlement, district, poi, site, hex, area, each with parent), links between places,
        entities (person, creature, faction, item), questlines and tables. Every id must be
        unique and every reference must exist; problems are listed in the refusal."""
        return gm.save_world_skeleton(skeleton)

    @mcp.tool()
    def save_primer(owner_kind: str, owner_id: str, text: str) -> str:
        """Save the prose primer for a world or adventure (owner_kind: worlds | adventures):
        what it is like, its themes and conflicts, how play there should feel."""
        return gm.save_primer(owner_kind, owner_id, text)

    # -- world play --------------------------------------------------------------
    @mcp.tool()
    def start_at(campaign_id: str, briefing_id: str, place_id: str,
                 reason: str | None = None) -> str:
        """Put the party into the world at the start of a campaign, or place a new party
        once nobody in the old one is active (e.g. the next wave of a gauntlet)."""
        return gm.start_at(campaign_id, briefing_id, place_id, reason)

    @mcp.tool()
    def look(campaign_id: str, briefing_id: str) -> str:
        """Describe where the party is: what they see, the complete list of ways on, who
        and what is here (by impression until names are learned). Narrate only
        PLAYER-FACING."""
        return gm.look(campaign_id, briefing_id)

    @mcp.tool()
    def read_location(campaign_id: str, briefing_id: str, target: str | None = None) -> str:
        """GM-only: the book's own text for the current location (or a given place, actor or
        questline), cut at its anchor. Run locations from this, as a GM reads a module; the
        structure only tracks state. Arriving somewhere new serves it automatically."""
        return gm.read_location(campaign_id, briefing_id, target)

    @mcp.tool()
    def move(campaign_id: str, briefing_id: str, to: str, via: str | None = None,
             leaving_summary: str | None = None, time_amount: int | None = None,
             time_unit: str | None = None, override_reason: str | None = None) -> str:
        """Move the party to a place reachable from here: through a known link, into a
        visible place inside this one, or back out. Refused if the way is hidden, locked or
        blocked. When something happened here, leaving_summary (a few lines) is required.
        time_amount/time_unit spend the travel time in the same call (timers fire). When the
        fiction allows a move the data doesn't (climbing a wall, a way the import missed),
        pass override_reason: it is logged and visible."""
        return gm.move(campaign_id, briefing_id, to, via, leaving_summary, time_amount,
                       time_unit, override_reason)

    @mcp.tool()
    def search(campaign_id: str, briefing_id: str, focus: str | None = None) -> str:
        """The party looks around carefully: reveals the next detail of this place, one per
        call. With focus (what they examine, e.g. 'the tables'), only a matching detail is
        revealed. Hidden ways and things need a specific action and reveal_hidden."""
        return gm.search(campaign_id, briefing_id, focus)

    @mcp.tool()
    def reveal_hidden(campaign_id: str, briefing_id: str, target: str, how: str,
                      roll_id: str | None = None, override_reason: str | None = None) -> str:
        """Mark a hidden link, place or entity as found, after the party earned it (usually
        with a roll): here, or in sight through an open way. override_reason when the fiction
        allows it otherwise."""
        return gm.reveal_hidden(campaign_id, briefing_id, target, how, roll_id,
                                override_reason)

    @mcp.tool()
    def set_link_state(campaign_id: str, briefing_id: str, link_id: str, state: str,
                       reason: str, roll_id: str | None = None) -> str:
        """Change a way's state: open, closed, locked, broken or blocked (picked lock,
        bridge burned, door barred)."""
        return gm.set_link_state(campaign_id, briefing_id, link_id, state, reason, roll_id)

    @mcp.tool()
    def take_item(campaign_id: str, briefing_id: str, item_id: str, by: str = "party",
                  label: str | None = None) -> str:
        """The party takes an item that is here and found. by: 'party' or a character id
        (then it is also added to that character's gear, as label if given). Coins are money:
        add them to the character's money with update_character instead."""
        return gm.take_item(campaign_id, briefing_id, item_id, by, label)

    @mcp.tool()
    def drop_item(campaign_id: str, briefing_id: str, item_id: str) -> str:
        """The party leaves a carried item here."""
        return gm.drop_item(campaign_id, briefing_id, item_id)

    @mcp.tool()
    def area_gm_view(campaign_id: str, briefing_id: str) -> str:
        """GM-only view of the current place: all details, secrets, hidden ways and people,
        intents, and the boundaries. Nothing here is narrated."""
        return gm.area_gm_view(campaign_id, briefing_id)

    @mcp.tool()
    def npc_gm_view(campaign_id: str, briefing_id: str, entity_id: str) -> str:
        """GM-only view of a person, creature, faction or item: role, goal, seeds,
        knowledge (and what the party was told), secrets, stats, attitude, intent, memories,
        source refs."""
        return gm.npc_gm_view(campaign_id, briefing_id, entity_id)

    @mcp.tool()
    def lookup(campaign_id: str, briefing_id: str, name: str) -> str:
        """Does it exist? Search names in the world, things created in this campaign,
        threads and canon. Call before mentioning anything not in the latest tool result."""
        return gm.lookup(campaign_id, briefing_id, name)

    @mcp.tool()
    def observe_npc(campaign_id: str, briefing_id: str, entity_id: str) -> str:
        """What the party notices about someone here: first impression and telltale."""
        return gm.observe_npc(campaign_id, briefing_id, entity_id)

    @mcp.tool()
    def introduce_npc(campaign_id: str, briefing_id: str, entity_id: str) -> str:
        """Record that the party learned someone's name in play. Only then use the name."""
        return gm.introduce_npc(campaign_id, briefing_id, entity_id)

    @mcp.tool()
    def ask(campaign_id: str, briefing_id: str, entity_id: str, topic: str) -> str:
        """GM-only: what this person knows about a topic, from their knowledge list, and
        what to do when the source is silent."""
        return gm.ask(campaign_id, briefing_id, entity_id, topic)

    @mcp.tool()
    def reveal_knowledge(campaign_id: str, briefing_id: str, entity_id: str,
                         index: int) -> str:
        """Record that someone told the party one item of their knowledge."""
        return gm.reveal_knowledge(campaign_id, briefing_id, entity_id, index)

    @mcp.tool()
    def set_entity(campaign_id: str, briefing_id: str, entity_id: str, field: str,
                   value: str, reason: str | None = None, roll_id: str | None = None) -> str:
        """Change someone's status (present, wounded, dead, fled, captured, charmed, absent,
        destroyed, hidden, asleep, unconscious, bound, paralyzed, surrendered… or a short word of
        your own), attitude, intent (what they are trying to do now) or location
        (a place id). For things created in play (including group members) also name,
        first_impression or telltale."""
        return gm.set_entity(campaign_id, briefing_id, entity_id, field, value, reason, roll_id)

    @mcp.tool()
    def update_entity(campaign_id: str, briefing_id: str, entity_id: str, field: str, op: str,
                      value: int, reason: str, roll_id: str | None = None,
                      basis: str | None = None) -> str:
        """Track a creature's or NPC's numbers (hp and the like), starting from its stats:
        op add, sub (stops at 0) or set. add/sub need their source: roll_id (the change must
        equal its total) or basis naming the rule."""
        return gm.update_entity(campaign_id, briefing_id, entity_id, field, op, value, reason,
                                roll_id, basis)

    @mcp.tool()
    def split_group(campaign_id: str, briefing_id: str, entity_id: str, count: int,
                    hp: list[int], reason: str, roll_ids: list[str] | None = None,
                    member_name: str | None = None,
                    first_impression: str | None = None, all_members: bool = True) -> str:
        """When a group entry (e.g. 'd6+1 goblins') comes into play: roll its number and each
        member's hp, then split it into individual members you can damage and track. Give
        member_name ('Goblin') and first_impression ('a wiry goblin with a spear') so members
        don't carry the group's description. If the group's count is a number and you split
        fewer, the rest stay in the group; with a dice count, all_members=false keeps it."""
        return gm.split_group(campaign_id, briefing_id, entity_id, count, hp, reason, roll_ids,
                              member_name, first_impression, all_members)

    @mcp.tool()
    def npc_remembers(campaign_id: str, briefing_id: str, entity_id: str,
                      memory: str) -> str:
        """Record something this person will remember about the party."""
        return gm.npc_remembers(campaign_id, briefing_id, entity_id, memory)

    # -- creating within boundaries ------------------------------------------
    @mcp.tool()
    def create_place(campaign_id: str, briefing_id: str, name: str, kind: str,
                     parent: str | None, at_a_glance: str, details: list[str] | None = None,
                     secrets: list[str] | None = None, summary: str = "",
                     hidden: bool = False, author: str = "gm", link_from: str | None = None,
                     link_kind: str = "path", link_label: str = "",
                     link_length: str | None = None, roll_ids: list[str] | None = None,
                     override_reason: str | None = None) -> str:
        """Create a place the world doesn't have yet (region, settlement, district, poi,
        site, hex, area) under a parent, optionally linked from an existing place. Check
        lookup and the source first; respect "not in this world"; roll on tables where you
        would otherwise choose; keep it a skeleton. Refused inside published adventure
        content. author: gm, player, oracle or table."""
        return gm.create_place(campaign_id, briefing_id, name, kind, parent, at_a_glance,
                               details, secrets, summary, hidden, author, link_from,
                               link_kind, link_label, link_length, roll_ids, override_reason)

    @mcp.tool()
    def create_link(campaign_id: str, briefing_id: str, a: str, b: str, kind: str = "path",
                    label: str = "", hidden: bool = False, locked: bool = False,
                    one_way: bool = False, length: str | None = None,
                    author: str = "gm", override_reason: str | None = None,
                    label_b: str = "") -> str:
        """Create a new way between two places (road, trail, door, tunnel…). label is how it
        looks from a, label_b from b. Inside published content needs override_reason."""
        return gm.create_link(campaign_id, briefing_id, a, b, kind, label, hidden, locked,
                              one_way, length, author, override_reason, label_b)

    @mcp.tool()
    def create_entity(campaign_id: str, briefing_id: str, name: str, kind: str,
                      home: str | None = None, role: str = "", first_impression: str = "",
                      telltale: str = "", goal: str = "", seeds: list[str] | None = None,
                      knowledge: list[str] | None = None, secrets: list[str] | None = None,
                      faction: str | None = None, stats: dict[str, Any] | None = None,
                      hidden: bool = False, author: str = "gm",
                      roll_ids: list[str] | None = None, cause: str | None = None,
                      override_reason: str | None = None) -> str:
        """Create a person, creature, faction or item the world doesn't have yet, with a home
        place. Same rules as create_place. Inside published adventure content only two kinds
        are allowed: random encounters (author 'table' with roll_ids) and consequences of play
        (author 'event' with cause: a raised corpse, a dropped weapon)."""
        return gm.create_entity(campaign_id, briefing_id, name, kind, home, role,
                                first_impression, telltale, goal, seeds, knowledge, secrets,
                                faction, stats, hidden, author, roll_ids, cause,
                                override_reason)

    @mcp.tool()
    def create_questline(campaign_id: str, briefing_id: str, title: str, goal: str,
                         obstacle: str, stages: list[str], owner: str | None = None,
                         places: list[str] | None = None, people: list[str] | None = None,
                         rewards: str = "", consequences: str = "", author: str = "gm") -> str:
        """Create a questline: someone's goal in motion, its obstacle and stages."""
        return gm.create_questline(campaign_id, briefing_id, title, goal, obstacle, stages,
                                   owner, places, people, rewards, consequences, author)

    @mcp.tool()
    def advance_questline(campaign_id: str, briefing_id: str, questline_id: str, note: str,
                          by: str, stage_done: bool = False, known_to_party: bool = False,
                          stage: int | None = None) -> str:
        """Record progress on a questline by anyone (the party, its owner, a rival). stage is
        the 1-based number of the stage finished (see questline_gm_view); stage_done alone
        ticks the next unfinished one. Says when the questline is complete."""
        return gm.advance_questline(campaign_id, briefing_id, questline_id, note, by,
                                    stage_done, known_to_party, stage)

    @mcp.tool()
    def questline_gm_view(campaign_id: str, briefing_id: str, questline_id: str) -> str:
        """GM-only: a questline's owner, goal, obstacle, stages (with which are done),
        places, people, rewards, consequences and log."""
        return gm.questline_gm_view(campaign_id, briefing_id, questline_id)

    @mcp.tool()
    def create_thread(campaign_id: str, briefing_id: str, title: str, stakes: str = "",
                      known: list[str] | None = None,
                      involved: list[str] | None = None) -> str:
        """Open a thread: a goal, rumour, debt or mystery the party is following."""
        return gm.create_thread(campaign_id, briefing_id, title, stakes, known, involved)

    @mcp.tool()
    def update_thread(campaign_id: str, briefing_id: str, thread_id: str,
                      known: str | list[str] | None = None, note: str | None = None,
                      status: str | None = None, involved: list[str] | None = None) -> str:
        """Add what the party learned, a note, involved ids, or close a thread
        (resolved | abandoned)."""
        return gm.update_thread(campaign_id, briefing_id, thread_id, known, note, status,
                                involved)

    @mcp.tool()
    def record_canon(campaign_id: str, briefing_id: str, fact: str,
                     about: list[str] | None = None, improvised: bool = True,
                     author: str = "gm") -> str:
        """Record a fact established in play that must stay true (an improvised detail that
        now matters)."""
        return gm.record_canon(campaign_id, briefing_id, fact, about, improvised, author)

    @mcp.tool()
    def propose_fact(campaign_id: str, briefing_id: str, fact: str, decision: str,
                     final_fact: str | None = None, about: list[str] | None = None) -> str:
        """Record the GM's decision on a fact the player proposed: accepted, adjusted (give
        final_fact) or rejected. Refused when player_authorship is none."""
        return gm.propose_fact(campaign_id, briefing_id, fact, decision, final_fact, about)

    @mcp.tool()
    def correct_world(campaign_id: str, briefing_id: str, target: str,
                      changes: dict[str, Any], reason: str, ref: str | None = None) -> str:
        """Fix imported data that turns out wrong during play, then carry on: a backwards
        or misleading label (label / label_b), wrong terrain or description, missing creature
        stats, a link to the wrong place (a / b), a hidden or locked flag. Check the source
        first and cite it in ref. Layered over the world for this campaign; recorded."""
        return gm.correct_world(campaign_id, briefing_id, target, changes, reason, ref)

    @mcp.tool()
    def promote_corrections(campaign_id: str, briefing_id: str,
                            only: list[str] | None = None) -> str:
        """Write this campaign's corrections into the world itself, so future campaigns get
        them too. Promote fixes to the data; leave out what belongs to this game alone (a
        random result rolled in play, a creature revealed by play): pass only with the
        world_corrected event ids to promote."""
        return gm.promote_corrections(campaign_id, briefing_id, only)

    @mcp.tool()
    def summarize_place(campaign_id: str, briefing_id: str, place_id: str,
                        summary: str) -> str:
        """Replace the summary of what happened at a place (any layer)."""
        return gm.summarize_place(campaign_id, briefing_id, place_id, summary)

    @mcp.tool()
    def close_chapter(campaign_id: str, briefing_id: str, recap: str,
                      campaign_summary: str | None = None) -> str:
        """End the chapter with a recap (required) and, when it has grown, a rewritten
        campaign summary. Then tell the player to start a new conversation and say
        'continue'."""
        return gm.close_chapter(campaign_id, briefing_id, recap, campaign_summary)

    # -- dice ------------------------------------------------------------------
    @mcp.tool()
    def roll(campaign_id: str, briefing_id: str, expression: str, purpose: str,
             read_as: dict[str, Any] | None = None, secret: bool = False,
             minimum: int | None = None) -> str:
        """Roll dice on the server: d20, 2d6+1, d100, 4d6kh3, 2d20kl1, 3d6! (exploding).
        purpose is required. read_as optionally reads the result: {target, compare} |
        {bands: [{max, label}, …, {label}]} | {successes: {compare, value}}. secret=true keeps
        the result GM-only. minimum applies a rule's floor (e.g. 'min 1' on a death timer).
        Returns a roll_id that changes from chance must cite."""
        return gm.roll(campaign_id, briefing_id, expression, purpose, read_as, secret, minimum)

    @mcp.tool()
    def resolve_check(campaign_id: str, briefing_id: str, purpose: str,
                      template: str | None = None, expression: str | None = None,
                      modifiers: list[dict[str, Any]] | None = None, target: int | None = None,
                      compare: str | None = None, rule_ref: str | None = None,
                      secret: bool = False) -> str:
        """A check by the rules: a ruleset check template (or an expression), named and
        sourced modifiers [{name, value, source}], and a target. The server rolls, adds up
        and reads it. Cite the rule in rule_ref."""
        return gm.resolve_check(campaign_id, briefing_id, purpose, template, expression,
                                modifiers, target, compare, rule_ref, secret)

    @mcp.tool()
    def contest(campaign_id: str, briefing_id: str, purpose: str, a_label: str,
                a_expression: str, b_label: str, b_expression: str,
                a_modifiers: list[dict[str, Any]] | None = None,
                b_modifiers: list[dict[str, Any]] | None = None, higher_wins: bool = True,
                ties: str = "reroll", rule_ref: str | None = None,
                secret: bool = False) -> str:
        """Opposed rolls: initiative, grapples, stealth against notice. Both sides roll on
        the server; the result says who wins (ties: reroll, a, b or tie)."""
        return gm.contest(campaign_id, briefing_id, purpose, a_label, a_expression, b_label,
                          b_expression, a_modifiers, b_modifiers, higher_wins, ties, rule_ref,
                          secret)

    @mcp.tool()
    def list_tables(campaign_id: str, briefing_id: str) -> str:
        """Random tables available from the world and the ruleset, and which apply here."""
        return gm.list_tables(campaign_id, briefing_id)

    @mcp.tool()
    def roll_table(campaign_id: str, briefing_id: str, table_id: str,
                   purpose: str | None = None, secret: bool = True,
                   modifiers: list[dict[str, Any]] | None = None) -> str:
        """Roll on a stored table (encounters, rumours, hex contents, reactions…). Use it
        wherever you would otherwise choose for convenience. modifiers [{name, value}] add to
        the roll when the rules say so (e.g. CHA on a reaction)."""
        return gm.roll_table(campaign_id, briefing_id, table_id, purpose, secret, modifiers)

    @mcp.tool()
    def oracle(campaign_id: str, briefing_id: str, question: str,
               likelihood: str = "even") -> str:
        """Fate dice for a yes/no question the rules, world and adventure don't answer.
        likelihood: likely (2d6 keep high), unlikely (2d6 keep low), even (1d6); 4+ is yes."""
        return gm.oracle(campaign_id, briefing_id, question, likelihood)

    @mcp.tool()
    def record_player_roll(campaign_id: str, briefing_id: str, expression: str, value: int,
                           purpose: str, read_as: dict[str, Any] | None = None) -> str:
        """Record a roll the player made with real dice (only when player_rolls is
        physical, and only for their own characters' visible rolls)."""
        return gm.record_player_roll(campaign_id, briefing_id, expression, value, purpose,
                                     read_as)

    @mcp.tool()
    def reroll(campaign_id: str, briefing_id: str, roll_id: str, reason: str,
               rule_ref: str) -> str:
        """Reroll an unused roll when a rule grants it (luck token, feature). Then spend the
        resource with update_character."""
        return gm.reroll(campaign_id, briefing_id, roll_id, reason, rule_ref)

    @mcp.tool()
    def roll_history(campaign_id: str, briefing_id: str, limit: int = 20) -> str:
        """Audit recent rolls: purpose, result, whether used, secret or rerolled."""
        return gm.roll_history(campaign_id, briefing_id, limit)

    # -- time ------------------------------------------------------------------
    @mcp.tool()
    def advance_time(campaign_id: str, briefing_id: str, amount: int, unit: str,
                     reason: str) -> str:
        """Move the clock in the ruleset's units (round, turn, hour, day…). Timers on that
        unit fire: checks are rolled by the server (secret), countdowns raise alerts."""
        return gm.advance_time(campaign_id, briefing_id, amount, unit, reason)

    @mcp.tool()
    def add_timer(campaign_id: str, briefing_id: str, label: str, unit: str,
                  every: int | None = None, expires_after: int | None = None,
                  check_expression: str | None = None, check_target: int | None = None,
                  check_compare: str = "<=", table_id: str | None = None,
                  ref: str | None = None, also_counts: list[str] | None = None) -> str:
        """A repeating check (every N units, e.g. a random encounter check rolling
        check_expression vs check_target, then table_id on a hit) or a countdown
        (expires_after N units, e.g. a torch). also_counts lists other units that advance it
        too (a torch burns in 'combat round' as well as 'crawling round'). Use the ruleset's
        numbers and cite ref."""
        return gm.add_timer(campaign_id, briefing_id, label, unit, every, expires_after,
                            check_expression, check_target, check_compare, table_id, ref,
                            also_counts)

    @mcp.tool()
    def remove_timer(campaign_id: str, briefing_id: str, timer_id: str, reason: str) -> str:
        """Stop a timer (torch put out, the party left the dungeon). reason is required."""
        return gm.remove_timer(campaign_id, briefing_id, timer_id, reason)

    # -- characters --------------------------------------------------------------
    @mcp.tool()
    def begin_character(campaign_id: str, briefing_id: str, name: str, concept: str = "",
                        player_controlled: bool = True) -> str:
        """Start a draft character. Shows the ruleset's sheet fields and how characters are
        made. Roll each number with roll(…) and pass its roll_id to set_character_field."""
        return gm.begin_character(campaign_id, briefing_id, name, concept, player_controlled)

    @mcp.tool()
    def set_character_field(campaign_id: str, briefing_id: str, character_id: str,
                            field: str, value: Any = None, roll_id: str | None = None,
                            basis: str | None = None) -> str:
        """Set a field on a draft (also name, concept, and features / seeds as lists of
        text). Every number needs its source: roll_id (the value must equal the roll's total
        unless basis explains the rule that converts it) or basis citing the rule. Text
        fields rolled on a table may cite roll_id too."""
        return gm.set_character_field(campaign_id, briefing_id, character_id, field, value,
                                      roll_id, basis)

    @mcp.tool()
    def finalize_character(campaign_id: str, briefing_id: str, character_id: str) -> str:
        """Finish a draft once every required field is set; the character joins the party."""
        return gm.finalize_character(campaign_id, briefing_id, character_id)

    @mcp.tool()
    def import_character(campaign_id: str, briefing_id: str, name: str,
                         fields: dict[str, Any], features: list[str] | None = None,
                         seeds: list[str] | None = None, other: dict[str, Any] | None = None,
                         source_ref: str | None = None, mismatches: list[str] | None = None,
                         player_controlled: bool = True) -> str:
        """Import a character from a sheet the user provided. Map what fits the sheet
        fields; the rest is kept as other. List anything that doesn't add up by the rules in
        mismatches, for the player to decide; never silently correct."""
        return gm.import_character(campaign_id, briefing_id, name, fields, features, seeds,
                                   other, source_ref, mismatches, player_controlled)

    @mcp.tool()
    def get_character(campaign_id: str, briefing_id: str, character_id: str) -> str:
        """A character's full sheet with where each number came from."""
        return gm.get_character(campaign_id, briefing_id, character_id)

    @mcp.tool()
    def update_character(campaign_id: str, briefing_id: str, character_id: str,
                         changes: list[dict[str, Any]], reason: str,
                         roll_id: str | None = None, status: str | None = None,
                         basis: str | None = None) -> str:
        """Change a character by deltas only: [{field, op, value, duration?}] with op add,
        sub (damage, stops at the minimum), spend (refused if not enough), set, add_item,
        remove_item, add_condition, remove_condition. Number changes need a source: roll_id
        (they must add up to its total) or basis naming the rule or fact; with both, basis
        explains how the rules turn the roll into the change. status: active, dead,
        retired."""
        return gm.update_character(campaign_id, briefing_id, character_id, changes, reason,
                                   roll_id, status, basis)

    @mcp.tool()
    def party_status(campaign_id: str, briefing_id: str) -> str:
        """Compact party status: numbers and conditions for every character."""
        return gm.party_status(campaign_id, briefing_id)

    @mcp.tool()
    def resolve_alert(campaign_id: str, briefing_id: str, alert_id: str, outcome: str) -> str:
        """Close an alert (e.g. a character at 0 health) once the ruleset's rules were
        applied."""
        return gm.resolve_alert(campaign_id, briefing_id, alert_id, outcome)

    # -- avatar mode and companions ------------------------------------------
    @mcp.tool()
    def set_avatar(campaign_id: str, briefing_id: str, character_id: str) -> str:
        """Choose the one character the player plays (control_mode avatar or avatar_loose).
        Also used when the avatar dies: the player picks a surviving companion."""
        return gm.set_avatar(campaign_id, briefing_id, character_id)

    @mcp.tool()
    def set_companion(campaign_id: str, briefing_id: str, character_id: str,
                      profile: dict[str, str] | None = None, loyalty: str | None = None,
                      loyalty_rule: str | None = None, mood: str | None = None,
                      goal: str | None = None, goal_hidden: bool | None = None,
                      knows: list[str] | str | None = None, reason: str | None = None) -> str:
        """Create or update a companion's (or hireling's) record: what the GM plays them
        from. profile keys (any you need): personality, drives, fears, values,
        lines_wont_cross, tie_to_avatar, tie_to_companion, roots; values merge into what's
        there. loyalty in the ruleset's own terms ("morale 7", "loyal"), with loyalty_rule
        as a ref; leave it out if the ruleset has none. goal only with companion_depth full
        (hidden by default, surfaced through telltales). knows: what they saw or were told,
        added to the list. The character must already exist (begin_character or
        import_character)."""
        return gm.set_companion(campaign_id, briefing_id, character_id, profile, loyalty,
                                loyalty_rule, mood, goal, goal_hidden, knows, reason)

    @mcp.tool()
    def companion_view(campaign_id: str, briefing_id: str, character_id: str) -> str:
        """GM-only: a companion's full record — profile, loyalty and its rule, mood, goal,
        what they know, and every ask, decision, intent and loyalty change."""
        return gm.companion_view(campaign_id, briefing_id, character_id)

    @mcp.tool()
    def request(campaign_id: str, briefing_id: str, companion_id: str, what: str,
                risk: str = "") -> str:
        """The avatar asks a companion to do something. Records the ask and returns what
        the GM needs to answer it: profile, loyalty, the ruleset's loyalty rule and the
        recent record. The GM decides (rolling any check the rules call for) and records
        the answer with companion_decides."""
        return gm.request(campaign_id, briefing_id, companion_id, what, risk)

    @mcp.tool()
    def companion_decides(campaign_id: str, briefing_id: str, companion_id: str,
                          decision: str, reason: str, roll_id: str | None = None) -> str:
        """Record what a companion decided (an answer to a request, or something they chose
        on their own) and why, citing the roll if one was made."""
        return gm.companion_decides(campaign_id, briefing_id, companion_id, decision, reason,
                                    roll_id)

    @mcp.tool()
    def companion_intent(campaign_id: str, briefing_id: str, companion_id: str,
                         situation: str, likelihood: str = "even") -> str:
        """Fate dice for whether a companion does something on their own. Rate likelihood
        from their profile: likely (2d6 keep high), unlikely (2d6 keep low), even (1d6);
        4+ is yes. Rolled in secret and recorded."""
        return gm.companion_intent(campaign_id, briefing_id, companion_id, situation,
                                   likelihood)

    @mcp.tool()
    def adjust_loyalty(campaign_id: str, briefing_id: str, companion_id: str, loyalty: str,
                       reason: str, roll_id: str | None = None) -> str:
        """Record a companion's new loyalty, in the ruleset's terms, and why (a share paid,
        a life saved, a warning ignored, a friend abandoned). The GM decides the change from
        the rules; cite the roll if one was made."""
        return gm.adjust_loyalty(campaign_id, briefing_id, companion_id, loyalty, reason,
                                 roll_id)

    @mcp.tool()
    def add_bestiary_entry(campaign_id: str, briefing_id: str, name: str,
                           stats: dict[str, Any], origin: str, reason: str,
                           ref: str | None = None, checked_pages: list[str] | None = None,
                           not_the_same_as: str | None = None) -> str:
        """Add a creature missing from the ruleset's bestiary, so every creature naming that
        stat block gets its numbers, in any world. Look first: it is refused if the bestiary
        has a likely match under another name (name it in not_the_same_as once checked), if
        origin 'book' and the name isn't on the cited rulebook page, or if origin 'adventure'
        / 'ruling' and the rulebook mentions it on pages you haven't checked (pass them in
        checked_pages after reading them). stats must include hp."""
        return gm.add_bestiary_entry(campaign_id, briefing_id, name, stats, origin, reason, ref,
                                     checked_pages, not_the_same_as)

    @mcp.tool()
    def get_rulings(campaign_id: str, briefing_id: str, topic: str | None = None) -> str:
        """Full text of the house rulings (this ruleset) and campaign rulings. topic filters by
        keyword ("light", "hirelings"). Read the one that applies before ruling again."""
        return gm.get_rulings(campaign_id, briefing_id, topic)

    @mcp.tool()
    def add_ruling(campaign_id: str, briefing_id: str, ruling: str, ref: str | None = None,
                   scope: str = "ruleset") -> str:
        """When the rules are silent: state the ruling made, so the same situation gets the
        same ruling next time. scope 'ruleset' applies to every campaign with these rules;
        'campaign' only to this one (e.g. an adventure's danger level)."""
        return gm.add_ruling(campaign_id, briefing_id, ruling, ref, scope)

    # -- import guidelines, rulesets and skills -------------------------------
    @mcp.tool()
    def get_import_guidelines(kind: str) -> str:
        """Read this before importing: kind is ruleset, world or character. Covers personal
        use, origin, working in passes, refs, and what to extract."""
        return gm.get_import_guidelines(kind)

    @mcp.tool()
    def save_ruleset_skeleton(skeleton: dict[str, Any]) -> str:
        """Save what the tools need from a ruleset: terms, dice, check_templates,
        character_fields, creation_summary, time_units, procedures, conditions, tables,
        bestiary. No rules engine: the prose rules go in the skill."""
        return gm.save_ruleset_skeleton(skeleton)

    @mcp.tool()
    def save_skill_primer(ruleset_id: str, description: str, text: str) -> str:
        """The ruleset primer (2–3 pages) that becomes SKILL.md: core loop, everyday numbers
        and procedures, tone, and a required 'Not this system' section."""
        return gm.save_skill_primer(ruleset_id, description, text)

    @mcp.tool()
    def save_skill_topic(ruleset_id: str, topic: str, when_to_read: str, text: str) -> str:
        """One skill topic file (combat, magic, exploration…) with page refs, and when to
        read it."""
        return gm.save_skill_topic(ruleset_id, topic, when_to_read, text)

    @mcp.tool()
    def build_skill(ruleset_id: str) -> str:
        """Build the next version of the ruleset skill zip (folding in notes and rulings from
        play) and say how to install it. It is for the user's own account only."""
        return gm.build_skill(ruleset_id)

    @mcp.tool()
    def skill_status(ruleset_id: str) -> str:
        """The ruleset skill's version, zip, topics, and notes waiting to be folded in."""
        return gm.skill_status(ruleset_id)

    @mcp.tool()
    def upsert_world_items(world_id: str, places: list[dict[str, Any]] | None = None,
                           links: list[dict[str, Any]] | None = None,
                           entities: list[dict[str, Any]] | None = None,
                           questlines: list[dict[str, Any]] | None = None,
                           tables: list[dict[str, Any]] | None = None) -> str:
        """Add or replace (by id) places, links, entities, questlines or tables in a saved
        world, layer by layer. The whole world is checked after each call."""
        return gm.upsert_world_items(world_id, places, links, entities, questlines, tables)

    @mcp.tool()
    def import_report(source_id: str, kind: str, target_id: str, captured: list[str],
                      deferred: list[str] | None = None, uncertain: list[str] | None = None,
                      questions: list[str] | None = None) -> str:
        """Finish an import pass: what was captured, left for later, uncertain, and questions
        for the user. Saved with the source so a later pass can continue."""
        return gm.import_report(source_id, kind, target_id, captured, deferred, uncertain,
                                questions)

    return mcp, gm


def main() -> None:
    mcp, _ = build_server()
    mcp.run()


if __name__ == "__main__":
    main()
