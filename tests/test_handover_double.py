"""a605112 への直し（2027-01-02 河原さん 13:29。台帳 G-185）。DB を使わない。

- 直し 2：交代・終わりの取り消しで前の人を戻すと、同じ順位の有効な人が期間で重なって二人になるとき、止めずに知らせる。
  窓に「戻すと、順位 1 のキーパーソンが二人になる」、返事に数（sameRank）。止める条件は足さない
- 直し 3：取り消しの対象が「この本人のものでない」の文は、変更の案のとき「承認済みの失効の案か交代の案」と言う
"""
import datetime as dt

import pytest

from nest.gate import approve as ap
from tests.test_handover_approve import CHP as HND, CLIENT, NEXT, PREV
from tests.test_handover_withdraw import DAY, LAST, REC, TODAY, WDR, Read, by_proposal, by_record, payload
from tests.test_review_window import world  # noqa: F401
from tests.test_review_window_text import real  # noqa: F401

OTHER = "PER-" + "7" * 26          # 同じ順位の、別の有効な人
OTHER_REC = "REC-" + "8" * 26
ONE = "戻すと、順位 1 のキーパーソンが二人になる"


def other(person=OTHER, since=None, until=None):
    return {"personId": person, "since": since, "until": until}


def with_others(w, *others):
    w["handovers"][HND]["others"] = list(others)
    return w


def test_an_end_is_withdrawn_while_another_holds_the_rank_and_the_plan_counts_two_without_stopping():
    """河原さんが Mac で見た場面：母の終わりの案を承認 → 姉が順位 1 になる → 終わりの案を取り消す"""
    plan = ap.withdraw_plan(with_others(by_proposal(successor=None), other(since=DAY)))
    assert plan["errors"] == [] and plan["stops"] == [], "止めない"
    (h,) = plan["handovers"]
    assert h["restore"] is True and h["sameRank"] == 2


def test_three_are_counted_as_three():
    plan = ap.withdraw_plan(with_others(by_proposal(successor=None), other(), other("PER-" + "6" * 26)))
    assert plan["handovers"][0]["sameRank"] == 3


@pytest.mark.parametrize("others", [
    [], [other(until=LAST)],                               # だれもいない／前の人が戻る期間より前に終わった人
], ids=["none", "ended-before"])
def test_no_one_overlapping_leaves_the_plan_as_it_was(others):
    plan = ap.withdraw_plan(with_others(by_proposal(successor=None), *others))
    assert "sameRank" not in plan["handovers"][0]


def test_one_who_ends_on_or_after_the_first_day_back_overlaps():
    plan = ap.withdraw_plan(with_others(by_proposal(successor=None), other(until=DAY)))
    assert plan["handovers"][0]["sameRank"] == 2


@pytest.mark.parametrize("world_", [by_proposal, by_record])
def test_the_next_person_whose_line_goes_out_is_not_counted(world_):
    plan = ap.withdraw_plan(with_others(world_(), other(NEXT, since=DAY)))
    assert plan["errors"] == [] and "sameRank" not in plan["handovers"][0]


def test_the_next_person_whose_line_stays_on_another_valid_record_is_counted():
    """記録の取り消しで、次の人の線にほかの有効な根拠があると、線が残る。前の人も戻り、二人になる（この一行で知らせる）"""
    w = with_others(by_record(), other(NEXT, since=DAY))
    w["relations"][0]["evidence"].append({"id": OTHER_REC, "status": "Active"})
    plan = ap.withdraw_plan(w)
    assert plan["errors"] == [] and plan["lines"] == []
    assert plan["handovers"][0]["restore"] is True and plan["handovers"][0]["sameRank"] == 2


def test_a_previous_person_who_does_not_come_back_is_not_counted():
    from tests.test_handover_approve import line
    plan = ap.withdraw_plan(with_others(by_proposal(successor=None, prev_lines=[line("Parent")], counts=0), other()))
    assert plan["handovers"][0]["restore"] is False and "sameRank" not in plan["handovers"][0]


def test_the_mark_of_the_window_changes_when_the_number_changes():
    """窓を出した後に同じ順位の人が増えたら、承認の時に合わなくなる（今までの照らしと同じ仕組み）"""
    alone = ap.withdraw_mark(ap.withdraw_plan(with_others(by_proposal(successor=None))))
    two = ap.withdraw_mark(ap.withdraw_plan(with_others(by_proposal(successor=None), other())))
    assert alone != two


# ---- 読む ----

class ReadOthers(Read):
    def run(self, query, **p):
        if query == getattr(ap, "W_HANDOVER_OTHERS", None):
            self.ran.append((query, p))
            return [other(since=DAY)]
        return super().run(query, **p)


def test_the_world_reads_the_other_people_of_the_same_rank():
    tx = ReadOthers()
    w = ap.withdraw_world(tx, WDR)
    assert w["handovers"][HND]["others"] == [other(since=DAY)]
    assert [p for q, p in tx.ran if q == ap.W_HANDOVER_OTHERS] == [{"client": CLIENT, "kind": "KeyPerson", "rank": 1, "prev": PREV}]
    assert "status: 'Active'" in ap.W_HANDOVER_OTHERS and "SET " not in ap.W_HANDOVER_OTHERS
    assert ap.withdraw_plan(w)["handovers"][0].get("sameRank") is None, "次の人の線は外れるので、数えない"


# ---- 窓と端末の行 ----

def test_the_window_says_in_one_line_that_there_will_be_two():
    from nest.gate import review_window as rw
    raw = {"code": "C-7K3M9Q", "label": "ChangeProposal", "id": WDR, "node": {"kind": "Withdraw"}, "evidence": [],
           "withdraw": with_others(by_proposal(successor=None), other(since=DAY))}
    text = rw.compose(raw, {})
    assert ONE in text and OTHER not in text, text
    assert text.index("前の人：") < text.index(ONE) < text.index("承認すると、今日（")
    plain = rw.compose(dict(raw, withdraw=with_others(by_proposal(successor=None))), {})
    assert "二人になる" not in plain


def test_the_line_counts_three_in_figures_and_the_terminal_shows_the_same_line():
    w = with_others(by_proposal(successor=None), other(), other("PER-" + "6" * 26))
    assert "戻すと、順位 1 のキーパーソンが 3 人になる" in ap.handover_back_lines(w, ap.withdraw_plan(w), TODAY)
    two = with_others(by_proposal(successor=None), other())
    assert ONE in ap.handover_back_lines(two, ap.withdraw_plan(two), TODAY, names=False)


# ---- 返事 ----

def test_the_reply_of_the_gate_carries_the_number_only_when_there_are_two():
    import inspect
    body = inspect.getsource(ap._run)
    assert '"sameRank"' in body
    from nest import mcp_gate
    out = {"code": "C-7K3M9Q", "decision": "withdrawn", "target": {"label": "ChangeProposal", "id": WDR},
           "withdrawn": [{"label": "ChangeProposal", "id": HND}], "relations": [], "restored": [], "expired": [],
           "handovers": [{"id": HND, "previousPersonId": PREV, "successorPersonId": None, "rank": 1, "previousRestored": True, "sameRank": 2}]}
    text = mcp_gate._review_summary(out)
    assert "同じ順位（1）の有効なキーパーソンが 2 人になった" in text
    plain = dict(out, handovers=[{k: v for k, v in out["handovers"][0].items() if k != "sameRank"}])
    assert "人になった" not in mcp_gate._review_summary(plain)


def test_the_tool_reply_carries_the_number(monkeypatch, real):  # noqa: F811
    """受付の道具（MCPServer を通す）：窓の後の返事に、数が届く。名前は届かない"""
    from nest.gate import review_window as rw
    from tests import test_withdraw_fixes as wf
    w = with_others(by_proposal(successor=None), other(since=DAY))
    real["raw"] = wf.data(w, [wf.ev(REC)])

    def fake_approve(driver, staff, target_, request_id, reason, **kw):
        plan = ap.withdraw_plan(w)
        h = plan["handovers"][0]
        return {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
                "withdrawn": dict({k: plan[k] for k in ("items", "relations", "validTo", "restored", "expired", "kept")},
                                  handovers=[{"id": HND, "previousPersonId": PREV, "successorPersonId": None, "rank": 1,
                                              "previousRestored": h["restore"], "sameRank": h["sameRank"]}])}
    monkeypatch.setattr(ap, "approve_withdraw", fake_approve)
    rw.WITHDRAW_STORE.clear()
    real["world"]["set_screen"](wf.APPROVE)
    _, _, first = wf.review(WDR)
    assert first["decision"] == "withdraw", first
    real["world"]["set_screen"](wf.typed("終わりの案を取り違えた（架空）"))
    is_error, text, out = wf.call("withdraw_reason", {"code": wf.CODE, "withdraw_token": first["withdrawToken"]})
    assert not is_error and out["ok"] and out["handovers"][0]["sameRank"] == 2, text
    assert "同じ順位（1）の有効なキーパーソンが 2 人になった" in out["summary"]
    for word in ("冬子", "春香", LAST, "取り違え", OTHER):
        assert word not in text, word


def test_the_tools_the_skill_and_the_canon_say_what_the_number_means():
    import pathlib
    from nest import mcp_gate
    repo = pathlib.Path(__file__).resolve().parents[1]
    assert "sameRank" in mcp_gate.REVIEW_NEXT["withdrawn"] and "sameRank" in mcp_gate.withdraw_reason.__doc__
    skill = (repo / "claude-skills/narrative-extractor/SKILL.md").read_text(encoding="utf-8")
    assert "`sameRank`" in skill and "終わりの案を出すかを職員に尋ねる" in skill
    sem = (repo / "docs/SEMANTICS.md").read_text(encoding="utf-8")
    assert "戻すと、順位 n のキーパーソンが二人になる" in sem and "台帳 G-185" in sem


# ---- 直し 3：「この本人のものでない」の文 ----

BOTH = "承認済みの失効の案か交代の案"


def test_the_words_for_a_proposal_of_another_client_name_both_kinds():
    from nest.gate import review_window as rw
    from nest.gate import validate as gv
    assert gv.WITHDRAW_TARGETS["ChangeProposal"] == "承認済みの失効の案", "前からの一覧は変えない"
    assert rw._stop_line({"kind": "notMine", "label": "ChangeProposal"}) == "取り消す対象は、この本人の%sでない" % BOTH
    assert rw._stop_line({"kind": "notMine", "label": "NgAction"}) == "取り消す対象は、この本人の禁忌でない"
    w = by_proposal()
    w["target"]["mine"] = False
    (error,) = ap.withdraw_plan(w)["errors"]
    assert "この本人の%sでない。何も変えていない" % BOTH in error


def test_the_gate_uses_the_same_words_when_the_proposal_is_not_of_this_client():
    from tests.test_withdraw_gate import _submit
    out, _ = _submit("ChangeProposal", target={"status": "Active", "mine": False, "kind": "Handover", "subjectStatus": "Active"})
    assert not out["ok"] and any("この本人の%sでない（無いか、ほかの本人のもの）" % BOTH in e for e in out["errors"]), out["errors"]
    out, _ = _submit("NgAction", target=False)
    assert any("この本人の禁忌でない" in e for e in out["errors"]), out["errors"]
