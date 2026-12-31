"""同じ書面の二度目と、根拠の記録の提供元を、起動した個人の側（試験用の DB）で確かめる。NEST_LIVE_DB=1 のときだけ。架空のデータだけ。

- 事例 B-3 が入った後、同じ原文を、要約と選ぶ機関を変えて出しても、候補を引く前に止まり、未確定の件数は変わらない
- 入った記録を差し戻すと、同じ書面を出し直せる
- 生活保護の中身（review_items）に、根拠の記録の提供元が添えられる
- 候補は資源の側を使わず、決めた一覧に替える（資源の側は起こさなくてよい）。確かめは件数で行う
"""
import os
import uuid

import pytest

from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_provider_choice import C1, C2, LOC1, NAME, _b3, _proposal

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")


@pytest.fixture
def candidates(monkeypatch):
    from nest import org_candidates
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda d, name, **kw: {"query": name, "candidates": [C1, C2], "truncated": False})


def _put_in(driver, setup):  # noqa: F811
    from nest import mcp_gate
    token = mcp_gate._submit(driver, setup["code"], _b3(), _proposal(), resource_driver=object())["providerChoice"]["choiceToken"]
    done = mcp_gate._choose(driver, setup["code"], NAME, C1["name"], LOC1, "種類 Government", C1["orgId"], token)
    assert done["ok"], done["errors"]
    return done


def test_the_same_document_stops_the_second_time_and_goes_in_again_after_a_reject(driver, setup, candidates):  # noqa: F811
    from nest import mcp_gate
    from nest.gate import approve as ap
    _put_in(driver, setup)
    before = _pending(driver)
    changed = _proposal()
    changed["facts"][0]["text"] = "生活保護が始まった（言い換え）"
    out = mcp_gate._submit(driver, setup["code"], _b3(), changed, resource_driver=object())
    assert (out["ok"], out["stage"], "providerChoice" in out) == (False, "duplicate", False)
    assert _pending(driver) == before, "何も書かない"
    records = _q(driver, "MATCH (:Client {clientId: $c})<-[:ABOUT]-(r:Record {status: 'Pending'}) RETURN r.recordId AS id", c=setup["client"])
    assert len(records) == 1
    rejected = ap.reject(driver, setup["admin"], {"label": "Record", "id": records[0]["id"]}, "req-" + uuid.uuid4().hex, reason="出し直す")
    assert rejected["ok"], rejected["errors"]
    again = mcp_gate._submit(driver, setup["code"], _b3(), _proposal(), resource_driver=object())
    assert again["stage"] == "choice" and again["providerChoice"]["choiceToken"], "差し戻した記録だけなら、出し直せる"


def test_the_fact_from_a_document_carries_the_provider_of_its_evidence(driver, setup, candidates):  # noqa: F811
    from nest.gate import approve as ap
    _put_in(driver, setup)
    facts = [i for i in ap.review_items(driver, setup["client"]) if i["label"] == "PublicAssistance"]
    assert len(facts) == 1
    found = facts[0].get("evidenceProviders") or []
    assert [len(f["organizations"]) for f in found] == [1]
    assert sum(1 for f in found for o in f["organizations"] if o["orgId"] == C1["orgId"]) == 1
