"""Generic dice maths. No rules: sums, keep high/low, exploding dice, compare, count, bands."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from typing import Any

from .reply import Refusal

_RNG = secrets.SystemRandom()
TERM = re.compile(r"([+-]?)\s*(?:(\d*)d(\d+|%)(?:(kh|kl)(\d+))?(!)?|(\d+))", re.I)
MAX_DICE, MAX_SIDES, MAX_EXPLOSIONS = 100, 1000, 50


def roll_die(sides: int) -> int:
    return _RNG.randint(1, sides)


@dataclass
class DiceTerm:
    sign: int
    count: int = 0
    sides: int = 0
    keep: str | None = None
    keep_n: int = 0
    explode: bool = False
    constant: int = 0


@dataclass
class RollOutcome:
    expression: str
    detail: list[str] = field(default_factory=list)
    kept: list[int] = field(default_factory=list)   # all kept dice, for success counting
    total: int = 0


def parse(expression: str) -> list[DiceTerm]:
    expr = expression.replace(" ", "").lower()
    if not expr:
        raise Refusal("Empty dice expression.", "Use e.g. d20, 2d6+1, 4d6kh3, 3d6!.")
    pos, terms = 0, []
    while pos < len(expr):
        m = TERM.match(expr, pos)
        if not m or m.end() == pos:
            raise Refusal(f"Can't read the dice expression '{expression}'.",
                          "Use e.g. d20, 2d6+1, d100, 4d6kh3, 2d20kl1, 3d6! (exploding).")
        if pos and not m.group(1):
            raise Refusal(f"Can't read the dice expression '{expression}'.",
                          "Join terms with + or -.")
        sign = -1 if m.group(1) == "-" else 1
        if m.group(7):
            terms.append(DiceTerm(sign=sign, constant=int(m.group(7))))
        else:
            count = int(m.group(2) or 1)
            sides = 100 if m.group(3) == "%" else int(m.group(3))
            if not (1 <= count <= MAX_DICE) or not (2 <= sides <= MAX_SIDES):
                raise Refusal(f"'{m.group(0)}' is out of range.",
                              f"Up to {MAX_DICE} dice of up to {MAX_SIDES} sides.")
            keep_n = int(m.group(5)) if m.group(5) else 0
            if m.group(4) and not (1 <= keep_n <= count):
                raise Refusal(f"Can't keep {keep_n} of {count} dice.")
            terms.append(DiceTerm(sign=sign, count=count, sides=sides, keep=m.group(4),
                                  keep_n=keep_n, explode=bool(m.group(6))))
        pos = m.end()
    return terms


def evaluate(expression: str) -> RollOutcome:
    out = RollOutcome(expression=expression)
    for term in parse(expression):
        if not term.count:
            out.total += term.sign * term.constant
            out.detail.append(f"{'-' if term.sign < 0 else '+'}{term.constant}")
            continue
        rolls = []
        for _ in range(term.count):
            value = roll_die(term.sides)
            rolls.append(value)
            explosions = 0
            while term.explode and value == term.sides and explosions < MAX_EXPLOSIONS:
                value = roll_die(term.sides)
                rolls.append(value)
                explosions += 1
        kept = sorted(rolls, reverse=term.keep == "kh")[: term.keep_n] if term.keep else rolls
        out.kept += kept
        out.total += term.sign * sum(kept)
        label = f"{term.count}d{term.sides}" + (f"{term.keep}{term.keep_n}" if term.keep else "") \
            + ("!" if term.explode else "")
        shown = f"{label} {rolls}" + (f" keep {kept}" if term.keep else "")
        out.detail.append(("-" if term.sign < 0 else "+") + shown)
    if out.detail and out.detail[0].startswith("+"):
        out.detail[0] = out.detail[0][1:]
    return out


def read(total: int, kept: list[int], how: dict[str, Any] | None) -> str | None:
    """Interpret a total: {target, compare: '>='|'<='|'>'|'<'} | {bands: [{max, label}, …]}
    | {successes: {compare, value}}."""
    if not how:
        return None
    if "bands" in how:
        for band in how["bands"]:
            if band.get("max") is None or total <= band["max"]:
                return band["label"]
        return how["bands"][-1]["label"]
    if "successes" in how:
        rule = how["successes"]
        hits = sum(1 for d in kept if _cmp(d, rule.get("compare", ">="), rule["value"]))
        return f"{hits} success{'es' if hits != 1 else ''}"
    if "target" in how and how["target"] is not None:
        ok = _cmp(total, how.get("compare", ">="), how["target"])
        return f"{'success' if ok else 'failure'} (vs {how['target']})"
    if set(how) <= {"compare", "target"}:
        return None  # a comparison with no target yet: report the total only
    raise Refusal("Can't use that read.", "Pass {target, compare}, {bands} or {successes}.")


def _cmp(a: int, op: str, b: int) -> bool:
    ops = {">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b, "==": a == b}
    if op not in ops:
        raise Refusal(f"'{op}' isn't a comparison.", "Use >=, <=, >, < or ==.")
    return ops[op]


ORACLE = {"likely": "2d6kh1", "unlikely": "2d6kl1", "even": "1d6"}
