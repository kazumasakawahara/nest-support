"""キーパーソンと交代（二）（2027-01-02 河原さん。台帳 G-179。計画 docs/proposals/2027-01-02-handover-plan.md の 20・29〜）。DB を使わない。

初めの直し：取り消しの窓の残りの数は、禁忌・推奨ケアも、終わりの日が空か今日以降のものだけを数える（失効したものを数えない）。
外す数も同じ。失効の案が一緒に外れて、ほかの禁忌が有効に戻る・失効に変わるときは、その分も数に入れる。
"""
import re

import pytest

from nest.gate import approve as ga
from nest.gate import review_window as rw
from tests.test_review_window_text import PLACES, ev
from tests.test_withdraw_gate import CPF, EXP, NGA, NGA2, REC, TODAY, _expire, _expires, _fact, _world
from tests.test_withdraw_window import NG_NODE, data

YESTERDAY, TOMORROW = "2026-12-31", "2027-01-02"
ZERO = {"NgAction": 0, "CarePreference": 0, "KeyPerson": 0, "Guardianship": 0, "Certificate": 0, "CareRole": 0}


def _counts(**n):
    return dict(ZERO, **n)


def _flat(q):
    return re.sub(r"\s+", " ", q)


# ---- 初めの直し：失効した禁忌・推奨ケアを数えない ----

def test_what_remains_does_not_count_expired_facts():
    q = _flat(ga.W_COUNTS)
    assert ("COUNT { (c)-[:MUST_AVOID]->(n:NgAction {status: 'Active'}) "
            "WHERE n.validTo IS NULL OR n.validTo >= today } AS NgAction") in q
    assert ("COUNT { (c)-[:REQUIRES]->(p:CarePreference {status: 'Active'}) "
            "WHERE p.validTo IS NULL OR p.validTo >= today } AS CarePreference") in q
    assert "(:NgAction {status: 'Active'}) }" not in q and "(:CarePreference {status: 'Active'}) }" not in q, "状態だけで数えない"


@pytest.mark.parametrize("valid_to, emptied", [(None, ["NgAction"]), (TODAY, ["NgAction"]), (TOMORROW, ["NgAction"]), (YESTERDAY, [])])
def test_a_fact_withdrawn_alone_counts_only_if_it_is_valid_today(valid_to, emptied):
    """残りが失効した禁忌だけ（今日のものは、この一件）。失効した禁忌を取り消しても、今日のものは減らない"""
    world = _world("NgAction", counts=_counts(NgAction=0 if valid_to == YESTERDAY else 1))
    world["target"]["node"] = {"validTo": valid_to} if valid_to else {}
    assert ga.withdraw_plan(world)["emptied"] == emptied


def test_a_record_that_takes_the_only_valid_fact_leaves_zero_even_if_expired_ones_remain():
    """有効な禁忌の記録を取り消して、残りが失効した禁忌だけになる：世界の数（今日のもの）は 1。0 件になる"""
    plan = ga.withdraw_plan(_world(dependents=[_fact()], counts=_counts(NgAction=1)))
    assert plan["emptied"] == ["NgAction"]


def test_an_expired_fact_that_goes_with_the_record_is_not_counted_as_taken():
    world = _world(dependents=[_fact(validTo=YESTERDAY), _fact("CarePreference", CPF, validTo=YESTERDAY)],
                   counts=_counts(NgAction=1, CarePreference=1))
    assert ga.withdraw_plan(world)["emptied"] == []
    world = _world(dependents=[_fact(validTo=YESTERDAY), _fact("NgAction", NGA2)], counts=_counts(NgAction=1))
    assert ga.withdraw_plan(world)["emptied"] == ["NgAction"]


def _restoring(**over):
    """記録が、有効な禁忌（NGA）と、別の禁忌（NGA2。今は失効）の失効の案を支えている。取り消すと NGA2 は有効に戻る"""
    subject = {"label": "NgAction", "id": NGA2, "status": "Active", "validTo": YESTERDAY, "node": {}}
    return _world(dependents=[_fact(), _expire(day=YESTERDAY, subject=subject)],
                  expires=_expires((EXP, YESTERDAY, "2026-12-31T10:00:00Z")), counts=_counts(NgAction=1), **over)


def test_a_fact_that_becomes_valid_again_is_counted_as_remaining():
    plan = ga.withdraw_plan(_restoring())
    assert plan["errors"] == [] and plan["restored"] == [{"label": "NgAction", "id": NGA2}]
    assert plan["emptied"] == [], "一件を外し、一件が有効に戻るので、0 件にならない"


def test_a_fact_that_turns_expired_is_counted_as_gone():
    """後の失効の案（先の日付）だけを取り消して、前の案の日（過ぎた日）に戻る：有効から失効に変わる。今日のものが 0 件になる"""
    world = _world("ChangeProposal", counts=_counts(NgAction=1),
                   expires=_expires(("CHP-" + "7" * 26, YESTERDAY, "2026-12-30T00:00:00Z"), (EXP, TOMORROW, "2026-12-31T00:00:00Z")))
    world["target"].update(kind="Expire", day=TOMORROW,
                           subject={"label": "NgAction", "id": NGA2, "status": "Active", "validTo": TOMORROW, "node": {}})
    plan = ga.withdraw_plan(world)
    assert plan["errors"] == [] and plan["expired"] == [{"label": "NgAction", "id": NGA2}]
    assert plan["emptied"] == ["NgAction"]


def test_the_window_says_zero_when_only_expired_ones_remain():
    w = _world("NgAction", counts=_counts(NgAction=1))
    w["target"]["node"] = dict(NG_NODE)
    text = rw.compose(data(w, [ev(REC)]), PLACES)
    assert text.endswith("  この後、有効な禁忌は 0 件になる。禁忌は「未確認」と出る。")
    w = _world("NgAction", counts=_counts(NgAction=1))
    w["target"]["node"] = dict(NG_NODE, validTo=YESTERDAY)
    assert "0 件になる" not in rw.compose(data(w, [ev(REC)]), PLACES), "失効した禁忌を取り消しても、出ない"


def test_the_line_the_live_test_looks_for_is_the_line_of_the_window():
    """DB を使う試験（tests/test_handover_two_live.py）が見る行を、DB なしでも確かめる"""
    from tests import test_handover_two_live as live
    w = _world(dependents=[_fact(**NG_NODE)], counts=_counts(NgAction=1))
    w["target"]["node"] = {"kind": "Interview"}
    assert live.ZERO_LINE in rw.compose(data(w, [ev(REC)]), PLACES).split("\n")


# ---- 続柄を外す書き込みは、一本だけ（計画の 14 の直し 3） ----

from tests.test_withdraw_gate import PER, _decide  # noqa: E402

PER2 = "PER-" + "7" * 26


def _line(person=PER, rank=1, kind="KeyPerson", **more):
    return dict({"personId": person, "kind": kind, "status": "Active", "rank": rank, "evidence": [{"id": REC, "status": "Active"}]}, **more)


def test_the_relation_is_chosen_by_its_record_kind_and_rank():
    q = _flat(ga.SET_RELATION_INACTIVE)
    assert "$record IN r.evidenceRecordIds" in q and "r.kind = $kind" in q
    assert "coalesce(r.rank, -1) = coalesce($rank, -1)" in q, "順位の無い続柄（親など）は、順位なしどうしで合わせる"


def test_the_plan_names_each_line_with_its_rank_and_record():
    plan = ga.withdraw_plan(_world(relations=[_line(), _line(rank=2), _line(PER2, rank=None, kind="Parent")]))
    # 2027-01-02 河原さん（台帳 G-180）：一本ずつを、始まりの日・終わりの日まで見て選ぶ（項目 since・until を足した）
    assert plan["lines"] == [{"personId": PER, "kind": "KeyPerson", "rank": 1, "record": REC, "since": None, "until": None},
                             {"personId": PER, "kind": "KeyPerson", "rank": 2, "record": REC, "since": None, "until": None},
                             {"personId": PER2, "kind": "Parent", "rank": None, "record": REC, "since": None, "until": None}]
    assert plan["relations"] == [{"personId": PER, "kind": "KeyPerson"}, {"personId": PER, "kind": "KeyPerson"},
                                 {"personId": PER2, "kind": "Parent"}], "返事に出す形は、前のまま"
    assert ga.withdraw_plan(_world("NgAction"))["lines"] == []


def test_the_write_takes_one_line_at_a_time(monkeypatch):
    world = _world(relations=[_line(), _line(rank=2)])
    out, tx = _decide(world, monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]
    sets = [p for q, p in tx.sets if q == ga.SET_RELATION_INACTIVE]
    assert [(p["id"], p["kind"], p["rank"], p["record"]) for p in sets] == [(PER, "KeyPerson", 1, REC), (PER, "KeyPerson", 2, REC)]


@pytest.mark.parametrize("n", [0, 2])
def test_no_line_or_two_lines_stop_the_whole_withdrawal(monkeypatch, n):
    monkeypatch.setattr(ga, "withdraw_world", lambda tx, change_id, row=None: world)
    world = _world(relations=[_line()])
    from tests.test_withdraw_gate import CHP, NOW, STAFF, WHY, _Driver, _Tx
    tx = _Tx()
    plain = tx.run

    def run(query, **p):
        if query == ga.SET_RELATION_INACTIVE:
            return [{"n": n}]
        if "p.payload AS payload" in query:
            c, t = world["change"], world["target"]
            return [{"kind": c["kind"], "targetLabel": c["targetLabel"], "targetId": c["targetId"], "payload": c["payload"],
                     "label": t["label"], "id": t["id"], "status": t["status"], "mine": t["mine"],
                     "validTo": None, "validFrom": None, "node": {}, "registered": 0}]
        return plain(query, **p)
    tx.run = run
    out = ga.approve_withdraw(_Driver(tx), STAFF, {"label": "ChangeProposal", "id": CHP}, "req-1", WHY, now=NOW)
    assert not out["ok"] and "続柄" in out["errors"][0] and "何も変えていない" in out["errors"][0]


def test_what_the_live_test_puts_in_passes_the_gate_check():
    from nest.gate import validate as gv
    from tests import test_handover_two_live as live
    from tests.test_withdraw_gate import CLIENT, STAFF
    out = gv.validate(live.second_line_request(STAFF, CLIENT, PER, 2))
    assert out["ok"], out["errors"]
    out = gv.validate(live.second_line_request(STAFF, CLIENT, PER, 1, since="2027-02-01"))
    assert out["ok"], out["errors"]


# ---- 同じ人・同じ種類・同じ順位の線が二本、同じ記録だけを根拠にしていても取り消せる（2027-01-02 河原さん。台帳 G-180） ----

def _relation_audits(tx):
    return [p["props"] for q, p in tx.queries if "CREATE (a:AuditLog)" in q and p["props"]["targetLabel"] == "RELATED_TO"]


def test_the_relation_is_chosen_by_its_days_too():
    q = _flat(ga.SET_RELATION_INACTIVE)
    assert "coalesce(toString(r.since), '') = $since" in q and "coalesce(toString(r.until), '') = $until" in q


def test_one_who_ended_and_came_back_on_one_record_can_be_withdrawn(monkeypatch):
    """順位 1 で一度終わった線と、戻った線が、同じ記録だけを根拠にしている"""
    world = _world(relations=[_line(since="2026-01-01", until="2026-06-30"), _line(since="2026-10-01")], today=TODAY)
    plan = ga.withdraw_plan(world)
    assert [(x["since"], x["until"]) for x in plan["lines"]] == [("2026-01-01", "2026-06-30"), ("2026-10-01", None)]
    out, tx = _decide(world, monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]
    sets = [p for q, p in tx.sets if q == ga.SET_RELATION_INACTIVE]
    assert [(p["since"], p["until"], p["n"]) for p in sets] == [("2026-01-01", "2026-06-30", 1), ("2026-10-01", "", 1)]
    assert len(_relation_audits(tx)) == 2, "監査の記録は、外した線の数だけ"


def _same_lines_tx(monkeypatch, world, found):
    from tests.test_withdraw_gate import CHP, NOW, STAFF, WHY, _Driver, _Tx
    monkeypatch.setattr(ga, "withdraw_world", lambda tx, change_id, row=None: world)
    tx = _Tx()
    plain = tx.run

    def run(query, **p):
        if query == ga.SET_RELATION_INACTIVE:
            tx.sets.append((query, p))
            return [{"n": found if p["n"] == found else 0}]   # 本物の照会と同じ：本数が合うときだけ書く
        if "p.payload AS payload" in query:
            c, t = world["change"], world["target"]
            return [{"kind": c["kind"], "targetLabel": c["targetLabel"], "targetId": c["targetId"], "payload": c["payload"],
                     "label": t["label"], "id": t["id"], "status": t["status"], "mine": t["mine"],
                     "validTo": None, "validFrom": None, "node": {}, "registered": 0}]
        return plain(query, **p)
    tx.run = run
    return ga.approve_withdraw(_Driver(tx), STAFF, {"label": "ChangeProposal", "id": CHP}, "req-1", WHY, now=NOW), tx


def test_two_lines_that_cannot_be_told_apart_go_together(monkeypatch):
    """日付まで同じ二本：同じ組の本数を数え、その数と合うことを確かめて外す"""
    world = _world(relations=[_line(), _line()])
    out, tx = _same_lines_tx(monkeypatch, world, found=2)
    assert out["ok"], out["errors"]
    sets = [p for q, p in tx.sets if q == ga.SET_RELATION_INACTIVE]
    assert [p["n"] for p in sets] == [2], "同じ組は一度に、本数を添えて"
    assert len(_relation_audits(tx)) == 2


@pytest.mark.parametrize("found", [1, 3])
def test_a_different_number_of_lines_stops_everything(monkeypatch, found):
    """計画に無い線（ほかに有効な根拠があって残す線）に当たる・本数が違う → 全部をやめる"""
    world = _world(relations=[_line(), _line()])
    out, tx = _same_lines_tx(monkeypatch, world, found=found)
    assert not out["ok"] and "続柄" in out["errors"][0] and "何も変えていない" in out["errors"][0]


def test_the_write_changes_nothing_unless_the_number_matches():
    q = _flat(ga.SET_RELATION_INACTIVE)
    assert "WITH collect(r) AS found" in q and "WHERE size(found) = $n" in q, "本数が違えば、一本も書かない"


def test_the_count_of_those_taken_counts_only_the_line_of_today():
    """終わった線と今の線の二本を外すとき、今のキーパーソンから引くのは 1"""
    rel = [_line(since="2026-01-01", until="2026-06-30"), _line(since="2026-10-01")]
    assert ga.withdraw_plan(_world(relations=rel, today=TODAY, counts=_counts(KeyPerson=1)))["emptied"] == ["KeyPerson"]
    assert ga.withdraw_plan(_world(relations=rel, today=TODAY, counts=_counts(KeyPerson=2)))["emptied"] == []


def test_a_line_kept_by_other_evidence_is_not_in_the_plan():
    kept = _line(since="2026-10-01", evidence=[{"id": REC, "status": "Active"}, {"id": "REC-" + "8" * 26, "status": "Active"}])
    plan = ga.withdraw_plan(_world(relations=[_line(since="2026-01-01", until="2026-06-30"), kept]))
    assert [(x["since"], x["until"]) for x in plan["lines"]] == [("2026-01-01", "2026-06-30")] and plan["kept"]["facts"] == 1


def test_the_two_line_request_of_the_live_test_passes_the_gate_check():
    from nest.gate import validate as gv
    from tests import test_handover_two_live as live
    from tests.test_withdraw_gate import CLIENT, STAFF
    out = gv.validate(live.returned_request(STAFF, CLIENT))
    assert out["ok"], out["errors"]


# ---- 開始前の人の並び順と、今のキーパーソンの数（計画の 14 の直し 10） ----

from tests.test_handover_one import _personal, _skill  # noqa: E402
from tests.test_read_skills_canon import _problems  # noqa: E402

LATER_LAST = {
    "emergency-protocol": "ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 WHEN 'PrimaryDoctor' THEN 2 ELSE 1 END, "
                          "CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 1 ELSE 0 END, rt.rank",
    "visit-prep": "ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 ELSE 1 END, "
                  "CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 1 ELSE 0 END, rt.rank",
    "neo4j-support-db": "ORDER BY CASE rt.kind WHEN 'KeyPerson' THEN 0 ELSE 1 END, "
                        "CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 1 ELSE 0 END, rt.rank",
}


@pytest.mark.parametrize("skill", sorted(LATER_LAST))
def test_one_who_has_not_started_comes_after_those_of_today(skill):
    """先の日付の交代では、次の人（開始前）が、前の人と同じ順位にいる。同じ種類の中で、今の人を先に、開始前の人を後ろに並べる"""
    (q,) = [q for q in _personal(skill) if "ORDER BY CASE rt.kind" in q]
    assert LATER_LAST[skill] in q
    assert _problems("personal", q) == []
    assert "開始前の人は、同じ種類の中で、今の人の後ろに並ぶ" in _skill(skill)


def test_the_data_quality_skill_counts_the_key_persons_of_today():
    (q,) = [q for q in _personal("data-quality-agent") if "gdConfirmed" in q]
    assert ("sum(CASE WHEN p IS NULL OR rt.since > today THEN 0 ELSE 1 END) AS keyPersons, "
            "sum(CASE WHEN rt.since > today THEN 1 ELSE 0 END) AS kpLater") in q
    assert "count(p) AS keyPersons" not in q
    assert re.search(r"RETURN .*\bkeyPersons, kpLater, kpEnded\b", q)
    assert _problems("personal", q) == []
    text = _skill("data-quality-agent")
    assert "kpLater" in text and "未確認（開始前の人が n 人）" in text
    src = open("tests/test_end_day_live.py", encoding="utf-8").read()
    assert '(row["keyPersons"], row["kpLater"], row["kpEnded"]) == (1, 1, 1)' in src, "DB を使う試験が見る期待値"
