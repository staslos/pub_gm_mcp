"""Dice, characters, alerts and rulings, mixed into GameMaster."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .campaign import CampaignState, Roll
from .characters import (GENERIC_FIELDS, Character, CharacterField, apply_changes,
                         check_value, field_map, has_numeric_change, missing_required)
from .dice import ORACLE, evaluate, parse, read
from .reply import Refusal, Reply
from .ruleset import Creature, RulesetSkeleton, ruleset_sources
from .sources import parse_pages, parse_ref
from .view import _match_creature
from .tools_world import check_basis, new_local_id
from .view import WorldView
from .world import Table

if TYPE_CHECKING:
    from .app import GameMaster


def _mods(mods: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Modifiers as [{name, value, source}]; 'label' is accepted for 'name'."""
    out = []
    for m in mods or []:
        if not isinstance(m, dict):
            raise Refusal("Each modifier is an object like {name: 'STR', value: 2}.")
        m = dict(m)
        if "name" not in m and "label" in m:
            m["name"] = m.pop("label")
        out.append(m)
    return out


class PlayTools:
    # -- helpers -------------------------------------------------------------
    def _ruleset(self: GameMaster, state: CampaignState) -> RulesetSkeleton | None:
        if not state.settings.ruleset_id:
            return None
        return self.rulesets.load(state.settings.ruleset_id)

    def _fields(self: GameMaster, state: CampaignState) -> list[CharacterField]:
        ruleset = self._ruleset(state)
        return ruleset.character_fields if ruleset and ruleset.character_fields \
            else list(GENERIC_FIELDS)

    def _new_roll(self: GameMaster, campaign_id: str, state: CampaignState, expression: str,
                  purpose: str, how: dict[str, Any] | None = None, secret: bool = False,
                  roller: str = "server", supersedes: str | None = None,
                  fixed_total: int | None = None, minimum: int | None = None) -> Roll:
        if not (purpose or "").strip():
            raise Refusal("Every roll needs a purpose.", "Say what the roll is for.")
        if fixed_total is None:
            outcome = evaluate(expression)
            total, detail, kept = outcome.total, outcome.detail, outcome.kept
        else:
            total, detail, kept = fixed_total, [f"player rolled {fixed_total}"], [fixed_total]
        if minimum is not None and total < minimum:
            detail = detail + [f"{total} raised to the minimum {minimum}"]
            total = minimum
        roll_id = f"r_{self.campaigns.next_number(campaign_id)}"
        result = read(total, kept, how)
        data = {"roll_id": roll_id, "expression": expression, "purpose": purpose.strip(),
                "detail": detail, "total": total, "outcome": result, "secret": secret,
                "roller": roller}
        if supersedes:
            data["supersedes"] = supersedes
        self._record(campaign_id, "rolled", data)
        return Roll.model_validate(data)

    def _roll_reply(self: GameMaster, roll: Roll) -> Reply:
        shown = (f"{roll.expression} = {roll.total} [{'; '.join(roll.detail)}]"
                 + (f" → {roll.outcome}" if roll.outcome else ""))
        line = f"{roll.roll_id}: {roll.purpose} — {shown}"
        if roll.secret:
            return Reply(player_facing=["(the GM rolls in secret)"], gm_only=[line],
                         changed=[f"{roll.roll_id} recorded (secret)"])
        # the purpose is the GM's wording and may give things away; players see the dice
        return Reply(player_facing=[f"Roll: {shown}"], gm_only=[line],
                     changed=[f"{roll.roll_id} recorded"])

    def _check_roll(self: GameMaster, state: CampaignState, roll_id: str | None) -> Roll | None:
        if roll_id is None:
            return None
        roll = state.rolls.get(roll_id)
        if roll is None:
            raise Refusal(f"No roll '{roll_id}'.", "Roll first with roll or resolve_check.")
        if roll.used_by:
            raise Refusal(f"Roll {roll_id} was already used ({roll.used_by}).",
                          "Each roll can be applied once; roll again if the rules call for it.")
        if roll.superseded:
            raise Refusal(f"Roll {roll_id} was rerolled; use the new roll.")
        return roll

    def _character(self: GameMaster, state: CampaignState, character_id: str) -> Character:
        ch = state.characters.get(character_id)
        if ch is None:
            raise Refusal(f"No character '{character_id}'.", "Call party_status to see them.")
        return ch

    # -- dice ------------------------------------------------------------------
    def roll(self: GameMaster, campaign_id: str, briefing_id: str, expression: str,
             purpose: str, read_as: dict[str, Any] | None = None,
             secret: bool = False, minimum: int | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            return self._roll_reply(self._new_roll(campaign_id, state, expression, purpose,
                                                   read_as, secret, minimum=minimum))
        return self._play(campaign_id, briefing_id, body)

    def resolve_check(self: GameMaster, campaign_id: str, briefing_id: str, purpose: str,
                      template: str | None = None, expression: str | None = None,
                      modifiers: list[dict[str, Any]] | None = None, target: int | None = None,
                      compare: str | None = None, rule_ref: str | None = None,
                      secret: bool = False) -> str:
        def body(state: CampaignState) -> Reply:
            how: dict[str, Any] | None = None
            base = expression
            if template:
                ruleset = self._ruleset(state)
                found = [t for t in (ruleset.check_templates if ruleset else [])
                         if t.id == template]
                if not found:
                    raise Refusal(f"No check template '{template}' in this campaign's ruleset.",
                                  "Pass an expression instead, citing the rule.")
                base = base or found[0].expression
                how = dict(found[0].read) if found[0].read else None
            if not base:
                raise Refusal("Say what to roll: a template or an expression.")
            mods = _mods(modifiers)
            total_mod = 0
            for m in mods:
                if not isinstance(m, dict) or "value" not in m or not m.get("name"):
                    raise Refusal("Each modifier needs a name and a value, e.g. "
                                  "{name: 'STR', value: 2, source: 'sheet'}.")
                total_mod += int(m["value"])
            parse(base)
            full = base + (f"{'+' if total_mod >= 0 else '-'}{abs(total_mod)}" if total_mod
                           else "")
            if target is not None:
                how = {"target": target, "compare": compare or (how or {}).get("compare", ">=")}
            label = purpose + (f" ({rule_ref})" if rule_ref else "")
            roll = self._new_roll(campaign_id, state, full, label, how, secret)
            reply = self._roll_reply(roll)
            if mods:
                reply.gm_only.append("modifiers: " + ", ".join(
                    f"{m['name']} {int(m['value']):+d}" + (f" ({m['source']})"
                                                           if m.get("source") else "")
                    for m in mods))
            return reply
        return self._play(campaign_id, briefing_id, body)

    def contest(self: GameMaster, campaign_id: str, briefing_id: str, purpose: str,
                a_label: str, a_expression: str, b_label: str, b_expression: str,
                a_modifiers: list[dict[str, Any]] | None = None,
                b_modifiers: list[dict[str, Any]] | None = None, higher_wins: bool = True,
                ties: str = "reroll", rule_ref: str | None = None,
                secret: bool = False) -> str:
        """Opposed rolls (initiative, grapples, stealth vs notice): both sides roll."""
        def body(state: CampaignState) -> Reply:
            if ties not in ("reroll", "a", "b", "tie"):
                raise Refusal("ties is reroll, a, b or tie.")

            def full(expr: str, mods: list[dict[str, Any]] | None) -> str:
                parse(expr)
                total = sum(int(m["value"]) for m in _mods(mods))
                return expr + (f"{'+' if total >= 0 else '-'}{abs(total)}" if total else "")

            reply = Reply()
            for attempt in range(5):
                st = self.campaigns.load(campaign_id)
                ra = self._new_roll(campaign_id, st, full(a_expression, a_modifiers),
                                    f"{purpose}: {a_label}" + (f" ({rule_ref})" if rule_ref
                                                                else ""), None, secret)
                st = self.campaigns.load(campaign_id)
                rb = self._new_roll(campaign_id, st, full(b_expression, b_modifiers),
                                    f"{purpose}: {b_label}", None, secret)
                for r in (ra, rb):
                    part = self._roll_reply(r)
                    reply.player_facing += part.player_facing
                    reply.gm_only += part.gm_only
                    reply.changed += part.changed
                if ra.total != rb.total or ties != "reroll":
                    break
            if ra.total == rb.total:
                winner = {"a": a_label, "b": b_label}.get(ties, "tie")
            else:
                a_wins = (ra.total > rb.total) == higher_wins
                winner = a_label if a_wins else b_label
            line = f"{purpose}: {winner} {'wins' if winner != 'tie' else ''}".strip()
            (reply.gm_only if secret else reply.player_facing).append(line)
            return reply
        return self._play(campaign_id, briefing_id, body)

    def _tables(self: GameMaster, state: CampaignState) -> dict[str, tuple[Table, str]]:
        out: dict[str, tuple[Table, str]] = {}
        if state.settings.world_id:
            for t in self.worlds.load(state.settings.world_id).tables:
                out[t.id] = (t, "world")
        ruleset = self._ruleset(state)
        for t in (ruleset.tables if ruleset else []):
            out.setdefault(t.id, (t, "ruleset"))
        return out

    def list_tables(self: GameMaster, campaign_id: str, briefing_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            tables = self._tables(state)
            chain: list[str] = []
            if state.current_place and state.settings.world_id:
                view = WorldView(self.worlds.load(state.settings.world_id), state)
                chain = [p.id for p in view.chain(state.current_place)]
            lines = []
            for t, where in tables.values():
                here = "here" if t.scope is None or t.scope in chain else f"for {t.scope}"
                lines.append(f"{t.id}: {t.name} ({t.dice}, {where}, {here})")
            return Reply(gm_only=lines or ["No tables in the world or ruleset."])
        return self._play(campaign_id, briefing_id, body)

    def roll_table(self: GameMaster, campaign_id: str, briefing_id: str, table_id: str,
                   purpose: str | None = None, secret: bool = True,
                   modifiers: list[dict[str, Any]] | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            tables = self._tables(state)
            if table_id not in tables:
                raise Refusal(f"No table '{table_id}'.", "Call list_tables.")
            table = tables[table_id][0]
            total_mod = sum(int(m["value"]) for m in (modifiers or []))
            expr = table.dice + (f"{'+' if total_mod >= 0 else '-'}{abs(total_mod)}"
                                 if total_mod else "")
            label = (purpose or table.name) + ("".join(
                f" ({m.get('name', 'mod')} {int(m['value']):+d})" for m in (modifiers or [])))
            roll = self._new_roll(campaign_id, state, expr, label, None, secret)
            lo = min(e.min for e in table.entries)
            hi = max(e.max for e in table.entries)
            n = max(lo, min(hi, roll.total))  # modified results run off the ends of the table
            entry = next((e for e in table.entries if e.min <= n <= e.max), None)
            result = entry.result if entry else "(no entry for that number: check the table)"
            reply = self._roll_reply(roll)
            reply.gm_only.append(f"{table.name}: {result}" + (f" ({', '.join(table.refs)})"
                                                               if table.refs else ""))
            return reply
        return self._play(campaign_id, briefing_id, body)

    def oracle(self: GameMaster, campaign_id: str, briefing_id: str, question: str,
               likelihood: str = "even") -> str:
        def body(state: CampaignState) -> Reply:
            if likelihood not in ORACLE:
                raise Refusal("likelihood is likely, unlikely or even.")
            roll = self._new_roll(campaign_id, state, ORACLE[likelihood],
                                  f"oracle ({likelihood}): {question}",
                                  {"target": 4, "compare": ">="}, secret=True)
            answer = "yes" if roll.total >= 4 else "no"
            reply = self._roll_reply(roll)
            reply.gm_only.append(f"answer: {answer.upper()}")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def record_player_roll(self: GameMaster, campaign_id: str, briefing_id: str,
                           expression: str, value: int, purpose: str,
                           read_as: dict[str, Any] | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            if state.settings.player_rolls != "physical":
                raise Refusal("This campaign uses server rolls.",
                              "Use roll, or set player_rolls to physical with the player.")
            terms = parse(expression)
            low = sum(t.sign * (t.constant or (t.keep_n or t.count)) for t in terms)
            high = sum(t.sign * (t.constant or (t.keep_n or t.count) * t.sides) for t in terms
                       if not t.explode)
            if not any(t.explode for t in terms) and not (min(low, high) <= value
                                                         <= max(low, high)):
                raise Refusal(f"{value} isn't possible on {expression}.")
            roll = self._new_roll(campaign_id, state, expression, purpose, read_as,
                                  roller="player", fixed_total=int(value))
            return self._roll_reply(roll)
        return self._play(campaign_id, briefing_id, body)

    def reroll(self: GameMaster, campaign_id: str, briefing_id: str, roll_id: str,
               reason: str, rule_ref: str) -> str:
        def body(state: CampaignState) -> Reply:
            old = self._check_roll(state, roll_id)
            assert old is not None
            if old.roller != "server":
                raise Refusal("Physical rolls are rerolled at the table and recorded again.")
            if not (reason or "").strip() or not (rule_ref or "").strip():
                raise Refusal("A reroll needs the reason and the rule that grants it.")
            how = None
            if old.outcome and "vs" in old.outcome:
                target = int(old.outcome.split("vs ")[1].rstrip(")"))
                how = {"target": target}
            roll = self._new_roll(campaign_id, state, old.expression,
                                  f"{old.purpose} — reroll: {reason} ({rule_ref})", how,
                                  old.secret, supersedes=roll_id)
            reply = self._roll_reply(roll)
            reply.gm_only.append("Spend the resource the rule names with update_character.")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def roll_history(self: GameMaster, campaign_id: str, briefing_id: str,
                     limit: int = 20) -> str:
        def body(state: CampaignState) -> Reply:
            rolls = list(state.rolls.values())[-max(1, min(limit, 200)):]
            return Reply(gm_only=[
                f"{r.roll_id} {r.purpose}: {r.expression} = {r.total}"
                + (f" → {r.outcome}" if r.outcome else "")
                + (" [secret]" if r.secret else "") + (" [player]" if r.roller != "server" else "")
                + (f" used by {r.used_by}" if r.used_by else "")
                + (" [rerolled]" if r.superseded else "") for r in rolls] or ["No rolls yet."])
        return self._play(campaign_id, briefing_id, body)

    # -- characters --------------------------------------------------------------
    def begin_character(self: GameMaster, campaign_id: str, briefing_id: str, name: str,
                        concept: str = "", player_controlled: bool = True) -> str:
        def body(state: CampaignState) -> Reply:
            if not (name or "").strip():
                raise Refusal("A character needs a name.")
            ch = Character(id=new_local_id(name), name=name.strip(), concept=concept,
                           player_controlled=player_controlled)
            eid, _ = self._record(campaign_id, "character_begun",
                                  {"character": ch.model_dump(mode="json")})
            fields = self._fields(state)
            ruleset = self._ruleset(state)
            gm = ["Sheet fields: " + ", ".join(
                f"{f.name} ({f.type}{', required' if f.required else ''})" for f in fields)]
            if ruleset and ruleset.creation_summary:
                gm.append(f"How characters are made: {ruleset.creation_summary}")
            gm.append("Roll with roll(…) and pass the roll_id to set_character_field, so the "
                      "sheet records where each number came from.")
            return Reply(changed=[f"{eid}: draft character {ch.id} '{ch.name}'"], gm_only=gm)
        return self._play(campaign_id, briefing_id, body)

    def set_character_field(self: GameMaster, campaign_id: str, briefing_id: str,
                            character_id: str, field: str, value: Any = None,
                            roll_id: str | None = None, basis: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            nonlocal value
            ch = self._character(state, character_id)
            if value is None and roll_id and roll_id in state.rolls:
                value = state.rolls[roll_id].total
            if value is None:
                raise Refusal("Give a value (or a roll_id to take the value from).")
            if ch.status != "draft":
                raise Refusal(f"{ch.name} is finished; use update_character for changes.")
            specs = field_map(self._fields(state))
            if field in ("name", "concept"):
                if not str(value or "").strip():
                    raise Refusal(f"{field} can't be empty.")
                ch2 = ch.model_copy(deep=True)
                setattr(ch2, field, str(value).strip())
                eid, _ = self._record(campaign_id, "character_begun",
                                      {"character": ch2.model_dump(mode="json")})
                return Reply(changed=[f"{eid}: {field} → {value}"])
            if field in ("features", "seeds"):
                if not isinstance(value, list):
                    raise Refusal(f"{field} is a list of text.")
                ch2 = ch.model_copy(deep=True)
                setattr(ch2, field, [str(v) for v in value])
                eid, _ = self._record(campaign_id, "character_begun",
                                      {"character": ch2.model_dump(mode="json")})
                return Reply(changed=[f"{eid}: {ch.name} {field} set"])
            if field not in specs:
                raise Refusal(f"'{field}' isn't a field on this sheet.",
                              f"Fields: {', '.join(specs)}, features, seeds.")
            spec = specs[field]
            clean = check_value(spec, value)
            roll = self._check_roll(state, roll_id)
            provenance = None
            numeric = spec.type in ("stat", "resource", "number")
            if roll is not None:
                if numeric and clean != roll.total and not (basis or "").strip():
                    raise Refusal(f"{field} = {clean}, but roll {roll_id} was {roll.total}.",
                                  "Use the roll's total, or give basis saying how the rules "
                                  "turn that roll into this value (e.g. 'max(1, roll + CON "
                                  "mod)', p.19).")
                provenance = f"{roll.expression} [{'; '.join(roll.detail)}] ({roll_id})" + \
                    (f"; {basis.strip()}" if (basis or "").strip() else "")
            elif numeric:
                provenance = check_basis(basis, f"{field} = {clean}")
            elif (basis or "").strip():
                provenance = basis.strip()
            eid, _ = self._record(campaign_id, "character_field_set", {
                "character": character_id, "field": field, "value": clean,
                "provenance": provenance}, roll_id=roll_id)
            return Reply(changed=[f"{eid}: {ch.name} {field} = {clean}"
                                  + (f" ← {provenance}" if provenance else "")])
        return self._play(campaign_id, briefing_id, body)

    def finalize_character(self: GameMaster, campaign_id: str, briefing_id: str,
                           character_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._character(state, character_id)
            if ch.status != "draft":
                raise Refusal(f"{ch.name} is already finished.")
            fields = self._fields(state)
            missing = missing_required(ch, fields)
            if missing:
                raise Refusal(f"{ch.name} is missing: {', '.join(missing)}.",
                              "Set them with set_character_field first.")
            eid, _ = self._record(campaign_id, "character_finalized", {"character": ch.id})
            return Reply(changed=[f"{eid}: {ch.name} joins the party"])
        return self._play(campaign_id, briefing_id, body)

    def import_character(self: GameMaster, campaign_id: str, briefing_id: str, name: str,
                         fields: dict[str, Any], features: list[str] | None = None,
                         seeds: list[str] | None = None, other: dict[str, Any] | None = None,
                         source_ref: str | None = None,
                         mismatches: list[str] | None = None,
                         player_controlled: bool = True) -> str:
        def body(state: CampaignState) -> Reply:
            specs = field_map(self._fields(state))
            clean, extra = {}, dict(other or {})
            for key, value in fields.items():
                if key in specs:
                    clean[key] = check_value(specs[key], value)
                else:
                    extra[key] = value
            ch = Character(id=new_local_id(name), name=name, status="active", fields=clean,
                           features=features or [], seeds=seeds or [], other=extra,
                           player_controlled=player_controlled,
                           provenance={k: f"imported from {source_ref or 'a sheet'}"
                                       for k in clean})
            missing = missing_required(ch, list(specs.values()))
            eid, _ = self._record(campaign_id, "character_imported",
                                  {"character": ch.model_dump(mode="json")})
            reply = Reply(changed=[f"{eid}: imported {ch.id} '{name}'"])
            if extra:
                reply.gm_only.append("kept as other: " + ", ".join(extra))
            if missing:
                reply.gm_only.append("missing fields: " + ", ".join(missing))
            for m in mismatches or []:
                reply.gm_only.append(f"check with the player: {m}")
            return reply
        return self._play(campaign_id, briefing_id, body)

    def get_character(self: GameMaster, campaign_id: str, briefing_id: str,
                      character_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._character(state, character_id)
            lines = [f"{ch.name} ({ch.id}, {ch.status})" + (f" — {ch.concept}"
                                                           if ch.concept else "")]
            for key, value in ch.fields.items():
                prov = ch.provenance.get(key)
                shown = ", ".join(value) or "none" if isinstance(value, list) else value
                lines.append(f"{key}: {shown}" + (f"  ← {prov}" if prov else ""))
            if ch.status == "draft":
                missing = missing_required(ch, self._fields(state))
                if missing:
                    lines.append("still needed: " + ", ".join(missing))
            if ch.conditions:
                lines.append("conditions: " + ", ".join(
                    c.name + (f" ({c.duration})" if c.duration else "") for c in ch.conditions))
            for f in ch.features:
                lines.append(f"feature: {f}")
            for sd in ch.seeds:
                lines.append(f"seed: {sd}")
            for key, value in ch.other.items():
                lines.append(f"other {key}: {value}")
            return Reply(player_facing=lines)
        return self._play(campaign_id, briefing_id, body)

    def update_character(self: GameMaster, campaign_id: str, briefing_id: str,
                         character_id: str, changes: list[dict[str, Any]], reason: str,
                         roll_id: str | None = None, status: str | None = None,
                         basis: str | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            ch = self._character(state, character_id)
            if ch.status == "draft":
                raise Refusal(f"{ch.name} is still a draft.", "finalize_character first.")
            if not (reason or "").strip():
                raise Refusal("Say why (reason).")
            if status and status not in ("active", "dead", "retired"):
                raise Refusal("status is active, dead or retired.")
            roll = self._check_roll(state, roll_id)
            specs = field_map(self._fields(state))
            if roll is None and has_numeric_change(changes or [], specs):
                check_basis(basis, f"{ch.name}'s numbers")
            fields, conditions, described, thresholds = apply_changes(
                ch, specs, changes or [], roll.total if roll else None, basis)
            if not described and not status:
                raise Refusal("No changes given.")
            eid, new = self._record(campaign_id, "character_updated", {
                "character": character_id, "fields": fields,
                "conditions": [c.model_dump() for c in conditions], "described": described,
                "status": status, "basis": basis}, reason=reason, roll_id=roll_id)
            reply = Reply(changed=[f"{eid}: {ch.name}: " + "; ".join(
                described + ([f"status {status}"] if status else []))])
            for text in thresholds:
                aid = f"a_{self.campaigns.next_number(campaign_id)}"
                self._record(campaign_id, "alert_raised", {"id": aid, "text": text})
                reply.gm_only.append(f"ALERT {aid}: {text} — apply the ruleset's rules, then "
                                     "resolve_alert.")
            after = self.campaigns.load(campaign_id)
            if status in ("dead", "retired") and self._avatar_mode(after):
                reply.gm_only.append(f"{ch.name} is {status}. The companions saw it: their "
                                     "loyalty and mood may shift by the rules —")
                reply.gm_only += self._companion_summary(after)
            reply.changed.append(self._party_line(after))
            return reply
        return self._play(campaign_id, briefing_id, body)

    def _party_line(self: GameMaster, state: CampaignState) -> str:
        parts = []
        specs = field_map(self._fields(state))
        for ch in state.characters.values():
            if ch.status == "draft":
                continue
            def rank(key: str) -> int:
                spec = specs.get(key)
                if spec and spec.type == "resource":
                    return 0
                if key.lower() in ("ac", "level", "lv", "armor", "armour"):
                    return 1
                return 2
            ints = [k for k, v in ch.fields.items() if isinstance(v, int)
                    and not k.endswith("_max")]
            nums = []
            for k in sorted(ints, key=rank)[:4]:
                spec = specs.get(k)
                top = ch.fields.get(spec.max_field) if spec and spec.max_field else None
                nums.append(f"{k} {ch.fields[k]}" + (f"/{top}" if top is not None else ""))
            cond = [c.name for c in ch.conditions]
            parts.append(f"{ch.name} ({ch.status}): " + ", ".join(nums + cond))
        return "party: " + (" | ".join(parts) or "no characters yet")

    def party_status(self: GameMaster, campaign_id: str, briefing_id: str) -> str:
        def body(state: CampaignState) -> Reply:
            reply = Reply(player_facing=[self._party_line(state)])
            reply.gm_only += self._companion_summary(state)
            return reply
        return self._play(campaign_id, briefing_id, body)

    def resolve_alert(self: GameMaster, campaign_id: str, briefing_id: str, alert_id: str,
                      outcome: str) -> str:
        def body(state: CampaignState) -> Reply:
            alert = state.alerts.get(alert_id)
            if alert is None or not alert.open:
                raise Refusal(f"No open alert '{alert_id}'.")
            if not (outcome or "").strip():
                raise Refusal("Say how it was resolved.")
            eid, _ = self._record(campaign_id, "alert_resolved",
                                  {"id": alert_id, "outcome": outcome.strip()})
            return Reply(changed=[f"{eid}: {alert.text} — {outcome.strip()}"])
        return self._play(campaign_id, briefing_id, body)

    # -- time and timers -------------------------------------------------------
    def add_timer(self: GameMaster, campaign_id: str, briefing_id: str, label: str, unit: str,
                  every: int | None = None, expires_after: int | None = None,
                  check_expression: str | None = None, check_target: int | None = None,
                  check_compare: str = "<=", table_id: str | None = None,
                  ref: str | None = None, also_counts: list[str] | None = None) -> str:
        def body(state: CampaignState) -> Reply:
            if (every is None) == (expires_after is None):
                raise Refusal("A timer either repeats (every) or counts down (expires_after).")
            if (every or expires_after or 0) < 1:
                raise Refusal("every / expires_after must be at least 1.")
            if check_expression:
                parse(check_expression)
                if check_target is None:
                    raise Refusal("A check needs check_target.")
            if table_id and table_id not in self._tables(state):
                raise Refusal(f"No table '{table_id}'.", "Call list_tables.")
            tid = f"t_{self.campaigns.next_number(campaign_id)}"
            units = [unit, *(also_counts or [])]
            timer = {"id": tid, "label": label, "unit": unit,
                     "also_counts": also_counts or [],
                     "started_at": sum(state.clock.get(u, 0) for u in units), "every": every,
                     "expires_after": expires_after, "check_expression": check_expression,
                     "check_target": check_target, "check_compare": check_compare,
                     "table_id": table_id, "ref": ref}
            eid, _ = self._record(campaign_id, "timer_added", {"timer": timer})
            what = f"every {every} {unit}" if every else f"in {expires_after} {unit}"
            return Reply(changed=[f"{eid}: timer {tid} '{label}' {what}"])
        return self._play(campaign_id, briefing_id, body)

    def remove_timer(self: GameMaster, campaign_id: str, briefing_id: str, timer_id: str,
                     reason: str) -> str:
        def body(state: CampaignState) -> Reply:
            timer = state.timers.get(timer_id)
            if timer is None or not timer.active:
                raise Refusal(f"No active timer '{timer_id}'.")
            eid, _ = self._record(campaign_id, "timer_removed", {"timer": timer_id},
                                  reason=reason)
            return Reply(changed=[f"{eid}: timer {timer_id} '{timer.label}' stopped"])
        return self._play(campaign_id, briefing_id, body)

    def advance_time(self: GameMaster, campaign_id: str, briefing_id: str, amount: int,
                     unit: str, reason: str) -> str:
        def body(state: CampaignState) -> Reply:
            return self._advance(campaign_id, state, amount, unit, reason)
        return self._play(campaign_id, briefing_id, body)

    def _advance(self: GameMaster, campaign_id: str, state: CampaignState, amount: int,
                 unit: str, reason: str) -> Reply:
        if amount < 1:
            raise Refusal("Time only moves forward (amount ≥ 1).")
        if amount > 1000:
            raise Refusal("That is a lot of time at once; advance in smaller steps.")
        eid, _ = self._record(campaign_id, "time_advanced", {"unit": unit, "amount": amount},
                              reason=reason)
        total = state.clock.get(unit, 0) + amount
        reply = Reply(changed=[f"{eid}: +{amount} {unit} (total {total} {unit})"])
        for timer in list(state.timers.values()):
            if not timer.active or unit not in (timer.unit, *timer.also_counts):
                continue
            old = timer.progress(state.clock)
            new = old + amount
            if timer.expires_after is not None:
                end = timer.started_at + timer.expires_after
                if old < end <= new:
                    aid = f"a_{self.campaigns.next_number(campaign_id)}"
                    self._record(campaign_id, "alert_raised",
                                 {"id": aid, "text": f"{timer.label}: time is up"
                                  + (f" ({timer.ref})" if timer.ref else "")})
                    self._record(campaign_id, "timer_removed", {"timer": timer.id},
                                 reason="expired")
                    reply.gm_only.append(f"ALERT {aid}: {timer.label} — time is up")
                continue
            every = timer.every or 1
            fires = (new - timer.started_at) // every - (old - timer.started_at) // every
            for _ in range(min(fires, 20)):
                if not timer.check_expression:
                    reply.gm_only.append(f"timer {timer.id}: {timer.label} is due"
                                         + (f" ({timer.ref})" if timer.ref else ""))
                    continue
                st = self.campaigns.load(campaign_id)
                how = {"target": timer.check_target, "compare": timer.check_compare}
                roll = self._new_roll(campaign_id, st, timer.check_expression,
                                      timer.label, how, secret=True)
                hit = roll.outcome and roll.outcome.startswith("success")
                line = f"{timer.label}: {roll.expression} = {roll.total} → " \
                       f"{'YES' if hit else 'no'} ({roll.roll_id})"
                if hit and timer.table_id:
                    st = self.campaigns.load(campaign_id)
                    table = self._tables(st)[timer.table_id][0]
                    t_roll = self._new_roll(campaign_id, st, table.dice,
                                            f"{timer.label}: {table.name}", None, True)
                    entry = next((x for x in table.entries
                                  if x.min <= t_roll.total <= x.max), None)
                    line += f"; {table.name}: {entry.result if entry else '(no entry)'} " \
                            f"({t_roll.roll_id})"
                reply.gm_only.append(line)
        return reply

    def _time_lines(self: GameMaster, state: CampaignState) -> list[str]:
        lines = []
        if state.clock:
            lines.append("Time elapsed: " + ", ".join(f"{v} {k}" for k, v in state.clock.items()))
        hours = sum(v for k, v in state.clock.items() if k in ("hour", "hours"))
        hours += 24 * sum(v for k, v in state.clock.items() if k in ("day", "days"))
        if hours:
            lines.append(f"Day {hours // 24 + 1}, hour {hours % 24} since the campaign began "
                         "(hours and days only)")
        for t in state.timers.values():
            if not t.active:
                continue
            now_ = t.progress(state.clock)
            if t.expires_after is not None:
                left = t.started_at + t.expires_after - now_
                lines.append(f"timer {t.id} {t.label}: {left} {t.unit} left")
            else:
                lines.append(f"timer {t.id} {t.label}: every {t.every} {t.unit}")
        return lines

    # -- bestiary --------------------------------------------------------------
    def add_bestiary_entry(self: GameMaster, campaign_id: str, briefing_id: str, name: str,
                           stats: dict[str, Any], origin: str, reason: str,
                           ref: str | None = None, checked_pages: list[str] | None = None,
                           not_the_same_as: str | None = None) -> str:
        """Add a creature missing from the ruleset's bestiary, after making sure it isn't
        already there under another name and wasn't simply missed when the book was imported.
        origin: 'book' (its stat block is in the rulebook: ref required), 'adventure' (defined
        by the adventure), or 'ruling' (built by the GM from the rules)."""
        def body(state: CampaignState) -> Reply:
            ruleset = self._ruleset(state)
            if ruleset is None:
                raise Refusal("This campaign has no ruleset.")
            if origin not in ("book", "adventure", "ruling"):
                raise Refusal("origin is book, adventure or ruling.")
            if not (name or "").strip() or not stats or "hp" not in stats:
                raise Refusal("Give the name and the stats, including hp.")
            if not (reason or "").strip():
                raise Refusal("Say why it's being added (reason).")
            # 1. already in the bestiary under another name?
            same = _match_creature(ruleset.bestiary, name, None)
            words = set(re.findall(r"[a-z]{3,}", name.lower()))
            close = [c for c in ruleset.bestiary
                     if words & set(re.findall(r"[a-z]{3,}", f"{c.name} {c.id}".lower()))]
            if same is not None:
                raise Refusal(f"'{name}' is already in the bestiary as {same.name} ({same.id}).",
                              f"Use stat_block '{same.name}' on the creature (correct_world).")
            if close and not_the_same_as is None:
                raise Refusal("The bestiary has similar entries: "
                              + ", ".join(f"{c.name} ({c.id})" for c in close[:6]) + ".",
                              "If one of them is this creature, use it. If not, pass "
                              "not_the_same_as with the ids you checked.")
            sources = sorted(ruleset_sources(ruleset))
            # 2. its stat block really is on the cited rulebook page
            if origin == "book":
                if not ref:
                    raise Refusal("A creature from the rulebook needs ref to its stat block.",
                                  "search_source for it, then cite the page.")
                sid, spec = parse_ref(ref)
                if sources and sid not in sources:
                    raise Refusal(f"{ref} isn't in this ruleset's rulebook ({', '.join(sources)}).")
                pages = parse_pages(spec, self.sources.manifest(sid)["page_count"])
                text = " ".join(self.sources.page_text(sid, n) for n in pages).lower()
                key = max(words, key=len) if words else name.lower()
                if key not in text:
                    raise Refusal(f"'{name}' doesn't appear on {ref}.",
                                  "Check the page (read_source / view_source_page) and cite the "
                                  "one with its stat block.")
            # 3. not in the book? make sure the rulebook really doesn't have it
            else:
                hits = []
                for sid in sources:
                    hits += [h["ref"] for h in self.sources.search(name, sid, 10)]
                unchecked = [h for h in hits if h not in (checked_pages or [])]
                if unchecked:
                    raise Refusal(f"The rulebook mentions '{name}' on: {', '.join(unchecked)}. "
                                  "Its stat block may be there and was missed at import.",
                                  "Read those pages. If the stat block is there, add it with "
                                  "origin 'book' and that ref; if not, pass checked_pages with "
                                  "them.")
            cid_ = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:60] or "creature"
            creature = Creature(id=cid_, name=name.strip(), stats=stats, ref=ref, origin=origin,
                                note=f"added in play ({state.campaign_id}): {reason.strip()}")
            ruleset.bestiary.append(creature)
            self.rulesets.write(ruleset)
            eid, _ = self._record(campaign_id, "canon_recorded", {
                "fact": f"Bestiary: added {creature.name} ({origin}"
                        + (f", {ref}" if ref else "") + f") — {reason.strip()}",
                "about": [], "author": "gm", "improvised": origin == "ruling"})
            return Reply(changed=[f"{eid}: {creature.name} added to the {ruleset.id} bestiary "
                                  f"as {creature.id}"],
                         gm_only=["Every creature naming this stat block now takes its numbers "
                                  "from it, in any world using this ruleset. It is folded into "
                                  "the ruleset skill's notes next time it is built."])
        return self._play(campaign_id, briefing_id, body)

    # -- rulings ---------------------------------------------------------------
    def add_ruling(self: GameMaster, campaign_id: str, briefing_id: str, ruling: str,
                   ref: str | None = None, scope: str = "ruleset") -> str:
        def body(state: CampaignState) -> Reply:
            if scope not in ("ruleset", "campaign"):
                raise Refusal("scope is ruleset (every campaign with these rules) or campaign "
                              "(this campaign only, e.g. an adventure's danger level).")
            if scope == "campaign":
                if not (ruling or "").strip():
                    raise Refusal("A ruling needs text.")
                eid, _ = self._record(campaign_id, "canon_recorded", {
                    "fact": f"Ruling: {ruling.strip()}" + (f" (closest rule: {ref})" if ref
                                                          else ""),
                    "about": [], "author": "gm", "improvised": False})
                return Reply(changed=[f"{eid}: campaign ruling recorded"])
            ruleset = self._ruleset(state)
            if ruleset is None:
                raise Refusal("This campaign has no ruleset to add rulings to.")
            if not (ruling or "").strip():
                raise Refusal("A ruling needs text.")
            text = ruling.strip() + (f" (closest rule: {ref})" if ref else "")
            ruleset.house_rulings.append(text)
            self.rulesets.write(ruleset)
            return Reply(changed=[f"ruling added to {ruleset.id}: {text}"],
                         gm_only=["It applies to every campaign using this ruleset and is "
                                  "folded into the skill next time it is built."])
        return self._play(campaign_id, briefing_id, body)

    def _play_due(self: GameMaster, state: CampaignState) -> list[str]:
        return [f"(open) alert {a.id}: {a.text} — resolve_alert when handled"
                for a in state.alerts.values() if a.open]
