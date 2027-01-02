"""交代の案を確かめる窓の文と、受付の道具・端末の道具（2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない。本物の窓は出さない。

- 窓：前の人・次の人（名前は窓にだけ）・日付・「今日の緊急時には」。呼び方と合わない一行、順位 2 が残る一行
- 窓に出す中身（名前・日付・続柄の語）は、返事に入れない
- 書く直前に、前の線・次の人の順位が窓を出した時と同じかを、ゲートの承認で確かめる（窓が見た印を渡す）
- 一組に入っている未確定の続柄を人の窓で開くと、窓を出さずに、交代の案へ案内する
- 端末は、名前を出さず ID で出す
"""
import datetime as dt

import pytest

from nest.gate import approve as ap
from nest.gate import review_window as rw
from tests.test_handover_approve import CHP, CLIENT, MEMO, MOTHER, NEXT, PREV, SISTER, line, world as hand  # noqa: F401
from tests.test_review_show_content import BASE, FakeDriver, FakeTx, _Rec, _script
from tests.test_review_window import APPROVE, CODE, REJECT, STAFF, no_secret, review, world  # noqa: F401
from tests.test_review_window_text import PLACES, _Db, ev, raw, real  # noqa: F401

REC = "REC-01AAAAAAAAAAAAAAAAAAAAAAAA"
TODAY = "2027-01-02"
NAMES = ("冬子", "春香", "ふゆこ", "はるか", "2027-01-09", "2027-01-10", "きょうだい")


def node(w):
    return {"changeProposalId": CHP, "kind": "Handover", "targetLabel": "Person", "targetId": PREV, "payload": w["payload"],
            "status": "Pending", "origin": "AiExtracted"}


def change(today=TODAY, quote=MEMO, **kw):
    w = hand(**kw)
    return raw("ChangeProposal", CHP, node(w), handover=w, today=today,
               evidence=[ev(quote=quote, certainty="Confirmed", informantKind="Agency", kind="Observation", told=False, heardOn="2027-01-02")])


PLAIN = change()
PLAIN_TEXT = """交代の案（キーパーソン・順位 1）
前の人：架空 冬子（かくう ふゆこ）
　今の続柄：キーパーソン（順位 1）・親
前の人の終わりの日：2027-01-09（この日までは続く。翌日から終了）
次の人：架空 春香（かくう はるか）
　今の続柄：きょうだい
次の人の始まりの日：2027-01-10（順位 1）
承認すると、今日（2027-01-02）の緊急時には：前の人が出る（2027-01-09 まで）。次の人は 2027-01-10 から出る
根拠の記録 %s
  引用：「キーパーソンの交代：母から姉へ（順位 1、2027年1月10日から）」
  確度／情報源：確認済み／機関
  出どころ：記録者の観察
  聞いた日：2027-01-02""" % REC


def test_the_window_shows_the_two_people_the_days_and_today():
    text = rw.compose(PLAIN, PLACES)
    assert text == PLAIN_TEXT, text
    for word in ("PER-", "Handover", "KeyPerson", "successorPersonId"):
        assert word not in text, "英語の値・人の ID は出さない：%s" % word


def test_the_found_carries_the_mark_of_what_the_window_saw():
    found = rw._found(PLAIN, rw.compose(PLAIN, PLACES))
    assert found["expect"] == {"handover": ap.handover_plan(PLAIN["handover"])["mark"]} and not found.get("blocked")
    assert found["recap"] == "確かめているもの：交代の案（キーパーソン・順位 1）　架空 冬子（かくう ふゆこ）から、架空 春香（かくう はるか）へ　2027-01-10 から"
    ended = change(successor=None, until="2027-01-10", quote="キーパーソンの終わり：母（順位 1、2027年1月10日まで）")
    found = rw._found(ended, rw.compose(ended, PLACES))
    assert found["recap"] == "確かめているもの：終わりの案（キーパーソン・順位 1）　架空 冬子（かくう ふゆこ）　2027-01-10 まで"
    assert rw.compose(ended, PLACES).startswith("終わりの案（キーパーソン・順位 1）\n")


def test_a_handover_that_cannot_be_applied_has_no_approve_button():
    stuck = change(prev_lines=[line("Parent")])
    found = rw._found(stuck, rw.compose(stuck, PLACES))
    assert found["blocked"] and "承認できない：" in found["text"]


def test_the_window_tells_the_mismatch_the_second_line_and_the_new_person():
    assert "【確かめてください】前の人の今の続柄は、補足メモの呼び方「母」と合いません。" in rw.compose(change(prev_lines=[line(), line("Sibling")]), PLACES)
    second = change(next_lines=[line("Sibling"), line(rank=2), line(status="Pending", since="2027-01-10")])
    assert "次の人は、順位 2 のキーパーソンでもある（その続柄は残る）" in rw.compose(second, PLACES)
    new = change(next_status="Pending", next_lines=[line("Sibling", status="Pending"), line(status="Pending", since="2027-01-10")])
    text = rw.compose(new, PLACES)
    assert "　続柄（未確定）：キーパーソン（順位 1）・きょうだい" in text and "次の人は新しい人（未確定）。承認すると、人と、この本人への続柄も有効になる" in text


# ---- 読む所 ----

def _rows(w):
    term = rw._terminal()
    return [(term.PENDING[:40], [{"label": "ChangeProposal", "node": node(w), "codes": [CODE]}]),
            (ap.HANDOVER[:60], [{k: w[k] for k in ("id", "kind", "status", "payload", "targetId", "prev", "client", "code")}]),
            ("TOLD_BY]->(n)", [{"recordId": REC, "quote": MEMO, "certainty": "Confirmed", "informantKind": "Agency", "status": "Active",
                                "kind": "Observation", "provided": False, "told": False, "heardOn": "2027-01-02", "aboutDate": None,
                                "receivedOn": None}])]


def test_reading_a_handover_brings_the_two_people_and_today(monkeypatch):
    from nest import semantics
    monkeypatch.setattr(semantics, "today", lambda now=None: dt.date(2027, 1, 2))
    w = hand()

    class Db(_Db):
        def execute_read(self, fn, *args):
            tx = super().execute_read(lambda t: t)

            class T:
                def run(_, query, **p):
                    if query == ap.HANDOVER_PERSON:
                        return [{"node": MOTHER if p["id"] == PREV else SISTER, "status": "Active"}]
                    if query == ap.HANDOVER_LINES:
                        return w["prevLines"] if p["person"] == PREV else w["nextLines"]
                    if query == ap.HANDOVER_TAKEN:
                        return [{"n": 0}]
                    if query == ap.PERSON_SCOPE:
                        return [{"status": "Active", "code": CODE, "n": 1}]
                    return tx.run(query, **p)
            return fn(T(), *args)
    found = rw._read(Db(_rows(w)), CODE, "ChangeProposal", CHP)
    assert found.get("errors") is None and found["today"] == TODAY and found["handover"]["prevNode"] == MOTHER
    assert rw.compose(found, PLACES) == PLAIN_TEXT


def test_a_person_held_by_a_handover_opens_no_window():
    term = rw._terminal()

    class Db(_Db):
        def execute_read(self, fn, *args):
            tx = super().execute_read(lambda t: t)

            class T:
                def run(_, query, **p):
                    if query == ap.PERSON_SCOPE:
                        return [{"status": "Active", "code": CODE, "n": 1}]
                    if query == ap.HANDOVER_HOLDS:
                        return [{"id": CHP}]
                    return tx.run(query, **p)
            return fn(T(), *args)
    db = Db([(term.PENDING[:40], [{"label": "Person", "node": dict(SISTER, personId=NEXT, status="Active"), "codes": [CODE]}])])
    found = rw._read(db, CODE, "Person", NEXT)
    (why,) = found["errors"]
    assert CHP in why and "交代の案" in why and "窓は出していない" in why
    for word in NAMES:
        assert word not in why


# ---- 受付の道具を通して ----

@pytest.fixture
def seen(real, monkeypatch):  # noqa: F811
    real["raw"] = PLAIN
    box = {"approve": []}

    def fake_approve(driver, staff, target_, request_id, **kw):
        box["approve"].append((staff, target_, kw))
        return {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [{"quote": MEMO}],
                "handover": {"previousPersonId": PREV, "successorPersonId": NEXT, "rank": 1, "until": "2027-01-09", "since": "2027-01-10",
                             "personActivated": False, "otherRanks": [2]}}
    monkeypatch.setattr(ap, "approve", fake_approve)
    real["box"] = box
    return real


def test_approving_in_the_window_passes_the_mark_and_returns_ids_only(seen):
    seen["world"]["set_screen"](APPROVE)
    is_error, text, out = review(CHP)
    assert not is_error and out["ok"] and out["decision"] == "approved", text
    ((staff, target_, kw),) = seen["box"]["approve"]
    assert staff == STAFF and target_ == {"label": "ChangeProposal", "id": CHP}
    assert kw["expect"] == {"handover": ap.handover_plan(PLAIN["handover"])["mark"]}
    assert out["handover"] == {"previousPersonId": PREV, "successorPersonId": NEXT, "personActivated": False, "otherRanks": [2]}
    assert "交代を当てた" in out["summary"] and PREV in out["summary"] and NEXT in out["summary"]
    assert "順位 2" in out["next"] and "終わり" in out["next"], "順位 2 の線が残ることを、次の案内で伝える"
    (argv,) = seen["world"]["screen"].calls
    assert PLAIN_TEXT in argv[4] and argv[5:] == ["やめる", "差し戻す", "承認する"]
    no_secret(text)
    for word in NAMES:
        assert word not in text, "窓に出した中身は、返事に入れない：%s" % word


def test_a_blocked_handover_shows_no_approve_button(seen):
    seen["raw"] = change(prev_lines=[line("Parent")])
    seen["world"]["set_screen"]((0, "WRITE\n", ""))   # 二つのボタンの窓では、二つ目（差し戻す）の答えは WRITE
    is_error, text, out = review(CHP)
    (argv,) = seen["world"]["screen"].calls
    assert "承認する" not in argv[5:] and out["decision"] == "reject" and seen["box"]["approve"] == []


# ---- 端末の道具 ----

class _HandTx(FakeTx):
    w = hand()

    def run(self, query, **p):
        if "p.payload AS payload" in query and query != ap.HANDOVER:
            return [_Rec(kind="Handover", targetLabel="Person", targetId=PREV, payload=self.w["payload"], label="Person", id=None,
                         status="Active", validTo=None, validFrom=None, mine=False, registered=0, node={})]
        if query == ap.HANDOVER:
            return [_Rec(**{k: self.w[k] for k in ("id", "kind", "status", "payload", "targetId", "prev", "client", "code")})]
        if query == ap.HANDOVER_PERSON:
            return [_Rec(node=MOTHER if p["id"] == PREV else SISTER, status="Active")]
        if query == ap.HANDOVER_LINES:
            return [_Rec(**l) for l in (self.w["prevLines"] if p["person"] == PREV else self.w["nextLines"])]
        if query == ap.HANDOVER_TAKEN:
            return [_Rec(n=0)]
        if query == ap.PERSON_SCOPE:
            return [_Rec(status="Active", code=CODE, n=1)]
        if "EVIDENCED_BY]->(e:Record)" in query:
            return [_Rec(recordId=REC, quote=MEMO, certainty="Confirmed", informantKind="Agency", status="Active", kind="Observation",
                         provided=False, told=False, heardOn="2027-01-02", aboutDate=None, receivedOn=None)]
        return super().run(query, **p)


def _driver():
    w = hand()
    d = FakeDriver(node=dict(BASE, **{k: v for k, v in node(w).items() if k not in ("status", "origin")}))
    d.tx.__class__ = _HandTx
    return d


def test_the_terminal_shows_a_handover_with_ids_in_place_of_names(capsys, monkeypatch):
    from nest import semantics
    monkeypatch.setattr(semantics, "today", lambda now=None: dt.date(2027, 1, 2))
    assert _script().main(["show", "--id", CHP], driver=_driver()) == 0
    out = capsys.readouterr().out
    for row in ("  変更の種類：Handover（交代）", "  前の人：%s" % PREV, "  　今の続柄：キーパーソン（順位 1）・親",
                "  前の人の終わりの日：2027-01-09（この日までは続く。翌日から終了）", "  次の人：%s" % NEXT,
                "  承認すると、今日（2027-01-02）の緊急時には：前の人が出る（2027-01-09 まで）。次の人は 2027-01-10 から出る"):
        assert row in out, (row, out)
    assert "冬子" not in out and "春香" not in out and "読めない" not in out


def test_the_terminal_says_what_an_approved_handover_wrote(capsys, monkeypatch):
    script = _script()

    def fake_approve(d, staff, target_, rid, **kw):
        return {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
                "handover": {"previousPersonId": PREV, "successorPersonId": NEXT, "rank": 1, "until": "2027-01-09", "since": "2027-01-10",
                             "personActivated": False, "otherRanks": []}}
    monkeypatch.setattr(script.ap, "approve", fake_approve)
    assert script.main(["approve", "--staff", STAFF, "--id", CHP], driver=_driver()) == 0
    out = capsys.readouterr().out
    assert "交代を当てた：前の人 %s の続柄（順位 1）の終わりの日を 2027-01-09 に、次の人 %s の続柄を 2027-01-10 から有効に" % (PREV, NEXT) in out
