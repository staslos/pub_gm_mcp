import json
import re

import pytest

from pub_gm_mcp.briefing import BriefingTokens, Section, compose, newest
from pub_gm_mcp.campaign import Campaigns
from pub_gm_mcp.events import Event, EventLog
from pub_gm_mcp.library import Library, check_id, resolve_data_dir
from pub_gm_mcp.reply import Refusal, Reply


# -- library -----------------------------------------------------------------

def test_data_dir_defaults_outside_repo(monkeypatch, tmp_path):
    monkeypatch.delenv("PUB_GM_DATA_DIR", raising=False)
    assert resolve_data_dir().name == ".pub-gm-mcp"
    monkeypatch.setenv("PUB_GM_DATA_DIR", str(tmp_path / "lib"))
    assert resolve_data_dir() == (tmp_path / "lib").resolve()


@pytest.mark.parametrize("bad", ["../etc", "A", "", "x/y", "a" * 65])
def test_ids_are_checked(bad):
    with pytest.raises(Refusal):
        check_id(bad)


def test_library_starts_empty(tmp_path):
    lib = Library(tmp_path)
    lib.ensure()
    assert lib.is_empty()
    assert lib.new_id("campaigns", "My Big Game!").startswith("my_big_game-")


# -- event log ---------------------------------------------------------------

def test_event_log_appends_in_sequence(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    log.append(Event(id=log.next_id(), type="x"))
    log.append(Event(id=log.next_id(), type="y"))
    assert [e.id for e in EventLog(tmp_path / "events.jsonl").read_all()] == [
        "ev_000001", "ev_000002"]
    with pytest.raises(ValueError):
        log.append(Event(id="ev_000009", type="z"))


# -- campaigns ---------------------------------------------------------------

def test_campaign_state_is_folded_from_events(tmp_path):
    lib = Library(tmp_path)
    store = Campaigns(lib)
    state = store.create("Blackwater", {"steering": "free"})
    store.append(state.campaign_id, "setting_changed", {"key": "control_mode", "value": "avatar"})
    (lib.dir("campaigns", state.campaign_id) / "snapshot.json").unlink()
    rebuilt = store.load(state.campaign_id)
    assert rebuilt.settings.steering == "free"
    assert rebuilt.settings.control_mode == "avatar"
    assert rebuilt.last_event_id == "ev_000002"


def test_invalid_setting_is_refused_and_not_recorded(tmp_path):
    store = Campaigns(Library(tmp_path))
    state = store.create("C")
    with pytest.raises(Refusal) as exc:
        store.append(state.campaign_id, "setting_changed", {"key": "steering", "value": "loose"})
    assert "free, guided, scripted" in exc.value.fix
    assert len(store.events(state.campaign_id)) == 1


def test_missing_world_is_refused(tmp_path):
    store = Campaigns(Library(tmp_path))
    with pytest.raises(Refusal):
        store.create("C", {"world_id": "nowhere"})


def test_retcon_undoes_without_deleting(tmp_path):
    store = Campaigns(Library(tmp_path))
    cid = store.create("C").campaign_id
    ev, _ = store.append(cid, "setting_changed", {"key": "steering", "value": "scripted"})
    _, state = store.retcon(cid, ev.id, "wrong setting")
    assert state.settings.steering == "guided"
    assert [e.type for e in store.events(cid)] == ["campaign_created", "setting_changed", "retcon"]
    with pytest.raises(Refusal):
        store.retcon(cid, ev.id, "again")
    with pytest.raises(Refusal):
        store.retcon(cid, "ev_000001", "creation")
    with pytest.raises(Refusal):
        store.retcon(cid, "ev_000003", "a retcon")
    with pytest.raises(Refusal):
        store.retcon(cid, ev.id, "  ")


# -- reply and briefing ------------------------------------------------------

def test_reply_layout_has_every_section():
    text = Reply(player_facing=["A cold wind."], allowed=["look"]).render()
    for title in ("PLAYER-FACING:", "GM-ONLY: none", "CHANGED: none", "DUE: none", "ALLOWED NOW:"):
        assert title in text


def test_tokens_go_stale_when_reissued():
    tokens = BriefingTokens()
    first = tokens.issue("c")
    second = tokens.issue("c")
    tokens.check("c", second)
    with pytest.raises(Refusal, match="stale"):
        tokens.check("c", first)
    with pytest.raises(Refusal, match="No briefing"):
        tokens.check("other", second)


def test_briefing_caps_what_grows_and_keeps_the_rest():
    shown, older = newest([f"event {i}" for i in range(20)], 12)
    assert shown[0] == "event 8" and shown[-1] == "event 19" and older == 8
    assert newest(["a"], 5) == (["a"], 0)
    text = compose("# B", [Section("Rules", ["keep me"] * 300),
                           Section("Story", shown, trimmed=older)])
    assert text.count("keep me") == 300          # no overall budget cuts anything
    assert "(8 older not shown" in text


# -- game master (tool layer) ------------------------------------------------

def test_first_run_explains_personal_library(gm):
    text = gm.open_table()
    assert "ships no game content" in text
    assert "personal play only" in text


def test_play_tools_require_a_current_briefing(gm, campaign):
    cid, bid = campaign
    refused = gm.history(cid, "br_000000000000")
    assert refused.startswith("REFUSED")
    assert "open_table" in refused
    newer = re.search(r"briefing_id: (br_\w+)", gm.open_table(cid)).group(1)
    assert gm.history(cid, bid).startswith("REFUSED")  # old briefing is now stale
    assert "GM-ONLY" in gm.history(cid, newer)


def test_setting_change_flows_into_briefing(gm, campaign):
    cid, bid = campaign
    reply = gm.set_campaign_setting(cid, bid, "steering", "free", reason="player wants a sandbox")
    assert "steering guided → free" in reply
    briefing = gm.open_table(cid)
    assert "steering: free" in briefing
    assert "player wants a sandbox" in briefing


def test_refusal_changes_nothing(gm, campaign):
    cid, bid = campaign
    reply = gm.set_campaign_setting(cid, bid, "colour", "blue")
    assert reply.startswith("REFUSED") and "Nothing was changed." in reply
    assert len(gm.campaigns.events(cid)) == 1


def test_history_and_retcon_via_tools(gm, campaign):
    cid, bid = campaign
    gm.set_campaign_setting(cid, bid, "control_mode", "avatar")
    assert "ev_000002 setting_changed" in gm.history(cid, bid)
    gm.retcon(cid, bid, "ev_000002", "misheard the player")
    hist = gm.history(cid, bid, target="ev_000002")
    assert "[retconned]" in hist
    assert "control_mode: party" in gm.open_table(cid)


def test_log_exchange_writes_transcript(gm, campaign):
    cid, bid = campaign
    gm.log_exchange(cid, bid, "Player", "I open the door.")
    path = gm.library.dir("campaigns", cid) / "transcript.jsonl"
    record = json.loads(path.read_text().strip())
    assert record["speaker"] == "Player" and record["chapter"] == 1


def test_library_overview_lists_campaigns(gm, campaign):
    cid, _ = campaign
    assert cid in gm.open_table()


def test_unknown_campaign_is_refused(gm):
    assert gm.open_table("no-such-campaign").startswith("REFUSED")
    assert gm.open_table("../escape").startswith("REFUSED")


# -- MCP server --------------------------------------------------------------

async def test_server_registers_tools_with_instructions(tmp_path):
    from pub_gm_mcp.server import build_server

    mcp, _ = build_server(tmp_path)
    names = {t.name for t in await mcp.list_tools()}
    assert {"open_table", "create_campaign", "set_campaign_setting", "history", "retcon",
            "log_exchange"} <= names
    assert "open_table first" in mcp.instructions


def test_refusals_are_logged(gm, campaign):
    cid, bid = campaign
    gm.set_campaign_setting(cid, bid, "colour", "blue")
    gm.retcon(cid, bid, "ev_999999", "nothing")
    log = gm.refusal_log(cid, bid)
    assert "set_campaign_setting: 'colour' is not a campaign setting." in log
    assert "retcon: No event 'ev_999999'" in log
