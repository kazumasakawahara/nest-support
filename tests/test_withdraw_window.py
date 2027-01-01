"""取り消しの案を確かめる窓の文と、理由を打つ窓（正典 v0.17。2027-01-01 河原さん。台帳 G-170。計画の 3・4・6 の (オ)）。
DB を使わない。本物の窓は出さない。

- 記録を取り消すときは、一緒に外れるもの（事実・続柄・確認の記録・失効の案）を一つずつ文で出す。数だけにしない
- 「残すもの」に、ほかに根拠がある事実・未確定の事実・同じ書面から入ったほかの記録の件数を出す
- 失効の案が外れて禁忌が有効に戻るときは、【この禁忌は、また有効になる】と出し、最後の一枚にも繰り返す
- 「承認する」を選んでも、まだ書かない。取り消しの印が返り、理由を打つ窓（withdraw_reason）で、理由と一緒に書く
- 窓に出す中身・理由・人の名前・日付は、返事のどこにも入れない
"""
import pytest

from nest import mcp_gate
from nest.gate import approve as ap
from nest.gate import review_window as rw
from nest.gate import window
from tests.test_review_window import APPROVE, CANCEL, CODE, NEXT, OPEN, REJECT, STAFF, call, review, typed, world  # noqa: F401
from tests.test_review_window_text import PLACES, doc_ev, ev, raw, real  # noqa: F401
from tests.test_withdraw_gate import CLIENT, CPF, EXP, EXP2, NGA, NGA2, PER, REC, REC2, REV, _expire, _fact, _rec, _world

CHP = "CHP-" + "5" * 26
WHY = "別の人の書面を取り違えた（架空）"
NG_NODE = {"action": "卵を食べさせる", "riskLevel": "LifeThreatening", "reason": "息が苦しくなる"}
LOUD = {"action": "大きな音を急に出す", "riskLevel": "Panic"}
NOTE = ("  取り消しは、そもそも事実でなかったものに使う（取り違え・別人の書面・読み違い）。\n"
        "  前は事実で、今は当てはまらなくなったものは、失効で扱う。")


def node(label, target):
    return {"changeProposalId": CHP, "kind": "Withdraw", "targetLabel": label, "targetId": target, "payload": "{}",
            "status": "Pending", "origin": "AiExtracted"}


def data(world_, evidence, **over):
    c = world_["change"]
    return raw("ChangeProposal", CHP, node(c["targetLabel"], c["targetId"]), evidence=evidence, withdraw=world_, **over)


# ---- 禁忌を一件 ----

def _ng_world(**over):
    w = _world("NgAction", counts={"NgAction": 1, "CarePreference": 2, "KeyPerson": 1, "Guardianship": 0, "Certificate": 0, "CareRole": 0}, **over)
    w["target"]["node"] = dict(NG_NODE)
    return w


NG = data(_ng_world(), [ev(REC, quote="卵アレルギーがあり、食べると呼吸が苦しくなる。", heardOn="2026-12-01")])
NG_TEXT = """取り消しの案（禁忌・生命に関わる）
  卵を食べさせる
%s
この禁忌の根拠の記録 %s
  引用：「卵アレルギーがあり、食べると呼吸が苦しくなる。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2026-12-01
残すもの
  根拠の記録：1 件（有効のまま残る）。記録そのものが取り違えなら、記録のほうを取り消す
承認すると：この禁忌は、どの表示にも出なくなる。「取り消した禁忌が 1 件」と数だけ出る。
  この後、有効な禁忌は 0 件になる。禁忌は「未確認」と出る。""" % (NOTE, REC)

# ---- 記録（一緒に外れるものを全部出す） ----

RECORD_WORLD = _world(
    dependents=[_fact(**NG_NODE),
                _fact("CarePreference", CPF, category="生活リズム", instruction="21 時に寝る支度を始める"),
                _fact("CarePreference", "CPF-" + "9" * 26, evidence=[_rec(), _rec(REC2)], category="生活リズム", instruction="残る"),
                _fact("Wish", "WSH-" + "1" * 26, status="Pending", content="未確定の願い"),
                _expire(subject={"label": "NgAction", "id": NGA2, "status": "Active", "validTo": "2026-12-20", "node": dict(LOUD)})],
    relations=[{"personId": PER, "kind": "KeyPerson", "status": "Active", "rank": 1, "familyName": "架空", "givenName": "花子",
                "evidence": [{"id": REC, "status": "Active"}]}],
    reviews=[{"id": REV, "domain": "NgAction", "status": "Active", "reviewedAt": "2026-12-01T09:00:00+09:00",
              "confirms": [{"id": REC, "status": "Active"}]}],
    siblings=[{"id": REC2, "status": "Active"}, {"id": "REC-" + "C" * 26, "status": "Pending"}, {"id": "REC-" + "D" * 26, "status": "Active"}],
    expires={NGA2: [{"id": EXP, "day": "2026-12-20", "at": "2026-12-21T00:00:00Z"}]},
    counts={"NgAction": 2, "CarePreference": 2, "KeyPerson": 1, "Guardianship": 0, "Certificate": 0, "CareRole": 0},
    reviewCounts={"NgAction": 1})
RECORD_WORLD["target"]["node"] = {"kind": "Interview", "quote": "卵アレルギーがあり、食べると呼吸が苦しくなる。夜は 21 時に寝る。",
                                  "certainty": "Hearsay", "informantKind": "Family", "heardOn": "2026-12-01"}
RECORD = data(RECORD_WORLD, [ev(REC, quote="卵アレルギーがあり、食べると呼吸が苦しくなる。夜は 21 時に寝る。", heardOn="2026-12-01")])
RECORD_TEXT = """取り消しの案（記録）
  引用：「卵アレルギーがあり、食べると呼吸が苦しくなる。夜は 21 時に寝る。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2026-12-01
%s
一緒に取り消すもの（この記録だけを根拠にしている。5 件）
  1 禁忌（生命に関わる）　卵を食べさせる
  2 推奨ケア（生活リズム）　21 時に寝る支度を始める
  3 失効の案　禁忌（パニックを招く）　大きな音を急に出す
    今の終わりの日：2026-12-20（今は失効）
    取り消すと：終わりの日が無くなる
    【この禁忌は、また有効になる】緊急時の表示の、有効な禁忌に戻る
  4 続柄　本人 %s のキーパーソン　架空 花子
  5 確認の記録（禁忌・確認した日 2026-12-01）
残すもの
  ほかに有効な根拠がある事実：1 件（有効のまま残る）
  この記録を根拠にする未確定の事実：1 件（未確定のまま残る。後で差し戻す）
  同じ書面から入った、ほかの有効・未確定の記録：3 件。別人の書面なら、残りも一件ずつ取り消す（未確定は差し戻す）
承認すると：上の記録と 5 件は、どの表示にも出なくなる。数だけ出る。
  この後、有効なキーパーソンは 0 件になる。キーパーソンは「未確認」と出る。""" % (NOTE, CODE)

# ---- 承認済みの失効の案 ----


def _exp_world(day="2026-12-20", valid_to="2026-12-20", rows=None, today="2027-01-01", label="NgAction", target=EXP):
    w = _world("ChangeProposal", expires={NGA2: [{"id": i, "day": d, "at": at} for i, d, at in
                                                 (rows or [(EXP, day, "2026-12-21T00:00:00Z")])]}, today=today)
    w["change"]["targetId"] = target
    w["target"] = {"label": "ChangeProposal", "id": target, "status": "Active", "mine": True, "node": {}, "kind": "Expire", "day": day,
                   "subject": {"label": label, "id": NGA2, "status": "Active", "validTo": valid_to,
                               "node": dict(NG_NODE) if label == "NgAction" else {"category": "落ち着く方法", "instruction": "音楽を聴いてもらう"}}}
    return w


EXPIRE = data(_exp_world(), [ev(REC, quote="母から、卵はもう食べられるようになったと聞いた。", heardOn="2026-12-20")])
EXPIRE_TEXT = """取り消しの案（承認済みの失効の案）
  禁忌（生命に関わる）　卵を食べさせる
  今の終わりの日：2026-12-20（今は失効）
  取り消すと：終わりの日が無くなる
  【この禁忌は、また有効になる】緊急時の表示の、有効な禁忌に戻る
%s
失効の案の根拠の記録 %s
  引用：「母から、卵はもう食べられるようになったと聞いた。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2026-12-20
承認すると：この失効の案は、無かったことになる。""" % (NOTE, REC)

KINDS = [("禁忌", NG, NG_TEXT), ("記録", RECORD, RECORD_TEXT), ("承認済みの失効の案", EXPIRE, EXPIRE_TEXT)]


@pytest.mark.parametrize("name, found, model", KINDS, ids=[k[0] for k in KINDS])
def test_the_words_of_the_withdraw_window_are_the_model_to_the_letter(name, found, model):
    assert rw.compose(found, PLACES) == model


@pytest.mark.parametrize("name, found, model", KINDS, ids=[k[0] for k in KINDS])
def test_no_english_value_and_no_other_id_is_in_the_window(name, found, model):
    made = rw._found(found, rw.compose(found, PLACES))
    text = "\n".join((made["head"], made["recap"], made["text"]))
    for word in ("Withdraw", "Expire", "NgAction", "CarePreference", "ChangeProposal", "payload", "Pending", "Active", "Inactive",
                 "LifeThreatening", "Hearsay", "KeyPerson", NGA, NGA2, CPF, EXP, PER, REV, CLIENT, "{"):
        assert word not in text, word
    assert CHP not in text and all(sheet.count(CHP) == 1 for sheet in rw.sheets(made)), "案の ID は、枚ごとに末尾の一度だけ"


def test_the_head_the_foot_what_is_decided_and_what_the_gate_must_see_again():
    found = rw._found(RECORD, rw.compose(RECORD, PLACES))
    assert found["head"] == "%s の未確定を確かめる（1 件）" % CODE and found["foot"] == "（対象の ID：%s）" % CHP
    assert found["recap"] == ("確かめているもの：取り消しの案（記録）　「卵アレルギーがあり、食べると呼吸が苦しくなる。夜は 21 時に寝る。」"
                              "　一緒に取り消すもの 5 件　【この禁忌は、また有効になる】")
    assert found["expect"] == {"withdraw": ap.withdraw_mark(ap.withdraw_plan(RECORD_WORLD))} and found["withdraw"] is True
    assert rw._found(NG, rw.compose(NG, PLACES))["recap"] == "確かめているもの：取り消しの案（禁忌・生命に関わる）　卵を食べさせる"
    assert rw._found(EXPIRE, rw.compose(EXPIRE, PLACES))["recap"] == (
        "確かめているもの：取り消しの案（承認済みの失効の案）　禁忌（生命に関わる）　卵を食べさせる　【この禁忌は、また有効になる】")


def test_a_record_with_nothing_on_it_says_so():
    w = _world()
    w["target"]["node"] = {"kind": "Interview"}
    text = rw.compose(data(w, [ev(REC)]), PLACES)
    assert "一緒に取り消すもの：無い\n" in text and "残すもの" not in text
    assert text.endswith("承認すると：上の記録は、どの表示にも出なくなる。数だけ出る。")


def test_a_review_that_leaves_an_empty_domain_unconfirmed_is_told():
    w = _world(reviews=[{"id": REV, "domain": "NgAction", "status": "Active", "reviewedAt": "2026-12-01T09:00:00+09:00",
                         "confirms": [{"id": REC, "status": "Active"}]}],
               counts={"NgAction": 0, "CarePreference": 1, "KeyPerson": 1, "Guardianship": 0, "Certificate": 0, "CareRole": 0},
               reviewCounts={"NgAction": 1})
    text = rw.compose(data(w, [ev(REC)]), PLACES)
    assert "  1 確認の記録（禁忌・確認した日 2026-12-01）\n    禁忌は、確認済み（0 件）から、未確認に変わる\n" in text


def test_a_pending_expire_proposal_on_the_fact_is_told():
    w = _ng_world(pendingChanges=[{"id": EXP2, "kind": "Expire"}])
    w["counts"]["NgAction"] = 2
    text = rw.compose(data(w, [ev(REC)]), PLACES)
    assert ("残すもの\n  根拠の記録：1 件（有効のまま残る）。記録そのものが取り違えなら、記録のほうを取り消す\n"
            "  この禁忌の未確定の失効の案：1 件（未確定のまま残る。取り消しの後、差し戻す）\n") in text and EXP2 not in text
    assert "0 件になる" not in text


def test_a_fact_that_goes_with_the_record_takes_its_expire_proposal_without_valid_again():
    subject = {"label": "NgAction", "id": NGA, "status": "Active", "validTo": "2026-12-20", "node": dict(NG_NODE)}
    w = _world(dependents=[_fact(**NG_NODE), _expire(subject=subject)], expires={NGA: [{"id": EXP, "day": "2026-12-20", "at": "2026-12-21T00:00:00Z"}]})
    w["target"]["node"] = {"kind": "Interview"}
    text = rw.compose(data(w, [ev(REC)]), PLACES)
    assert "  2 失効の案　禁忌（生命に関わる）　卵を食べさせる\n    対象ごと取り消す（終わりの日は決め直さない）\n" in text
    assert "また有効になる" not in text


# (オ) 取り消すと、の行の出し分け
FIRST, SECOND = (EXP, "2027-03-31", "2026-12-01T00:00:00Z"), (EXP2, "2027-06-30", "2026-12-10T00:00:00Z")


@pytest.mark.parametrize("w, lines", [
    (_exp_world(), ["  取り消すと：終わりの日が無くなる", "  【この禁忌は、また有効になる】緊急時の表示の、有効な禁忌に戻る"]),
    (_exp_world("2026-12-20", "2026-12-20", [(EXP, "2027-03-31", "2026-12-01T00:00:00Z"), (EXP2, "2026-12-20", "2026-12-10T00:00:00Z")], target=EXP2),
     ["  取り消すと：終わりの日が 2027-03-31 に戻る", "  【この禁忌は、また有効になる】2027-03-31 までは、有効な禁忌として出る"]),
    (_exp_world("2027-03-31", "2027-03-31"), ["  取り消すと：終わりの日が無くなる。今も有効で、この先も有効のまま"]),
    (_exp_world("2027-06-30", "2027-06-30", [FIRST, SECOND], target=EXP2),
     ["  取り消すと：終わりの日が 2027-03-31 に戻る。今も有効で、2027-03-31 までは有効のまま"]),
    (_exp_world("2026-12-20", "2026-12-20", [(EXP, "2026-11-30", "2026-12-01T00:00:00Z"), (EXP2, "2026-12-20", "2026-12-10T00:00:00Z")], target=EXP2),
     ["  取り消すと：終わりの日が 2026-11-30 に戻る。失効のまま（失効の日付が変わる）"]),
    (_exp_world("2027-06-30", "2027-06-30", [(EXP, "2026-11-30", "2026-12-01T00:00:00Z"), SECOND], target=EXP2),
     ["  取り消すと：終わりの日が 2026-11-30 に戻る", "  【この禁忌は、失効になる】今日から、失効として出る"]),
    (_exp_world("2027-03-31", "2027-06-30", [FIRST, SECOND]), ["  取り消すと：終わりの日は変わらない。後の失効の案 %s が残る" % EXP2]),
], ids=["空・失効から有効", "先の日・失効から有効", "空・有効のまま", "先の日・有効のまま", "前の日・失効のまま", "前の日・有効から失効", "変わらない"])
def test_what_withdrawing_an_expire_proposal_does_is_told_for_each_case(w, lines):
    text = rw.compose(data(w, [ev(REC)]), PLACES).split("\n")
    at = next(i for i, l in enumerate(text) if l.startswith("  取り消すと："))
    assert text[at:at + len(lines)] == lines and not text[at + len(lines)].startswith("  【")


def test_a_care_preference_is_named_as_such():
    text = rw.compose(data(_exp_world(label="CarePreference"), [ev(REC)]), PLACES)
    assert "  推奨ケア（落ち着く方法）　音楽を聴いてもらう\n" in text
    assert "  【この推奨ケアは、また有効になる】有効な推奨ケアに戻る\n" in text and "緊急時" not in text


def test_a_plan_with_a_problem_is_told_and_cannot_be_approved():
    w = _exp_world(valid_to="2027-12-31")
    found = rw._found(data(w, [ev(REC)]), rw.compose(data(w, [ev(REC)]), PLACES))
    assert "承認できない" in found["text"] and "差し戻す" in found["text"] and found["blocked"] is True


def test_many_things_are_shown_in_pages_with_what_is_decided_on_the_last():
    w = _world(dependents=[_fact("NgAction", "NGA-%026d" % n, action="架空の禁忌 %03d を、長い文で書いたもの。" % n, riskLevel="Panic") for n in range(40)])
    w["target"]["node"] = {"kind": "Interview"}
    found = rw._found(data(w, [ev(REC)]), rw.compose(data(w, [ev(REC)]), PLACES))
    pages = rw.sheets(found)
    assert len(pages) > 2 and all("  %d 禁忌（パニックを招く）　架空の禁忌 %03d" % (n + 1, n) in found["text"] for n in range(40)), "数だけにしない"
    assert pages[-1].startswith("%s\n\n%s\n\n" % (found["head"], found["recap"])) and "一緒に取り消すもの 40 件" in found["recap"]
    assert all(p.startswith(found["head"]) and p.endswith(found["foot"]) for p in pages)


def test_a_record_of_another_agency_shows_its_provider():
    w = _world()
    w["target"]["node"] = {"kind": "Document"}
    text = rw.compose(data(w, [doc_ev(REC)]), PLACES)
    assert "  出どころ：他の機関の書面\n  提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）" in text


# ---- 受付の道具を通して（窓の文の組み立ては本物） ----

SECRET = ("卵", "花子", "架空 花子", "21 時", "大きな音", "取り違え", "別の人", "2026-12-20", "2026-12-01")


def clean(text):
    for word in SECRET:
        assert word not in text, "窓に出す中身・理由・名前・日付が返事にある：%s" % word


@pytest.fixture
def seen(real, monkeypatch):  # noqa: F811
    real["raw"] = RECORD
    box = {"approve": [], "gate": None}

    def plain_approve(driver, staff, target_, request_id, **kw):
        box["approve"].append((staff, target_, kw))
        return {"ok": True, "errors": [], "selfApproval": True, "relations": [], "shown": []}

    def fake_approve(driver, staff, target_, request_id, reason, **kw):
        box["approve"].append((staff, target_, dict(kw, reason=reason)))
        if box["gate"]:
            return box["gate"]
        plan = ap.withdraw_plan(RECORD_WORLD)
        return {"ok": True, "errors": [], "selfApproval": True, "relations": [], "shown": [{"quote": "卵アレルギー"}],
                "withdrawn": {k: plan[k] for k in ("items", "relations", "validTo", "restored", "kept")}}
    monkeypatch.setattr(ap, "approve", plain_approve)
    monkeypatch.setattr(ap, "approve_withdraw", fake_approve)
    rw.WITHDRAW_STORE.clear()
    real["box"] = box
    return real


def _chosen(seen):
    seen["world"]["set_screen"](NEXT, APPROVE)   # 記録の取り消しの窓は二枚。承認のボタンは最後の一枚にだけ
    is_error, text, out = review(CHP)
    assert not is_error and not out["ok"] and out["decision"] == "withdraw" and out["withdrawToken"], text
    assert seen["box"]["approve"] == [], "承認するを選んでも、理由を打つまで何も書かない"
    clean(text)
    return out["withdrawToken"], out


def reason(token, code=CODE):
    return call("withdraw_reason", {"code": code, "withdraw_token": token})


def test_the_tool_takes_no_reason():
    import inspect
    assert list(inspect.signature(mcp_gate.withdraw_reason).parameters) == ["code", "withdraw_token"], "理由を引数で受けない"


def test_choosing_approve_writes_nothing_and_tells_to_open_the_reason_window(seen):
    token, out = _chosen(seen)
    assert "withdraw_reason" in out["next"] and "理由" in out["next"] and "尋ねない" in out["next"]
    assert "何も変えていない" in out["summary"] and CHP in out["summary"]
    first, last = seen["world"]["screen"].calls
    assert "一緒に取り消すもの（この記録だけを根拠にしている。5 件）" in first[4] and first[5:] == ["やめる", "次へ"]
    assert "確かめているもの：取り消しの案（記録）" in last[4] and last[5:] == ["やめる", "差し戻す", "承認する"]


def test_the_reason_typed_in_the_window_approves_once_and_is_never_returned(seen):
    token, _ = _chosen(seen)
    seen["world"]["set_screen"](typed("  " + WHY + " "))
    is_error, text, out = reason(token)
    assert not is_error and out["ok"] and out["decision"] == "withdrawn", text
    ((staff, target_, kw),) = seen["box"]["approve"]
    assert staff == STAFF and target_ == {"label": "ChangeProposal", "id": CHP}
    assert kw["reason"] == WHY and kw["expect"] == {"withdraw": ap.withdraw_mark(ap.withdraw_plan(RECORD_WORLD))}
    assert sorted(i["id"] for i in out["withdrawn"]) == sorted([REC, NGA, CPF, EXP, REV]) and out["relations"] == [{"label": "Person", "id": PER}]
    assert out["restored"] == [{"label": "NgAction", "id": NGA2}]
    assert out["kept"]["pending"] == [{"label": "Wish", "id": "WSH-" + "1" * 26}]
    assert out["kept"]["siblings"] == {"active": [REC2, "REC-" + "D" * 26], "pending": ["REC-" + "C" * 26]}
    for word in ("取り消した", CHP, "5 件"):
        assert word in out["summary"], word
    for word in ("同じ書面", "続けるか", "有効に戻った"):
        assert word in out["next"], word
    clean(text)
    (argv,) = seen["world"]["screen"].calls
    assert argv[2] == window.INPUT_SCRIPT and argv[5:] == ["やめる", "取り消す"]
    for word in (CHP, "200 字まで", "Claude には渡らない", "人の名前は書かない", "取り違えた"):
        assert word in argv[4], word


@pytest.mark.parametrize("text_in, kind", [("", "empty"), ("   ", "empty"), ("だめ", "short"), ("あ" * 201, "long")])
def test_a_reason_that_cannot_be_used_writes_nothing_and_gives_a_new_token(seen, text_in, kind):
    token, _ = _chosen(seen)
    seen["world"]["set_screen"](typed(text_in))
    is_error, text, out = reason(token)
    assert not out["ok"] and out["reason"] == kind and out["withdrawToken"] and out["withdrawToken"] != token
    assert seen["box"]["approve"] == [] and "withdraw_reason" in out["next"] and "reject_reason" not in out["next"]
    seen["world"]["set_screen"](typed(WHY))
    _, text, out = reason(out["withdrawToken"])
    assert out["ok"] and len(seen["box"]["approve"]) == 1
    clean(text)


@pytest.mark.parametrize("reply, kind", [(CANCEL, "declined"), (OSError("x"), "unavailable")])
def test_stopping_at_the_reason_window_writes_nothing(seen, reply, kind):
    token, _ = _chosen(seen)
    seen["world"]["set_screen"](reply)
    is_error, text, out = reason(token)
    assert not out["ok"] and out["window"] == kind and "withdrawToken" not in out and seen["box"]["approve"] == []
    assert "何も変えていない" in out["summary"]


def test_a_reason_window_that_runs_out_of_time_writes_nothing_and_keeps_a_token(seen):
    token, _ = _chosen(seen)
    seen["world"]["set_screen"](OPEN)
    clock = iter([0.0, 0.0] + [200.0] * 50)
    import nest.gate.window as w
    real_now = w.now
    w.now = lambda: next(clock)
    try:
        is_error, text, out = reason(token)
    finally:
        w.now = real_now
    assert not out["ok"] and out["window"] == "timeout" and out["withdrawToken"] and seen["box"]["approve"] == []


def test_the_token_works_once_and_only_for_its_person(seen):
    token, _ = _chosen(seen)
    is_error, text, out = reason(token, code="C-2B4D6F")
    assert not out["ok"] and out["restart"] and seen["box"]["approve"] == []
    seen["world"]["set_screen"](typed(WHY))
    _, _, out = reason(token)
    assert not out["ok"] and out["restart"] and seen["box"]["approve"] == [], "別の本人で使おうとした印は、使い切り"
    _, _, out = reason("無い印")
    assert not out["ok"] and out["restart"] and "取り消しの印" in "".join(out["errors"])


def test_what_changed_after_the_window_is_not_written(seen):
    token, _ = _chosen(seen)
    more = _world(dependents=RECORD_WORLD["dependents"] + [_fact("NgAction", "NGA-" + "C" * 26, action="後から足された禁忌", riskLevel="Panic")],
                  **{k: RECORD_WORLD[k] for k in ("relations", "reviews", "siblings", "expires", "counts", "reviewCounts")})
    more["target"]["node"] = RECORD_WORLD["target"]["node"]
    seen["raw"] = data(more, RECORD["evidence"])
    seen["world"]["set_screen"](typed(WHY))
    is_error, text, out = reason(token)
    assert not out["ok"] and out["restart"] and seen["box"]["approve"] == [] and "変わった" in "".join(out["errors"])
    clean(text)


def test_what_the_gate_stops_is_returned_without_the_words(seen):
    token, _ = _chosen(seen)
    seen["box"]["gate"] = {"ok": False, "errors": ["ChangeProposal %s の対象が、窓を出した後に変わった。何も変えていない" % CHP]}
    seen["world"]["set_screen"](typed(WHY))
    is_error, text, out = reason(token)
    assert not out["ok"] and CHP in "".join(out["errors"]) and "何も変えていない" in out["summary"]
    clean(text)


def test_rejecting_a_withdraw_goes_the_usual_way(seen):
    seen["world"]["set_screen"](NEXT, REJECT)
    is_error, text, out = review(CHP)
    assert out["decision"] == "reject" and out["rejectToken"] and "withdrawToken" not in out and seen["box"]["approve"] == []


def test_a_plan_with_a_problem_has_no_approve_button(seen):
    w = _exp_world(valid_to="2027-12-31")
    seen["raw"] = data(w, [ev(REC)])
    seen["world"]["set_screen"](APPROVE)
    is_error, text, out = review(CHP)
    (argv,) = seen["world"]["screen"].calls
    assert argv[5:] == ["やめる", "差し戻す"] and not out["ok"] and "withdrawToken" not in out and seen["box"]["approve"] == []


def test_an_expire_proposal_is_still_approved_in_one_step(seen, monkeypatch):
    from tests.test_expire_window import PAST
    seen["raw"] = dict(PAST, id=CHP, node=dict(PAST["node"], changeProposalId=CHP))
    seen["world"]["set_screen"](APPROVE)
    is_error, text, out = review(CHP)
    assert len(seen["box"]["approve"]) == 1 and "reason" not in seen["box"]["approve"][0][2] and "withdrawToken" not in out
