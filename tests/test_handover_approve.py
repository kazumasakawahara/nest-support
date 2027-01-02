"""交代の案の承認・差し戻しと、窓に出す行（2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない（読んだものから決める所を試す）。

- 承認の直前：前の線が窓で見たときと同じか、次の人の順位が期間で重ならないか。違えば何も書かない
- 承認：前の人の続柄に終わりの日を書き（状態は変えない）、次の人の未確定の続柄を有効にする。次の人が新しい人なら、人と、
  この本人への続柄も有効にする
- 差し戻し：どちらも入らない。次の人が新しい人で、ほかの本人への未確定の続柄が残っていれば、人は未確定のまま
- 一組の未確定の続柄は、人の窓・端末からは決められない
- 窓の行：前の人・次の人・日付・「今日の緊急時には」。名前は行にだけ出る（止める理由には入れない）
"""
import datetime as dt
import json

import pytest

from nest.gate import approve as ap
from nest.gate import write as gw

CLIENT, CODE = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ", "C-7K3M9Q"
PREV, NEXT, CHP = "PER-" + "3" * 26, "PER-" + "7" * 26, "CHP-" + "4" * 26
TODAY = dt.date(2027, 1, 2)
MOTHER = {"familyName": "架空", "givenName": "冬子", "familyNameKana": "かくう", "givenNameKana": "ふゆこ"}
SISTER = {"familyName": "架空", "givenName": "春香", "familyNameKana": "かくう", "givenNameKana": "はるか"}
MEMO = "キーパーソンの交代：母から姉へ（順位 1、2027年1月10日から）"


def line(kind="KeyPerson", rank=1, status="Active", since=None, until=None):
    return {"kind": kind, "rank": rank if kind == "KeyPerson" else None, "status": status, "since": since, "until": until}


def world(until="2027-01-09", successor=NEXT, prev_lines=None, next_lines=None, next_status="Active", taken=0, elsewhere=0,
          next_evidence=(None, [], None), **more):
    payload = {"kind": "KeyPerson", "rank": 1, "until": until}
    if successor:
        payload["successorPersonId"] = successor
    since = (dt.date.fromisoformat(until) + dt.timedelta(days=1)).isoformat()
    w = {"id": CHP, "kind": "Handover", "status": "Pending", "payload": json.dumps(payload), "targetId": PREV, "prev": PREV,
         "client": CLIENT, "code": CODE, "prevNode": MOTHER,
         "prevLines": [line(), line("Parent")] if prev_lines is None else prev_lines,
         "next": successor, "nextNode": SISTER if successor else None,
         "nextLines": ([line("Sibling"), line(status="Pending", since=since)] if next_lines is None else next_lines) if successor else [],
         "nextStatus": next_status if successor else None, "taken": taken, "elsewhere": elsewhere, "nextEvidence": next_evidence}
    return dict(w, **more)


def plan(**kw):
    return ap.handover_plan(world(**kw))


def test_a_plain_handover_has_nothing_to_stop_it():
    p = plan()
    assert p["errors"] == [] and p["until"] == "2027-01-09" and p["since"] == "2027-01-10" and p["rank"] == 1
    assert p["prev"] == PREV and p["next"] == NEXT and p["activatePerson"] is False and p["otherRanks"] == []


@pytest.mark.parametrize("lines, n", [([line("Parent")], 0), ([line(), line()], 2), ([line(until="2026-12-31")], 0),
                                      ([line(status="Inactive")], 0), ([line(rank=2)], 0)])
def test_the_previous_line_must_be_exactly_one_open_line_of_that_rank(lines, n):
    errors = plan(prev_lines=lines)["errors"]
    assert any("一本に決まらない（%d 本）" % n in e for e in errors), errors
    for word in ("冬子", "春香", "架空", "母", "姉"):
        assert word not in "".join(errors), "止める理由に、名前・続柄を入れない"


def test_the_pending_line_of_the_next_person_must_be_exactly_one_and_start_the_day_after():
    assert any("次の人" in e and "0 本" in e for e in plan(next_lines=[line("Sibling")])["errors"])
    assert any("次の人" in e for e in plan(next_lines=[line(status="Pending", since="2027-01-11")])["errors"])
    two = [line(status="Pending", since="2027-01-10"), line(status="Pending", since="2027-01-10")]
    assert any("2 本" in e for e in plan(next_lines=two)["errors"])


def test_a_rank_taken_in_the_period_stops_the_approval():
    assert any("順位 1" in e and "期間の重なる" in e for e in plan(taken=1)["errors"])


def test_the_next_person_who_is_new_is_approved_with_the_handover_unless_the_record_is_pending():
    p = plan(next_status="Pending")
    assert p["errors"] == [] and p["activatePerson"] is True
    errors = plan(next_status="Pending", next_evidence=("pending", ["REC-" + "5" * 26], None))["errors"]
    assert any("REC-" + "5" * 26 in e and "先に" in e for e in errors), errors
    assert any("有効でも未確定でもない" in e for e in plan(next_status="Inactive")["errors"])


def test_the_next_person_who_is_second_keeps_that_line_and_the_plan_says_so():
    p = plan(next_lines=[line("Sibling"), line(rank=2), line(status="Pending", since="2027-01-10")])
    assert p["errors"] == [] and p["otherRanks"] == [2]


def test_the_same_person_and_an_end_before_the_start_stop():
    assert any("同じ人" in e for e in plan(successor=PREV)["errors"])
    assert any("始まりの日" in e for e in plan(prev_lines=[line(since="2027-02-01")])["errors"])


def test_an_end_alone_needs_only_the_line():
    p = plan(successor=None, until="2027-01-10")
    assert p["errors"] == [] and p["next"] is None and p["since"] is None


def test_the_mark_changes_when_what_the_window_saw_changes():
    base = plan()["mark"]
    assert plan()["mark"] == base
    for kw in (dict(prev_lines=[line(since="2026-04-01")]), dict(taken=1), dict(next_status="Pending"),
               dict(next_lines=[line(rank=2), line(status="Pending", since="2027-01-10")])):
        assert plan(**kw)["mark"] != base, kw


# ---- 窓に出す行 ----

def lines_of(today=TODAY, quote=MEMO, **kw):
    w = world(**kw)
    return ap.handover_lines(w, ap.handover_plan(w), [{"quote": quote}], today)


def test_the_lines_show_the_two_people_the_days_and_what_the_emergency_shows_today():
    text = "\n".join(lines_of())
    for word in ("前の人：架空 冬子（かくう ふゆこ）", "キーパーソン（順位 1）・親", "前の人の終わりの日：2027-01-09（この日までは続く。翌日から終了）",
                 "次の人：架空 春香（かくう はるか）", "きょうだい", "次の人の始まりの日：2027-01-10",
                 "今日（2027-01-02）の緊急時には：前の人が出る（2027-01-09 まで）。次の人は 2027-01-10 から出る"):
        assert word in text, word
    assert "合いません" not in text and "承認できない" not in text


@pytest.mark.parametrize("today, word", [(dt.date(2027, 1, 9), "前の人が出る（2027-01-09 まで）"), (dt.date(2027, 1, 10), "次の人が出る（前の人は終了し、出ない）"),
                                         (dt.date(2027, 3, 1), "次の人が出る")])
def test_the_emergency_line_follows_the_day(today, word):
    assert word in "\n".join(lines_of(today=today))


def test_an_end_alone_says_that_no_one_of_that_rank_is_left():
    text = "\n".join(lines_of(successor=None, until="2027-01-10", quote="キーパーソンの終わり：母（順位 1、2027年1月10日まで）"))
    assert "次の人：いない（終わりだけ）" in text and "その後、この順位のキーパーソンはいなくなる" in text
    text = "\n".join(lines_of(today=dt.date(2027, 1, 11), successor=None, until="2027-01-10",
                              quote="キーパーソンの終わり：母（順位 1、2027年1月10日まで）"))
    assert "この順位のキーパーソンは出ない" in text


def test_the_lines_tell_when_the_name_in_the_memo_does_not_fit_the_previous_person():
    text = "\n".join(lines_of(prev_lines=[line(), line("Sibling")]))
    assert "【確かめてください】前の人の今の続柄は、補足メモの呼び方「母」と合いません" in text
    text = "\n".join(lines_of(quote="キーパーソンの交代：既にいる人から姉へ（順位 1、2027年1月10日から）", prev_lines=[line(), line("Sibling")]))
    assert "合いません" not in text


def test_the_lines_say_that_a_second_line_stays_and_that_a_new_person_is_approved_together():
    text = "\n".join(lines_of(next_lines=[line("Sibling"), line(rank=2), line(status="Pending", since="2027-01-10")]))
    assert "次の人は、順位 2 のキーパーソンでもある（その続柄は残る）" in text
    text = "\n".join(lines_of(next_status="Pending", next_lines=[line("Sibling", status="Pending"), line(status="Pending", since="2027-01-10")]))
    assert "次の人は新しい人（未確定）。承認すると、人と、この本人への続柄も有効になる" in text


def test_the_lines_say_why_it_cannot_be_approved():
    text = "\n".join(lines_of(prev_lines=[line("Parent")]))
    assert "承認できない：" in text and "差し戻す" in text


# ---- 当てる・差し戻す ----

class Tx:
    def __init__(self, w, done=1):
        self.w, self.done, self.ran = w, done, []

    def run(self, query, **p):
        self.ran.append((query, p))
        if query == ap.HANDOVER:
            return [{k: self.w[k] for k in ("id", "kind", "status", "payload", "targetId", "prev", "client", "code")}]
        if query == ap.HANDOVER_PERSON:
            return [{"node": self.w["prevNode"] if p["id"] == PREV else self.w["nextNode"], "status": self.w["nextStatus"] if p["id"] != PREV else "Active"}]
        if query == ap.HANDOVER_LINES:
            return self.w["prevLines"] if p["person"] == PREV else self.w["nextLines"]
        if query == ap.HANDOVER_TAKEN:
            return [{"n": self.w["taken"]}]
        if query == ap.PERSON_SCOPE:
            n = sum(1 for l in self.w["nextLines"] if l["status"] == "Pending")
            rows = [{"status": self.w["nextStatus"], "code": CODE, "n": n}]
            return rows + ([{"status": self.w["nextStatus"], "code": "C-OTHER1", "n": self.w["elsewhere"]}] if self.w["elsewhere"] else [])
        if query == ap.RELATION_EVIDENCE:
            return []
        if query.startswith("MATCH") and "SET" in query:
            return [{"n": self.done}]
        return []

    def sets(self):
        return [(q, p) for q, p in self.ran if " SET " in q or "\nSET " in q]


def test_the_world_is_read_and_gives_the_same_plan():
    w = world()
    got = ap.handover_world(Tx(w), CHP)
    assert ap.handover_plan(got)["mark"] == ap.handover_plan(w)["mark"]
    assert got["prevNode"] == MOTHER and got["nextNode"] == SISTER


def test_applying_writes_the_last_day_and_activates_the_next_line_and_nothing_else():
    tx = Tx(world())
    ap._apply_handover(tx, ap.handover_plan(world()))
    assert [q for q, _ in tx.sets()] == [ap.SET_LINE_UNTIL, ap.SET_NEXT_LINE]
    assert tx.sets()[0][1] == {"person": PREV, "client": CLIENT, "kind": "KeyPerson", "rank": 1, "until": "2027-01-09"}
    assert tx.sets()[1][1] == {"person": NEXT, "client": CLIENT, "kind": "KeyPerson", "rank": 1, "status": "Active"}
    assert "r.status" not in ap.SET_LINE_UNTIL.split("SET")[1], "終えた続柄の状態は変えない"


def test_applying_to_a_new_person_also_activates_the_person_and_the_lines_to_this_client():
    w = world(next_status="Pending")
    tx = Tx(w)
    ap._apply_handover(tx, ap.handover_plan(w))
    assert [q for q, _ in tx.sets()] == [ap.SET_LINE_UNTIL, ap.SET_NEXT_LINE, ap.SET_NEXT_PERSON, ap.SET_NEXT_OTHER_LINES]


def test_applying_stops_when_a_line_was_changed_meanwhile():
    tx = Tx(world(), done=0)
    with pytest.raises(gw.Rejected) as e:
        ap._apply_handover(tx, ap.handover_plan(world()))
    assert "何も変えていない" in e.value.errors[0]


def test_an_end_alone_only_writes_the_last_day():
    w = world(successor=None, until="2027-01-10")
    tx = Tx(w)
    ap._apply_handover(tx, ap.handover_plan(w))
    assert [q for q, _ in tx.sets()] == [ap.SET_LINE_UNTIL]


def test_rejecting_puts_neither_in_and_keeps_a_new_person_who_has_lines_elsewhere():
    tx = Tx(world())
    ap._reject_handover(tx, CHP)
    assert [q for q, _ in tx.sets()] == [ap.SET_NEXT_LINE] and tx.sets()[0][1]["status"] == "Inactive"
    w = world(next_status="Pending", next_lines=[line("Sibling", status="Pending"), line(status="Pending", since="2027-01-10")])
    tx = Tx(w)
    ap._reject_handover(tx, CHP)
    assert [q for q, _ in tx.sets()] == [ap.SET_NEXT_LINE, ap.SET_NEXT_OTHER_LINES, ap.SET_NEXT_PERSON]
    assert all(p["status"] == "Inactive" for _, p in tx.sets())
    tx = Tx(dict(w, elsewhere=1))
    ap._reject_handover(tx, CHP)
    assert [q for q, _ in tx.sets()] == [ap.SET_NEXT_LINE, ap.SET_NEXT_OTHER_LINES], "ほかの本人への未確定の続柄が残る：人は未確定のまま"
    tx = Tx(world(successor=None, until="2027-01-10"))
    ap._reject_handover(tx, CHP)
    assert tx.sets() == []


def test_the_approval_check_stops_when_the_window_saw_another_state():
    w = world()
    errors, change = ap._handover_errors(Tx(w), CHP, {"handover": ap.handover_plan(w)["mark"]})
    assert errors == [] and change["label"] == "ChangeProposal" and change["id"] == CHP and "handover" in change
    errors, _ = ap._handover_errors(Tx(world(prev_lines=[line(since="2026-04-01")])), CHP, {"handover": ap.handover_plan(w)["mark"]})
    assert any("窓を出した後に変わった" in e for e in errors), errors
    errors, _ = ap._handover_errors(Tx(world(taken=1)), CHP, None)
    assert any("期間の重なる" in e for e in errors)


def test_a_pending_line_of_a_handover_cannot_be_decided_from_the_person():
    class Held:
        def run(self, query, **p):
            assert query == ap.HANDOVER_HOLDS and p == {"person": NEXT, "code": CODE}
            return [{"id": CHP}]
    stop = ap.handover_hold(Held(), NEXT, CODE)
    assert CHP in stop and "交代の案" in stop and "何も変えていない" in stop

    class Free:
        def run(self, query, **p):
            return []
    assert ap.handover_hold(Free(), NEXT, CODE) is None


# ---- 承認・差し戻しの入口（一つのトランザクションの中で、全部を先に確かめる） ----

STAFF = "STF-" + "9" * 26
NOW = dt.datetime(2027, 1, 2, 3, 0, tzinfo=dt.timezone.utc)


class Whole(Tx):
    """入口（_decide_all）が読むものを足した偽の DB。"""
    def __init__(self, w, done=1, held=()):
        super().__init__(w, done)
        self.held = list(held)

    def run(self, query, **p):
        if "MATCH (s:Staff {staffId: $id}) RETURN s.status AS status" in query:
            return [{"status": "Active", "role": "Staff"}]
        if query == ap.CHANGE_TARGET:
            return [dict(kind="Handover", targetLabel="Person", targetId=PREV, payload=self.w["payload"], label="Person", id=None,
                         status="Active", validTo=None, validFrom=None, mine=False, node={}, registered=0)]
        if query == ap.HANDOVER_HOLDS:
            self.ran.append((query, p))
            return [{"id": x} for x in self.held]
        if "RETURN t.status AS status, t.origin AS origin" in query:
            label = "Person" if "personId" in query else "ChangeProposal"
            return [{"status": self.w["nextStatus"] if label == "Person" else "Pending", "origin": "AiExtracted"}]
        if "AuditLog {action: 'Create'" in query:
            return [{"n": 0}]
        return super().run(query, **p)


def decide(tx, action, target, **kw):
    import itertools
    n = itertools.count(1)
    return ap._decide_all(tx, action, STAFF, [target], "req-1", NOW, lambda prefix: "%s-%026d" % (prefix, next(n)), **kw)


CHANGE = ("ChangeProposal", "changeProposalId", CHP)


def test_approving_the_proposal_applies_the_handover_in_the_same_transaction():
    w = world()
    tx = Whole(w)
    shown, selfs, related, dependents, changes, decided = decide(tx, "Approve", CHANGE, expect={"handover": ap.handover_plan(w)["mark"]})
    assert [c["id"] for c in changes] == [CHP] and changes[0]["handover"]["until"] == "2027-01-09"
    assert [q for q, _ in tx.sets() if q in (ap.SET_LINE_UNTIL, ap.SET_NEXT_LINE)] == [ap.SET_LINE_UNTIL, ap.SET_NEXT_LINE]
    audits = [p["props"] for q, p in tx.ran if "props" in p]
    assert [(a["action"], a["targetLabel"]) for a in audits] == [("Approve", "ChangeProposal")], "監査の記録は、案の承認の一件だけ"


def test_nothing_is_written_when_the_window_saw_another_state():
    tx = Whole(world(prev_lines=[line(since="2026-04-01")]))
    with pytest.raises(gw.Rejected) as e:
        decide(tx, "Approve", CHANGE, expect={"handover": ap.handover_plan(world())["mark"]})
    assert "窓を出した後に変わった" in e.value.errors[0] and tx.sets() == []
    assert not [p for q, p in tx.ran if "props" in p]


def test_nothing_is_written_when_a_line_cannot_be_written():
    tx = Whole(world())
    tx.done_for = ap.SET_NEXT_LINE
    real = tx.run

    def run(query, **p):
        if query == ap.SET_NEXT_LINE:
            tx.ran.append((query, p))
            return [{"n": 0}]
        return real(query, **p)
    tx.run = run
    with pytest.raises(gw.Rejected) as e:
        decide(tx, "Approve", CHANGE)
    assert "何も変えていない" in e.value.errors[0], "例外で、トランザクションごと戻る"


def test_rejecting_the_proposal_takes_the_pending_line_of_the_next_person_out():
    tx = Whole(world())
    decide(tx, "Reject", CHANGE, reason="日付が違う")
    assert ap.SET_LINE_UNTIL not in [q for q, _ in tx.sets()]
    assert [p for q, p in tx.sets() if q == ap.SET_NEXT_LINE] == [
        {"person": NEXT, "client": CLIENT, "kind": "KeyPerson", "rank": 1, "status": "Inactive"}]


def _audits(tx):
    return [p["props"] for q, p in tx.ran if "props" in p]


def test_approving_a_handover_to_a_new_person_also_leaves_an_approval_of_the_person():
    """2027-01-02 河原さん（台帳 G-184）：案の Approve に加えて、有効になった人の Approve も一件（同じ requestId）。続柄の分は足さない。"""
    w = world(next_status="Pending", next_lines=[line(status="Pending", since="2027-01-10"), line("Sibling", status="Pending")])
    tx = Whole(w)
    decide(tx, "Approve", CHANGE, expect={"handover": ap.handover_plan(w)["mark"]})
    audits = _audits(tx)
    assert [(a["action"], a["targetLabel"], a["targetId"]) for a in audits] == [("Approve", "ChangeProposal", CHP), ("Approve", "Person", NEXT)]
    assert audits[1]["requestId"] == audits[0]["requestId"] == "req-1" and audits[1]["selfApproval"] is False
    assert [p["id"] for q, p in tx.ran if "props" in p] == [CHP, NEXT], "監査の記録は、案と人にそれぞれ結ぶ"


def test_rejecting_a_handover_leaves_a_rejection_of_the_person_only_when_the_person_is_rejected():
    lines = [line(status="Pending", since="2027-01-10"), line("Sibling", status="Pending")]
    tx = Whole(world(next_status="Pending", next_lines=lines))
    decide(tx, "Reject", CHANGE, reason="人が違う")
    assert [(a["action"], a["targetLabel"], a["targetId"]) for a in _audits(tx)] == [("Reject", "ChangeProposal", CHP), ("Reject", "Person", NEXT)]
    assert _audits(tx)[1]["requestId"] == "req-1" and "selfApproval" not in _audits(tx)[1]
    kept = Whole(world(next_status="Pending", next_lines=lines, elsewhere=1))   # ほかの本人への未確定の続柄が残る：人は未確定のまま
    decide(kept, "Reject", CHANGE, reason="人が違う")
    assert [(a["action"], a["targetLabel"]) for a in _audits(kept)] == [("Reject", "ChangeProposal")]
    known = Whole(world())   # 次の人が既にいる人：人の分は無い
    decide(known, "Reject", CHANGE, reason="日付が違う")
    assert [(a["action"], a["targetLabel"]) for a in _audits(known)] == [("Reject", "ChangeProposal")]


@pytest.mark.parametrize("action", ["Approve", "Reject"])
def test_the_person_cannot_be_decided_while_a_handover_holds_the_line(action):
    tx = Whole(world(), held=[CHP])
    with pytest.raises(gw.Rejected) as e:
        decide(tx, action, ("Person", "personId", NEXT), code=CODE)
    assert CHP in e.value.errors[0] and "交代の案" in e.value.errors[0] and tx.sets() == []
    assert [p for q, p in tx.ran if q == ap.HANDOVER_HOLDS] == [{"person": NEXT, "code": CODE}]
    for word in ("冬子", "春香", "架空"):
        assert word not in e.value.errors[0]


def test_the_reply_of_an_approved_handover_has_ids_and_days_only():
    import inspect
    body = inspect.getsource(ap._run)
    assert '"previousPersonId"' in body and '"successorPersonId"' in body and "prevNode" not in body and "nextNode" not in body


# ---- 交代の根拠の記録の取り消し（決定 7）。承認済みの交代の案も一緒に外し、前の人を戻す（台帳 G-184。細かい確かめは tests/test_handover_withdraw.py） ----

def test_the_record_under_an_approved_handover_is_withdrawn_with_the_handover():
    from tests.test_handover_withdraw import by_record
    from tests.test_withdraw_gate import _rec, _world
    plan = ap.withdraw_plan(by_record())
    assert plan["errors"] == [] and {"label": "ChangeProposal", "id": CHP} in plan["items"] and plan["handovers"][0]["restore"] is True
    item = {"label": "ChangeProposal", "id": CHP, "status": "Pending", "kind": "Handover", "day": None, "node": {}, "subject": None,
            "evidence": [_rec()]}
    kept = ap.withdraw_plan(_world(dependents=[item]))
    assert kept["errors"] == [] and kept["kept"]["pending"] == [{"label": "ChangeProposal", "id": CHP}], "未確定の交代の案は、状態を変えずに残す"


# ---- 新しい人の続柄の根拠の引用を、交代の窓に一行（2027-01-02 河原さん。台帳 G-184。窓だけ。返事と端末には足さない） ----

NEW_LINES = [line("Sibling", status="Pending"), line(status="Pending", since="2027-01-10")]
KIN = "姉から電話があった。"


def test_the_window_shows_the_quote_of_the_kin_line_under_a_new_next_person():
    w = world(next_status="Pending", next_lines=NEW_LINES, nextQuotes=[KIN])
    out = ap.handover_lines(w, ap.handover_plan(w), [{"quote": MEMO}], TODAY)
    at = out.index("次の人：名前の記録なし") if "次の人：名前の記録なし" in out else [i for i, x in enumerate(out) if x.startswith("次の人：")][0]
    assert out[at + 1] == "　続柄の根拠の引用：「%s」" % KIN, out
    ids = ap.handover_lines(w, ap.handover_plan(w), [{"quote": MEMO}], TODAY, names=False)
    assert KIN not in "\n".join(ids), "端末には出さない"
    known = world(nextQuotes=[KIN])
    assert KIN not in "\n".join(ap.handover_lines(known, ap.handover_plan(known), [{"quote": MEMO}], TODAY)), "既にいる人には出さない"
    none = world(next_status="Pending", next_lines=NEW_LINES)
    assert "続柄の根拠の引用" not in "\n".join(ap.handover_lines(none, ap.handover_plan(none), [{"quote": MEMO}], TODAY))


def test_the_quotes_are_read_only_for_a_new_person_and_stay_out_of_the_mark_and_the_reply():
    class Quoted(Tx):
        def run(self, query, **p):
            if query == ap.HANDOVER_NEXT_QUOTES:
                self.ran.append((query, p))
                return [{"quote": KIN}]
            return super().run(query, **p)
    w = world(next_status="Pending", next_lines=NEW_LINES)
    tx = Quoted(w)
    got = ap.handover_world(tx, CHP)
    assert got["nextQuotes"] == [KIN]
    assert [p for q, p in tx.ran if q == ap.HANDOVER_NEXT_QUOTES] == [{"person": NEXT, "client": CLIENT, "kind": "KeyPerson"}]
    assert KIN not in str(ap.handover_plan(got)) and ap.handover_plan(got)["mark"] == ap.handover_plan(w)["mark"]
    known = Quoted(world())
    assert ap.handover_world(known, CHP)["nextQuotes"] == [] and not [q for q, _ in known.ran if q == ap.HANDOVER_NEXT_QUOTES]
    assert "r.kind <> $kind" in ap.HANDOVER_NEXT_QUOTES and " SET " not in ap.HANDOVER_NEXT_QUOTES
