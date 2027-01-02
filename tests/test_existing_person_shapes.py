"""DB を使う試験（tests/test_existing_person_live.py）が作る依頼と案の形を、DB を使わずに確かめる（2027-01-02。台帳 G-182）。
DB を使う試験が見る期待値（件数・返事の形）は、tests/test_existing_person.py・tests/test_held_relations.py が、同じ値で確かめている。"""
from nest.gate import intake
from nest.gate import validate as gv
from tests import test_existing_person_live as live
from tests.test_existing_person import ACTOR, CLIENT, PER, REC


def test_the_people_the_live_tests_make_pass_the_gate_check():
    req = live.people_request(ACTOR, CLIENT, [{"given": "春香"}, {"given": "終わった人", "kind": "KeyPerson", "rank": 1, "until": "2027-01-01"},
                                              {"given": "無効の人", "status": "Inactive"}])
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    assert [r["properties"]["status"] for r in out["relationships"] if r["type"] == "RELATED_TO"] == ["Active", "Active", "Inactive"]
    assert [n["status"] for n in out["nodes"]] == ["Active"] * 4, "人が作った記録と人は、有効で入る"
    twenty = gv.validate(live.people_request(ACTOR, CLIENT, [{"given": "人%02d" % n} for n in range(1, 21)]))
    assert twenty["ok"] and len(twenty["nodes"]) == 21


def test_the_records_and_the_pending_person_pass_the_gate_check():
    out = gv.validate(live.record_request(ACTOR, CLIENT, live.MEMO))
    assert out["ok"] and out["nodes"][0]["status"] == "Active"
    out = gv.validate(live.pending_person_request(ACTOR, CLIENT))
    assert out["ok"], out["errors"]
    assert {n["label"]: n["status"] for n in out["nodes"]} == {"Record": "Pending", "Person": "Pending"}
    assert [r["properties"]["status"] for r in out["relationships"] if r["type"] == "RELATED_TO"] == ["Pending"]


def test_the_proposals_pass_the_entrance_check():
    proposal, original = live.memo_proposal()
    rep = intake.check(dict(proposal, clientId=CLIENT), original, ACTOR, "r")
    assert rep["needsPersonChoice"] == {"kind": "KeyPerson", "rank": 1, "name": "姉"}
    rep = intake.check(dict(proposal, clientId=CLIENT), original, ACTOR, "r", existing_person_id=PER)
    assert rep["ok"] and gv.validate(rep["request"])["ok"]
    proposal, original = live.memo_proposal(rank=2, memo="キーパーソン：姉（順位 2）")
    assert intake.check(dict(proposal, clientId=CLIENT), original, ACTOR, "r", existing_person_id=PER)["ok"]
    rep = intake.check(dict(live.held_proposal(REC), clientId=CLIENT), "", ACTOR, "r", existing_person_id=PER, held_certainty={REC: "Confirmed"})
    assert rep["ok"] and gv.validate(rep["request"])["ok"]
