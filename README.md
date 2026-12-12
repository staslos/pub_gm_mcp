# pub-gm-mcp

An MCP server that keeps the books while Claude runs a solo tabletop RPG for you.

Claude is the Game Master: it narrates, makes rulings and plays the world. The server is the
record: the world and what has changed in it, the campaign's history, characters, every die
roll, and what is due next. It refuses anything that would make the record wrong, so the game
doesn't drift into forgotten facts, invented rooms or made-up numbers.

The design is in [docs/DESIGN.md](docs/DESIGN.md).

## Your content stays yours

The engine ships **no game content**. You import your own files (a rulebook, a setting or
your notes, adventures, character sheets) into a personal library on your computer,
`~/.pub-gm-mcp/` by default (or `PUB_GM_DATA_DIR`). Imported content is for your own play
only: it is never committed to this repository and must not be shared.

## Setup

Python 3.11+.

```bash
git clone <repo>
cd pub-gm-mcp
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

### Connect to Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`, then restart Claude
Desktop:

```json
{
  "mcpServers": {
    "pub-gm-mcp": {
      "command": "/path/to/pub-gm-mcp/.venv/bin/python",
      "args": ["-m", "pub_gm_mcp.server"]
    }
  }
}
```

Add `"env": {"PUB_GM_DATA_DIR": "/somewhere/else"}` to keep the library elsewhere.

## Playing

Each step is its own conversation in Claude Desktop, so big books never crowd out play.

1. **Import a ruleset** (once per game system): "Import my rulebook at /path/to/rules.pdf
   into pub-gm-mcp." Claude reads it page by page from disk, saves what the tools need
   (including every monster's stat block), writes a rules primer and topic files, and builds a
   **skill** zip. Upload it in Claude Desktop (Settings → Capabilities → Skills, with code
   execution on); it is for your account only. Without it the game still works.
2. **Import a world** (once per setting or adventure): a setting book, your own notes, or a
   single adventure, which becomes a small "pocket world" around it: "Import
   /path/to/adventure.pdf as a world." This first pass brings in the frame: regions, the
   starting area, factions, key people and goals, encounter tables, and every dungeon as a
   place on the map with its page numbers.
3. **Prepare dungeons as you go:** before the party explores a dungeon, ask Claude in a
   separate conversation to "import Doom Hold from the adventure". It maps the rooms to the
   book's pages and the map's connections, then checks its work (`check_site`). If the party
   reaches a dungeon that isn't prepared yet, the GM says so.
4. **Play:** "Start a campaign in that world with that ruleset." Claude calls `open_table`,
   reads its GM guide, makes characters with you (dice rolled by the server), and runs each
   room from the book's own text. Where the imported data turns out wrong, the GM fixes it as
   it goes.
5. **Chapters:** when you want to stop, say so: the GM closes the chapter with a recap. Next
   time, start a new conversation and say "continue".

After updating this repository, quit Claude Desktop completely (⌘Q) and reopen it: it only
starts the server when it launches.

## From the shell

Every tool can be called without Claude Desktop, for importing, testing or inspecting:

```bash
.venv/bin/python -m pub_gm_mcp.cli --list
.venv/bin/python -m pub_gm_mcp.cli open_table
.venv/bin/python -m pub_gm_mcp.cli history '{"campaign_id": "...", "briefing_id": "..."}'
```

## Development

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests
```

Tool logic is in `src/pub_gm_mcp/app.py` and the `tools_*.py` mixins (testable without MCP);
`server.py` registers them as MCP tools.

## License

See [LICENSE](LICENSE). Game content you import is governed by its own licence and is not part
of this project.
