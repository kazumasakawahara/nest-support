"""差し戻した記録と同じ内容を入れ直す。起動した個人の側（試験用の DB）で確かめる。NEST_LIVE_DB=1 のときだけ。架空のデータだけ。

どの場面も、書き込みが終わるところまで見る（2026-12-31 河原さん。台帳 G-145）。確かめは件数で行う。
- ゲートそのもの（field-ui と同じ経路）：差し戻した記録とまったく同じ依頼が、未確定で入り、注意に差し戻した日と
  「理由の記入あり／なし」が出る。理由の文は出ない（台帳 G-146）。入れ直した後のもう一度は、未確定の記録と同じなので二重登録で止まる
- 理由の文は、新しい記録から読める（ゲートの rejected_twins。端末の show と承認の出力が使う）
- 自分の記録（受付）：差し戻した後、まったく同じ案が入る
- 他の機関の書面（受付）：差し戻した後、まったく同じ案と同じ機関で、書き込みの終わりまで通る
- 記録を差し戻した出力に、その記録を根拠にしている未確定の事実の件数と ID が出る。自動では差し戻さない
"""
import os
import uuid

import pytest

from tests.test_document_twice_live import _first, _put_in, _records, candidates  # noqa: F401
from tests.test_gate_write_live import _count, _records_req
from tests.test_mcp_gate_live import _pending, _proposal, _q, driver, setup  # noqa: F401

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")


def _rid():
    return "req-" + uuid.uuid4().hex


def _status_count(driver, text, status):  # noqa: F811
    return _count(driver, "MATCH (r:Record {text: $t, status: $s}) RETURN count(r) AS n", t=text, s=status)


@pytest.mark.parametrize("reason, shown", [("引用と中身が合わない（架空）", "理由の記入あり"), (None, "理由の記入なし")])
def test_the_gate_takes_the_same_request_again_after_a_reject(driver, setup, reason, shown):  # noqa: F811
    admin, client = setup["admin"], setup["client"]
    from nest.gate import approve as ap
    from nest.gate import write as gw
    text = "架空の出し直し %s" % uuid.uuid4().hex
    first = gw.submit(_records_req(admin, client, [text]), driver)
    assert first["ok"] and first["warnings"] == []
    assert ap.reject(driver, admin, {"label": "Record", "id": first["ids"]["r0"]}, _rid(), reason=reason)["ok"]
    again = gw.submit(_records_req(admin, client, [text]), driver)
    assert again["ok"], again["errors"]
    assert len(again["warnings"]) == 1
    assert sum(1 for w in again["warnings"] if "差し戻した記録" in w and "差し戻した日" in w and shown in w) == 1
    assert sum(1 for w in again["warnings"] if reason and reason in w) == 0, "理由の文は返さない"
    with driver.session(database="neo4j") as s:
        twins = s.execute_read(gw.rejected_twins, again["ids"]["r0"])
    assert [(t["id"] == first["ids"]["r0"], t["reason"] == reason) for t in twins] == [(True, True)], "理由の文は、新しい記録から読める"
    assert (_status_count(driver, text, "Inactive"), _status_count(driver, text, "Pending")) == (1, 1), "書き込みが終わっている"
    third = gw.submit(_records_req(admin, client, [text]), driver)
    assert not third["ok"] and sum(1 for e in third["errors"] if "二重登録" in e) == 1, "未確定の記録と同じ内容は、今までどおり止まる"
    assert _status_count(driver, text, "Pending") == 1


def test_an_own_record_goes_in_again_after_a_reject(driver, setup):  # noqa: F811
    from nest import mcp_gate
    from nest.gate import approve as ap
    first = mcp_gate._submit(driver, setup["code"], setup["original"], _proposal(setup))
    assert first["ok"], first["errors"]
    records = _records(driver, setup, "Pending")
    assert len(records) == 2
    for r in records:
        assert ap.reject(driver, setup["admin"], {"label": "Record", "id": r["id"]}, _rid(), reason="出し直す")["ok"]
    again = mcp_gate._submit(driver, setup["code"], setup["original"], _proposal(setup))
    assert again["ok"], again["errors"]
    assert sum(1 for w in again["warnings"] if "差し戻した記録" in w and "理由の記入あり" in w) == 2
    assert sum(1 for w in again["warnings"] if "出し直す" in w) == 0
    assert (len(_records(driver, setup, "Inactive")), len(_records(driver, setup, "Pending"))) == (2, 2), "書き込みが終わっている"


def test_the_very_same_document_goes_in_again_after_a_reject(driver, setup, candidates):  # noqa: F811
    """行き止まりの二つ目：まったく同じ案（要約も選ぶ機関も同じ）の出し直しが、書き込みの終わりまで通る"""
    from nest.gate import approve as ap
    assert _put_in(driver, setup, _first())["ok"]
    (record,) = _records(driver, setup, "Pending")
    before = _pending(driver)
    rejected = ap.reject(driver, setup["admin"], {"label": "Record", "id": record["id"]}, _rid(), reason="出し直す")
    assert rejected["ok"], rejected["errors"]
    assert [d["label"] for d in rejected["dependents"]] == ["PublicAssistance"], "その記録を根拠にしている未確定の事実を返す"
    assert _pending(driver) == before - 1, "差し戻したのは記録だけ。事実は自動で差し戻さない"
    done = _put_in(driver, setup, _first())
    assert done["ok"], done["errors"]
    assert done["counts"] == {"Record": 1, "PublicAssistance": 1}
    assert sum(1 for w in done["warnings"] if "差し戻した記録" in w and "理由の記入あり" in w) == 1
    assert sum(1 for w in done["warnings"] if "出し直す" in w) == 0
    assert (len(_records(driver, setup, "Inactive")), len(_records(driver, setup, "Pending"))) == (1, 1), "書き込みが終わっている"
    assert _pending(driver) == before - 1 + 2


def test_approving_does_not_report_dependents(driver, setup, candidates):  # noqa: F811
    from nest.gate import approve as ap
    assert _put_in(driver, setup, _first())["ok"]
    (record,) = _records(driver, setup, "Pending")
    out = ap.approve(driver, setup["admin"], {"label": "Record", "id": record["id"]}, _rid())
    assert out["ok"] and "dependents" not in out
