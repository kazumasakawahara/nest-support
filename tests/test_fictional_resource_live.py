"""D-1：架空の機関だけの資源の DB を、起動した DB で確かめる（2026-12-31 河原さん。台帳 G-137・G-138）。

流すのは、NEST_LIVE_DB=1 に加えて、専用の環境変数 NEST_FICTIONAL_RESOURCE_DB=1 を付けたときだけ。付けなければ省略と出る
（今の全試験の流し方は変わらない）。
- 個人の側は試験用の DB（127.0.0.1:36687）だけ。試走の DB（37687）には触れない（tests/conftest.py が始まりで確かめる）
- 資源の側は、架空の資源の DB（127.0.0.1:34687）。試験は、架空の機関を入れる処理（scripts/load_fictional_resource.py の load）を
  呼ぶ。何度流しても同じ中身になる。消す処理は無い。一覧に無い機関が入っていれば、書く前に止まる
- 終わりの二つは、公開情報の資源の DB（38687。読むだけ）で、本番の設定のままでは架空の機関が出ないことを確かめる
出力は件数だけ（一覧を assert に置かない）。
"""
import os

import pytest

from tests import doc_commands
from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_provider_choice import NAME, _b3, _proposal

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1" or os.environ.get("NEST_FICTIONAL_RESOURCE_DB") != "1",
                                reason="NEST_LIVE_DB=1 と NEST_FICTIONAL_RESOURCE_DB=1 の両方があるときだけ（架空の資源の DB 127.0.0.1:34687 を使う）")

NAMES = {"架空相談室あおば": 1, "架空市しらさぎ区役所 生活保護担当": 2, "架空デザイン工房": 1}


@pytest.fixture(scope="module")
def tool():
    return doc_commands.load("load_fictional_resource.py")


@pytest.fixture(scope="module")
def loaded(tool):
    """架空の機関を入れる（二度流して、同じ中身になることも見る）。入れた数と、二度の後の機関の数を返す。"""
    data = tool.read_fixture()
    with tool.open_driver() as d:
        first = tool.load(d, tool.URI, data)
        second = tool.load(d, tool.URI, data)
        records, _, _ = d.execute_query(
            "MATCH (o:Organization) WITH count(o) AS orgs MATCH (s:Service) WITH orgs, count(s) AS services "
            "MATCH (a:Area) RETURN orgs, services, count(a) AS areas", database_="neo4j")
    return {"first": first, "second": second, "counts": records[0].data()}


@pytest.fixture
def fictional(monkeypatch, loaded):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    return loaded


def test_loading_twice_leaves_the_same_four_orgs(loaded):
    assert loaded["first"] == loaded["second"]
    assert loaded["counts"] == {"orgs": 4, "services": 2, "areas": 4}, "二度流しても増えない"


def test_the_personal_side_is_the_test_db():
    from nest import connections
    assert connections.uri("personal") == "bolt://127.0.0.1:36687", "個人の側は試験用の DB だけ。37687 には触れない"


def test_both_marks_are_there_and_the_resource_side_opens(driver, fictional):  # noqa: F811
    from nest import connections, db_marks, resource_target
    assert connections.uri("resource") == "bolt://127.0.0.1:34687"
    with resource_target.driver(driver) as r:
        assert db_marks.read_resource(r) is True
    assert db_marks.read(driver)["fictional"] is True


def test_the_orgs_of_the_three_cases_come_up_as_candidates(driver, fictional):  # noqa: F811
    from nest import org_candidates as oc, resource_target
    with resource_target.driver(driver) as r:
        for name, want in NAMES.items():
            shown = oc.shown(oc.for_involvement(r, name)["candidates"])
            assert len(shown) == want, "候補の数が合わない（%d 件。期待 %d 件）" % (len(shown), want)
            assert sum(1 for c in shown if c["selectable"]) == want, "選べない候補がある"
        services = [c["serviceTypes"] for c in oc.for_involvement(r, "架空デザイン工房")["candidates"]]
    assert services == [["就労継続支援Ｂ型"]]


def test_b3_goes_through_with_the_fictional_resource_db(driver, setup, fictional):  # noqa: F811
    """事例 B-3（他の機関の書面）：候補が二つ出て、職員が選んだ一つで、未確定の記録が入る"""
    from nest import mcp_gate, resource_target
    before = _pending(driver)
    with resource_target.driver(driver) as r:
        out = mcp_gate._submit(driver, setup["code"], _b3(), _proposal(), resource_driver=r)
    assert not out["ok"] and out["stage"] == "choice" and _pending(driver) == before
    from nest.gate import provider_choice
    from tests.test_window import chosen_in_the_window, row_of
    token = out["providerChoice"]["choiceToken"]
    assert "candidates" not in out["providerChoice"] and out["providerChoice"]["candidateCount"] == 2, "候補の中身は返さない。数だけ"
    candidates = provider_choice.STORE[token]["candidates"]  # 窓に出る控え（2026-12-31：案 B）
    assert len(candidates) == 2 and sum(1 for c in candidates if c["selectable"]) == 2
    picked = [c for c in candidates if c["name"] == NAME]
    assert len(picked) == 1
    c = picked[0]
    with chosen_in_the_window(row=row_of(provider_choice.STORE, token, lambda x: x["name"] == NAME)):  # 職員が、偽の窓でその行を選ぶ
        done = mcp_gate._choose(driver, setup["code"], token)
    assert done["ok"], done.get("errors")
    assert _pending(driver) > before
    linked = _q(driver, "MATCH (:Record)-[:PROVIDED_BY]->(o:Organization {orgId: $id}) RETURN count(*) AS n", id=c["orgId"])[0]["n"]
    assert linked >= 1


def test_the_review_screen_reads_the_fictional_org(driver, fictional):  # noqa: F811
    from nest import resource_target
    from nest.gate import approve as ap
    with resource_target.driver(driver) as r:
        ids = [x["id"] for x in _q(r, "MATCH (o:Organization) RETURN o.orgId AS id")]
        places = ap._org_places(r, ids)
    assert len(places) == 4 and sum(1 for p in places.values() if p["location"] and p["detail"].startswith("種類 ")) == 4


# ---- 本番の設定（向き先は公開）のままでは、架空の機関は出ない ----
def test_with_the_public_target_the_fictional_orgs_do_not_come_up(driver, loaded, monkeypatch):  # noqa: F811
    from nest import connections, org_candidates as oc, resource_target
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    assert connections.uri("resource") == "bolt://127.0.0.1:38687"
    found = 0
    with resource_target.driver(driver) as r:
        for name in NAMES:
            found += len(oc.for_involvement(r, name)["candidates"])
    assert found == 0, "公開情報の資源の DB で、架空の機関の名前に候補が %d 件出た" % found


def test_the_public_resource_db_has_no_fictional_mark_and_none_of_the_fictional_ids(tool, monkeypatch):
    from nest import db_marks, resource_target
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    ids = sorted(o["orgId"] for o in tool.read_fixture()["organizations"])
    with resource_target.driver() as r:
        marked = db_marks.read_resource(r)
        records, _, _ = r.execute_query("MATCH (o:Organization) WHERE o.orgId IN $ids RETURN count(o) AS n", {"ids": ids}, database_="neo4j")
    assert marked is False and records[0]["n"] == 0
