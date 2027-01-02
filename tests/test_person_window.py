"""人の窓：開いている本人への続柄だけを確かめる（2027-01-02 河原さん。台帳 G-180。計画の 36 の 2・3）。DB を使わない。

- 道具（review_item・reject_reason）は、承認・差し戻しのゲートに、開いている本人の仮名を必ず渡す
- 有効な人の未確定の続柄：窓の頭の行と返事で、「人」ではなく「続柄」を承認したと分かる
- ほかの本人への未確定の続柄が残るとき：窓と返事に、件数だけを出す（ほかの本人の仮名・ID は出さない）
- 窓に出すのは、開いている本人への続柄だけ
"""
import pytest

from nest.gate import approve as ap
from nest.gate import review_window as rw
from tests.test_review_window import APPROVE, CODE, call, review, world  # noqa: F401
from tests.test_review_window_text import PER, PERSON, PLACES, clean, ev, raw, real  # noqa: F401

OTHER = "C-ZZZZZZ"
ACTIVE = raw("Person", PER, {"familyName": "架空", "givenName": "花子", "status": "Active", "origin": "AiExtracted"},
             relations=[{"kind": "Sibling", "status": "Active", "certainty": "Hearsay", "code": CODE, "evidence": [ev(quote="姉が話した。")]},
                        {"kind": "KeyPerson", "status": "Pending", "certainty": "Confirmed", "code": CODE,
                         "evidence": [ev(quote="キーパーソン：姉（順位 1）", certainty="Confirmed")]}],
             scope={"mode": "relations", "here": 1, "elsewhere": 0, "status": "Active"})


class _Row(dict):
    def data(self):
        return dict(self)


class _Db:
    """rw._read が流す照会と、その引数を控える偽物"""

    def __init__(self, rows):
        self.params, self.rows = [], rows

    def session(self, **kw):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_read(self, fn, *args):
        return fn(self, *args)

    def run(self, query, **params):
        self.params.append((query, params))
        for marker, rows in self.rows:
            if marker in query:
                return [_Row(r) for r in rows]
        return []


def _gate(monkeypatch, **more):
    calls = []

    def fake(kind):
        def run(driver, staff, target, request_id, **kw):
            calls.append((kind, target, kw))
            return dict({"ok": True, "errors": [], "selfApproval": False, "relations": [{"kind": "KeyPerson"}], "dependents": [],
                         "shown": []}, **more)
        return run
    monkeypatch.setattr(ap, "approve", fake("approve"))
    monkeypatch.setattr(ap, "reject", fake("reject"))
    return calls


# ---- 窓の文 ----

def test_the_window_of_an_active_person_says_it_is_the_relation_that_is_decided():
    text = rw.compose(ACTIVE, PLACES)
    lines = text.split("\n")
    assert lines[0] == "続柄（人は承認済み）", lines[0]
    assert "  名前：架空 花子" in lines
    assert "続柄：本人 %s のキーパーソン（確度 確認済み）" % CODE in lines
    assert "続柄：本人 %s のきょうだい（確度 伝聞・有効）" % CODE in lines, "前からの続柄は、状態を添えて出す"
    assert "承認・差し戻しで変わるのは、未確定の続柄（1 本）だけ。人の状態は変えない" in lines
    assert rw.recap(ACTIVE).startswith("確かめているもの：続柄（人は承認済み）　架空 花子／本人 %s のキーパーソン" % CODE)


def test_the_window_of_a_new_person_is_as_before_when_nothing_waits_elsewhere():
    from tests.test_review_window_text import PERSON_TEXT
    assert rw.compose(PERSON, PLACES) == PERSON_TEXT
    assert rw.compose(dict(PERSON, scope={"mode": "person", "here": 1, "elsewhere": 0, "status": "Pending"}), PLACES) == PERSON_TEXT


def test_the_window_tells_the_number_that_waits_for_other_clients():
    text = rw.compose(dict(PERSON, scope={"mode": "person", "here": 1, "elsewhere": 2, "status": "Pending"}), PLACES)
    assert "ほかの本人への未確定の続柄：2 件（ここでは変えない。その本人を開いて確かめる）" in text.split("\n")
    assert "差し戻すと、この本人への続柄だけを差し戻す（人は未確定のまま残る）" in text.split("\n")
    assert OTHER not in text


# ---- 読む所 ----

def _scope_rows(status, here, elsewhere=0):
    rows = [{"status": status, "code": CODE, "n": here}] if here else []
    rows += [{"status": status, "code": OTHER, "n": elsewhere}] if elsewhere else []
    return rows or [{"status": status, "code": None, "n": 0}]


def test_reading_asks_only_for_the_relations_of_the_open_client():
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], [{"label": "Person", "node": {"personId": PER, "familyName": "架空", "status": "Pending"}, "codes": [CODE]}]),
              (ap.PERSON_SCOPE[:60], _scope_rows("Pending", 1, 2)),
              ("RELATED_TO]->(c:Client)", [{"kind": "Parent", "status": "Pending", "certainty": "Hearsay", "code": CODE,
                                            "evidence": [ev(quote="母が電話で話した。")]}]),
              (rw.TOLD_OTHER[:40], [{"n": 0}])])
    found = rw._read(db, CODE, "Person", PER)
    assert found.get("errors") is None
    assert found["scope"] == {"mode": "person", "here": 1, "elsewhere": 2, "status": "Pending"}
    assert [p for q, p in db.params if q == ap.RELATIONS] == [{"id": PER, "code": CODE}]
    assert [p["code"] for q, p in db.params if q == ap.RELATION_EVIDENCE] == [CODE]


def test_an_active_person_with_a_pending_relation_for_this_client_can_be_read():
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], []),
              (ap.PERSON_SCOPE[:60], _scope_rows("Active", 1)),
              (rw.PERSON_NODE[:40], [{"node": {"personId": PER, "familyName": "架空", "status": "Active"}}]),
              ("RELATED_TO]->(c:Client)", [{"kind": "KeyPerson", "status": "Pending", "certainty": "Confirmed", "code": CODE,
                                            "evidence": [ev(quote="キーパーソン：姉（順位 1）")]}]),
              (rw.TOLD_OTHER[:40], [{"n": 0}])])
    found = rw._read(db, CODE, "Person", PER)
    assert found.get("errors") is None and found["scope"]["mode"] == "relations" and found["node"]["familyName"] == "架空"
    assert rw.compose(found, PLACES).split("\n")[0] == "続柄（人は承認済み）"


@pytest.mark.parametrize("rows", [_scope_rows("Active", 0), _scope_rows("Active", 0, 1), _scope_rows("Inactive", 0)])
def test_a_person_with_nothing_pending_for_this_client_opens_no_window(rows):
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], []), (ap.PERSON_SCOPE[:60], rows)])
    found = rw._read(db, CODE, "Person", PER)
    assert found["errors"] == ["Person %s は未確定でない（承認済み・差し戻し済み・無い）。何も書いていない" % PER]


# ---- 道具を通す ----

def test_the_tool_passes_the_open_client_and_says_the_relation_was_approved(real, monkeypatch):  # noqa: F811
    calls = _gate(monkeypatch, decided="relations", remaining=0)
    real["raw"] = ACTIVE
    screen = real["world"]["set_screen"](APPROVE)
    is_error, text, out = review(PER)
    assert not is_error and out["ok"] and out["decision"] == "approved", out
    assert calls == [("approve", {"label": "Person", "id": PER}, {"client_code": CODE})]
    assert out["decided"] == "relations" and out["remaining"] == 0 and out["relations"] == 1
    assert out["summary"] == "%s：Person %s の続柄 1 本を承認した（人の状態は変えていない）" % (CODE, PER)
    assert "続柄（人は承認済み）" in screen.calls[0][4]
    clean(text)


def test_the_tool_tells_only_the_number_that_remains(real, monkeypatch):  # noqa: F811
    _gate(monkeypatch, decided="person", remaining=2)
    real["raw"] = dict(PERSON, scope={"mode": "person", "here": 1, "elsewhere": 2, "status": "Pending"})
    real["world"]["set_screen"](APPROVE)
    is_error, text, out = review(PER)
    assert out["ok"] and out["decided"] == "person" and out["remaining"] == 2
    assert out["summary"] == "%s：Person %s を承認した。ほかの本人への未確定の続柄が 2 件残っている" % (CODE, PER)
    assert "その本人を開いて" in out["next"] and OTHER not in text
    clean(text)


def test_rejecting_passes_the_open_client_too(real, monkeypatch):  # noqa: F811
    calls = _gate(monkeypatch, decided="relations", remaining=1)
    real["raw"] = dict(PERSON, scope={"mode": "person", "here": 1, "elsewhere": 1, "status": "Pending"})
    real["world"]["set_screen"]((0, "REJECT\n", ""))
    is_error, text, out = review(PER)
    assert out["decision"] == "reject" and out["rejectToken"]
    real["world"]["set_screen"]((0, "TEXT:別の人だった（架空）\n", ""))
    is_error, text, done = call("reject_reason", {"code": CODE, "reject_token": out["rejectToken"]})
    assert done["ok"], done
    (kind, target, kw), = calls
    assert kind == "reject" and kw["client_code"] == CODE and kw["reason"] == "別の人だった（架空）"
    assert done["decided"] == "relations" and done["remaining"] == 1
    assert done["summary"] == ("%s：Person %s の続柄 1 本を差し戻した（人の状態は変えていない）。ほかの本人への未確定の続柄が 1 件残っている"
                               % (CODE, PER))
    clean(text)


def test_other_labels_are_called_as_before(world):  # noqa: F811
    seen = []
    import nest.gate.approve as gate
    plain = gate.approve

    def spy(driver, staff, target, request_id, **kw):
        seen.append(kw)
        return plain(driver, staff, target, request_id, **kw)
    gate.approve = spy
    try:
        world["set_screen"](APPROVE)
        is_error, text, out = review()
    finally:
        gate.approve = plain
    assert out["ok"] and seen == [{}], "人でない対象には、本人の仮名を渡さない"
    assert "decided" not in out and "remaining" not in out


def test_a_pending_person_with_relations_only_for_other_clients_opens_no_window():
    """話した人としてこの本人の未確定に出ていても、続柄がほかの本人へのものだけなら、窓を出さない（2027-01-02 河原さん 09:49。台帳 G-181）"""
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], [{"label": "Person", "node": {"personId": PER, "familyName": "架空", "status": "Pending"}, "codes": [CODE]}]),
              (ap.PERSON_SCOPE[:60], _scope_rows("Pending", 0, 2))])
    found = rw._read(db, CODE, "Person", PER)
    assert found["errors"] == [ap.NOT_HERE % PER]
    assert OTHER not in found["errors"][0]
