"""計画 L-ウ：他の機関の書面を、起動した個人の側（試験用の DB）で入れる。NEST_LIVE_DB=1 のときだけ。架空のデータだけ。

- 事例 B-3 の原文：提供元を選ぶまでは何も入らない。選ぶと、記録が未確定（Pending）で入り、受けた側の確度は伝聞、
  提供元の確度は確認済み、提供元の機関に PROVIDED_BY で結ばれる
- 未確定の一覧の中身（review_items）に、提供元が添えられる
- 候補は資源の側を使わず、決めた一覧に替える（資源の側は起こさなくてよい）
"""
import os

import pytest

from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_provider_choice import C1, C2, LOC1, NAME, QUOTE, _b3, _proposal

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")


@pytest.fixture
def candidates(monkeypatch):
    from nest import org_candidates
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda d, name, **kw: {"query": name, "candidates": [C1, C2], "truncated": False})


def test_b3_goes_in_only_after_the_provider_is_chosen(driver, setup, candidates):  # noqa: F811
    from nest import mcp_gate
    from nest.gate import approve as ap
    before = _pending(driver)
    out = mcp_gate._submit(driver, setup["code"], _b3(), _proposal(), resource_driver=object())
    assert not out["ok"] and out["stage"] == "choice" and _pending(driver) == before, "選ぶまでは何も書かない"
    token = out["providerChoice"]["choiceToken"]
    wrong = mcp_gate._choose(driver, setup["code"], NAME, C2["name"], LOC1, "種類 Government", C1["orgId"], token)
    assert not wrong["ok"] and _pending(driver) == before, "名前が機関 ID と合わなければ書かない"
    token = mcp_gate._submit(driver, setup["code"], _b3(), _proposal(), resource_driver=object())["providerChoice"]["choiceToken"]
    done = mcp_gate._choose(driver, setup["code"], NAME, C1["name"], LOC1, "種類 Government", C1["orgId"], token)
    assert done["ok"], done
    assert done["counts"] == {"Record": 1, "PublicAssistance": 1}
    rows = _q(driver, """MATCH (c:Client {clientId: $c})<-[:ABOUT]-(r:Record {quote: $q})-[:PROVIDED_BY]->(o:Organization)
                         RETURN r.status AS st, r.certainty AS c, r.providerCertainty AS p, o.orgId AS org""",
              c=setup["client"], q=QUOTE)
    assert rows == [{"st": "Pending", "c": "Hearsay", "p": "Confirmed", "org": C1["orgId"]}]
    pa = _q(driver, "MATCH (:Client {clientId: $c})-[:RECEIVES]->(p:PublicAssistance) RETURN p.status AS st", c=setup["client"])
    assert pa == [{"st": "Pending"}]
    again = mcp_gate._choose(driver, setup["code"], NAME, C1["name"], LOC1, "種類 Government", C1["orgId"], token)
    assert not again["ok"], "印は一度だけ"
    items = [i for i in ap.review_items(driver, setup["client"]) if i["label"] == "Record" and i.get("provider")]
    assert [o["orgId"] for o in items[0]["provider"]["organizations"]] == [C1["orgId"]]
