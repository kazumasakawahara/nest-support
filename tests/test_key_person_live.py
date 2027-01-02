"""新しい人をキーパーソンにする案を、起動した個人の側（試験用の DB。36687）で通す（2027-01-02 河原さん。台帳 G-180）。
NEST_LIVE_DB=1 のときだけ。架空のデータだけ。道具は MCPServer を通して呼び、窓は偽物。書き込みと承認が終わるところまで見る。

- 補足メモの一行を根拠にした案が、未確定で入る（人・続柄二本・記録二件）。根拠の記録を承認した後、人の窓で承認すると、
  続柄（姉）とキーパーソン（順位 1）が一緒に有効になる。窓に順位が出る
- 同じ順位で期間の重なる人がいる所へ、もう一人を出すと、ゲートが止め、何も入らない。別の順位なら入る
- 前の人が終わっていれば（終わりの日が昨日以前）、同じ順位でも入る
"""
import os
import uuid

import pytest

from tests.test_expire_live import _approve
from tests.test_handover_one_fixes_live import DAY, key_person_request
from tests.test_mcp_gate_live import _q, driver, setup  # noqa: F401
from tests.test_review_window_live import APPROVE, call, windows

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")


def key_person_proposal(rank=1, word=None):
    """姉（新しい人）を、補足メモの一行でキーパーソンにする案と、その原文（DB を使わない試験も、この形を入口の点検に通す）"""
    word = word or uuid.uuid4().hex[:8]
    sister = "姉から電話があった（架空 %s）。" % word
    memo = "キーパーソン：姉（順位 %d）" % rank
    original = "架空の面接記録\n2026-12-20 電話\n%s【伝聞】\n補足メモ %s\n%s【確認済み】\n" % (sister, word, memo)
    proposal = {"documentKind": "OwnCaseRecord",
                "newPeople": [{"ref": "sister", "relation": [{"kind": "Sibling", "quote": sister},
                                                             {"kind": "KeyPerson", "quote": memo, "rank": rank}]}],
                "facts": [{"quote": sister, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "sister"},
                          {"quote": memo, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}]}
    return proposal, original


def _submit(setup, rank=1):  # noqa: F811
    proposal, original = key_person_proposal(rank)
    return call("submit_proposal", {"code": setup["code"], "original": original, "proposal": proposal})


def _lines(driver, setup):  # noqa: F811
    return _q(driver, "MATCH (p:Person)-[r:RELATED_TO]->(:Client {clientId: $c}) RETURN r.kind AS kind, r.status AS status, r.rank AS rank, "
                      "p.status AS person ORDER BY kind, rank", c=setup["client"])


def test_a_new_key_person_goes_from_the_memo_line_to_the_approved_line(driver, setup):  # noqa: F811
    text, out = _submit(setup)
    assert out["ok"], text
    person = out["ids"]["sister"]
    assert _lines(driver, setup) == [{"kind": "KeyPerson", "status": "Pending", "rank": 1, "person": "Pending"},
                                     {"kind": "Sibling", "status": "Pending", "rank": None, "person": "Pending"}]

    text, first = call("review_item", {"code": setup["code"], "target_id": person})
    assert not first["ok"] and sorted(first["first"]) == sorted([out["ids"]["fact-1"], out["ids"]["fact-2"]]), first
    for rec in (out["ids"]["fact-1"], out["ids"]["fact-2"]):
        _approve(driver, setup, "Record", rec)

    with windows(APPROVE) as screen:
        text, done = call("review_item", {"code": setup["code"], "target_id": person})
    assert done["ok"] and done["decision"] == "approved", done
    assert (done["decided"], done["remaining"], done["relations"]) == ("person", 0, 2)
    shown = "\n".join(c[4] for c in screen.calls)
    assert "のキーパーソン・順位 1（確度 確認済み）" in shown and "のきょうだい（確度 伝聞）" in shown
    assert _lines(driver, setup) == [{"kind": "KeyPerson", "status": "Active", "rank": 1, "person": "Active"},
                                     {"kind": "Sibling", "status": "Active", "rank": None, "person": "Active"}]


def test_a_second_person_of_the_same_rank_is_stopped_and_another_rank_goes_in(driver, setup):  # noqa: F811
    text, out = _submit(setup)
    assert out["ok"], text
    before = _lines(driver, setup)
    text, again = _submit(setup)
    assert again["ok"] is False and again["stage"] == "gate", text
    assert "順位 1" in text and "期間の重なる" in text and "何も書いていない" in text
    assert _lines(driver, setup) == before, "止まった案は、何も入れない"
    text, other = _submit(setup, rank=2)
    assert other["ok"], text
    assert len(_lines(driver, setup)) == len(before) + 2


def test_the_rank_of_one_who_has_ended_is_free(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    gone = gw.submit(key_person_request(setup["admin"], setup["client"], rank=1, until=DAY(-1)), driver)
    assert gone["ok"], gone["errors"]
    text, out = _submit(setup)
    assert out["ok"], text


def test_the_rank_of_one_who_goes_on_until_today_is_taken(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    still = gw.submit(key_person_request(setup["admin"], setup["client"], rank=1, until=DAY(0)), driver)
    assert still["ok"], still["errors"]
    text, out = _submit(setup)
    assert out["ok"] is False and "期間の重なる" in text, "終わりの日の当日は、まだ続いている"
