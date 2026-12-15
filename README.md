# pub-gm-mcp

An MCP server that keeps the books while Claude runs a solo tabletop RPG for you.

Claude is the Game Master: it narrates, makes rulings and plays the world, running each room
from the published book's own text. The server is the record: the world and what has changed
in it, the campaign's history, characters, every die roll, and what is due next. It refuses
anything that would make the record wrong, so the game doesn't drift into forgotten facts,
invented rooms or made-up numbers.

It works with any rules system and any adventure you own. The design is in
[docs/DESIGN.md](docs/DESIGN.md).

## Your content stays yours

The engine ships **no game content**. You import your own files (a rulebook, a setting or
your notes, adventures, character sheets) into a personal library on your computer,
`~/.pub-gm-mcp/` by default. Imported content is for your own play only: it never goes into
this repository and must not be shared.

## What you need

- **Claude Desktop** (macOS or Windows), or **Claude Code**.
- **Python 3.11 or newer.** Check with `python3 --version`. On macOS, `brew install
  python@3.11` installs it; on Windows, use the installer from python.org.
- **A rulebook you own**, as a PDF (or text). Free quickstarts and openly licensed games work
  too.
- **Something to play in:** a setting book, a published adventure (PDF), or your own world
  notes.

## Install

macOS / Linux:

```bash
git clone https://github.com/staslos/pub_gm_mcp.git
cd pub_gm_mcp
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
```

Windows (PowerShell):

```powershell
git clone https://github.com/staslos/pub_gm_mcp.git
cd pub_gm_mcp
py -3.11 -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest -q
```

The tests should all pass. Note the full path of the folder: the next step needs it.

## Connect it to Claude

### Claude Desktop

Open Claude Desktop's config file (Settings → Developer → Edit Config), or create it:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Add the server, with the full path to your clone:

```json
{
  "mcpServers": {
    "pub-gm-mcp": {
      "command": "/full/path/to/pub_gm_mcp/.venv/bin/python",
      "args": ["-m", "pub_gm_mcp.server"]
    }
  }
}
```

On Windows the command is `C:\\full\\path\\to\\pub_gm_mcp\\.venv\\Scripts\\python.exe`
(backslashes doubled in JSON). If the file already has other servers, add `"pub-gm-mcp"`
inside the existing `"mcpServers"`.

Then **quit Claude Desktop completely** (⌘Q on macOS, or quit from the tray on Windows) and
open it again: it only starts servers when it launches.

### Claude Code

```bash
claude mcp add -s user pub-gm-mcp -- /full/path/to/pub_gm_mcp/.venv/bin/python -m pub_gm_mcp.server
```

### Check it's connected

In a new conversation, say: **"Call open_table from pub-gm-mcp."** Claude should answer that
the library is empty and explain how to import your files. If it doesn't, see
[Troubleshooting](#troubleshooting).

## Your first game

Each step is its own conversation, so big books never crowd out play. Imports take a while
(the larger the book, the longer) and Claude asks you questions at the end; that's expected.

1. **Import your rulebook** (once per game system):
   > "Import my rulebook at /full/path/to/rules.pdf into pub-gm-mcp. It's my personal copy."

   Claude reads it page by page from disk, saves what the tools need (sheet fields, dice,
   tables, every monster's stat block), writes a rules primer and topic files, and builds a
   **skill** zip in your library. Optionally upload it in Claude Desktop (Settings →
   Capabilities → Skills, with code execution on); it's for your account only. The game works
   without it.

2. **Import a world** (once per setting or adventure):
   > "Import /full/path/to/adventure.pdf as a world."

   For a single adventure, Claude builds a small world around it. This first pass brings in
   the frame: regions, the starting area, factions, key people and their goals, encounter
   tables, and every dungeon as a place on the map with its page numbers. Your own notes work
   too: paste them and say "use these as my world".

3. **Prepare the first dungeon:**
   > "Import <dungeon name> from the adventure."

   Claude maps the rooms to the book's pages and the map's connections, then checks its work.
   Do this for each dungeon before the party goes in; if they arrive somewhere not prepared yet,
   the GM tells you.

4. **Play:**
   > "Start a new campaign in that world with those rules."

   Claude reads its GM guide, makes characters with you (every die rolled by the server), and
   runs the game, room by room from the book. Where the imported data turns out wrong, it
   checks the book and fixes it as it goes.

   To play just one character while the GM runs the rest of the party as people with their
   own wants and loyalty, say so: "avatar mode, I play Brakka". Ask companions for help;
   they may agree, bargain or refuse.

5. **Stop and continue:** say "let's stop here": the GM closes the chapter with a recap. Next
   time, start a new conversation and say **"continue my campaign"**.

## Your library

Everything you import or play lives in `~/.pub-gm-mcp/` (on Windows,
`C:\Users\<you>\.pub-gm-mcp\`): your sources, rulesets, worlds and campaigns. Back it up like
any personal files. To keep it elsewhere, add `"env": {"PUB_GM_DATA_DIR": "/somewhere/else"}`
to the server's entry in the config.

## Troubleshooting

- **Claude doesn't know the pub-gm-mcp tools.** Check the config path and the full path to
  the Python inside `.venv`, then quit and reopen Claude Desktop completely. The server's log
  is at `~/Library/Logs/Claude/mcp-server-pub-gm-mcp.log` (macOS) or
  `%APPDATA%\Claude\logs\` (Windows).
- **Claude sees old tools, or says your imports are missing.** Claude Desktop is still running
  an older server, or `PUB_GM_DATA_DIR` points somewhere else. Remove any old `env` setting
  you don't need and restart Claude Desktop.
- **A PDF won't import.** Encrypted PDFs can't be read: export an unlocked copy. Scanned books
  with no text layer are read page by page as images, which is slower.
- **Something went wrong in play.** Tell the GM: it can undo a recorded mistake (`retcon`),
  correct the world, or make a ruling and record it.

## Updating

```bash
cd /full/path/to/pub_gm_mcp
git pull
.venv/bin/pip install -e ".[dev]"
```

Then quit and reopen Claude Desktop. Your library isn't touched by updates.

## From the shell

Every tool can be called without Claude, for importing, testing or inspecting:

```bash
.venv/bin/python -m pub_gm_mcp.cli --list
.venv/bin/python -m pub_gm_mcp.cli open_table
.venv/bin/python -m pub_gm_mcp.cli check_site '{"world_id": "...", "site_id": "...", "ruleset_id": "..."}'
```

## Development

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check src tests
```

Tool logic is in `src/pub_gm_mcp/app.py` and the `tools_*.py` mixins (testable without MCP);
`server.py` registers them as MCP tools. The import guidelines and the GM guide Claude reads
are in `src/pub_gm_mcp/resources/`.

## License

MIT, see [LICENSE](LICENSE). Game content you import is governed by its own licence and is not
part of this project.
