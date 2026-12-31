"""手元で機関を結ぶ道具を、起動した二つの DB で流す（2026-12-23 河原さん。台帳 G-119）。NEST_LIVE_DB=1 のときだけ。

- 仮名の文（事業所の名が「施設A」）から入った関わりは、書き込み受付では候補が出ず、機関未確定のまま入る
- 手元の道具（scripts/pseudonymize.py の org）が、対応表の元の名前で候補を引き、選んだ機関を結ぶ。関わりは未確定のまま
- 元の名前は AuditLog に残らない。候補に無い機関は止まる。資源の側には書かない
- 候補はその場で引いて選ぶ。選んだ実在の事業所の名前と機関 ID は、試験に書かない・出力に出さない
"""
import importlib.util
import json
import os
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

REPO = Path(__file__).resolve().parents[1]
NAME = "つばさ"
LABEL = "施設A"


def _q(d, query, **params):
    records, _, _ = d.execute_query(query, params, database_="neo4j")
    return [r.data() for r in records]


@pytest.fixture
def drivers():
    from nest import connections
    with connections.driver("personal") as p, connections.driver("resource") as r:
        yield p, r


@pytest.fixture
def setup(drivers, monkeypatch, tmp_path):
    from nest import mcp_gate
    from nest.gate import write as gw
    personal, resource = drivers
    admin = _q(personal, "MATCH (s:Staff {role: 'Administrator', status: 'Active'}) RETURN s.staffId AS id ORDER BY id LIMIT 1")[0]["id"]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}],
                     "relationships": []}, personal)
    assert out["ok"], out["errors"]
    monkeypatch.setenv("NEST_GATE_STAFF_ID", admin)
    code = _q(personal, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", id=out["ids"]["c"])[0]["code"]
    phone = "本人が週一回通っている%sの生活支援員に電話した %s。" % (LABEL, uuid.uuid4().hex[:6])
    proposal = {"documentKind": "OwnCaseRecord",
                "facts": [{"quote": phone, "recordKind": "Interview", "certainty": "Unspecified", "informantKind": "Agency"}],
                "involvements": [{"quote": phone, "kind": "ServiceProvision", "orgName": LABEL, "serviceTypeName": "生活介護",
                                  "howEnded": "Ongoing"}]}
    sub = mcp_gate._submit(personal, code, "架空の面接記録\n2026-12-23 電話\n%s\n" % phone, proposal, resource_driver=resource)
    assert sub["ok"], sub["errors"]
    (choice,) = sub["orgChoices"]
    spec = importlib.util.spec_from_file_location("pseudonymize_org_live", REPO / "scripts" / "pseudonymize.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setattr(tool, "PRIVATE", tmp_path / "private")
    (tmp_path / "private" / code).mkdir(parents=True)
    (tmp_path / "private" / code / "table.json").write_text(
        json.dumps({"version": 1, "people": {}, "shared": [], "facilities": {NAME: LABEL}}, ensure_ascii=False), encoding="utf-8")
    from nest.gate import org_link
    assert "candidates" not in choice, "候補の中身は返さない。数と印だけ（2026-12-31：案 B）"
    held = org_link.STORE[choice["choiceToken"]]["candidates"] if choice["choiceToken"] else []  # 窓に出る控え（受付の中だけにある）
    assert len(held) == choice["candidateCount"]
    return {"code": code, "inv": choice["involvementId"], "gate_candidates": held, "admin": admin,
            "run": lambda *args: tool.main(["org", "--code", code, *args], driver=personal, resource_driver=resource)}


def test_the_local_tool_links_what_the_gate_tool_could_not(drivers, setup, capsys):
    from nest import mcp_gate, org_candidates
    personal, resource = drivers
    orgs_before = _q(resource, "MATCH (o:Organization) RETURN count(o) AS n")[0]["n"]
    found = org_candidates.for_involvement(resource, NAME)["candidates"]
    assert found, "候補が出ない（資源の側の一式を確かめる）"
    chosen = found[0]["orgId"]  # 人が番号で選んだことに当たる。名前も ID も出さない
    assert chosen not in {c["orgId"] for c in setup["gate_candidates"]}  # 書き込み受付は、置き換えた名前ではこの機関を出せない
    blocked = mcp_gate._candidates(personal, resource, setup["code"], setup["inv"], NAME)  # MCP は元の名前では候補も引けない（2026-12-30）
    assert not blocked["ok"] and any("引用に無い" in e for e in blocked["errors"])

    assert setup["run"]() == 0
    assert setup["inv"] in capsys.readouterr().out
    assert setup["run"]("--id", setup["inv"]) == 0
    capsys.readouterr()
    assert _q(personal, "MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(:Involvement {involvementId: $id}) RETURN count(o) AS n",
              id=setup["inv"]) == [{"n": 0}]  # 候補を見ただけでは結ばない

    audit = "MATCH (a:AuditLog {targetLabel: 'HAS_INVOLVEMENT', targetId: $org})-[:ACTED_BY]->(:Staff) RETURN count(a) AS n"
    logs_before = _q(personal, audit, org=chosen)[0]["n"]
    assert setup["run"]("--id", setup["inv"], "--staff", setup["admin"], "--org", chosen) == 0
    capsys.readouterr()
    assert _q(personal, "MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i:Involvement {involvementId: $id}) "
                        "RETURN o.orgId = $org AS same, i.status AS st", id=setup["inv"], org=chosen) == [{"same": True, "st": "Pending"}]
    assert _q(personal, audit, org=chosen)[0]["n"] == logs_before + 1  # ほかの試験が同じ機関を結んでいても、この一回が残る
    assert _q(personal, "MATCH (a:AuditLog) WHERE any(k IN keys(a) WHERE a[k] IS :: STRING AND a[k] CONTAINS $name) "
                        "RETURN count(a) AS n", name=NAME) == [{"n": 0}]  # 元の名前は記録に残らない

    assert setup["run"]("--id", setup["inv"], "--staff", setup["admin"], "--org", chosen) == 1  # 二度目は止まる
    assert "すでに機関" in capsys.readouterr().out
    assert _q(resource, "MATCH (o:Organization) RETURN count(o) AS n")[0]["n"] == orgs_before  # 資源の側は変わらない


def test_an_org_outside_the_candidates_stops_and_writes_nothing(drivers, setup, capsys):
    from nest import org_candidates
    personal, resource = drivers
    listed = {c["orgId"] for c in org_candidates.for_involvement(resource, NAME)["candidates"]}
    other = next(r["id"] for r in _q(resource, "MATCH (o:Organization {status: 'Active'}) RETURN o.orgId AS id ORDER BY id LIMIT 50")
                 if r["id"] not in listed)
    assert setup["run"]("--id", setup["inv"], "--staff", setup["admin"], "--org", other) == 1
    assert "候補に無い" in capsys.readouterr().out
    assert _q(personal, "MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(:Involvement {involvementId: $id}) RETURN count(o) AS n",
              id=setup["inv"]) == [{"n": 0}]
