import re

import pytest

from pub_gm_mcp.app import GameMaster


@pytest.fixture
def gm(tmp_path):
    return GameMaster(tmp_path / "library")


@pytest.fixture
def campaign(gm):
    """A new campaign, opened, as (campaign_id, briefing_id)."""
    created = gm.create_campaign("Test Campaign")
    cid = re.search(r"with id (\S+)\.", created).group(1)
    briefing = gm.open_table(cid)
    bid = re.search(r"briefing_id: (br_[0-9a-f]+)", briefing).group(1)
    return cid, bid
