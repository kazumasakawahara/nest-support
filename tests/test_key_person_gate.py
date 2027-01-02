"""新しい人をキーパーソンにする案：ゲートの点検と、順位の重なり（2027-01-02 河原さん。台帳 G-180。計画の 14 の直し 7）。DB を使わない。

- 受付（入口の点検）が止めるものを、ゲートも止める：根拠が推測だけ、他の機関の書面だけ、順位が無い
- 同じ本人・同じ順位で、期間の重なる有効か未確定のキーパーソンがいれば、書く前に止める（期間で見る。終わった人とは重ならない）
- 窓の続柄の行に、順位を出す
"""
import pytest

from nest.gate import validate as gv
from nest.gate import write as gw
from tests.test_key_person_intake import _check

CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"


def _request(**kw):
    rep = _check(**kw)
    assert rep["ok"], rep["errors"]
    return rep["request"]


def _key(req):
    (rel,) = [r for r in req["relationships"] if r["type"] == "RELATED_TO" and r["properties"]["kind"] == "KeyPerson"]
    return rel


# ---- ゲートの検査 ----

def test_the_gate_stops_a_key_person_that_stands_on_a_guess_alone():
    req = _request()
    evidence = _key(req)["properties"]["evidenceRecordIds"][0]
    (node,) = [n for n in req["nodes"] if n["ref"] == evidence]
    node["properties"]["certainty"] = "Inference"
    node["properties"]["kind"] = "Observation"
    out = gv.validate(req)
    assert not out["ok"] and any("KeyPerson" in e and "推測" in e for e in out["errors"]), out["errors"]


def test_the_gate_stops_a_key_person_that_stands_on_a_document_of_another_agency():
    req = _request()
    evidence = _key(req)["properties"]["evidenceRecordIds"][0]
    req["nodes"].append({"ref": "provider", "label": "Organization", "origin": "Human", "properties": {"orgId": "ORG-" + "1" * 26}})
    req["relationships"].append({"type": "PROVIDED_BY", "from": evidence, "to": "provider", "properties": {"nameInDocument": "架空相談支援センター"}})
    out = gv.validate(req)
    assert not out["ok"] and any("KeyPerson" in e and "他の機関の書面" in e for e in out["errors"]), out["errors"]


def test_the_gate_stops_a_key_person_without_a_rank():
    req = _request()
    del _key(req)["properties"]["rank"]
    out = gv.validate(req)
    assert not out["ok"] and any("rank" in e or "順位" in e for e in out["errors"]), out["errors"]


# ---- 順位の重なり ----

class Tx:
    def __init__(self, taken=0):
        self.taken, self.asked = taken, []

    def run(self, query, **p):
        if query == gw.RANK_TAKEN:
            self.asked.append(p)
            return [{"n": self.taken}]
        return []


def _plan(req):
    import datetime as dt
    from nest import ids
    rep = gv.validate(req)
    assert rep["ok"], rep["errors"]
    return gw.build_plan(rep, req, dt.datetime(2027, 1, 2, 3, 0, tzinfo=dt.timezone.utc), ids.new_id, gw.new_display_code)


def test_the_query_looks_at_the_period_and_at_active_and_pending_lines():
    q = " ".join(gw.RANK_TAKEN.split())
    assert "r.rank = $rank" in q and "r.status IN ['Active', 'Pending']" in q
    assert "(r.until IS NULL OR r.until >= date($from))" in q, "終わった人（終わりの日が、始まりより前）とは重ならない"
    assert "($until IS NULL OR r.since IS NULL OR r.since <= date($until))" in q


def test_a_free_rank_passes_and_asks_from_today_when_no_start_is_written():
    plan, errors, tx = _plan(_request()), [], Tx(0)
    gw._check_ranks(tx, plan, errors)
    assert errors == []
    assert tx.asked == [{"client": CLIENT, "rank": 1, "skip": None, "from": "2027-01-02", "until": None}], "始まりの日が無ければ、今日（日本の日付）から"


def test_a_taken_rank_stops_before_anything_is_written():
    plan, errors = _plan(_request()), []
    gw._check_ranks(Tx(1), plan, errors)
    (e,) = errors
    assert "順位 1" in e and "期間の重なる" in e and "何も書いていない" in e and "職員に" in e


def test_the_check_is_part_of_the_write():
    import inspect
    assert "_check_ranks(tx, plan, errors)" in inspect.getsource(gw._apply)


def test_a_line_written_by_staff_as_active_is_not_checked_here():
    """職員が端末から直接書く有効な線（試験の準備など）は、この点検の外（重なりは data-quality-agent の照会 7 が知らせる）"""
    plan, errors, tx = _plan(_request()), [], Tx(3)
    for r in plan["relationships"]:
        if r["type"] == "RELATED_TO":
            r["props"]["status"] = "Active"
    gw._check_ranks(tx, plan, errors)
    assert errors == [] and tx.asked == []


# ---- 窓 ----

def test_the_window_shows_the_rank_of_a_key_person():
    from nest.gate import approve as ap
    from nest.gate import review_window as rw
    from tests.test_person_window import ACTIVE
    from tests.test_review_window_text import CODE, PLACES
    raw = dict(ACTIVE, relations=[dict(r, rank=1 if r["kind"] == "KeyPerson" else None) for r in ACTIVE["relations"]])
    lines = rw.compose(raw, PLACES).split("\n")
    assert "続柄：本人 %s のキーパーソン・順位 1（確度 確認済み）" % CODE in lines
    assert "続柄：本人 %s のきょうだい（確度 伝聞・有効）" % CODE in lines
    assert "r.rank AS rank" in " ".join(ap.RELATIONS.split())


# ---- DB を使う試験が入れる形を、DB なしでも確かめる。道具を通して、止まる理由が届く ----

def test_what_the_live_test_puts_in_passes_the_intake_and_the_gate_check():
    from nest.gate import intake
    from tests import test_key_person_live as live
    proposal, original = live.key_person_proposal(word="abcd1234")
    rep = intake.check(dict(proposal, clientId=CLIENT), original, "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ", "req-kp")
    assert rep["ok"], rep["errors"]
    out = gv.validate(rep["request"])
    assert out["ok"], out["errors"]
    assert sorted(n["ref"] for n in out["nodes"]) == ["fact-1", "fact-2", "sister"], "返事の ids の名札（DB を使う試験が読む）"


def test_the_tool_tells_why_a_key_person_was_stopped(desk):
    from tests import test_key_person_live as live
    from tests.test_add_facts import CODE, call
    proposal, original = live.key_person_proposal(word="abcd1234")
    del proposal["newPeople"][0]["relation"][1]["rank"]
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": original, "proposal": proposal})
    assert not is_error and out["ok"] is False and out["stage"] == "intake", text
    assert "KeyPerson" in text and "順位" in text and "職員に" in text


def test_the_tool_passes_a_key_person_to_the_gate(desk):
    from tests import test_key_person_live as live
    from tests.test_add_facts import CODE, call
    proposal, original = live.key_person_proposal(word="abcd1234")
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": original, "proposal": proposal})
    assert not is_error and out["ok"], text
    assert out["ids"]["sister"].startswith("PER-") and "姉" not in text


from tests.test_add_facts import desk  # noqa: E402,F401
