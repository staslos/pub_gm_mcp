import re

import pytest

from pub_gm_mcp import dice


def _id(text):
    return re.search(r"imported (\S+)", text).group(1)


@pytest.fixture
def party(gm):
    cid = re.search(r"with id (\S+)\.", gm.create_campaign(
        "Avatar", settings={"control_mode": "avatar"})).group(1)
    bid = re.search(r"briefing_id: (br_\w+)", gm.open_table(cid)).group(1)
    fields = {"health_max": 6, "health": 6}
    hero = _id(gm.import_character(cid, bid, "Hero", dict(fields)))
    bors = _id(gm.import_character(cid, bid, "Bors", dict(fields), player_controlled=False))
    return gm, cid, bid, hero, bors


def test_avatar_mode_reminds_until_set_up(party):
    gm, cid, bid, hero, bors = party
    out = gm.party_status(cid, bid)
    assert "no avatar chosen: set_avatar" in out
    assert "Bors has no companion profile" not in out  # nobody is a companion before an avatar
    gm.set_avatar(cid, bid, hero)
    out = gm.party_status(cid, bid)
    assert "Avatar: Hero" in out and "Bors has no companion profile: set_companion" in out
    gm.set_companion(cid, bid, bors, profile={"personality": "gruff", "fears": "the dark"},
                     loyalty="morale 7", loyalty_rule="src:x#p9")
    out = gm.open_table(cid)
    assert "Companion Bors: loyalty morale 7" in out and "no companion profile" not in out


def test_avatar_is_not_a_companion(party):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    assert gm.request(cid, bid, hero, "carry this").startswith("REFUSED")
    assert gm.set_companion(cid, bid, hero, mood="fine").startswith("REFUSED")


def test_request_gives_context_and_the_gm_decides(party):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    gm.set_companion(cid, bid, bors, profile={"values": "never leaves a friend"},
                     loyalty="morale 7")
    out = gm.request(cid, bid, bors, "hold the bridge alone", risk="deadly")
    gm_only = out.split("GM-ONLY")[1]
    assert "never leaves a friend" in gm_only and "morale 7" in gm_only
    assert "companion_decides" in gm_only
    rid = re.search(r"(r_\d+)", gm.roll(cid, bid, "2d6", "Bors morale")).group(1)
    out = gm.companion_decides(cid, bid, bors, "refuses, offers to hold it together", "rolled "
                               "under morale", roll_id=rid)
    assert "Bors decides" in out
    assert gm.companion_decides(cid, bid, bors, "again", "reuse",
                                roll_id=rid).startswith("REFUSED")
    view = gm.companion_view(cid, bid, bors)
    assert "asked: hold the bridge alone (risk: deadly)" in view and f"[{rid}]" in view


def test_no_built_in_loyalty_rule(party):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    out = gm.request(cid, bid, bors, "scout ahead")
    assert "names no loyalty rule: judge from the profile" in out


def test_intent_is_secret_fate_dice(party, monkeypatch):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    monkeypatch.setattr(dice, "roll_die", lambda sides: 5)
    out = gm.companion_intent(cid, bid, bors, "pocket the gem", "likely")
    assert "(the GM rolls in secret)" in out.split("GM-ONLY")[0]
    assert "answer: YES" in out
    assert "intent: pocket the gem? yes (likely)" in gm.companion_view(cid, bid, bors)
    assert gm.companion_intent(cid, bid, bors, "x", "certain").startswith("REFUSED")


def test_loyalty_changes_are_recorded(party):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    gm.set_companion(cid, bid, bors, loyalty="morale 7")
    out = gm.adjust_loyalty(cid, bid, bors, "morale 8", "fair share of the hoard")
    assert "morale 7 → morale 8" in out
    assert "loyalty morale 8" in gm.party_status(cid, bid)


def test_goals_need_full_depth(party):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    assert gm.set_companion(cid, bid, bors, goal="steal the idol").startswith("REFUSED")
    gm.set_campaign_setting(cid, bid, "companion_depth", "full")
    gm.set_companion(cid, bid, bors, goal="steal the idol")
    assert "goal (hidden): steal the idol" in gm.companion_view(cid, bid, bors)


def test_avatar_death_asks_for_a_new_avatar(party):
    gm, cid, bid, hero, bors = party
    gm.set_avatar(cid, bid, hero)
    gm.set_companion(cid, bid, bors, loyalty="loyal")
    out = gm.update_character(cid, bid, hero, [], "fell in the pit", status="dead")
    assert "The companions saw it" in out and "Companion Bors: loyalty loyal" in out
    assert "the player chooses a surviving companion (set_avatar)" in out
    gm.set_avatar(cid, bid, bors)
    assert "Avatar: Bors" in gm.party_status(cid, bid)
    assert gm.set_avatar(cid, bid, hero).startswith("REFUSED")


def test_party_mode_shows_no_companion_noise(gm, campaign):
    cid, bid = campaign
    gm.import_character(cid, bid, "Solo", {"health_max": 4, "health": 4})
    out = gm.party_status(cid, bid).split("ALLOWED NOW")[0]
    assert "Avatar" not in out and "companion" not in out.lower()
