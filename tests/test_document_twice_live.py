"""同じ書面の二度目と、根拠の記録の提供元を、起動した個人の側（試験用の DB）で確かめる。NEST_LIVE_DB=1 のときだけ。架空のデータだけ。

どの場面も、書き込みが終わるところまで見る（2026-12-31 河原さん。台帳 G-144）。確かめは件数で行う。
- 同じ引用の案をもう一度出すと、候補を引く前に止まり、件数は変わらない（未確定のとき・承認済みのとき。案内が違う）
- 承認済みの書面に、新しい引用だけの案を足すと、機関を選んだ後に、未確定で入る
- 記録を差し戻した後、直した案（要約を変えた）を出し直すと、機関を選んだ後に、未確定で入る
- 生活保護の中身（review_items）に、根拠の記録の提供元が添えられる
- 候補は資源の側を使わず、決めた一覧に替える（資源の側は起こさなくてよい）
"""
import os
import uuid

import pytest

from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_provider_choice import C1, C2, NAME, QUOTE
from tests.test_window import chosen_in_the_window

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

Q2 = "担当は、生活保護担当の第一係とする。"
ORIGINAL = "架空市しらさぎ区役所 生活保護担当からの文書（2026-12-01）\n\n%s【確認済み】\n%s【確認済み】\n" % (QUOTE, Q2)


def _fact(quote, **over):
    return dict({"quote": quote, "recordKind": "Document", "certainty": "Hearsay", "providerCertainty": "Confirmed",
                 "informantKind": "DocumentOnly"}, **over)


def _first(**over):
    return {"documentKind": "ProvisionDocument", "providerName": NAME, "facts": [_fact(QUOTE, **over)],
            "publicAssistances": [{"quote": QUOTE, "type": "PublicAssistance", "startDate": "2026-12-01"}]}


def _second():
    return {"documentKind": "ProvisionDocument", "providerName": NAME, "facts": [_fact(Q2)]}


@pytest.fixture
def candidates(monkeypatch):
    from nest import org_candidates
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda d, name, **kw: {"query": name, "candidates": [C1, C2], "truncated": False})


def _put_in(driver, setup, proposal):  # noqa: F811
    """候補を出し、機関を選び、書き込みが終わるところまで通す。返り値は choose の返事"""
    from nest import mcp_gate
    out = mcp_gate._submit(driver, setup["code"], ORIGINAL, proposal, resource_driver=object())
    assert out["stage"] == "choice" and out["providerChoice"]["choiceToken"], out["errors"]
    with chosen_in_the_window(row=1):  # 2026-12-31：職員が、偽の窓で一つ目（C1）を選ぶ（案 B。本物の窓は出さない）
        return mcp_gate._choose(driver, setup["code"], out["providerChoice"]["choiceToken"])


def _records(driver, setup, status):  # noqa: F811
    return _q(driver, "MATCH (:Client {clientId: $c})<-[:ABOUT]-(r:Record {status: $s}) RETURN r.recordId AS id ORDER BY id",
              c=setup["client"], s=status)


def _stopped(driver, setup, proposal):  # noqa: F811
    from nest import mcp_gate
    before = _pending(driver)
    out = mcp_gate._submit(driver, setup["code"], ORIGINAL, proposal, resource_driver=object())
    assert (out["ok"], out["stage"], "providerChoice" in out) == (False, "duplicate", False)
    assert _pending(driver) == before, "何も書かない"
    return "\n".join(out["errors"])


def test_the_same_quote_stops_while_pending_and_after_approval(driver, setup, candidates):  # noqa: F811
    from nest.gate import approve as ap
    assert _put_in(driver, setup, _first())["ok"]
    text = _stopped(driver, setup, _first(text="生活保護が始まった（言い換え）"))
    assert ("差し戻してから" in text, "差し戻せない" in text) == (True, False)
    (record,) = _records(driver, setup, "Pending")
    done = ap.approve(driver, setup["admin"], {"label": "Record", "id": record["id"]}, "req-" + uuid.uuid4().hex)
    assert done["ok"], done["errors"]
    text = _stopped(driver, setup, _first(text="生活保護が始まった（言い換え）"))
    assert ("差し戻してから" in text, "差し戻せない" in text) == (False, True)


def test_a_new_quote_goes_into_an_approved_document(driver, setup, candidates):  # noqa: F811
    """行き止まりの一つ目：承認済みの書面に、書き漏らした事実を足せる"""
    from nest.gate import approve as ap
    assert _put_in(driver, setup, _first())["ok"]
    (record,) = _records(driver, setup, "Pending")
    assert ap.approve(driver, setup["admin"], {"label": "Record", "id": record["id"]}, "req-" + uuid.uuid4().hex)["ok"]
    done = _put_in(driver, setup, _second())
    assert done["ok"], done["errors"]
    assert done["counts"] == {"Record": 1}
    assert sum(1 for w in done["warnings"] if "同じ書面から、すでに 1 件" in w) == 1
    assert (len(_records(driver, setup, "Active")), len(_records(driver, setup, "Pending"))) == (1, 1), "書き込みが終わっている"


def test_a_corrected_proposal_goes_in_after_a_reject(driver, setup, candidates):  # noqa: F811
    """行き止まりの二つ目のうち、直した案。まったく同じ案の出し直しは tests/test_resubmit_after_reject_live.py"""
    from nest.gate import approve as ap
    assert _put_in(driver, setup, _first())["ok"]
    (record,) = _records(driver, setup, "Pending")
    rejected = ap.reject(driver, setup["admin"], {"label": "Record", "id": record["id"]}, "req-" + uuid.uuid4().hex, reason="出し直す")
    assert rejected["ok"], rejected["errors"]
    done = _put_in(driver, setup, _first(text="生活保護を開始する旨の文書（直した要約）"))  # 要約には、原文に無い数字を書かない
    assert done["ok"], done["errors"]
    assert (len(_records(driver, setup, "Inactive")), len(_records(driver, setup, "Pending"))) == (1, 1), "書き込みが終わっている"


def test_the_fact_from_a_document_carries_the_provider_of_its_evidence(driver, setup, candidates):  # noqa: F811
    from nest.gate import approve as ap
    assert _put_in(driver, setup, _first())["ok"]
    facts = [i for i in ap.review_items(driver, setup["client"]) if i["label"] == "PublicAssistance"]
    assert len(facts) == 1
    found = facts[0].get("evidenceProviders") or []
    assert [len(f["organizations"]) for f in found] == [1]
    assert sum(1 for f in found for o in f["organizations"] if o["orgId"] == C1["orgId"]) == 1
