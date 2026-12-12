import json

from pub_gm_mcp import cli


def test_cli_lists_and_calls_tools(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PUB_GM_DATA_DIR", str(tmp_path / "lib"))
    assert cli.main(["--list"]) == 0
    assert "open_table" in capsys.readouterr().out
    assert cli.main(["open_table"]) == 0
    assert "ships no game content" in capsys.readouterr().out
    args = tmp_path / "args.json"
    args.write_text(json.dumps({"name": "From CLI"}))
    assert cli.main(["create_campaign", f"@{args}"]) == 0
    assert "Created campaign 'From CLI'" in capsys.readouterr().out
    assert cli.main(["open_table", '{"campaign_id": "nope"}']) == 1
    assert cli.main(["no_such_tool"]) == 2
