# pub-gm-mcp

A solo TTRPG GM assistant: an MCP server that keeps the books (world, campaign state, dice,
memory) while Claude runs the game from the book's own text. The design is in
`docs/DESIGN.md` (§16.1 lists what's built); setup and the player's flow are in `README.md`.

## Running a game

When the user asks to run, start, play or continue a game:

1. Call `open_table` from pub-gm-mcp first — always. With no `campaign_id` it shows the library;
   with one it returns the briefing and the `briefing_id` every play tool needs.
2. Make every change and every die roll through pub-gm-mcp tools. Never narrate from memory what
   a tool can tell you.
3. Read each reply's `DUE` and `ALLOWED NOW`; a refusal says what to do instead.
4. Read `get_gm_guide` once per conversation, and run imported locations from the book's
   passage (`read_location`); fix wrong data in play with `correct_world`.

## Importing

Call `get_import_guidelines` first (kind ruleset, world or character) and follow it. Import a
world's frame first and each dungeon when the party heads there; run `check_site` on every
imported dungeon.

## Content and privacy

All game content (rules, settings, adventures, character sheets) is imported by the user from
their own files into their personal library (`~/.pub-gm-mcp/`, or `PUB_GM_DATA_DIR`). It is for
personal play only: never commit it, never put it in this repo, never share it. `data/` is
gitignored as a safety net.

## Development

- Python 3.11+, venv at `.venv`: `.venv/bin/pip install -e ".[dev]"` (`mcp` is pinned below
  2.0: the 2.x SDK renamed FastMCP)
- Tests: `.venv/bin/python -m pytest -q`
- Lint: `.venv/bin/ruff check src tests`
- Tool logic lives in `src/pub_gm_mcp/app.py` (`GameMaster`), testable without MCP;
  `server.py` only registers it as MCP tools.
