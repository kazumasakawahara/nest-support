"""端末（scripts/review_proposals.py）：人の承認・差し戻しには、開いている本人の仮名を必ず渡す（2027-01-02 河原さん。台帳 G-180）。
DB を使わない。

- approve・reject の対象が人（PER-…）のとき、--code（本人の仮名）が無ければ止める。ゲートには client_code で渡す
- 続柄だけを変えたとき（有効な人の未確定の続柄など）は、「人」ではなく「続柄」を承認した・差し戻したと出す
- ほかの本人への未確定の続柄が残るときは、件数だけを出す
- 一覧（list）に、続柄だけが未確定の有効な人も出る
"""
import pytest

from nest.gate import approve as ap
from tests.test_review_show_content import CODE, NGA, PER, FakeDriver, _script

STAFF = "STF-" + "0" * 26
RELATION = {"kind": "KeyPerson", "status": "Active", "certainty": "Confirmed", "code": CODE}


def _gate(monkeypatch, **more):
    calls = []

    def fake(kind):
        def run(driver, staff, target, request_id, **kw):
            calls.append((kind, target, kw))
            return dict({"ok": True, "shown": [], "selfApproval": False, "relations": [RELATION], "errors": []}, **more)
        return run
    monkeypatch.setattr(ap, "approve", fake("approve"))
    monkeypatch.setattr(ap, "reject", fake("reject"))
    return calls


@pytest.mark.parametrize("cmd", ["approve", "reject"])
def test_a_person_needs_the_code_of_the_open_client(cmd, capsys, monkeypatch):
    calls = _gate(monkeypatch)
    assert _script().main([cmd, "--staff", STAFF, "--id", PER], driver=FakeDriver()) == 1
    out = capsys.readouterr().out
    assert "止めた" in out and "--code" in out and "本人の仮名" in out and calls == []


def test_a_code_that_is_not_a_display_code_stops(capsys, monkeypatch):
    calls = _gate(monkeypatch)
    assert _script().main(["approve", "--staff", STAFF, "--id", PER, "--code", "CLI-1"], driver=FakeDriver()) == 1
    assert "本人の仮名" in capsys.readouterr().out and calls == []


@pytest.mark.parametrize("cmd", ["approve", "reject"])
def test_the_code_reaches_the_gate(cmd, capsys, monkeypatch):
    calls = _gate(monkeypatch, decided="person", remaining=0)
    assert _script().main([cmd, "--staff", STAFF, "--id", PER, "--code", CODE], driver=FakeDriver()) == 0
    (kind, target, kw), = calls
    assert kind == cmd and target == {"label": "Person", "id": PER} and kw["client_code"] == CODE


def test_other_labels_need_no_code_and_pass_none(capsys, monkeypatch):
    calls = _gate(monkeypatch)
    assert _script().main(["approve", "--staff", STAFF, "--id", NGA], driver=FakeDriver()) == 0
    assert "client_code" not in calls[0][2]


def test_relations_only_is_printed_as_relations(capsys, monkeypatch):
    _gate(monkeypatch, decided="relations", remaining=2)
    assert _script().main(["approve", "--staff", STAFF, "--id", PER, "--code", CODE], driver=FakeDriver()) == 0
    out = capsys.readouterr().out
    assert "承認した：Person %s の続柄 1 本（人の状態は変えていない）" % PER in out
    assert "承認した：Person %s → Active" % PER not in out
    assert "ほかの本人への未確定の続柄が 2 件残っている（その本人の仮名を --code に渡して、もう一度決める）" in out


def test_a_rejection_of_relations_only_is_printed_as_relations(capsys, monkeypatch):
    _gate(monkeypatch, decided="relations", remaining=1, relations=[dict(RELATION, status="Inactive")])
    assert _script().main(["reject", "--staff", STAFF, "--id", PER, "--code", CODE, "--reason", "別の人（架空）"], driver=FakeDriver()) == 0
    out = capsys.readouterr().out
    assert "差し戻した：Person %s の続柄 1 本（人の状態は変えていない。理由：別の人（架空））" % PER in out
    assert "→ Inactive（理由" not in out


def test_the_list_also_finds_an_active_person_with_a_pending_relation():
    q = " ".join(_script().PENDING.split())
    assert "n.status = 'Pending' OR (n:Person AND EXISTS { (n)-[:RELATED_TO {status: 'Pending'}]->(:Client) })" in q


def test_the_list_marks_the_person_whose_relation_alone_waits(capsys):
    row = {"label": "Person", "origin": "AiExtracted", "at": None, "codes": [CODE], "node": {"personId": PER, "status": "Active"},
           "relations": [{"kind": "Sibling", "status": "Active", "code": CODE}, {"kind": "KeyPerson", "status": "Pending", "code": CODE}]}
    assert _script().main(["list"], driver=FakeDriver(rows=[row])) == 0
    out = capsys.readouterr().out
    (line,) = [l for l in out.split("\n") if l.startswith(PER)]
    assert "続柄だけが未確定（人は承認済み）" in line
