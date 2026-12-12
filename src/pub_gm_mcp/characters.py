"""Character sheets on the fields a ruleset declares, with checked changes."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .reply import Refusal

FieldType = Literal["stat", "resource", "number", "list", "text"]


class CharacterField(BaseModel):
    name: str
    type: FieldType
    min: int | None = None          # resources default to 0
    max_field: str | None = None    # resource maximum taken from another field
    max: int | None = None          # or a fixed maximum
    required: bool = True
    threshold: int | None = None    # reaching this value (e.g. 0 HP) adds an obligation
    note: str = ""                  # rule ref or short meaning


GENERIC_FIELDS = [
    CharacterField(name="health_max", type="number", note="maximum health"),
    CharacterField(name="health", type="resource", min=0, max_field="health_max", threshold=0),
    CharacterField(name="gear", type="list", required=False),
    CharacterField(name="notes", type="text", required=False),
]


class Condition(BaseModel):
    name: str
    duration: str | None = None


class Character(BaseModel):
    id: str
    name: str
    status: Literal["draft", "active", "dead", "retired"] = "draft"
    player_controlled: bool = True
    concept: str = ""
    fields: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, str] = Field(default_factory=dict)
    features: list[str] = Field(default_factory=list)   # with refs
    seeds: list[str] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)
    other: dict[str, Any] = Field(default_factory=dict)  # kept from an imported sheet


def field_map(fields: list[CharacterField]) -> dict[str, CharacterField]:
    return {f.name: f for f in fields}


def check_value(spec: CharacterField, value: Any) -> Any:
    if spec.type in ("stat", "resource", "number"):
        if isinstance(value, bool) or not isinstance(value, int):
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise Refusal(f"{spec.name} needs a whole number, not '{value}'.") from None
    elif spec.type == "list":
        if not isinstance(value, list):
            raise Refusal(f"{spec.name} is a list.")
        value = [str(v) for v in value]
    else:
        value = str(value)
    return value


def maximum(spec: CharacterField, fields: dict[str, Any]) -> int | None:
    if spec.max_field:
        m = fields.get(spec.max_field)
        return int(m) if isinstance(m, int) else None
    return spec.max


def missing_required(character: Character, fields: list[CharacterField]) -> list[str]:
    return [f.name for f in fields if f.required and f.name not in character.fields]


def apply_changes(character: Character, specs: dict[str, CharacterField],
                  changes: list[dict[str, Any]],
                  roll_total: int | None, basis: str | None = None) -> tuple[dict[str, Any], list[Condition], list[str],
                                                   list[str]]:
    """Validate changes and return (new fields, new conditions, descriptions, thresholds hit).

    ops: add / sub (damage: clamps at the minimum) / spend (refused if not enough) /
    set / add_item / remove_item / add_condition / remove_condition.
    """
    fields = dict(character.fields)
    conditions = list(character.conditions)
    described, thresholds = [], []
    numeric_from_roll = []
    for change in changes:
        op = change.get("op")
        name = change.get("field")
        value = change.get("value")
        if op in ("add_condition", "remove_condition"):
            label = str(value or "").strip()
            if not label:
                raise Refusal("A condition needs a name.")
            if op == "add_condition":
                conditions.append(Condition(name=label, duration=change.get("duration")))
                described.append(f"+condition {label}"
                                 + (f" ({change['duration']})" if change.get("duration") else ""))
            else:
                if not any(c.name == label for c in conditions):
                    raise Refusal(f"{character.name} doesn't have the condition '{label}'.")
                conditions = [c for c in conditions if c.name != label]
                described.append(f"-condition {label}")
            continue
        if name not in specs:
            raise Refusal(f"'{name}' isn't a field on this sheet.",
                          f"Fields: {', '.join(specs)}.")
        spec = specs[name]
        if op in ("add_item", "remove_item"):
            if spec.type != "list":
                raise Refusal(f"{name} isn't a list.")
            items = list(fields.get(name, []))
            label, qty = split_quantity(str(value))
            match = next((i for i, it in enumerate(items)
                          if split_quantity(it)[0].lower() == label.lower()), None)
            if op == "add_item":
                if match is None:
                    items.append(join_quantity(label, qty))
                else:
                    have_label, have = split_quantity(items[match])
                    items[match] = join_quantity(have_label, have + qty)
                described.append(f"{name} +{join_quantity(label, qty)}")
            else:
                if match is None:
                    raise Refusal(f"{character.name} doesn't have '{label}' in {name}.",
                                  f"{name}: {', '.join(items) or 'empty'}. Bundles (e.g. a "
                                  "kit) must be unpacked into their items first.")
                have_label, have = split_quantity(items[match])
                if qty > have:
                    raise Refusal(f"{character.name} has only {have} × {have_label}.")
                if qty == have:
                    items.pop(match)
                else:
                    items[match] = join_quantity(have_label, have - qty)
                described.append(f"{name} -{join_quantity(have_label, qty)}")
            fields[name] = items
            continue
        if op == "set":
            if spec.type in ("stat", "resource", "number"):
                numeric_from_roll.append(None)  # marks a numeric change that needs a source
            fields[name] = check_value(spec, value)
            described.append(f"{name} = {fields[name]}")
            continue
        if op not in ("add", "sub", "spend"):
            raise Refusal(f"'{op}' isn't a change.",
                          "Use add, sub, spend, set, add_item, remove_item, add_condition, "
                          "remove_condition.")
        if spec.type not in ("stat", "resource", "number"):
            raise Refusal(f"{name} isn't a number.")
        amount = check_value(spec, value)
        if amount < 0:
            raise Refusal("Amounts are positive; use add or sub for the direction.")
        numeric_from_roll.append(amount)
        current = int(fields.get(name, 0))
        low = spec.min if spec.min is not None else (0 if spec.type == "resource" else None)
        high = maximum(spec, fields)
        if op == "spend":
            if low is not None and current - amount < low:
                raise Refusal(f"{character.name} has only {current} {name}; can't spend "
                              f"{amount}.")
            new = current - amount
        elif op == "sub":
            new = current - amount if low is None else max(low, current - amount)
        else:
            new = current + amount if high is None else min(high, current + amount)
        fields[name] = new
        described.append(f"{name} {current} → {new}")
        if spec.threshold is not None and new <= spec.threshold < current:
            thresholds.append(f"{character.name} reached {name} {new}"
                              + (f" ({spec.note})" if spec.note else ""))
    numeric_from_roll = [n for n in numeric_from_roll if n is not None] \
        if roll_total is not None else numeric_from_roll
    if roll_total is not None and numeric_from_roll and sum(numeric_from_roll) != roll_total \
            and not (basis or "").strip():
        raise Refusal(f"The changes add up to {sum(numeric_from_roll)}, but the cited roll was "
                      f"{roll_total}.", "Use the roll's total, cite the right roll, or give "
                      "basis saying how the rules turn the roll into this change (e.g. 'nat 20 "
                      "on the death timer: rise with 1 HP, p.88').")
    return fields, conditions, described, thresholds


def has_numeric_change(changes: list[dict[str, Any]], specs: dict[str, CharacterField]) -> bool:
    return any(c.get("op") in ("add", "sub", "set")
               and c.get("field") in specs
               and specs[c["field"]].type in ("stat", "resource", "number") for c in changes)


def split_quantity(text: str) -> tuple[str, int]:
    """'Rations x3' / 'Rations (3)' / '3 Rations'? -> ('Rations', 3); plain text -> (text, 1)."""
    import re
    t = text.strip()
    m = re.match(r"^(.*?)\s*(?:x|×|\()\s*(\d+)\)?$", t, re.I)
    if m and m.group(1):
        return m.group(1).strip(), int(m.group(2))
    return t, 1


def join_quantity(label: str, qty: int) -> str:
    return label if qty == 1 else f"{label} x{qty}"
