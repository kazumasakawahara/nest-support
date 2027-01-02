"""キーパーソンと交代（二）（2027-01-02 河原さん。台帳 G-179）を、架空の本人で、試験用の DB（127.0.0.1:36687）で確かめる。
NEST_LIVE_DB=1 のときだけ。窓は偽物。どの試験も、書き込みが終わるところまで通す。

- 取り消しの窓の残りの数は、失効した禁忌を数えない：有効な禁忌の記録を取り消して、残りが失効した禁忌だけになるとき、窓に「0 件になる」が出る

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_handover_two_live.py
"""
import datetime as dt
import os

import pytest

from tests.test_expire_live import TODAY, _expire, _fact, _valid_to
from tests.test_mcp_gate_live import _q, driver, setup  # noqa: F401  フィクスチャ
from tests.test_withdraw_live import SEEN, _withdraw

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

ZERO_LINE = "  この後、有効な禁忌は 0 件になる。禁忌は「未確認」と出る。"


def _remaining(driver, setup):  # noqa: F811
    from nest.gate import approve as ga
    (row,) = _q(driver, ga.W_COUNTS, client=setup["client"])
    return row["NgAction"], row["CarePreference"]


def test_the_window_says_zero_when_only_an_expired_fact_remains(driver, setup):  # noqa: F811
    yesterday = TODAY - dt.timedelta(days=1)
    _, old, _, _ = _fact(driver, setup)              # 失効させる禁忌
    rec_now, now, _, _ = _fact(driver, setup)        # 有効な禁忌
    rec_last, last, _, _ = _fact(driver, setup)      # 終わりの日が今日の禁忌（今日までは有効）
    _expire(driver, setup, "NgAction", old, yesterday)
    _expire(driver, setup, "NgAction", last, TODAY)
    assert _valid_to(driver, "NgAction", old) == (str(yesterday), "Active")
    assert _remaining(driver, setup) == (2, 0), "失効した禁忌（有効のまま）は、残りに数えない。今日が終わりの日のものは数える"

    change, done, _ = _withdraw(setup, rec_now)
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert ZERO_LINE not in SEEN[change], "今日が終わりの日の禁忌が、まだ一件ある"
    assert _remaining(driver, setup) == (1, 0)

    change, done, _ = _withdraw(setup, rec_last)
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert ZERO_LINE in SEEN[change], "残りが失効した禁忌だけになるので、0 件になると出る"
    assert _remaining(driver, setup) == (0, 0)
    assert _q(driver, "MATCH (n:NgAction) WHERE n.ngActionId IN $ids RETURN n.status AS s, count(*) AS n ORDER BY s",
              ids=[old, now, last]) == [{"s": "Active", "n": 1}, {"s": "Inactive", "n": 2}]


# ---- 続柄を外す書き込みは、一本だけ ----

import uuid  # noqa: E402

from tests.test_handover_one_fixes_live import DAY, H, key_person_request  # noqa: E402


def second_line_request(admin, client_id, person_id, rank, **dates):
    """既にいる人に、別の記録を根拠にした、もう一本のキーパーソンの線を足す（試験の準備。ゲートに直接）"""
    word = uuid.uuid4().hex[:8]
    client, text = {"label": "Client", "id": client_id}, "架空の話 %s：母によると、この人は次のキーパーソンでもある" % word
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
            "nodes": [H("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"})],
            "relationships": [{"type": "ABOUT", "from": "rec", "to": client},
                              {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}},
                              {"type": "RELATED_TO", "from": {"label": "Person", "id": person_id}, "to": client, "properties": dict(
                                  {"kind": "KeyPerson", "certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active",
                                   "rank": rank}, **dates)}]}


def _lines(driver, setup, person):  # noqa: F811
    return _q(driver, "MATCH (:Person {personId: $p})-[r:RELATED_TO {kind: 'KeyPerson'}]->(:Client {clientId: $c}) "
                      "RETURN r.rank AS rank, r.status AS status ORDER BY rank", p=person, c=setup["client"])


def test_withdrawing_one_record_takes_only_the_line_that_stands_on_it(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    first = gw.submit(key_person_request(setup["admin"], setup["client"], rank=1, until=DAY(-1)), driver)
    assert first["ok"], first["errors"]
    person = first["ids"]["p"]
    second = gw.submit(second_line_request(setup["admin"], setup["client"], person, 2), driver)
    assert second["ok"], second["errors"]
    assert _lines(driver, setup, person) == [{"rank": 1, "status": "Active"}, {"rank": 2, "status": "Active"}]

    change, done, _ = _withdraw(setup, first["ids"]["rec"])
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert done["relations"] == [{"label": "Person", "id": person}]
    assert _lines(driver, setup, person) == [{"rank": 1, "status": "Inactive"}, {"rank": 2, "status": "Active"}], \
        "順位 2 の線（別の記録が根拠）には触らない"
    assert "0 件になる" not in SEEN[change], "終わった順位 1 の線を外しても、今のキーパーソン（順位 2）は減らない"


# ---- 一度終わって戻った話が、一つの記録に書かれている（2027-01-02 河原さん。台帳 G-180） ----

def returned_request(admin, client_id):
    """順位 1 で一度終わった線と、戻った線（今も続く）を、同じ人・同じ記録に結ぶ"""
    word = uuid.uuid4().hex[:8]
    client, text = {"label": "Client", "id": client_id}, "架空の話 %s：母によると、この人は一度キーパーソンをやめ、また戻った" % word
    line = {"kind": "KeyPerson", "certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active", "rank": 1}
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
            "nodes": [H("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}),
                      H("p", "Person", {})],
            "relationships": [{"type": "ABOUT", "from": "rec", "to": client},
                              {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}},
                              {"type": "RELATED_TO", "from": "p", "to": client, "properties": dict(line, since=DAY(-300), until=DAY(-100))},
                              {"type": "RELATED_TO", "from": "p", "to": client, "properties": dict(line, since=DAY(-30))}]}


def test_one_who_ended_and_came_back_on_one_record_is_withdrawn_whole(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    done = gw.submit(returned_request(setup["admin"], setup["client"]), driver)
    assert done["ok"], done["errors"]
    person, rec = done["ids"]["p"], done["ids"]["rec"]
    assert _lines(driver, setup, person) == [{"rank": 1, "status": "Active"}, {"rank": 1, "status": "Active"}]

    change, out, _ = _withdraw(setup, rec)
    assert out["ok"] and out["decision"] == "withdrawn", out
    assert _lines(driver, setup, person) == [{"rank": 1, "status": "Inactive"}, {"rank": 1, "status": "Inactive"}]
    assert _q(driver, "MATCH (r:Record {recordId: $id}) RETURN r.status AS s", id=rec) == [{"s": "Inactive"}]
    audits = _q(driver, "MATCH (a:AuditLog {action: 'Inactivate', targetLabel: 'RELATED_TO', targetId: $p}) RETURN count(a) AS n", p=person)
    assert audits == [{"n": 2}], "監査の記録は、外した線の数だけ"
    assert "この後、有効なキーパーソンは 0 件になる" in SEEN[change] or "今のキーパーソンは 0 件になる" in SEEN[change], \
        "今の線（戻った線）が外れて、今のキーパーソンは 0 件"


# ---- 開始前の人は、今の人の後ろに並ぶ ----

from tests.test_expire_live import _read, _skill_queries  # noqa: E402


def test_the_one_of_today_comes_before_the_one_who_has_not_started(driver, setup):  # noqa: F811
    """先の日付の交代と同じ形：次の人（開始前。先に登録）と、前の人（終了予定あり）が、どちらも有効で順位 1"""
    from nest.gate import write as gw
    nxt = gw.submit(key_person_request(setup["admin"], setup["client"], rank=1, since=DAY(30)), driver)
    cur = gw.submit(key_person_request(setup["admin"], setup["client"], rank=1, until=DAY(29)), driver)
    assert nxt["ok"] and cur["ok"], (nxt["errors"], cur["errors"])
    want = [(cur["ids"]["p"], "ContinuingUntil"), (nxt["ids"]["p"], "NotStarted")]
    (q,) = [q for q in _skill_queries("emergency-protocol") if "RELATED_TO" in q and "HAS_INVOLVEMENT" in q]
    (row,) = _read(driver, q, code=setup["code"])
    assert [(p["personId"], p["state"]) for p in row["people"]] == want
    (q,) = [q for q in _skill_queries("visit-prep") if "RELATED_TO" in q and "HAS_CERTIFICATE" in q]
    (row,) = _read(driver, q, code=setup["code"], days=90)
    assert [(p["personId"], p["state"]) for p in row["people"]] == want
    (q,) = [q for q in _skill_queries("neo4j-support-db") if "ORDER BY CASE rt.kind" in q]
    assert [(r["personId"], r["state"]) for r in _read(driver, q, code=setup["code"])] == want
    (q,) = [q for q in _skill_queries("data-quality-agent") if "gdConfirmed" in q]
    (row,) = [r for r in _read(driver, q) if r["code"] == setup["code"]]
    assert (row["keyPersons"], row["kpLater"], row["kpEnded"]) == (1, 1, 0)
