# pub-gm-mcp

A solo TTRPG GM assistant: an MCP server that keeps the books (world, campaign state, dice,
memory) while Claude runs the game. The server is being rewritten from scratch; the design is in
`docs/DESIGN.md` and the build follows its "Build order" and "First playable milestone".

## Running a game

When the user asks to run, start, play or continue a game:

1. Call `open_table` from pub-gm-mcp first — always. With no `campaign_id` it shows the library;
   with one it returns the briefing and the `briefing_id` every play tool needs.
2. Make every change and every die roll through pub-gm-mcp tools. Never narrate from memory what
   a tool can tell you.
3. Read each reply's `DUE` and `ALLOWED NOW`; a refusal says what to do instead.

## Content and privacy

All game content (rules, settings, adventures, character sheets) is imported by the user from
their own files into their personal library (`~/.pub-gm-mcp/`, or `PUB_GM_DATA_DIR`). It is for
personal play only: never commit it, never put it in this repo, never share it. `data/` is
gitignored as a safety net.

## Development

- Python 3.11, venv at `.venv`: `.venv/bin/pip install -e ".[dev]"`
- Tests: `.venv/bin/python -m pytest -q`
- Lint: `.venv/bin/ruff check src tests`
- Tool logic lives in `src/pub_gm_mcp/app.py` (`GameMaster`), testable without MCP;
  `server.py` only registers it as MCP tools.
