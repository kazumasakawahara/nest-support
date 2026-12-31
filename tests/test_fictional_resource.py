"""D-1：架空の機関の一覧と、それを架空の資源の DB に入れる道具（scripts/load_fictional_resource.py）。DB を使わない。

- 入れる機関は 4 つ。3 事例に出てくる 3 つと、候補が二つのときの確かめ用の一つ（2026-12-31 河原さん。台帳 G-137）
- 道具は 127.0.0.1:34687 にだけつなぐ。向き先の設定（NEST_RESOURCE_TARGET）には従わない
- 印の無い機関（一覧に無い機関）が入っていれば、書く前に止まる
- 何度流しても同じ中身（MERGE と SET だけ）。消す処理は無い
- compose の新しいサービスは profile つきで、ふだんの起動では動かない
"""
import json
import re
from pathlib import Path

import pytest

from tests import doc_commands

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "docs" / "fixtures" / "resource_kakuu.json"
COMPOSE = REPO / "docker-compose.yml"
NAMES = ["架空相談室あおば", "架空市しらさぎ区役所 生活保護担当", "架空市しらさぎ区役所 生活保護担当 分室", "架空デザイン工房"]


@pytest.fixture
def tool():
    return doc_commands.load("load_fictional_resource.py")


def _data():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# ---- 一覧 ----
def test_the_list_holds_the_four_fictional_orgs():
    data = _data()
    assert sorted(o["name"] for o in data["organizations"]) == sorted(NAMES)
    by_name = {o["name"]: o for o in data["organizations"]}
    assert by_name["架空相談室あおば"]["kind"] == "DisabilityConsultationOffice"
    assert [s["serviceTypeName"] for s in by_name["架空相談室あおば"]["services"]] == ["計画相談支援"]
    assert by_name["架空デザイン工房"]["kind"] == "DisabilityServiceOffice"
    assert [s["serviceTypeName"] for s in by_name["架空デザイン工房"]["services"]] == ["就労継続支援Ｂ型"], "Ｂは全角（実際の資源の側と同じ書き方）"
    for name in NAMES[1:3]:
        assert by_name[name]["kind"] == "WelfareOffice" and by_name[name]["services"] == []
    assert {by_name[n]["area"] for n in NAMES} == {"架空市あおば区", "架空市しらさぎ区", "架空市ほたる区"}
    assert sorted(a["name"] for a in data["areas"]) == ["架空市", "架空市あおば区", "架空市しらさぎ区", "架空市ほたる区"]


def test_no_medical_org_and_no_group_home_is_in_the_list():
    text = FIXTURE.read_text(encoding="utf-8")
    for word in ("クリニック", "病院", "グループホーム"):
        assert word not in text


def test_everything_in_the_list_is_marked_fictional_and_cannot_collide_with_real_numbers():
    from nest import ids
    data = _data()
    assert "架空" in data["_fictional"]
    assert all("架空" in o["name"] and o["orgId"].startswith("ORG-0000000000FCT") and ids.is_valid_org_id(o["orgId"]) for o in data["organizations"])
    assert all(a["areaCode"].startswith("99") and a["areaCode"][5] == str(ids.area_check_digit(a["areaCode"][:5]))
               for a in data["areas"]), "都道府県の番号に 99 は無い。形は団体コードと同じ"
    numbers = [o[k] for o in data["organizations"] for k in ("wamnetOfficeNo", "kaigoOfficeNo") if o.get(k)]
    assert numbers and all(n.startswith("99") for n in numbers)
    assert len({o["orgId"] for o in data["organizations"]}) == 4
    assert not re.search(r"0\d{1,4}-\d{1,4}-\d{4}", FIXTURE.read_text(encoding="utf-8")), "電話番号を書かない"


def test_the_two_similar_orgs_can_be_told_apart_by_the_candidate_rules():
    """登録の名前が原文の名前を含むときだけ候補に出る。二つとも出て、どちらも選べる"""
    from nest import org_candidates as oc
    data = _data()
    rows = [{"orgId": o["orgId"], "name": o["name"], "kind": o["kind"], "areas": [o["area"]], "address": o.get("address"),
             "serviceTypes": [], "siteAddresses": []} for o in data["organizations"] if "生活保護担当" in o["name"]]
    assert len(rows) == 2 and all("架空市しらさぎ区役所 生活保護担当" in r["name"] for r in rows)
    assert [c["selectable"] for c in oc.shown(rows)] == [True, True]


# ---- 入れる道具 ----
class FakeTx:
    def __init__(self, db):
        self.db = db

    def run(self, query, **params):
        self.db.seen.append((query, params))
        if "RETURN count(o) AS strangers" in query:
            return [{"strangers": self.db.strangers}]
        return []


class FakeSession:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_read(self, work):
        return work(FakeTx(self.db))

    def execute_write(self, work):
        self.db.writes += 1
        return work(FakeTx(self.db))


class FakeDriver:
    def __init__(self, strangers=0):
        self.strangers, self.seen, self.writes = strangers, [], 0

    def session(self, **kw):
        return FakeSession(self)


def test_the_tool_connects_only_to_the_fictional_port(tool, monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "public")
    assert tool.URI == "bolt://127.0.0.1:34687"
    with pytest.raises(tool.Refused, match="34687"):
        tool.load(FakeDriver(), "bolt://127.0.0.1:38687", _data())
    with pytest.raises(tool.Refused):
        tool.load(FakeDriver(), "bolt://127.0.0.1:37687", _data())


def test_it_stops_before_writing_when_an_unlisted_org_is_there(tool):
    d = FakeDriver(strangers=3)
    with pytest.raises(tool.Refused, match="3 件"):
        tool.load(d, tool.URI, _data())
    assert d.writes == 0, "書く前に止まる"
    assert d.seen[0][1]["ids"] == sorted(o["orgId"] for o in _data()["organizations"])


def test_it_writes_the_orgs_and_the_mark_and_never_deletes(tool):
    from nest import db_marks
    d = FakeDriver()
    out = tool.load(d, tool.URI, _data())
    assert out == {"organizations": 4, "areas": 4, "services": 2, "mark": db_marks.FICTIONAL_RESOURCE}
    assert d.writes == 1, "一つの取引で入れる（途中で止まれば何も入らない）"
    written = " ".join(q for q, _ in d.seen[1:])
    assert "MERGE (m:%s" % db_marks.FICTIONAL_RESOURCE in written
    for label in ("Organization", "Area", "Service"):
        assert "MERGE" in written and ":%s" % label in written
    assert not re.search(r"\b(DELETE|DETACH|REMOVE|DROP|CREATE)\b", written), "消さない。作るのは MERGE だけ（何度流しても同じ）"
    again = FakeDriver()
    tool.load(again, tool.URI, _data())
    assert [q for q, _ in again.seen] == [q for q, _ in d.seen] and [p for _, p in again.seen] == [p for _, p in d.seen]


def test_what_it_writes_is_what_the_candidate_search_reads(tool):
    """候補の照会（org_candidates.INVOLVEMENT_SEARCH）が読むラベル・関係・項目を、入れる側が全部書く"""
    d = FakeDriver()
    tool.load(d, tool.URI, _data())
    written = " ".join(q for q, _ in d.seen[1:])
    for piece in ("o.status = 'Active'", "s.status = 'Active'", ":LOCATED_IN", ":PROVIDES", ":PART_OF", "serviceTypeName", "siteAddress",
                  "wamnetOfficeNo", "kaigoOfficeNo", "o.address", "o.kind", "areaCode"):
        assert piece in written, piece


def test_the_tool_only_shows_the_plan_without_write(tool, monkeypatch, capsys):
    monkeypatch.setattr(tool, "open_driver", lambda: (_ for _ in ()).throw(AssertionError("つながない")))
    assert tool.main([]) == 0
    out = capsys.readouterr().out
    assert "入れていない" in out and "--write" in out and "34687" in out
    for name in NAMES:
        assert name in out


def test_the_gate_and_the_query_servers_have_no_tool_that_loads_orgs():
    for f in ("nest/mcp_gate.py", "nest/mcp_resource.py", "nest/mcp_personal.py"):
        text = (REPO / f).read_text(encoding="utf-8")
        assert "load_fictional_resource" not in text and "resource_kakuu" not in text.replace("docs/fixtures/resource_kakuu.json）\"", "")


# ---- compose ----
def _block():
    text = COMPOSE.read_text(encoding="utf-8")
    return text.split("\n  neo4j-resource-fictional:\n", 1)[1]


def test_the_new_service_is_in_its_own_profile_on_local_ports():
    block = _block()
    assert 'profiles: ["fictional"]' in block and "container_name: nest-redesign-resource-fictional" in block
    assert '"127.0.0.1:34474:7474"' in block and '"127.0.0.1:34687:7687"' in block
    assert "${NEST_RESOURCE_PASSWORD:?" in block, "新しい設定を足さない"
    assert "./nest_neo4j_resource_fictional_data:/data" in block and "./nest_neo4j_resource_fictional_logs:/logs" in block
    assert 'restart: "no"' in block and 'NEO4J_dbms_usage__report_enabled: "false"' in block
    settings = "\n".join(l for l in COMPOSE.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))
    assert "35687" not in settings and "35474" not in settings, "実データの DB の番号（台帳 G-117）は使わない"


def test_the_services_that_were_there_are_not_changed():
    """compose の変更は、新しいサービスを足すだけ。前からあるサービスの中身は、main のものと同じ"""
    text = COMPOSE.read_text(encoding="utf-8")
    before = text.split("\n  neo4j-resource-fictional:\n", 1)[0]
    lines = [l for l in before.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    names = [l.strip()[:-1] for l in lines if re.fullmatch(r"  [a-z][a-z0-9-]*:", l)]
    assert names == ["neo4j-personal", "neo4j-resource", "neo4j-test"]
    ports = re.findall(r'"127\.0\.0\.1:(\d+):', before)
    assert ports == ["37474", "37687", "38474", "38687", "36474", "36687"]
    assert before.count("profiles:") == 1 and 'profiles: ["test"]' in before
