"""Call any tool from the shell, for importing and playtesting outside Claude Desktop.

    python -m pub_gm_mcp.cli <tool> '<json arguments>'
    python -m pub_gm_mcp.cli <tool> @args.json
    python -m pub_gm_mcp.cli --list

Uses the same library as the MCP server (PUB_GM_DATA_DIR or ~/.pub-gm-mcp).
view_source_page writes the image next to the library and prints its path.
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

from .app import GameMaster

HIDDEN = {"open_table"}


def tool_names(gm: GameMaster) -> list[str]:
    return sorted(n for n, fn in inspect.getmembers(gm, inspect.ismethod)
                  if not n.startswith("_"))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    gm = GameMaster()
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "--list":
        print("\n".join(tool_names(gm)))
        return 0
    name = argv[0]
    if name not in tool_names(gm):
        print(f"Unknown tool '{name}'. Use --list.", file=sys.stderr)
        return 2
    raw = argv[1] if len(argv) > 1 else "{}"
    if raw.startswith("@"):
        raw = Path(raw[1:]).read_text(encoding="utf-8")
    try:
        args = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"Arguments must be JSON: {exc}", file=sys.stderr)
        return 2
    method = getattr(gm, name)
    try:
        inspect.signature(method).bind(**args)
    except TypeError as exc:
        params = ", ".join(inspect.signature(method).parameters)
        print(f"REFUSED: {exc}.\nFIX: {name} takes: {params}", file=sys.stderr)
        return 2
    result = method(**args)
    if name == "view_source_page":
        caption, data = result
        if data is None:
            print(caption)
            return 1
        crop = args.get("crop")
        suffix = "-crop-" + "-".join(f"{c:g}" for c in crop) if crop else ""
        out = gm.library.root / "views" / f"{args['source_id']}-p{args['page']}{suffix}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        print(f"{caption}\nimage: {out}")
        return 0
    print(result)
    return 1 if isinstance(result, str) and result.startswith("REFUSED") else 0


if __name__ == "__main__":
    raise SystemExit(main())
