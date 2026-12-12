"""Append-only event log: the source of truth for a campaign."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class Event(BaseModel):
    id: str
    t: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    type: str
    actor: str = "gm"
    data: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None
    roll_id: str | None = None
    chapter: int = 1
    game_time: str | None = None

    def one_line(self) -> str:
        parts = ", ".join(f"{k}={_short(v)}" for k, v in self.data.items())
        text = f"{self.id} {self.type}" + (f" ({parts})" if parts else "")
        if self.reason:
            text += f" — {self.reason}"
        return text


def _short(value: Any, limit: int = 60) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class EventLog:
    def __init__(self, path: Path):
        self.path = path
        self._count: int | None = None

    def count(self) -> int:
        if self._count is None:
            if not self.path.exists():
                self._count = 0
            else:
                with self.path.open(encoding="utf-8") as fh:
                    self._count = sum(1 for line in fh if line.strip())
        return self._count

    def read_all(self) -> list[Event]:
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as fh:
            events = [Event.model_validate_json(line) for line in fh if line.strip()]
        self._count = len(events)
        return events

    def next_id(self) -> str:
        return f"ev_{self.count() + 1:06d}"

    def append(self, event: Event) -> Event:
        if event.id != self.next_id():
            raise ValueError(f"event id {event.id} out of sequence (expected {self.next_id()})")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(event.model_dump_json() + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._count = self.count() + 1
        return event
