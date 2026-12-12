import copy
import re

import pytest

from pub_gm_mcp import dice
from pub_gm_mcp.dice import evaluate, parse, read
from pub_gm_mcp.reply import Refusal
from worldfix import VALE


def _rid(text):
    return re.search(r"(r_\d+)", text).group(1)


# -- dice maths ------------------------------------------------------------------

def test_expressions_parse_and_reject():
    assert len(parse("2d6+1-1d4")) == 3
    for bad in ("", "2x6", "0d6", "d1", "101d6", "2d6kh3", "d6 d6"):
        with pytest.raises(Refusal):
            parse(bad)


def test_evaluate_with_fixed_dice(monkeypatch):
    values = iter([6, 2, 5, 1])
    monkeypatch.setattr(dice, "roll_die", lambda sides: next(values))
    out = evaluate("3d6kh2+1")
    assert out.total == 6 + 5 + 1 and out.kept == [6, 5]


def test_exploding(monkeypatch):
    values = iter([6, 6, 3])
    monkeypatch.setattr(dice, "roll_die", lambda sides: next(values))
    assert evaluate("1d6!").total == 15


def test_reads():
    assert read(12, [], {"target": 12}).startswith("success")
    assert read(5, [], {"target": 12, "compare": "<="}).startswith("success")
    bands = {"bands": [{"max": 6, "label": "miss"}, {"max": 9, "label": "partial"},
                       {"label": "hit"}]}
    assert [read(t, [], bands) for t in (4, 8, 11)] == ["miss", "partial", "hit"]
    assert read(0, [6, 2, 5], {"successes": {"compare": ">=", "value": 5}}) == "2 successes"


# -- tools -------------------------------------------------------------------------

@pytest.fixture
def play(gm):
    gm.save_world_skeleton(copy.deepcopy(VALE))
    cid = re.search(r"with id (\S+)\.", gm.create_campaign("Dice", world_id="vale")).group(1)
    bid = re.search(r"briefing_id: (br_\w+)", gm.open_table(cid)).group(1)
    return gm, cid, bid


def test_roll_and_history(play):
    gm, cid, bid = play
    out = gm.roll(cid, bid, "d20+2", "climb the wall", read_as={"target": 12})
    first = _rid(out)
    assert "climb the wall" in out and "vs 12" in out
    assert gm.roll(cid, bid, "d20", "").startswith("REFUSED")
    secret = gm.roll(cid, bid, "d6", "ambush?", secret=True)
    assert "(the GM rolls in secret)" in secret.split("GM-ONLY")[0]
    assert "ambush?" in secret.split("GM-ONLY")[1]
    hist = gm.roll_history(cid, bid)
    assert first in hist and _rid(secret) in hist and "[secret]" in hist


def test_roll_ids_are_never_reused(play):
    gm, cid, bid = play
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 6, "health": 6})).group(1)
    ev = re.search(r"(ev_\d+)", gm.update_character(
        cid, bid, chid, [{"field": "health", "op": "sub", "value": 1}], "scratch",
        basis="thorn scratch: 1 damage, GM ruling")).group(1)
    gm.retcon(cid, bid, ev, "never happened")
    ids = [_rid(gm.roll(cid, bid, "d6", f"roll {i}")) for i in range(3)]
    assert len(set(ids)) == 3


def test_resolve_check_names_modifiers(play):
    gm, cid, bid = play
    out = gm.resolve_check(cid, bid, "pick the lock", expression="d20",
                           modifiers=[{"name": "DEX", "value": 2, "source": "sheet"},
                                      {"name": "rusty lock", "value": -1}],
                           target=12, rule_ref="src:rules#p30")
    assert "d20+1" in out and "DEX +2 (sheet)" in out and "rusty lock -1" in out
    assert gm.resolve_check(cid, bid, "x", template="nope").startswith("REFUSED")


def test_tables_and_oracle(play):
    gm, cid, bid = play
    assert "vale_encounters" in gm.list_tables(cid, bid)
    out = gm.roll_table(cid, bid, "vale_encounters")
    assert "Vale encounters:" in out and ("sheep" in out or "bandits" in out)
    oracle = gm.oracle(cid, bid, "Is the ferryman awake?", "likely")
    assert "2d6kh1" in oracle and ("answer: YES" in oracle or "answer: NO" in oracle)


def test_physical_rolls_only_when_set(play):
    gm, cid, bid = play
    assert gm.record_player_roll(cid, bid, "d20", 14, "attack").startswith("REFUSED")
    gm.set_campaign_setting(cid, bid, "player_rolls", "physical")
    assert "player rolled 14" in gm.record_player_roll(cid, bid, "d20", 14, "attack")
    assert gm.record_player_roll(cid, bid, "d20", 25, "attack").startswith("REFUSED")


def test_character_creation_with_roll_provenance(play):
    gm, cid, bid = play
    made = gm.begin_character(cid, bid, "Wren", concept="poacher")
    chid = re.search(r"draft character (\S+)", made).group(1)
    r = _rid(gm.roll(cid, bid, "2d6+4", "Wren's max health"))
    total = gm.campaigns.load(cid).rolls[r].total
    assert gm.set_character_field(cid, bid, chid, "health_max", total + 1,
                                  roll_id=r).startswith("REFUSED")
    assert "←" in gm.set_character_field(cid, bid, chid, "health_max", total, roll_id=r)
    assert "already used" in gm.set_character_field(cid, bid, chid, "health", total, roll_id=r)
    assert "missing: health" in gm.finalize_character(cid, bid, chid)
    assert "Where does 'health" in gm.set_character_field(cid, bid, chid, "health", total)
    assert gm.set_character_field(cid, bid, chid, "health", total,
                                  basis="because").startswith("REFUSED")
    gm.set_character_field(cid, bid, chid, "health", total, basis="starts at health_max, p.3")
    assert "→ Wren Tallow" in gm.set_character_field(cid, bid, chid, "name", "Wren Tallow")
    gm.set_character_field(cid, bid, chid, "gear", ["bow", "rope"])
    assert "joins the party" in gm.finalize_character(cid, bid, chid)
    sheet = gm.get_character(cid, bid, chid)
    assert f"health_max: {total}" in sheet and "2d6+4" in sheet


def test_update_character_checks(play):
    gm, cid, bid = play
    out = gm.import_character(cid, bid, "Bram", {"health_max": 8, "health": 8,
                                                 "gear": ["torch", "spear"], "class": "guard"},
                              source_ref="src:sheet#p1", mismatches=["AC looks one too high"])
    chid = re.search(r"imported (\S+)", out).group(1)
    assert "kept as other: class" in out and "AC looks one too high" in out
    r = _rid(gm.roll(cid, bid, "1d4", "goblin dagger"))
    dmg = gm.campaigns.load(cid).rolls[r].total
    assert gm.update_character(cid, bid, chid, [{"field": "health", "op": "sub",
                                                 "value": dmg + 1}], "stabbed",
                               roll_id=r).startswith("REFUSED")
    hit = gm.update_character(cid, bid, chid, [{"field": "health", "op": "sub", "value": dmg}],
                              "stabbed by a goblin", roll_id=r)
    assert f"health 8 → {8 - dmg}" in hit
    assert gm.update_character(cid, bid, chid, [{"field": "gear", "op": "remove_item",
                                                 "value": "sword"}], "x").startswith("REFUSED")
    gm.update_character(cid, bid, chid, [{"field": "gear", "op": "remove_item",
                                          "value": "torch"}], "torch burned out")
    assert gm.update_character(cid, bid, chid, [{"field": "health", "op": "sub", "value": 20}],
                               "fell into the gorge").startswith("REFUSED")
    down = gm.update_character(cid, bid, chid, [{"field": "health", "op": "sub", "value": 20}],
                               "fell into the gorge", basis="100 ft fall, damage per rule p.9")
    aid = re.search(r"ALERT (a_\d+)", down).group(1)
    assert "health" in down and "→ 0" in down
    assert f"alert {aid}" in gm.open_table(cid)
    bid = re.search(r"briefing_id: (br_\w+)", gm.open_table(cid)).group(1)
    assert f"alert {aid}" in gm.party_status(cid, bid)  # DUE rides on every reply
    gm.resolve_alert(cid, bid, aid, "Bram is dying; companions carry him")
    assert f"alert {aid}" not in gm.open_table(cid)


def test_spend_is_refused_when_short(play):
    gm, cid, bid = play
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 4, "health": 1})).group(1)
    assert "can't spend" in gm.update_character(cid, bid, chid, [{"field": "health", "op": "spend",
                                                                    "value": 2}], "blood magic")


def test_reroll_needs_a_rule(play):
    gm, cid, bid = play
    r = _rid(gm.roll(cid, bid, "d20", "save vs poison", read_as={"target": 15}))
    assert gm.reroll(cid, bid, r, "luck", "").startswith("REFUSED")
    out = gm.reroll(cid, bid, r, "spent a luck token", "src:rules#p12")
    assert "reroll" in out
    assert "rerolled" in gm.reroll(cid, bid, r, "again", "p12")


def test_rolls_cannot_be_retconned_but_their_uses_can(play):
    gm, cid, bid = play
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 6, "health": 6})).group(1)
    r = _rid(gm.roll(cid, bid, "1d4", "trap"))
    dmg = gm.campaigns.load(cid).rolls[r].total
    hit = gm.update_character(cid, bid, chid, [{"field": "health", "op": "sub", "value": dmg}],
                              "dart trap", roll_id=r)
    roll_event = re.search(r"(ev_\d+)", gm.history(cid, bid, target=r)).group(1)
    assert "Rolls stand" in gm.retcon(cid, bid, roll_event, "wrong die")
    use = re.search(r"(ev_\d+)", hit).group(1)
    assert gm.retcon(cid, bid, use, "the trap missed her").startswith("PLAYER-FACING")
    imported = re.search(r"(ev_\d+)", gm.history(cid, bid, target=chid)).group(1)
    gm.update_character(cid, bid, chid, [{"field": "health", "op": "sub", "value": 1}], "fall",
                        basis="short fall: 1 damage, ruling")
    assert "later events" in gm.retcon(cid, bid, imported, "she was never here")


def test_timers_fire_on_advance(play, monkeypatch):
    gm, cid, bid = play
    gm.add_timer(cid, bid, "Torch (Wren)", "turn", expires_after=6, ref="p.88")
    gm.add_timer(cid, bid, "Random encounter check", "turn", every=2,
                 check_expression="1d6", check_target=1, table_id="vale_encounters")
    assert gm.add_timer(cid, bid, "bad", "turn").startswith("REFUSED")
    monkeypatch.setattr(dice, "roll_die", lambda sides: 1)
    out = gm.advance_time(cid, bid, 4, "turn", "searched two rooms")
    assert out.count("Random encounter check: 1d6 = 1 → YES") == 2 and "sheep" in out
    assert "Torch (Wren): 2 turn left" in gm.open_table(cid)
    bid = re.search(r"briefing_id: (br_\w+)", gm.open_table(cid)).group(1)
    out = gm.advance_time(cid, bid, 2, "turn", "walked on")
    assert "Torch (Wren) — time is up" in out
    assert "Torch (Wren): time is up" in gm.party_status(cid, bid)


def test_briefing_survives_processes(gm, campaign, tmp_path):
    from pub_gm_mcp.app import GameMaster
    cid, bid = campaign
    other = GameMaster(gm.library.root)     # e.g. the shell runner next to the server
    assert other.history(cid, bid).startswith("PLAYER-FACING")


def test_contest_and_template_without_target(play):
    gm, cid, bid = play
    out = gm.contest(cid, bid, "initiative", "party", "d20", "goblins", "d20",
                     a_modifiers=[{"name": "DEX", "value": 1}])
    assert ("party wins" in out or "goblins wins" in out) and "d20+1" in out
    gm.save_ruleset_skeleton({"id": "mini", "name": "Mini", "origin": "original",
                              "check_templates": [{"id": "init", "name": "Initiative",
                                                   "expression": "d20",
                                                   "read": {"compare": ">="}}]})
    gm.set_campaign_setting(cid, bid, "ruleset_id", "mini")
    out = gm.resolve_check(cid, bid, "initiative", template="init")
    assert out.startswith("PLAYER-FACING") and "→" not in out.split("\n")[1]


def test_roll_with_basis_for_rules_effects(play):
    gm, cid, bid = play
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 6, "health": 0})).group(1)
    r = _rid(gm.roll(cid, bid, "d20", "death timer"))
    total = gm.campaigns.load(cid).rolls[r].total
    other = 1 if total != 1 else 2
    assert gm.update_character(cid, bid, chid, [{"field": "health", "op": "add",
                                                 "value": other}], "rises",
                               roll_id=r).startswith("REFUSED")
    out = gm.update_character(cid, bid, chid, [{"field": "health", "op": "add", "value": other}],
                              "rises", roll_id=r, basis="nat 20 on death timer: rise at 1 HP")
    assert f"health 0 → {other}" in out


def test_gear_quantities(play):
    gm, cid, bid = play
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 4, "health": 4, "gear": ["Rations x3", "Rope"]})).group(1)
    out = gm.update_character(cid, bid, chid, [{"field": "gear", "op": "remove_item",
                                                 "value": "rations"}], "ate")
    assert "-Rations" in out
    assert "Rations x2" in gm.get_character(cid, bid, chid)
    gm.update_character(cid, bid, chid, [{"field": "gear", "op": "add_item",
                                          "value": "Rations x2"}], "bought")
    assert "Rations x4" in gm.get_character(cid, bid, chid)
    assert "only 4" in gm.update_character(cid, bid, chid, [{"field": "gear", "op": "remove_item",
                                                            "value": "Rations x5"}], "x")


def test_roll_minimum(play, monkeypatch):
    gm, cid, bid = play
    monkeypatch.setattr(dice, "roll_die", lambda sides: 1)
    out = gm.roll(cid, bid, "1d4-3", "death timer", minimum=1)
    assert "= 1" in out and "raised to the minimum 1" in out
