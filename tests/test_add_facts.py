"""承認済みの記録を根拠に、事実だけを足す（2027-01-01 河原さん。台帳 G-144・G-145・G-172・G-173。
計画 `docs/proposals/2027-01-01-add-facts-plan.md`）。DB を使わない。

案の形：事実を書く八つの欄（禁忌・推奨ケア・手帳と受給者証・診断・希望・親の役割・年金と手当・生活歴）の一件ずつに、
任意の欄 evidenceRecordId（既にある有効な記録の ID）。あれば、quote はその記録に残っている引用の中にある文字と一字も違わないこと。
- 足した事実は未確定で入り、根拠の線は既にある記録に結ぶ。新しい記録は作らない。提供元の線には触れない
- 既にある記録だけを根拠にする案は、事実（facts）も原文も要らない
- 入口の点検：形・数字（指した部分と比べる）・日付（指した部分に「日」まで）。受付：記録が有効でこの本人のものか・引用・日付の行。
  ゲート：記録が有効でこの本人のものか・推測だけの禁忌・二重の登録
- 二重の登録（同じ記録・同じ種類・同じ事実の文）：未確定・有効・失効は止める。取り消した・差し戻したものは注意で通す。
  禁忌の文が同じで危険度だけ違うときは注意で通す（古いほうは、承認の後に取り消す）。種類が Other の手帳・手当は注意で通す
- 止める・注意の文に、事実の文・引用・理由を入れない（ID と日付だけ）
"""
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from nest import connections, egress, mcp_gate
from nest.gate import intake, proposal
from nest.gate import review_window as rw
from nest.gate import write as gw
from tests.test_review_window import call

REPO = Path(__file__).resolve().parents[1]

NOW = dt.datetime(2027, 1, 1, 10, 0, tzinfo=dt.timezone.utc)  # 日本の日付は 2027-01-01
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CODE = "C-7K3M9Q"
REC = "REC-01AAAAAAAAAAAAAAAAAAAAAAAA"
REC2 = "REC-01BBBBBBBBBBBBBBBBBBBBBBBB"
NGA_OLD = "NGA-01CCCCCCCCCCCCCCCCCCCCCCCC"
CRT_OLD = "CRT-01DDDDDDDDDDDDDDDDDDDDDDDD"
HELD = ("母によると、そばを食べると息が苦しくなる（架空）。大きな音が苦手で、耳をふさぐ。"
        "療育手帳は B2 で、2026 年 4 月 1 日に交付された。\n診断は自閉スペクトラム症。毎朝、母が服薬を見ている。"
        "障害基礎年金を受けている。小学校のころ、転校が 2 回あった。家で暮らし続けたいと本人は言う。")
PART = "そばを食べると息が苦しくなる"
NEW_Q = "母から、牛乳でおなかをこわすと聞いた"
ORIGINAL = "架空の面談記録（2027 年 1 月 1 日）\n- %s【伝聞】\n" % NEW_Q

NG = {"evidenceRecordId": REC, "quote": PART, "action": "そばを食べさせる", "riskLevel": "LifeThreatening", "reason": "息が苦しくなる"}
EIGHT = {
    "ngActions": ("NgAction", "MUST_AVOID", NG),
    "carePreferences": ("CarePreference", "REQUIRES", {"evidenceRecordId": REC, "quote": "大きな音が苦手で、耳をふさぐ",
                                                       "category": "音", "instruction": "大きな音を避ける"}),
    "certificates": ("Certificate", "HAS_CERTIFICATE", {"evidenceRecordId": REC, "quote": "療育手帳は B2 で、2026 年 4 月 1 日に交付された",
                                                        "type": "IntellectualDisabilityHandbook", "grade": "B2", "issuedDate": "2026-04-01"}),
    "conditions": ("Condition", "HAS_CONDITION", {"evidenceRecordId": REC, "quote": "診断は自閉スペクトラム症", "name": "自閉スペクトラム症"}),
    "wishes": ("Wish", "HAS_WISH", {"evidenceRecordId": REC, "quote": "家で暮らし続けたいと本人は言う", "content": "家で暮らし続けたい"}),
    "careRoles": ("CareRole", "ROLE_FOR", {"evidenceRecordId": REC, "quote": "毎朝、母が服薬を見ている", "name": "服薬の見守り", "frequency": "毎朝"}),
    "publicAssistances": ("PublicAssistance", "RECEIVES", {"evidenceRecordId": REC, "quote": "障害基礎年金を受けている",
                                                           "type": "DisabilityBasicPension"}),
    "lifeHistories": ("LifeHistory", "HAS_HISTORY", {"evidenceRecordId": REC, "quote": "小学校のころ、転校が 2 回あった",
                                                     "episode": "転校が 2 回あった", "era": "小学校のころ"}),
}


def _p(**fields):
    return dict({"documentKind": "OwnCaseRecord", "clientId": CLIENT}, **fields)


def _check(p, original=""):
    return intake.check(p, original, actor_staff_id=ACTOR, request_id="req-add")


def _errors(p, original=""):
    rep = _check(p, original)
    assert not rep["ok"] and rep["request"] is None, rep
    return rep["errors"]


def _new_fact(**over):
    return dict({"quote": NEW_Q, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}, **over)


# ---- 入口の点検：形 ----

@pytest.mark.parametrize("key", sorted(EIGHT))
def test_each_of_the_eight_fields_takes_a_fact_on_a_held_record(key):
    label, tie, item = EIGHT[key]
    rep = _check(_p(**{key: [item]}))
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    (node,) = req["nodes"]
    assert node["label"] == label and node["origin"] == "AiExtracted", "事実だけ。新しい記録は作らない"
    assert "evidenceRecordId" not in node["properties"] and "quote" not in node["properties"]
    evidence = [r for r in req["relationships"] if r["type"] == "EVIDENCED_BY"]
    assert evidence == [{"type": "EVIDENCED_BY", "from": node["ref"], "to": {"label": "Record", "id": REC}}]
    assert [r["type"] for r in req["relationships"]].count(tie) == 1
    assert not any(r["type"] == "PROVIDED_BY" for r in req["relationships"]), "提供元の線には触れない"
    (held,) = rep["heldFacts"]
    assert held["label"] == label and held["evidenceRecordId"] == REC and held["quote"] == item["quote"] and held["where"] == "%s 1" % key


def test_the_month_end_in_the_part_is_turned_into_the_last_day():
    item = {"evidenceRecordId": REC, "quote": "受給者証は 2027 年 3 月末まで", "type": "DisabilityServiceRecipientCertificate",
            "nextRenewalDate": "2027-03"}
    rep = _check(_p(certificates=[item]))
    assert rep["ok"], rep["errors"]
    assert rep["request"]["nodes"][0]["properties"]["nextRenewalDate"] == "2027-03-31"
    assert rep["heldFacts"][0]["dates"] == {"nextRenewalDate": "2027-03"}, "受付は、案に書かれたままの値を、記録の引用の行と照らす"


def _no_facts(**fields):
    p = _p(**fields)
    assert "facts" not in p
    return p


@pytest.mark.parametrize("p, original", [
    (_no_facts(ngActions=[NG]), ""),                        # 欄そのものが無い
    (_p(facts=[], ngActions=[NG]), ""),                     # 欄が空
    (_p(facts=None, ngActions=[NG]), ""),
    (_no_facts(ngActions=[NG]), "   \n"),                   # 原文が空白だけ
    (_no_facts(ngActions=[NG], carePreferences=[], changes=[]), "")])
def test_a_proposal_on_held_records_alone_needs_no_fact_and_no_original(p, original):
    rep = _check(p, original)
    assert rep["ok"], rep["errors"]
    assert [n["label"] for n in rep["request"]["nodes"]] == ["NgAction"]


@pytest.mark.parametrize("p", [
    _no_facts(),                                            # 何も無い
    _no_facts(ngActions=[], carePreferences=[]),            # 事実の欄がどれも空
    _p(facts=[], ngActions=[]),
    _no_facts(ngActions=[{k: v for k, v in NG.items() if k != "evidenceRecordId"}]),    # 既にある記録を指していないのに、事実が無い
    _no_facts(ngActions=[NG, {k: v for k, v in NG.items() if k != "evidenceRecordId"}])])
def test_a_proposal_without_facts_and_without_a_held_record_is_still_stopped(p):
    assert not _check(p, "")["ok"]


@pytest.mark.parametrize("item, word", [
    (dict(NG, evidenceRecordId="NGA-01BBBBBBBBBBBBBBBBBBBBBBBB"), "evidenceRecordId"),
    (dict(NG, evidenceRecordId=""), "evidenceRecordId"),
    (dict(NG, evidenceRecordId=12), "evidenceRecordId"),
    (dict(NG, quote=""), "quote"),
    (dict(NG, quote="  "), "quote"),
    ({k: v for k, v in NG.items() if k != "quote"}, "quote"),
    (dict(NG, recordId=REC), "recordId"),
    (dict(NG, certainty="Hearsay"), "certainty"),
    (dict(NG, priority="High"), "priority"),
    (dict(NG, validTo="2027-01-01"), "validTo"),
    (dict(NG, reason="3 回、息が苦しくなった"), "数字"),
    (dict(NG, action="そばを 2 口食べさせる"), "数字")])
def test_a_fact_on_a_held_record_of_the_wrong_shape_is_stopped(item, word):
    errors = _errors(_p(ngActions=[item]))
    assert any("ngActions 1" in e and word in e for e in errors), errors


def test_an_empty_evidence_record_id_and_an_unknown_risk_level_are_stopped():
    assert not _check(_p(ngActions=[dict(NG, evidenceRecordId=None)]))["ok"]
    rep = _check(_p(ngActions=[dict(NG, riskLevel="High")]))  # 危険度の値は、今までどおりゲートの検証が止める
    out = gw.submit(rep["request"], _World(), now=NOW)
    assert not out["ok"] and any("riskLevel" in e for e in out["errors"]), out["errors"]


def test_the_digits_are_compared_with_the_part_and_not_with_the_whole_record():
    """記録の引用の全体には 2026・4・1 があるが、指した部分に無い数字は足さない"""
    item = dict(EIGHT["certificates"][2], quote="療育手帳は B2 で", issuedDate="2026-04-01")
    errors = _errors(_p(certificates=[item]))
    assert any("certificates 1" in e and "issuedDate" in e for e in errors), errors


def test_a_wrong_enum_value_and_a_missing_required_field_are_stopped_as_before():
    cert = EIGHT["certificates"][2]
    assert any("type" in e for e in _errors(_p(certificates=[dict(cert, type="療育手帳")])))
    assert any("必須の name" in e for e in _errors(_p(conditions=[{"evidenceRecordId": REC, "quote": "診断は自閉スペクトラム症"}])))


@pytest.mark.parametrize("fields, word", [
    ({"involvements": [{"evidenceRecordId": REC, "quote": "架空後見センターが後見人", "orgName": "架空後見センター", "kind": "Guardianship",
                        "guardianshipType": "VoluntaryGuardianshipContracted"}]}, "後から足せない"),
    ({"involvements": [{"evidenceRecordId": REC, "quote": "架空後見センターと任意代理の契約", "orgName": "架空後見センター",
                        "kind": "AgencyContract"}]}, "後から足せない"),
    ({"supportLog": {"evidenceRecordId": REC, "quote": PART, "date": "2027-01-01", "situation": "自宅で"}}, "evidenceRecordId"),
    ({"newPeople": [{"ref": "mother", "relation": {"kind": "Parent", "quote": "母から聞いた", "evidenceRecordId": REC,
                                                   "certainty": "Hearsay"}}]}, "certainty")])
def test_guardianship_the_support_log_and_a_relation_with_its_own_certainty_cannot_be_added_on_a_held_record(fields, word):
    """続柄と関わりは、既にある記録を根拠に足せるようになった（台帳 G-182）。今も足せない形：後見・任意代理の関わり、面接記録、
    確度を案に書いた続柄（確度は記録から写す）。"""
    errors = _errors(_p(ngActions=[NG], **fields))
    assert any(word in e for e in errors), errors


def test_a_provision_document_cannot_carry_a_fact_on_a_held_record():
    original = "架空の情報提供書\n提供元：架空のつばさ作業所\n- 昼食は完食している【確認済み】\n"
    p = {"documentKind": "ProvisionDocument", "providerName": "架空のつばさ作業所", "clientId": CLIENT,
         "facts": [{"quote": "昼食は完食している", "recordKind": "Document", "certainty": "Hearsay", "providerCertainty": "Confirmed",
                    "informantKind": "DocumentOnly"}], "ngActions": [NG]}
    rep = intake.check(p, original, actor_staff_id=ACTOR, request_id="req", provider_org_id="ORG-0123456789ABCDEFGHJKMNPQRS")
    assert not rep["ok"]
    assert any("ngActions 1" in e and "OwnCaseRecord" in e for e in rep["errors"]), rep["errors"]


def test_a_withdrawal_cannot_come_with_a_fact_on_a_held_record():
    errors = _errors(_p(ngActions=[NG], changes=[{"kind": "Withdraw", "targetId": NGA_OLD}]))
    assert any("ngActions" in e and "一緒に出せない" in e for e in errors), errors


def test_one_proposal_can_mix_facts_from_a_new_record_and_from_a_held_record():
    new = {"quote": NEW_Q, "action": "牛乳を飲ませる", "riskLevel": "Discomfort"}
    rep = _check(_p(facts=[_new_fact()], ngActions=[new, NG]), ORIGINAL)
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    assert sorted(n["label"] for n in req["nodes"]) == ["NgAction", "NgAction", "Record"]
    ends = {r["from"]: r["to"] for r in req["relationships"] if r["type"] == "EVIDENCED_BY"}
    assert ends == {"ngAction-1": "fact-1", "ngAction-2": {"label": "Record", "id": REC}}
    assert [h["where"] for h in rep["heldFacts"]] == ["ngActions 2"], "受付が記録と照らすのは、既にある記録を指したものだけ"


def test_an_expire_change_and_a_fact_can_both_point_at_held_records():
    change = {"kind": "Expire", "targetId": NGA_OLD, "validTo": "2027-01-01", "quote": "2027 年 1 月 1 日から食べられる", "evidenceRecordId": REC2}
    rep = _check(_no_facts(ngActions=[NG], changes=[change]))
    assert rep["ok"], rep["errors"]
    assert len(rep["changes"]) == 1 and len(rep["heldFacts"]) == 1


# ---- 受付：記録と照らす（偽の DB） ----

class _World:
    """個人の側の偽物。records は既にある記録、facts は本人に既にある事実（二重の登録の比べる相手）。"""
    def __init__(self, records="default", facts=(), role="Staff"):
        self.records = {REC: _record()} if records == "default" else records
        self.facts, self.role, self.queries, self.gate = list(facts), role, [], []

    # 受付が読む
    def execute_query(self, query, params=None, **kw):
        if "displayCode: $code" in query:
            return [{"id": CLIENT}], None, None
        if "documentHash" in query:
            return [{"n": 0}], None, None
        if "r.quote AS quote" in query and "recordId: $id" in query:
            assert params["clientId"] == CLIENT
            row = self.records.get(params["id"])
            return ([row] if row else []), None, None
        raise AssertionError(query)

    # ゲートが読み書きする
    def run(self, query, **p):
        self.queries.append((query, p))
        if "MATCH (s:Staff {staffId: $id})" in query:
            return [{"status": "Active", "role": self.role}]
        if "AS sameRecord" in query:
            return [dict({k: v for k, v in f.items() if k not in ("label", "records")}, sameRecord=p["record"] in f["records"])
                    for f in self.facts if "(f:%s)" % f["label"] in query]
        if "AS heardOn" in query and "r.status AS status" in query:
            row = self.records.get(p["id"])
            return [row] if row else []
        if "RETURN count(n) AS n" in query:
            return [{"n": 1}]
        if "CREATE (a)-[r:" in query:
            return [{"n": 1}]
        return []

    def session(self, **kw):
        world = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute_write(self, fn, *args):
                return fn(world, *args)
        return S()


def _record(**over):
    return dict({"status": "Active", "mine": True, "quote": HELD, "certainty": "Hearsay", "heardOn": None, "aboutDate": None}, **over)


def _old(label="NgAction", fact_id=NGA_OLD, status="Active", records=(REC,), valid_to=None, ended=(), ended_at=None, **props):
    base = {"NgAction": {"action": "そばを食べさせる", "riskLevel": "LifeThreatening", "reason": "息が苦しくなる"},
            "Certificate": {"type": "IntellectualDisabilityHandbook", "grade": "B2", "issuedDate": "2026-04-01"}}[label]
    return {"label": label, "id": fact_id, "status": status, "validTo": valid_to, "props": dict(base, **props),
            "records": list(records), "ended": list(ended), "endedAt": ended_at}


def _created(world, what):
    return [(q, p) for q, p in world.queries if q.startswith("CREATE (n:%s)" % what) or ("-[r:%s]->" % what) in q]


def _submit(p, world=None, original=""):
    """受付からゲートまで、本物の部品を通す（DB だけが偽物）"""
    world = world or _World()
    original_submit = gw.submit
    out = proposal.submit(world, ACTOR, CODE, original, p)
    assert gw.submit is original_submit
    return out, world


def test_a_missed_ng_action_is_added_to_a_held_record_as_pending():
    out, world = _submit(_no_facts(ngActions=[NG]))
    assert out["ok"], out
    assert out["pending"] == 1 and out["counts"] == {"NgAction": 1}
    (made,) = _created(world, "NgAction")
    assert made[1]["props"]["status"] == "Pending" and made[1]["props"]["origin"] == "AiExtracted"
    assert not _created(world, "Record"), "新しい記録は作らない"
    (line,) = _created(world, "EVIDENCED_BY")
    assert line[1]["b"] == REC and line[1]["props"]["linkedBy"] == ACTOR
    assert not _created(world, "PROVIDED_BY")
    assert PART not in json.dumps(out, ensure_ascii=False) and "そば" not in json.dumps(out, ensure_ascii=False)


@pytest.mark.parametrize("records", [{}, {REC: _record(status="Pending")}, {REC: _record(status="Inactive")}, {REC: _record(mine=False)}])
def test_the_held_record_must_be_an_active_record_of_this_person(records):
    out, world = _submit(_no_facts(ngActions=[NG]), _World(records=records))
    assert not out["ok"] and out["stage"] == "intake", out
    assert any("ngActions 1" in e and REC in e and "有効な記録でない" in e for e in out["errors"]), out["errors"]
    assert not world.queries, "ゲートに届く前に止まる"


@pytest.mark.parametrize("quote", ["そばを食べると息が苦しくなる。", "そばを食べると 息が苦しくなる", "そばを食べると息が苦しい", "そばを食べると息が苦しくなる（架空）。大きな音が苦手で 、"])
def test_a_quote_that_differs_by_one_letter_from_the_held_record_is_stopped(quote):
    if quote.endswith("。") and quote in HELD:
        pytest.skip("記録にそのままある")
    out, world = _submit(_no_facts(ngActions=[dict(NG, quote=quote)]))
    assert not out["ok"] and out["stage"] == "intake", out
    assert any("ngActions 1" in e and "引用の中に無い" in e for e in out["errors"]), out["errors"]
    assert "そば" not in "".join(out["errors"]) and not world.queries


def test_the_whole_quote_of_the_held_record_passes_too():
    out, _ = _submit(_no_facts(ngActions=[dict(NG, quote=HELD, reason=None) | {"reason": "息が苦しくなる"}]))
    assert out["ok"], out


def test_a_date_must_stand_in_one_line_of_the_held_record():
    """指した部分には日付がひと続きであるが、記録の引用では行をまたぐ（別の事柄のことがある）"""
    held = "療育手帳は B2。交付は 2026 年\n4 月 1 日に交付された（別の書類）。"
    item = {"evidenceRecordId": REC, "quote": "2026 年\n4 月 1 日に交付された", "type": "IntellectualDisabilityHandbook", "issuedDate": "2026-04-01"}
    out, world = _submit(_no_facts(certificates=[item]), _World(records={REC: _record(quote=held)}))
    assert not out["ok"] and out["stage"] == "intake", out
    assert any("certificates 1" in e and "issuedDate" in e and "行をまたいで" in e for e in out["errors"]), out["errors"]


def test_a_date_in_one_line_of_the_held_record_passes():
    out, world = _submit(_no_facts(certificates=[EIGHT["certificates"][2]]))
    assert out["ok"], out
    (made,) = _created(world, "Certificate")
    assert str(made[1]["props"]["issuedDate"]) == "2026-04-01"


# ---- ゲート：推測だけの禁忌、二重の登録 ----

def test_a_view_alone_cannot_make_an_ng_action_and_makes_a_care_preference_with_a_warning():
    view = {REC: _record(certainty="Inference")}
    out, world = _submit(_no_facts(ngActions=[NG]), _World(records=view))
    assert not out["ok"] and out["stage"] == "gate", out
    assert any("推測" in e and "禁忌は作らない" in e for e in out["errors"]), out["errors"]
    assert not _created(world, "NgAction")
    out, world = _submit(_no_facts(carePreferences=[EIGHT["carePreferences"][2]]), _World(records=view))
    assert out["ok"], out
    assert any("推測" in w for w in out["warnings"]), out["warnings"]


def _gate(world, fields=None):
    """受付を通らずに、ゲートに依頼を直接出す"""
    req = _check(_no_facts(**(fields or {"ngActions": [NG]})))["request"]
    return gw.submit(req, world, now=NOW)


@pytest.mark.parametrize("records, word", [
    ({}, "有効な記録でない"), ({REC: _record(status="Pending")}, "有効な記録でない"), ({REC: _record(status="Inactive")}, "有効な記録でない"),
    ({REC: _record(mine=False)}, "有効な記録でない"), ({REC: _record(certainty="Inference")}, "禁忌は作らない")])
def test_the_gate_itself_stops_what_the_reception_stops(records, word):
    world = _World(records=records)
    out = _gate(world)
    assert not out["ok"] and any(word in e for e in out["errors"]), out["errors"]
    assert not _created(world, "NgAction") and not _created(world, "EVIDENCED_BY")


@pytest.mark.parametrize("old, word", [
    (_old(status="Pending"), "未確定"),
    (_old(status="Active"), "有効"),
    (_old(status="Active", action="そばを 食べさせる\n"), "有効"),                     # 空白と改行を除いて比べる
    (_old(status="Active", reason="別の書き方の理由"), "有効"),                          # 危険度が同じなら、同じ禁忌
    (_old(status="Active", valid_to="2026-12-31"), "失効"),
    (_old(status="Active", valid_to="2026-12-31", riskLevel="Panic"), "失効")])           # 失効は、危険度が違っても止める
def test_the_same_fact_on_the_same_record_is_stopped_with_its_id(old, word):
    world = _World(facts=[old])
    out = _gate(world)
    assert not out["ok"], out
    (why,) = out["errors"]
    assert NGA_OLD in why and REC in why and word in why, why
    assert "そば" not in why and "息" not in why, "事実の文を入れない"
    assert not _created(world, "NgAction")


def test_an_expired_twin_tells_the_two_ways_to_go_on():
    (why,) = _gate(_World(facts=[_old(valid_to="2026-12-31")]))["errors"]
    assert "失効の案を取り消す" in why and "新しい記録" in why, why


def test_the_last_day_itself_is_still_valid():
    (why,) = _gate(_World(facts=[_old(valid_to="2027-01-01")]))["errors"]
    assert "有効" in why and "失効の案を取り消す" not in why, why


@pytest.mark.parametrize("old, word", [
    (_old(status="Inactive", ended=["Inactivate"], ended_at=dt.datetime(2027, 1, 1, 9, 0, tzinfo=dt.timezone.utc)), "取り消した"),
    (_old(status="Inactive", ended=["Reject"], ended_at=dt.datetime(2026, 12, 31, 20, 0, tzinfo=dt.timezone.utc)), "差し戻した"),
    (_old(status="Inactive"), "無効")])
def test_a_withdrawn_or_rejected_twin_passes_with_a_warning_that_holds_no_reason(old, word):
    world = _World(facts=[old])
    out = _gate(world)
    assert out["ok"], out["errors"]
    (note,) = out["warnings"]
    assert NGA_OLD in note and word in note and "窓" in note, note
    assert "そば" not in note and "理由：" not in note
    assert len(_created(world, "NgAction")) == 1


def test_the_day_of_a_withdrawal_is_the_japanese_day():
    old = _old(status="Inactive", ended=["Inactivate"], ended_at=dt.datetime(2026, 12, 31, 15, 30, tzinfo=dt.timezone.utc))
    (note,) = _gate(_World(facts=[old]))["warnings"]
    assert "2027-01-01" in note, note


@pytest.mark.parametrize("status, after", [("Pending", "差し戻す"), ("Active", "取り消す")])
def test_the_same_ng_action_with_another_risk_level_passes_with_a_warning(status, after):
    """止めると、正しい危険度のものを入れる前に古いほうを取り消すことになり、その間、緊急時に出ない（2027-01-01 河原さん）"""
    world = _World(facts=[_old(status=status, riskLevel="Discomfort")])
    out = _gate(world)
    assert out["ok"], out["errors"]
    (note,) = out["warnings"]
    assert NGA_OLD in note and "危険度の違う" in note and "承認の後に、古いほうを%s" % after in note, note  # 未確定は差し戻す（台帳 G-174）
    assert "Discomfort" not in note and "そば" not in note
    assert len(_created(world, "NgAction")) == 1


def test_the_same_fact_on_another_record_is_a_warning_with_its_id():
    world = _World(facts=[_old(records=(REC2,))])
    out = _gate(world)
    assert out["ok"], out["errors"]
    (note,) = out["warnings"]
    assert NGA_OLD in note and "別の記録" in note, note


def test_another_fact_on_the_same_record_is_not_a_twin():
    out = _gate(_World(facts=[_old(action="卵を食べさせる")]))
    assert out["ok"] and not out["warnings"], out


CERT = EIGHT["certificates"][2]


@pytest.mark.parametrize("old, guide", [
    (_old("Certificate", CRT_OLD), False),                                       # 全部同じ
    (_old("Certificate", CRT_OLD, grade="A"), True),                             # 種類が同じで、等級だけ違う
    (_old("Certificate", CRT_OLD, issuedDate=None), True),                       # 既にあるものに日付が無い
    (_old("Certificate", CRT_OLD, status="Pending", grade="A"), True)])
def test_the_same_kind_with_other_items_is_stopped_and_tells_how_to_fix(old, guide):
    world = _World(facts=[old])
    out = _gate(world, {"certificates": [CERT]})
    assert not out["ok"], out
    (why,) = out["errors"]
    assert CRT_OLD in why and REC in why, why
    assert ("根拠の記録を取り消し、原文から出し直す" in why) is guide, why
    assert "B2" not in why and "2026" not in why


def test_a_certificate_of_the_kind_other_passes_with_a_warning_unless_it_is_the_same_in_every_item():
    other = dict(CERT, type="Other")
    out = _gate(_World(facts=[_old("Certificate", CRT_OLD, type="Other", grade="A")]), {"certificates": [other]})
    assert out["ok"], out["errors"]
    (note,) = out["warnings"]
    assert CRT_OLD in note and "別の" in note, note
    out = _gate(_World(facts=[_old("Certificate", CRT_OLD, type="Other")]), {"certificates": [other]})
    assert not out["ok"] and CRT_OLD in out["errors"][0]


def test_the_gate_does_not_look_at_twins_for_facts_on_new_records():
    """前からできていたこと（新しい記録からの事実）は狭くならない"""
    new = {"quote": NEW_Q, "action": "そばを食べさせる", "riskLevel": "LifeThreatening"}
    world = _World(facts=[_old()])
    out, world = _submit(_p(facts=[_new_fact()], ngActions=[new]), world, ORIGINAL)
    assert out["ok"], out
    assert not any("AS sameRecord" in q for q, _ in world.queries)


def test_a_human_request_with_a_held_record_is_written_as_before():
    req = _check(_no_facts(ngActions=[NG]))["request"]
    req["nodes"][0]["origin"] = "Human"
    world = _World(records={REC: _record(status="Pending")}, facts=[_old()])
    out = gw.submit(req, world, now=NOW)
    assert out["ok"], out["errors"]


def test_a_mixed_proposal_is_written_in_one_transaction_or_not_at_all():
    new = {"quote": NEW_Q, "action": "牛乳を飲ませる", "riskLevel": "Discomfort"}
    p = _p(facts=[_new_fact()], ngActions=[new, NG])
    out, world = _submit(p, original=ORIGINAL)
    assert out["ok"] and out["counts"] == {"Record": 1, "NgAction": 2}, out
    out, world = _submit(p, _World(facts=[_old()]), ORIGINAL)
    assert not out["ok"] and out["stage"] == "gate"
    assert not [q for q, _ in world.queries if q.startswith("CREATE")], "途中で止まる案は、何も入らない"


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
    world = _World()
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: _Opened(world))
    monkeypatch.setattr(connections, "resource_target", lambda: "public")
    monkeypatch.setattr(mcp_gate.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", ACTOR)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return world


def test_the_tool_takes_a_fact_on_a_held_record_without_the_resource_db_and_returns_no_words(desk):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _no_facts(ngActions=[NG])})
    assert not is_error and out["ok"], text
    assert out["pending"] == 1 and out["counts"] == {"NgAction": 1} and CODE in out["summary"]
    assert [i for i in out["ids"].values() if i.startswith("NGA-")]
    for word in ("そば", "息が苦しく", PART):
        assert word not in text, word


def test_the_tool_tells_why_a_fact_on_a_held_record_was_stopped(desk):
    desk.facts = [_old()]
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _no_facts(ngActions=[NG])})
    assert not is_error and out["ok"] is False and out["stage"] == "gate", text
    assert NGA_OLD in text and "そば" not in text
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _no_facts(ngActions=[dict(NG, quote="そばで息が苦しい")])})
    assert out["ok"] is False and out["stage"] == "intake" and "引用の中に無い" in text, text


def test_the_tool_passes_the_warning_about_another_risk_level(desk):
    desk.facts = [_old(riskLevel="Panic")]
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": "", "proposal": _no_facts(ngActions=[NG])})
    assert out["ok"] and any(NGA_OLD in w and "危険度の違う" in w for w in out["warnings"]), text


def test_the_tool_says_how_to_add_a_fact_to_a_held_record():
    import asyncio
    from mcp import Client

    async def go():
        async with Client(mcp_gate.server) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    words = asyncio.run(go())["submit_proposal"]
    for word in ("evidenceRecordId", "書き漏らした", "未確定で入", "一字も違わない", "危険度の違う"):
        assert word in words, word


# ---- 承認の窓・端末：前に取り消した・差し戻した同じ内容、危険度の違う同じ禁忌 ----

class _TwinTx:
    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def run(self, query, **p):
        self.queries.append((query, p))
        return self.rows


MINE = {"action": "そばを食べさせる", "riskLevel": "LifeThreatening", "status": "Pending"}
WHY = "別の人の書面と取り違えていた（架空）"


def _twin(status="Inactive", withdrawn=None, rejected=None, reason=None, valid_to=None, **props):
    return {"id": NGA_OLD, "status": status, "validTo": valid_to, "mine": MINE, "rejectedAt": rejected,
            "rejectReason": reason if rejected else None, "withdrawnAt": withdrawn, "withdrawReason": reason if withdrawn else None,
            "props": dict({"action": "そばを 食べさせる", "riskLevel": "LifeThreatening"}, **props)}


def test_the_twins_of_a_fact_are_read_with_the_day_and_the_reason():
    at = dt.datetime(2026, 12, 31, 15, 30, tzinfo=dt.timezone.utc)
    tx = _TwinTx([_twin(withdrawn=at, reason=WHY), _twin(status="Active", riskLevel="Panic"), _twin(rejected=at),
                  _twin(status="Active"),                                       # 危険度も同じ（ゲートが止めるので、ここには出さない）
                  _twin(status="Active", riskLevel="Panic", valid_to="2026-12-31"),   # 失効したもの
                  _twin(status="Active", riskLevel="Panic", action="卵を食べさせる")])  # 別の禁忌
    got = gw.fact_twins(tx, "NgAction", "NGA-01EEEEEEEEEEEEEEEEEEEEEEEE", dt.date(2027, 1, 1))
    assert got == [{"kind": "withdrawn", "id": NGA_OLD, "day": "2027-01-01", "reason": WHY},
                   {"kind": "risk", "id": NGA_OLD, "status": "Active", "riskLevel": "Panic", "newRiskLevel": "LifeThreatening",
                    "lower": False},
                   {"kind": "rejected", "id": NGA_OLD, "day": "2027-01-01", "reason": None}]
    (query, params), = tx.queries
    assert "SET" not in query and "CREATE" not in query and params["id"] == "NGA-01EEEEEEEEEEEEEEEEEEEEEEEE"


def test_other_labels_have_twins_only_for_what_was_withdrawn_or_rejected():
    assert gw.fact_twins(_TwinTx([]), "Record", REC, dt.date(2027, 1, 1)) == []
    assert gw.fact_twins(_TwinTx([]), "Person", "PER-01AAAAAAAAAAAAAAAAAAAAAAAA", dt.date(2027, 1, 1)) == []


def _window(twins):
    from tests.test_review_window_text import NG as RAW, PLACES
    return rw.compose(dict(RAW, factTwins=twins), PLACES)


def test_the_window_shows_what_was_withdrawn_or_rejected_before_with_the_reason():
    text = _window([{"kind": "withdrawn", "id": NGA_OLD, "day": "2027-01-01", "reason": WHY},
                    {"kind": "rejected", "id": NGA_OLD, "day": "2026-12-31", "reason": None}])
    assert "  同じ記録を根拠に、同じ内容の禁忌が前に取り消された：%s（取り消した日 2027-01-01）理由：%s" % (NGA_OLD, WHY) in text
    assert "  同じ記録を根拠に、同じ内容の禁忌が前に差し戻された：%s（差し戻した日 2026-12-31）理由：―（書いていない）" % NGA_OLD in text
    assert text.index("前に取り消された") < text.index("同じ記録を根拠にする、ほかの未確定")


@pytest.mark.parametrize("status, word, after", [("Active", "有効", "取り消す"), ("Pending", "未確定", "差し戻す")])
def test_the_window_shows_the_same_ng_action_with_another_risk_level(status, word, after):
    text = _window([{"kind": "risk", "id": NGA_OLD, "status": status, "riskLevel": "Panic"}])
    assert "  同じ記録を根拠に、危険度の違う同じ禁忌が%s：%s（今の危険度：パニックを招く）" % (word, NGA_OLD) in text
    assert "  承認した後に、軽いほう（パニックを招く：%s）を%s" % (NGA_OLD, after) in text  # 未確定は差し戻す（台帳 G-174）。対象の ID と危険度（台帳 G-176）
    assert "Panic" not in text, "英語の値を出さない"


def test_the_window_is_as_before_when_there_is_no_twin():
    from tests.test_review_window_text import NG as RAW, PLACES
    assert rw.compose(dict(RAW, factTwins=[]), PLACES) == rw.compose(RAW, PLACES)


def test_the_reply_after_approval_names_the_older_ng_action_and_holds_no_reason():
    assert "older" in mcp_gate.REVIEW_NEXT["approved"] and "取り消" in mcp_gate.REVIEW_NEXT["approved"]
    out = rw.older_of([{"kind": "risk", "id": NGA_OLD, "status": "Active", "riskLevel": "Panic"},
                       {"kind": "withdrawn", "id": "NGA-01FFFFFFFFFFFFFFFFFFFFFFFF", "day": "2027-01-01", "reason": WHY}])
    assert out == [{"label": "NgAction", "id": NGA_OLD, "status": "Active", "riskChange": "Higher"}]  # 状態と向きも返す（台帳 G-174）


# ---- 端末の日時（日本時間） ----

def _script():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("review_proposals", Path(__file__).resolve().parent.parent / "scripts" / "review_proposals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("at, shown", [
    (dt.datetime(2027, 1, 1, 10, 20, 31, tzinfo=dt.timezone.utc), "2027-01-01 19:20（日本時間）"),
    (dt.datetime(2026, 12, 31, 15, 0, tzinfo=dt.timezone.utc), "2027-01-01 00:00（日本時間）"),     # 日付が変わる境目
    (dt.datetime(2026, 12, 31, 14, 59, 59, tzinfo=dt.timezone.utc), "2026-12-31 23:59（日本時間）"),
    ("2027-01-01T10:20:31.123456789Z", "2027-01-01 19:20（日本時間）"),
    ("2027-01-01T12:00:00+09:00", "2027-01-01 12:00（日本時間）"),
    (None, "―")])
def test_the_terminal_shows_times_in_japanese_time_and_says_so(at, shown):
    assert _script().when(at) == shown


def test_the_terminal_reads_a_neo4j_time_too():
    class Native:
        def to_native(self):
            return dt.datetime(2027, 1, 1, 10, 20, tzinfo=dt.timezone.utc)
    assert _script().when(Native()) == "2027-01-01 19:20（日本時間）"


def test_every_time_the_terminal_prints_goes_through_the_same_function():
    import inspect
    body = inspect.getsource(_script())
    for old in ('r["at"], r["by"]', 'r["origin"], r["at"]'):
        assert old not in body, old
    assert body.count("when(r[\"at\"])") >= 4


# ---- 人の指定で根拠を後から足す（link_evidence）にも、同じ前提（2027-01-01 河原さん） ----

class _LinkTx:
    """結ぶ前の様子：事実の状態、記録の状態、記録の本人、事実の本人"""
    def __init__(self, now):
        self.now, self.queries = now, []

    def run(self, query, **p):
        self.queries.append((query, p))
        if "s:Staff" in query:
            return [{"status": "Active", "role": "Staff"}]
        if "AS factStatus" in query:
            return [self.now] if self.now else []
        if "p.kind AS kind" in query:
            return [{"kind": "Expire"}]
        if "count(e) AS n" in query:
            return [{"n": 0}]
        if "CREATE (a)-[r:" in query:
            return [{"n": 1}]
        if "count(n) AS n" in query:
            return [{"n": 1}]
        return []


class _LinkDriver:
    def __init__(self, now):
        self.tx = _LinkTx(now)

    def session(self, **kw):
        driver = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute_write(self, fn, *args):
                return fn(driver.tx, *args)
        return S()


OTHER = "CLI-01HYYYYYYYYYYYYYYYYYYYYYYY"


def _link(now, fact=None):
    driver = _LinkDriver(now)
    out = gw.link_evidence(driver, ACTOR, fact or {"label": "NgAction", "id": NGA_OLD}, REC, "req-link", now=NOW)
    return out, [q for q, _ in driver.tx.queries if "CREATE" in q]


def _state(**over):
    return dict({"factStatus": "Active", "recordStatus": "Active", "about": [CLIENT], "clients": [CLIENT]}, **over)


@pytest.mark.parametrize("now", [_state(), _state(factStatus="Pending"), _state(about=[OTHER, CLIENT]), _state(clients=[OTHER, CLIENT])])
def test_an_active_record_of_the_same_person_can_be_linked_to_an_active_or_pending_fact(now):
    out, written = _link(now)
    assert out["ok"], out["errors"]
    assert len(written) == 2, "線と、記録（LinkEvidence）"


@pytest.mark.parametrize("now, word", [
    (_state(recordStatus="Pending"), "記録 %s は有効でない" % REC),               # 未確定の記録
    (_state(recordStatus="Inactive"), "記録 %s は有効でない" % REC),              # 取り消した・差し戻した記録
    (_state(about=[OTHER]), "同じ本人の記録でない"),                              # ほかの本人の記録
    (_state(about=[]), "同じ本人の記録でない"),                                   # どの本人にも結ばれていない記録
    (_state(factStatus="Inactive"), "有効でも未確定でもない"),                    # 取り消した・差し戻した事実
    (_state(clients=[]), "どの本人にも結ばれていない")])                          # 本人の無い事実
def test_link_evidence_stops_and_writes_nothing(now, word):
    out, written = _link(now)
    assert not out["ok"] and written == [], out
    assert any(word in e and "何も書いていない" in e for e in out["errors"]), out["errors"]


@pytest.mark.parametrize("label, word", [
    ("NgAction", "(c:Client)-[:MUST_AVOID]->(f)"), ("CarePreference", "(c:Client)-[:REQUIRES]->(f)"),
    ("Certificate", "(c:Client)-[:HAS_CERTIFICATE]->(f)"), ("CareRole", "(f)-[:ROLE_FOR]->(c:Client)"),
    ("SupportLog", "(f)-[:ABOUT]->(c:Client)"), ("ChangeProposal", "(f)-[:ABOUT]->(c:Client)"),
    ("Residence", "(c:Client)-[:RESIDES_AT]->(f)"), ("Involvement", "(f)-[:CONCERNS]->")])
def test_the_person_of_a_fact_is_found_by_its_own_line(label, word):


    from nest import ids
    fact = {"label": label, "id": ids.LABEL_PREFIX[label] + "-01CCCCCCCCCCCCCCCCCCCCCCCC"}
    driver = _LinkDriver(_state())
    out = gw.link_evidence(driver, ACTOR, fact, REC, "req-link", now=NOW)
    assert out["ok"], out["errors"]
    (query,) = [q for q, _ in driver.tx.queries if "AS factStatus" in q]
    assert word in query, query



def test_an_involvement_about_a_parent_is_checked_against_the_persons_the_parent_is_related_to():
    """関わりが本人以外（親など）に向いているときは、その人が続柄で結ばれている本人で照らす（取り消した続柄は数えない）"""
    driver = _LinkDriver(_state())
    gw.link_evidence(driver, ACTOR, {"label": "Involvement", "id": "INV-01CCCCCCCCCCCCCCCCCCCCCCCC"}, REC, "req-link", now=NOW)
    (query,) = [q for q, _ in driver.tx.queries if "AS factStatus" in q]
    assert "RELATED_TO" in query and "Inactive" in query, query


def test_every_label_that_can_hold_evidence_has_a_way_to_its_person():
    allowed = gw.gv.canon.load(gw.gv.SCHEMA)["personal"]["relationships"]["EVIDENCED_BY"]["from"]
    assert sorted(gw.LINK_PERSON) == sorted(allowed)


# ---- DB を使う試験の補助が見る形を、DB なしでも確かめる（台帳 G-171 の教訓） ----

def test_the_ids_of_what_was_added_come_back_under_the_names_the_live_helpers_read():
    out, _ = _submit(_no_facts(ngActions=[NG], certificates=[CERT]))
    assert out["ok"] and out["ids"]["ngAction-1"].startswith("NGA-") and out["ids"]["certificate-1"].startswith("CRT-"), out
    out, _ = _submit(_p(facts=[_new_fact()], ngActions=[NG]), original=ORIGINAL)
    assert out["ok"] and out["ids"]["fact-1"].startswith("REC-") and out["counts"] == {"Record": 1, "NgAction": 1}, out


@pytest.mark.parametrize("older", [[{"label": "NgAction", "id": NGA_OLD}], None])
def test_the_reply_of_the_window_carries_the_older_ng_action_only_when_there_is_one(monkeypatch, older):
    from nest.gate import approve as ap
    from nest.gate import window
    target = "NGA-01EEEEEEEEEEEEEEEEEEEEEEEE"
    found = {"text": "（架空の中身）", "head": "%s の未確定を確かめる（1 件）" % CODE, "foot": "（対象の ID：%s）" % target, "recap": "",
             "evidence": ("ok", [])}
    if older:
        found["older"] = older
    monkeypatch.setattr(rw, "load", lambda *a, **k: dict(found))
    monkeypatch.setattr(window, "pages", lambda *a, **k: {"kind": "approve"})
    monkeypatch.setattr(ap, "approve", lambda *a, **k: {"ok": True, "errors": []})
    out = rw.review(None, ACTOR, CODE, target)
    assert out["ok"] and out["decision"] == "approved", out
    assert out.get("older") == older and ("older" in out) is bool(older)
    assert "そば" not in json.dumps(out, ensure_ascii=False)


# ---- スキルと文書（2027-01-01 河原さんの直し 8・9。台帳 G-173） ----

def _doc(path):
    return (REPO / path).read_text(encoding="utf-8")


def _section(text, head):
    start = text.index(head)
    m = re.search(r"\n## ", text[start + len(head):])
    return text[start:start + len(head) + m.start()] if m else text[start:]


def test_the_extractor_skill_tells_how_to_add_a_fact_to_a_held_record():
    text = _doc("claude-skills/narrative-extractor/SKILL.md")
    part = _section(text, "## 既にある記録を根拠に、事実だけを足す")
    for word in ("evidenceRecordId", "OwnCaseRecord", "一字も変えずに", "read_quote", "未確定", "review_item",
                 "ngActions", "lifeHistories", "involvements", "supportLog", "言い換えて出し直さない"):
        assert word in part, word
    assert '"evidenceRecordId"?: "REC-…"' in _section(text, "## 案の形"), "案の形にも、書ける所を出す"


def test_the_extractor_skill_asks_the_staff_for_the_characters_when_the_quote_is_cut():
    part = _section(_doc("claude-skills/narrative-extractor/SKILL.md"), "## 既にある記録を根拠に、事実だけを足す")
    (line,) = [x for x in part.splitlines() if "200 字" in x]
    for word in ("truncated", "推し量って書かない", "原文から貼ってください", "受付が見る"):
        assert word in line, word


def test_the_extractor_skill_withdraws_the_older_ng_action_only_after_the_new_one_is_approved():
    part = _section(_doc("claude-skills/narrative-extractor/SKILL.md"), "## 既にある記録を根拠に、事実だけを足す")
    (line,) = [x for x in part.splitlines() if "危険度の違う同じ禁忌" in x]
    for word in ("承認された後に", "older", "先に取り消さない", "職員に尋ねる"):
        assert word in line, word


def test_the_guidance_for_a_mistaken_withdrawal_is_split_in_every_place():
    for path in ("claude-skills/narrative-extractor/SKILL.md", "claude-skills/data-quality-agent/SKILL.md", "docs/OPERATIONS.md",
                 "docs/SEMANTICS.md"):
        text = _doc(path)
        assert "だけを取り消したとき" in text and "記録ごと取り消したとき" in text, path
        assert "記録の ID を根拠に" in text, path
    assert "間違えて取り消したものは、案を出し直す（原文から、ふつうの案として）" not in _doc("claude-skills/narrative-extractor/SKILL.md")


def _dq():
    from tests.test_read_skills_canon import _problems, _queries
    qs = [q for _, side, q in _queries("data-quality-agent") if side == "personal"]
    (records,) = [q for q in qs if "recordsWithoutPerson" in q]
    (facts,) = [q for q in qs if "factsOnRecordsWithoutPerson" in q]
    return records, facts, _problems


def test_the_data_quality_skill_counts_records_without_a_person_and_the_facts_that_rest_only_on_them():
    records, facts, problems = _dq()
    for q in (records, facts):
        assert problems("personal", q) == [], q
        assert "status IN ['Active', 'Pending']" in q and "count(" in q
        assert not re.search(r"\.(action|instruction|quote|text|reason|name)\b", q), "中身は出さない"
    assert "NOT EXISTS { (r)-[:ABOUT]->(:Client) }" in records and "r.status AS status" in records
    assert "OPTIONAL MATCH (er)-[:ABOUT]->(c:Client)" in facts and "WHERE tied = 0" in facts
    assert "labels(n)[0] AS label" in facts and "n.status AS status" in facts
    text = _doc("claude-skills/data-quality-agent/SKILL.md")
    assert "| 11 | 本人に結ばれていない記録" in text
    head = text.index("### 11. 本人に結ばれていない記録")
    assert text[head:].split("\n")[2] == "```cypher", "見出しのすぐ後に照会を置く（間に説明を置かない）"


def test_the_rule_and_the_steps_are_written_down():
    sem = _section(_doc("docs/SEMANTICS.md"), "### SEM-ADD-01")
    for word in ("evidenceRecordId", "一字も違わない", "未確定・有効・失効なら止め", "危険度だけが違うとき", "Other", "link_evidence",
                 "どの本人にも結ばれていない事実", "正典の版は上げない"):
        assert word in sem, word
    ops = _doc("docs/OPERATIONS.md")
    part = ops[ops.index("### (g) 承認済みの記録に、書き漏らした事実を後から足す"):]
    for word in ("記録の ID を根拠に", "200 字", "その後で", "先に取り消すと", "未確定で入ります"):
        assert word in part[:3000], word
    assert "日本時間" in ops[ops.index("### (f) 取り消し"):ops.index("### (g)")]


def test_the_model_proposal_adds_an_ng_action_on_the_second_record_of_the_withdraw_model():
    fixtures = REPO / "docs" / "fixtures"
    first = json.loads((fixtures / "kakuu_withdraw_first_proposal.json").read_text(encoding="utf-8"))
    p = json.loads((fixtures / "kakuu_add_fact_proposal.json").read_text(encoding="utf-8"))
    assert "架空" in p.pop("_fictional")
    (ng,) = p["ngActions"]
    assert ng["quote"] in first["facts"][1]["quote"], "指す引用は、先に入れる記録の引用の中にある"
    assert not any(ng["quote"] in x["quote"] for x in first.get("ngActions", [])), "先の案では、この禁忌を入れ忘れている"
    ng["evidenceRecordId"] = REC
    p["clientId"] = CLIENT
    rep = intake.check(p, "", actor_staff_id=ACTOR, request_id="req-model")
    assert rep["ok"], rep["errors"]
    assert [n["label"] for n in rep["request"]["nodes"]] == ["NgAction"]
    (held,) = rep["heldFacts"]
    assert (held["evidenceRecordId"], held["quote"]) == (REC, ng["quote"])
    steps = _doc("docs/proposals/2027-01-01-add-facts-mac-steps.md")
    for word in ("kakuu_add_fact_proposal.json", "NEST_DB_TARGET=test NEST_LIVE_DB=1", "窓（1 回）", "日本時間"):
        assert word in steps, word
