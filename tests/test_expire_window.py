"""失効の案を確かめる窓の文と、端末の道具（2027-01-01 河原さん。台帳 G-167。計画 `docs/proposals/2027-01-01-expire-plan.md` の 3）。
DB を使わない。本物の窓は出さない。

- 窓の順：本人の仮名 → 種類と危険度 → 前の事実の文 → 終わりの日（今と新しい） → 終わりの日の出どころ → 承認するとどう出るか →
  根拠の引用（記録の引用を全部） → 確度／情報源 → 出どころと提供元 → 日付 → この禁忌を登録したときの根拠の記録の件数
- 終わりの日の出どころ（根拠の引用に書かれた日付・根拠の記録の聞いた日・出来事の日のどれか）を一行で出す
- 英語の値・対象の禁忌の ID・機関の番号は出さない。窓に出す中身は、返事に入れない
- 書く直前に、対象の終わりの日が窓を出した時と同じであることを、ゲートの承認で確かめる（窓が見た値を渡す）
- 呼び名を打つ窓の印を断る文は「引き直しの印」
"""
import pytest

from nest.gate import approve as ap
from nest.gate import choice, provider_choice
from nest.gate import review_window as rw
from tests.test_review_show_content import BASE, FakeDriver, FakeTx, _Rec, _script
from tests.test_review_window import APPROVE, CODE, REJECT, STAFF, no_secret, review, world  # noqa: F401
from tests.test_review_window_text import ORG, PLACES, _Db, doc_ev, ev, raw, real  # noqa: F401

CHP = "CHP-01KKKKKKKKKKKKKKKKKKKKKKKK"
NGA = "NGA-01BBBBBBBBBBBBBBBBBBBBBBBB"
CPF = "CPF-01FFFFFFFFFFFFFFFFFFFFFFFF"
REC = "REC-01AAAAAAAAAAAAAAAAAAAAAAAA"
QUOTE = "母から、卵はもう食べられるようになったと聞いた。"
TODAY = "2027-01-15"


def node(label="NgAction", target=NGA, day="2027-01-10"):
    return {"changeProposalId": CHP, "kind": "Expire", "targetLabel": label, "targetId": target, "payload": '{"validTo":"%s"}' % day,
            "status": "Pending", "origin": "AiExtracted"}


def target(label="NgAction", target_id=NGA, **over):
    fact = {"action": "卵を食べさせる", "riskLevel": "LifeThreatening", "reason": "息が苦しくなる"} if label == "NgAction" else \
        {"category": "落ち着く方法", "instruction": "音楽を聴いてもらう"}
    return dict({"label": label, "id": target_id, "node": fact, "status": "Active", "validTo": None, "validFrom": None, "registered": 2}, **over)


def change(evidence=None, today=TODAY, **over):
    return raw("ChangeProposal", CHP, over.pop("node", node()), evidence=[ev(quote=QUOTE, heardOn="2027-01-10")] if evidence is None else evidence,
               change=over.pop("change", target()), today=today, **over)


PAST = change()
PAST_TEXT = """失効の案（禁忌・生命に関わる）
  卵を食べさせる
  今の終わりの日：無い（有効）
  新しい終わりの日：2027-01-10（この日までは有効。翌日から失効）
  終わりの日の出どころ：根拠の記録の「聞いた日」
  承認すると：今日（2027-01-15）から、失効として出る
根拠の記録 %s
  引用：「母から、卵はもう食べられるようになったと聞いた。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2027-01-10
この禁忌を登録したときの根拠の記録：2 件（ここには出さない）""" % REC

SAME_DAY = change(today="2027-01-10", evidence=[ev(quote="2027 年 1 月 10 日の面談。" + QUOTE, heardOn=None, aboutDate="2027-01-10")])
SAME_DAY_TEXT = """失効の案（禁忌・生命に関わる）
  卵を食べさせる
  今の終わりの日：無い（有効）
  新しい終わりの日：2027-01-10（この日までは有効。翌日から失効）
  終わりの日の出どころ：根拠の引用に書かれた日付
  承認すると：2027-01-10 までは有効として出る。翌日から、失効として出る
根拠の記録 %s
  引用：「2027 年 1 月 10 日の面談。母から、卵はもう食べられるようになったと聞いた。」
  確度／情報源：伝聞／家族・親族
  出来事の日：2027-01-10
この禁忌を登録したときの根拠の記録：2 件（ここには出さない）""" % REC

CARE = change(node=node("CarePreference", CPF, "2027-03-31"), change=target("CarePreference", CPF, validTo="2027-06-30", registered=1),
              evidence=[ev(quote="音楽は、令和 9 年 3 月末まででよいと母が話した。", heardOn="2027-01-12")])
CARE_TEXT = """失効の案（推奨ケア・落ち着く方法）
  音楽を聴いてもらう
  今の終わりの日：2027-06-30（今は有効）
  新しい終わりの日：2027-03-31（この日までは有効。翌日から失効）
  終わりの日の出どころ：根拠の引用に書かれた日付（令和 9 年 3 月末）
  承認すると：2027-03-31 までは有効として出る。翌日から、失効として出る
根拠の記録 %s
  引用：「音楽は、令和 9 年 3 月末まででよいと母が話した。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2027-01-12
この推奨ケアを登録したときの根拠の記録：1 件（ここには出さない）""" % REC

DOCUMENT = change(change=target(validTo="2026-12-31"),
                  evidence=[doc_ev(quote="卵の除去は 2027 年 1 月 10 日で終了した。", receivedOn="2027-01-12")])
DOCUMENT_TEXT = """失効の案（禁忌・生命に関わる）
  卵を食べさせる
  今の終わりの日：2026-12-31（今は失効）
  新しい終わりの日：2027-01-10（この日までは有効。翌日から失効）
  終わりの日の出どころ：根拠の引用に書かれた日付
  承認すると：今日（2027-01-15）から、失効として出る
根拠の記録 %s
  引用：「卵の除去は 2027 年 1 月 10 日で終了した。」
  確度／情報源：伝聞／記録を見ただけ
  出どころ：他の機関の書面
  提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）・所在地 架空市しらさぎ区／見分ける情報：種類 福祉事務所
  書面に書かれた名前：しらさぎ区役所 保護課
  書面を受けた日：2027-01-12
この禁忌を登録したときの根拠の記録：2 件（ここには出さない）""" % REC

KINDS = [("前の日", PAST, PAST_TEXT), ("当日", SAME_DAY, SAME_DAY_TEXT), ("推奨ケア・先の日・今の終わりの日あり", CARE, CARE_TEXT),
         ("他の機関の書面", DOCUMENT, DOCUMENT_TEXT)]


@pytest.mark.parametrize("name, data, model", KINDS, ids=[k[0] for k in KINDS])
def test_the_words_of_the_expire_window_are_the_model_to_the_letter(name, data, model):
    assert rw.compose(data, PLACES) == model


@pytest.mark.parametrize("name, data, model", KINDS, ids=[k[0] for k in KINDS])
def test_no_english_value_and_no_id_of_the_target_is_in_the_window(name, data, model):
    text = "\n".join(rw.sheets(rw._found(data, rw.compose(data, PLACES))))
    for word in ("Expire", "NgAction", "CarePreference", "ChangeProposal", "validTo", "payload", "Pending", "Active", "AiExtracted",
                 "LifeThreatening", "Hearsay", NGA, CPF, ORG, "{"):
        assert word not in text, word
    assert text.count(CHP) == 1 and text.count(CODE) == 1


def test_the_head_the_foot_and_what_is_decided():
    found = rw._found(PAST, rw.compose(PAST, PLACES))
    assert found["head"] == "%s の未確定を確かめる（1 件）" % CODE and found["foot"] == "（対象の ID：%s）" % CHP
    assert found["recap"] == "確かめているもの：失効の案（禁忌・生命に関わる）　卵を食べさせる　終わりの日 2027-01-10"
    assert found["expect"] == {"validTo": None}, "窓が見た、今の終わりの日（書く直前に、ゲートが同じかを確かめる）"
    assert rw._found(CARE, rw.compose(CARE, PLACES))["expect"] == {"validTo": "2027-06-30"}
    other = raw("NgAction", NGA, {"action": "卵を食べさせる", "riskLevel": "Panic", "status": "Pending"})
    assert "expect" not in rw._found(other, rw.compose(other, PLACES)), "ほかの種類の窓は、今までどおり"


def test_a_last_day_that_the_evidence_does_not_hold_is_told_in_the_window():
    text = rw.compose(change(evidence=[ev(quote=QUOTE, heardOn="2027-01-09")]), PLACES)
    assert "  終わりの日の出どころ：確かめられない（根拠の記録の引用・聞いた日・出来事の日のどれにも合わない）。差し戻す\n" in text


def test_the_whole_quote_of_the_record_is_shown_even_when_it_is_long():
    long_quote = "".join("母はこう話した（架空）%03d。" % n for n in range(120)) + QUOTE
    data = change(evidence=[ev(quote=long_quote, heardOn="2027-01-10")])
    found = rw._found(data, rw.compose(data, PLACES))
    pages = rw.sheets(found)
    assert len(pages) > 1 and long_quote in rw.compose(data, PLACES), "記録の引用は、切らずに全部出す"
    assert pages[-1].startswith("%s\n\n%s\n\n" % (found["head"], found["recap"]))


def test_evidence_that_was_all_rejected_is_told_and_no_evidence_says_so():
    found = rw._found(dict(PAST, state=("rejected", [REC], None)), rw.compose(PAST, PLACES))
    assert found["text"].endswith("根拠の記録がすべて差し戻し済みか、取り消し済み（%s）。この対象は承認できない。差し戻すか、やめる" % REC)  # 2027-01-01（台帳 G-174）：どう終わったか分からない記録の呼び名
    assert "根拠の記録：無い" in rw.compose(change(evidence=[]), PLACES)


# ---- 読む所（個人の側）を、照会の答えの形から組み立てる所まで ----

def test_reading_a_change_brings_the_target_and_today(monkeypatch):
    import datetime
    from nest import semantics
    monkeypatch.setattr(semantics, "today", lambda now=None: datetime.date(2027, 1, 15))
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], [{"label": "ChangeProposal", "node": node(), "codes": [CODE]}]),
              ("p.payload AS payload", [{"kind": "Expire", "targetLabel": "NgAction", "targetId": NGA, "payload": '{"validTo":"2027-01-10"}',
                                         "label": "NgAction", "id": NGA, "status": "Active", "validTo": None, "validFrom": "2026-12-01",
                                         "mine": True, "registered": 2,
                                         "node": {"ngActionId": NGA, "action": "卵を食べさせる", "riskLevel": "LifeThreatening",
                                                  "reason": "息が苦しくなる", "status": "Active", "origin": "AiExtracted",
                                                  "validFrom": datetime.date(2026, 12, 1)}}]),
              ("TOLD_BY]->(n)", [{"recordId": REC, "quote": QUOTE, "certainty": "Hearsay", "informantKind": "Family", "status": "Active",
                                  "kind": "Interview", "provided": False, "told": True, "heardOn": "2027-01-10", "aboutDate": None,
                                  "receivedOn": None}])])
    found = rw._read(db, CODE, "ChangeProposal", CHP)
    assert found.get("errors") is None and found["today"] == TODAY
    assert found["change"]["label"] == "NgAction" and found["change"]["validTo"] is None and found["change"]["registered"] == 2
    assert rw.compose(found, PLACES) == PAST_TEXT


def test_a_change_whose_target_cannot_be_read_opens_no_window():
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], [{"label": "ChangeProposal", "node": node(), "codes": [CODE]}])])
    found = rw._read(db, CODE, "ChangeProposal", CHP)
    assert found["errors"] == ["ChangeProposal %s の対象を読めない。窓は出していない。何も書いていない。管理者が確かめる" % CHP]


# ---- 受付の道具を通して（窓の文の組み立ては本物） ----

@pytest.fixture
def seen(real, monkeypatch):  # noqa: F811
    real["raw"] = PAST
    box = {"approve": []}

    def fake_approve(driver, staff, target_, request_id, **kw):
        box["approve"].append((staff, target_, kw))
        return {"ok": True, "errors": [], "selfApproval": True, "relations": [], "shown": [{"quote": QUOTE}],
                "changes": [{"label": "NgAction", "id": NGA, "validTo": "2027-01-10", "before": None}]}
    monkeypatch.setattr(ap, "approve", fake_approve)
    real["box"] = box
    return real


def test_approving_in_the_window_passes_what_the_window_saw_and_returns_no_words(seen):
    seen["world"]["set_screen"](APPROVE)
    is_error, text, out = review(CHP)
    assert not is_error and out["ok"] and out["decision"] == "approved", text
    ((staff, target_, kw),) = seen["box"]["approve"]
    assert staff == STAFF and target_ == {"label": "ChangeProposal", "id": CHP} and kw["expect"] == {"validTo": None}
    assert out["applied"] == [{"label": "NgAction", "id": NGA}] and CHP in out["summary"] and "承認した" in out["summary"]
    assert "終わりの日" in out["summary"] and NGA in out["summary"]
    (argv,) = seen["world"]["screen"].calls
    assert PAST_TEXT in argv[4] and argv[5:] == ["やめる", "差し戻す", "承認する"]
    no_secret(text)
    assert "卵" not in text and "2027-01-10" not in text, "窓に出した中身（事実の文・日付）は、返事に入れない"


def test_rejecting_in_the_window_gives_a_reject_token_and_changes_nothing(seen):
    seen["world"]["set_screen"](REJECT)
    is_error, text, out = review(CHP)
    assert out["decision"] == "reject" and out["rejectToken"] and seen["box"]["approve"] == [] and seen["world"]["rejected"] == []
    assert "卵" not in text


def test_a_change_with_pending_evidence_opens_no_window(seen):
    seen["raw"] = dict(PAST, state=("pending", [REC], None))
    is_error, text, out = review(CHP)
    assert not out["ok"] and out["first"] == [REC] and seen["world"]["screen"].calls == [] and seen["box"]["approve"] == []


def test_a_change_resting_on_a_document_opens_no_window_when_the_resource_db_cannot_be_read(seen):
    seen["raw"], seen["resource"] = DOCUMENT, "down"
    is_error, text, out = review(CHP)
    assert not out["ok"] and seen["world"]["screen"].calls == [] and seen["box"]["approve"] == []
    assert "窓は出していない" in "".join(out["errors"]) and "しらさぎ" not in text


# ---- 端末の道具 ----

class _ChangeTx(FakeTx):
    def run(self, query, **params):
        if "p.payload AS payload" in query:
            return [_Rec(kind="Expire", targetLabel="NgAction", targetId=NGA, payload='{"validTo":"2027-01-10"}', label="NgAction", id=NGA,
                         status="Active", validTo=None, validFrom=None, mine=True, registered=2,
                         node={"action": "卵を食べさせる", "riskLevel": "LifeThreatening"})]
        if "EVIDENCED_BY]->(e:Record)" in query:
            return [_Rec(recordId=REC, quote=QUOTE, certainty="Hearsay", informantKind="Family", status="Active", kind="Interview",
                         provided=False, told=True, heardOn="2027-01-10", aboutDate=None, receivedOn=None)]
        return super().run(query, **params)


def _driver(rows=()):
    d = FakeDriver(node=dict(BASE, **{k: v for k, v in node().items() if k not in ("status", "origin")}), rows=rows)
    d.tx.__class__ = _ChangeTx
    return d


def test_the_terminal_shows_the_target_and_the_last_days_of_a_change(capsys, monkeypatch):
    import datetime
    from nest import semantics
    monkeypatch.setattr(semantics, "today", lambda now=None: datetime.date(2027, 1, 15))
    assert _script().main(["show", "--id", CHP], driver=_driver()) == 0
    out = capsys.readouterr().out
    for line in ("%s  ChangeProposal  状態 Pending  由来 AiExtracted" % CHP, "  変更の種類：Expire（失効）", "  対象の ID：%s" % NGA,
                 "  対象：禁忌（生命に関わる）「卵を食べさせる」", "  今の終わりの日：無い（有効）",
                 "  新しい終わりの日：2027-01-10（この日までは有効。翌日から失効）", "  終わりの日の出どころ：根拠の記録の「聞いた日」",
                 "  承認すると：今日（2027-01-15）から、失効として出る", "  この禁忌を登録したときの根拠の記録：2 件",
                 "  根拠 %s（確度／情報源：伝聞／家族・親族）：%s" % (REC, QUOTE)):
        assert line in out, (line, out)


def test_the_terminal_lists_a_change_and_approves_it(capsys, monkeypatch):
    script = _script()
    row = {"label": "ChangeProposal", "origin": "AiExtracted", "at": "2027-01-15T10:00:00+09:00", "codes": [CODE], "relations": [],
           "node": node(), "providerOrgs": [], "providerNames": [], "evidenceQuotes": [QUOTE], "evidenceMarks": [["Hearsay", "Family"]],
           "relationMarks": [], "relationQuotes": []}
    assert script.main(["list"], driver=_driver(rows=[row])) == 0
    out = capsys.readouterr().out
    assert "%s  ChangeProposal  AiExtracted" % CHP in out and "本人 %s" % CODE in out and "確度／情報源 伝聞／家族・親族" in out
    calls = []

    def fake_approve(d, staff, target_, rid, **kw):
        calls.append((staff, target_))
        return {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
                "changes": [{"label": "NgAction", "id": NGA, "validTo": "2027-01-10", "before": None}]}
    monkeypatch.setattr(script.ap, "approve", fake_approve)
    assert script.main(["approve", "--staff", STAFF, "--id", CHP], driver=_driver()) == 0
    out = capsys.readouterr().out
    assert calls == [(STAFF, {"label": "ChangeProposal", "id": CHP})]
    assert "承認した：ChangeProposal %s → Active" % CHP in out
    assert "終わりの日を書いた：NgAction %s の終わりの日（validTo）を 2027-01-10 に（前は 無い）" % NGA in out


# ---- 呼び名を打つ窓の印（2027-01-01 河原さん。台帳 G-165 の違えた所 2：次に受付のコードを変える commit で直す） ----

def test_a_refused_alias_token_is_called_an_alias_token():
    assert provider_choice.ALIAS_STORE.name == "引き直しの印"
    why = provider_choice.ALIAS_STORE.take("無い印", 0.0)[1]
    assert why == "引き直しの印が無いか、使用済み（印は一度だけ使える）。" + choice.TWO_GATES and "候補の印" not in why
    assert provider_choice.STORE.name == "候補の印", "機関を選ぶ窓の印は、今までどおり"


# ---- 名前のある架空の人の案（本物の窓で、人の名前を見るための準備。計画の 8） ----

def test_the_named_fictional_person_passes_the_intake_with_the_name_only_in_the_person():
    import json
    from pathlib import Path

    from nest.gate import intake
    root = Path(__file__).resolve().parents[1] / "docs" / "fixtures"
    original = (root / "kakuu_hanako_original.txt").read_text(encoding="utf-8")
    proposal = json.loads((root / "kakuu_hanako_proposal.json").read_text(encoding="utf-8"))
    assert "架空" in proposal.pop("_fictional") and "花子" not in original and "はなこ" not in original, "原文には名前を書かない（役割の名前で書く）"
    proposal["clientId"] = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
    rep = intake.check(proposal, original, actor_staff_id="STF-01HZZZZZZZZZZZZZZZZZZZZZZZ", request_id="req-hanako")
    assert rep["ok"] and rep["warnings"] == [], rep["errors"]
    # 手本の日付は、今日より先にしない（2027-01-01 河原さん。台帳 G-168）
    assert "2026年12月28日" in original and "2027" not in original
    assert {f["heardOn"] for f in proposal["facts"]} == {"2026-12-28"}
    (person,) = [n for n in rep["request"]["nodes"] if n["label"] == "Person"]
    assert person["properties"] == {"familyName": "架空", "givenName": "花子", "familyNameKana": "かくう", "givenNameKana": "はなこ"}
    records = [n for n in rep["request"]["nodes"] if n["label"] == "Record"]
    assert len(records) == 2 and all("花子" not in json.dumps(r, ensure_ascii=False) for r in records), "記録に名前が入らない"
    (related,) = [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]
    assert related["properties"]["kind"] == "Parent" and related["properties"]["evidenceRecordIds"] == ["fact-1"], \
        "続柄の根拠は一件目だけ。二件目は、その人が話したほかの記録"
    assert sum(1 for r in rep["request"]["relationships"] if r["type"] == "TOLD_BY") == 2


# ---- 引用に、違う日付が二つ以上ある（終わりの日の取り違え。2027-01-01 河原さん。台帳 G-168） ----

TWO = "2026年12月20日の受診で、卵の制限は2027年3月31日まで続けるように言われた。"
TWO_LINE = "  引用に日付が 2 つ以上ある（2026-12-20・2027-03-31）。終わった日がどれかを、引用で確かめる"


@pytest.mark.parametrize("day", ["2026-12-20", "2027-03-31"])
def test_the_window_tells_that_the_quote_holds_two_dates_under_the_source_line(day):
    text = rw.compose(change(node=node(day=day), evidence=[ev(quote=TWO, heardOn=None)]), PLACES)
    lines = text.split("\n")
    at = lines.index("  終わりの日の出どころ：根拠の引用に書かれた日付")
    assert lines[at + 1] == TWO_LINE, lines[at:at + 3]


def test_the_window_counts_a_month_end_as_a_date_and_says_nothing_for_one_date():
    text = rw.compose(change(node=node(day="2026-12-20"), evidence=[ev(quote=TWO.replace("3月31日", "3月末"), heardOn=None)]), PLACES)
    assert TWO_LINE in text.split("\n")
    assert "日付が 2 つ以上" not in PAST_TEXT and "日付が 2 つ以上" not in rw.compose(SAME_DAY, PLACES)
    both = rw.compose(change(evidence=[ev(quote=QUOTE, heardOn="2027-01-10"), ev(quote="2027年1月10日に聞いた。")]), PLACES)
    assert "日付が 2 つ以上" not in both, "一つの引用の中の日付を数える。記録をまたいで数えない"


def test_the_terminal_tells_the_two_dates_too(capsys, monkeypatch):
    import datetime
    from nest import semantics
    from nest.gate import approve as ap
    monkeypatch.setattr(semantics, "today", lambda now=None: datetime.date(2027, 1, 15))
    lines = ap.change_lines(target(), node(day="2026-12-20")["payload"], [{"quote": TWO, "heardOn": None, "aboutDate": None}],
                            datetime.date(2027, 1, 15))
    assert lines[lines.index("  終わりの日の出どころ：根拠の引用に書かれた日付") + 1] == TWO_LINE
