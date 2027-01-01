"""a552407 への河原さんの直し（2027-01-01 20:20。台帳 G-174）。DB を使わない。

1. 危険度を下げる案：有効な重い禁忌がある所へ、同じ禁忌を軽い危険度で出したとき、「古いほうを取り消す」と勧めない。
   窓に「危険度が下がる：生命に関わる → 不快・ストレス」と「今の危険度が正しければ、この案を差し戻す」。重くなるときは前のまま
2. 一つの案の中の二重：項目がすべて同じもの、今の決まりで止めるもの、危険度だけが違う二つの禁忌は、案の中でも止める。
   種類が Other で項目が違うものは注意で通す
3. 古いほうが未確定のときは「取り消す」でなく「差し戻す」と案内する。older に状態を入れる
4. 取り消した記録は「取り消し済み」と出す。見分けられないときは「差し戻し済みか、取り消し済み」
7. 新しい記録は、本人に ABOUT で結ぶ（結ばれていない記録は、取り消しも廃棄も届かない）
DB を使う試験は tests/test_add_facts_live.py。
"""
import json

import pytest

from nest import mcp_gate
from nest.gate import approve as ap
from nest.gate import intake
from nest.gate import review_window as rw
from nest.gate import validate as gv
from nest.gate import write as gw
from tests.test_add_facts import (ACTOR, CERT, CLIENT, CRT_OLD, MINE, NG, NGA_OLD, NOW, ORIGINAL, REC, _check, _created, _doc, _gate,
                                  _new_fact, _old, _p, _section, _submit, _no_facts, _twin, _TwinTx, _window, _World)

LIGHT = dict(NG, riskLevel="Discomfort")
NEW_ID = "NGA-01EEEEEEEEEEEEEEEEEEEEEEEE"


# ---- 1・3. 危険度の違う同じ禁忌：軽くなるとき、古いほうが未確定のとき ----

@pytest.mark.parametrize("status", ["Active", "Pending"])
def test_a_lighter_ng_action_passes_with_a_warning_that_does_not_tell_to_withdraw_the_heavier_one(status):
    world = _World(facts=[_old(status=status)])  # 既にあるのは「生命に関わる」
    out = _gate(world, {"ngActions": [LIGHT]})
    assert out["ok"], out["errors"]
    (note,) = out["warnings"]
    assert NGA_OLD in note and "危険度が下がる" in note and "今の危険度が正しければ、この案を差し戻す" in note, note
    assert "取り消す" not in note and "取り消しの案" not in note, "重いほうを消す向きの案内をしない"
    assert "職員が決める" in note
    assert "そば" not in note and "LifeThreatening" not in note and "Discomfort" not in note
    assert len(_created(world, "NgAction")) == 1


def test_a_heavier_ng_action_over_an_active_one_is_told_as_before():
    (note,) = _gate(_World(facts=[_old(status="Active", riskLevel="Discomfort")]))["warnings"]
    assert "承認の後に、古いほうを取り消す" in note and "差し戻す" not in note, note


def test_a_heavier_ng_action_over_a_pending_one_tells_to_reject_the_older_one():
    """未確定のものは、取り消しの案が止まる。差し戻しで扱う"""
    (note,) = _gate(_World(facts=[_old(status="Pending", riskLevel="Discomfort")]))["warnings"]
    assert "承認の後に、古いほうを差し戻す" in note and "取り消" not in note, note


@pytest.mark.parametrize("old, mine, lower", [
    ("LifeThreatening", "Discomfort", True), ("LifeThreatening", "Panic", True), ("Panic", "Discomfort", True),
    ("Discomfort", "LifeThreatening", False), ("Panic", "LifeThreatening", False), ("Discomfort", "Panic", False)])
def test_the_twin_says_which_way_the_risk_level_goes(old, mine, lower):
    row = dict(_twin(status="Active", riskLevel=old), mine=dict(MINE, riskLevel=mine))
    (got,) = gw.fact_twins(_TwinTx([row]), "NgAction", NEW_ID)
    assert got == {"kind": "risk", "id": NGA_OLD, "status": "Active", "riskLevel": old, "newRiskLevel": mine, "lower": lower}


@pytest.mark.parametrize("status, word", [("Active", "有効"), ("Pending", "未確定")])
def test_the_window_says_that_the_risk_level_goes_down_and_how_to_keep_the_present_one(status, word):
    text = _window([{"kind": "risk", "id": NGA_OLD, "status": status, "riskLevel": "LifeThreatening", "newRiskLevel": "Discomfort",
                     "lower": True}])
    assert "  危険度が下がる：生命に関わる → 不快・ストレス（同じ記録を根拠に、同じ禁忌が%s：%s）" % (word, NGA_OLD) in text
    assert "  今の危険度（生命に関わる：%s）が正しければ、この案を差し戻す" % NGA_OLD in text  # 対象の ID と危険度（台帳 G-176）
    assert "を取り消す（" not in text and "を差し戻す（" not in text
    assert "LifeThreatening" not in text and "Discomfort" not in text


def test_the_window_tells_to_reject_a_pending_older_one_and_to_withdraw_an_active_one():
    def lines(status):
        return _window([{"kind": "risk", "id": NGA_OLD, "status": status, "riskLevel": "Discomfort", "newRiskLevel": "LifeThreatening",
                         "lower": False}])
    assert "  承認した後に、軽いほう（不快・ストレス：%s）を取り消す（先に取り消すと、その間、緊急時に出ない）" % NGA_OLD in lines("Active")
    pending = lines("Pending")
    assert "  承認した後に、軽いほう（不快・ストレス：%s）を差し戻す（未確定のものは、取り消しでなく差し戻しで扱う）" % NGA_OLD in pending
    assert "を取り消す（" not in pending


def test_the_reply_names_the_older_one_with_its_status_and_the_way_of_the_change():
    twins = [{"kind": "risk", "id": NGA_OLD, "status": "Pending", "riskLevel": "Discomfort", "newRiskLevel": "LifeThreatening", "lower": False},
             {"kind": "risk", "id": CRT_OLD, "status": "Active", "riskLevel": "LifeThreatening", "newRiskLevel": "Panic", "lower": True},
             {"kind": "withdrawn", "id": "NGA-01FFFFFFFFFFFFFFFFFFFFFFFF", "day": "2027-01-01", "reason": "架空の理由"}]
    assert rw.older_of(twins) == [{"label": "NgAction", "id": NGA_OLD, "status": "Pending", "riskChange": "Higher"},
                                  {"label": "NgAction", "id": CRT_OLD, "status": "Active", "riskChange": "Lower"}]
    assert "架空の理由" not in json.dumps(rw.older_of(twins), ensure_ascii=False)


def test_the_next_step_after_approval_does_not_push_the_staff_to_withdraw_the_heavier_one():
    text = mcp_gate.REVIEW_NEXT["approved"]
    for word in ("older", "riskChange", "Lower", "Higher", "status", "Pending", "差し戻", "重いほうを残すか取り消すかは職員が決める",
                 "Claude から取り消しを勧めない"):
        assert word in text, word


def test_the_skill_tells_the_three_ways_apart():
    part = _section(_doc("claude-skills/narrative-extractor/SKILL.md"), "## 既にある記録を根拠に、事実だけを足す")
    for word in ("riskChange", "Lower", "危険度が下がる", "重いほうを残すか取り消すかは職員が決める", "取り消しを勧めない",
                 "未確定（`Pending`）なら", "差し戻"):
        assert word in part, word
    sem = _section(_doc("docs/SEMANTICS.md"), "### SEM-ADD-01")
    for word in ("危険度が下がる", "古いほうが未確定なら、差し戻す", "一つの案の中"):
        assert word in sem, word


# ---- 2. 一つの案の中の二重 ----

def _two(field, a, b, world=None):
    world = world or _World()
    return _gate(world, {field: [a, b]}), world


def test_the_same_ng_action_twice_in_one_proposal_is_stopped():
    out, world = _two("ngActions", NG, dict(NG, reason="息が苦しくなる"))
    assert not out["ok"], out
    (why,) = out["errors"]
    assert "一つの案の中" in why and REC in why and "同じ内容の禁忌が二つ" in why, why
    assert "そば" not in why and not _created(world, "NgAction")


def test_two_ng_actions_that_differ_only_in_the_risk_level_are_stopped_in_one_proposal():
    out, world = _two("ngActions", NG, LIGHT)
    assert not out["ok"], out
    (why,) = out["errors"]
    assert "一つの案の中" in why and "危険度だけが違う" in why and "どちらが正しいかを決めてから出す" in why, why
    assert not _created(world, "NgAction")


def test_the_reception_returns_the_stop_of_a_double_in_one_proposal():
    out, world = _submit(_no_facts(ngActions=[NG, LIGHT]))
    assert not out["ok"] and out["stage"] == "gate" and any("一つの案の中" in e for e in out["errors"]), out


def test_two_different_ng_actions_on_one_record_and_the_same_one_on_two_records_pass():
    out, world = _two("ngActions", NG, dict(NG, action="卵を食べさせる"))
    assert out["ok"] and not out["warnings"] and len(_created(world, "NgAction")) == 2, out
    rec2 = "REC-01BBBBBBBBBBBBBBBBBBBBBBBB"
    out, world = _two("ngActions", NG, dict(NG, evidenceRecordId=rec2), _World(records={REC: _rec(), rec2: _rec()}))
    assert out["ok"], out["errors"]


def _rec():
    from tests.test_add_facts import _record
    return _record()


def test_the_same_kind_twice_in_one_proposal_is_stopped_with_or_without_other_items():
    out, world = _two("certificates", CERT, CERT)
    assert not out["ok"] and "一つの案の中" in out["errors"][0] and "同じ内容" in out["errors"][0], out
    out, world = _two("certificates", CERT, {k: v for k, v in CERT.items() if k != "issuedDate"})
    assert not out["ok"], out
    (why,) = out["errors"]
    assert "一つの案の中" in why and "項目だけが違う" in why and "一つにまとめて出す" in why, why
    assert "B2" not in why and not _created(world, "Certificate")


def test_two_certificates_of_the_kind_other_with_other_items_pass_with_a_warning_in_one_proposal():
    other = dict(CERT, type="Other")
    out, world = _two("certificates", other, {k: v for k, v in other.items() if k != "issuedDate"})
    assert out["ok"], out["errors"]
    (note,) = out["warnings"]
    assert "一つの案の中" in note and "その他" in note, note
    out, world = _two("certificates", other, other)
    assert not out["ok"] and "一つの案の中" in out["errors"][0]


def test_a_double_in_one_proposal_is_told_once_and_the_twin_in_the_db_is_still_told():
    out, world = _two("ngActions", NG, NG, _World(facts=[_old(status="Active")]))
    assert not out["ok"] and any("一つの案の中" in e for e in out["errors"]) and any(NGA_OLD in e for e in out["errors"]), out["errors"]


# ---- 4. 取り消した記録は「取り消し済み」 ----

@pytest.mark.parametrize("ended, word", [
    (["Inactivate"], "取り消し済み"), (["Reject"], "差し戻し済み"), ([], "差し戻し済みか、取り消し済み"),
    (None, "差し戻し済みか、取り消し済み"), (["Reject", "Inactivate"], "取り消し済み")])
def test_a_record_that_is_not_valid_any_more_is_named_by_how_it_ended(ended, word):
    assert ap.gone_word(ended) == word
    assert rw._state({"status": "Inactive", "ended": ended}) == "（%s）" % word
    assert rw._state({"status": "Pending", "ended": ended}) == "（未確定）" and rw._state({"status": "Active"}) == ""


@pytest.mark.parametrize("rows, word", [
    ([{"id": REC, "status": "Inactive", "ended": ["Inactivate"]}], "すべて取り消し済み"),
    ([{"id": REC, "status": "Inactive", "ended": ["Reject"]}], "すべて差し戻し済み"),
    ([{"id": REC, "status": "Inactive", "ended": ["Reject"]}, {"id": REC, "status": "Inactive", "ended": ["Inactivate"]}],
     "すべて差し戻し済みか、取り消し済み"),
    ([{"id": REC, "status": "Inactive"}], "すべて差し戻し済みか、取り消し済み")])
def test_the_gate_and_the_window_say_how_the_evidence_ended(rows, word):
    (why,) = ap._evidence_errors(_TwinTx(rows), "NgAction", "ngActionId", NEW_ID)
    assert "根拠の記録が%s（" % word in why and "承認できない" in why, why
    state = ap.evidence_state(_TwinTx(rows), "NgAction", "ngActionId", NEW_ID)
    assert state[:2] == ("rejected", [r["id"] for r in rows]), "種類の名前と ID の並びは前のまま"
    note = rw._with_note("（架空の中身）", state)
    assert note.endswith("根拠の記録が%s（%s）。この対象は承認できない。差し戻すか、やめる" % (word, "・".join(r["id"] for r in rows)))


def test_the_queries_that_read_evidence_tell_how_each_record_ended():
    for q in (ap.EVIDENCE, ap.RELATION_EVIDENCE, ap.QUOTES, ap.RELATIONS):
        assert "AuditLog" in q and "'Inactivate'" in q and "'Reject'" in q and "ended" in q, q[:80]
        assert ".reason" not in q and "SET " not in q and "CREATE" not in q, "理由は読まない。読むだけ"


def test_the_terminal_names_a_withdrawn_record_too(capsys):
    from tests.test_add_facts import _script
    term = _script()
    base = {"recordId": REC, "certainty": "Hearsay", "informantKind": "Family", "quote": "（架空の引用）", "status": "Inactive"}
    term._print_quotes([dict(base, ended=["Inactivate"])])
    term._print_quotes([dict(base, ended=["Reject"])])
    term._print_quotes([base])
    a, b, c = capsys.readouterr().out.strip().split("\n")
    assert "・取り消し済み）" in a and "・差し戻し済み）" in b and "・差し戻し済みか、取り消し済み）" in c


# ---- 7. 新しい記録は、本人に結ぶ ----

def _rec_node(ref="r"):
    return {"ref": ref, "label": "Record", "origin": "AiExtracted",
            "properties": {"kind": "Interview", "text": "架空の話", "quote": "架空の話", "certainty": "Hearsay", "informantKind": "Family"}}


def _req(nodes, rels):
    return {"requestId": "req-about", "actorStaffId": ACTOR, "nodes": nodes, "relationships": rels}


ABOUT = {"type": "ABOUT", "from": "r", "to": {"label": "Client", "id": CLIENT}}
BY = {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": ACTOR}}


def test_a_new_record_without_a_person_is_stopped_by_the_gate():
    rep = gv.validate(_req([_rec_node()], [BY]))
    assert not rep["ok"] and any("ノード r" in e and "本人（Client）に ABOUT で結ぶ" in e for e in rep["errors"]), rep["errors"]
    assert gv.validate(_req([_rec_node()], [ABOUT, BY]))["ok"]
    world = _World()
    out = gw.submit(_req([_rec_node()], [BY]), world, now=NOW)
    assert not out["ok"] and any("ABOUT" in e for e in out["errors"]) and not _created(world, "Record"), out


def test_a_record_tied_to_a_new_person_of_the_same_request_passes_and_one_of_two_untied_is_named():
    client = {"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}
    rep = gv.validate(_req([client, _rec_node()], [{"type": "ABOUT", "from": "r", "to": "c"}, BY]))
    assert not any("ABOUT で結ぶ" in e for e in rep["errors"]), rep["errors"]
    rep = gv.validate(_req([_rec_node("r"), _rec_node("r2")], [ABOUT, BY, dict(BY, **{"from": "r2"})]))
    assert [e for e in rep["errors"] if "ABOUT で結ぶ" in e] and all("ノード r2" in e for e in rep["errors"] if "ABOUT で結ぶ" in e)


def test_an_about_line_to_something_that_is_not_the_person_does_not_count():
    rep = gv.validate(_req([_rec_node()], [{"type": "ABOUT", "from": "r", "to": {"label": "Staff", "id": ACTOR}}, BY]))
    assert not rep["ok"]


@pytest.mark.parametrize("kind", ["OwnCaseRecord", "ProvisionDocument"])
def test_every_record_the_reception_makes_is_tied_to_the_person(kind):
    p = _p(facts=[_new_fact()], documentKind=kind)
    extra = {}
    if kind == "ProvisionDocument":
        p["providerName"] = "架空のつばさ作業所（架空）"
        p["facts"] = [_new_fact(recordKind="Document", informantKind="DocumentOnly", providerCertainty="Hearsay")]
        extra = {"provider_org_id": "ORG-0123456789ABCDEFGHJKMNPQRS"}
    rep = intake.check(p, ORIGINAL + "架空のつばさ作業所（架空）\n", actor_staff_id=ACTOR, request_id="req-tied", **extra)
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    records = [n["ref"] for n in req["nodes"] if n["label"] == "Record"]
    tied = {r["from"] for r in req["relationships"] if r["type"] == "ABOUT" and r["to"] == {"label": "Client", "id": CLIENT}}
    assert records and set(records) <= tied
    assert gv.validate(req)["ok"], gv.validate(req)["errors"]
