"""The personal library: where everything imported or played is stored, outside the repo."""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from typing import Any

from .reply import Refusal

DEFAULT_DIR = Path.home() / ".pub-gm-mcp"
KINDS = ("sources", "worlds", "adventures", "rulesets", "characters", "campaigns")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def resolve_data_dir(explicit: str | Path | None = None) -> Path:
    raw = explicit or os.environ.get("PUB_GM_DATA_DIR")
    return Path(raw).expanduser().resolve() if raw else DEFAULT_DIR


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40].strip("_")
    return slug or "item"


def check_id(item_id: str, what: str = "id") -> str:
    if not isinstance(item_id, str) or not _ID_RE.match(item_id):
        raise Refusal(
            f"'{item_id}' is not a valid {what}.",
            "Use the id exactly as a list or create call returned it.",
        )
    return item_id


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False, default=str)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


class Library:
    def __init__(self, root: Path):
        self.root = root

    def ensure(self) -> None:
        for kind in KINDS:
            (self.root / kind).mkdir(parents=True, exist_ok=True)

    def dir(self, kind: str, item_id: str) -> Path:
        if kind not in KINDS:
            raise ValueError(f"unknown library kind {kind!r}")
        return self.root / kind / check_id(item_id, f"{kind[:-1]} id")

    def exists(self, kind: str, item_id: str) -> bool:
        return self.dir(kind, item_id).is_dir()

    def list_ids(self, kind: str) -> list[str]:
        base = self.root / kind
        if not base.is_dir():
            return []
        return sorted(p.name for p in base.iterdir() if p.is_dir() and _ID_RE.match(p.name))

    def is_empty(self) -> bool:
        return not any(self.list_ids(kind) for kind in KINDS)

    def new_id(self, kind: str, name: str) -> str:
        base = slugify(name)
        while True:
            candidate = f"{base}-{secrets.token_hex(2)}"
            if not (self.root / kind / candidate).exists():
                return candidate
