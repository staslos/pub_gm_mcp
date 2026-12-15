# pub-gm-mcp — GM Engine Design

Status: written 2026-12-11; the first playable milestone is built and playtested (§16.1 lists
the built tools; the rest of §19 is still to come).

**Decided:**

- **Fresh start.** The server is rewritten from scratch in this repo; the current
  tools, models and data are not carried over.
- **Claude Desktop is the primary client.** Claude Code is used for building and
  for automated tests.
- **All game content comes from the user's imported files**: rules, setting,
  adventures, campaign books, character sheets. The engine ships no game
  content and no generic tables.

This document describes where pub-gm-mcp goes next: from an adventure store with
OSR reveal tools to a granular, systematic MCP server that lets Claude be a
Game Master **under a chosen ruleset**, with every character, NPC, die roll and
change in the world kept by the server.

**The world is the foundation.** Every game happens in a world: a published
setting, the player's own notes, or the small world implied by a single
adventure, always imported from the user's files. Play in that world is open: the story grows
from the player's goals, the world's factions, and what the GM and the dice add,
within the world's boundaries. **Adventures are structure on top of the world**:
a published module placed somewhere in it, a narrative scenario with scenes to
play through, or an adventure the player and GM build together. How tightly an
adventure steers play is a setting, from free sandbox to scripted.

It is meant to work for many game systems (OSR, d20, roll-under, dice pools,
2d6 "moves", d100, clocks-and-stress games), many kinds of adventure (keyed
dungeons, hexcrawls, cities, investigations, faction situations, narrative
scenarios), and sources in different formats. So the design codifies little and
relies on Claude to understand the material, with the source always at hand.

---

## 1. Goal

A solo player brings a world, a ruleset and (if they want) adventures, and
plays. Claude is the Game Master. The server makes sure that:

- the game follows **the chosen ruleset**, not Claude's memory of some other one;
- the game stays **true to the world**: what is published stays as written, and
  what is created in play fits the world's boundaries and is remembered;
- **adventures give structure** without taking away the player's freedom;
- nothing that happened is **forgotten**, however long the campaign runs;
- **every die** is rolled by the server and every change can be traced;
- a **brand-new conversation** can pick the game up with no loss.

The player can control the whole party, or one character (an **avatar**) while
the GM plays the companions as people with their own wants and loyalty.

---

## 2. Problems this design fixes

Three failures keep coming up when Claude runs a game:

| Failure | Seen as |
|---|---|
| Memory loss | Claude forgets a dead goblin, a taken item, what an NPC said, where the party has been |
| Invention | Claude adds rooms, NPCs, items or lore that are not in the adventure, or that break the world |
| Wrong rules | Claude applies rules from another system (usually D&D 5e) or misremembers numbers |

### Causes in the current code

1. **GM notes are write-only.** `add_gm_note` stores notes, but
   `get_session_state` and `get_campaign_session_state` only report their count
   (`server.py:598`, `server.py:699`). No tool returns their text. The chat
   history is the only real memory, and long Claude Desktop chats drop or
   compress older messages.
2. **`get_adventure` returns the entire adventure**, every hidden detail, item and
   secret included (`server.py:550`). The running guidelines tell Claude to call
   it on every area entry. That fills the context (so older messages are dropped
   sooner) and puts unrevealed secrets in front of Claude, which then mixes them
   with what the party has actually learned.
3. **No change to the world is recorded.** `party_inventory` and
   `resolved_encounter_ids` exist in the model, but no tool writes them. Items
   taken, monsters killed, doors opened and NPCs angered live only in free-text
   notes that are never read back.
4. **Movement is not checked.** `enter_area` accepts any area id: no check that
   an exit leads there, that it has been found, or that it is unlocked
   (`narrator/adventure_narrator.py:52`).
5. **No mechanics and no rules.** The server has no dice, no character sheets,
   no monster stats and no rules text. The guidelines tell the player to roll
   "in their own system".
6. **The source is thrown away.** Parsing keeps only what fits the schema. When
   a question comes up that the parse didn't capture, there is nothing to go
   back to, so Claude improvises.
7. **The adventure is the whole world.** Outside an adventure's keyed areas
   there is nothing, so anything the player does off the page is either refused
   or improvised and forgotten.
8. **Orientation depends on text outside the server.** The server is created as
   `Server("pub-gm-mcp")` with no server instructions (`server.py:29`). A fresh
   Claude learns the procedure from Claude Desktop settings text, this repo's
   CLAUDE.md and two tool descriptions, which can drift apart. Nothing checks
   that the guidelines were read.

---

## 3. Principles

1. **Claude drives; the server keeps the books.** Unlike sd_cmd, where Python
   navigators own the loop and the model plays inside scenes, here Claude
   decides what happens next. The server cannot drive Claude, so its discipline
   comes from three things: it **refuses** what would corrupt the record,
   **records** everything, and **tells Claude what is due** in every reply.
2. **The world is the foundation; adventures are structure on top.** Play always
   happens in a world, and the world is open within its boundaries. Adventures
   (published, built together in play, or generated) are placed in the world and add
   structure: sites, situations, scenes, hooks. When the player leaves an
   adventure's pages, the world is still there (§10).
3. **Import structure; play from the book.** The importer extracts only the
   structure the tools need to keep the books: key locations and how they
   connect, key actors and what they want, goals and questlines, items worth
   taking, random tables, what a character sheet tracks. Each key location and
   actor carries an **anchor** into the source (page and heading). The prose
   stays in the book: the GM runs each location from the author's own text,
   served one passage at a time, the way a human GM reads a module (§10.9).
   Primers and notes hold Claude's understanding; when structure and book
   disagree, the book wins and the GM corrects the structure in play.
4. **Fit the game, not one genre.** Nothing assumes HP, AC, d20, classes,
   dungeons or combat rounds. Those are what a ruleset *declares*. The server
   knows generic things: entities, places and links, resources with bounds,
   conditions, clocks, threads, dice, time.
5. **Code does what Claude must not decide:** dice, arithmetic, bookkeeping
   (what exists, where it is, what is spent), time, and timers. **Claude does
   what code cannot:** knowing the rules and the world, choosing when a roll is
   needed and what to roll, what a result means in the fiction, rulings, NPC
   voice, narration.
6. **Enforce integrity, advise procedure.** The server refuses anything that
   would make the record wrong: unknown ids, numbers from chance without a roll,
   spending what isn't there, skipping memory. It never refuses a game action
   for procedure's sake. Game logic (when to check for wandering monsters, when
   morale breaks, what a companion agrees to, how a chase works) differs between
   systems and styles and belongs to Claude: the server's job is to put the
   right facts, rules refs and reminders in front of it at the right moment.
7. **Fixed where published, open within boundaries everywhere else.** Published
   content (world books and adventures) is not rewritten in play, only changed
   by what the party does. Everything else may be created, but only within the
   world's boundaries, with tables and dice where the GM would otherwise choose
   for convenience, and recorded at once (§10.2). Ids that do not exist are
   always refused.
8. **Event-sourced campaigns.** Every change is an event. State is derived from
   events. History, audit and undo come for free.
9. **Proof tokens.** Randomness returns ids (`roll_id`); changes that come
   from chance must cite them. Orientation
   returns a `briefing_id` that play tools require.
10. **Self-describing replies.** Every reply says what changed, what is due and
    what is allowed now, so Claude never has to remember the procedure.
11. **Fresh conversations are normal.** Play is organised in chapters; a new
    conversation must play as well as one that has been going for hours.
12. **Knowledge in skills, state in the server.** A ruleset's prose (primer,
    rules text, notes), and a world's common-knowledge lore, can be packaged as
    Claude **skills**, which Claude reads a piece at a time as play needs it.
    Everything that must be checked, rolled, remembered or kept secret stays in
    the MCP server (§4.5).
13. **Imported content is personal and local.** The repository ships the engine
    and original example content only. Rules, worlds, adventures, maps and
    character sheets imported from books and PDFs stay on the user's machine,
    and Claude says so plainly (§4.0).

### What carries over from the other projects

| From | Keep | Leave behind |
|---|---|---|
| sd_cmd | The world as the core of play, built in layers (region, wilderness, settlements and their districts and POIs, sites); factions with agendas; skeleton data from tables, prose at runtime; player-facing vs GM-only split; party changes as checked deltas; code-only rolls for what the GM can't influence; encounters carried forward as pending items; layered place memory written on leaving; backgrounds as seeds the player plays, not tracked state | Navigators owning the loop; scenes opened and closed by code; per-mode prompt assembly; one hard-coded ruleset and setting; worlds generated in full up front; OpenAI dependency |
| player-emulator-mcp | Rules stored per system and reused across campaigns; rule lookup by topic; real-time transcript; session summaries; fate dice for decisions | Whole-sheet text rewrites |

---

## 4. Content model

Four kinds of content, from the bottom up:

| | What | Examples |
|---|---|---|
| **World** | The foundation: places, peoples, factions, lore, boundaries, tables | A published setting, the player's notes, a pocket world around one adventure |
| **Adventure** | Structure placed in a world | A published module, a narrative scenario, an adventure built together, a site generated on contact |
| **Ruleset** | How play is resolved | Shadowdark, a PbtA game, a d100 game |
| **Campaign** | One play-through: a world, a ruleset, a party, and everything that happens | "The Blackwater campaign", in the same world as another campaign with a different history |

### 4.0 Where content lives: personal library vs repository

Parsed rules, worlds and adventures are derived from books the user owns. They
are for that user's personal play and are **never** stored in the repository or
shared. Someone who clones the repo gets the engine only; to play, they import
their own files (rules, setting, adventures), and those stay on their machine.

**Two places, kept apart:**

| | Repository | Personal library (local data dir) |
|---|---|---|
| Contains | The engine, and small original test fixtures under `tests/`; no game content | Everything imported or played: sources, rulesets, worlds, adventures, maps, character sheets, campaigns |
| Where | In git, read-only to the server | Default `~/.pub-gm-mcp/`, set with `PUB_GM_DATA_DIR`; **outside the repo by default**, so it can't be committed by accident |
| Safety net | — | If the data dir is pointed inside the repo, `.gitignore` covers it |

**Every stored item carries its origin**:

```
origin: personal_use   # imported from a book/PDF the user owns, or built on top of one
      | original       # written by the user (their own notes, or adventures built
      |                #   together in play, if not based on a book)
      | open_licence   # CC, OGL, etc.; licence name and attribution required
source: "Book title, edition, publisher"
```

Content built on top of `personal_use` content (an adventure created in play
inside a published setting) is itself `personal_use`.

`personal_use` content is never bundled into the repository or shared. The one
export allowed is building a **skill for the user's own use** (§4.5): the zip is
written to the personal library, and the reply says it is for the user's own
Claude account only, kept private, and not to be shared with an organisation or
anyone else.

**Claude is explicit about this**, at every point where it matters:

- **Server instructions** state that imported content is stored locally for the
  user's personal use and is not part of the repository.
- **First run**: `open_table` on an empty library says that the engine ships no
  game content, explains that play starts by importing the user's own files
  (§17), and shows where the library lives.
- **Every import** asks for `origin` and `source`, and its reply says where the
  files were saved and that they are for personal use only and should not be
  committed or shared. The same applies to skills built from them.
- **Import guidelines** tell Claude to say the same before starting an import,
  and never to suggest committing, uploading or sharing `personal_use` content.
- **README** gets a "First run: build your library" section and an updated
  copyright section.

### 4.1 Layout

```
<data dir>/
├── sources/<source_id>/
│   ├── manifest.json               # file path, format, origin, outline, page map, import status
│   ├── pages/<n>.txt               # extracted text per page (when the format allows)
│   └── images/                     # page images and crops (maps, scanned pages, sheets)
├── worlds/<world_id>/
│   ├── skeleton.json               # places, links, peoples, factions, tables, boundaries (§4.3)
│   ├── primer.md                   # what the world is like; GM-only truths in the server
│   ├── maps/                       # regional and local maps, images (§9)
│   └── skill/                      # optional: common-knowledge lore as a skill
├── adventures/<adventure_id>/
│   ├── skeleton.json               # places, entities, scenes, clues, events, hooks (§4.4)
│   ├── primer.md                   # what's going on, how it is meant to be run
│   └── maps/
├── rulesets/<ruleset_id>/
│   ├── skeleton.json               # what the tools need (§4.5)
│   ├── tables.json, bestiary.json  # random tables and stat blocks, as data
│   ├── skill/                      # the ruleset skill (SKILL.md + topic files)
│   ├── skill-<version>.zip         # built skill, for upload to the user's own account
│   └── pending_notes/              # notes and rulings learned in play, not yet in the skill
├── characters/<character_id>.json  # characters can move between campaigns
└── campaigns/<campaign_id>/
    ├── campaign.json               # world, ruleset, adventures placed, settings
    ├── events.jsonl                # append-only event log (source of truth)
    ├── snapshot.json               # derived state cache, rebuildable
    └── transcript.jsonl            # GM / player exchanges
```

Everything created in play (places, people, threads, adventures built together)
lives in the **campaign**, not in the world files. The same world can host
several campaigns, each with its own history. A campaign's creations can later
be promoted into the world (`promote_to_world`) if the player wants them to be
part of every future campaign there.

### 4.2 Three layers: structure, understanding, source

Every world, adventure and ruleset is kept in three layers.

| Layer | What | Written by | Used for |
|---|---|---|---|
| **Structure** | The minimum the tools need: ids, key locations and links, key actors and their goals, questlines, items, declared resources, tables, stat blocks, and **anchors** into the source | Importer (Claude), checked by the server; corrected by the GM in play | Bookkeeping, validation, dice on tables, finding the right passage |
| **Understanding** | Primers and notes in prose: how this system plays, what this world is like, how this adventure is meant to run, tone and style | Claude, at import and whenever it digs deeper | Briefing; GM judgment |
| **Source** | The original files, page-indexed and searchable | The user's files, read by the server | **The content the GM runs from**: each location's passage, served on arrival; checking anything else |

**Where each layer lives:**

| | Structure | Understanding | Source |
|---|---|---|---|
| Ruleset | server (`skeleton.json`, tables, bestiary) | **skill** (`SKILL.md`, topic files); in-play notes in the server until folded in | rules text in the **skill**'s topic files; full book in the server's sources |
| World | server | server (primer, GM-only truths); common-knowledge lore optionally as a **skill** | server's sources |
| Adventure | server | server (adventure primer, notes) | server's sources only |

Adventures and GM-only world truths never become skills: a skill's files can be
opened whole, which would put every secret in front of Claude, the very problem
the reveal-gated views (`area_gm_view`, `npc_gm_view`) exist to prevent.

**Every structured item and every note carries `ref`s** to the source
(`src:core_rules#p42`, `src:crag#p7-8`), so Claude can always check the original.

**The source stays readable.** The user registers files by path
(`register_source`). The server reads them from disk: text per page where the
format has text, page images where it doesn't (scans, maps, character sheets).
MCP tool results can carry images, so Claude can look at a page or a map when it
needs to, without the user attaching anything. Supported formats grow over time
(PDF first; images, Markdown, plain text, HTML, VTT exports). Text pasted or
attached in a conversation can be saved as a source too, which is how a player's
own world notes usually arrive.

**Import is progressive, not all-at-once.**

1. **Survey**: outline (table of contents, chapters, keyed sections, maps,
   tables), page map, and what kind of book this is.
2. **The frame**: for a world, the world level, regions, the starting area,
   factions, key NPCs, questlines, encounter tables, the starting region's hexes,
   and every site as a shallow place with its page refs; for a ruleset, the
   skeleton (with the **complete** bestiary, since creatures in worlds take their
   numbers from it) and the skill.
3. **On demand**: each dungeon or region is imported in full when the party heads
   there. Order for a dungeon: rooms with anchors (checked with
   `preview_passage`), links from the map and text labelled from both sides,
   actors and loot, its goal, then `check_site` and fixes. A site with no rooms is
   flagged "not imported yet" to the GM on arrival.
4. **Deeper in play**: when something comes up that the structure doesn't cover,
   the GM reads the source; when the structure is wrong, it corrects it
   (`correct_world`, `add_bestiary_entry`), and corrections can be promoted into
   the world.

The procedures live in the import guidelines Claude reads before importing
(`get_import_guidelines`: common, world, ruleset, character).

Each import ends with an **import report**: what was captured, what was left
for later, what was uncertain, and questions for the player.

### 4.3 World

The world is everything play stands on. It is built in **layers**, as sd_cmd
builds its region, hex map, settlements and dungeons: each layer narrows the
scope and inherits from the one above. A world can be large (a setting book) or
tiny (one region with a village and the road out of it); it grows in play either
way.

```
World
├── identity, origin, source refs
├── truths[]               # GM-only facts about how the world really works
├── common_knowledge[]     # what anyone knows: history as told, beliefs, rumours
├── boundaries             # "not in this world", tone, technology and magic level
├── peoples[]              # cultures, ancestries, languages, customs
├── calendar               # how time is counted, seasons, festivals
├── tables{}               # world-wide: names, NPC traits, rumours, weather…
│
├── regions[]              # a land, a province, a stretch of coast
│   ├── terrain, climate, culture, resources, history and current crisis
│   ├── ruling faction and rivals
│   ├── map                # hex or pointcrawl, with roads, rivers, passes (§9)
│   ├── tables{}           # regional encounters, hex contents, local rumours
│   │
│   ├── settlements[]      # hamlets, villages, towns, cities
│   │   ├── size, ruler, mood, services, trade, troubles
│   │   ├── districts[]    # for larger settlements, as sd_cmd's settlement crawl
│   │   ├── pois[]         # tavern, temple, market, guild hall, gate, manor…
│   │   └── tables{}       # settlement encounters, prices, local rumours
│   │
│   └── sites[]            # points of interest outside settlements: ruins, dungeons,
│                          #   lairs, shrines, landmarks; adventures attach here (§10.5)
│
├── factions[]             # scope (world, region or settlement), what they want, their
│                          #   means, advantage, obstacle, relationships, members,
│                          #   holdings, and an agenda clock
├── npcs[]                 # home (a place at any layer), faction, role, goal, seeds,
│                          #   secret; the people who give the world its pull
└── questlines[]           # goals in motion: who wants what, the stages to get there,
                           #   places and people involved, clock, rewards, consequences
```

**One shape for every place.** World, region, settlement, district, POI and site
are all *places* with the same core: id, kind, parent, links, contents (people,
items, hazards), tables, and a summary. Tools stay generic (`move`, `look`,
`create_place`, `area_gm_view`), and the layer gives them scope:

- **Inheritance**: a settlement's encounters fall back to its region's tables,
  then the world's; a POI's mood comes from its settlement.
- **Generation on contact** works layer by layer (§10.3).
- **Memory** is kept per layer (§13), as sd_cmd keeps campaign, settlement,
  dungeon and room summaries.
- **The briefing** shows the chain the party is in: world → region → settlement
  → POI, each in a line or two.

**Goals drive the world.** Factions and NPCs have goals, and a goal with an
obstacle is a **questline**: something in motion that the party can join,
oppose or ignore. Questlines are defined as world content (from the book, the
player's notes, or created in play); their progress lives in the campaign, and
their clocks tick whether or not the party is involved (§8.3, §10.4).

The **world primer** holds what doesn't fit a schema: what the world is like,
its themes and conflicts, what play there should feel like, and how its people
talk and think.

**Where worlds come from:**

1. **Imported** from a setting book or gazetteer (progressive import, §4.2).
2. **The player's own notes**, pasted or registered as a source and imported
   the same way.
3. **A pocket world from an adventure**: when the player starts from a single
   published adventure and no world, the importer derives a minimal world from
   the adventure's background (the region, the nearest village, the powers
   mentioned) and marks it as such. Play beyond the adventure's edges grows it.

Whatever the world doesn't say is filled in during play (§10.3), from the
world's, adventure's and ruleset's own tables.

### 4.4 Adventure

An adventure is structure **placed in a world**. Adventures vary in how much they
direct play; the skeleton is a small, generic set of building blocks and an
adventure uses the ones it needs.

**How much structure** (a spectrum, not types):

| | Directs play by | Typical source |
|---|---|---|
| **Situation** | factions, wants and clocks; no fixed plot | faction sandboxes, many OSR "situations" |
| **Site** | a keyed place to explore | dungeons, ruins, keeps |
| **Scenario** | scenes and beats with branches and endings | narrative and investigation adventures |
| **Arc** | a sequence of adventures with a through-line | published campaign books |

```
Adventure skeleton
├── id, title, origin, source refs, ruleset_id, conversion notes
├── structure             # situation | site | scenario | arc | mixed
├── placement             # where it sits in the world: place ids, links to world
│                         #   factions and people, adaptation notes (§10.5)
├── hooks[]               # ways the party can be drawn in: rumour, patron, event, place
├── places[]              # areas / hexes / districts / scene locations
│   ├── at_a_glance, details[], secrets[]    # reveal layers (today's OSR model)
│   ├── links[]           # exits, roads, streets: kind, hidden, locked, one-way, length
│   └── contents          # entity ids present, items, hazards, encounter refs
├── entities[]            # people, creatures, factions, items of note (§8)
├── scenes[]              # scenario: purpose, how it can start, beats, ways out, outcomes
├── clues[]               # what it points to, where it can be found (several places each)
├── events[]              # timeline and triggered events: when / if → what happens
├── clocks[]              # agendas, countdowns
├── endings[]             # how it can end, and what each ending changes in the world
├── tables{}              # wandering monsters, rumours, local tables
├── maps[]                # §9
└── refs everywhere
```

The **adventure primer** holds what doesn't fit a schema: what's really going
on, who wants what, how the author intends it to be run, the intended tone,
the opening situation, and the ways it can end.

**Where adventures come from:**

1. **Published**, imported and placed in a world (§10.5).
2. **Built together** in play, from a thread the player cares about (§10.6).
3. **Generated on contact**: a ruin the party stumbles into is rolled on tables
   and recorded as a small site adventure (§10.3).

**Provenance**: structure and notes say whether something is from the text or
**inferred**, so Claude knows the adventure's facts from the importer's reading.

**Conversion** (adventure written for another system) is done once, at import,
and stored as notes with the converted stat blocks.

### 4.5 Ruleset

A ruleset has two parts, produced by the same import so they agree:

- **The skill**: the rules as Claude reads them (primer, rules text, notes).
- **The skeleton**: what the tools need to check, roll and keep the books.

The skeleton records which skill (name and version) it was built with.

#### The skeleton (in the server)

The skeleton declares only what tools need. Everything is optional except the
name; a ruleset with an empty skeleton still works from its primer and source.

```
Ruleset skeleton
├── id, name, edition, origin, source refs
├── terms{}              # this system's words: "HP" → "Harm", "turn" → "exploration turn"…
├── dice                 # dice in use and how results are read: sum vs target, roll-under,
│                        #   success count, result bands (e.g. 6- / 7-9 / 10+), keep high/low
├── check_templates[]    # common rolls as parameters, not code: "stat check: d20 + stat mod
│                        #   vs DC", "move: 2d6 + stat, bands 6-/7-9/10+" (each with ref)
├── character_fields[]   # what a sheet tracks: stats, resources (with bounds), lists
│                        #   (gear, spells, talents), conditions, advancement; types only
├── time_units[]         # e.g. round, turn (10 min), watch, day; or none
├── procedures[]         # named ways play runs: "combat round", "dungeon turn", "hex travel",
│                        #   "downtime", "score", "chase"… each: when it applies, a prose
│                        #   summary, time unit, refs, and optional timers (§5.3)
├── conditions[]         # name, summary, ref
├── tables{}             # random tables as data (the server rolls on them)
├── bestiary_index{}     # creature → ref, plus parsed stat block when captured
└── house_rulings[]      # added in play via add_ruling
```

**No rule engine and no formula language.** The server knows generic dice maths
(sum, modifiers, keep high/low, count successes, compare with a target, read a
band). Claude decides what to roll and with which modifiers, from the sheet and
the rules, and cites them; the server rolls, does the arithmetic and reads the
result. `check_templates` save the common cases so Claude doesn't rebuild them
every time.

#### The skill (knowledge)

```
<ruleset>-rules/
├── SKILL.md       # name + description (always in Claude's context);
│                  # body = the primer, loaded when the skill is used
├── combat.md      # one file per topic: rules text (or close summary) + notes,
├── magic.md       #   each with page refs into the source
├── monsters.md
└── ...
```

- **`SKILL.md` is the primer**, the heart of the ruleset: 2–3 pages written by
  Claude covering the core loop, the numbers and procedures used every scene,
  the tone the game expects, and **"not this system"**: rules Claude is likely
  to import by mistake (for Shadowdark: "no death saves", "no short rests").
- **Topic files** are read only when play needs them: `combat.md` when a fight
  starts, `magic.md` when a spell is cast. This is the skill's own step-by-step
  loading, so the server doesn't need tools to store or serve rules text.
- **The description** names the system clearly so the skill is picked up, and
  `open_table` also says which skill to load for the campaign's ruleset, so
  loading never depends on a description match alone.
- **Portable**: the same skill works in Claude Desktop, Claude Code and the API.

**Building and installing.** `build_skill(ruleset | world)` writes the skill
folder and a versioned zip into the personal library. The user installs it:
in Claude Code by linking the folder into `~/.claude/skills/`; in Claude Desktop
by uploading the zip in settings (code execution must be on). The reply repeats
that the skill is for the user's own account, kept private.

**Learning in play.** An installed skill can't be changed from a conversation.
Notes and rulings found while playing (`save_note`, `add_ruling`) go into the
server's `pending_notes/` and are served from there at once. Between sessions,
`build_skill` folds them into a new skill version, which the user re-installs;
`open_table` mentions when pending notes are waiting.

**Without the skill installed** the game still works: the server keeps the
skill's files and can serve `SKILL.md` in the briefing and topic files through
`read_note`. The skill makes this lighter and faster; it is not required.

### 4.6 Campaign

A campaign is one play-through: a world, a ruleset, a party, the adventures
placed or built in it, everything created in play, and the event log. It is
where all state lives. Published "campaign books" import as a world plus an
**arc** adventure.

---

## 5. Campaign state

### 5.1 Event log

Every state change is an event:

```json
{"id": "ev_0142", "t": "2026-12-11T19:02:11Z", "game_time": "day1 turn14",
 "type": "entity_status", "actor": "gm", "data": {"entity": "goblin_3", "status": "dead"},
 "reason": "killed by Gruul", "roll_id": "r_0388", "chapter": 3}
```

State is the fold of events; `snapshot.json` is a cache that can always be
rebuilt. This gives `history(target)`, `retcon(event_id, reason)` (appends a
reversing event; nothing is deleted) and a full audit.

### 5.2 Procedures (modes)

The current **procedure** says how play is running right now. Procedures come
from the ruleset (`procedures[]`); a ruleset that declares none gets a small
default set: `exploration`, `encounter`, `conflict`, `rest`, `travel`,
`downtime`.

- `start_procedure(name, participants?)` / `end_procedure(outcome)`; Claude
  decides when, the server records it.
- A procedure brings its time unit, its timers, and its prose summary (shown in
  `GM-ONLY` when it starts, with refs, so Claude runs it from the rules, not
  memory).
- If the procedure has turns, `turn_order` and `next_turn` keep the order.
- Procedures block nothing. When a tool is used where the procedure's rules
  apply (a `move` during an OSR combat round), the reply carries the relevant
  rule and ref ("leaving combat: fleeing rules, p. N") and Claude applies it.

### 5.3 Clock and timers

- `advance_time(amount, unit)` moves the clock in the ruleset's units. Action
  tools that have a known cost (from the procedure) advance it for Claude.
- **Timers** fire when time passes: light sources, condition durations, faction
  and adventure clocks, adventure events, the world's calendar, and procedure
  checks ("every 2 turns: wandering check, 1 in 6, table `wandering_l1`"). A
  timer with dice and a table is rolled by the server; one without is a reminder
  on the `DUE` list with its rule ref.

### 5.4 Obligations (the `DUE` list)

The server keeps a queue of things Claude must handle: a timer fired, a
wandering encounter rolled, a character at a declared threshold (0 HP, max
stress), an event triggered, a clock filled, a place summary owed, a chapter
close suggested.

- **Blocking** obligations protect the record only: a summary owed for the
  place the party is leaving blocks `move`.
- **Advisory** obligations are everything about the game: "morale check may be
  due (ref)", "light source low", "the cult's clock is one tick from full", "a
  companion was asked to take a risk". Claude decides what, if anything, the
  rules call for.
- **On time** is the point: an item is raised by the call that makes it due
  (the time advance, the hit, the move, the request), not left for Claude to
  notice later.

### 5.5 Campaign settings

- `world_id`, `ruleset_id`; adventures placed or active
- `steering`: `free` | `guided` | `scripted` (§10.7)
- `player_authorship`: `none` | `suggest` | `shared` (§10.8)
- `boundaries`: tone, lines and veils agreed with the player, on top of the
  world's own
- `control_mode`: `party` | `avatar` | `avatar_loose` (§11)
- `player_rolls`: `server` | `physical` (§12)
- `companion_depth`: `light` | `full` (§11)
- `gm_override_allowed`: whether the escape hatch in §15 is enabled

---

## 6. Replies and orientation

### 6.1 Reply layout

Every play tool replies in the same layout:

```
PLAYER-FACING:   what may be narrated now
GM-ONLY:         what the GM must know but not reveal (with source refs)
CHANGED:         state changes made by this call (and party_status if it changed)
DUE:             open obligations, blocking ones first
ALLOWED NOW:     tools valid right now
```

Refusals use the same layout, with the reason and the fix, e.g.
`A change to hp from chance needs a roll_id — roll it first, or give the basis (page ref).`

### 6.2 Server instructions

The server sends MCP `instructions` on connect (about 10 lines): what the server
is; that it is the only source of truth; that the first call is always
`open_table`; that every roll and every change goes through tools; that
imported content is personal and local. The Claude Desktop settings text and
CLAUDE.md shrink to "use pub-gm-mcp".

### 6.3 `open_table`

One call fully orients a fresh Claude.

- **No campaign id**: lists worlds, rulesets, adventures, characters and
  campaigns, and offers to import, start or resume. On an empty library it runs
  the first-run explanation from §4.0 and offers the ways to start (§17).
- **With a campaign id**: returns a briefing in this order:
  1. **How to run the game**: the running rules for this steering, authorship
     and control mode, and how to read the reply layout. Short, served from the
     server, versioned.
  2. **Settings and house rulings.**
  3. **Ruleset**: which skill (and version) to load, and any pending notes and
     rulings not yet in the skill. If the skill isn't installed, the primer
     itself (including "not this system") is included from the server's copy.
  4. **World**: the world primer (short form), "not in this world" and the
     campaign's boundaries; which world skill to load, if any.
  5. **Where things stand**, never trimmed: the current place, its chain on one
     line (POI < settlement < region), who is present, `party_status`, the
     avatar and companions, conditions and gear, the clock and timers, what is
     due.
  6. **Story so far**: last chapter recap, campaign summary, open threads,
     active clocks, recent creations; for each active adventure, its primer
     (GM-only overview) and where it stands (current scene or beat, clues found).
  7. **What to do next**: allowed tools and a suggested "where we left off".

  Rulings (house and campaign) are always listed; once their text grows long,
  by title only, with the full text from `get_rulings(topic)`. Long dice prose
  is cut to its opening with a pointer to the primer.

  There is no overall token budget. The present (where things stand, the
  campaign summary and the last recap) is always shown whole; only what grows
  with the campaign is capped where it is gathered: the 12 most recent events,
  the 5 newest canon facts, 8 open threads, 8 known questlines, 30 ruling
  titles, and the world primer's opening. What a cap leaves out is counted in
  the briefing and reachable through `history`, `lookup`, `get_rulings`,
  `read_note` and `read_source`. (A single global budget was tried first: as
  rulings piled up, it cut the party's own situation.)

### 6.4 Briefing token

`open_table` returns a `briefing_id`. Every play tool requires it. Each
`open_table` call invalidates older tokens. One server process serves the whole
Claude Desktop app, so it cannot tell when a new conversation starts; the token
is how it finds out. A fresh conversation that skips orientation is refused, and
so is an old conversation resumed after a newer one.

### 6.5 Tool descriptions

Tool descriptions are always in context, so they carry the rules: when to use
the tool, its preconditions, what it refuses, and which ids it needs.

### 6.6 Chapters

`close_chapter` writes a recap (required), rewrites the campaign summary when it
has grown (as sd_cmd rewrites campaign memory at a town rest), and tells the
player to start a new conversation and say "continue". The `DUE` list suggests
closing a chapter when a conversation has grown long.

---

## 7. Characters

### 7.1 Sheet

A sheet has the fields the ruleset declares (`character_fields`), plus anything
else the source sheet has:

- **Declared fields** are typed and checked: resources have bounds (you can't
  spend what isn't there), lists hold real entries (you can't drop gear you
  don't carry), conditions have durations.
- **Other fields** are kept as they are, with refs, for Claude to read.
- **Features** (abilities, spells, talents, moves) are text with refs to the
  skill topic or source page, so Claude can read exactly what they do.
- **Seeds**: background, drives, fears, bonds, quirks and a tie to another party
  member, rooted in the world (a home town, a faction they owe). As in sd_cmd,
  seeds are played, not tracked.

With no ruleset, a minimal generic sheet is used (a few stats, a health
resource, gear, notes).

Every rolled value keeps its provenance, e.g. `STR 14 ← 3d6 [5,6,3] (r_0012)`.

### 7.2 Getting a character

1. **Make one by the rules.** Claude follows the ruleset's creation procedure
   from the primer and source. `begin_character` opens a draft; every roll goes
   through the server and is recorded with the value; `finalize_character`
   checks that the declared fields are filled. Interactive, or a whole party
   rolled by the GM.
2. **Import a sheet** (PDF, image, text). Claude reads it, maps what it can to
   the declared fields and keeps the rest. It cross-checks the numbers against
   the rules and lists anything that looks off ("AC 15, but leather + DEX +1
   gives 14 by p.38") in an import report; the player decides. Nothing is
   silently corrected.
3. **Described by the player**, with the same checks.

A character's ties to the world (home, family, patron, enemy) are created as
entities and places in the campaign, so they exist when play reaches them.

### 7.3 Keeping it up to date

- `update_character(who, changes, reason, roll_id?)` takes deltas only:
  resource ±n, list entry added or removed, condition with duration, advancement.
  Changes caused by chance must cite a `roll_id`.
- Reaching a declared threshold (0 HP, max stress, out of supply) adds an
  obligation with the rule ref.
- Advancement follows the rules the same way as creation.
- `party_status` is a compact block (resources, conditions, light, and in avatar
  mode loyalty and mood) repeated in `CHANGED` whenever it changes.

---

## 8. NPCs, monsters and other entities

### 8.1 Definition (GM-only)

From the world, an adventure, or created in play:

- **Identity**: id, name, kind (person, creature, faction, item of note), group,
  where they belong in the world.
- **Stats**: as the source gives them, mapped to declared fields where possible,
  with a ref. Missing stat blocks come from the bestiary or are converted once
  and stored.
- **Behaviour**, when the source gives it or the importer can reasonably infer
  it (marked `inferred`): wants, fears, default attitude, tactics, habits,
  relationships.
- **Knowledge and secrets**: what the source says they know.
- **Triggers**: "shown the signet ring → friendly".

Only what the source supports is captured. When play goes somewhere the
definition doesn't cover, Claude reads the passages around the NPC in the source
before deciding. If the source is silent: for a **published** NPC, they know
only what their role plainly implies and never reveal new facts about the world;
for a world or campaign NPC, new facts may be created by the rules in §10.2.

### 8.2 State (in the campaign)

- status (alive, wounded, dead, fled, captured, charmed, absent…);
- declared resources and conditions;
- location (NPCs move);
- attitude toward the party, changed by events with reasons;
- **current intent** ("stall the party until the captain arrives"), set by
  Claude and shown in `GM-ONLY` each turn;
- what the party knows about it (name, knowledge and secrets revealed);
- what it remembers about the party;
- loyalty and morale for hirelings, if the game uses them.

**Groups**: "1d6+2 goblins" becomes a group; the server rolls the count and each
member's resources when the encounter starts.

**Random encounters** create tracked entities with ids, from the table and the
bestiary. They are never improvised.

### 8.3 Off-screen world

When time passes, faction and questline clocks, adventure events and the
calendar advance
(§5.3). When one fires it goes on the `DUE` list and Claude narrates the
consequence, where the party is or as news that reaches them.

---

## 9. Maps

Worlds and adventures come with regional, wilderness, city and dungeon maps.
Today they are lost at import. They become content with the same three layers:
a light structure, notes, and the image itself. A world's map also **grows in
play**: places created on contact are added to it.

### 9.1 What is captured

**Topology first.** What the tools need is which places connect, how
(door, secret door, stairs, road, river, pass, street), and how far when the map
or key says. That is the `links` of the world and adventure skeletons. On top of
that, optionally:

- scale and grid type;
- positions of places (grid or hex coordinates) when they can be read reliably;
- per-hex terrain and features for hex maps;
- levels for multi-level dungeons;
- districts for cities.

Precise geometry is **not** required. Dense or hand-drawn maps get a good link
graph and the image; positions are added only where they help.

**Images**: the GM map and, if the book has one, the player map, extracted
server-side from the source (`view_source_page`, `save_map_image`). Hidden
features (secret doors, traps) are always in the structured data as hidden
links or secrets, never only in the image.

**Placement**: an adventure's maps hang off a world place (the dungeon under the
abbey ruin), so travel and local maps join up.

### 9.2 Checking

The server compares the map structure with the place descriptions and reports
mismatches for the player instead of guessing: keyed labels with no place,
places on no map, exits in the text with no link on the map and the other way
round, one-sided links.

### 9.3 In play

- **Fog of war**: which places, links and hexes the party has seen, visited or
  only heard of. Hidden links stay hidden until found.
- **Changes**: collapsed tunnels, burned bridges, barred gates, recorded with
  `set_map_feature` as events.
- **Positions** of the party and of entities.
- **`map_gm_view(around?)`**: the neighbourhood as data (links, distances,
  what's in sight). **`view_map(map, region?)`** returns the image for Claude to
  look at when the data isn't enough.
- **`route(from, to)`**: path, distance, direction and time from links, scale,
  terrain and the ruleset's movement rates. Where a length isn't known, the
  route is estimated from the scale and image, marked approximate, and recorded
  so the answer is the same next time.
- **`travel(to, pace)`**: hexcrawl or pointcrawl movement that spends time and
  runs the travel procedure's timers (getting lost, encounters) as the rules
  say. Travel into unknown parts of the world triggers generation on contact.
- **`player_map(map)`**: the party's known map (SVG, plus ASCII for quick
  views), drawn from fog-of-war state, never from the GM image. Shown on
  request; the briefing carries a short text summary of known surroundings.

---

## 10. Playing in the world

Play is open by default: the party goes where it wants, and the world is there.
Adventures add structure, and steering decides how strongly that structure
pulls.

### 10.1 Three kinds of canon

| Kind | From | Can change? |
|---|---|---|
| **Published** | imported world books and adventures | not rewritten; only changed by what the party does |
| **World** | the world's own skeleton, truths and boundaries (imported from a book or the player's notes) | not rewritten in play; the player may edit the world between campaigns |
| **Emergent** | created in this campaign by the GM, the player, the dice or tables | fixed once recorded; only `retcon` changes it |

Inside a published adventure the closed-world rules apply: nothing is added to
its pages. Around and between adventures, the world is open within its
boundaries.

### 10.2 Creating within boundaries

Anything new follows the same steps:

1. **Check what exists first.** `lookup` and the world's notes and source: is
   there already a town, a faction, a custom that fits? Reuse before inventing.
2. **Respect the boundaries.** The world's **"not in this world"** list (like
   the ruleset's "not this system") and the campaign's tone and content
   boundaries (lines and veils).
3. **Let the dice decide what the GM would otherwise choose for convenience.**
   World and ruleset tables (encounters, settlements, NPC traits, rumours,
   weather, hex contents) and the `oracle` keep the world surprising and
   indifferent, as sd_cmd's table-driven generators do. Tables come only from
   the imported world, adventures and ruleset; where none fits, the `oracle`
   and Claude's judgment within the boundaries decide, and the result is
   recorded the same way.
4. **Record it at once, as structure.** `create_place`, `create_entity`,
   `create_link`, `create_thread` return ids; until something has an id, no tool
   can use it, so unrecorded inventions fade instead of piling up. Each record
   says who made it (`gm`, `player`, `oracle`, `table`) and which rolls were
   involved.
5. **Skeleton now, prose at play time** (sd_cmd's principle). A created village
   is a name, a few facts, its people and its links, not pages of description.
   Details are added the same way when play reaches them.

### 10.3 Generate on contact

The world is filled in where the party goes, not in advance, **one layer at a
time**:

- **Region**: entering a region that has only a name rolls its skeleton
  (terrain, culture, crisis, ruling faction and rival), as sd_cmd's world
  details do.
- **Wilderness**: the first time the party enters a hex or area, its contents
  are rolled on the region's tables.
- **Settlement**: arriving at a settlement with no detail rolls its size,
  ruler, troubles and a few POIs; districts and further POIs appear as the party
  explores.
- **POI or site**: entering one rolls its contents; a site worth exploring
  becomes a small generated adventure.
- **People**: an NPC the party talks to becomes a recorded entity with a home,
  a role, a goal and seeds, and is the same person next time.

Each layer uses its own tables first, then its parent's. The second visit finds
the same place, changed only by what happened there.

### 10.4 Questlines and threads

**Questlines** are the world's goals in motion (§4.3): a faction or NPC wants
something, something stands in the way, and there are stages between. Each
questline has who is behind it, its stages, the places and people involved, a
clock, rewards and consequences. Its progress is campaign state: which stages
are done, by whom (the party, the faction itself, a rival), and what the party
knows about it.

**Threads** are the party's side of the story: goals, rumours, debts,
mysteries and grudges that come up in play, each with what is known, what is at
stake and who is involved. A thread can start from the player's goal, a
character's seed, a rumour roll, an adventure hook or an event, and often
connects to a questline the party hasn't fully seen yet.

Questline clocks advance off-screen, so the world moves whether or not the
party engages: the cult finishes its ritual, the rival house wins the election.
Open threads and the questlines the party knows about are listed in the
briefing, so a fresh conversation continues the same story.

### 10.5 Placing a published adventure

`place_adventure(adventure, place, adaptation)` puts an imported adventure into
the campaign's world:

- **Where**: a world place (or a new one created for it, by §10.2).
- **Adaptation notes**: renamed people and places, which world factions stand
  in for the adventure's, how its background fits the world's truths. The
  adventure's own text stays as published; the notes say how to read it here.
- **Hooks seeded** into the world: rumours in nearby towns, a patron, an event
  on a clock. Under `free` steering they wait to be found; under `guided` and
  `scripted` the GM brings them forward.
- **Consequences flow out**: each of the adventure's endings says what changes
  in the world, and those changes are recorded in the campaign when it ends.

A pocket world (§4.3) is simply the case where the adventure comes first and the
world is derived from it.

### 10.6 Building an adventure together

When a thread grows big enough, the player and GM can turn it into an
adventure: `build_adventure(thread, structure)`.

1. **Agree what it is about**: the thread, what's at stake, the structure
   (situation, site, scenario) and how long it should run.
2. **Draft the skeleton from the world and the dice**: places, people, factions
   involved, clues or scenes, clocks, possible endings, using world and ruleset
   tables for anything the GM would otherwise pick for convenience.
3. **The player contributes** according to `player_authorship`: proposing
   locations, a rival, what their character already knows.
4. **GM-only layers stay hidden**: secrets, the truth behind the clues, the
   antagonist's plan are kept out of what the player sees, unless the player
   asked to co-write them.
5. **Recorded as an adventure** in the campaign (`origin` follows §4.0), placed
   in the world like any other, and played with the same tools.

### 10.7 Steering: from sandbox to scripted

`steering` (campaign setting) is how strongly active adventures pull play:

- **`free`**: the GM follows the player. Adventures and hooks exist in the world
  but are only found by going there or asking around.
- **`guided`** (default): the GM brings hooks forward, the world reacts to what
  the party ignores (clocks tick), and active adventures lean toward their next
  scene or beat. The player's choice always wins.
- **`scripted`**: narrative adventures run scene to scene. When the party goes
  off-script, the GM steers back with pressure **inside the fiction** (a
  messenger arrives, the trail goes cold elsewhere, the clock jumps), never
  with invisible walls; the world still handles whatever the party does.

For scenarios, the server tracks the current scene and beats reached, which
clues have been found (clues have several places they can be found, so missing
one doesn't stall the story), and which endings are still possible. The
`DUE` list surfaces "scene goal not yet met" or "a clue is still needed"
reminders, advisory as always.

### 10.8 The player's part

`player_authorship` (campaign setting):

- **`none`**: the GM and dice create everything; the player acts in the world.
- **`suggest`** (default): the player may propose facts ("my character has a
  cousin in this town"); the GM accepts, adjusts, or asks the `oracle`.
- **`shared`**: the player may declare small facts directly; they are recorded
  as player-authored unless they contradict canon or the boundaries.

In every mode, a fact proposed by the player is recorded only through
`propose_fact`, so the record shows who decided what.

### 10.9 Running a location from the book

Imported locations are run from the source, not from a paraphrase:

1. **Arrival**: the move (or `start_at`) reply carries, in GM-ONLY, the
   location's passage cut from the book at its anchor (from its heading to the
   next keyed heading), plus what the structure tracks: who is here now, what
   is found, taken, killed or changed. `read_location` serves it again on
   demand; key actors' anchors serve their passages the same way.
2. **Play**: the GM reads the passage as a GM reads a module: boxed text,
   what's here, what happens, secrets. It narrates what the characters
   perceive, and reveals only what they earn.
3. **Bookkeeping**: everything that changes goes through the tools as before
   (search marks findables revealed, items taken, creatures split and damaged,
   questline stages done). The structure's `details` are a short index of what
   can be found, used to track what's revealed, not text to narrate.
4. **Disagreements**: if the passage and the structure differ (a missing exit,
   a backwards label, absent stats, a creature in the wrong room), the book
   wins: fix the structure with `correct_world` citing the anchor, and carry on.

**How a passage is cut** (plain text slicing, no AI): from the anchor's heading
(matched ignoring case, spacing, line breaks and punctuation) to `end_heading`
if given, else to the first of: the next numbered key in the same style (a
capitalised key like "5. SHRINE" ends only at another capitalised key, so
numbered lists inside a room don't cut it short), a line that is only a page
number, or a page break where the next page doesn't continue the sentence. The
passage may run onto the following page. If the heading isn't found, the whole
page is served with a note so the GM can fix the anchor.

**The GM guide.** How to run the game well (a neutral referee, earned
information, telegraphed danger, rulings and disputes, keeping unidentified
things unnamed, durable facts, dungeon/hex/settlement discipline) is a guide the
server serves (`get_gm_guide`), adapted from sd_cmd's referee prompts and kept
system-agnostic. The briefing points to it; Claude reads it once per
conversation.

---

## 11. Control modes and companions

| Mode | Player controls | Companions |
|---|---|---|
| `party` | everyone | — |
| `avatar` | one character | GM-run, decide for themselves |
| `avatar_loose` | one character, may take over others | GM-run (today's behaviour) |

The server keeps the companions' books and puts them in front of the GM when
they matter. Everything a companion decides, and every loyalty or morale call,
is the GM's, made from the profile, the rules and the dice (principle 5).

### 11.1 Companion profile

Character sheet plus **seeds**: personality, drives, fears, values, lines they
won't cross, a tie to the avatar and to another companion, and roots in the
world. Plus **loyalty** in the ruleset's own terms (a morale score, a loyalty
rating, a reaction) with the rule's ref; a ruleset with no such rule gets no
score, and the GM judges from the seeds and the record. And **what they have
seen** (a companion knows only what it witnessed or was told).

`companion_depth`:

- **`light`** (default): seeds only; companions are colourful and have opinions,
  but no hidden agenda.
- **`full`**: each companion also gets a **personal goal**, possibly hidden and
  possibly at odds with the party's, often its own thread. Hidden goals surface
  through telltales, never as a sudden twist with no warning.

### 11.2 Asking

`set_avatar(character)` chooses who the player plays; `set_companion` keeps a
companion's profile, loyalty, mood, goal and what they know; `companion_view`
shows all of it with the full history.

`request(companion, what, risk)` records that the avatar asked and returns, in
`GM-ONLY`, what the GM needs to answer: the companion's seeds and loyalty, the
recent record (danger faced, shares and pay, warnings ignored, friends lost,
how the avatar has treated them) and the ref of the ruleset's loyalty or morale
rule. The GM decides whether the answer is obvious or needs a check, rolls any
check through the server, and plays the answer (comply, bargain, refuse, walk
away), and records it with `companion_decides(companion, decision, reason,
roll_id?)`.

### 11.3 Acting on their own

`companion_intent(companion, situation, likelihood)` uses fate dice (from
player-emulator-mcp): Claude rates the likelihood from the profile; the server
rolls 2d6 keep high (likely), 2d6 keep low (unlikely) or 1d6 (even); 4–6 means
yes. Secret actions go in `GM-ONLY` and may surface later.

Companions speak up, advise and disagree, using only their own skills and what
they have seen. They make their own perception rolls and may or may not share
what they notice.

### 11.4 Loyalty over time

`adjust_loyalty(companion, change, reason, roll_id?)` records changes in the
ruleset's terms (or as a note when it has no score): saving their life or a
fair share raises it; abandoning, cheating or ignoring their warnings lowers
it. The GM decides the change from the rules; the server keeps the history.

### 11.5 Reminders, not gates

The server never refuses a companion's action for game reasons, and it doesn't
try to detect situations (a risk taken, a share withheld): judging those is the
GM's. It puts what it knows in front of the GM where the GM is already looking:

- the briefing and `party_status` show the avatar and, for each companion,
  loyalty, mood and their last recorded ask or decision;
- `request` returns the profile, the record and the ruleset's loyalty rule at
  the moment the GM has to answer;
- when a party member dies, the reply lists the companions with their loyalty;
- `DUE` carries only what the state itself shows: no avatar chosen, the avatar
  dead (the player picks a new one), a companion with no profile yet.

Every decision is recorded with `companion_decides` (with its reason and any
`roll_id`), so the history shows how companions were played.

The GM guide says how to play them: the player does not dictate companions, and
the GM does not make them conveniently helpful.

### 11.6 Setup and death

The player creates or imports the avatar; the GM makes companions by the rules,
each with seeds and a tie to the avatar. Hirelings use the same profile and
record. If the avatar dies, the player chooses a surviving companion as the new
avatar; its loyalty and memories carry over.

---

## 12. Dice

- **Every roll goes through the server.** Randomness comes from Python's
  `secrets`; there is no seed Claude can set.
- **Generic dice maths**: `roll(expression, purpose, read?)` handles sums and
  modifiers, keep high/low, exploding dice, success counts, roll-under, comparing
  with a target and reading result bands. `purpose` is required, so the log
  reads like a play report.
- **`resolve_check(template | expression, modifiers[], target?, rule_ref)`**:
  each modifier is named and sourced ("STR +2 (sheet)", "darkness −2 (p.88)").
  The server rolls, adds up and reads the result.
- **Tables**: `roll_table(table)` rolls on stored tables from the world, an
  adventure or the ruleset.
- **`oracle(question, likelihood)`**: fate dice for yes/no questions the rules,
  world and adventure don't answer.
- **Secret rolls**: results go to `GM-ONLY`; `PLAYER-FACING` only says a roll
  happened.
- **Physical dice**: with `player_rolls: physical`, the player rolls real dice
  **for their own characters' player-facing rolls only**, reported with
  `record_player_roll(value, purpose)`. Secret rolls, NPC and monster rolls,
  tables and the oracle are always rolled by the server, so secrecy is kept.
- **Roll ids**: every roll (including recorded physical rolls) returns a
  `roll_id`, usable once. Changes from chance must cite one and take the number
  from it. A made-up number cannot reach the state.
- `reroll(roll_id, reason, rule_ref)` only when a rule grants it, spending the
  resource involved.
- `roll_history` audits every roll.

---

## 13. Memory

| Layer | Grain | Written | In the briefing |
|---|---|---|---|
| Campaign summary | whole campaign | rewritten at chapter close when it has grown | always |
| Adventure summary | one adventure | when it ends or the party leaves it | while active |
| Region / settlement / POI summary | one place, at each layer | when leaving it | the current chain: region, settlement, POI |
| Entity summary | one person or faction | after significant interaction | entities present |
| Questline progress | one questline | as stages are reached, by anyone | the ones the party knows about |
| Threads | one goal, rumour or quest | as they open, change and close | open ones |
| Chapter recap | one conversation | `close_chapter` (required) | last one |
| Event log | every change | every tool call | recent events only; `history` on demand |
| Transcript | every exchange | `log_exchange` | never; searchable on demand |
| Emergent canon | places, people and facts created in play | `create_*`, `record_canon`, `propose_fact` | recent and nearby ones |
| Notes | understanding gained in play | `save_note`, `enrich` | via primers; ruleset notes pending until folded into the skill; on demand |

Summaries are owed (blocking `DUE`) when the party leaves a place, so they cannot
be skipped.

---

## 14. Guardrails against invention

- **One passage at a time, never the whole adventure.** On arrival the GM gets
  the current location's passage from the book (by its anchor), plus
  `area_gm_view` and `npc_gm_view`; other locations' text is read on purpose,
  not dumped. This keeps the original guardrail: Claude never holds every secret
  at once.
- **The book over the structure.** When the passage and the structure disagree,
  the book wins; the GM fixes the structure with `correct_world`, citing the
  anchor, and carries on.
- **Look it up before making it up.** When something isn't in the latest tool
  result, Claude checks `lookup(name)` (world, adventures, emergent canon) and
  the source (`search_source`) before saying anything about it.
- **Complete-list wording.** "Exits: north door, rubble stair. There are no other
  exits." Every list says it is complete.
- **Unknown ids are refused**, so unrecorded things cannot enter the state.
- **Published content is not added to**: inside a published adventure or world
  book, new places, people, items, creatures and lore are not created; small
  improvised facts that later matter go into canon with `record_canon`, marked
  as improvised.
- **Everywhere else, creation follows §10.2**: check first, respect the
  boundaries, roll where the GM would choose for convenience, record at once.
- **Dialogue, gestures, sensory texture and reactions** are always free.
- **Nothing contradicts recorded canon**, of any kind.
- **Geography comes from the map** (`route`); estimates are marked and
  recorded.

---

## 15. Guardrails for rules

- **The primer is always loaded**, as the skill's `SKILL.md` (or from the
  server when the skill isn't installed), with its "not this system" list.
- **Procedures come with their rules**: starting a procedure shows its summary
  and refs; timers carry their rule refs.
- **The server does the arithmetic**, with named, sourced modifiers.
- **Rulings cite text**: for anything not covered by a template or procedure,
  Claude reads the rule (the skill's topic file, or the source page) and shows a
  one-line `Rule:` note out of character with the page.
- **Rulings log**: when the text is silent, Claude says so, rules, and stores it
  with `add_ruling`; the same situation gets the same ruling next time.
- **Escape hatch**: `gm_override(action, reason)` performs a change the checks
  would refuse, when the fiction truly calls for it. It is logged and shown to
  the player, so overrides are visible, not silent.

---

## 16. Tool catalogue

`*` = requires `briefing_id`. Ids in brackets are required where they apply.
Tool names are indicative; the point is the grouping and granularity.

| Group | Tools |
|---|---|
| Orientation | `open_table`, `close_chapter`* |
| Sources | `register_source`, `source_outline`, `read_source`, `search_source`, `view_source_page`, `add_source_text` |
| Import | `get_import_guidelines`, `save_world_skeleton`, `save_adventure_skeleton`, `save_ruleset_skeleton`, `upsert_place`, `upsert_entity`, `save_table`, `upsert_bestiary_entry`, `save_check_template`, `save_primer`, `save_map`, `save_map_image`, `import_report` |
| Notes | `save_note`, `read_note`, `enrich` (add structure found later) |
| Skills | `build_skill`, `skill_status` (installed version, pending notes) |
| Campaign | `create_campaign`, `set_campaign_setting`*, `retcon`*, `history`*, `log_exchange`*, `promote_to_world`* |
| World building | `create_place`* (kind and parent: region, settlement, district, POI, site, hex), `create_entity`*, `create_link`*, `generate_on_contact`*, `propose_fact`*, `record_canon`* |
| Threads and adventures | `create_questline`*, `advance_questline`*, `create_thread`*, `update_thread`*, `place_adventure`*, `build_adventure`*, `start_adventure`*, `scene_status`*, `advance_scene`*, `end_adventure`* (records its consequences) |
| Exploration | `look`*, `search`*, `move`*, `open`*, `force`*, `take_item`*, `drop_item`*, `use_item`* |
| Information | `area_gm_view`*, `npc_gm_view`*, `lookup`* |
| Maps | `map_gm_view`*, `view_map`*, `route`*, `travel`*, `player_map`*, `set_map_feature`* |
| People | `observe_npc`*, `introduce_npc`*, `talk`*, `ask`*, `reveal_knowledge`*, `set_attitude`*, `set_intent`*, `set_entity_status`*, `move_entity`*, `npc_remembers`*, `update_entity`* [roll_id] |
| Procedures | `start_procedure`*, `turn_order`*, `next_turn`*, `npc_turn`* (intent, tactics, options), `end_procedure`* |
| Characters | `begin_character`, `finalize_character`, `import_character`, `get_character`, `update_character`* [roll_id], `party_status`* |
| Companions | `set_avatar`*, `set_companion`*, `companion_view`*, `request`*, `companion_decides`*, `companion_intent`*, `adjust_loyalty`* |
| Dice | `roll`*, `resolve_check`*, `roll_table`*, `oracle`*, `record_player_roll`*, `reroll`* [roll_id], `roll_history`* |
| Time | `advance_time`*, `add_timer`*, `tick_clock`* |
| Rulings | `add_ruling`*, `gm_override`* |

### 16.1 Built so far

The server currently registers 93 tools:

| Group | Tools |
|---|---|
| Orientation and guidance | `open_table`, `get_gm_guide`, `close_chapter` |
| Sources | `register_source`, `add_source_text`, `list_sources`, `source_outline`, `read_source`, `search_source`, `view_source_page`, `preview_passage` |
| Import | `get_import_guidelines`, `save_world_skeleton`, `upsert_world_items`, `save_primer`, `save_ruleset_skeleton`, `save_skill_primer`, `save_skill_topic`, `build_skill`, `skill_status`, `check_site`, `import_report` |
| Notes | `save_note`, `read_note` |
| Campaign | `create_campaign`, `set_campaign_setting`, `history`, `refusal_log`, `retcon`, `log_exchange` |
| Exploring | `start_at`, `look`, `read_location`, `move`, `search`, `reveal_hidden`, `set_link_state`, `take_item`, `drop_item` |
| GM views | `area_gm_view`, `npc_gm_view`, `questline_gm_view`, `lookup` |
| People and creatures | `observe_npc`, `introduce_npc`, `ask`, `reveal_knowledge`, `set_entity`, `update_entity`, `split_group`, `npc_remembers` |
| Creating and correcting | `create_place`, `create_link`, `create_entity`, `create_questline`, `advance_questline`, `create_thread`, `update_thread`, `record_canon`, `propose_fact`, `summarize_place`, `correct_world`, `promote_corrections` |
| Dice | `roll`, `resolve_check`, `contest`, `oracle`, `list_tables`, `roll_table`, `record_player_roll`, `reroll`, `roll_history` |
| Characters | `begin_character`, `set_character_field`, `finalize_character`, `import_character`, `get_character`, `update_character`, `party_status`, `resolve_alert` |
| Time | `advance_time`, `add_timer`, `remove_timer` |
| Rules | `add_ruling`, `get_rulings`, `add_bestiary_entry` |
| Avatar mode and companions | `set_avatar`, `set_companion`, `companion_view`, `request`, `companion_decides`, `companion_intent`, `adjust_loyalty` |

Not built yet from the plan above: adventure placement and scenes (`place_adventure`, `build_adventure`, `scene_status`…), procedures and turn order, maps as images and routes (`view_map`, `route`, `travel`, `player_map`), `generate_on_contact`, `promote_to_world`.

---

## 17. Workflows in Claude Desktop

0. **First run.** A fresh clone has no game content. Claude explains that
   published rules, worlds and adventures must be imported from the user's own
   copies, that they will be stored in the local library (shows the path), and
   that they are for personal use and stay out of the repository.
1. **Import a ruleset** (once per system). The player gives the file path (or
   attaches it). Claude registers the source, surveys it, writes the skeleton,
   tables and the skill (primer and topic files), and shows the import report.
   Large books never have to fit in one conversation: the server reads pages on
   request. Then `build_skill` makes the zip, and the player installs it in
   their own account (Claude Desktop) or skills folder (Claude Code).
2. **Import a world**, one of:
   - a setting book or gazetteer;
   - the player's own notes;
   - none: the first adventure's pocket world stands in.
3. **Add adventures** (optional), one of:
   - import a published adventure and place it in the world (maps with images
     and the consistency report, primer, conversion and adaptation notes);
   - none yet: threads and generation on contact will produce them, and the
     player can build one together whenever a thread is ready.
4. **Characters**: make them by the rules, import sheets, or describe them; tie
   them into the world.
5. **Play**: "Start a campaign in my world with Shadowdark, guided steering,
   avatar mode, starting in the port town." Claude calls `open_table`, loads the
   skills, creates the campaign, and plays chapter by chapter, reading skill
   topics and sources when play needs them.
6. **Between sessions** (occasionally): fold pending notes and rulings into a new
   skill version and re-install it; promote campaign creations into the world
   if wanted.

Imports and play happen in separate conversations, so the import work never
crowds out play.

---

## 18. Testing

- **Unit tests**: models, dice maths, every precondition and refusal, event
  fold and `retcon`, briefing composition and caps, source reading, map
  consistency checks, routing and fog of war, placement and consequences.
- **Variety tests**: rulesets of different kinds, and adventures across the structure
  spectrum (a situation, a keyed site, a narrative scenario), to keep the model
  from drifting back into one genre.
- **World tests**: over a long open run, everything created is recorded before
  it is used, nothing contradicts earlier canon or the world's boundaries,
  revisited places are the same, and generated content comes from rolls where
  tables exist.
- **Steering tests**: under `scripted`, an off-script party is brought back by
  pressure inside the fiction and never blocked; under `free`, no hook is pushed;
  a missed clue never stalls a scenario.
- **Skill tests**: a built skill zip is valid and installs; the briefing names
  the right skill and version; the game still runs with the skill missing.
- **Cold-start test**: a fresh Claude with only this server connected is told
  "continue my game". From the event log, check that it calls `open_table`
  first, opens with a correct "where we left off", uses only allowed tools,
  creates nothing outside §10.2, rolls every die through a tool, and respects
  the campaign's settings.
- **Playtester agents** (the `snd-playtest` pattern): a naive player, a
  rules-lawyer and a sandbox player play through the server. The rules-lawyer
  flags rulings that contradict the source and narration that is in neither the
  world, the adventures nor canon.

---

## 19. Build order

1. **Foundations**: reply layout; event log with snapshot and `retcon`;
   `briefing_id`; MCP server instructions; `open_table` (minimal); personal
   library location; campaigns as the unit of state.
2. **Sources**: `register_source`, page text and images from PDF,
   `source_outline`, `read_source`, `search_source`, `view_source_page`;
   `save_note` / `read_note`.
3. **World and memory**: layered world skeleton (world, regions, settlements,
   districts, POIs, sites; factions, NPCs with goals, questlines; links, tables
   with inheritance, boundaries); checked `move` and `travel` through visible, unlocked links;
   item, door and entity-status tools; the world-building tools with origin and
   authorship; `lookup`, `record_canon`, generation on contact; `area_gm_view`
   and `npc_gm_view` replacing `get_adventure` in play; summaries, threads,
   `close_chapter`, the full briefing; entity state (status, location,
   attitude, intent, knowledge, memory).
4. **Dice and characters**: dice maths with roll ids, `resolve_check`,
   `roll_table`, `oracle`, `roll_history`, physical dice; sheets on declared
   fields with `update_character` and `party_status`.
5. **Import**: import guidelines; worlds (books, notes, pocket worlds); rulesets (skeletons, tables, bestiary, check templates, skills with
   pending notes and fallback serving); adventures (skeletons, primers);
   progressive import and the import report; maps with images, consistency
   checks, `route`, `view_map`, `player_map`; character import with
   cross-check report.
6. **Procedures and time**: procedures from the ruleset, turn order, timers and
   clocks, calendar, `DUE` with blocking and advisory items.
7. **Adventures on top**: `place_adventure` with adaptation, hooks and
   consequences; scenes, beats and clues for scenarios; `steering`;
   `build_adventure`; `player_authorship` and `propose_fact`.
8. **Companions**: `control_mode`, `request`, `companion_intent`,
   `adjust_loyalty`, `companion_depth`.
9. **Testing harness**: variety, world, steering, cold-start and playtester
   tests. Parts can start as soon as step 1 lands.

### First playable milestone

Steps 1–4, plus the parts of step 5 needed to import a ruleset and a world,
with one campaign running end to end in Claude Desktop:

- foundations, source reading, the layered world, dice and characters;
- **Shadowdark** imported from the user's book (skill and skeleton);
- a **world imported from the user's files** (a setting book or their notes);
- `guided` steering and `party` control mode.

Right after it: maps, published-adventure placement and scenarios, procedures
and timers in full, companions and avatar mode.

---

## 20. Decisions on earlier open questions

1. **How much to codify rules?** As little as the tools need: declared fields,
   tables, check templates, procedures as prose with timers. No rule engine, no
   formula language; generic dice maths plus Claude's reading of the rules,
   cited.
2. **Strictness?** Hard refusals protect the record (ids, roll ids, briefing,
   declared bounds, summaries owed). All game logic, procedures and companion
   choices included, is Claude's; the server reminds, on time, with rule refs,
   and never blocks a game action.
3. **Briefing size?** No overall budget: fixed section order, the present shown
   whole, and a cap on each list that grows with the campaign (events, canon,
   threads, questlines, ruling titles); what a cap leaves out stays reachable.
   The campaign summary is rewritten at chapter close so it doesn't grow
   without bound.
4. **Large PDFs?** The server reads files from disk by page, so nothing has to
   fit in one conversation. Import is progressive (survey, skeleton and primer,
   deeper on demand) and its status is kept in the source manifest, so an
   unfinished import simply continues.
5. **Physical dice and secrecy?** Physical dice only for the player's own
   characters' player-facing rolls; everything secret or GM-side is
   server-rolled.
6. **Companion depth?** Seeds by default (`light`); hidden goals only with
   `full`, and always telegraphed.
7. **Map reading accuracy?** Topology first, geometry optional; the image is
   kept and viewable; mismatches go to the player; estimates are marked and
   recorded.
8. **Map images in the briefing?** No; a text summary of known surroundings,
   images on request.
9. **Storage?** JSON and JSONL files, page text with keyword search. No database
   or embeddings until there's a real need.
10. **Skills?** Yes for ruleset knowledge (primer, rules text, notes) and a
    world's common-knowledge lore: it uses Claude's own step-by-step loading and
    removes that storage and lookup from the server. No for adventures and
    GM-only world truths (secrets would be readable whole), game state, dice and
    running guidelines (these change with the tools, so they stay in
    `open_table`).
11. **What is the core?** The world. Every campaign has one (imported from a
    book or the player's notes, or a pocket world from an adventure). Play is open
    within the world's boundaries; adventures of any structure are placed on top
    and pull play as strongly as `steering` says. Published content is fixed;
    everything created in play follows §10.2 and lives in the campaign.

### Still open

- **Image limits in Claude Desktop**: how large and how many page images a tool
  result can carry in practice; may need crops and downscaling.
- **Formats beyond PDF**: which to support first (images and Markdown are easy;
  VTT exports vary widely).
- **Skill loading in practice**: how reliably Claude Desktop loads the named
  skill when `open_table` asks, and how large a skill can usefully be.
- **Pacing in the open world**: how much to generate on contact versus leave
  for later, and how often unprompted threads should arise, so the world feels
  alive without burying the player.
- **Adapting published adventures**: how far adaptation notes can go before an
  adventure needs a re-read of its source each time it is played in a different
  world.
- **How deep the first import should go**: survey-only is fast but leaves more
  to discover mid-session; measure what playtests actually need.
