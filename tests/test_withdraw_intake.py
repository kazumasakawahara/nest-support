"""取り消しの案を受付が点検する（正典 v0.17。2027-01-01 河原さん。台帳 G-170。計画 `docs/proposals/2027-01-01-withdraw-plan.md` の 2）。DB を使わない。

案の形：{"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": "NGA-…" | "CPF-…" | "REC-…" | "CHP-…"}]}
- 入れてよい欄は kind と targetId だけ。理由・引用・日付の欄があれば止める（理由は、職員が窓に打つ。Claude は受け取らない）
- 一回に一件。記録・事実・失効の案と一緒には出せない。原文（original）は空
- 根拠の線は結ばない。payload は {}
- 受付の道具は MCPServer を通して呼び、返った文を見る
"""
import pytest

from nest import mcp_gate
from nest.gate import intake
from nest.gate import validate as gv
from tests.test_expire_intake import ACTOR, CLIENT, CODE, CPF, NGA, ORIGINAL, Q1, REC, _Driver, _fact, _submit, desk  # noqa: F401
from tests.test_review_window import call

EXP = "CHP-01EEEEEEEEEEEEEEEEEEEEEEEE"
LABEL = {NGA: "NgAction", CPF: "CarePreference", REC: "Record", EXP: "ChangeProposal"}


def _proposal(changes, **over):
    return dict({"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": changes}, **over)


def _w(target=NGA, **over):
    return dict({"kind": "Withdraw", "targetId": target}, **over)


def _check(p, original=""):
    return intake.check(p, original, actor_staff_id=ACTOR, request_id="req-withdraw")


def _errors(p, original=""):
    rep = _check(p, original)
    assert not rep["ok"] and rep["request"] is None
    return rep["errors"]


@pytest.mark.parametrize("target", sorted(LABEL))
def test_a_withdraw_becomes_a_pending_proposal_tied_to_the_person_and_the_target_alone(target):
    rep = _check(_proposal([_w(target)]))
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    assert req["nodes"] == [{"ref": "change-1", "label": "ChangeProposal", "origin": "AiExtracted",
                             "properties": {"kind": "Withdraw", "targetLabel": LABEL[target], "targetId": target, "payload": "{}"}}]
    assert req["relationships"] == [{"type": "ABOUT", "from": "change-1", "to": {"label": "Client", "id": CLIENT}},
                                    {"type": "TARGETS", "from": "change-1", "to": {"label": LABEL[target], "id": target}}]
    assert gv.validate(req)["ok"], gv.validate(req)["errors"]


@pytest.mark.parametrize("change, word", [
    (_w(reason="別の人の書面だった"), "reason"), (_w(quote="卵を食べさせる"), "quote"), (_w(validTo="2027-01-10"), "validTo"),
    (_w(evidenceRecordId=REC), "evidenceRecordId"), (_w(note="x"), "note"),
    (_w("PER-01AAAAAAAAAAAAAAAAAAAAAAAA"), "targetId"), (_w("NGA-bad"), "targetId"), (_w(None), "targetId"), ({"kind": "Withdraw"}, "targetId"),
    ({"kind": "Handover", "targetId": NGA}, "kind"), ({"targetId": NGA}, "kind"), ("NGA", "オブジェクト")])
def test_a_withdraw_of_the_wrong_shape_is_stopped(change, word):
    assert any(word in e for e in _errors(_proposal([change]))), _errors(_proposal([change]))


def test_the_reason_is_never_taken_from_the_proposal():
    (why,) = [e for e in _errors(_proposal([_w(reason="別の人の書面だった（架空）")])) if "reason" in e]
    assert "窓" in why and "別の人" not in why, "理由は職員が窓に打つ、と案内する。打たれた文は返さない"


def test_one_withdraw_at_a_time_and_nothing_else_with_it():
    assert any("一件" in e for e in _errors(_proposal([_w(NGA), _w(CPF)])))
    both = _proposal([_w(NGA), {"kind": "Expire", "targetId": CPF, "validTo": "2027-01-10", "quote": Q1}], facts=[_fact(Q1)])
    assert any("一緒に" in e for e in _errors(both, ORIGINAL))
    assert any("一緒に" in e for e in _errors(_proposal([_w()], facts=[_fact(Q1)]), ORIGINAL))
    for key, value in (("newPeople", [{"ref": "mother"}]), ("ngActions", [{"action": "x", "riskLevel": "Panic", "quote": Q1}]),
                       ("supportLog", {"quote": Q1})):
        assert any("一緒に" in e and key in e for e in _errors(_proposal([_w()], **{key: value}))), key


def test_a_withdraw_takes_no_original():
    assert any("原文" in e for e in _errors(_proposal([_w()]), "職員の話：この禁忌は取り違えだった（架空）"))


@pytest.mark.parametrize("p", [
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": [_w()]},                       # facts の欄そのものが無い
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": [_w()], "facts": []},          # 空の一覧
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": [_w()], "facts": None, "newPeople": [], "involvements": None}])
def test_the_other_fields_may_be_absent_or_empty(p):
    rep = _check(p)
    assert rep["ok"], rep["errors"]
    assert [n["label"] for n in rep["request"]["nodes"]] == ["ChangeProposal"]


@pytest.mark.parametrize("p", [
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT},                    # changes の欄が無い
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": []},     # 空の案
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": None},
    {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "changes": {}}])
def test_an_empty_proposal_is_stopped_not_broken(p):
    assert _errors(p), "落ちずに、理由を返して止まる"


def test_a_withdraw_is_not_taken_from_a_document_of_another_agency():
    p = _proposal([_w()], documentKind="ProvisionDocument", providerName="架空センター")
    assert _errors(p)


def test_the_proposal_is_written_through_the_gate(monkeypatch):
    p = _proposal([_w(REC)])
    p.pop("clientId")
    out, driver = _submit(p, monkeypatch=monkeypatch)
    assert out["ok"] and out["counts"] == {"ChangeProposal": 1} and out["pending"] == 1, out
    (req,) = driver.gate
    assert req["nodes"][0]["properties"]["kind"] == "Withdraw"


def test_what_the_gate_stops_comes_back_with_the_id_of_the_older_proposal(monkeypatch):
    why = "変更の案 change-1: 対象 %s には、未確定の取り消しの案が既にある（%s）。先にある案を確かめる" % (NGA, EXP)
    out, _ = _submit(_proposal([_w()]), _Driver(gate_errors=[why]), monkeypatch=monkeypatch)
    assert not out["ok"] and out["stage"] == "gate" and EXP in "".join(out["errors"])


# ---- 受付の道具（MCPServer を通して呼び、返った文を見る） ----

def test_the_tool_takes_a_withdraw_and_returns_the_count_and_the_id_alone(desk):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _proposal([_w(REC)])})
    assert not is_error and out["ok"], text
    assert out["counts"] == {"ChangeProposal": 1} and "ChangeProposal 1" in out["summary"] and CODE in out["summary"]
    (req,) = desk.gate
    assert req["nodes"][0]["properties"] == {"kind": "Withdraw", "targetLabel": "Record", "targetId": REC, "payload": "{}"}


def test_the_tool_takes_a_withdraw_without_the_facts_key_and_stops_an_empty_one(desk):
    p = _proposal([_w()])
    p.pop("clientId")
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": p})
    assert not is_error and out["ok"], text
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": {"documentKind": "OwnCaseRecord", "changes": []}})
    assert not is_error and not out["ok"] and out["stage"] == "intake" and len(desk.gate) == 1, text


def test_a_reason_in_the_proposal_reaches_the_desktop_as_a_stop_without_the_words(desk):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "",
                                                   "proposal": _proposal([_w(reason="母の勘違いだった（架空）")])})
    assert not is_error and not out["ok"] and out["stage"] == "intake" and desk.gate == []
    assert "窓" in "".join(out["errors"]) and "勘違い" not in text


def test_the_tool_says_what_a_withdraw_is_and_where_the_reason_goes(desk):
    import asyncio
    from mcp import Client

    async def go():
        async with Client(mcp_gate.server) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    tools = asyncio.run(go())
    for word in ("Withdraw", "取り消し", "事実でなかった", "理由", "一件"):
        assert word in tools["submit_proposal"], word
    for word in ("取り消しの案", "withdraw_reason", "withdrawToken"):
        assert word in tools["review_item"], word
    words = tools["withdraw_reason"]
    for word in ("理由", "受け取らない", "Claude には返らない", "窓", "withdrawn", "同じ書面"):
        assert word in words, word
