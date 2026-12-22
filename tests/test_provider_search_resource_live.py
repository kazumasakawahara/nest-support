"""2026-12-23 河原さん：provider-search の資源の側の照会が、事業所の所在地（拠点の側 Service.siteAddress）と
情報の時点（取り込み元から取得した日）を返すことを、資源の DB（127.0.0.1:38687）を読むだけで確かめる。
NEST_LIVE_DB=1 のときだけ。資源の側には書かない。事業所の名前は試験に書かない（区域と事業所は照会で選ぶ）。

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_provider_search_resource_live.py
"""
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_read_skills_canon import _queries  # noqa: E402


@pytest.fixture(scope="module")
def resource():
    from nest import connections
    with connections.driver("resource") as d:
        yield d


def _run(d, q, **params):
    from nest import mcp_guard
    return mcp_guard.run_read(d, q, {k: v for k, v in params.items() if "$" + k in q}, personal=False)


def _query(*needles):
    [q] = [q for _, side, q in _queries("provider-search") if side == "resource" and all(n in q for n in needles)]
    return q


def test_candidates_carry_the_address_of_every_site(resource):
    # サービスを出す事業所の多い区域を選ぶ。その区域のサービス（拠点）を、所在地つきで一つも落とさず返す
    areas = _run(resource, "MATCH (o:Organization {status: 'Active'})-[:LOCATED_IN]->(a:Area) "
                           "MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'}) "
                           "RETURN a.areaCode AS code, count(DISTINCT o) AS orgs, count(s) AS services ORDER BY orgs DESC")
    area = areas[0]
    [row] = _run(resource, _query("foundBy"), areaCode=area["code"], serviceType="", orgIds=[], limit=5000)
    offices = [o for o in row["organizations"] if o.get("sites")]
    assert len(offices) == area["orgs"]
    sites = [s for o in offices for s in o["sites"]]
    assert sum(len(s["services"]) for s in sites) == area["services"]
    assert all(s["siteAddress"] and s["siteName"] for s in sites)
    assert all(o["retrievedAt"] for o in row["organizations"])  # 確かめた日が空でも、取得した日は必ず出る
    assert all("address" in o and "phone" in o and "checkedOn" in o for o in row["organizations"])  # 窓口の欄は残す


def test_details_list_every_site_of_an_office_with_several_addresses(resource):
    many = _run(resource, "MATCH (o:Organization)-[:PROVIDES]->(s:Service {status: 'Active'}) "
                          "WITH o, count(DISTINCT s.siteAddress) AS addresses, count(s) AS services WHERE addresses >= 2 "
                          "RETURN o.orgId AS orgId, addresses, services ORDER BY addresses DESC, orgId")
    assert many  # 所在地が 2 つ以上の事業所がある（2026-12-23 に 228 件）
    want = many[0]
    [row] = _run(resource, _query("corporateName"), orgIds=[want["orgId"]])
    assert len({s["siteAddress"] for s in row["sites"]}) == want["addresses"]
    assert sum(len(s["services"]) for s in row["sites"]) == want["services"]
    assert row["retrievedAt"] and "address" in row and "phone" in row and "checkedOn" in row
