"""交代の取り消し（決定 7。2027-01-02 河原さん 11:35。台帳 G-184）。DB を使わない（読んだものから決める所と、書く文を試す）。

- 交代の案の取り消しと、その根拠の記録の取り消しの両方で、前の人の終わりの日を空に戻し、次の人のキーパーソンの線を外す
- 次の人（人そのもの）と、姉などの続柄は残す
- 同じ順位で、後に別の交代・終わりが承認されているときは止める。理由の文に後の案の ID（新しいものから順）
- 前の人の線が既に外れているときは、戻さない。「前の人は戻らない。キーパーソンがいなくなる」
- 窓の行：「承認すると、今日の緊急時には」を、交代の窓と同じ言い方で
"""
import datetime as dt
import json

import pytest

from nest.gate import approve as ap
from nest.gate import write as gw
from tests.test_handover_approve import CHP as HND, CLIENT, MOTHER, NEXT, PREV, SISTER, line
from tests.test_review_window import world  # noqa: F401
from tests.test_review_window_text import real  # noqa: F401
from tests.test_withdraw_gate import CHP as WDR, REC, TARGET_ID, _rec, _world

TODAY = dt.date.fromisoformat(_world()["today"]) if isinstance(_world()["today"], str) else _world()["today"]
LATER, LATEST, EARLIER = "CHP-" + "6" * 26, "CHP-" + "8" * 26, "CHP-" + "2" * 26
DAY = (TODAY - dt.timedelta(days=3)).isoformat()          # 交代の始まりの日（過ぎた日）
LAST = (TODAY - dt.timedelta(days=4)).isoformat()         # 前の人の終わりの日


def payload(until=LAST, rank=1, successor=NEXT):
    p = {"kind": "KeyPerson", "rank": rank, "until": until}
    if successor:
        p["successorPersonId"] = successor
    return json.dumps(p, separators=(",", ":"))


def handed(hid=HND, until=LAST, successor=NEXT, prev_lines=None, next_lines=None):
    """承認済みの交代の案と、前の人・次の人の今の続柄"""
    since = (dt.date.fromisoformat(until) + dt.timedelta(days=1)).isoformat()
    return {"id": hid, "payload": payload(until, successor=successor), "prev": PREV, "next": successor, "prevNode": MOTHER,
            "nextNode": SISTER if successor else None,
            "prevLines": [line(until=until), line("Parent")] if prev_lines is None else prev_lines,
            "nextLines": ([line("Sibling"), line(since=since)] if next_lines is None else next_lines) if successor else []}


def by_proposal(others=(), counts=1, **kw):
    """交代の案そのものを取り消す案"""
    h = handed(**kw)
    w = _world("ChangeProposal", handovers={h["id"]: h}, handoverOthers=[{"id": h["id"], "payload": h["payload"]}] + list(others))
    w["change"]["targetId"] = h["id"]
    w["target"] = {"label": "ChangeProposal", "id": h["id"], "status": "Active", "mine": True, "node": {}, "kind": "Handover",
                   "day": None, "subject": None}
    w["counts"] = dict(w["counts"], KeyPerson=counts)
    return w


def by_record(others=(), counts=1, **kw):
    """交代の案の根拠の記録（補足メモの記録）を取り消す案"""
    h = handed(**kw)
    item = {"label": "ChangeProposal", "id": h["id"], "status": "Active", "kind": "Handover", "day": None, "node": {}, "subject": None,
            "evidence": [_rec()]}
    relations = [{"personId": NEXT, "kind": "KeyPerson", "status": "Active", "rank": 1, "since": l["since"], "until": l["until"],
                  "evidence": [{"id": REC, "status": "Active"}]} for l in h["nextLines"] if l["kind"] == "KeyPerson"]
    w = _world(dependents=[item], relations=relations, handovers={h["id"]: h},
               handoverOthers=[{"id": h["id"], "payload": h["payload"]}] + list(others))
    w["counts"] = dict(w["counts"], KeyPerson=counts)
    return w


def test_withdrawing_the_proposal_puts_the_previous_person_back_and_takes_the_next_line_out():
    plan = ap.withdraw_plan(by_proposal())
    assert plan["errors"] == [] and plan["items"] == [{"label": "ChangeProposal", "id": HND}]
    assert plan["handovers"] == [{"id": HND, "prev": PREV, "next": NEXT, "kind": "KeyPerson", "rank": 1, "until": LAST, "since": DAY,
                                  "restore": True, "removeNext": True}]
    assert plan["emptied"] == [], "前の人が戻るので、0 件にならない"


def test_withdrawing_the_record_does_the_same_and_the_line_goes_out_with_the_record():
    plan = ap.withdraw_plan(by_record())
    assert plan["errors"] == [] and {"label": "ChangeProposal", "id": HND} in plan["items"]
    assert plan["lines"] == [{"personId": NEXT, "kind": "KeyPerson", "rank": 1, "record": REC, "since": DAY, "until": None}]
    (h,) = plan["handovers"]
    assert (h["restore"], h["removeNext"]) == (True, False), "次の人の線は、記録と一緒に外れる（二度は外さない）"
    assert plan["emptied"] == []


def test_the_person_and_the_other_lines_of_the_next_person_stay():
    for w in (by_proposal(), by_record()):
        plan = ap.withdraw_plan(w)
        assert all(i["label"] != "Person" for i in plan["items"])
        assert all(l["kind"] == "KeyPerson" for l in plan["lines"])


@pytest.mark.parametrize("world", [by_proposal, by_record])
def test_a_later_handover_of_the_same_rank_stops_it_and_names_the_later_ones_newest_first(world):
    next_day = (TODAY - dt.timedelta(days=1)).isoformat()
    others = [{"id": LATER, "payload": payload(until=(TODAY - dt.timedelta(days=2)).isoformat())},
              {"id": LATEST, "payload": payload(until=next_day, successor=None)}]
    plan = ap.withdraw_plan(world(others=others))
    (error,) = plan["errors"]
    assert "%s・%s" % (LATEST, LATER) in error and "新しいものから順に" in error and "何も変えていない" in error
    assert plan["stops"] == [{"kind": "laterHandover", "ids": [LATEST, LATER]}]
    assert plan["items"] == [] and plan["lines"] == [] and plan.get("handovers") == []
    for word in ("冬子", "春香", "架空", "母", "姉"):
        assert word not in error


def test_an_earlier_handover_and_one_of_another_rank_do_not_stop_it():
    others = [{"id": EARLIER, "payload": payload(until=(TODAY - dt.timedelta(days=40)).isoformat())},
              {"id": LATER, "payload": payload(until=TODAY.isoformat(), rank=2)}]
    assert ap.withdraw_plan(by_proposal(others=others))["errors"] == []


@pytest.mark.parametrize("prev_lines", [[line(status="Inactive", until=LAST), line("Parent")], [line("Parent")]])
def test_a_previous_line_already_taken_out_is_not_put_back(prev_lines):
    plan = ap.withdraw_plan(by_proposal(prev_lines=prev_lines))
    assert plan["errors"] == []
    assert plan["handovers"][0]["restore"] is False and plan["handovers"][0]["removeNext"] is True
    assert plan["emptied"] == ["KeyPerson"], "前の人は戻らない。キーパーソンがいなくなる"


def test_an_end_alone_is_withdrawn_by_opening_the_line_again():
    plan = ap.withdraw_plan(by_proposal(successor=None, counts=0))
    (h,) = plan["handovers"]
    assert plan["errors"] == [] and (h["next"], h["since"], h["restore"], h["removeNext"]) == (None, None, True, False)
    assert plan["emptied"] == []


def test_a_handover_that_starts_later_is_withdrawn_without_emptying_today():
    last = (TODAY + dt.timedelta(days=5)).isoformat()
    plan = ap.withdraw_plan(by_proposal(until=last))
    assert plan["errors"] == [] and plan["emptied"] == [], "今日は前の人が出ていて、取り消しても前の人が出る"


def test_the_mark_changes_with_what_happens_to_the_previous_person():
    a = ap.withdraw_mark(ap.withdraw_plan(by_proposal()))
    b = ap.withdraw_mark(ap.withdraw_plan(by_proposal(prev_lines=[line("Parent")])))
    assert a != b
    plain = ap.withdraw_plan(_world("NgAction"))
    assert "handovers" not in json.dumps({k: plain.get(k) for k in ("errors", "items", "relations", "validTo", "unchanged", "kept")})


# ---- 書く ----

class Tx:
    def __init__(self, done=1):
        self.done, self.ran = done, []

    def run(self, query, **p):
        self.ran.append((query, p))
        return [{"n": self.done}] if " SET " in query or "\nSET " in query else []


def _apply(plan, done=1):
    import itertools
    n = itertools.count(1)
    tx = Tx(done)
    ap._apply_withdraw(tx, "STF-" + "1" * 26, plan, CLIENT, "req-1", dt.datetime(2027, 1, 2), lambda prefix: "%s-%026d" % (prefix, next(n)))
    return tx


def test_applying_opens_the_previous_line_again_and_takes_the_next_line_out():
    tx = _apply(ap.withdraw_plan(by_proposal()))
    sets = [(q, p) for q, p in tx.ran if q in (ap.SET_HANDOVER_NEXT_OFF, ap.SET_HANDOVER_PREV_BACK)]
    assert sets == [(ap.SET_HANDOVER_NEXT_OFF, {"person": NEXT, "client": CLIENT, "kind": "KeyPerson", "rank": 1, "since": DAY}),
                    (ap.SET_HANDOVER_PREV_BACK, {"person": PREV, "client": CLIENT, "kind": "KeyPerson", "rank": 1, "until": LAST})]
    audits = [p["props"] for q, p in tx.ran if "props" in p]
    assert [(a["action"], a["targetLabel"], a["targetId"]) for a in audits] == [
        ("Inactivate", "ChangeProposal", HND), ("Inactivate", "RELATED_TO", NEXT)]
    assert "status" not in ap.SET_HANDOVER_PREV_BACK.split("SET")[1], "前の人の続柄の状態は変えない（終わりの日だけ空に戻す）"
    assert "Person" not in [a["targetLabel"] for a in audits], "人は外さない"


def test_applying_by_the_record_takes_the_line_out_once():
    tx = _apply(ap.withdraw_plan(by_record()))
    ran = [q for q, _ in tx.ran]
    assert ap.SET_HANDOVER_NEXT_OFF not in ran and ran.count(ap.SET_RELATION_INACTIVE) == 1 and ran.count(ap.SET_HANDOVER_PREV_BACK) == 1


def test_applying_does_not_touch_a_previous_line_that_is_not_put_back():
    tx = _apply(ap.withdraw_plan(by_proposal(prev_lines=[line("Parent")])))
    assert ap.SET_HANDOVER_PREV_BACK not in [q for q, _ in tx.ran]


def test_applying_stops_when_a_line_changed_meanwhile():
    with pytest.raises(gw.Rejected) as e:
        _apply(ap.withdraw_plan(by_proposal()), done=0)
    assert "何も変えていない" in e.value.errors[0]


# ---- 読む ----

class Read:
    def __init__(self):
        self.ran = []

    def run(self, query, **p):
        self.ran.append((query, p))
        if query == ap.W_CHANGE:
            return [{"kind": "Withdraw", "status": "Pending", "targetLabel": "ChangeProposal", "targetId": HND, "payload": "{}",
                     "client": CLIENT, "code": "C-7K3M9Q"}]
        if query.startswith("MATCH (t:ChangeProposal {changeProposalId: $id})\nOPTIONAL MATCH (t)-[:ABOUT]"):
            return [{"status": "Active", "mine": True, "node": {}, "kind": "Handover", "payload": payload(), "subjectLabel": "Person",
                     "subjectId": None, "subjectStatus": "Active", "subjectValidTo": None, "subject": {}}]
        if query == ap.HANDOVER:
            return [{"id": HND, "kind": "Handover", "status": "Active", "payload": payload(), "targetId": PREV, "prev": PREV,
                     "client": CLIENT, "code": "C-7K3M9Q"}]
        if query == ap.HANDOVER_PERSON:
            return [{"node": MOTHER if p["id"] == PREV else SISTER, "status": "Active"}]
        if query == ap.HANDOVER_LINES:
            return [line(until=LAST)] if p["person"] == PREV else [line(since=DAY)]
        if query == ap.W_HANDOVERS:
            return [{"id": HND, "payload": payload()}, {"id": LATER, "payload": payload(rank=2)}]
        if query == ap.W_COUNTS:
            return [{"KeyPerson": 1}]
        return []


def test_the_world_reads_the_handover_and_the_other_approved_handovers_of_the_client():
    tx = Read()
    world = ap.withdraw_world(tx, WDR)
    assert world["target"]["kind"] == "Handover" and world["target"]["subject"] is None
    assert list(world["handovers"]) == [HND] and world["handovers"][HND]["prevNode"] == MOTHER
    assert [o["id"] for o in world["handoverOthers"]] == [HND, LATER]
    assert [p for q, p in tx.ran if q == ap.W_HANDOVERS] == [{"client": CLIENT}]
    plan = ap.withdraw_plan(world)
    assert plan["errors"] == [] and plan["handovers"][0]["restore"] is True


# ---- 窓と端末の行 ----

def lines_of(world, names=True):
    return ap.handover_back_lines(world, ap.withdraw_plan(world), TODAY, names)


def test_the_lines_say_who_comes_back_who_goes_out_and_what_the_emergency_shows_today():
    text = "\n".join(lines_of(by_proposal()))
    assert "前の人：架空 冬子（かくう ふゆこ）" in text and "終わりの日（%s）を空に戻す" % LAST in text
    assert "次の人：架空 春香（かくう はるか）" in text and "キーパーソン（順位 1）の続柄を外す（人と、ほかの続柄は残る）" in text
    assert "承認すると、今日（%s）の緊急時には：前の人が出る（次の人は外れ、出ない）" % TODAY in text


def test_the_lines_say_that_the_previous_person_does_not_come_back():
    text = "\n".join(lines_of(by_proposal(prev_lines=[line(status="Inactive", until=LAST)])))
    assert "前の人は戻らない。キーパーソンがいなくなる" in text
    assert "承認すると、今日（%s）の緊急時には：この順位のキーパーソンは出ない" % TODAY in text
    assert "空に戻す" not in text


def test_the_lines_of_an_end_alone_have_no_next_person():
    text = "\n".join(lines_of(by_proposal(successor=None, counts=0)))
    assert "次の人" not in text and "承認すると、今日（%s）の緊急時には：前の人が出る" % TODAY in text


def test_the_terminal_lines_have_ids_in_place_of_names():
    text = "\n".join(lines_of(by_proposal(), names=False))
    assert PREV in text and NEXT in text
    for word in ("冬子", "春香", "架空"):
        assert word not in text


def test_the_window_shows_the_handover_when_the_proposal_is_withdrawn():
    from nest.gate import review_window as rw
    raw = {"code": "C-7K3M9Q", "label": "ChangeProposal", "id": WDR, "node": {"kind": "Withdraw"}, "withdraw": by_proposal(), "evidence": []}
    text = rw.compose(raw, {})
    assert text.startswith("取り消しの案（承認済みの交代の案）")
    assert "前の人：架空 冬子（かくう ふゆこ）" in text and "承認すると、今日（%s）の緊急時には：前の人が出る" % TODAY in text
    assert "承認すると：この交代の案は、無かったことになる。" in text and "失効" not in text.replace(rw.WITHDRAW_NOTE, "")
    assert HND not in text and PREV not in text, "窓に ID を出さない"
    assert "取り消しの案（承認済みの交代の案）" in rw.recap(raw) and "冬子" in rw.recap(raw)


def test_the_window_shows_the_handover_among_what_goes_with_the_record():
    from nest.gate import review_window as rw
    raw = {"code": "C-7K3M9Q", "label": "ChangeProposal", "id": WDR, "node": {"kind": "Withdraw"}, "withdraw": by_record(),
           "evidence": [{"recordId": REC, "quote": "キーパーソンの交代：母から姉へ", "status": "Active"}]}
    text = rw.compose(raw, {})
    assert "交代の案（キーパーソン・順位 1）" in text and "終わりの日（%s）を空に戻す" % LAST in text
    assert "承認すると、今日（%s）の緊急時には：前の人が出る（次の人は外れ、出ない）" % TODAY in text


def test_the_window_says_in_its_own_words_that_later_handovers_go_first():
    from nest.gate import review_window as rw
    line_ = rw._stop_line({"kind": "laterHandover", "ids": [LATEST, LATER]})
    assert "後から承認された交代・終わりの案" in line_ and "新しいものから順に" in line_ and "%s・%s" % (LATEST, LATER) in line_


# ---- 返事 ----

def test_the_reply_carries_ids_and_whether_the_previous_person_came_back():
    import inspect
    body = inspect.getsource(ap._run)
    assert '"previousRestored"' in body and "prevNode" not in body
    from nest import mcp_gate
    out = {"code": "C-7K3M9Q", "decision": "withdrawn", "target": {"label": "ChangeProposal", "id": WDR},
           "withdrawn": [{"label": "ChangeProposal", "id": HND}], "relations": [], "restored": [], "expired": [],
           "handovers": [{"id": HND, "previousPersonId": PREV, "successorPersonId": NEXT, "rank": 1, "previousRestored": True}]}
    text = mcp_gate._review_summary(out)
    assert "前の人 %s の終わりの日を空に戻し" % PREV in text and "次の人 %s のキーパーソンの続柄を外した" % NEXT in text
    gone = dict(out, handovers=[dict(out["handovers"][0], previousRestored=False)])
    assert "前の人は戻らない。キーパーソンがいなくなる" in mcp_gate._review_summary(gone)
    for word in ("冬子", "春香", "2027-"):
        assert word not in mcp_gate._review_summary(out)


# ---- ゲート（取り消しの案を入れるとき） ----

class Now:
    def __init__(self, kind, status="Active"):
        self.kind, self.status = kind, status

    def run(self, query, **p):
        if "RETURN t.status AS status, c IS NOT NULL AS mine, t.kind AS kind" in query:
            return [{"status": self.status, "mine": True, "kind": self.kind, "subjectStatus": "Active"}]
        return []


def test_the_gate_takes_a_withdraw_proposal_for_an_approved_handover():
    errors = []
    gw._check_withdraw(Now("Handover"), "取り消しの案 change-1", "ChangeProposal", HND, CLIENT, errors)
    assert errors == []
    gw._check_withdraw(Now("Withdraw"), "取り消しの案 change-1", "ChangeProposal", HND, CLIENT, errors)
    assert len(errors) == 1 and "失効の案でも交代の案でもない" in errors[0]
    errors = []
    gw._check_withdraw(Now("Handover", "Pending"), "取り消しの案 change-1", "ChangeProposal", HND, CLIENT, errors)
    assert "差し戻し" in errors[0]


# ---- 端末（scripts/review_proposals.py）：人の ID で出す ----

def test_the_terminal_shows_and_prints_a_withdrawn_handover_with_ids(capsys, monkeypatch):
    from tests.test_review_show_content import BASE, _script
    from tests.test_withdraw_read import _approve, _driver
    script = _script()
    w = by_proposal()
    monkeypatch.setattr(script.ap, "withdraw_world", lambda tx, change_id, row=None: w)
    node = dict(BASE, changeProposalId=WDR, kind="Withdraw", targetLabel="ChangeProposal", targetId=HND, payload="{}")
    assert script.main(["show", "--id", WDR], driver=_driver(node=node)) == 0
    out = capsys.readouterr().out
    assert "  前の人：%s　終わりの日（%s）を空に戻す" % (PREV, LAST) in out and "  次の人：%s　キーパーソン（順位 1）の続柄を外す" % NEXT in out, out
    assert "承認すると、今日（%s）の緊急時には：前の人が出る" % TODAY in out and "冬子" not in out and "春香" not in out
    done = {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
            "withdrawn": {"items": [{"label": "ChangeProposal", "id": HND}], "relations": [], "validTo": [], "restored": [], "expired": [],
                          "kept": ap.withdraw_plan(w)["kept"],
                          "handovers": [{"id": HND, "previousPersonId": PREV, "successorPersonId": NEXT, "rank": 1, "previousRestored": True}]}}
    code, _ = _approve(monkeypatch, ["withdraw", "--staff", "STF-" + "9" * 26, "--id", WDR, "--reason", "次の人を取り違えた（架空）"], done)
    out = capsys.readouterr().out
    assert code == 0 and "前の人 %s の終わりの日を空に戻した" % PREV in out and "次の人 %s のキーパーソン（順位 1）の続柄を外した" % NEXT in out, out
    done["withdrawn"]["handovers"][0]["previousRestored"] = False
    code, _ = _approve(monkeypatch, ["withdraw", "--staff", "STF-" + "9" * 26, "--id", WDR, "--reason", "次の人を取り違えた（架空）"], done)
    assert "前の人は戻らない。キーパーソンがいなくなる" in capsys.readouterr().out


def test_the_tools_say_that_a_handover_can_be_withdrawn_and_what_comes_back():
    from nest import mcp_gate
    doc = mcp_gate.submit_proposal.__doc__
    assert "承認済みの失効の案・交代の案の ID" in doc and "新しいものから順に" in doc
    nxt = mcp_gate.REVIEW_NEXT["withdrawn"]
    for word in ("handovers", "previousRestored", "前の人は戻らない。キーパーソンがいなくなる", "人の ID"):
        assert word in nxt, word
    assert "handovers" in mcp_gate.withdraw_reason.__doc__ and "previousRestored" in mcp_gate.withdraw_reason.__doc__
    assert "まだ取り消せない" not in doc + nxt + mcp_gate.review_item.__doc__


# ---- 受付の道具（MCPServer を通す）：窓の後の返事に、人の ID だけで「前の人が戻ったか」が届く ----

@pytest.mark.parametrize("prev_lines, restored", [(None, True), ([line("Parent")], False)])
def test_the_tool_reply_says_with_ids_whether_the_previous_person_came_back(monkeypatch, prev_lines, restored, real):  # noqa: F811
    from nest.gate import review_window as rw
    from tests import test_withdraw_fixes as wf
    w = by_proposal(prev_lines=prev_lines, counts=1 if restored else 0)
    real["raw"] = wf.data(w, [wf.ev(REC)])

    def fake_approve(driver, staff, target_, request_id, reason, **kw):
        plan = ap.withdraw_plan(w)
        return {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
                "withdrawn": dict({k: plan[k] for k in ("items", "relations", "validTo", "restored", "expired", "kept")},
                                  handovers=[{"id": HND, "previousPersonId": PREV, "successorPersonId": NEXT, "rank": 1,
                                              "previousRestored": plan["handovers"][0]["restore"]}])}
    monkeypatch.setattr(ap, "approve_withdraw", fake_approve)
    rw.WITHDRAW_STORE.clear()
    real["world"]["set_screen"](wf.APPROVE)
    _, _, first = wf.review(WDR)
    assert first["decision"] == "withdraw", first
    real["world"]["set_screen"](wf.typed("次の人を取り違えた（架空）"))
    is_error, text, out = wf.call("withdraw_reason", {"code": wf.CODE, "withdraw_token": first["withdrawToken"]})
    assert not is_error and out["ok"] and out["decision"] == "withdrawn", text
    assert out["handovers"] == [{"id": HND, "previousPersonId": PREV, "successorPersonId": NEXT, "rank": 1, "previousRestored": restored}]
    want = "前の人 %s の終わりの日を空に戻し" % PREV if restored else "前の人は戻らない。キーパーソンがいなくなる"
    assert want in out["summary"] and "次の人 %s のキーパーソンの続柄を外した" % NEXT in out["summary"]
    for word in ("冬子", "春香", LAST, "取り違え"):
        assert word not in text, word
