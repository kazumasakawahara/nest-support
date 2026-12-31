"""D-1：Claude Desktop の設定で、資源の側の向き先を架空にする・公開に戻す・今の向き先を出す（scripts/desktop_config.py）。
一時の場所の設定だけを使う。戻し忘れを doctor.sh が知らせる。
"""
import json

import pytest

from tests import doc_commands
from tests.test_doctor import _run as run_doctor


@pytest.fixture
def tool(monkeypatch, tmp_path):
    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir()
    uv.write_text("", encoding="utf-8")
    mod = doc_commands.load("desktop_config.py")
    monkeypatch.setattr(mod, "which", lambda name: str(uv) if name == "uv" else None)
    return mod


def _servers(path):
    return json.loads(path.read_text(encoding="utf-8"))["mcpServers"]


def test_add_does_not_set_a_target(tool, tmp_path):
    path = tmp_path / "config.json"
    assert tool.main(["add"], path=path) == 0
    assert all("env" not in e for e in _servers(path).values()), "既定の設定には、架空の向き先が入らない"


def test_fictional_sets_the_target_on_the_two_servers_that_read_the_resource_side(tool, tmp_path, capsys):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"mcpServers": {"other": {"command": "x", "env": {"KEEP": "1"}}}}), encoding="utf-8")
    tool.main(["add"], path=path)
    assert tool.main(["fictional"], path=path) == 0
    s = _servers(path)
    assert s["nest-gate"]["env"] == {"NEST_RESOURCE_TARGET": "fictional"} and s["nest-resource"]["env"] == {"NEST_RESOURCE_TARGET": "fictional"}
    assert "env" not in s["nest-personal"] and s["other"] == {"command": "x", "env": {"KEEP": "1"}}, "ほかの道具の設定は変えない"
    out = capsys.readouterr().out
    assert "架空" in out and "起動し直す" in out and "public" in out, "戻し方を言う"


def test_public_takes_the_target_away_and_keeps_other_settings(tool, tmp_path, capsys):
    path = tmp_path / "config.json"
    tool.main(["add"], path=path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["mcpServers"]["nest-gate"]["env"] = {"NEST_GATE_STAFF_ID": "STF-x"}
    path.write_text(json.dumps(data), encoding="utf-8")
    tool.main(["fictional"], path=path)
    assert _servers(path)["nest-gate"]["env"] == {"NEST_GATE_STAFF_ID": "STF-x", "NEST_RESOURCE_TARGET": "fictional"}
    assert tool.main(["public"], path=path) == 0
    s = _servers(path)
    assert s["nest-gate"]["env"] == {"NEST_GATE_STAFF_ID": "STF-x"} and "env" not in s["nest-resource"]
    assert "公開" in capsys.readouterr().out
    assert tool.main(["public"], path=path) == 0, "もう公開でも、止まらない"


def test_fictional_stops_when_the_servers_are_not_there(tool, tmp_path, capsys):
    path = tmp_path / "config.json"
    assert tool.main(["fictional"], path=path) == 1
    assert "何も書いていない" in capsys.readouterr().out and not path.exists()


def test_check_says_where_the_resource_side_points(tool, tmp_path, capsys):
    path = tmp_path / "config.json"
    tool.main(["add"], path=path)
    capsys.readouterr()
    tool.main(["check"], path=path)
    assert "資源の側の向き先：公開" in capsys.readouterr().out
    tool.main(["fictional"], path=path)
    capsys.readouterr()
    tool.main(["check"], path=path)
    assert "資源の側の向き先：架空" in capsys.readouterr().out


def test_a_half_switched_setting_is_reported(tool, tmp_path, capsys):
    path = tmp_path / "config.json"
    tool.main(["add"], path=path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["mcpServers"]["nest-gate"]["env"] = {"NEST_RESOURCE_TARGET": "fictional"}
    path.write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    assert tool.main(["check"], path=path) == 1
    assert "そろっていない" in capsys.readouterr().out


# ---- doctor.sh：戻し忘れ ----
def _desktop(tmp_path, target):
    path = tmp_path / "home" / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    path.parent.mkdir(parents=True)
    entry = {"command": "uv", "args": []}
    if target:
        entry = dict(entry, env={"NEST_RESOURCE_TARGET": target})
    path.write_text(json.dumps({"mcpServers": {"nest-personal": {"command": "uv"}, "nest-gate": entry, "nest-resource": entry}}, indent=2),
                    encoding="utf-8")


def test_doctor_warns_when_the_target_is_left_fictional(tmp_path):
    _desktop(tmp_path, "fictional")
    out = run_doctor(tmp_path, [])
    assert "WARN" in out.stdout and "資源の側の向き先が架空" in out.stdout and "desktop_config.py public" in out.stdout
    assert "架空の資源の DB は止まっている" in out.stdout


def test_doctor_is_quiet_about_the_target_when_it_is_public(tmp_path):
    _desktop(tmp_path, None)
    out = run_doctor(tmp_path, [])
    assert "資源の側の向き先が架空" not in out.stdout and "資源の側の向き先：公開" in out.stdout


def test_doctor_checks_the_fictional_db_listens_on_localhost_only(tmp_path):
    out = run_doctor(tmp_path, ["nest-redesign-resource-fictional 0.0.0.0:34687->7687/tcp"])
    assert out.returncode != 0 and "nest-redesign-resource-fictional が 127.0.0.1 の外でも待ち受けている" in out.stdout
    ok = run_doctor(tmp_path / "b", ["nest-redesign-resource-fictional 127.0.0.1:34474->7474/tcp, 127.0.0.1:34687->7687/tcp"])
    assert "架空の資源の DB が起きている" in ok.stdout and "stop neo4j-resource-fictional" in ok.stdout
