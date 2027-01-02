"""失効の案を受付が点検する（2027-01-01 河原さん。台帳 G-167。計画 `docs/proposals/2027-01-01-expire-plan.md` の 2）。DB を使わない。

案に足す形：
  "changes": [{"kind": "Expire", "targetId": "NGA-…" か "CPF-…", "validTo": "YYYY-MM-DD", "quote": "〈根拠の引用〉",
               "evidenceRecordId": "REC-…"（既にある有効な記録を根拠にするときだけ）}]
- (ア) 新しい自分の記録を根拠にする：quote は、同じ案の事実の引用のどれか
- (イ) 既にある有効な記録を根拠にする：quote は、その記録に残っている引用（Record.quote）の中にある文字と一字も違わないこと（全文の一致ではない）。
  原文は出し直させない（事実が一つも無い案でもよい）
- 終わりの日は、根拠の引用に「日」まで書かれた日付か、根拠の記録の聞いた日・出来事の日と一致するときだけ受ける。和暦と月末の換算は、
  今の受付の決まりと同じ。どれにも合わなければ止め、職員の補足メモを原文にして (ア) で出し直すよう案内する
- 根拠が見立て（Inference）だけの失効の案は、禁忌では止め、推奨ケアでは注意を出して通す
- 受付の返事に、事実の文・引用は入れない
"""
import json

import pytest

from nest import connections, egress, mcp_gate
from nest.gate import intake, proposal
from nest.gate import validate as gv
from nest.gate import write as gw
from tests.test_review_window import call

ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
OTHER_CLIENT = "CLI-01HYYYYYYYYYYYYYYYYYYYYYYY"
CODE = "C-7K3M9Q"
NGA = "NGA-01BBBBBBBBBBBBBBBBBBBBBBBB"
CPF = "CPF-01FFFFFFFFFFFFFFFFFFFFFFFF"
REC = "REC-01AAAAAAAAAAAAAAAAAAAAAAAA"
OLDER = "CHP-01CCCCCCCCCCCCCCCCCCCCCCCC"
Q1 = "母から、卵は 2027 年 1 月 10 日の受診の後、もう食べられるようになったと聞いた"
Q2 = "母は、音楽はもう要らないようだと話した"
Q3 = "卵はもう大丈夫だろうと、担当者は考えた"
ORIGINAL = ("架空の面談記録（2027 年 1 月 12 日）\n- %s【伝聞】\n- %s【伝聞】\n- %s【推測】\n" % (Q1, Q2, Q3))
HELD = "2027 年 1 月 10 日の面談。母から、卵はもう食べられるようになったと聞いた（架空）。ほかに変わりは無い。"
PART = "母から、卵はもう食べられるようになったと聞いた"


def _fact(quote, certainty="Hearsay", **over):
    return dict({"quote": quote, "recordKind": "Interview", "certainty": certainty, "informantKind": "Family"}, **over)


def _proposal(changes, facts=None, **over):
    return dict({"documentKind": "OwnCaseRecord", "clientId": CLIENT,
                 "facts": [_fact(Q1), _fact(Q2, heardOn="2027-01-12"), _fact(Q3, "Inference", informantKind="Agency", recordKind="Observation")]
                 if facts is None else facts, "changes": changes}, **over)


def _new(**over):
    """(ア)：同じ案の事実を根拠にする"""
    return dict({"kind": "Expire", "targetId": NGA, "validTo": "2027-01-10", "quote": Q1}, **over)


def _held(**over):
    """(イ)：既にある有効な記録を根拠にする"""
    return dict({"kind": "Expire", "targetId": NGA, "validTo": "2027-01-10", "quote": PART, "evidenceRecordId": REC}, **over)


def _check(p, original=ORIGINAL):
    return intake.check(p, original, actor_staff_id=ACTOR, request_id="req-expire")


def _errors(p, original=ORIGINAL):
    rep = _check(p, original)
    assert not rep["ok"] and rep["request"] is None
    return rep["errors"]


# ---- (ア) 新しい自分の記録を根拠にする ----

def test_a_change_with_a_new_record_becomes_a_pending_proposal_tied_to_the_person_the_target_and_the_record():
    rep = _check(_proposal([_new()]))
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    (node,) = [n for n in req["nodes"] if n["label"] == "ChangeProposal"]
    assert node == {"ref": "change-1", "label": "ChangeProposal", "origin": "AiExtracted",
                    "properties": {"kind": "Expire", "targetLabel": "NgAction", "targetId": NGA, "payload": '{"validTo":"2027-01-10"}'}}
    rels = req["relationships"]
    assert {"type": "ABOUT", "from": "change-1", "to": {"label": "Client", "id": CLIENT}} in rels
    assert {"type": "TARGETS", "from": "change-1", "to": {"label": "NgAction", "id": NGA}} in rels
    assert {"type": "EVIDENCED_BY", "from": "change-1", "to": "fact-1"} in rels
    assert gv.validate(req)["ok"], gv.validate(req)["errors"]
    assert not any("validTo" in json.dumps(n["properties"]) for n in req["nodes"] if n["label"] != "ChangeProposal"), \
        "終わりの日は、変更の案にだけ書く（禁忌を直接書き換える依頼を作らない）"


def test_a_care_preference_is_a_target_too():
    rep = _check(_proposal([_new(targetId=CPF, validTo="2027-01-12", quote=Q2)]))
    assert rep["ok"], rep["errors"]
    (node,) = [n for n in rep["request"]["nodes"] if n["label"] == "ChangeProposal"]
    assert node["properties"]["targetLabel"] == "CarePreference" and node["properties"]["payload"] == '{"validTo":"2027-01-12"}'


@pytest.mark.parametrize("change, word", [
    (_new(kind="Withdraw"), "kind と targetId だけ"), (_new(kind="Handover"), "targetId という項目は無い"),  # v0.17：取り消しの案に、引用・日付は書けない ({k: v for k, v in _new().items() if k != "kind"}, "Expire"),
    (_new(targetId="REC-01AAAAAAAAAAAAAAAAAAAAAAAA"), "targetId"), (_new(targetId="卵の禁忌"), "targetId"),
    (_new(targetId="PER-01AAAAAAAAAAAAAAAAAAAAAAAA"), "targetId"),
    (_new(quote="卵はもう食べられる"), "quote"), (_new(quote=""), "quote"), ({k: v for k, v in _new().items() if k != "quote"}, "quote"),
    (_new(validTo="2027-02-30"), "validTo"), (_new(validTo="もう大丈夫"), "validTo"), (_new(validTo=None), "validTo"),
    ({k: v for k, v in _new().items() if k != "validTo"}, "validTo"),
    (_new(status="Inactive"), "status"), (_new(validFrom="2026-01-01"), "validFrom"), (_new(reason="誤り"), "reason"),
    (_new(certainty="Confirmed"), "certainty"), (_new(targetLabel="NgAction"), "targetLabel"),
    ("卵の禁忌を失効にする", "オブジェクト")])
def test_a_change_of_the_wrong_shape_is_stopped(change, word):
    assert any("changes 1" in e and word in e for e in _errors(_proposal([change]))), _errors(_proposal([change]))


def test_changes_is_a_list_and_one_target_appears_once():
    assert any("changes" in e and "一覧" in e for e in _errors(_proposal({"kind": "Expire"})))
    errors = _errors(_proposal([_new(), _new(validTo="2027-01-12", quote=Q2)]))
    assert any("changes 2" in e and "同じ対象" in e for e in errors), errors


def test_a_change_is_not_taken_from_a_document_of_another_agency():
    p = _proposal([_new()], documentKind="ProvisionDocument", providerName="架空の面談記録")
    rep = intake.check(p, ORIGINAL, actor_staff_id=ACTOR, request_id="r", provider_org_id="ORG-01HPPPPPPPPPPPPPPPPPPPPPP1")
    assert not rep["ok"] and any("changes" in e and "自分の記録" in e for e in rep["errors"]), rep["errors"]


@pytest.mark.parametrize("change", [
    _new(validTo="2027-01-10"),                                                # 引用に「日」まで書かれた日付
    _new(validTo="2027-01-12", quote=Q2)])                                      # 根拠の事実の聞いた日
def test_the_last_day_is_taken_from_the_quote_or_the_dates_of_the_fact(change):
    assert _check(_proposal([change]))["ok"]


def test_the_day_of_the_event_of_the_fact_is_taken_too():
    facts = [_fact(Q2, aboutDate="2027-01-05")]
    assert _check(_proposal([_new(validTo="2027-01-05", quote=Q2)], facts))["ok"]


def test_a_japanese_era_and_the_end_of_a_month_are_converted_as_elsewhere_in_the_intake():
    q = "母から、卵を避けるのは令和 9 年 1 月 10 日まででよいと聞いた"
    rep = _check(_proposal([_new(quote=q)], [_fact(q)]), "架空の記録\n- %s【伝聞】\n" % q)
    assert rep["ok"] and any("令和" in w and "2027-01-10" in w for w in rep["warnings"]), (rep["errors"], rep["warnings"])
    q = "母から、卵を避けるのは 2027 年 1 月末まででよいと聞いた"
    rep = _check(_proposal([_new(quote=q, validTo="2027-01")], [_fact(q)]), "架空の記録\n- %s【伝聞】\n" % q)
    assert rep["ok"], rep["errors"]
    (node,) = [n for n in rep["request"]["nodes"] if n["label"] == "ChangeProposal"]
    assert node["properties"]["payload"] == '{"validTo":"2027-01-31"}' and any("月の末日" in w for w in rep["warnings"])
    errors = _errors(_proposal([_new(quote=q, validTo="2027-01-31")], [_fact(q)]), "架空の記録\n- %s【伝聞】\n" % q)
    assert any("changes 1" in e for e in errors), "Claude が自分で末日を書いたら止まる（今の受付の決まりと同じ）"


@pytest.mark.parametrize("change", [
    _new(validTo="2027-01-11"), _new(validTo="2027-01-12"),                     # 原文の頭にある日（引用にも、事実の日付にも無い）
    _new(validTo="2027-01-10", quote=Q2), _new(validTo="2027-01", quote=Q1)])
def test_a_last_day_that_comes_from_nowhere_is_stopped_with_the_way_to_go_on(change):
    errors = _errors(_proposal([change]))
    (why,) = [e for e in errors if "changes 1" in e]
    for word in ("終わりの日", "引用", "聞いた日", "出来事の日", "補足メモ", "出し直す"):
        assert word in why, (word, why)


def test_a_view_alone_stops_an_ng_action_and_warns_for_a_care_preference():
    facts = [_fact(Q3, "Inference", informantKind="Agency", recordKind="Observation", heardOn="2027-01-12")]
    errors = _errors(_proposal([_new(quote=Q3, validTo="2027-01-12")], facts))
    assert any("changes 1" in e and "見立て" in e and "禁忌" in e for e in errors), errors
    rep = _check(_proposal([_new(targetId=CPF, quote=Q3, validTo="2027-01-12")], facts))
    assert rep["ok"] and any("changes 1" in w and "見立て" in w and "推奨ケア" in w for w in rep["warnings"]), (rep["errors"], rep["warnings"])


# ---- (イ) 既にある有効な記録を根拠にする ----

def test_a_change_on_a_held_record_needs_no_fact_and_no_original():
    p = _proposal([_held()], facts=[])
    rep = _check(p, "")
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    assert [n["label"] for n in req["nodes"]] == ["ChangeProposal"], "記録は作らない（原文は出し直させない）"
    assert {"type": "EVIDENCED_BY", "from": "change-1", "to": {"label": "Record", "id": REC}} in req["relationships"]
    assert rep["changes"] == [{"n": 1, "evidenceRecordId": REC, "quote": PART, "validTo": "2027-01-10", "fromQuote": False}]
    assert gv.validate(req)["ok"], gv.validate(req)["errors"]


def test_without_a_change_the_facts_and_the_original_are_still_needed():
    assert any("事実" in e for e in _errors(_proposal([], facts=[])))
    assert not _check(_proposal([_new()]), "")["ok"], "新しい記録を作る案には、原文が要る"
    assert not _check({"documentKind": "OwnCaseRecord", "clientId": CLIENT, "facts": []}, "")["ok"]


@pytest.mark.parametrize("change, word", [
    (_held(evidenceRecordId="NGA-01BBBBBBBBBBBBBBBBBBBBBBBB"), "evidenceRecordId"), (_held(evidenceRecordId="面談の記録"), "evidenceRecordId"),
    (_held(quote=""), "quote"), (_held(validTo="2027-01"), "validTo")])
def test_a_change_on_a_held_record_of_the_wrong_shape_is_stopped(change, word):
    errors = _errors(_proposal([change], facts=[]), "")
    assert any("changes 1" in e and word in e for e in errors), errors


class _Driver:
    """個人の側の偽物。record は既にある根拠の記録（無ければ None）。gate は、ゲートに届いた依頼"""
    def __init__(self, record="default", gate_errors=None):
        self.record = {"status": "Active", "mine": True, "quote": HELD, "heardOn": None, "aboutDate": None} if record == "default" else record
        self.gate, self.gate_errors = [], gate_errors

    def execute_query(self, query, params=None, **kw):
        if "displayCode: $code" in query:
            return [{"id": CLIENT}], None, None
        if "documentHash" in query:
            return [{"n": 0}], None, None
        if "r.quote AS quote" in query and "recordId: $id" in query:
            assert params == {"id": REC, "clientId": CLIENT}
            return ([self.record] if self.record else []), None, None
        raise AssertionError(query)


def _submit(p, driver=None, original="", monkeypatch=None):
    driver = driver or _Driver()

    def gate(req, d, **kw):
        driver.gate.append(req)
        if driver.gate_errors:
            return {"ok": False, "errors": list(driver.gate_errors), "warnings": [], "ids": {}}
        return {"ok": True, "errors": [], "warnings": [], "ids": {"change-1": "CHP-01DDDDDDDDDDDDDDDDDDDDDDDD"}}
    monkeypatch.setattr(gw, "submit", gate)
    return proposal.submit(driver, ACTOR, CODE, original, p), driver


def test_the_quote_is_a_part_of_what_the_held_record_keeps(monkeypatch):
    out, driver = _submit(_proposal([_held()], facts=[], clientId=None), monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]
    assert out["pending"] == 1 and out["counts"] == {"ChangeProposal": 1} and out["ids"]["change-1"].startswith("CHP-")
    assert len(driver.gate) == 1


@pytest.mark.parametrize("quote", ["母から、卵はもう食べられるようになったと聞いた。", "卵はもう食べられた", "母から卵は食べられるようになったと聞いた",
                                   HELD + "追記"])
def test_a_quote_that_differs_by_one_letter_from_the_held_record_is_stopped(monkeypatch, quote):
    out, driver = _submit(_proposal([_held(quote=quote)], facts=[]), monkeypatch=monkeypatch)
    assert not out["ok"] and out["stage"] == "intake" and driver.gate == []
    (why,) = out["errors"]
    assert "changes 1" in why and REC in why and "一字も違わない" in why and "新しい記録" in why


def test_the_whole_quote_of_the_held_record_passes_too(monkeypatch):
    assert _submit(_proposal([_held(quote=HELD)], facts=[]), monkeypatch=monkeypatch)[0]["ok"]


@pytest.mark.parametrize("record", [None, {"status": "Pending", "mine": True, "quote": HELD, "heardOn": None, "aboutDate": None},
                                    {"status": "Inactive", "mine": True, "quote": HELD, "heardOn": None, "aboutDate": None},
                                    {"status": "Active", "mine": False, "quote": HELD, "heardOn": None, "aboutDate": None}])
def test_the_held_record_must_be_active_and_of_the_same_person(monkeypatch, record):
    out, driver = _submit(_proposal([_held()], facts=[]), _Driver(record), monkeypatch=monkeypatch)
    assert not out["ok"] and out["stage"] == "intake" and driver.gate == []
    assert any("changes 1" in e and REC in e and "有効な記録" in e for e in out["errors"]), out["errors"]


@pytest.mark.parametrize("record, change", [
    ({"heardOn": "2027-01-12"}, _held(quote="ほかに変わりは無い", validTo="2027-01-12")),          # 記録の聞いた日
    ({"aboutDate": "2027-01-05"}, _held(quote="ほかに変わりは無い", validTo="2027-01-05")),        # 記録の出来事の日
    ({}, _held(quote="2027 年 1 月 10 日の面談。" + PART))])                                       # 案の引用に日付
def test_the_last_day_of_a_held_record_comes_from_its_quote_or_its_dates(monkeypatch, record, change):
    base = {"status": "Active", "mine": True, "quote": HELD, "heardOn": None, "aboutDate": None}
    out, _ = _submit(_proposal([change], facts=[]), _Driver(dict(base, **record)), monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]


def test_a_last_day_that_the_held_record_does_not_hold_is_stopped_with_the_way_to_go_on(monkeypatch):
    out, driver = _submit(_proposal([_held(quote="ほかに変わりは無い", validTo="2027-01-14")], facts=[]), monkeypatch=monkeypatch)
    assert not out["ok"] and driver.gate == []
    (why,) = out["errors"]
    for word in ("changes 1", "終わりの日", "引用", "聞いた日", "出来事の日", "補足メモ", "出し直す"):
        assert word in why, (word, why)


def test_what_the_gate_stops_comes_back_with_the_id_of_the_older_proposal(monkeypatch):
    why = "変更の案 change-1: 対象 %s には、未確定の失効の案が既にある（%s）。先にある案を確かめてから出し直す" % (NGA, OLDER)
    out, _ = _submit(_proposal([_held()], facts=[]), _Driver(gate_errors=[why]), monkeypatch=monkeypatch)
    assert not out["ok"] and out["stage"] == "gate" and OLDER in "".join(out["errors"])


# ---- 受付の道具（MCPServer を通して呼び、返った文を見る） ----

class _Opened:
    def __init__(self, driver):
        self.driver = driver

    def __enter__(self):
        return self.driver

    def __exit__(self, *a):
        return False


@pytest.fixture
def desk(monkeypatch):
    driver = _Driver()
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: _Opened(driver))
    monkeypatch.setattr(connections, "resource_target", lambda: "public")
    monkeypatch.setattr(mcp_gate.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", ACTOR)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))

    def gate(req, d, **kw):
        driver.gate.append(req)
        return {"ok": True, "errors": [], "warnings": [], "ids": {"change-1": "CHP-01DDDDDDDDDDDDDDDDDDDDDDDD"}}
    monkeypatch.setattr(gw, "submit", gate)
    return driver


def test_the_tool_takes_a_change_without_opening_the_resource_db_and_returns_no_words_of_the_record(desk):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _proposal([_held()], facts=[])})
    assert not is_error and out["ok"], text
    assert out["counts"] == {"ChangeProposal": 1} and out["ids"] == {"change-1": "CHP-01DDDDDDDDDDDDDDDDDDDDDDDD"}
    assert "ChangeProposal 1" in out["summary"] and CODE in out["summary"]
    for word in ("卵", "母", "面談"):
        assert word not in text, word


def test_the_tool_says_what_a_change_is_and_that_approval_changes_the_target(desk):
    import asyncio
    from mcp import Client

    async def go():
        async with Client(mcp_gate.server) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    words = asyncio.run(go())["submit_proposal"]
    for word in ("changes", "失効", "CHP-", "終わりの日", "承認"):
        assert word in words, word


def test_a_stopped_change_reaches_the_desktop_with_the_reason_and_without_the_quote(desk):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _proposal([_held(quote="卵はもう食べられた")], facts=[])})
    assert not is_error and not out["ok"] and out["stage"] == "intake" and desk.gate == []
    assert "一字も違わない" in "".join(out["errors"]) and "卵" not in text


# ---- facts の欄そのものが無い案（2027-01-01 河原さん。af06130 を Mac で流して見つかった。台帳 G-168） ----
# 前の試験は、どれも facts に空の一覧（[]）を書いていたので、欄が無い案で依頼を組み立てる所が落ちるのを見つけられなかった

def _no_facts(changes):
    p = _proposal(changes)
    del p["facts"]
    return p


def test_a_change_on_a_held_record_passes_the_intake_without_the_facts_key():
    rep = _check(_no_facts([_held()]), "")
    assert rep["ok"], rep["errors"]
    assert [n["label"] for n in rep["request"]["nodes"]] == ["ChangeProposal"]
    assert gv.validate(rep["request"])["ok"]


def test_a_change_on_a_held_record_is_written_without_the_facts_key(monkeypatch):
    p = _no_facts([_held()])
    p.pop("clientId")
    out, driver = _submit(p, monkeypatch=monkeypatch)
    assert out["ok"] and out["counts"] == {"ChangeProposal": 1} and len(driver.gate) == 1, out


def test_the_tool_takes_a_change_without_the_facts_key(desk):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _no_facts([_held()])})
    assert not is_error and out["ok"] and out["counts"] == {"ChangeProposal": 1}, text


def test_without_the_facts_key_and_without_a_held_record_the_proposal_is_stopped_not_broken():
    rep = _check(_no_facts([_new()]))
    assert not rep["ok"] and rep["errors"], "落ちずに、理由を返して止まる"


# ---- 引用に、違う日付が二つ以上ある（終わりの日の取り違え。2027-01-01 河原さん。台帳 G-168） ----

TWO = "2026年12月20日の受診で、卵の制限は2027年3月31日まで続けるように言われた"
TWO_END = "2026年12月20日の受診で、卵の制限は2027年3月末まで続けるように言われた"
ONE_TWICE = "2026年12月20日の受診。2026/12/20 に、卵の制限は終わったと言われた"
MIXED = "ほかの日の話。%s。" % TWO


def _two_dates(warnings):
    return [w for w in warnings if "日付が二つ以上" in w]


@pytest.mark.parametrize("quote, day", [(TWO, "2026-12-20"), (TWO, "2027-03-31"), (TWO_END, "2026-12-20"), (TWO_END, "2027-03")])  # 月末は、今の受付の決まりどおり年月で書く
def test_a_quote_with_two_different_dates_passes_with_a_warning_that_holds_no_date_and_no_fact(quote, day):
    rep = _check(_proposal([_new(quote=quote, validTo=day)], [_fact(quote)]), "架空の面談記録\n- %s【伝聞】\n" % quote)
    assert rep["ok"], rep["errors"]
    (warning,) = _two_dates(rep["warnings"])
    for word in ("changes 1", "職員に確かめる", "受診した日・聞いた日を、終わりの日と取り違えない"):
        assert word in warning, warning
    for word in ("2026", "2027", "12", "20", "31", "卵", "受診で"):
        assert word not in warning.replace("changes 1", ""), "注意に、日付と事実の文を入れない（%s）" % word


@pytest.mark.parametrize("quote, day", [(Q1, "2027-01-10"), (ONE_TWICE, "2026-12-20")])
def test_a_quote_with_one_date_has_no_such_warning(quote, day):
    rep = _check(_proposal([_new(quote=quote, validTo=day)], [_fact(quote)]), "架空の面談記録\n- %s【伝聞】\n" % quote)
    assert rep["ok"] and _two_dates(rep["warnings"]) == [], (rep["errors"], rep["warnings"])


def test_the_days_of_a_quote_are_listed_once_each_in_order():
    assert intake.quote_days(TWO) == ["2026-12-20", "2027-03-31"] and intake.quote_days(TWO_END) == ["2026-12-20", "2027-03-31"]
    assert intake.quote_days(ONE_TWICE) == ["2026-12-20"] and intake.quote_days("日付の無い文") == [] and intake.quote_days(None) == []


@pytest.mark.parametrize("part", [TWO, "卵の制限は2027年3月31日まで続けるように言われた"])
def test_a_held_record_whose_quote_has_two_dates_passes_with_the_same_warning(monkeypatch, part):
    """(イ)：終わりの日は記録の引用の全体から探す（台帳 G-167 (b)）ので、注意も記録の引用の全体で見る"""
    record = {"status": "Active", "mine": True, "quote": MIXED, "heardOn": None, "aboutDate": None}
    out, driver = _submit(_no_facts([_held(quote=part, validTo="2026-12-20")]), _Driver(record), monkeypatch=monkeypatch)
    assert out["ok"] and len(driver.gate) == 1, out["errors"]
    (warning,) = _two_dates(out["warnings"])
    assert "changes 1" in warning and "2026" not in warning and "卵" not in warning


def test_a_held_record_with_one_date_has_no_such_warning(monkeypatch):
    record = {"status": "Active", "mine": True, "quote": "2027 年 1 月 10 日の面談。" + HELD, "heardOn": None, "aboutDate": None}
    out, _ = _submit(_no_facts([_held()]), _Driver(record), monkeypatch=monkeypatch)
    assert out["ok"] and _two_dates(out["warnings"]) == []


def test_the_warning_reaches_the_desktop_without_the_dates_and_the_words(desk):
    desk.record = {"status": "Active", "mine": True, "quote": MIXED, "heardOn": None, "aboutDate": None}
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _no_facts([_held(quote=TWO, validTo="2026-12-20")])})
    assert not is_error and out["ok"] and len(_two_dates(out["warnings"])) == 1, text
    for word in ("2026-12-20", "2027-03-31", "2026年", "卵", "受診で"):
        assert word not in text, word
