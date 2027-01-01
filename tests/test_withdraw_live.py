"""取り消し（正典 v0.17）を、起動した個人の側（試験用の DB。36687）で通す。NEST_LIVE_DB=1 のときだけ。
架空のデータだけ。2027-01-01 河原さん。台帳 G-170。計画 `docs/proposals/2027-01-01-withdraw-plan.md`。

道具は MCPServer を通して呼び、返った文を見る。窓は偽物（本物の窓は出さない）。確かめは件数で行い、書き込みが終わるところまで見る。

- 取り消しの案を道具から出す → 変更の案（ChangeProposal。Withdraw）が未確定で一件入る。対象は変わらない
- 窓で「承認する」→ まだ何も変わらない → 理由の窓で理由を打つ → 対象が無効（Inactive）になる。理由は、取り消しの案の Approve の
  記録一件にだけ残り、返事にも照会口にも出ない。外したもの一つずつに Inactivate の記録
- 理由の窓で「やめる」→ 何も変わらない。初めからやり直せば取り消せる
- 記録を取り消す → その記録だけを根拠にする禁忌、その記録だけを確かめた確認の記録（Review）も一緒に外れる。ほかに有効な根拠がある
  禁忌は残る。同じ書面から入ったほかの記録は残り、ID が返る
- 確認の記録が取り消されると、取り消した禁忌が 0 件の領域でも「未確認」（スキルの照会の confirmed が偽）
- 境目：取り消しより後の確認だけが「確認済み」。同じ時刻・前の確認は数えない
- 承認済みの失効の案を取り消す → 終わりの日が空に戻る。緊急時の並び：有効（戻ったものを含む）→ 失効。取り消したものは出ない
- 取り消した記録の引用は、照会口の read_quote で返らない。取り消した後、同じ引用の記録を出し直せる
- 廃棄で、取り消しの案も消える
"""
import asyncio
import datetime as dt
import json
import os
import re
import uuid

import pytest

from tests.test_expire_live import TODAY, _approve, _expire, _fact, _read, _skill_queries
from tests.test_gate_write_live import _count
from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_review_window_live import APPROVE, CANCEL, NEXT, _audits, _put, _rec, _status, call, typed, windows

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

WHY = "別の人の書面だった（架空の理由 %s）" % uuid.uuid4().hex[:6]
KEYS = {"NgAction": "ngActionId", "CarePreference": "carePreferenceId", "Record": "recordId", "ChangeProposal": "changeProposalId",
        "Review": "reviewId"}


def _submit(setup, target_id):  # noqa: F811
    return call("submit_proposal", {"code": setup["code"], "original": "",
                                    "proposal": {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": target_id}]}})


def _open(setup, change):  # noqa: F811
    """承認の窓を最後の枚まで見て「承認する」。返り値 (返った文, 返事)"""
    with windows(CANCEL):
        _, probe = call("review_item", {"code": setup["code"], "target_id": change})
    total = probe.get("pages") or 1
    with windows(*([NEXT] * (total - 1) + [APPROVE])):
        return call("review_item", {"code": setup["code"], "target_id": change})


def _withdraw(setup, target_id, reason=WHY):  # noqa: F811
    """取り消しの案を出し、窓で承認し、理由の窓に理由を打つ。返り値 (変更の案の ID, 最後の返事, 返った文の全部)"""
    text, out = _submit(setup, target_id)
    assert out["ok"], out
    change = out["ids"]["change-1"]
    text2, first = _open(setup, change)
    assert first["ok"] and first["decision"] == "withdraw" and first["withdrawToken"], first
    with windows(typed(reason)):
        text3, done = call("withdraw_reason", {"code": setup["code"], "withdraw_token": first["withdrawToken"]})
    return change, done, text + text2 + text3


def _moment(text):
    """DB の時刻の文字（秒より下が 9 桁のこともある）を、マイクロ秒までの時刻にする（切り捨て）"""
    head, frac, zone = re.match(r"(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)", text.replace("Z", "+00:00")).groups()
    return dt.datetime.fromisoformat(head + (frac or "")[:7] + zone)


def _state(driver, label, target_id):  # noqa: F811
    return _status(driver, label, KEYS[label], target_id)


def _review(driver, setup, domain, record_id, reviewed_at):  # noqa: F811
    from nest.gate import write as gw
    out = gw.record_review(driver, setup["admin"], setup["client"], domain, reviewed_at, "Family", [record_id],
                           "req-" + uuid.uuid4().hex)
    assert out["ok"], out["errors"]
    return out["ids"]["review"]


def _confirm_row(driver, setup, skill, domain):  # noqa: F811
    (q,) = [q for q in _skill_queries(skill) if "AS confirmed" in q]
    (row,) = [r for r in _read(driver, q, code=setup["code"]) if r["domain"] == domain]
    return row


def _emergency(driver, setup):  # noqa: F811
    (q,) = [q for q in _skill_queries("emergency-protocol") if "$situation" in q]
    (row,) = _read(driver, q, code=setup["code"], situation="")
    return row


# ---- 出す → 窓 → 理由 → 取り消す ----

def test_a_withdrawal_goes_in_as_pending_and_nothing_changes_until_the_reason_is_typed(driver, setup):  # noqa: F811
    rec, ng, _, word = _fact(driver, setup)
    before = _pending(driver)
    text, out = _submit(setup, ng)
    assert out["ok"] and out["counts"] == {"ChangeProposal": 1}, out
    change = out["ids"]["change-1"]
    assert text.count(word) == 0 and "卵" not in text, "返事に中身が無い"
    rows = _q(driver, """MATCH (ch:ChangeProposal {changeProposalId: $id})
                         RETURN ch.status AS st, ch.kind AS kind, ch.targetLabel AS label, ch.payload AS payload,
                                COUNT { (ch)-[:ABOUT]->(:Client {clientId: $c}) } AS about,
                                COUNT { (ch)-[:TARGETS]->(:NgAction {ngActionId: $t}) } AS targets,
                                COUNT { (ch)-[:EVIDENCED_BY]->(:Record) } AS evidence""", id=change, c=setup["client"], t=ng)
    assert rows == [{"st": "Pending", "kind": "Withdraw", "label": "NgAction", "payload": "{}", "about": 1, "targets": 1, "evidence": 0}]
    assert (_pending(driver), _state(driver, "NgAction", ng)) == (before + 1, "Active"), "入っただけでは、対象は変わらない"
    text2, first = _open(setup, change)
    assert first["decision"] == "withdraw" and text2.count(word) == 0
    assert (_state(driver, "NgAction", ng), _state(driver, "ChangeProposal", change)) == ("Active", "Pending"), "承認の窓だけでは変わらない"
    with windows(typed(WHY)) as screen:
        text3, done = call("withdraw_reason", {"code": setup["code"], "withdraw_token": first["withdrawToken"]})
    assert done["ok"] and done["decision"] == "withdrawn" and len(screen.calls) == 1, done
    assert done["withdrawn"] == [{"label": "NgAction", "id": ng}]
    assert WHY not in text3 and text3.count(word) == 0, "理由も中身も、返事に無い"
    assert (_state(driver, "NgAction", ng), _state(driver, "ChangeProposal", change), _state(driver, "Record", rec)) == \
        ("Inactive", "Active", "Active"), "禁忌だけを外す。根拠の記録は残る"
    assert (_audits(driver, "Approve", change), _audits(driver, "Inactivate", ng), _pending(driver)) == (1, 1, before)
    reasons = _q(driver, "MATCH (a:AuditLog) WHERE a.targetId IN $ids RETURN a.action AS action, a.reason AS reason ORDER BY action",
                 ids=[change, ng])
    assert [(r["action"], r["reason"]) for r in reasons if r["reason"] is not None] == [("Approve", WHY)], \
        "理由は、取り消しの案の Approve の記録一件にだけ"


def test_the_reason_cannot_be_read_through_the_read_tool(driver, setup):  # noqa: F811
    from nest import mcp_guard
    _, ng, _, _ = _fact(driver, setup)
    change, done, _ = _withdraw(setup, ng)
    assert done["ok"], done
    with pytest.raises(Exception):
        mcp_guard.run_read(driver, "MATCH (a:AuditLog {targetId: $id}) RETURN a.reason AS reason", {"id": change}, personal=True)
    rows = mcp_guard.run_read(driver, "MATCH (a:AuditLog {targetId: $id}) RETURN a", {"id": change}, personal=True)
    assert rows and WHY not in json.dumps(rows, ensure_ascii=False, default=str), "記録を丸ごと返しても、理由は外れる"


def test_stopping_at_the_reason_window_changes_nothing_and_it_can_be_done_again(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    _, out = _submit(setup, ng)
    change = out["ids"]["change-1"]
    _, first = _open(setup, change)
    with windows(CANCEL):
        _, stopped = call("withdraw_reason", {"code": setup["code"], "withdraw_token": first["withdrawToken"]})
    assert not stopped["ok"] and (_state(driver, "NgAction", ng), _state(driver, "ChangeProposal", change)) == ("Active", "Pending")
    assert _audits(driver, "Approve", change) == 0 and _audits(driver, "Inactivate", ng) == 0
    with windows(typed(WHY)) as screen:
        _, again = call("withdraw_reason", {"code": setup["code"], "withdraw_token": first["withdrawToken"]})
    assert not again["ok"] and len(screen.calls) == 0, "印は一度だけ。使った印では、窓も出ない"
    _, second = _open(setup, change)
    with windows(typed("短")):
        _, short = call("withdraw_reason", {"code": setup["code"], "withdraw_token": second["withdrawToken"]})
    assert not short["ok"] and short["reason"] == "short" and _state(driver, "NgAction", ng) == "Active"
    with windows(typed(WHY)):
        _, done = call("withdraw_reason", {"code": setup["code"], "withdraw_token": short["withdrawToken"]})
    assert done["ok"] and (_state(driver, "NgAction", ng), _audits(driver, "Approve", change)) == ("Inactive", 1)


# ---- 記録を取り消す：一緒に外れるもの・残るもの ----

def test_withdrawing_a_record_takes_its_only_facts_and_reviews_and_tells_the_siblings(driver, setup):  # noqa: F811
    word = uuid.uuid4().hex[:8]
    doc = uuid.uuid4().hex + uuid.uuid4().hex  # 架空の書面の指紋（16 進 64 字）
    quotes = ["架空 %s：母によると、卵で息が苦しくなる" % word, "架空 %s：母によると、大きな音が苦手" % word,
              "架空 %s：母に聞くと、ほかに禁忌は無い" % word]
    ids = _put(driver, setup,
               [("r1", "Record", _rec(quotes[0], documentHash=doc)), ("r2", "Record", _rec(quotes[1], documentHash=doc)),
                ("r3", "Record", _rec(quotes[2], documentHash=doc)),
                ("only", "NgAction", {"action": "卵を食べさせる（架空 %s）" % word, "riskLevel": "LifeThreatening"}),
                ("both", "NgAction", {"action": "大きな音を立てる（架空 %s）" % word, "riskLevel": "Panic"})],
               [{"type": "ABOUT", "from": r, "to": "client"} for r in ("r1", "r2", "r3")]
               + [{"type": "AUTHORED_BY", "from": r, "to": "staff"} for r in ("r1", "r2", "r3")]
               + [{"type": "MUST_AVOID", "from": "client", "to": "only"}, {"type": "MUST_AVOID", "from": "client", "to": "both"},
                  {"type": "EVIDENCED_BY", "from": "only", "to": "r1"}, {"type": "EVIDENCED_BY", "from": "both", "to": "r1"},
                  {"type": "EVIDENCED_BY", "from": "both", "to": "r2"}])
    for ref in ("r1", "r2"):
        _approve(driver, setup, "Record", ids[ref])
    for ref in ("only", "both"):
        _approve(driver, setup, "NgAction", ids[ref])
    review = _review(driver, setup, "CarePreference", ids["r1"], "2026-12-01T10:00:00+09:00")
    assert _confirm_row(driver, setup, "emergency-protocol", "CarePreference")["confirmed"] is True
    change, done, text = _withdraw(setup, ids["r1"])
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert {(w["label"], w["id"]) for w in done["withdrawn"]} == {("Record", ids["r1"]), ("NgAction", ids["only"]), ("Review", review)}
    assert done["withdrawn"][0] == {"label": "Record", "id": ids["r1"]}, "対象が先頭"
    assert done["kept"]["siblings"] == {"active": [ids["r2"]], "pending": [ids["r3"]]}, "同じ書面から入った、ほかの記録"
    assert text.count(word) == 0 and WHY not in text
    assert [_state(driver, label, i) for label, i in (("Record", ids["r1"]), ("NgAction", ids["only"]), ("Review", review),
                                                       ("NgAction", ids["both"]), ("Record", ids["r2"]), ("Record", ids["r3"]))] == \
        ["Inactive", "Inactive", "Inactive", "Active", "Active", "Pending"]
    assert [_audits(driver, "Inactivate", i) for i in (ids["r1"], ids["only"], review, ids["both"])] == [1, 1, 1, 0]
    # スキル：取り消した禁忌は出ない。残った禁忌の根拠に、取り消した記録は入らない
    row = _emergency(driver, setup)
    assert [n["riskLevel"] for n in row["ngActions"]] == ["Panic"] and len(row["ngActions"][0]["evidence"]) == 1
    # 確認の記録が取り消された領域は、取り消した推奨ケアが 0 件でも「未確認」
    for skill in ("emergency-protocol", "neo4j-support-db", "visit-prep"):
        cp = _confirm_row(driver, setup, skill, "CarePreference")
        assert (cp["confirmed"], cp["withdrawn"], cp["lastReviewedAt"]) == (False, 0, None), skill
    ng_row = _confirm_row(driver, setup, "neo4j-support-db", "NgAction")
    assert (ng_row["withdrawn"], ng_row["confirmed"]) == (1, False)
    # data-quality-agent：同じ書面の記録が残っている本人、最近取り消した禁忌
    (q,) = [q for q in _skill_queries("data-quality-agent") if "documentHash" in q]
    (mine,) = [r for r in _read(driver, q) if r["code"] == setup["code"]]
    assert (mine["withdrawnRecords"], mine["leftRecords"], mine["leftPending"]) == (1, 2, 1)
    (q,) = [q for q in _skill_queries("data-quality-agent") if "$days" in q and "Inactivate" in q]
    assert [(r["riskLevel"], r["withdrawn"]) for r in _read(driver, q, days=7) if r["code"] == setup["code"]] == [("LifeThreatening", 1)]
    # 取り消した記録の引用は、照会口で返らない
    from mcp import Client

    from nest import mcp_personal

    async def quote(record_id):
        async with Client(mcp_personal.server) as client:
            result = await client.call_tool("read_quote", {"record_id": record_id})
            return "\n".join(c.text for c in result.content if getattr(c, "text", None))
    hidden, shown = asyncio.run(quote(ids["r1"])), asyncio.run(quote(ids["r2"]))
    assert word not in hidden and json.loads(hidden)["status"] == "Inactive" and json.loads(hidden)["withheld"] is True
    assert word in shown and json.loads(shown)["status"] == "Active"


# ---- 境目：取り消しより後の確認だけが「確認済み」 ----

@pytest.mark.parametrize("shift, confirmed", [(dt.timedelta(seconds=-1), False), (dt.timedelta(0), False),
                                               (dt.timedelta(microseconds=1), True), (dt.timedelta(seconds=1), True)])
def test_only_a_review_later_than_the_withdrawal_confirms_zero(driver, setup, shift, confirmed):  # noqa: F811
    rec, ng, _, _ = _fact(driver, setup)
    _review(driver, setup, "NgAction", rec, "2026-12-01T10:00:00+09:00")  # 取り消しの前の確認
    assert _confirm_row(driver, setup, "emergency-protocol", "NgAction")["confirmed"] is True
    _, done, _ = _withdraw(setup, ng)
    assert done["ok"], done
    for skill in ("emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard"):
        row = _confirm_row(driver, setup, skill, "NgAction")
        assert (row["confirmed"], row["withdrawn"]) == (False, 1), "前の確認で「確認済み（0 件）」と言わない（%s）" % skill
    (at,) = [r["at"] for r in _q(driver, "MATCH (a:AuditLog {action: 'Inactivate', targetId: $id}) RETURN toString(a.at) AS at", id=ng)]
    when = _moment(at) + shift
    _review(driver, setup, "NgAction", rec, when.isoformat())
    for skill in ("emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard"):
        row = _confirm_row(driver, setup, skill, "NgAction")
        assert (row["confirmed"], row["withdrawn"]) == (confirmed, 1), "同じ時刻・前の確認は数えない（%s）" % skill
    (q,) = [q for q in _skill_queries("data-quality-agent") if "ngConfirmed" in q]
    mine = [r for r in _read(driver, q) if r["code"] == setup["code"]]
    assert [(r["ng"], r["ngWithdrawn"], r["ngConfirmed"]) for r in mine] == [(0, 1, confirmed)], \
        "キーパーソンも後見も無い架空の本人なので、どちらでも一行返る"


# ---- 承認済みの失効の案を取り消す・緊急時の並び ----

def test_the_emergency_order_with_valid_expired_restored_and_withdrawn(driver, setup):  # noqa: F811
    yesterday = TODAY - dt.timedelta(days=1)
    _, valid, _, w_valid = _fact(driver, setup)
    _, expired, _, w_expired = _fact(driver, setup)
    _, restored, _, w_restored = _fact(driver, setup)
    _, gone, _, w_gone = _fact(driver, setup)
    _expire(driver, setup, "NgAction", expired, yesterday)
    wrong = _expire(driver, setup, "NgAction", restored, yesterday)  # 誤って承認した失効
    row = _emergency(driver, setup)
    assert [n["expired"] for n in row["ngActions"]] == [False, False, True, True]
    _, done, _ = _withdraw(setup, wrong)
    assert done["ok"] and done["withdrawn"] == [{"label": "ChangeProposal", "id": wrong}], done
    assert done["restored"] == [{"label": "NgAction", "id": restored}]
    assert _q(driver, "MATCH (n:NgAction {ngActionId: $id}) RETURN toString(n.validTo) AS v, n.status AS s", id=restored) == \
        [{"v": None, "s": "Active"}], "終わりの日が空に戻る。状態は有効のまま"
    _, done, _ = _withdraw(setup, gone)
    assert done["ok"], done
    row = _emergency(driver, setup)
    shown = [(n["expired"], [w for w in (w_valid, w_expired, w_restored, w_gone) if w in n["action"]]) for n in row["ngActions"]]
    assert [e for e, _ in shown] == [False, False, True], "有効（戻ったものを含む）が先、失効が後。取り消したものは出ない"
    assert {w[0] for e, w in shown if not e} == {w_valid, w_restored} and [w for e, w in shown if e] == [[w_expired]]
    assert w_gone not in json.dumps(row, ensure_ascii=False, default=str)
    ng_row = _confirm_row(driver, setup, "emergency-protocol", "NgAction")
    assert (ng_row["withdrawn"], ng_row["confirmed"]) == (1, False)
    # 対象が取り消された後の、承認済みの失効の案は取り消せない（状態は変えずに残る）
    other = _expire(driver, setup, "NgAction", valid, yesterday)
    _, done, _ = _withdraw(setup, valid)
    assert done["ok"], done
    text, out = _submit(setup, other)
    assert not out["ok"] and _state(driver, "ChangeProposal", other) == "Active", "対象が有効でない失効の案の取り消しは、止まる"


# ---- 出し直し・廃棄 ----

def test_the_same_quote_can_be_submitted_again_after_the_withdrawal_and_the_purge_removes_the_proposals(driver, setup, tmp_path):  # noqa: F811
    from nest.gate import purge
    from nest.gate import write as gw
    rec, ng, quote, _ = _fact(driver, setup)
    change, done, _ = _withdraw(setup, rec)
    assert done["ok"] and {w["label"] for w in done["withdrawn"]} == {"Record", "NgAction"}, done
    again = _put(driver, setup, [("r", "Record", _rec(quote))],
                 [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"}])
    assert again["r"] != rec and _state(driver, "Record", again["r"]) == "Pending", "取り消した記録と同じ引用を、出し直せる"
    _, out = _submit(setup, again["r"])
    assert not out["ok"], "未確定の記録は、取り消しではなく差し戻しで扱う"
    mine = "MATCH (ch:ChangeProposal) WHERE ch.changeProposalId IN $ids RETURN count(ch) AS n"
    assert _count(driver, mine, ids=[change]) == 1
    kept = gw.record_retention(driver, setup["admin"], setup["client"], str(TODAY), "Delete", "架空：保存の期間を過ぎた",
                               "req-" + uuid.uuid4().hex)
    assert kept["ok"], kept["errors"]
    out = purge.purge(driver, setup["admin"], setup["code"], write=True, confirm=setup["code"], voice_root=tmp_path)
    assert out["ok"] and out["written"], out["errors"]
    assert _count(driver, mine, ids=[change]) == 0
    assert _count(driver, "MATCH (n) WHERE n.ngActionId = $ng OR n.recordId = $rec RETURN count(n) AS n", ng=ng, rec=rec) == 0
