# Importing: common rules

## Personal use, said plainly
Before starting, tell the user: what they import is stored in their personal library on this
computer, for their own play only. It is never committed to a repository or shared. Never
suggest uploading, committing or sharing `personal_use` content.

## Origin
Every import names its `origin`:
- `personal_use`: from a book or file the user owns (most imports).
- `original`: the user's own writing.
- `open_licence`: under a licence that allows redistribution; name it in `licence`.

## Work in passes, not all at once
1. **Register** the file: `register_source(path, title, origin, source)`. The user gives the
   path; you never need the whole book in the conversation.
2. **Survey**: `source_outline`. Learn what kind of book it is, its chapters, where the maps
   and tables are (`low_text_pages` are often maps or art: look with `view_source_page`).
3. **Skeleton and primer**: read the parts that matter (`read_source`, `search_source`) and
   save only the structure the tools need, plus a prose primer.
4. **Deeper later**: anything not captured now stays readable in the source. During play,
   read it when it comes up, and save what matters again with `save_note`.
5. **Report**: finish with `import_report`: what was captured, what was left for later, what
   was uncertain, and questions for the user.

## Import what play needs, when it needs it
Import the frame of a world first and each dungeon or region when the party heads there (the
world guide explains the order). A thorough import of one dungeon beats a thin import of
fifty.

## Good enough beats perfect
An import doesn't have to be flawless. The GM checks the data against the source during
play and corrects it on the spot (`correct_world`), and those corrections can be written back
into the world (`promote_corrections`). Capture the structure faithfully, mark what you
inferred, keep refs so anything can be checked, and move on.

## Refs
Every structured item and note carries `refs` like `src:<source_id>#p12-14` (PDF page
positions, as `read_source` shows them). Refs let you and the user check the original later.

## Provenance
Mark anything you inferred rather than read (`inferred: true`). Never invent content that the
source doesn't support; leave it out and note it as uncertain in the report.

## Ids
Ids are lowercase with letters, digits, `_`, `.`, `-`, unique within the import
(e.g. `millbrook`, `odda`, `dam_road`). Keep them stable: play refers to them.

## Big imports
Save in pieces. A refusal lists exactly what's wrong (unknown references, duplicate ids);
fix those and save again. Nothing half-valid is ever stored.
