"""名前のある架空の人 20 人を、練習用の DB に入れる道具（Mac の窓の通しの準備。2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない。

- 入れるのは、架空の本人一人と、有効な記録一件と、その本人に続柄のある人 20 人。名前はどれも架空（姓は「架空」）
- 同じ「親」の人が二人（母と父）。母は順位 1 のキーパーソン。姉は順位 2 のキーパーソン
- 架空の印のある DB（練習用）でだけ動く。実データの印があれば止まる。消す処理は無い
- 出すのは、本人の仮名と件数だけ（名前・ID は出さない）
"""
import importlib.util
from pathlib import Path

import pytest

from nest.gate import validate as gv

REPO = Path(__file__).resolve().parents[1]
STAFF = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("load_fictional_people", REPO / "scripts/load_fictional_people.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_request_has_twenty_named_fictional_people_and_passes_the_gate_check(tool):
    req = tool.people_request(STAFF, "req-1")
    rep = gv.validate(req)
    assert rep["ok"], rep["errors"]
    people = [n for n in req["nodes"] if n["label"] == "Person"]
    assert len(people) == 20 and len({p["properties"]["givenName"] for p in people}) == 20
    assert all(p["properties"]["familyName"] == "架空" and p["properties"]["familyNameKana"] == "かくう" for p in people)
    assert all(n["origin"] == "Human" for n in req["nodes"])
    (client,) = [n for n in req["nodes"] if n["label"] == "Client"]
    assert client["properties"]["familyName"] == "架空"
    (record,) = [n for n in req["nodes"] if n["label"] == "Record"]
    assert "架空" in record["properties"]["quote"]


def test_two_people_are_parents_and_the_key_persons_are_the_mother_and_the_sister(tool):
    req = tool.people_request(STAFF, "req-1")
    lines = [(r["from"], r["properties"]) for r in req["relationships"] if r["type"] == "RELATED_TO"]
    parents = sorted(ref for ref, p in lines if p["kind"] == "Parent")
    assert parents == ["p01", "p02"], "同じ「親」の人が二人"
    keys = sorted((p["rank"], ref) for ref, p in lines if p["kind"] == "KeyPerson")
    assert keys == [(1, "p01"), (2, "p03")]
    assert all(p["status"] == "Active" and p["evidenceRecordIds"] == ["rec"] and "until" not in p for _, p in lines)
    assert {ref for ref, _ in lines} == {"p%02d" % n for n in range(1, 21)}, "どの人も、この本人に続柄がある"


def test_the_twenty_are_all_listed_and_the_parents_are_told_apart_by_name_only(tool):
    from nest.gate import person_choice
    req = tool.people_request(STAFF, "req-1")
    by_ref = {n["ref"]: n["properties"] for n in req["nodes"] if n["label"] == "Person"}
    rows = []
    for ref, props in by_ref.items():
        rels = [{"kind": r["properties"]["kind"], "status": "Active", "rank": r["properties"].get("rank"), "ended": False}
                for r in req["relationships"] if r["type"] == "RELATED_TO" and r["from"] == ref]
        rows.append(dict(id="PER-%026d" % int(ref[1:]), status="Active", registeredOn="2027-01-02", rels=rels,
                         **{k: props.get(k) for k in ("familyName", "givenName", "familyNameKana", "givenNameKana")}))
    found = person_choice.shown(rows)["candidates"]
    assert len(found) == 20 and all(c["selectable"] for c in found)
    mother = next(c for c in found if c["personId"] == "PER-%026d" % 1)
    assert person_choice.same_value_lines(mother, found) == ["同じ「親」の人が、ほかに 1 人います。名前で確かめてください。"]


class _Db:
    def __init__(self, fictional=True, real=False):
        self.marks, self.sent = {"fictional": fictional, "real": real}, []


@pytest.mark.parametrize("marks, word", [(dict(fictional=False), "架空の印が無い"), (dict(fictional=True, real=True), "実データの印")])
def test_it_writes_nothing_outside_the_practice_db(tool, monkeypatch, capsys, marks, word):
    db = _Db(**marks)
    monkeypatch.setattr(tool.db_marks, "read", lambda d: d.marks)
    monkeypatch.setattr(tool.gw, "submit", lambda req, d: db.sent.append(req) or {"ok": True, "ids": {}})
    assert tool.main(["--staff", STAFF], driver=db) == 1
    assert db.sent == [] and word in capsys.readouterr().out


def test_it_prints_the_code_and_the_count_only(tool, monkeypatch, capsys):
    db = _Db()
    monkeypatch.setattr(tool.db_marks, "read", lambda d: d.marks)
    monkeypatch.setattr(tool.gw, "submit", lambda req, d: db.sent.append(req) or {"ok": True, "ids": {"c": "CLI-" + "1" * 26, "rec": "REC-" + "1" * 26}})
    monkeypatch.setattr(tool, "_code", lambda d, client_id: "C-7K3M9Q")
    assert tool.main(["--staff", STAFF], driver=db) == 0
    out = capsys.readouterr().out
    assert "C-7K3M9Q" in out and "20 人" in out and len(db.sent) == 1
    for word in ("冬子", "春香", "PER-", "CLI-"):
        assert word not in out, word
    assert "キーパーソンの交代：母から父へ（順位 1、" in out, "窓の通しで貼る補足メモの例（日付は今日）"


def test_the_tool_has_no_way_to_delete_and_connects_through_the_usual_setting(tool):
    src = (REPO / "scripts/load_fictional_people.py").read_text(encoding="utf-8")
    assert "DELETE" not in src and "DETACH" not in src and "35687" not in src and "bolt://" not in src
    assert 'connections.driver("personal")' in src
