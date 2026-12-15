import copy
import re

import pytest

from worldfix import VALE


def _open(gm, cid):
    return re.search(r"briefing_id: (br_\w+)", gm.open_table(cid)).group(1)


@pytest.fixture
def table(gm):
    """A campaign in the Vale, opened: (gm, cid, bid)."""
    assert "Saved world vale" in gm.save_world_skeleton(copy.deepcopy(VALE))
    created = gm.create_campaign("Vale run", world_id="vale")
    cid = re.search(r"with id (\S+)\.", created).group(1)
    return gm, cid, _open(gm, cid)


def test_bad_skeleton_is_refused(gm):
    bad = copy.deepcopy(VALE)
    bad["links"].append({"id": "nowhere", "a": "millbrook", "b": "atlantis"})
    reply = gm.save_world_skeleton(bad)
    assert reply.startswith("REFUSED") and "atlantis" in reply


def test_briefing_before_start(table):
    gm, cid, _ = table
    briefing = gm.open_table(cid)
    assert "The Vale of Ash" in briefing and "Not in this world: gunpowder; elves" in briefing
    assert "start_at" in briefing and "millbrook" in briefing


def test_start_look_and_move(table):
    gm, cid, bid = table
    reply = gm.start_at(cid, bid, "millbrook")
    assert "Ashvale › Millbrook" in reply
    assert "Ways on (complete list)" in reply and "The Broken Wheel" in reply
    assert "Smuggler" not in reply.split("GM-ONLY")[0]  # hidden place not player-facing
    assert gm.start_at(cid, bid, "the_wheel").startswith("REFUSED")
    moved = gm.move(cid, bid, "the_wheel")
    assert "a broad woman wiping a tankard" in moved and "Odda" not in moved.split("GM-ONLY")[0]
    assert "Brass lantern" in moved


def test_move_refusals(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    assert "no known way" in gm.move(cid, bid, "cellar")          # hidden child
    assert "no known way" in gm.move(cid, bid, "dam_gate")        # hidden link
    gm.search(cid, bid)
    owed = gm.move(cid, bid, "old_dam")
    assert "summary" in owed and owed.startswith("REFUSED")
    ok = gm.move(cid, bid, "old_dam", leaving_summary="Looked around the mills.")
    assert "The Old Dam" in ok
    locked = gm.move(cid, bid, "dam_gate")
    assert "is locked" in locked
    gm.set_link_state(cid, bid, "gate_door", "open", "picked the lock")
    assert "Dam Gate" in gm.move(cid, bid, "dam_gate")


def test_search_reveals_details_in_order(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    assert "Flour dust" in gm.search(cid, bid)
    assert "mill wheel is still" in gm.search(cid, bid)
    assert "Nothing more turns up" in gm.search(cid, bid)
    assert "(found earlier) Flour dust" in gm.look(cid, bid)


def test_reveal_hidden_then_enter(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    assert "found hidden place cellar" in gm.reveal_hidden(cid, bid, "cellar", "searched the mill")
    assert "Smuggler's Cellar" in gm.move(cid, bid, "cellar")
    gm.move(cid, bid, "millbrook")
    gm.reveal_hidden(cid, bid, "sluice", "followed the water")
    assert "Dam Gate" in gm.move(cid, bid, "dam_gate", leaving_summary="Found the sluice.")


def test_items(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    assert gm.take_item(cid, bid, "lantern").startswith("REFUSED")  # not here
    gm.move(cid, bid, "the_wheel")
    assert "Taken: Brass lantern" in gm.take_item(cid, bid, "lantern")
    assert "Items in sight" not in gm.look(cid, bid)
    assert "Party carries: Brass lantern" in gm.open_table(cid)


def test_people(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    gm.move(cid, bid, "the_wheel")
    bid = _open(gm, cid)
    assert "glancing at the cellar door" in gm.observe_npc(cid, bid, "odda")
    asked = gm.ask(cid, bid, "odda", "keeper dam")
    assert "[0] The dam keeper vanished" in asked and "check the source first" in asked
    gm.reveal_knowledge(cid, bid, "odda", 0)
    gm.introduce_npc(cid, bid, "odda")
    gm.set_entity(cid, bid, "odda", "attitude", "wary", reason="party asked about smugglers")
    gm.npc_remembers(cid, bid, "odda", "The party paid for the room in advance.")
    view = gm.npc_gm_view(cid, bid, "odda")
    assert "(told the party)" in view and "attitude: wary" in view and "paid for the room" in view
    assert "Odda [odda]" in gm.open_table(cid)
    bid = _open(gm, cid)
    assert gm.set_entity(cid, bid, "odda", "status", "ASLEEP!!").startswith("REFUSED")
    assert "status → asleep" in gm.set_entity(cid, bid, "odda", "status", "asleep")
    gm.set_entity(cid, bid, "odda", "status", "dead", reason="caught in the fire")
    assert gm.ask(cid, bid, "odda", "anything").startswith("REFUSED")


def test_creation_within_boundaries(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    made = gm.create_place(cid, bid, "Shepherd's Hut", "poi", "ashvale", "A low turf hut.",
                           link_from="millbrook", link_kind="trail", link_length="1 hour")
    assert "created poi" in made and "Not in this world" in made
    hut = re.search(r"created poi (\S+)", made).group(1)
    gm.search(cid, bid)
    assert "Shepherd's Hut" in gm.move(cid, bid, hut, leaving_summary="Searched the mills.")
    inside = gm.create_place(cid, bid, "Secret Vault", "area", "old_dam", "x")
    assert inside.startswith("REFUSED") and "published" in inside
    person = gm.create_entity(cid, bid, "Bran", "person", home=hut, role="shepherd")
    assert "created person" in person
    assert "created in play" in gm.lookup(cid, bid, "bran")


def test_player_authorship(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    assert "player fact recorded (adjusted)" in gm.propose_fact(
        cid, bid, "My cousin runs the mill", "adjusted",
        final_fact="The player character's cousin works at the still mill")
    gm.set_campaign_setting(cid, bid, "player_authorship", "none")
    assert gm.propose_fact(cid, bid, "x", "accepted").startswith("REFUSED")
    assert gm.create_place(cid, bid, "X", "poi", "ashvale", "x",
                           author="player").startswith("REFUSED")


def test_threads_questlines_canon_chapters(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    t = gm.create_thread(cid, bid, "Who pays Odda?", stakes="the village's safety",
                         involved=["odda"])
    tid = re.search(r"new thread (\S+)", t).group(1)
    gm.update_thread(cid, bid, tid, known="Coins with a foreign stamp")
    gm.advance_questline(cid, bid, "save_dam", "The party heard the keeper is missing", "party",
                         known_to_party=True)
    gm.advance_questline(cid, bid, "save_dam", "Found the keeper's hat", "party",
                         stage_done=True)
    gm.record_canon(cid, bid, "Millbrook's mills grind barley, not wheat", about=["millbrook"])
    closed = gm.close_chapter(cid, bid, "The party arrived in Millbrook and learned of the dam.",
                              campaign_summary="New arrivals in a valley under a failing dam.")
    assert "now chapter 2" in closed
    briefing = gm.open_table(cid)
    for expected in ("Who pays Odda?", "The Failing Dam (1/3 stages)", "grind barley",
                     "Last chapter: The party arrived", "Campaign so far: New arrivals",
                     "Chapter 2."):
        assert expected in briefing


def test_retcon_a_move(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    moved = gm.move(cid, bid, "the_wheel")
    ev = re.search(r"(ev_\d+): moved", moved).group(1)
    gm.retcon(cid, bid, ev, "the player changed their mind")
    assert "Ashvale › Millbrook\n" in gm.look(cid, bid) or "Millbrook" in gm.look(cid, bid)
    assert "The Broken Wheel" in gm.look(cid, bid).split("Ways on")[1]


def test_world_tools_need_a_world(gm, campaign):
    cid, bid = campaign
    reply = gm.look(cid, bid)
    assert reply.startswith("REFUSED") and "no world" in reply


def test_monster_hp_and_table_encounters_in_closed_sites(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    made = gm.create_entity(cid, bid, "Cave rat", "creature", home="dam_gate",
                            stats={"hp": 4}, author="table")
    assert made.startswith("REFUSED")
    r = re.search(r"(r_\d+)", gm.roll_table(cid, bid, "vale_encounters")).group(1)
    made = gm.create_entity(cid, bid, "Cave rat", "creature", home="dam_gate",
                            stats={"hp": 4}, author="table", roll_ids=[r])
    rat = re.search(r"created creature (\S+)", made).group(1)
    hit = re.search(r"(r_\d+)", gm.roll(cid, bid, "1d4", "stab the rat")).group(1)
    dmg = gm.campaigns.load(cid).rolls[hit].total
    out = gm.update_entity(cid, bid, rat, "hp", "sub", dmg, "stabbed", roll_id=hit)
    assert f"hp 4 → {4 - dmg}" in out
    assert "tracked: hp" in gm.npc_gm_view(cid, bid, rat)
    assert gm.update_entity(cid, bid, "odda", "hp", "sub", 1, "x").startswith("REFUSED")


def test_groups_and_consequences(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    assert "→ 0" not in gm.update_entity(cid, bid, "odda", "hp", "set", 5, "she's tougher")
    world = gm.worlds.load("vale")
    data = world.model_dump(mode="json")
    data["entities"].append({"id": "rats", "name": "Cellar rats", "kind": "creature",
                             "home": "dam_gate", "stats": {"count": "2d4", "ac": 11}})
    gm.save_world_skeleton(data)
    out = gm.split_group(cid, bid, "rats", 3, [2, 3, 1], "the party woke them")
    members = re.findall(r"(rats_\d-c[0-9a-f]+)", out)
    assert len(members) == 3 and "now tracked as its members" in out
    assert gm.update_entity(cid, bid, members[1], "hp", "sub", 5, "torch").startswith("REFUSED")
    assert "hp 3 → 0" in gm.update_entity(cid, bid, members[1], "hp", "sub", 5, "torch to face",
                                          basis="burning oil: 5 damage, fixture rule")
    assert gm.create_entity(cid, bid, "Risen guard", "creature", home="dam_gate",
                            author="event").startswith("REFUSED")
    made = gm.create_entity(cid, bid, "Risen guard", "creature", home="dam_gate",
                            author="event", cause="the shaman raised the dead guard")
    assert "created creature" in made


def test_focused_search_and_no_leaks(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    nothing = gm.search(cid, bid, focus="the rooftops")
    assert "turns up nothing new" in nothing
    assert "mill wheel is still" in gm.search(cid, bid, focus="the wheel")
    player = gm.look(cid, bid).split("GM-ONLY")[0]
    assert "the dam road (2 hours)" in player and "The Old Dam" not in player
    gm.move(cid, bid, "old_dam", via="the dam road", leaving_summary="Looked at the wheel.")
    gm.move(cid, bid, "millbrook")
    assert "the dam road → The Old Dam" in gm.look(cid, bid).split("GM-ONLY")[0]
    gm.move(cid, bid, "the_wheel")
    player = gm.look(cid, bid).split("GM-ONLY")[0]
    assert "Brass lantern" in player  # no first impression: the name is what anyone sees


def test_second_playtest_fixes(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    # a list where a string was expected never corrupts the campaign
    tid = re.search(r"new thread (\S+)", gm.create_thread(cid, bid, "Odd coins")).group(1)
    gm.update_thread(cid, bid, tid, known=["stamped with a ship", "found at the mill"])
    assert "Odd coins" in gm.open_table(cid)
    bid = _open(gm, cid)
    # bad argument types refuse cleanly instead of crashing
    assert gm.update_entity(cid, bid, "odda", "hp", "set", "lots", "x").startswith("REFUSED")
    # roll purposes stay GM-only
    out = gm.roll(cid, bid, "d6", "do the darkmantles drop on them?")
    assert "darkmantles" not in out.split("GM-ONLY")[0] and "darkmantles" in out
    # table modifiers, clamped to the table's range
    out = gm.roll_table(cid, bid, "vale_encounters", modifiers=[{"name": "CHA", "value": 9}])
    assert "bandits" in out and "CHA +9" in out
    # campaign-scoped rulings
    assert "campaign ruling" in gm.add_ruling(cid, bid, "The dam road is unsafe at night.",
                                              scope="campaign")
    assert "Ruling: The dam road" in gm.open_table(cid)
    bid = _open(gm, cid)
    # time and notes don't make a summary owed
    gm.add_timer(cid, bid, "torch", "turn", expires_after=6)
    gm.advance_time(cid, bid, 1, "turn", "waiting")
    assert "summary owed" not in gm.look(cid, bid)


def test_focused_search_scoring(gm):
    world = copy.deepcopy(VALE)
    world["places"][1]["details"] = [
        "Southeast slope: the ice is scored by something heavy.",
        "Northeast tunnel floor: small clawed footprints in the frost.",
    ]
    gm.save_world_skeleton(world)
    cid = re.search(r"with id (\S+)\.", gm.create_campaign("S", world_id="vale")).group(1)
    bid = _open(gm, cid)
    gm.start_at(cid, bid, "millbrook")
    out = gm.search(cid, bid, focus="the floor of the northeast tunnel")
    assert "footprints" in out and "1 more details" in out


def test_groups_names_and_new_party(table):
    gm, cid, bid = table
    world = gm.worlds.load("vale").model_dump(mode="json")
    world["entities"].append({"id": "watch", "name": "Goblins on watch", "kind": "creature",
                              "home": "millbrook",
                              "first_impression": "goblins on watch at an old shrine",
                              "stats": {"count": 2, "hp": 3}})
    gm.save_world_skeleton(world)
    gm.start_at(cid, bid, "millbrook")
    out = gm.split_group(cid, bid, "watch", 2, 4, "spotted", member_name="Goblin",
                         first_impression="a wiry goblin with a spear")
    member = re.search(r"(watch_1-c[0-9a-f]+)", out).group(1)
    assert "a wiry goblin with a spear" in gm.look(cid, bid).split("GM-ONLY")[0]
    gm.set_entity(cid, bid, member, "name", "Krik")
    gm.introduce_npc(cid, bid, member)
    assert "Krik" in gm.look(cid, bid).split("GM-ONLY")[0]
    assert gm.set_entity(cid, bid, "odda", "name", "Bob").startswith("REFUSED")
    # a new party may start once the old one has fallen
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 1, "health": 1})).group(1)
    assert gm.start_at(cid, bid, "the_wheel").startswith("REFUSED")
    gm.update_character(cid, bid, chid, [], "fell", status="dead")
    assert "The Broken Wheel" in gm.start_at(cid, bid, "the_wheel", reason="second wave")


def test_items_go_onto_sheets_and_numbers_hidden(table):
    gm, cid, bid = table
    world = gm.worlds.load("vale").model_dump(mode="json")
    world["places"][2]["name"] = "3. The Broken Wheel"
    gm.save_world_skeleton(world)
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 4, "health": 4, "gear": []})).group(1)
    gm.start_at(cid, bid, "millbrook")
    assert "3." not in gm.look(cid, bid).split("GM-ONLY")[0]
    gm.move(cid, bid, "the_wheel")
    assert "gear +Brass lantern" in gm.take_item(cid, bid, "lantern", by=chid)
    assert "gear: Brass lantern" in gm.get_character(cid, bid, chid)
    gm.drop_item(cid, bid, "lantern")
    assert "Brass lantern" not in gm.get_character(cid, bid, chid)


def test_dungeon_rooms_only_through_links(gm):
    world = copy.deepcopy(VALE)
    world["places"].append({"id": "deep_vault", "name": "Deep Vault", "kind": "area",
                            "parent": "old_dam", "at_a_glance": "Water drips."})
    world["links"].append({"id": "gate_to_vault", "a": "dam_gate", "b": "deep_vault",
                           "kind": "stairs", "label": "slick stairs down"})
    gm.save_world_skeleton(world)
    cid = re.search(r"with id (\S+)\.", gm.create_campaign("D", world_id="vale")).group(1)
    bid = _open(gm, cid)
    gm.start_at(cid, bid, "old_dam")
    assert gm.move(cid, bid, "deep_vault").startswith("REFUSED")   # no shortcut into rooms
    gm.set_link_state(cid, bid, "gate_door", "open", "forced the gate")
    gm.move(cid, bid, "dam_gate", leaving_summary="Forced the iron gate open.")
    assert "Deep Vault" in gm.move(cid, bid, "deep_vault")
    assert gm.move(cid, bid, "old_dam").startswith("REFUSED")      # no shortcut out either


def test_two_sided_labels_rulings_and_questlines(gm):
    world = copy.deepcopy(VALE)
    world["links"][0]["label"] = "the dam road, north"
    world["links"][0]["label_b"] = "the dam road, south to the mills"
    gm.save_world_skeleton(world)
    cid = re.search(r"with id (\S+)\.", gm.create_campaign("L", world_id="vale")).group(1)
    bid = _open(gm, cid)
    gm.start_at(cid, bid, "millbrook")
    assert "the dam road, north" in gm.look(cid, bid)
    gm.move(cid, bid, "old_dam", time_amount=2, time_unit="hour")
    here = gm.look(cid, bid)
    assert "the dam road, south to the mills" in here
    assert "Day 1, hour 2" in gm.open_table(cid)
    bid = _open(gm, cid)
    gm.add_ruling(cid, bid, "The Old Dam is risky: check every 2 crawling rounds.",
                  scope="campaign")
    assert "Campaign ruling: The Old Dam is risky" in gm.open_table(cid)
    bid = _open(gm, cid)
    view = gm.questline_gm_view(cid, bid, "save_dam")
    assert "stage 2 [ ]: get the gate key" in view
    gm.advance_questline(cid, bid, "save_dam", "found the key", "party", stage=2)
    gm.advance_questline(cid, bid, "save_dam", "keeper found", "party", stage=1)
    done = gm.advance_questline(cid, bid, "save_dam", "sluice fixed", "party", stage=3)
    assert "COMPLETE" in done
    assert "(COMPLETE)" in gm.questline_gm_view(cid, bid, "save_dam")


def test_torch_counts_combat_rounds_too(table):
    gm, cid, bid = table
    gm.add_timer(cid, bid, "Torch", "crawling round", expires_after=3,
                 also_counts=["combat round"])
    gm.advance_time(cid, bid, 1, "crawling round", "walk")
    out = gm.advance_time(cid, bid, 2, "combat round", "fight")
    assert "Torch — time is up" in out


def test_correct_the_world_in_play_and_override(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    # a wrong label is corrected on the spot, citing the source
    out = gm.correct_world(cid, bid, "dam_road", {"label": "the dam road, uphill north"},
                           "label pointed the wrong way", ref="src:vale-notes#p3")
    assert "corrected link dam_road (imported)" in out
    assert "the dam road, uphill north" in gm.look(cid, bid)
    assert gm.correct_world(cid, bid, "dam_road", {"colour": "red"}, "x").startswith("REFUSED")
    assert gm.correct_world(cid, bid, "dam_road", {"b": "atlantis"}, "x").startswith("REFUSED")
    # missing stats added for a creature, so it can be tracked
    gm.correct_world(cid, bid, "odda", {"stats": {"hp": 4, "ac": 10}}, "stat block was missing")
    assert "→ 1" in gm.update_entity(cid, bid, "odda", "hp", "sub", 3, "punched",
                                     basis="unarmed: 3 damage, ruling")
    # a refused move goes ahead with a stated override
    assert gm.move(cid, bid, "dam_gate").startswith("REFUSED")
    moved = gm.move(cid, bid, "dam_gate", override_reason="climbed the dam face with rope",
                    leaving_summary="Fixed the road sign; Odda got punched.")
    assert "by GM override" in moved
    # promoted corrections become part of the world
    bid = _open(gm, cid)
    assert "2 corrections written" in gm.promote_corrections(cid, bid)
    assert gm.worlds.load("vale").model_dump()["links"][0]["label"] == "the dam road, uphill north"


def test_run_locations_from_the_book(gm, tmp_path):
    from pdfgen import make_pdf
    pdf = make_pdf(tmp_path / "module.pdf", [
        ["THE OLD DAM", "1. GATEHOUSE", "Rusted portcullis, a dead guard.",
         "Secret: the lever is under the guard.", "2. SLUICE ROOM", "Water roars below."],
        ["3. KEEPER'S CELL", "A cot and a diary.", "The keeper hides here."],
    ])
    sid = re.search(r"Registered (\S+):", gm.register_source(str(pdf), "Module",
                                                             "personal_use")).group(1)
    world = copy.deepcopy(VALE)
    world["places"][4]["anchor"] = {"ref": f"src:{sid}#p1", "heading": "1. GATEHOUSE"}
    world["places"][5]["anchor"] = {"ref": f"src:{sid}#p1", "heading": "2. Sluice room"}
    gm.save_world_skeleton(world)
    text, found = gm.sources.passage(f"src:{sid}#p1", "2. SLUICE ROOM")
    assert found and "Water roars" in text and "KEEPER" not in text
    text, found = gm.sources.passage(f"src:{sid}#p1", "Nonexistent heading")
    assert not found
    cid = re.search(r"with id (\S+)\.", gm.create_campaign("B", world_id="vale")).group(1)
    bid = _open(gm, cid)
    gm.start_at(cid, bid, "millbrook")
    arrived = gm.move(cid, bid, "old_dam", time_amount=1, time_unit="hour")
    gm_only = arrived.split("GM-ONLY")[1]
    assert "From the book" in gm_only and "the lever is under the guard" in gm_only
    assert "Water roars" not in gm_only           # only this location's passage
    assert "lever" not in arrived.split("GM-ONLY")[0]
    again = gm.read_location(cid, bid, target="dam_gate")
    assert "Water roars" in again
    assert "no anchor" in gm.read_location(cid, bid, target="millbrook")


def test_one_sided_labels_never_read_backwards(gm):
    world = copy.deepcopy(VALE)
    world["links"][0]["label"] = "east toward the dam (or west toward the mills)"
    world["links"][2]["label"] = "down through the iron gate"
    gm.save_world_skeleton(world)
    cid = re.search(r"with id (\S+)\.", gm.create_campaign("S", world_id="vale")).group(1)
    bid = _open(gm, cid)
    gm.start_at(cid, bid, "millbrook")
    assert "east toward the dam" in gm.look(cid, bid) and "(or" not in gm.look(cid, bid)
    gm.move(cid, bid, "old_dam")
    here = gm.look(cid, bid).split("GM-ONLY")[0]
    assert "west toward the mills" in here
    assert "down through the iron gate" in here   # seen from a: as written
    gm.set_link_state(cid, bid, "gate_door", "open", "unlocked")
    gm.move(cid, bid, "dam_gate")
    back = gm.look(cid, bid).split("GM-ONLY")[0]
    assert "the far end of the door (down through the iron gate)" in back


def test_playtest4_fixes(gm, tmp_path):
    from pdfgen import make_pdf
    pdf = make_pdf(tmp_path / "m.pdf", [
        ["1. HALL", "Dust.", "2. LAIR", "Two ghouls wait.", "24"],
        ["Another Site", "Somewhere else entirely.", "1. ROOT", "A pillar."],
    ])
    sid = re.search(r"Registered (\S+):", gm.register_source(str(pdf), "M",
                                                             "personal_use")).group(1)
    text, _ = gm.sources.passage(f"src:{sid}#p1", "2. LAIR")
    assert "ghouls" in text and "24" not in text and "Another Site" not in text

    world = copy.deepcopy(VALE)
    world["entities"] += [
        {"id": "purse", "name": "Purse of coins", "kind": "item", "home": "the_wheel",
         "first_impression": "a small purse of silver coins"},
        {"id": "beam", "name": "Oak bar", "kind": "item", "home": "the_wheel",
         "first_impression": "A stout wooden beam lying across two brackets"},
        {"id": "pack", "name": "Wolves", "kind": "creature", "home": "millbrook",
         "stats": {"count": 3, "hp": 5}},
        {"id": "lurker", "name": "Lurker", "kind": "creature", "home": "the_wheel",
         "hidden": True, "first_impression": "something under the floorboards"},
    ]
    gm.save_world_skeleton(world)
    created = gm.create_campaign("P4", world_id="vale", steering="free")
    cid = re.search(r"with id (\S+)\.", created).group(1)
    bid = _open(gm, cid)
    assert "steering: free" in gm.open_table(cid)
    bid = _open(gm, cid)
    chid = re.search(r"imported (\S+)", gm.import_character(
        cid, bid, "Ada", {"health_max": 4, "health": 2, "gear": []})).group(1)
    gm.start_at(cid, bid, "millbrook")
    # partial split leaves the rest in the group
    out = gm.split_group(cid, bid, "pack", 1, [5], "one wolf circles closer")
    assert "the group still holds the other 2" in out
    assert "Wolves" in gm.look(cid, bid).split("GM-ONLY")[1]
    # page-cited basis is enough
    assert "health 2 → 4" in gm.update_character(
        cid, bid, chid, [{"field": "health", "op": "add", "value": 2}], "rested",
        basis="rest p90")
    # peeking through an open way lets a hidden thing be revealed
    assert "found hidden entity lurker" in gm.reveal_hidden(cid, bid, "lurker",
                                                             "saw it through the door")
    # coins are money; item labels are trimmed
    gm.move(cid, bid, "the_wheel")
    assert "coins are money" in gm.take_item(cid, bid, "purse", by=chid)
    assert "gear +A stout wooden beam" in gm.take_item(cid, bid, "beam", by=chid)
    # lenient arguments
    assert "d20+1" in gm.resolve_check(cid, bid, "x", expression="d20",
                                       modifiers=[{"label": "DEX", "value": 1}])
    assert "canon" in gm.record_canon(cid, bid, "The Wheel serves sour ale", about="the_wheel")
    assert gm.update_character(cid, bid, chid, {"health": 1}, "x").startswith("REFUSED")


def test_stats_from_the_bestiary(gm):
    gm.save_ruleset_skeleton({"id": "mini", "name": "Mini", "origin": "original",
                              "bestiary": [{"id": "rat_giant", "name": "Giant Rat",
                                            "stats": {"hp": 4, "ac": 12, "atk": "bite 1d4"},
                                            "ref": "src:rules#p9"}]})
    world = copy.deepcopy(VALE)
    world["entities"] += [
        {"id": "cellar_rats", "name": "Cellar rats", "kind": "creature", "home": "millbrook",
         "stats": {"stat_block": "giant rats", "count": 3}},
        {"id": "swarm", "name": "Bat swarm", "kind": "creature", "home": "millbrook",
         "stats": {"stat_block": "bat swarm", "ref": "src:rules#p202"}},
    ]
    gm.save_world_skeleton(world)
    cid = re.search(r"with id (\S+)\.", gm.create_campaign(
        "B", world_id="vale", ruleset_id="mini")).group(1)
    bid = _open(gm, cid)
    here = gm.start_at(cid, bid, "millbrook")
    assert "NO STATS ('bat swarm'" in here
    view = gm.npc_gm_view(cid, bid, "cellar_rats")
    assert "'hp': 4" in view and "'count': 3" in view and "from the bestiary: Giant Rat" in view
    assert "hp 4 → 2" in gm.update_entity(cid, bid, "cellar_rats", "hp", "sub", 2, "kicked",
                                          basis="kick: 2 damage, ruling")


def test_add_bestiary_entry_checks_first(gm, tmp_path):
    from pdfgen import make_pdf
    pdf = make_pdf(tmp_path / "rules.pdf", [
        ["MONSTERS", "GIANT RAT", "AC 12, HP 4, ATK 1 bite +1 (1d4)"],
        ["BAT SWARM", "AC 12, HP 18, ATK 3 bites +2 (1d6)"],
    ])
    sid = re.search(r"Registered (\S+):", gm.register_source(str(pdf), "Rules",
                                                             "personal_use")).group(1)
    gm.save_ruleset_skeleton({"id": "mini", "name": "Mini", "origin": "personal_use",
                              "bestiary": [{"id": "rat_giant", "name": "Giant Rat",
                                            "stats": {"hp": 4, "ac": 12},
                                            "ref": f"src:{sid}#p1"}]})
    world = copy.deepcopy(VALE)
    world["entities"].append({"id": "swarm", "name": "Bat swarm", "kind": "creature",
                              "home": "millbrook", "stats": {"stat_block": "bat swarm"}})
    gm.save_world_skeleton(world)
    cid = re.search(r"with id (\S+)\.", gm.create_campaign(
        "B", world_id="vale", ruleset_id="mini")).group(1)
    bid = _open(gm, cid)
    swarm = {"hp": 18, "ac": 12, "atk": "3 bites +2 (1d6)"}
    # already there under another name
    assert "already in the bestiary as Giant Rat" in gm.add_bestiary_entry(
        cid, bid, "giant rats", {"hp": 4}, "book", "x", ref=f"src:{sid}#p1")
    # "not in the book"? the rulebook says otherwise
    out = gm.add_bestiary_entry(cid, bid, "Bat Swarm", swarm, "ruling", "made it up")
    assert out.startswith("REFUSED") and f"src:{sid}#p2" in out
    # the book, but the wrong page
    assert "doesn't appear on" in gm.add_bestiary_entry(
        cid, bid, "Bat Swarm", swarm, "book", "missed at import", ref=f"src:{sid}#p1")
    # the book, right page: added, and the creature now has numbers
    assert "added to the mini bestiary" in gm.add_bestiary_entry(
        cid, bid, "Bat Swarm", swarm, "book", "missed at import", ref=f"src:{sid}#p2")
    assert "'hp': 18" in gm.npc_gm_view(cid, bid, "swarm")
    # near-duplicates need an explicit 'checked'
    assert "similar entries" in gm.add_bestiary_entry(cid, bid, "Rat King", {"hp": 12},
                                                      "ruling", "a boss")
    assert "added" in gm.add_bestiary_entry(cid, bid, "Rat King", {"hp": 12}, "ruling",
                                            "a boss", not_the_same_as="rat_giant")


def test_unimported_site_is_flagged(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    world = gm.worlds.load("vale").model_dump(mode="json")
    world["places"].append({"id": "ruin", "name": "Ruin", "kind": "site", "parent": "ashvale",
                            "at_a_glance": "Broken walls.", "refs": ["src:book#p9"]})
    world["links"].append({"id": "to_ruin", "a": "millbrook", "b": "ruin", "kind": "path"})
    gm.save_world_skeleton(world)
    out = gm.move(cid, bid, "ruin", leaving_summary="left town")
    assert "NOT IMPORTED YET" in out and "src:book#p9" in out
    assert "NOT IMPORTED" not in gm.move(cid, bid, "millbrook")   # a settlement, not a site


def test_promote_only_selected_corrections(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    keep = re.search(r"(ev_\d+)", gm.correct_world(
        cid, bid, "dam_road", {"label_b": "the dam road, south"}, "one-sided label")).group(1)
    gm.correct_world(cid, bid, "lantern", {"first_impression": "a lantern with a ruby lens"},
                     "rolled in play")
    out = gm.promote_corrections(cid, bid, only=[keep])
    assert "1 corrections written" in out
    world = gm.worlds.load("vale")
    assert next(lk for lk in world.links if lk.id == "dam_road").label_b == "the dam road, south"
    assert next(e for e in world.entities if e.id == "lantern").first_impression == ""
    assert gm.promote_corrections(cid, bid, only=["ev_000001"]).startswith("REFUSED")


def test_briefing_keeps_the_party_when_rulings_pile_up(table):
    gm, cid, bid = table
    gm.start_at(cid, bid, "millbrook")
    gm.import_character(cid, bid, "Bram", {"health_max": 8, "health": 8})
    for i in range(40):
        gm.add_ruling(cid, bid, f"Odd case {i}: " + "a long ruling text " * 12,
                      scope="campaign")
    gm.add_ruling(cid, bid, "Swimming in armour: disadvantage, and drop it or sink.",
                  scope="campaign")
    out = gm.open_table(cid)
    stand = out.split("## Where things stand")[1].split("\n## ")[0]
    assert "Here: settlement Millbrook (millbrook)" in stand
    assert "Party: Bram" in stand and "more not shown" not in stand
    assert "Campaign rulings (41): Odd case 11; " in out and "; and 11 older" in out
    assert "Swimming in armour" in out and "get_rulings(topic)" in out
    assert "a long ruling text a long" not in out.split("## Ruleset and rulings")[1].split(
        "\n## ")[0]
    bid = _open(gm, cid)
    hit = gm.get_rulings(cid, bid, "armour")
    assert "Swimming in armour: disadvantage" in hit and "Odd case" not in hit
    assert "No rulings about portcullis" in gm.get_rulings(cid, bid, "portcullis")
