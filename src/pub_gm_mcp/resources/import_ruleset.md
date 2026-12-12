# Importing a ruleset

A ruleset becomes two things from the same reading:
- **the skeleton** (server): what the tools need to check, roll and keep the books;
- **the skill** (prose): the rules as you will read them during play.

Codify as little as possible. There is no rule engine: the server does dice maths; you apply
the rules, citing them.

## 1. Skeleton: `save_ruleset_skeleton`
Pass everything as one object: `save_ruleset_skeleton(skeleton={...})`. `creation_summary`
and `dice` are single strings; bestiary `stats` is an object (`{"ac": 13, "hp": 4, …}`);
ids must be unique across check templates, procedures, tables and bestiary together.
```
id, name, edition, origin, source, licence
terms            {"HP": "hit points", "turn": "10-minute exploration turn", …}
dice             prose: how results are read in this game (roll over/under, bands, pools)
check_templates  [{id, name, expression, read, modifiers_hint, ref}]
                 e.g. {id: "stat_check", expression: "d20", read: {compare: ">="},
                       modifiers_hint: "stat modifier + talents", ref: "src:…#p30"}
                 bands example: read: {bands: [{max: 6, label: "miss"},
                                               {max: 9, label: "weak hit"}, {label: "strong hit"}]}
character_fields [{name, type: stat|resource|number|list|text, min, max, max_field,
                   required, threshold, note}]
                 e.g. hp: resource, min 0, max_field hp_max, threshold 0,
                      note "at 0 HP: dying rules, src:…#p88"
creation_summary how characters are made, step by step, with refs
time_units       ["round", "turn (10 min)", "watch", "day"]
procedures       [{id, name, when, summary, time_unit, blocks, timers, refs}]
                 named ways play runs: combat round, dungeon turn, travel, downtime…
conditions       [{name, summary, ref}]
tables           [{id, name, dice, entries: [{min, max, result}], refs}]  (rolled by the server)
bestiary         [{id, name, stats, ref}]  EVERY creature stat block in the book, stats as
                 an object (ac, hp, atk, mv, ability modifiers, al, lv, talents as short
                 text), ref to its page. Creatures in worlds take their numbers from here
                 by name, so a missing entry means a creature with no numbers in play.
```
Only declare what the tools need. Field names and terms are the game's own. The bestiary is
the exception to "as little as possible": capture all of it, a few pages at a time, and
spot-check entries against their pages.

## 2. The skill
- `save_skill_primer(ruleset_id, description, text)`: the **primer**, 2–3 pages, the heart of
  the ruleset: the core loop, the numbers and procedures used every scene, the tone the game
  expects, and a section **"Not this system"**: rules you might wrongly bring in from other
  games (especially D&D 5e), each stated as this game's actual rule with a ref.
  `description` says plainly which game this is and when to use the skill.
- `save_skill_topic(ruleset_id, topic, when_to_read, text)`: one file per topic (combat,
  magic, exploration, equipment, monsters, advancement…). Rules text in close summary or
  quotation with page refs; enough to rule correctly without the book.
- `build_skill(ruleset_id)`: writes the versioned zip into the user's library and says how to
  install it. Tell the user it is for their own account only and must stay private.

## 3. Report
`import_report(source_id, kind="ruleset", target_id=…, captured, deferred, uncertain,
questions)`.
