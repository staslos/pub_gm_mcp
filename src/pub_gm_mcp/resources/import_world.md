# Importing a world (or an adventure's world)

**Import structure, not prose.** The GM runs every location from the book's own text, served
one passage at a time from an **anchor** you record. So the import captures what the tools
need to keep the books and to find the right passage: key locations and how they connect,
key actors and what they want, goals, items worth taking, random tables. Don't copy room
descriptions, read-aloud text or NPC dialogue into the structure; anchor to them.

## What to import, and when
A big book (a setting, a campaign, a hexcrawl full of dungeons) is not imported in one go.
1. **First pass, the frame:** the world level (truths, boundaries, peoples), the regions,
   the starting settlement or area, factions and key NPCs with their goals, questlines, the
   region's encounter tables, the hex layer of the starting region if there is one, and every
   site as a **shallow** place: name, one-line `at_a_glance`, `summary`, `refs` to its pages,
   placed in its hex. Then a primer.
2. **On demand, one dungeon or region at a time:** when the party heads for a site (or the
   player asks), import that site in full; when they head into another region, import its
   hexes. A site with no rooms is flagged to the GM as "not imported yet" when the party
   arrives, so nothing is silently empty.
3. **A dungeon, in this order:** survey its pages and map → its rooms, each anchored to its
   heading (check with `preview_passage`) → links from the map and each room's text ("Access
   to …", doors, stairs, secret ways), labelled from both sides → actors and loot → its goal
   (summary and a questline) → `check_site` → fix what it reports → `import_report`.

## Anchors
Every key location and key actor gets
`anchor: {"ref": "src:<source_id>#p13", "heading": "5. SHRINE"}`:
- `ref`: the PDF page (or range) where its text starts, as `read_source` numbers pages.
- `heading`: the heading its text starts at, exactly as printed (case and spacing don't
  matter). The server cuts the passage from that heading to the next numbered heading
  ("6. …"), so a numbered key works on its own. If the passage ends at something else, add
  `end_heading`.
- Check anchors with `preview_passage(ref, heading)`: it returns exactly the text the GM
  will get. If it runs on into the next location, add `end_heading`.

## Layers
```
world        truths (GM-only facts), common_knowledge, boundaries, peoples, calendar
 region      one-line summary: terrain, culture, current crisis, ruling faction
  settlement one-line summary; districts and POIs that matter (tavern, temple, gate…)
  site       ruins, dungeons, lairs, shrines, landmarks (adventures attach here)
   area      a keyed room or location inside a site
  hex        for hex maps
factions     entities of kind "faction": wants, means, obstacle, relationships, clock
key actors   entities ("person", "creature"): where they are, faction, role, goal, stats
questlines   goals in motion: owner, goal, obstacle, stages, places, people
tables       random tables the server rolls on, with scope (the place they belong to)
```
Not everything printed needs an entry. Key locations (anywhere the party can go or that the
book keys) and key actors (anyone with a name, a goal, stats or a role in a questline) do.

## Places
`{id, name, kind, parent, at_a_glance, details[], hidden, closed, tags, anchor, refs}`
- `at_a_glance`: **one short line** of what anyone arriving notices ("A filthy mess hall with
  a barred door"). Player-facing: no numbers, DCs, names of other rooms or secrets.
- `details`: a short **index of findable things**, one per entry, each naming what you'd
  examine ("Table: graffiti and a tankard"), so the server can track what's been found and a
  focused search can match it. Not prose; the book has the prose.
- `summary`: GM-only, one or two lines (for sites: the danger level if the book gives one, and
  what "completing" it means).
- `hidden: true` for places that must be found; `closed: true` on a published site (nothing
  is added inside it in play except encounters and consequences).

## Links
`{id, a, b, kind, label, label_b, hidden, locked, one_way, length, refs}`: doors, passages,
stairs, roads, rivers, overland routes. `label` is how it looks from `a`, `label_b` from `b`
("door north to a dark hall" / "door south"). Labels never name the destination or its key
number. A dungeon's rooms (`area`) are only reached through links: link the site to its
entrance room. Containment (a POI inside a settlement, a site inside a hex) needs no link.

## Key actors, creatures and items
- People and creatures: `home` (where they are), `faction`, `role`, `goal`, `stats` as an
  object (`{"ac": 12, "hp": 5, "atk": "…", "count": "d4+1"}` — `count` for groups),
  `first_impression` (one line, player-facing), `anchor`. Knowledge and secrets can stay in the
  book; add them only when they drive a questline.
- Items worth taking: an `item` entity at its place, with a short `first_impression` ("a
  bone-white wand"), `hidden` when it must be found, and `stats` if it has mechanics. Coins
  aren't items: leave them in the book.
- Refs to another book's pages (a monster on "SD p.232"): convert to that book's `src:` ref
  if it is registered (printed and PDF pages often differ; check with `source_outline`).

## Hexcrawls
Each hex is a place of kind `hex` under its region (id from the map's number, e.g.
`hex_0108`), terrain in `tags` (`terrain:forest`) and a one-line `at_a_glance`. Link
neighbouring hexes (`kind` "overland", `length` the hex size) with `label`/`label_b` as seen
from each side. Sites sit inside their hex (`parent` = the hex). "Flex" sites the book lets
the GM place stay under the region with a note. Region encounter tables get `scope` = the
region.

## Boundaries and primer
- `boundaries.not_in_world`, `tone`, `technology_and_magic`: these guard everything created
  in play.
- `save_primer("worlds", world_id, text)`: what's really going on, the factions and their
  goals, the tone, how the author means it to be run, likely openings. Half a page to a page.
- A **pocket world** (`pocket: true`) is derived from a single adventure's background when the
  user has no setting. Keep it small.

## Saving
`save_world_skeleton(skeleton={...})` for the top layers, then
`upsert_world_items(world_id, places, links, entities, questlines, tables)` (replaced by id;
the whole world is checked each time). Ids are unique across places, links, entities,
questlines and tables together. Factions before their members.

## Check your work
Run `check_site(world_id, site_id, ruleset_id)` on every dungeon you import, and fix what it
reports before play:
- every keyed room has an anchor whose passage is found and doesn't run on into the next room;
- every room can be reached from an entrance, and the ones behind hidden or locked ways are
  the ones the book puts there;
- every link is labelled from both sides, and no label names a room or its number;
- every creature has numbers, its own or from the ruleset's bestiary (if one is missing from
  the bestiary, it was probably missed when the rulebook was imported: check the rulebook);
- loot is items and coins are not; the site has a summary and a questline goal.
For the map, read it at a readable size (`view_source_page` with `crop`), room by room, and
compare it with each room's text. Where the map and the text can't settle something, say so in
the import report: the GM will settle it in play.

## Good enough, then play
Don't chase perfection: the GM checks each location against its passage during play and fixes
the structure with `correct_world`. End with `import_report` (captured, left for later,
uncertain, questions).
