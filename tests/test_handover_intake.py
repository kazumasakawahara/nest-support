"""交代の案（changes の Handover）の入口の点検とゲートの検査（2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない。

- 案に書けるのは、補足メモの決まった一行だけ
    交代：「キーパーソンの交代：〈前の人〉から〈次の人〉へ（順位 n、YYYY年M月D日から）」。終わりの日は、受付がその前の日と計算する
    終わりだけ：「キーパーソンの終わり：〈前の人〉（順位 n、YYYY年M月D日まで）」
- 年・月・日がそろっていなければ止める。全角の数字、「、」「。」「・」の違いは許す。和暦も読む
- 〈前の人〉〈次の人〉は、続柄の語ちょうど一つか「既にいる人」。原文の一行がそれだけであること
- 前の人は、受付が順位で読んだ一本（previous）。案に人の ID・名前を書かない
- 次の人：新しい人（newPeople。続柄の引用と照らす）か、既にいる人（職員が窓で選ぶ）
"""
import json

import pytest

from nest.gate import intake
from nest.gate import validate as gv

CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
PREV = "PER-" + "3" * 26
NEXT = "PER-" + "7" * 26
MEMO = "キーパーソンの交代：母から姉へ（順位 1、2027年1月10日から）"
END = "キーパーソンの終わり：母（順位 1、2027年1月10日まで）"
KIN = "姉から電話があった。"
PREVIOUS = {"personId": PREV}


def _case(memo=MEMO, new=None, line=None, **change):
    """new：新しい人の続柄 (種類, 引用)。無ければ、次の人は既にいる人（窓で選ぶ）"""
    facts = [{"quote": memo, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}]
    lines = ["架空の補足メモ（例）", "2027-01-02"]
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "facts": facts, "changes": [dict({"kind": "Handover", "quote": memo}, **change)]}
    if new:
        facts.append({"quote": new[1], "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "sister"})
        p["newPeople"] = [{"ref": "sister", "relation": {"kind": new[0], "quote": new[1]}}]
        p["changes"][0].setdefault("successor", "sister")
        lines.append(new[1] + "【伝聞】")
    lines.append((line or memo) + "【確認済み】")
    return p, "\n".join(lines) + "\n"


def _check(person=NEXT, previous=PREVIOUS, **kw):
    p, original = _case(**kw)
    return intake.check(p, original, ACTOR, "req-h", existing_person_id=person, previous=previous)


def _stops(rep, *words):
    assert not rep["ok"], "通ってしまった"
    assert any(all(w in e for w in words) for e in rep["errors"]), rep["errors"]


def _change(req):
    (node,) = [n for n in req["nodes"] if n["label"] == "ChangeProposal"]
    return node, json.loads(node["properties"]["payload"])


# ---- 補足メモの一行を読む ----

@pytest.mark.parametrize("memo, want", [
    (MEMO, ("Handover", "母", "姉", 1, "2027-01-10")),
    ("キーパーソンの交代:母から姉へ(順位1,2027年1月10日から)", ("Handover", "母", "姉", 1, "2027-01-10")),
    ("キーパーソンの交代：母から姉へ（順位１。２０２７年１月１０日から）", ("Handover", "母", "姉", 1, "2027-01-10")),
    ("キーパーソンの交代：母から姉へ（順位 2・2027年12月1日から）", ("Handover", "母", "姉", 2, "2027-12-01")),
    ("キーパーソンの交代：母から既にいる人へ（順位 1、令和9年1月10日から）", ("Handover", "母", "既にいる人", 1, "2027-01-10")),
    ("キーパーソンの交代：既にいる人から姉へ（順位 1、2027年1月10日から）", ("Handover", "既にいる人", "姉", 1, "2027-01-10")),
    (END, ("End", "母", None, 1, "2027-01-10")),
    ("キーパーソンの終わり：既にいる人（順位 ２、２０２７年２月２８日まで）", ("End", "既にいる人", None, 2, "2027-02-28"))])
def test_the_memo_line_is_read(memo, want):
    h = intake.handover_of(memo)
    assert (h["form"], h["prev"], h["next"], h["rank"], h["day"]) == want


@pytest.mark.parametrize("memo", ["キーパーソンの交代：母から姉へ（順位 1、2027年1月から）", "キーパーソンの交代：母から姉へ（順位 1、1月10日から）",
                                  "キーパーソンの交代：母から姉へ（順位 1、来月から）", "キーパーソンの交代：母から姉へ（順位 1、2027年2月30日から）",
                                  "キーパーソンの終わり：母（順位 1、2027年1月まで）"])
def test_a_date_without_year_month_and_day_stops_and_asks_the_staff(memo):
    assert intake.handover_of(memo)["day"] is None
    _stops(_check(memo=memo), "年・月・日", "職員に")


@pytest.mark.parametrize("memo", ["キーパーソンの交代：母から姉へ", "キーパーソンの交代：母から姉へ（2027年1月10日から）",
                                  "キーパーソンの交代：母、姉（順位 1、2027年1月10日から）", "キーパーソンの交代：母から姉へ（順位 1、2027年1月10日まで）",
                                  "キーパーソンの終わり：母（順位 1、2027年1月10日から）", "キーパーソンの交代は母から姉へ（順位 1、2027年1月10日から）"])
def test_a_memo_in_another_form_stops(memo):
    assert intake.handover_of(memo) is None
    _stops(_check(memo=memo), "書き方が違う", "キーパーソンの交代：〈前の人〉から〈次の人〉へ（順位 n、YYYY年M月D日から）")


@pytest.mark.parametrize("memo", ["キーパーソンの交代：母ではなく父から姉へ（順位 1、2027年1月10日から）", "キーパーソンの交代：母から姉か兄へ（順位 1、2027年1月10日から）",
                                  "キーパーソンの交代：前の人から姉へ（順位 1、2027年1月10日から）", "キーパーソンの終わり：母と父（順位 1、2027年1月10日まで）"])
def test_a_name_that_is_not_one_word_of_the_list_stops(memo):
    _stops(_check(memo=memo), "続柄の語", "ちょうど一つ")


def test_a_fact_of_the_original_is_not_a_handover():
    quote = "4 月 1 日からは、姉がキーパーソンになる。"
    _stops(_check(memo=quote), "補足メモの一行", "キーパーソンの交代：")


def test_the_memo_must_be_a_line_of_its_own():
    _stops(_check(line="前は、%s という話だった" % MEMO), "原文の一行がそれだけ")


def test_the_memo_must_be_a_fact_and_not_a_guess_and_the_proposal_an_own_record():
    p, original = _case()
    p["facts"] = [dict(p["facts"][0], quote="架空の補足メモ（例）")]
    rep = intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS)
    _stops(rep, "changes 1", "案の事実の引用")
    p, original = _case()
    p["facts"][0].update(certainty="Inference")
    original = original.replace("【確認済み】", "【推測】")
    _stops(intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS), "推測")


def test_only_one_handover_and_nothing_else_alongside():
    p, original = _case()
    p["changes"].append(dict(p["changes"][0]))
    _stops(intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS), "一件だけ")
    p, original = _case()
    p["ngActions"] = [{"quote": MEMO, "action": "x", "riskLevel": "Discomfort"}]
    _stops(intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS), "それだけで出す", "ngActions")
    p, original = _case()
    p["changes"][0]["targetId"] = PREV
    _stops(intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS), "targetId", "項目は無い")


# ---- 次の人が既にいる人 ----

def test_before_the_choice_it_stops_and_says_what_to_choose():
    rep = _check(person=None)
    assert not rep["ok"] and rep["request"] is None
    assert [e for e in rep["errors"] if e.startswith(intake.PERSON_CHOICE_ERROR)] == rep["errors"]
    assert rep["needsPersonChoice"] == {"kind": "KeyPerson", "rank": 1, "name": "姉", "handover": True}


def test_the_previous_person_is_read_by_the_desk_and_not_written_in_the_proposal():
    _stops(_check(previous=None), "前の人", "受付")
    p, original = _case()
    p["changes"][0]["previousPersonId"] = PREV
    _stops(intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS), "previousPersonId", "項目は無い")


def test_the_request_ends_the_previous_line_the_day_before_and_starts_the_next_on_the_day():
    rep = _check()
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    node, payload = _change(req)
    assert node["origin"] == "AiExtracted"
    assert node["properties"]["kind"] == "Handover" and node["properties"]["targetLabel"] == "Person" and node["properties"]["targetId"] == PREV
    assert payload == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-09", "successorPersonId": NEXT}
    rels = req["relationships"]
    assert {"type": "TARGETS", "from": node["ref"], "to": {"label": "Person", "id": PREV}} in rels
    assert {"type": "ABOUT", "from": node["ref"], "to": {"label": "Client", "id": CLIENT}} in rels
    assert {"type": "EVIDENCED_BY", "from": node["ref"], "to": "fact-1"} in rels
    (line,) = [r for r in rels if r["type"] == "RELATED_TO"]
    assert line["from"] == {"label": "Person", "id": NEXT} and line["origin"] == "AiExtracted"
    assert line["properties"] == {"kind": "KeyPerson", "rank": 1, "since": "2027-01-10", "certainty": "Confirmed", "evidenceRecordIds": ["fact-1"]}
    assert [n["label"] for n in req["nodes"]] == ["Record", "ChangeProposal"]
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    assert {n["label"]: n["status"] for n in out["nodes"]} == {"Record": "Pending", "ChangeProposal": "Pending"}
    (line,) = [r for r in out["relationships"] if r["type"] == "RELATED_TO"]
    assert line["properties"]["status"] == "Pending"


def test_the_previous_and_the_next_person_cannot_be_the_same():
    _stops(_check(person=PREV), "前の人と次の人が同じ")


def test_an_end_alone_has_no_next_person():
    rep = _check(memo=END, person=None)
    assert rep["ok"], rep["errors"]
    node, payload = _change(rep["request"])
    assert payload == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-10"}
    assert not [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]
    assert gv.validate(rep["request"])["ok"]
    _stops(_check(memo=END, person=None, successor="sister"), "終わりだけ", "successor")
    _stops(_check(memo=END, person=None, new=("Sibling", KIN)), "終わりだけ")


# ---- 次の人が新しい人 ----

def test_a_new_person_is_the_next_one_when_the_quote_reads_as_that_name():
    rep = _check(person=None, new=("Sibling", KIN))
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    node, payload = _change(req)
    assert payload == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-09", "successorPersonId": "sister"}
    lines = {r["properties"]["kind"]: r for r in req["relationships"] if r["type"] == "RELATED_TO"}
    assert set(lines) == {"Sibling", "KeyPerson"} and lines["KeyPerson"]["from"] == "sister" and "origin" not in lines["KeyPerson"]
    assert lines["KeyPerson"]["properties"]["since"] == "2027-01-10" and lines["KeyPerson"]["properties"]["evidenceRecordIds"] == ["fact-1"]
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    assert all(r["properties"]["status"] == "Pending" for r in out["relationships"] if r["type"] == "RELATED_TO")


@pytest.mark.parametrize("new, words", [
    (("Sibling", "兄から電話があった。"), ("同じ語",)),
    (("Sibling", "姉の友人から電話があった。"), ("すぐ後ろ",)),
    (("Sibling", "姉と兄から電話があった。"), ("二つ以上",))])
def test_a_new_person_whose_quote_does_not_read_as_the_name_stops(new, words):
    _stops(_check(person=None, new=new), *words)


def test_a_new_next_person_is_not_the_one_already_there_and_carries_no_key_person_of_its_own():
    memo = "キーパーソンの交代：母から既にいる人へ（順位 1、2027年1月10日から）"
    _stops(_check(person=None, memo=memo, new=("Sibling", KIN)), "既にいる人", "新しい人")
    p, original = _case(new=("Sibling", KIN))
    p["newPeople"][0]["relation"] = [{"kind": "Sibling", "quote": KIN}, {"kind": "KeyPerson", "quote": MEMO, "rank": 1}]
    _stops(intake.check(p, original, ACTOR, "r", previous=PREVIOUS), "KeyPerson", "交代の案が作る")
    p, original = _case(new=("Sibling", KIN))
    p["changes"][0]["successor"] = "brother"
    _stops(intake.check(p, original, ACTOR, "r", previous=PREVIOUS), "successor", "newPeople")
    p, original = _case(new=("Sibling", KIN))
    del p["changes"][0]["successor"]
    _stops(intake.check(p, original, ACTOR, "r", existing_person_id=NEXT, previous=PREVIOUS), "successor")


# ---- ゲートの検査 ----

def _req(**kw):
    rep = _check(**kw)
    assert rep["ok"], rep["errors"]
    return rep["request"]


def _gate_stops(req, *words):
    out = gv.validate(req)
    assert not out["ok"], "通ってしまった"
    assert any(all(w in e for w in words) for e in out["errors"]), out["errors"]


def _set_payload(req, **change):
    node, payload = _change(req)
    payload.update(change)
    node["properties"]["payload"] = json.dumps({k: v for k, v in payload.items() if v is not None})
    return req


def test_the_gate_stops_a_payload_with_other_keys_or_values():
    _gate_stops(_set_payload(_req(), validTo="2027-01-09"), "payload")
    _gate_stops(_set_payload(_req(), kind="Sibling"), "payload")
    _gate_stops(_set_payload(_req(), rank=0), "payload")
    _gate_stops(_set_payload(_req(), until="2027-02-30"), "payload")
    _gate_stops(_set_payload(_req(), successorPersonId="だれか"), "payload")
    req = _req()
    _change(req)[0]["properties"]["targetLabel"] = "NgAction"
    _gate_stops(req, "targetLabel", "Person")


def test_the_gate_stops_a_handover_whose_next_line_is_missing_or_differs():
    req = _req()
    req["relationships"] = [r for r in req["relationships"] if r["type"] != "RELATED_TO"]
    _gate_stops(req, "次の人", "RELATED_TO")
    for key, value in (("rank", 2), ("since", "2027-01-11")):
        req = _req()
        next(r for r in req["relationships"] if r["type"] == "RELATED_TO")["properties"][key] = value
        _gate_stops(req, "次の人", "RELATED_TO")
    _gate_stops(_set_payload(_req(), successorPersonId=PREV), "前の人と次の人が同じ")


def test_the_gate_stops_a_handover_whose_record_is_not_the_memo_line_or_differs_from_it():
    req = _req()
    next(n for n in req["nodes"] if n["label"] == "Record")["properties"].update(quote="姉に替わると聞いた。", text="姉に替わると聞いた。")
    _gate_stops(req, "補足メモの決まった一行")
    _gate_stops(_set_payload(_req(), until="2027-01-08"), "補足メモの決まった一行")
    _gate_stops(_set_payload(_req(), rank=2), "補足メモの決まった一行")
    req = _req()
    next(r for r in req["relationships"] if r["type"] == "EVIDENCED_BY")["to"] = {"label": "Record", "id": "REC-" + "5" * 26}
    # 2027-01-02 河原さん（直し 1。台帳 G-184）：既にある記録一件を根拠にする形は、依頼の検査を通す。その記録が補足メモの一行だけか・
    # 有効か・推測でないかは、書く前に DB を読んで確かめる（write._check_handover。tests/test_handover_held.py）。二件は止める
    assert gv.validate(req)["ok"], gv.validate(req)["errors"]
    req["relationships"].append({"type": "EVIDENCED_BY", "from": _change(req)[0]["ref"], "to": {"label": "Record", "id": "REC-" + "6" * 26}})
    _gate_stops(req, "一件だけ")
    req = _req()
    next(n for n in req["nodes"] if n["label"] == "Record")["properties"]["certainty"] = "Inference"
    _gate_stops(req, "推測")


def test_the_gate_stops_a_handover_made_by_a_person_directly():
    req = _req()
    _change(req)[0]["origin"] = "Human"
    _gate_stops(req, "AiExtracted")


def test_a_key_person_line_with_a_handover_memo_but_no_handover_proposal_stops():
    req = _req()
    req["nodes"] = [n for n in req["nodes"] if n["label"] != "ChangeProposal"]
    req["relationships"] = [r for r in req["relationships"] if r["from"] != "change-1"]
    _gate_stops(req, "KeyPerson", "補足メモの決まった一行")
