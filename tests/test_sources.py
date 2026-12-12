import io
import re

import pytest
from PIL import Image as PILImage

from pdfgen import make_pdf
from pub_gm_mcp.sources import compress_ranges, parse_pages, parse_ref
from pub_gm_mcp.reply import Refusal


@pytest.fixture
def rules_pdf(tmp_path):
    pages = [
        ["Chapter One: Checks", "Roll a twenty-sided die and add your modifier.",
         "Meet or beat the difficulty to succeed."],
        ["Chapter Two: Torches", "A torch burns for one hour of real time.",
         "When the torch goes out, darkness falls."],
        [],  # a map page with no text
        ["Chapter Three: Death", "At zero hit points a character is dying.",
         "There are no death saves in this test game."],
    ]
    return make_pdf(tmp_path / "rules.pdf", pages,
                    bookmarks=[("Checks", 1), ("Torches", 2), ("Death", 4)])


def _sid(text):
    return re.search(r"Registered (\S+):", text).group(1)


def test_register_pdf_indexes_pages_and_outline(gm, rules_pdf):
    reply = gm.register_source(str(rules_pdf), "Test Rules", "personal_use", "Test Book, 1st ed.")
    assert "4 pages" in reply and "own play only" in reply
    sid = _sid(reply)
    outline = gm.source_outline(sid)
    assert "- Torches (p2)" in outline
    assert "little or no text" in outline and ": 3" in outline
    # registering the same file again copies nothing
    assert "Already registered" in gm.register_source(str(rules_pdf), "Again", "personal_use")


def test_read_and_search(gm, rules_pdf):
    sid = _sid(gm.register_source(str(rules_pdf), "Test Rules", "personal_use"))
    text = gm.read_source(sid, "2")
    assert "torch burns for one hour" in text and f"src:{sid}#p2" in text
    assert "use view_source_page" in gm.read_source(ref=f"src:{sid}#p3")
    hits = gm.search_source("death saves")
    assert f"src:{sid}#p4" in hits
    assert "No page contains" in gm.search_source("dragon")


def test_read_respects_max_chars(gm, rules_pdf):
    sid = _sid(gm.register_source(str(rules_pdf), "Test Rules", "personal_use"))
    text = gm.read_source(sid, "1-4", max_chars=1000)
    assert "page 1" in text


def test_view_page_returns_jpeg_and_crops(gm, rules_pdf):
    sid = _sid(gm.register_source(str(rules_pdf), "Test Rules", "personal_use"))
    caption, data = gm.view_source_page(sid, 1)
    image = PILImage.open(io.BytesIO(data))
    assert image.format == "JPEG" and max(image.size) <= 1568
    _, cropped = gm.view_source_page(sid, 1, [0, 0, 0.5, 0.5])
    assert PILImage.open(io.BytesIO(cropped)).size[0] < image.size[0]
    refused, none = gm.view_source_page(sid, 9)
    assert none is None and refused.startswith("REFUSED")


def test_text_source_and_headings(gm):
    notes = "# The Vale\nA quiet valley.\n\n## Millbrook\nA village of millers.\n\n" + \
            ("Filler paragraph about the river. " * 40 + "\n\n") * 6
    reply = gm.add_source_text("My Vale notes", notes, "original")
    sid = re.search(r"Saved (\S+):", reply).group(1)
    outline = gm.source_outline(sid)
    assert "- The Vale (p1)" in outline and "  - Millbrook (p1)" in outline
    assert gm.sources.manifest(sid)["page_count"] > 1


def test_register_refusals(gm, tmp_path):
    assert gm.register_source(str(tmp_path / "missing.pdf"), "x", "personal_use").startswith(
        "REFUSED")
    (tmp_path / "a.docx").write_text("x")
    assert "aren't supported" in gm.register_source(str(tmp_path / "a.docx"), "x", "personal_use")
    (tmp_path / "a.txt").write_text("hello")
    assert "licence" in gm.register_source(str(tmp_path / "a.txt"), "x", "open_licence")
    assert "origin" in gm.register_source(str(tmp_path / "a.txt"), "x", "stolen")


def test_broken_pdf_leaves_nothing_behind(gm, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    assert gm.register_source(str(bad), "Bad", "personal_use").startswith("REFUSED")
    assert gm.sources.list() == []


def test_notes_round_trip(gm, rules_pdf):
    sid = _sid(gm.register_source(str(rules_pdf), "Test Rules", "personal_use"))
    assert "Saved note" in gm.save_note("sources", sid, "Torch timing", "Real-time hour.",
                                        refs=[f"src:{sid}#p2"])
    assert "torch_timing" in gm.read_note("sources", sid)
    assert "Real-time hour." in gm.read_note("sources", sid, "Torch timing")
    assert gm.save_note("sources", sid, "Bad", "x", refs=["page 2"]).startswith("REFUSED")
    assert gm.save_note("campaigns", "x", "t", "x").startswith("REFUSED")


def test_page_and_ref_parsing():
    assert parse_pages("3,5,9-10", 12) == [3, 5, 9, 10]
    with pytest.raises(Refusal):
        parse_pages("0-2", 12)
    assert parse_ref("src:rules-ab12#p12-14") == ("rules-ab12", "12-14")
    assert compress_ranges([1, 2, 3, 7, 9, 10]) == "1-3, 7, 9-10"


def test_caps_headings_skip_numbered_lists_inside_rooms(gm, tmp_path):
    pdf = make_pdf(tmp_path / "keyed.pdf", [[
        "23. GOBLIN RESIDENCE", "Goblins roast something. Roll d4:",
        "1. piranha (ADV on attacks)", "2. rat (ration)", "Loot: a sack of coins.",
        "24. HILLMEN TURRET", "Bats."]])
    sid = _sid(gm.register_source(str(pdf), "Keyed", "personal_use"))
    text, found = gm.sources.passage(f"src:{sid}#p1", "23. GOBLIN RESIDENCE")
    assert found and "piranha" in text and "sack of coins" in text and "TURRET" not in text
