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
