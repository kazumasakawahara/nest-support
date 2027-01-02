"""承認済みの補足メモの記録を根拠に、交代の案を出し直す（2027-01-02 河原さん 11:35 の直し 1。台帳 G-184）。DB を使わない。

次の人を選び間違えて差し戻した後、同じ補足メモで出し直すと、記録が残っているので二重登録で止まる。その道を作る。
- changes の Handover に evidenceRecordId（任意）。そのときは quote を書かない。日付・順位・呼び方は、その記録の引用から受付が読む
- 条件は relations のときと同じ：この本人の有効な記録、補足メモの一行だけ、推測でない、他の機関の書面でない
- 記録が未確定のときは、先にその記録を承認するか差し戻すよう案内する
- 受付の道具は MCPServer を通して呼び、返った文を見る
"""
import json

import pytest

from nest import mcp_gate
from nest.gate import intake
from nest.gate import proposal as gp
from nest.gate import write as gw
from tests.test_existing_person import ACTOR, CODE, HARUKA, MOTHER, REC, _plan
from tests.test_handover_desk import Desk, _args, _clean, desk  # noqa: F401
from tests.test_handover_gate import Tx
from tests.test_handover_intake import CLIENT, END, KIN, MEMO, NEXT, PREV, PREVIOUS
from tests.test_review_window import call
from tests.test_window import staff_chooses


def held(quote=MEMO, certainty="Confirmed"):
    return {"recordId": REC, "quote": quote, "certainty": certainty}


def case(**change):
    return {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": [dict({"kind": "Handover", "evidenceRecordId": REC}, **change)]}


def check(p=None, person=NEXT, found="default", previous=PREVIOUS, original=""):
    return intake.check(p or case(), original, ACTOR, "req-held", existing_person_id=person, previous=previous,
                        held_handover=held() if found == "default" else found)


def stops(rep, *words):
    assert not rep["ok"], "通ってしまった"
    assert any(all(w in e for w in words) for e in rep["errors"]), rep["errors"]


def row(status="Active", mine=True, quote=MEMO, certainty="Confirmed", provided=False):
    return {"status": status, "mine": mine, "quote": quote, "certainty": certainty, "provided": provided}


# ---- 入口の点検 ----

def test_a_handover_on_a_held_record_needs_no_original_and_no_facts():
    rep = check()
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    assert [n["label"] for n in req["nodes"]] == ["ChangeProposal"], "新しい記録は作らない"
    (node,) = req["nodes"]
    assert node["properties"]["targetId"] == PREV
    assert json.loads(node["properties"]["payload"]) == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-09", "successorPersonId": NEXT}
    evidence = [r["to"] for r in req["relationships"] if r["type"] == "EVIDENCED_BY"]
    assert evidence == [{"label": "Record", "id": REC}]
    (line,) = [r for r in req["relationships"] if r["type"] == "RELATED_TO"]
    assert line["from"] == {"label": "Person", "id": NEXT} and line["origin"] == "AiExtracted"
    assert line["properties"] == {"kind": "KeyPerson", "rank": 1, "since": "2027-01-10", "certainty": "Confirmed", "evidenceRecordIds": [REC]}
    assert rep["handover"] == {"form": "Handover", "rank": 1, "until": "2027-01-09", "since": "2027-01-10"}


def test_the_next_person_is_still_chosen_in_the_window():
    rep = check(person=None)
    assert not rep["ok"] and rep["needsPersonChoice"] == {"kind": "KeyPerson", "rank": 1, "name": "姉", "handover": True}


def test_an_end_alone_on_a_held_record_has_no_next_person():
    rep = check(person=None, found=held(END))
    assert rep["ok"], rep["errors"]
    assert not [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]
    assert json.loads(rep["request"]["nodes"][0]["properties"]["payload"]) == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-10"}


def test_the_quote_is_not_written_with_a_held_record():
    stops(check(case(quote=MEMO)), "evidenceRecordId を書くときは、quote を書かない")


@pytest.mark.parametrize("rid", ["REC-1", 5, "", None, "PER-" + "5" * 26])
def test_the_id_of_the_held_record_must_be_a_record_id(rid):
    stops(check(case(evidenceRecordId=rid)), "evidenceRecordId は、既にある記録の ID（REC-…）")


def test_a_change_with_neither_a_quote_nor_a_record_stops():
    p = case()
    del p["changes"][0]["evidenceRecordId"]   # 欄そのものが無い
    assert not check(p)["ok"]
    stops(check(found=None), "受付が読めていない")
    stops(check(found=dict(held(), recordId="REC-" + "6" * 26)), "受付が読めていない")


def test_the_held_record_must_be_the_memo_line_and_not_a_guess():
    stops(check(found=held("キーパーソン：姉（順位 1）")), REC, "交代の補足メモの一行だけの記録")
    stops(check(found=held(MEMO + "と聞いた。")), REC, "交代の補足メモの一行だけの記録")
    stops(check(found=held(certainty="Inference")), "推測")
    stops(check(found=held("キーパーソンの交代：母から姉へ（順位 1、1月から）")), "年・月・日")


def test_the_same_person_and_other_fields_still_stop():
    stops(check(person=PREV), "前の人と次の人が同じ人")
    stops(check(dict(case(), relations=[])), "それだけで出す")
    stops(check(dict(case(), documentKind="ProvisionDocument", providerName="架空")), "自分の記録")


# ---- ゲート ----

class Held(Tx):
    def __init__(self, record=None, **kw):
        super().__init__(**kw)
        self.record = row() if record is None else record

    def run(self, query, **p):
        if query == gw.RELATION_RECORD_NOW:
            self.asked.append((query, p))
            assert p == {"id": REC, "client": CLIENT}
            return [self.record] if self.record else []
        return super().run(query, **p)


def gate(tx, **kw):
    rep = check(**kw)
    assert rep["ok"], rep["errors"]
    plan = _plan(rep["request"])
    errors, warnings = [], []
    gw._check_changes(tx, plan, errors, warnings)
    gw._check_relation_records(tx, plan, errors)
    return errors


def test_the_gate_takes_a_handover_on_a_held_memo_record():
    assert gate(Held()) == []
    assert gate(Held(row(quote=END)), person=None, found=held(END)) == []


@pytest.mark.parametrize("record, words", [
    (False, ("この本人の有効な記録でない",)),
    (row(status="Pending"), ("未確定", "先にその記録を承認するか、差し戻す")),
    (row(status="Inactive"), ("この本人の有効な記録でない",)),
    (row(mine=False), ("この本人の有効な記録でない",)),
    (row(quote="キーパーソンの交代：母から姉へ（順位 2、2027年1月10日から）"), ("補足メモの決まった一行",)),
    (row(quote="キーパーソンの交代：母から姉へ（順位 1、2027年2月10日から）"), ("補足メモの決まった一行",)),
    (row(quote=KIN), ("補足メモの決まった一行",)),
    (row(certainty="Inference"), ("推測",)),
    (row(provided=True), ("他の機関の書面",)),
])
def test_the_gate_reads_the_held_record_before_writing(record, words):
    errors = gate(Held(record))
    assert any(REC in e and all(w in e for w in words) and "何も書いていない" in e for e in errors), errors
    assert not any("キーパーソン：" in e for e in errors), "指定の補足メモ（キーパーソン：…）の点検は、交代の次の人には当てない"
    assert MEMO not in str(errors) and KIN not in str(errors), "理由の文に、引用を入れない"


def test_the_gate_still_refuses_an_existing_record_of_another_shape():
    from nest.gate import validate as gv
    req = check()["request"]
    req["relationships"].append({"type": "EVIDENCED_BY", "from": "change-1", "to": {"label": "Record", "id": "REC-" + "6" * 26}})
    rep = gv.validate(req)
    assert not rep["ok"] and any("根拠" in e and "一件" in e for e in rep["errors"]), rep["errors"]


# ---- 受付の道具（MCPServer を通す） ----

def held_args(**change):
    p = case(**change)
    p.pop("clientId")
    return {"code": CODE, "original": "", "proposal": p}


def test_the_wrong_person_is_rejected_and_the_same_record_is_given_again_with_the_right_person(desk, monkeypatch):  # noqa: F811
    desk.record = row()
    is_error, text, out = call("submit_proposal", held_args())
    assert not is_error and out["ok"] is False and out["stage"] == "choice", text
    assert "choose_person" in out["next"] and desk.queries == []
    _clean(text)
    screen = staff_chooses(monkeypatch, row=desk.row(HARUKA))
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and out["ok"], text
    assert desk.written("Record") == [], "記録は作り直さない"
    (chp,) = desk.written("ChangeProposal")
    assert chp["props"]["targetId"] == MOTHER["id"] and json.loads(chp["props"]["payload"])["successorPersonId"] == HARUKA["id"]
    (rel,) = desk.written("RELATED_TO")
    assert rel["a"] == HARUKA["id"] and rel["props"]["evidenceRecordIds"] == [REC] and str(rel["props"]["since"]) == "2027-01-10"
    assert [p["b"] for p in desk.written("EVIDENCED_BY")] == [REC]
    shown = "\n".join(a for argv in screen.calls for a in argv[3:])
    assert "補足メモの呼び方：姉" in shown, "呼び方は、記録の引用から読む"
    _clean(text)
    assert REC not in json.dumps(out.get("errors") or [], ensure_ascii=False)


def test_an_end_alone_on_a_held_record_goes_in_with_the_submit_tool(desk):  # noqa: F811
    desk.record = row(quote=END)
    is_error, text, out = call("submit_proposal", held_args())
    assert not is_error and out["ok"], text
    (chp,) = desk.written("ChangeProposal")
    assert json.loads(chp["props"]["payload"]) == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-10"}
    assert desk.written("Record") == [] and desk.written("RELATED_TO") == []


@pytest.mark.parametrize("record, words", [
    (row(status="Pending"), ("未確定", "先にその記録を承認するか、差し戻す")),
    (None, ("この本人の有効な記録でない",)),
    (row(status="Inactive"), ("この本人の有効な記録でない",)),
    (row(mine=False), ("この本人の有効な記録でない",)),
    (row(quote=MEMO + "と聞いた。"), ("交代の補足メモの一行だけの記録",)),
    (row(quote="キーパーソン：姉（順位 1）"), ("交代の補足メモの一行だけの記録",)),
    (row(certainty="Inference"), ("推測",)),
    (row(provided=True), ("他の機関の書面",)),
])
def test_the_desk_reads_the_held_record_and_says_what_to_do(desk, record, words):  # noqa: F811
    desk.record = record
    is_error, text, out = call("submit_proposal", held_args())
    assert not is_error and not out["ok"] and desk.queries == [], text
    assert any(REC in e and all(w in e for w in words) for e in out["errors"]), out["errors"]
    assert "personChoice" not in out, "窓を出す前に止まる"
    _clean(text)
    assert MEMO not in text and "母から姉へ" not in text, "返事に、引用を入れない"


def test_the_record_is_read_again_after_the_window(desk, monkeypatch):  # noqa: F811
    desk.record = row()
    _, _, out = call("submit_proposal", held_args())
    staff_chooses(monkeypatch, row=desk.row(HARUKA))
    desk.record = row(status="Inactive")   # 窓の間に、記録が取り消された
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and not out["ok"] and desk.queries == [], text
    assert any("この本人の有効な記録でない" in e for e in out["errors"])


TWIN = "二重登録：依頼の記録 fact-1 は既にある記録 %s と同じ内容（sourceHash abcdef012345…）" % REC


def test_a_twin_of_the_memo_record_says_how_to_give_the_handover_again(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(gw, "submit", lambda request, driver, **kw: {"ok": False, "errors": [TWIN]})
    is_error, text, out = call("submit_proposal", _args(new=("Sibling", KIN)))   # 新しい人が次の人：submit_proposal だけで入る道
    assert not is_error and not out["ok"], text
    assert any(REC in e and "evidenceRecordId" in e and "未確定なら、先にその記録を承認するか、差し戻す" in e for e in out["errors"]), out["errors"]
    _, _, out = call("submit_proposal", _args())                                # 既にいる人が次の人：窓の後
    staff_chooses(monkeypatch, row=desk.row(HARUKA))
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and not out["ok"], text
    assert any(REC in e and "evidenceRecordId" in e for e in out["errors"]), out["errors"]
    assert gp.twin_guidance({"changes": []}, [TWIN]) == [], "交代の案でなければ、足さない"
    assert gp.twin_guidance({"changes": [{"kind": "Handover", "quote": MEMO}]}, ["ほかの理由"]) == []


def test_the_tools_say_that_a_held_record_can_carry_a_handover():
    doc = mcp_gate.submit_proposal.__doc__
    for word in ('{"kind": "Handover", "evidenceRecordId": 有効な補足メモの記録の ID}', "次の人を選び間違えて差し戻した後", "quote と facts は書かない",
                 "未確定なら、先にその記録を承認するか差し戻す"):
        assert word in doc, word
