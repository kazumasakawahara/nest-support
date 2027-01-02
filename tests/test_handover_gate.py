"""交代の案を書く前の点検（ゲート。2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない（照会の答えを偽物で返す）。

- 前の人は、順位で決まる一本（有効・until が空・この本人・KeyPerson）。0 本・2 本以上は止める
- 同じ線に、未確定の交代・終わりの案が既にあれば、二つ目を止める
- 次の人の順位が、前の人のほかの人と期間で重なれば止める。前の人の線（終わる線）とは重なりに数えない
- 交代の次の人には「同じ種類の続柄が既にあれば止める」を当てない（2 番目が 1 番目になる、一度終わった人が戻る）
- 新しい人が次の人のとき、案の中身（payload）の名札は、発番した ID に置き換わる
"""
import json

from nest.gate import intake
from nest.gate import write as gw
from tests.test_existing_person import _plan
from tests.test_handover_intake import CLIENT, END, MEMO, NEXT, PREV, KIN, _check

OTHER_RANK = json.dumps({"kind": "KeyPerson", "rank": 2, "until": "2027-03-31"})
SAME_RANK = json.dumps({"kind": "KeyPerson", "rank": 1, "until": "2027-03-31"})


class Tx:
    def __init__(self, lines=({"since": None},), pending=(), taken=0, same=0, person="Active"):
        self.lines, self.pending, self.taken, self.same, self.person, self.asked = list(lines), list(pending), taken, same, person, []

    def run(self, query, **p):
        self.asked.append((query, p))
        if query == gw.PREVIOUS_LINES:
            assert p == {"person": PREV, "client": CLIENT, "kind": "KeyPerson", "rank": 1}
            return self.lines
        if query == gw.PENDING_HANDOVERS:
            assert p == {"person": PREV, "client": CLIENT}
            return self.pending
        if query == gw.RANK_TAKEN:
            return [{"n": self.taken}]
        if query == gw.SAME_RELATION:
            return [{"n": self.same}]
        if query == gw.SUCCESSOR_NOW:
            return [{"status": self.person}] if self.person else []
        return []


def _errors(tx, **kw):
    rep = _check(**kw)
    assert rep["ok"], rep["errors"]
    plan = _plan(rep["request"])
    errors, warnings = [], []
    gw._check_changes(tx, plan, errors, warnings)
    gw._check_ranks(tx, plan, errors)
    gw._check_relation_records(tx, plan, errors)
    return errors, plan


def test_a_handover_with_one_open_line_passes_the_gate():
    tx = Tx()
    errors, plan = _errors(tx)
    assert errors == []
    (rank,) = [p for q, p in tx.asked if q == gw.RANK_TAKEN]
    assert rank == {"client": CLIENT, "rank": 1, "from": "2027-01-10", "until": None, "skip": PREV}, "前の人の線は、重なりに数えない"
    assert not [q for q, _ in tx.asked if q == gw.SAME_RELATION], "交代の次の人には、同じ種類の続柄の点検を当てない"


def test_no_open_line_or_two_open_lines_stop():
    errors, _ = _errors(Tx(lines=()))
    assert any("前の人" in e and "0 本" in e and "何も書いていない" in e for e in errors), errors
    errors, _ = _errors(Tx(lines=({"since": None}, {"since": "2026-04-01"})))
    assert any("前の人" in e and "2 本" in e for e in errors), errors


def test_an_end_day_before_the_start_of_the_line_stops():
    errors, _ = _errors(Tx(lines=({"since": "2027-02-01"},)))
    assert any("始まりの日" in e and "2027-02-01" in e for e in errors), errors
    assert _errors(Tx(lines=({"since": "2027-01-09"},)))[0] == []


def test_a_second_pending_handover_on_the_same_line_stops_and_names_the_first():
    first = "CHP-" + "4" * 26
    errors, _ = _errors(Tx(pending=[{"id": first, "payload": SAME_RANK}]))
    assert any(first in e and "未確定の交代" in e for e in errors), errors
    assert _errors(Tx(pending=[{"id": first, "payload": OTHER_RANK}]))[0] == [], "ほかの順位の線の案は、別の線"
    errors, _ = _errors(Tx(pending=[{"id": first, "payload": SAME_RANK}]), memo=END, person=None)
    assert any(first in e for e in errors), "終わりだけの案も、同じ線の二つ目は止まる"


def test_a_rank_taken_by_someone_else_in_the_period_stops():
    errors, _ = _errors(Tx(taken=1))
    assert any("順位 1" in e and "期間の重なる人" in e for e in errors), errors


def test_the_next_person_must_be_an_active_person():
    for status in ("Pending", "Inactive", None):
        errors, _ = _errors(Tx(person=status))
        assert any("次の人" in e and "有効な人でない" in e for e in errors), (status, errors)


def test_an_end_alone_reads_only_the_line_and_the_pending_proposals():
    tx = Tx()
    errors, plan = _errors(tx, memo=END, person=None)
    assert errors == [] and {q for q, _ in tx.asked} == {gw.PREVIOUS_LINES, gw.PENDING_HANDOVERS}


def test_the_ref_of_a_new_next_person_becomes_the_issued_id_in_the_payload():
    tx = Tx()
    errors, plan = _errors(tx, person=None, new=("Sibling", KIN))
    assert errors == [], errors
    person = next(n for n in plan["nodes"] if n["label"] == "Person")["props"]["personId"]
    change = next(n for n in plan["nodes"] if n["label"] == "ChangeProposal")["props"]
    assert json.loads(change["payload"]) == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-09", "successorPersonId": person}
    assert not [q for q, _ in tx.asked if q == gw.SUCCESSOR_NOW], "同じ依頼で作る人は、読まない"
    line = next(r for r in plan["relationships"] if r["type"] == "RELATED_TO" and r["props"]["kind"] == "KeyPerson")
    assert line["from"][2] == person and line["props"]["status"] == "Pending" and str(line["props"]["since"]) == "2027-01-10"


def test_the_audit_of_the_handover_is_made_as_a_proposal():
    _, plan = _errors(Tx())
    kinds = {a["props"]["targetLabel"]: a["props"]["origin"] for a in plan["audits"]}
    assert kinds["ChangeProposal"] == "AiExtracted" and kinds["RELATED_TO"] == "AiExtracted" and kinds["Record"] == "AiExtracted"


def test_a_key_person_proposed_outside_a_handover_is_still_checked_for_the_same_relation():
    from tests.test_existing_person import PER, Tx as OldTx, _check as old_check
    plan = _plan(old_check()["request"])
    tx, errors = OldTx(same=1), []
    gw._check_relation_records(tx, plan, errors)
    assert any("同じ種類の続柄が既にある" in e for e in errors), errors
