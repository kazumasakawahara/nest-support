"""DB を使う試験（tests/test_handover_live.py）が作る依頼と補足メモの形を、DB なしで、ゲートの検査と受付の読み方に通す
（2027-01-02 河原さん。台帳 G-183）。DB を使う試験の補助が見る期待値は、ここでも同じ期待値を確かめる。"""
import datetime as dt
import os

import pytest

from nest.gate import approve as ap
from nest.gate import intake
from nest.gate import validate as gv

ADMIN = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"


@pytest.fixture(scope="module")
def live():
    saved = os.environ.get("NEST_LIVE_DB")
    os.environ["NEST_LIVE_DB"] = "1"   # 読み込むだけ（DB にはつながない。補助の関数を使う）
    try:
        import importlib
        import tests.test_handover_live as mod
        return importlib.reload(mod)
    finally:
        if saved is None:
            os.environ.pop("NEST_LIVE_DB", None)
        else:
            os.environ["NEST_LIVE_DB"] = saved


def test_the_scenes_pass_the_gate_check(live):
    was = {"kind": "KeyPerson", "rank": 1, "since": str(live.day(-400)), "until": str(live.day(-100))}
    for people in (live.family(), live.family(sister=({"kind": "Sibling"}, {"kind": "KeyPerson", "rank": 2})),
                   live.family(sister=({"kind": "Sibling"}, was),
                               mother=({"kind": "Parent"}, {"kind": "KeyPerson", "rank": 1, "since": str(live.day(-99))})),
                   {"mother": live.family()["mother"]}, dict(live.family(), uncle=(("秋夫", "あきお"), [{"kind": "OtherRelative"}]))):
        rep = gv.validate(live.scene_request(ADMIN, people))
        assert rep["ok"], rep["errors"]


@pytest.mark.parametrize("offset", [1, 0, -1, 5])
def test_the_memos_are_read_by_the_desk(live, offset):
    start = live.day(offset)
    h = intake.handover_of(live.memo(start))
    assert (h["form"], h["prev"], h["next"], h["rank"], h["since"], h["until"]) == (
        "Handover", "母", "姉", 1, str(start), str(start - dt.timedelta(days=1)))
    e = intake.handover_of(live.end_memo(start))
    assert (e["form"], e["prev"], e["next"], e["rank"], e["until"], e["since"]) == ("End", "母", None, 1, str(start), None)
    assert intake.handover_of(live.memo(start, nxt="父"))["next"] == "父"


def test_the_cases_pass_the_intake_with_the_previous_person(live):
    prev, nxt = "PER-" + "3" * 26, "PER-" + "7" * 26
    p, original = live.case(live.memo(live.day(1)))
    rep = intake.check(dict(p, clientId="CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"), original, ADMIN, "r", existing_person_id=nxt, previous={"personId": prev})
    assert rep["ok"], rep["errors"]
    assert "change-1" in {n["ref"] for n in rep["request"]["nodes"]}, "返事の ids から、変更の案を change-1 で引く"
    p, original = live.case(live.memo(live.day(0)), new=("Sibling", live.KIN))
    rep = intake.check(dict(p, clientId="CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"), original, ADMIN, "r", previous={"personId": prev})
    assert rep["ok"], rep["errors"]
    p, original = live.case(live.end_memo(live.day(0)))
    rep = intake.check(dict(p, clientId="CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"), original, ADMIN, "r", previous={"personId": prev})
    assert rep["ok"], rep["errors"]


def test_the_lines_the_live_tests_look_for_are_the_lines_the_window_makes(live):
    from tests.test_handover_approve import MEMO, line, world
    today = dt.date(2027, 1, 2)
    w = world()
    text = "\n".join(ap.handover_lines(w, ap.handover_plan(w), [{"quote": MEMO}], today))
    for row in ("前の人：架空 冬子（かくう ふゆこ）", "次の人：架空 春香（かくう はるか）", "前の人の終わりの日：2027-01-09（この日までは続く。翌日から終了）",
                "次の人の始まりの日：2027-01-10", "承認すると、今日（2027-01-02）の緊急時には：前の人が出る（2027-01-09 まで）。次の人は 2027-01-10 から出る"):
        assert row in text, row
    late = "\n".join(ap.handover_lines(w, ap.handover_plan(w), [{"quote": MEMO}], dt.date(2027, 1, 10)))
    assert "承認すると、今日（2027-01-10）の緊急時には：次の人が出る（前の人は終了し、出ない）" in late
    ended = world(successor=None, until="2027-01-10")
    for today_, row in ((dt.date(2027, 1, 10), "前の人が出る（2027-01-10 まで）。その後、この順位のキーパーソンはいなくなる"),
                        (dt.date(2027, 1, 11), "この順位のキーパーソンは出ない（前の人は終了し、出ない）")):
        assert row in "\n".join(ap.handover_lines(ended, ap.handover_plan(ended), [], today_))
    second = world(next_lines=[line("Sibling"), line(rank=2), line(status="Pending", since="2027-01-10")])
    assert "次の人は、順位 2 のキーパーソンでもある（その続柄は残る）" in "\n".join(ap.handover_lines(second, ap.handover_plan(second), [], today))


def test_the_emergency_query_returns_what_the_live_helper_reads():
    from tests.test_skill_current_relations_live import _query
    q = _query("emergency-protocol", "RELATED_TO", "HAS_INVOLVEMENT")
    for part in ("personId: p.personId", "kind: rt.kind", "status: rt.status", "state: rstate", "'ContinuingUntil'", "'Continuing'", "'NotStarted'"):
        assert part in q, part


def test_the_replies_the_live_helpers_read_have_those_keys():
    import inspect
    from nest.gate import person_choice, proposal
    assert '"handover": intake.is_handover(proposal)' in inspect.getsource(proposal.submit)
    assert '"handover": bool(need.get("handover"))' in inspect.getsource(person_choice.confirm)
    body = inspect.getsource(ap._run)
    for key in ('"previousPersonId"', '"successorPersonId"', '"personActivated"', '"otherRanks"'):
        assert key in body, key


# ---- 交代の取り消しと、出し直し（台帳 G-184）。DB を使う試験の補助が見る期待値を、ここでも確かめる ----

def test_the_scenes_and_memos_of_the_withdraw_tests_pass(live):
    for people in (dict(live.family(), brother=(live.BROTHER, [{"kind": "Sibling"}])), dict(live.family(), father=(live.BROTHER, [{"kind": "Parent"}]))):
        rep = gv.validate(live.scene_request(ADMIN, people))
        assert rep["ok"], rep["errors"]
    h = intake.handover_of(live.memo(live.day(0), prev="姉", nxt="兄"))
    assert (h["prev"], h["next"], h["since"]) == ("姉", "兄", str(live.day(0)))
    assert intake.handover_of(live.end_memo(live.day(-1)))["until"] == str(live.day(-1))


def test_the_held_case_of_the_live_tests_passes_the_intake(live):
    prev, nxt, rec = "PER-" + "3" * 26, "PER-" + "7" * 26, "REC-" + "5" * 26
    p, original = live.held_case(rec)
    held = {"recordId": rec, "quote": live.memo(live.day(0)), "certainty": "Confirmed"}
    rep = intake.check(dict(p, clientId="CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"), original, ADMIN, "r", existing_person_id=nxt, previous={"personId": prev},
                       held_handover=held)
    assert rep["ok"] and gv.validate(rep["request"])["ok"], rep["errors"]
    assert "change-1" in {n["ref"] for n in rep["request"]["nodes"]}
    from nest.gate import proposal
    twin = "二重登録：依頼の記録 fact-1 は既にある記録 %s と同じ内容（sourceHash 0123456789ab…）" % rec
    (line,) = proposal.twin_guidance(p, [twin])
    assert rec in line and "evidenceRecordId" in line, "DB を使う試験が探す語"

    class Pending:
        def execute_query(self, query, params=None, **kw):
            if query == proposal.CLIENT_OF:
                return [{"id": "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"}], None, None
            assert query == proposal.HELD_RELATION
            return [{"status": "Pending", "mine": True, "quote": held["quote"], "certainty": "Confirmed", "provided": False}], None, None
    assert proposal.handover_needs_choice(p, Pending(), "C-7K3M9Q") is False, "記録が未確定のうちは、窓を出さない（受付が止めて案内する）"
    memo, stopped = proposal.held_handover(Pending(), "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ", p)
    assert memo is None and rec in stopped[0] and "先にその記録を承認するか、差し戻す" in stopped[0]


def test_the_lines_the_withdraw_tests_look_for_are_the_lines_the_window_makes(live):
    from nest.gate import review_window as rw
    from tests import test_handover_withdraw as hw
    today = hw.TODAY
    raw = {"code": "C-7K3M9Q", "label": "ChangeProposal", "id": hw.WDR, "node": {"kind": "Withdraw"}, "withdraw": hw.by_proposal(), "evidence": []}
    text = rw.compose(raw, {})
    for row in ("前の人：架空 冬子（かくう ふゆこ）　終わりの日（%s）を空に戻す" % hw.LAST, "次の人：架空 春香（かくう はるか）　キーパーソン（順位 1）の続柄を外す",
                "承認すると、今日（%s）の緊急時には：前の人が出る（次の人は外れ、出ない）" % today, "承認すると：この交代の案は、無かったことになる。"):
        assert row in text, row
    assert text.startswith("取り消しの案（承認済みの交代の案）")
    by_record = rw.compose(dict(raw, withdraw=hw.by_record()), {})
    assert "交代の案（キーパーソン・順位 1）" in by_record
    gone = rw.compose(dict(raw, withdraw=hw.by_proposal(prev_lines=[hw.line("Parent")], counts=0)), {})
    assert "前の人は戻らない。キーパーソンがいなくなる" in gone and "空に戻す" not in gone
    assert "承認すると、今日（%s）の緊急時には：この順位のキーパーソンは出ない" % today in gone
    ended = rw.compose(dict(raw, withdraw=hw.by_proposal(successor=None, counts=0)), {})
    assert "次の人" not in ended and "承認すると、今日（%s）の緊急時には：前の人が出る" % today in ended
    later = [{"id": hw.LATER, "payload": hw.payload(until=str(today))}]
    stopped = rw.compose(dict(raw, withdraw=hw.by_proposal(others=later)), {})
    assert "後から承認された交代・終わりの案" in stopped and hw.LATER in stopped
    plan = ap.withdraw_plan(hw.by_proposal(others=later))
    assert hw.LATER in plan["errors"][0] and "新しいものから順に" in plan["errors"][0]


def test_the_new_person_line_the_live_test_looks_for(live):
    from tests.test_handover_approve import MEMO, line, world
    w = world(next_status="Pending", next_lines=[line("Sibling", status="Pending"), line(status="Pending", since="2027-01-10")],
              nextNode=None, nextQuotes=[live.KIN])
    text = "\n".join(ap.handover_lines(w, ap.handover_plan(w), [{"quote": MEMO}], dt.date(2027, 1, 2)))
    assert "次の人：名前の記録なし\n　続柄の根拠の引用：「%s」" % live.KIN in text


def test_the_withdraw_replies_the_live_helpers_read_have_those_keys():
    import inspect
    body = inspect.getsource(ap._run)
    for key in ('"handovers"', '"previousRestored"', '"previousPersonId"', '"successorPersonId"'):
        assert key in body, key
    from nest.gate import review_window as rw
    assert "blocked=bool(plan[\"errors\"])" in inspect.getsource(rw) and 'expect={"withdraw": ap.withdraw_mark(plan)}' in inspect.getsource(rw)


def test_the_two_at_one_rank_the_live_test_looks_for(live):
    """DB を使う試験が見る期待値（窓の一行、返事の sameRank、同じ職員の承認は selfApproval が真）を、DB なしでも確かめる（台帳 G-185）"""
    import inspect
    from nest.gate import review_window as rw
    from tests import test_handover_double as hd
    from tests import test_handover_withdraw as hw
    w = hd.with_others(hw.by_proposal(successor=None), hd.other())
    raw = {"code": "C-7K3M9Q", "label": "ChangeProposal", "id": hw.WDR, "node": {"kind": "Withdraw"}, "withdraw": w, "evidence": []}
    assert "戻すと、順位 1 のキーパーソンが二人になる" in rw.compose(raw, {})
    assert '"sameRank"' in inspect.getsource(ap._run)
    body = inspect.getsource(live.test_withdrawing_an_end_while_another_holds_the_rank_says_two_and_does_not_stop)
    assert "戻すと、順位 1 のキーパーソンが二人になる" in body and '["sameRank"] == 2' in body
    assert "selfApproval" in inspect.getsource(ap._person_audit)
