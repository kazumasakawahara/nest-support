"""計画 L-イ（2026-12-30 河原さん。台帳 G-124・G-127）。新規の案に、手帳・受給者証（Certificate）、診断（Condition）、本人の希望（Wish）、
親の役割（CareRole）、年金・手当（PublicAssistance）、生活歴（LifeHistory）の欄と、関わりの終了予定日（endDate）。DB を使わない。

(1) どの欄も、同じ案の事実の引用を根拠に指す。指していなければ止まる
(2) 確度は書かせない（根拠の記録の確度を引き継ぐ）
(3) 引用に無い数字を足すと止まる。日付は、年・月・日が引用にあること
(4) 年月までの日付は止まり、理由に「日を職員に聞く」と出る。年のある「○月末まで」「○月末日」だけは点検が月の末日に換算し、注記に残す（G-127 (4)）
(5) 通ったものは未確定（Pending）
"""
import datetime as dt
import re
from pathlib import Path

import pytest

from nest.gate import intake
from nest.gate import validate as gv

REPO = Path(__file__).resolve().parents[1]
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CLIENT_END = {"label": "Client", "id": CLIENT}
ORIGINAL = """架空の面談メモ
療育手帳 B2（手帳を見た。次の更新は 2028 年 6 月 30 日）。【確認済み】
受給者証の有効期間は 2027 年 3 月末まで。【確認済み】
精神の手帳の次の更新は 2027 年 11 月。【確認済み】
20 歳のころに統合失調症と診断された。【伝聞】
「服は自分で選びたい」。【本人の話】
お金は母が管理している。週に 1 回、母が通帳を見る。【伝聞】
障害基礎年金 2 級を受給（年金証書を確認）。2026 年 12 月 1 日から。【確認済み】
父は 5 年前に死亡。【伝聞】
架空市の「架空相談室あおば」が計画相談を担当（受給者証で確認。2027 年 3 月末まで）。【確認済み】
「架空作業所みどり」に通う。来年の 3 月末まで。【伝聞】
「架空事業所そら」の利用は 2027 年 3 月末ごろまで。【伝聞】
本人は一人暮らしを望んでいると私は受け取った。【推測】
"""
Q = {"ryoiku": ("療育手帳 B2（手帳を見た。次の更新は 2028 年 6 月 30 日）", "Confirmed"),
     "jukyu": ("受給者証の有効期間は 2027 年 3 月末まで", "Confirmed"),
     "seishin": ("精神の手帳の次の更新は 2027 年 11 月", "Confirmed"),
     "cond": ("20 歳のころに統合失調症と診断された", "Hearsay"),
     "wish": ("「服は自分で選びたい」", "SelfReport"),
     "money": ("週に 1 回、母が通帳を見る", "Hearsay"),
     "pension": ("2026 年 12 月 1 日から", "Confirmed"),
     "father": ("父は 5 年前に死亡", "Hearsay"),
     "soudan": ("架空市の「架空相談室あおば」が計画相談を担当（受給者証で確認。2027 年 3 月末まで）", "Confirmed"),
     "midori": ("「架空作業所みどり」に通う。来年の 3 月末まで", "Hearsay"),
     "sora": ("「架空事業所そら」の利用は 2027 年 3 月末ごろまで", "Hearsay"),
     "view": ("本人は一人暮らしを望んでいると私は受け取った", "Inference")}
KIND = {"Confirmed": ("Observation", "Agency"), "Hearsay": ("Interview", "Family"), "SelfReport": ("Interview", "Self"),
        "Inference": ("Interview", "Self")}


def _fact(name):
    quote, certainty = Q[name]
    kind, informant = KIND[certainty]
    return {"quote": quote, "recordKind": kind, "certainty": certainty, "informantKind": informant}


def _proposal(names, **extra):
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "facts": [_fact(n) for n in names]}
    p.update(extra)
    return p


def _check(p, original=ORIGINAL):
    return intake.check(p, original, actor_staff_id=ACTOR, request_id="req-l-i")


def _one(req, label):
    [node] = [n for n in req["nodes"] if n["label"] == label]
    return node


# 欄 → (ラベル, 事実の名前, 案の中身, 作られる項目, 本人との関係)
CASES = {
    "certificates": ("Certificate", "ryoiku", {"type": "IntellectualDisabilityHandbook", "grade": "B2", "nextRenewalDate": "2028-06-30"},
                     {"type": "IntellectualDisabilityHandbook", "grade": "B2", "nextRenewalDate": "2028-06-30"},
                     lambda ref: {"type": "HAS_CERTIFICATE", "from": CLIENT_END, "to": ref}),
    "conditions": ("Condition", "cond", {"name": "統合失調症"}, {"name": "統合失調症"},
                   lambda ref: {"type": "HAS_CONDITION", "from": CLIENT_END, "to": ref}),
    "wishes": ("Wish", "wish", {"content": "服は自分で選びたい"}, {"content": "服は自分で選びたい"},
               lambda ref: {"type": "HAS_WISH", "from": CLIENT_END, "to": ref}),
    "careRoles": ("CareRole", "money", {"name": "金銭管理", "frequency": "週に 1 回"}, {"name": "金銭管理", "frequency": "週に 1 回"},
                  lambda ref: {"type": "ROLE_FOR", "from": ref, "to": CLIENT_END}),
    "publicAssistances": ("PublicAssistance", "pension", {"type": "DisabilityBasicPension", "startDate": "2026-12-01"},
                          {"type": "DisabilityBasicPension", "startDate": "2026-12-01"},
                          lambda ref: {"type": "RECEIVES", "from": CLIENT_END, "to": ref}),
    "lifeHistories": ("LifeHistory", "father", {"episode": "父は 5 年前に死亡"}, {"episode": "父は 5 年前に死亡"},
                      lambda ref: {"type": "HAS_HISTORY", "from": CLIENT_END, "to": ref}),
}


@pytest.mark.parametrize("key", sorted(CASES))
def test_a_new_field_becomes_pending_with_its_evidence(key):
    label, fact, body, props, tie = CASES[key]
    rep = _check(_proposal([fact], **{key: [dict(body, quote=Q[fact][0])]}))
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    node = _one(req, label)
    assert node["origin"] == "AiExtracted" and node["properties"] == props
    assert tie(node["ref"]) in req["relationships"]
    assert {"type": "EVIDENCED_BY", "from": node["ref"], "to": "fact-1"} in req["relationships"]
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    assert {n["status"] for n in out["nodes"] if n["label"] == label} == {"Pending"}


@pytest.mark.parametrize("key", sorted(CASES))
def test_a_new_field_without_its_evidence_in_the_proposal_stops(key):
    _, fact, body, _, _ = CASES[key]
    rep = _check(_proposal(["view"], **{key: [dict(body, quote=Q[fact][0])]}))
    assert not rep["ok"] and rep["request"] is None
    assert any(key in e and "事実の引用" in e for e in rep["errors"]), rep["errors"]


@pytest.mark.parametrize("key", sorted(CASES))
def test_a_new_field_cannot_carry_a_certainty_or_an_unknown_item(key):
    _, fact, body, _, _ = CASES[key]
    for extra, word in (("certainty", "確度"), ("status", "直さずに止める"), ("validTo", "直さずに止める")):
        rep = _check(_proposal([fact], **{key: [dict(body, quote=Q[fact][0], **{extra: "Confirmed"})]}))
        assert not rep["ok"], (key, extra)
        assert any(extra in e and word in e for e in rep["errors"]), rep["errors"]


@pytest.mark.parametrize("key,item,value", [
    ("certificates", "grade", "A1"), ("conditions", "name", "統合失調症（発症 19 歳）"), ("wishes", "content", "服は 3 着ほしい"),
    ("careRoles", "frequency", "週に 2 回"), ("lifeHistories", "episode", "父は 7 年前に死亡"),
    ("certificates", "nextRenewalDate", "2028-06-15"), ("publicAssistances", "startDate", "2026-11-01"),
    ("publicAssistances", "endDate", "2031-12-01"), ("conditions", "diagnosisDate", "2014-04-01")])
def test_a_number_that_is_not_in_the_quote_stops(key, item, value):
    _, fact, body, _, _ = CASES[key]
    rep = _check(_proposal([fact], **{key: [dict(body, quote=Q[fact][0], **{item: value})]}))
    assert not rep["ok"]
    assert any(key in e and "引用に無い数字" in e for e in rep["errors"]), rep["errors"]


def test_a_required_item_and_an_enum_value_are_checked_at_the_entrance():
    rep = _check(_proposal(["ryoiku"], certificates=[{"quote": Q["ryoiku"][0], "grade": "B2"}]))
    assert not rep["ok"] and any("必須の type" in e for e in rep["errors"]), rep["errors"]
    rep = _check(_proposal(["ryoiku"], certificates=[{"quote": Q["ryoiku"][0], "type": "療育手帳"}]))
    assert not rep["ok"] and any("certificateType" in e for e in rep["errors"]), rep["errors"]
    rep = _check(_proposal(["pension"], publicAssistances=[{"quote": Q["pension"][0], "type": "Pension"}]))
    assert not rep["ok"] and any("publicAssistanceType" in e for e in rep["errors"]), rep["errors"]
    rep = _check(_proposal(["wish"], wishes={"quote": Q["wish"][0], "content": "x"}))
    assert not rep["ok"] and any("wishes" in e and "一覧" in e for e in rep["errors"]), rep["errors"]


def test_a_date_down_to_the_month_stops_and_says_to_ask_the_staff():
    for value in ("2027-11", "2027-11-00", "2027/11/30", "2027年11月"):
        rep = _check(_proposal(["seishin"], certificates=[
            {"quote": Q["seishin"][0], "type": "MentalDisabilityHandbook", "nextRenewalDate": value}]))
        assert not rep["ok"], value
        assert any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]
    rep = _check(_proposal(["seishin"], certificates=[
        {"quote": Q["seishin"][0], "type": "MentalDisabilityHandbook", "nextRenewalDate": "2027-11-30"}]))
    assert not rep["ok"] and any("引用に無い数字" in e for e in rep["errors"]), "日を補った日付は止まる"


def test_a_date_is_not_made_by_combining_separate_numbers_of_the_quote():
    quote = "精神の手帳 2 級。次の更新は 2027 年 11 月"
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": quote, "recordKind": "Observation", "certainty": "Unspecified", "informantKind": "Agency"}],
         "certificates": [{"quote": quote, "type": "MentalDisabilityHandbook", "nextRenewalDate": "2027-11-02"}]}
    rep = _check(p, "架空のメモ\n" + quote + "\n")
    assert not rep["ok"] and any("ひと続き" in e and "日を職員に聞く" in e for e in rep["errors"]), rep["errors"]
    for written in ("2027 年 11 月 2 日", "2027-11-02", "2027/11/2", "２０２７年１１月２日"):
        quote = "次の更新は %s" % written
        p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
             "facts": [{"quote": quote, "recordKind": "Observation", "certainty": "Unspecified", "informantKind": "Agency"}],
             "certificates": [{"quote": quote, "type": "MentalDisabilityHandbook", "nextRenewalDate": "2027-11-02"}]}
        rep = _check(p, "架空のメモ\n" + quote + "\n")
        assert rep["ok"], (written, rep["errors"])


def test_a_month_end_with_a_year_is_converted_by_the_check_and_noted():
    rep = _check(_proposal(["jukyu"], certificates=[
        {"quote": Q["jukyu"][0], "type": "DisabilityServiceRecipientCertificate", "nextRenewalDate": "2027-03"}]))
    assert rep["ok"], rep["errors"]
    assert _one(rep["request"], "Certificate")["properties"]["nextRenewalDate"] == "2027-03-31"
    assert any("2027-03-31" in w and "月の末日" in w and "換算" in w for w in rep["warnings"]), rep["warnings"]
    out = gv.validate(rep["request"])
    assert out["ok"], out["errors"]
    assert [n["properties"]["nextRenewalDate"] for n in out["nodes"] if n["label"] == "Certificate"] == [dt.date(2027, 3, 31)]


def test_claude_does_not_convert_the_month_end_itself():
    rep = _check(_proposal(["jukyu"], certificates=[
        {"quote": Q["jukyu"][0], "type": "DisabilityServiceRecipientCertificate", "nextRenewalDate": "2027-03-31"}]))
    assert not rep["ok"]
    assert any("引用に無い数字 31" in e and "2027-03" in e for e in rep["errors"]), rep["errors"]


@pytest.mark.parametrize("text,quote", [
    ("利用は 2027 年 3 月末ごろまで。【伝聞】", "利用は 2027 年 3 月末ごろまで"),
    ("利用は 2027 年 3 月末日ごろまで。【伝聞】", "利用は 2027 年 3 月末日ごろまで"),
    ("利用は 2027 年 3 月末頃まで。【伝聞】", "利用は 2027 年 3 月末頃まで"),
    ("利用は来年の 3 月末まで。2027 年の話。【伝聞】", "利用は来年の 3 月末まで。2027 年の話"),
    ("利用は 3 月末まで。【伝聞】", "利用は 3 月末まで"),
    ("利用は 2027 年 3 月まで。【伝聞】", "利用は 2027 年 3 月まで"),
    ("利用は 2027 年 3 月末まで。【伝聞】", "利用は 2027 年 3 月末まで")])
def test_only_a_month_end_with_its_year_is_converted(text, quote):
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
         "publicAssistances": [{"quote": quote, "type": "Other", "endDate": "2027-03"}]}
    rep = _check(p, "架空のメモ\n" + text + "\n")
    if quote == "利用は 2027 年 3 月末まで":
        assert rep["ok"], rep["errors"]
        assert _one(rep["request"], "PublicAssistance")["properties"]["endDate"] == "2027-03-31"
    else:
        assert not rep["ok"] and any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]


def test_month_end_days_follow_the_calendar():
    for month, day in (("2028-02", "29"), ("2027-02", "28"), ("2027-04", "30"), ("2027-12", "31")):
        y, m = month.split("-")
        quote = "有効期間は %s 年 %d 月末日" % (y, int(m))
        p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
             "facts": [{"quote": quote, "recordKind": "Observation", "certainty": "Unspecified", "informantKind": "Agency"}],
             "certificates": [{"quote": quote, "type": "Other", "nextRenewalDate": month}]}
        rep = _check(p, "架空のメモ\n" + quote + "\n")
        assert rep["ok"], rep["errors"]
        assert _one(rep["request"], "Certificate")["properties"]["nextRenewalDate"] == "%s-%s" % (month, day)


def test_the_end_date_of_an_involvement_with_a_name():
    inv = {"quote": Q["soudan"][0], "kind": "CaseManagement", "orgName": "架空相談室あおば", "howEnded": "Ongoing", "endDate": "2027-03"}
    rep = _check(_proposal(["soudan"], involvements=[inv]))
    assert rep["ok"], rep["errors"]
    props = _one(rep["request"], "Involvement")["properties"]
    assert props["endDate"] == "2027-03-31" and props["certainty"] == "Confirmed" and props["howEnded"] == "Ongoing"
    assert "月の末日" in props["note"] and "換算" in props["note"], "換算したことを関わりの注記に残す"
    assert gv.validate(rep["request"])["ok"]
    # 年が引用に無い月末、「ごろ」の付く月末は換算しない
    for name, org in (("midori", "架空作業所みどり"), ("sora", "架空事業所そら")):
        rep = _check(_proposal([name], involvements=[{"quote": Q[name][0], "kind": "ServiceProvision", "orgName": org, "endDate": "2027-03"}]))
        assert not rep["ok"] and any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]
    # 機関の名前の無い関わり（住所からの推定など）には書けない
    rep = _check(_proposal(["soudan"], involvements=[{"quote": Q["soudan"][0], "kind": "Consultation", "endDate": "2027-03"}]))
    assert not rep["ok"] and any("endDate" in e and "orgName" in e for e in rep["errors"]), rep["errors"]
    # startDate・note は案に書けないまま
    for extra in ("startDate", "note"):
        rep = _check(_proposal(["soudan"], involvements=[dict(inv, **{extra: "2027-03-31"})]))
        assert not rep["ok"] and any(extra in e for e in rep["errors"]), rep["errors"]


def test_the_person_who_performs_a_care_role():
    p = _proposal(["money"], newPeople=[{"ref": "mother", "relation": {"kind": "Parent", "quote": Q["money"][0]}}],
                  careRoles=[{"quote": Q["money"][0], "name": "金銭管理", "performedBy": "mother"}])
    rep = _check(p)
    assert rep["ok"], rep["errors"]
    role = _one(rep["request"], "CareRole")
    assert {"type": "PERFORMS", "from": "mother", "to": role["ref"]} in rep["request"]["relationships"]
    assert gv.validate(rep["request"])["ok"]
    existing = "PER-01HZZZZZZZZZZZZZZZZZZZZZZZ"
    rep = _check(_proposal(["money"], careRoles=[{"quote": Q["money"][0], "name": "金銭管理", "performedBy": existing}]))
    assert rep["ok"], rep["errors"]
    assert {"type": "PERFORMS", "from": {"label": "Person", "id": existing}, "to": _one(rep["request"], "CareRole")["ref"]} \
        in rep["request"]["relationships"]
    for bad in ("母", "client", "nobody"):
        rep = _check(_proposal(["money"], careRoles=[{"quote": Q["money"][0], "name": "金銭管理", "performedBy": bad}]))
        assert not rep["ok"] and any("performedBy" in e for e in rep["errors"]), rep["errors"]
    # 優先度（判断を含む）は案に書かせない
    rep = _check(_proposal(["money"], careRoles=[{"quote": Q["money"][0], "name": "金銭管理", "priority": "High"}]))
    assert not rep["ok"] and any("priority" in e for e in rep["errors"]), rep["errors"]


def test_a_field_whose_only_evidence_is_a_view_passes_with_a_warning():
    rep = _check(_proposal(["view"], wishes=[{"quote": Q["view"][0], "content": "一人暮らしをしたい"}]))
    assert rep["ok"], rep["errors"]
    assert any("wishes 1" in w and "見立て" in w for w in rep["warnings"]), rep["warnings"]


def test_the_names_of_the_check_cannot_be_used_for_a_new_person():
    for ref in ("certificate-1", "condition-2", "wish-1", "careRole-1", "publicAssistance-1", "lifeHistory-3"):
        p = _proposal(["money"], newPeople=[{"ref": ref, "relation": {"kind": "Parent", "quote": Q["money"][0]}}])
        rep = _check(p)
        assert not rep["ok"] and any("点検が使う名札" in e for e in rep["errors"]), (ref, rep["errors"])


# --- 架空の事例 A-1（docs/fixtures/kakuu_mio.md）：期待値の 14 件のうち、欄が無かった 8 件が案に書ける ---

def _a1():
    text = (REPO / "docs" / "fixtures" / "kakuu_mio.md").read_text(encoding="utf-8")
    return re.search(r"^### A-1 原文[^\n]*\n\n```text\n(.*?)^```", text, re.M | re.S).group(1)


def test_the_eight_rows_of_case_a1_that_had_no_field_can_now_be_proposed():
    original = _a1()
    q = {"seishin": "精神障害者保健福祉手帳 2 級（母が手帳を見せてくれた。次の更新は 2027 年 11 月）", "ryoiku": "療育手帳 B2",
         "cond": "20 歳のころに統合失調症と診断され、架空市あおば区の「架空メンタルクリニック」に月に一度通っている",
         "wish1": "「服は自分で選びたい」", "wish2": "「お母さんが決めるのはいや。でも一人で決めるのはこわい」",
         "money": "お金は母が管理している", "pension": "障害基礎年金 2 級を受給（年金証書を確認）",
         "soudan": "架空市あおば区の相談支援事業所「架空相談室あおば」が計画相談を担当（受給者証の記載で確認。有効期間は 2027 年 3 月末まで）"}
    kinds = {"seishin": ("Observation", "Confirmed", "Agency"), "ryoiku": ("Observation", "Confirmed", "Agency"),
             "cond": ("Interview", "Hearsay", "Family"), "wish1": ("Interview", "SelfReport", "Self"),
             "wish2": ("Interview", "SelfReport", "Self"), "money": ("Interview", "Hearsay", "Family"),
             "pension": ("Observation", "Confirmed", "Agency"), "soudan": ("Observation", "Confirmed", "Agency")}
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": q[k], "recordKind": kinds[k][0], "certainty": kinds[k][1], "informantKind": kinds[k][2]} for k in q],
         "certificates": [{"quote": q["seishin"], "type": "MentalDisabilityHandbook", "grade": "2"},
                          {"quote": q["ryoiku"], "type": "IntellectualDisabilityHandbook", "grade": "B2"},
                          {"quote": q["soudan"], "type": "DisabilityServiceRecipientCertificate", "nextRenewalDate": "2027-03"}],
         "conditions": [{"quote": q["cond"], "name": "統合失調症"}],
         "wishes": [{"quote": q["wish1"], "content": "服は自分で選びたい"},
                    {"quote": q["wish2"], "content": "決めることに関わりたいが一人は不安"}],
         "careRoles": [{"quote": q["money"], "name": "金銭管理"}],
         "publicAssistances": [{"quote": q["pension"], "type": "DisabilityBasicPension"}],
         "involvements": [{"quote": q["soudan"], "kind": "CaseManagement", "orgName": "架空相談室あおば", "howEnded": "Ongoing",
                           "endDate": "2027-03"}]}
    rep = _check(p, original)
    assert rep["ok"], rep["errors"]
    made = [n["label"] for n in rep["request"]["nodes"] if n["label"] not in ("Record", "Involvement")]
    assert sorted(made) == sorted(["Certificate"] * 3 + ["Condition"] + ["Wish"] * 2 + ["CareRole", "PublicAssistance"])
    assert _one(rep["request"], "Involvement")["properties"]["endDate"] == "2027-03-31"
    out = gv.validate(rep["request"])
    assert out["ok"], out["errors"]
    assert {n["status"] for n in out["nodes"]} == {"Pending"}
    # 手帳の次の更新（年月まで）を書くと止まる
    p["certificates"][0]["nextRenewalDate"] = "2027-11"
    rep = _check(p, original)
    assert not rep["ok"] and any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]


# --- 職員の補足メモ（台帳 G-127 (3)）：職員の言葉のままのメモを原文にして、そこから引用する。入口の点検は今のまま扱える ---

MEMO = """補足メモ（相談支援専門員、2027-02-22）
精神障害者保健福祉手帳 2 級の次の更新は 2027 年 11 月 30 日（手帳で確認）。【確認済み】
計画相談は 2027 年 3 月 31 日までとする（職員の判断で決めた日）。
"""
M1 = "精神障害者保健福祉手帳 2 級の次の更新は 2027 年 11 月 30 日（手帳で確認）"
M2 = "計画相談は 2027 年 3 月 31 日までとする（職員の判断で決めた日）"


def test_a_supplementary_memo_by_the_staff_is_handled_as_an_original():
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": M1, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"},
                   {"quote": M2, "recordKind": "Observation", "certainty": "Unspecified", "informantKind": "Agency"}],
         "certificates": [{"quote": M1, "type": "MentalDisabilityHandbook", "grade": "2", "nextRenewalDate": "2027-11-30"}]}
    for original in (MEMO, _a1() + "\n" + MEMO):  # メモだけでも、面談メモの後ろに付けても
        rep = _check(p, original)
        assert rep["ok"], rep["errors"]
        assert _one(rep["request"], "Certificate")["properties"]["nextRenewalDate"] == "2027-11-30"
        assert gv.validate(rep["request"])["ok"]
    # 職員の判断で決めた日に、Claude が印を足すと止まる（確度は原文の印のまま）
    p["facts"][1]["certainty"] = "Confirmed"
    assert not _check(p, MEMO)["ok"]


# --- 2026-12-30 河原さんの直し：「日」の無い数字を日と読まない。改行をまたぐ日付は読まない。和暦を西暦に換算して認める ---

def _cert(quote_text, value, original=None):
    """引用 1 つと手帳 1 件の案を点検に通す。original を渡さなければ、引用をそのまま 1 行の原文にする。"""
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": quote_text, "recordKind": "Observation", "certainty": "Unspecified", "informantKind": "Agency"}],
         "certificates": [{"quote": quote_text, "type": "Other", "nextRenewalDate": value}]}
    return _check(p, original or "架空のメモ\n" + quote_text + "\n")


@pytest.mark.parametrize("quote,value", [
    ("次の更新は 2027 年 11 月 2 級の手帳", "2027-11-02"),
    ("説明会は 2027 年 11 月 30 名の予定", "2027-11-30"),
    ("2027 年 11 月 2 回目の更新", "2027-11-02"),
    ("2027 年 11 月 30", "2027-11-30"),
    ("2027年11月30 日分の薬", "2027-11-03"),
])
def test_a_number_without_the_word_day_is_not_read_as_a_day(quote, value):
    rep = _cert(quote, value)
    assert not rep["ok"], "「日」の無い数字を日と読んだ：%s → %s" % (quote, value)
    assert any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]


def test_a_date_written_with_separators_is_still_read():
    for written in ("2027-11-02", "2027/11/2", "2027.11.02"):
        assert _cert("次の更新は %s" % written, "2027-11-02")["ok"], written
    for written in ("2027-11-021", "12027-11-02", "2027-11/02"):
        assert not _cert("番号 %s" % written, "2027-11-02")["ok"], written


def test_a_date_across_a_line_break_is_not_read():
    # 行の終わりの「11 月」と、次の行の頭の「2 級」「30 日」は、別の事柄のことがある。行をまたぐ年月日は読まず、職員に聞く
    for second, value in (("2 級の手帳を持っている", "2027-11-02"), ("30 日分の薬が出た", "2027-11-30"), ("30 日", "2027-11-30")):
        original = "架空のメモ\n次の更新は 2027 年 11 月\n%s\n" % second
        for quote in ("次の更新は 2027 年 11 月\n%s" % second, "次の更新は 2027 年 11 月%s" % second):  # 引用が改行を落としていても同じ
            rep = _cert(quote, value, original)
            assert not rep["ok"], (quote, value)
            assert any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]
    # 月末も同じ
    original = "架空のメモ\n有効期間は 2027 年 3\n月末まで\n"
    rep = _cert("有効期間は 2027 年 3月末まで", "2027-03", original)
    assert not rep["ok"] and any("日を職員に聞く" in e for e in rep["errors"]), rep["errors"]
    # 同じ行に書かれていれば通る（行の中の空白は無視する）
    assert _cert("次の更新は 2027 年 11 月  30 日", "2027-11-30")["ok"]


@pytest.mark.parametrize("quote,value", [
    ("次の更新は令和 9 年 11 月 30 日", "2027-11-30"),
    ("交付は令和元年 5 月 1 日", "2019-05-01"),
    ("交付は平成 31 年 4 月 30 日", "2019-04-30"),
    ("交付は平成元年 1 月 8 日", "1989-01-08"),
    ("交付は昭和 64 年 1 月 7 日", "1989-01-07"),
    ("交付は昭和元年 12 月 25 日", "1926-12-25"),
    ("交付は昭和 50 年 4 月 1 日", "1975-04-01"),
    ("次の更新は令和９年１１月３０日", "2027-11-30"),
])
def test_a_japanese_era_date_is_converted_by_the_check_and_noted(quote, value):
    rep = _cert(quote, value)
    assert rep["ok"], rep["errors"]
    assert _one(rep["request"], "Certificate")["properties"]["nextRenewalDate"] == value
    assert any(value in w and "換算" in w and quote[quote.index("は") + 1:][:2] in w for w in rep["warnings"]), rep["warnings"]
    assert gv.validate(rep["request"])["ok"]


@pytest.mark.parametrize("quote,value", [
    ("交付は令和元年 4 月 30 日", "2019-04-30"),   # 令和は 2019-05-01 から
    ("交付は平成 31 年 5 月 1 日", "2019-05-01"),  # 平成は 2019-04-30 まで
    ("交付は平成元年 1 月 7 日", "1989-01-07"),    # 平成は 1989-01-08 から
    ("交付は昭和 64 年 1 月 8 日", "1989-01-08"),  # 昭和は 1989-01-07 まで
    ("交付は昭和元年 12 月 24 日", "1926-12-24"),  # 昭和は 1926-12-25 から
    ("交付は平成 40 年 4 月 1 日", "2028-04-01"),
    ("交付は令和 9 年 2 月 30 日", "2027-02-30"),  # 実在しない日
])
def test_a_japanese_era_date_outside_its_era_stops(quote, value):
    rep = _cert(quote, value)
    assert not rep["ok"], quote
    assert any("元号の期間に合わない" in e or "実在する日" in e for e in rep["errors"]), rep["errors"]


def test_a_japanese_era_date_that_was_converted_wrongly_stops():
    for value in ("2028-11-30", "2027-11-03", "2027-11"):
        rep = _cert("次の更新は令和 9 年 11 月 30 日", value)
        assert not rep["ok"], value


def test_a_japanese_era_month_end_is_converted():
    for quote, month, day in (("有効期間は令和 9 年 3 月末まで", "2027-03", "2027-03-31"), ("有効期間は令和 10 年 2 月末日", "2028-02", "2028-02-29"),
                              ("有効期間は平成 31 年 4 月末まで", "2019-04", "2019-04-30")):
        rep = _cert(quote, month)
        assert rep["ok"], rep["errors"]
        assert _one(rep["request"], "Certificate")["properties"]["nextRenewalDate"] == day
        assert any(day in w and "月の末日" in w and "換算" in w for w in rep["warnings"]), rep["warnings"]
        assert not _cert(quote, day)["ok"], "Claude が自分で末日を書いたら止まる"
    for quote, month in (("有効期間は令和 9 年 3 月末ごろまで", "2027-03"), ("有効期間は令和 9 年 3 月まで", "2027-03"),
                         ("有効期間は平成 31 年 5 月末まで", "2019-05"), ("有効期間は令和元年 4 月末まで", "2019-04")):
        rep = _cert(quote, month)
        assert not rep["ok"], quote


@pytest.mark.parametrize("quote", ["次の更新は R9.11.30", "次の更新は R9 年 11 月 30 日", "次の更新は 令9.11.30", "次の更新は 9 年 11 月 30 日",
                                   "次の更新は H31.4.30"])
def test_abbreviated_era_dates_still_stop(quote):
    assert not _cert(quote, "2027-11-30")["ok"] and not _cert(quote, "2019-04-30")["ok"]


def test_an_era_date_on_an_involvement_is_noted_like_the_month_end():
    quote = "「架空相談室あおば」の計画相談は令和 9 年 3 月 31 日まで"
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
         "involvements": [{"quote": quote, "kind": "CaseManagement", "orgName": "架空相談室あおば", "endDate": "2027-03-31"}]}
    rep = _check(p, "架空のメモ\n%s。【伝聞】\n" % quote)
    assert rep["ok"], rep["errors"]
    assert any("2027-03-31" in w and "換算" in w for w in rep["warnings"]), rep["warnings"]


@pytest.mark.parametrize("quote", ["薬は 2027 年 11 月 30 日分が出た", "入院は 2027 年 11 月 30 日間の予定", "更新は 2027 年 11 月 30 日ごろ",
                                   "更新は 2027 年 11 月 30 日頃", "更新は令和 9 年 11 月 30 日ごろ", "2027 年 11 月 30 日目"])
def test_days_worth_and_around_a_day_are_not_dates(quote):
    rep = _cert(quote, "2027-11-30")
    assert not rep["ok"], quote
