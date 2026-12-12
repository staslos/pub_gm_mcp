import copy
import re
import zipfile

import pytest

from worldfix import VALE

RULES = {
    "id": "testgame", "name": "Test Game", "edition": "1e", "origin": "original",
    "terms": {"HP": "hit points"},
    "dice": "Roll d20 + modifier, meet or beat the target.",
    "check_templates": [{"id": "stat_check", "name": "Stat check", "expression": "d20",
                         "read": {"compare": ">="}, "modifiers_hint": "stat modifier"}],
    "character_fields": [
        {"name": "str", "type": "stat"},
        {"name": "hp_max", "type": "number"},
        {"name": "hp", "type": "resource", "min": 0, "max_field": "hp_max", "threshold": 0,
         "note": "dying, see p.9"},
        {"name": "gear", "type": "list", "required": False},
    ],
    "creation_summary": "Roll 3d6 for STR; HP is d8.",
    "tables": [{"id": "reaction", "name": "Reaction", "dice": "2d6",
                "entries": [{"min": 2, "max": 6, "result": "hostile"},
                            {"min": 7, "max": 12, "result": "friendly"}]}],
}
PRIMER = ("# Test Game\nRoll d20 and add your modifier.\n\n## Not this system\n"
          "- No death saves: at 0 HP you are dying (p.9).")


def test_guidelines(gm):
    text = gm.get_import_guidelines("ruleset")
    assert "personal library" in text and "Not this system" in text
    assert "Layers" in gm.get_import_guidelines("world")
    assert gm.get_import_guidelines("spaceship").startswith("REFUSED")


def test_ruleset_skeleton_validation(gm):
    bad = copy.deepcopy(RULES)
    bad["character_fields"][2]["max_field"] = "nope"
    assert gm.save_ruleset_skeleton(bad).startswith("REFUSED")
    assert "Saved ruleset testgame" in gm.save_ruleset_skeleton(copy.deepcopy(RULES))


def test_skill_build_and_notes_folding(gm):
    gm.save_ruleset_skeleton(copy.deepcopy(RULES))
    assert "Not this system" in gm.save_skill_primer("testgame", "Test Game rules", "no section")
    gm.save_skill_primer("testgame", "Rules for Test Game, a d20 game.", PRIMER)
    gm.save_skill_topic("testgame", "Combat", "when a fight starts", "Initiative is d6.")
    built = gm.build_skill("testgame")
    assert "version 1" in built and "own account only" in built
    zpath = re.search(r"at (\S+\.zip)\.", built).group(1)
    with zipfile.ZipFile(zpath) as zf:
        names = zf.namelist()
        skill_md = zf.read("testgame-rules/SKILL.md").decode()
    assert "testgame-rules/combat.md" in names
    assert skill_md.startswith("---\nname: testgame-rules\ndescription: Rules for Test Game")
    assert "`combat.md`: when a fight starts" in skill_md
    # notes from play are pending until the next build
    gm.save_note("rulesets", "testgame", "Torch underwater", "Torches go out underwater.")
    assert "torch_underwater" in gm.skill_status("testgame")
    second = gm.build_skill("testgame")
    assert "version 2" in second and "Folded in pending notes: torch_underwater" in second
    assert "pending notes: none" in gm.skill_status("testgame")
    assert "Torches go out underwater" in gm.read_note("rulesets", "testgame", "notes-from-play")
    assert "Not this system" in gm.read_note("rulesets", "testgame", "primer")


def test_campaign_uses_ruleset_fields_templates_and_rulings(gm):
    gm.save_ruleset_skeleton(copy.deepcopy(RULES))
    gm.save_skill_primer("testgame", "Rules for Test Game.", PRIMER)
    gm.build_skill("testgame")
    gm.save_world_skeleton(copy.deepcopy(VALE))
    cid = re.search(r"with id (\S+)\.", gm.create_campaign(
        "Full", world_id="vale", ruleset_id="testgame")).group(1)
    briefing = gm.open_table(cid)
    assert "Load the skill 'testgame-rules' (version 1)" in briefing
    assert "stat_check (d20)" in briefing
    bid = re.search(r"briefing_id: (br_\w+)", briefing).group(1)
    made = gm.begin_character(cid, bid, "Ilse")
    assert "str (stat, required)" in made and "Roll 3d6 for STR" in made
    check = gm.resolve_check(cid, bid, "lift the gate", template="stat_check",
                             modifiers=[{"name": "STR", "value": 1}], target=14)
    assert "d20+1" in check and "vs 14" in check
    assert "Reaction" in gm.list_tables(cid, bid)
    gm.add_ruling(cid, bid, "Swimming in armour needs a STR check each round.", ref="p.12")
    assert "House ruling: Swimming in armour" in gm.open_table(cid)


def test_upsert_world_items_layer_by_layer(gm):
    base = {k: v for k, v in VALE.items() if k not in ("places", "links", "entities",
                                                       "questlines", "tables", "start_place")}
    base["places"] = [VALE["places"][0]]
    assert "Saved world vale" in gm.save_world_skeleton(copy.deepcopy(base))
    reply = gm.upsert_world_items("vale", places=copy.deepcopy(VALE["places"][1:3]))
    assert "Now 3 places" in reply
    bad = gm.upsert_world_items("vale", links=[{"id": "x", "a": "millbrook", "b": "nowhere"}])
    assert bad.startswith("REFUSED") and "nowhere" in bad
    assert "Now 3 places" in gm.upsert_world_items("vale", places=[
        dict(VALE["places"][1], at_a_glance="Changed.")])


def test_import_report_is_saved_with_the_source(gm, tmp_path):
    (tmp_path / "notes.md").write_text("# My world\nA valley.")
    sid = re.search(r"Registered (\S+):", gm.register_source(
        str(tmp_path / "notes.md"), "Notes", "original")).group(1)
    out = gm.import_report(sid, "world", "vale", ["regions"], deferred=["NPC list"],
                           questions=["Is the dam keeper alive?"])
    assert "Left for later" in out and "Questions for you" in out
    assert "world:vale" in gm.source_outline(sid)


@pytest.mark.parametrize("kind", ["ruleset", "world", "character"])
def test_every_guideline_file_exists(gm, kind):
    assert len(gm.get_import_guidelines(kind)) > 500


async def test_mcp_round_trip(tmp_path):
    """Call real tools through FastMCP, including one that returns an image."""
    from pdfgen import make_pdf
    from pub_gm_mcp.server import build_server

    mcp, _ = build_server(tmp_path / "lib")
    pdf = make_pdf(tmp_path / "r.pdf", [["Page one text here"], ["Page two"]])

    async def call(tool, **args):
        result = await mcp.call_tool(tool, args)
        blocks = result[0] if isinstance(result, tuple) else result
        return blocks

    reg = await call("register_source", path=str(pdf), title="R", origin="personal_use")
    sid = re.search(r"Registered (\S+):", reg[0].text).group(1)
    img = await call("view_source_page", source_id=sid, page=1)
    assert any(getattr(b, "type", "") == "image" for b in img)
    saved = await call("save_world_skeleton", skeleton=copy.deepcopy(VALE))
    assert "Saved world vale" in saved[0].text
    created = await call("create_campaign", name="MCP", world_id="vale")
    cid = re.search(r"with id (\S+)\.", created[0].text).group(1)
    brief = await call("open_table", campaign_id=cid)
    bid = re.search(r"briefing_id: (br_\w+)", brief[0].text).group(1)
    started = await call("start_at", campaign_id=cid, briefing_id=bid, place_id="millbrook")
    assert "Millbrook" in started[0].text
    rolled = await call("roll", campaign_id=cid, briefing_id=bid, expression="2d6",
                        purpose="test", read_as={"target": 7})
    assert re.search(r"r_\d{6}", rolled[0].text)


def test_check_site(gm):
    from worldfix import VALE
    world = copy.deepcopy(VALE)
    world["places"] += [{"id": "vault", "name": "1. Vault", "kind": "area", "parent": "old_dam",
                         "at_a_glance": "x"},
                        {"id": "cell", "name": "2. Cell", "kind": "area", "parent": "old_dam",
                         "at_a_glance": "y"}]
    world["links"].append({"id": "gate_vault", "a": "dam_gate", "b": "vault", "kind": "door",
                           "label": "a door to the Vault"})
    world["entities"].append({"id": "ghost", "name": "Ghost", "kind": "creature",
                              "home": "vault", "stats": {"stat_block": "ghost"}})
    gm.save_world_skeleton(world)
    out = gm.check_site("vale", "old_dam")
    assert "can't be reached at all: cell" in out
    assert "without a label from both sides" in out and "gate_vault" in out
    assert "may name a room" in out
    assert "ghost (ghost)" in out
    assert "keyed rooms without an anchor" in out
    assert gm.check_site("vale", "nowhere").startswith("REFUSED")
