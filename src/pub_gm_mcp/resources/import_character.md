# Importing a character sheet

1. Register the sheet (`register_source`) and look at it (`view_source_page`, `read_source`).
2. Map what fits the ruleset's sheet fields (shown by `begin_character`); keep the rest as
   `other`. Features (abilities, spells, talents, moves) are text with refs.
3. Cross-check the numbers against the rules (derived values, gear slots, level). List
   anything that doesn't add up in `mismatches` with the rule's page; **never silently
   correct**. The player decides.
4. `import_character(...)` in the campaign, then tie the character to the world (home,
   family, patron, enemy) with `create_entity` / `record_canon` where it matters.
