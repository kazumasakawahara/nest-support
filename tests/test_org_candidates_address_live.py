"""候補の所在地（住所）と、見分けられない候補を、実際の資源の側で確かめる（2026-12-30 河原さん。台帳 G-133）。
NEST_LIVE_DB=1 のときだけ。資源の側は読むだけ。機関の名前や住所は出力しない（失敗の文にも件数だけを書く）。
"""
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

TWINS = """MATCH (o:Organization {status: 'Active'})
OPTIONAL MATCH (o)-[:LOCATED_IN]->(a:Area)
WITH o, collect(DISTINCT a.name) AS areas
WITH o.name AS name, coalesce(o.address, '') AS address, areas, count(*) AS n, collect(o.orgId) AS ids
WHERE n > 1 AND size(name) >= 2
RETURN name, ids ORDER BY n DESC, name LIMIT 5"""
SAMPLE = "MATCH (o:Organization {status: 'Active'}) WHERE size(o.name) >= 4 RETURN o.name AS name ORDER BY o.orgId LIMIT 20"


@pytest.fixture(scope="module")
def resource():
    from nest import connections
    with connections.driver("resource") as d:
        yield d


def _rows(resource, query):
    records, _, _ = resource.execute_query(query, database_="neo4j")
    return [r.data() for r in records]


def test_every_candidate_carries_an_address_field_and_a_readable_location(resource):
    from nest import org_candidates as oc
    checked = 0
    for row in _rows(resource, SAMPLE):
        found = oc.for_involvement(resource, row["name"])
        shown = oc.shown(found["candidates"])
        bad = [c for c in found["candidates"] if "address" not in c] + [c for c in shown if not c["location"]]
        assert not bad, "住所の欄か所在地の表示が無い候補が %d 件" % len(bad)
        checked += len(shown)
    assert checked > 0, "候補を一件も確かめられなかった"


def test_candidates_that_cannot_be_told_apart_are_not_selectable(resource):
    from nest import org_candidates as oc
    twins = _rows(resource, TWINS)
    if not twins:
        pytest.skip("名前も所在地も同じ機関が無い")
    marked = 0
    for row in twins:
        found = oc.for_involvement(resource, row["name"], limit=200)
        shown = {c["orgId"]: c for c in oc.shown(found["candidates"])}
        same = [shown[i] for i in row["ids"] if i in shown]
        wrong = [c for c in same if c["selectable"]]
        assert not wrong, "見分けられないのに選べる候補が %d 件" % len(wrong)
        marked += len(same)
    assert marked > 0


def test_a_name_that_matches_nothing_still_returns_empty(resource):
    from nest import org_candidates as oc
    assert oc.for_involvement(resource, "架空の存在しない機関名XYZ")["candidates"] == []


# ---- 2026-12-30（台帳 G-134）：見分ける情報を足した後、見分けられない機関が何件残るか（件数だけ） ----
ALL = """MATCH (o:Organization {status: 'Active'})
OPTIONAL MATCH (o)-[:LOCATED_IN]->(a:Area)
WITH o, collect(DISTINCT a.name) AS areas
OPTIONAL MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'})
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, areas, o.address AS address,
       collect(DISTINCT s.serviceTypeName) AS services, o.wamnetOfficeNo AS wamnet, o.kaigoOfficeNo AS kaigo"""


def _groups(rows, with_detail):
    from nest import org_candidates as oc
    groups = {}
    for r in rows:
        c = {"name": r["name"], "kind": r["kind"], "areas": [x for x in r["areas"] if x], "address": r["address"],
             "serviceTypes": [x for x in r["services"] if x], "wamnetOfficeNo": r["wamnet"], "kaigoOfficeNo": r["kaigo"]}
        key = (oc._norm(c["name"]), oc._norm(oc.location(c["areas"], c["address"])), oc._norm(oc.detail(c)) if with_detail else "")
        groups.setdefault(key, []).append(r["orgId"])
    return [g for g in groups.values() if len(g) > 1]


def test_count_the_orgs_that_still_cannot_be_told_apart(resource, capsys):
    rows = _rows(resource, ALL)
    before, after = _groups(rows, False), _groups(rows, True)
    with capsys.disabled():
        print("\n[見分けられない機関] 有効な機関 %d 件。名前と所在地だけ：%d 組・%d 機関。見分ける情報を足した後：%d 組・%d 機関"
              % (len(rows), len(before), sum(map(len, before)), len(after), sum(map(len, after))))
    assert sum(map(len, after)) <= sum(map(len, before)), "見分ける情報を足して、見分けられない機関が増えた"
    assert not after, "見分ける情報を足しても見分けられない機関が %d 組・%d 機関残っている" % (len(after), sum(map(len, after)))


def test_for_involvement_agrees_with_the_whole_count(resource):
    """候補の側の「同じ機関の数」（切る前の全件で数える）が、全体で数えた結果と合う"""
    from nest import org_candidates as oc
    rows = _rows(resource, ALL)
    twins = {i for g in _groups(rows, True) for i in g}
    checked = wrong = 0
    for row in _rows(resource, SAMPLE):
        for c in oc.for_involvement(resource, row["name"], limit=5)["candidates"]:
            checked += 1
            wrong += (c["twins"] > 0) != (c["orgId"] in twins)
    assert checked > 0 and wrong == 0, "同じ機関の数が全体の数え方と合わない候補が %d 件（%d 件中）" % (wrong, checked)
