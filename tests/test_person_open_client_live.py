"""人の承認・差し戻しは、開いている本人への続柄だけを変える（2027-01-02 河原さん。台帳 G-180）。起動した試験用の DB で確かめる。
NEST_LIVE_DB=1 のときだけ。二人の本人に関係のある人（架空）で通す。

- 指定が無く、未確定の続柄が二人の本人にあれば、止めて何も変えない
- 根拠の記録の点検は、開いている本人への続柄の根拠だけ
- 一人を開いて承認すると、人は有効、もう一人への続柄は未確定のまま。残りは、もう一人を開いて承認する（監査は続柄の分だけ）
- 差し戻しで、もう一人への続柄が残っているなら、人の状態は変えない
- 窓の読む所と、端末の一覧の照会が、有効な人の未確定の続柄を見つける
"""
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import _count, _one, admin, client, driver  # noqa: E402,F401  フィクスチャ


def two_client_request(admin, client_a, client_b):  # noqa: F811
    """新しい人（未確定）一人と、二人の本人それぞれの記録を根拠にする、未確定の続柄二本（DB を使わない試験も、この形をゲートの検査に通す）"""
    word = uuid.uuid4().hex[:8]
    a, b, staff = {"label": "Client", "id": client_a}, {"label": "Client", "id": client_b}, {"label": "Staff", "id": admin}

    def rec(ref, who):
        text = "架空の話 %s：この人は%sの母だと、母が話した" % (word, who)
        return {"ref": ref, "label": "Record", "origin": "AiExtracted",
                "properties": {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}}
    line = {"kind": "Parent", "certainty": "Hearsay"}
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
            "nodes": [rec("ra", "兄"), rec("rb", "弟"), {"ref": "p", "label": "Person", "origin": "AiExtracted", "properties": {}}],
            "relationships": [{"type": "ABOUT", "from": "ra", "to": a}, {"type": "AUTHORED_BY", "from": "ra", "to": staff},
                              {"type": "ABOUT", "from": "rb", "to": b}, {"type": "AUTHORED_BY", "from": "rb", "to": staff},
                              {"type": "RELATED_TO", "from": "p", "to": a, "properties": dict(line, evidenceRecordIds=["ra"])},
                              {"type": "RELATED_TO", "from": "p", "to": b, "properties": dict(line, evidenceRecordIds=["rb"])}]}


def _second_client(driver, admin):  # noqa: F811
    from nest.gate import write as gw
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}],
                     "relationships": []}, driver)
    assert out["ok"], out["errors"]
    return out["ids"]["c"]


def _code(driver, client_id):  # noqa: F811
    return _one(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", id=client_id)[0]["code"]


def _state(driver, person):  # noqa: F811
    rows = _one(driver, "MATCH (p:Person {personId: $p})-[r:RELATED_TO]->(c:Client) RETURN p.status AS person, c.clientId AS client, "
                        "r.status AS status", p=person)
    return rows[0]["person"], {r["client"]: r["status"] for r in rows}


def _audits(driver, person, action, label):  # noqa: F811
    return _count(driver, "MATCH (a:AuditLog {action: $a, targetLabel: $l, targetId: $p}) RETURN count(a) AS n", a=action, l=label, p=person)


def _two(driver, admin, client):  # noqa: F811
    from nest.gate import write as gw
    other = _second_client(driver, admin)
    out = gw.submit(two_client_request(admin, client, other), driver)
    assert out["ok"], out["errors"]
    return other, out["ids"]["p"], out["ids"]["ra"], out["ids"]["rb"]


def _rid():
    return "req-" + uuid.uuid4().hex


def test_a_person_of_two_clients_is_approved_one_client_at_a_time(driver, admin, client):  # noqa: F811
    from nest.gate import approve as ga
    from nest.gate import review_window as rw
    other, person, ra, rb = _two(driver, admin, client)
    a, b = _code(driver, client), _code(driver, other)
    target = {"label": "Person", "id": person}
    assert ga.approve(driver, admin, {"label": "Record", "id": ra}, _rid())["ok"]

    out = ga.approve(driver, admin, target, _rid())
    assert not out["ok"] and "二人以上の本人" in out["errors"][0], out["errors"]
    assert a not in out["errors"][0] and b not in out["errors"][0]
    assert _state(driver, person) == ("Pending", {client: "Pending", other: "Pending"})

    out = ga.approve(driver, admin, target, _rid(), client_code=b)
    assert not out["ok"] and rb in out["errors"][0] and ra not in out["errors"][0], "点検するのは、開いている本人への続柄の根拠だけ"

    out = ga.approve(driver, admin, target, _rid(), client_code=a)
    assert out["ok"], out["errors"]
    assert (out["decided"], out["remaining"]) == ("person", 1) and [r["code"] for r in out["relations"]] == [a]
    assert b not in repr(out) and other not in repr(out), "ほかの本人の仮名・ID は返さない"
    assert _state(driver, person) == ("Active", {client: "Active", other: "Pending"})
    assert (_audits(driver, person, "Approve", "Person"), _audits(driver, person, "Approve", "RELATED_TO")) == (1, 1)

    # 窓の読む所と、端末の一覧の照会が、有効な人の未確定の続柄を見つける
    found = rw._read(driver, b, "Person", person)
    assert found.get("errors") is None and found["scope"] == {"mode": "relations", "here": 1, "elsewhere": 0, "status": "Active"}
    assert [r["code"] for r in found["relations"]] == [b], "窓に出すのは、開いている本人への続柄だけ"
    assert rw._read(driver, a, "Person", person)["errors"], "この本人への未確定の続柄は、もう無い"
    assert found["state"][:2] == ("pending", [rb])

    assert ga.approve(driver, admin, {"label": "Record", "id": rb}, _rid())["ok"]
    out = ga.approve(driver, admin, target, _rid(), client_code=b)
    assert out["ok"], out["errors"]
    assert (out["decided"], out["remaining"]) == ("relations", 0)
    assert _state(driver, person) == ("Active", {client: "Active", other: "Active"})
    assert (_audits(driver, person, "Approve", "Person"), _audits(driver, person, "Approve", "RELATED_TO")) == (1, 2), \
        "人の承認の記録は足さない。続柄の分だけ"
    assert _count(driver, "MATCH (:Staff)-[a:APPROVED]->(:Person {personId: $p}) RETURN count(a) AS n", p=person) == 1


def test_rejecting_for_one_client_keeps_the_person_while_the_other_waits(driver, admin, client):  # noqa: F811
    from nest.gate import approve as ga
    other, person, ra, rb = _two(driver, admin, client)
    a, b = _code(driver, client), _code(driver, other)
    target = {"label": "Person", "id": person}
    out = ga.reject(driver, admin, target, _rid(), reason="別の人だった（架空）", client_code=a)
    assert out["ok"], out["errors"]
    assert (out["decided"], out["remaining"]) == ("relations", 1)
    assert _state(driver, person) == ("Pending", {client: "Inactive", other: "Pending"})
    assert (_audits(driver, person, "Reject", "Person"), _audits(driver, person, "Reject", "RELATED_TO")) == (0, 1)

    out = ga.reject(driver, admin, target, _rid(), reason="別の人だった（架空）", client_code=b)
    assert out["ok"], out["errors"]
    assert (out["decided"], out["remaining"]) == ("person", 0)
    assert _state(driver, person) == ("Inactive", {client: "Inactive", other: "Inactive"})
    assert (_audits(driver, person, "Reject", "Person"), _audits(driver, person, "Reject", "RELATED_TO")) == (1, 2)


def test_the_terminal_list_finds_the_active_person_whose_relation_waits(driver, admin, client, capsys):  # noqa: F811
    from nest.gate import approve as ga
    from nest.gate import review_window as rw
    other, person, ra, rb = _two(driver, admin, client)
    assert ga.approve(driver, admin, {"label": "Record", "id": ra}, _rid())["ok"]
    assert ga.approve(driver, admin, {"label": "Person", "id": person}, _rid(), client_code=_code(driver, client))["ok"]
    term = rw._terminal()
    assert term.main(["list", "--code", _code(driver, other)], driver=driver) == 0
    (line,) = [l for l in capsys.readouterr().out.split("\n") if l.startswith(person)]
    assert "続柄だけが未確定（人は承認済み）" in line


def teller_request(admin, client_id):  # noqa: F811
    """話した人（未確定。続柄は一本も無い）と、その人が話した記録（DB を使わない試験も、この形をゲートの検査に通す）"""
    word = uuid.uuid4().hex[:8]
    text = "架空の話 %s：親戚が、本人は元気だと話した" % word
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
            "nodes": [{"ref": "r", "label": "Record", "origin": "AiExtracted",
                       "properties": {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}},
                      {"ref": "p", "label": "Person", "origin": "AiExtracted", "properties": {}}],
            "relationships": [{"type": "ABOUT", "from": "r", "to": {"label": "Client", "id": client_id}},
                              {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": admin}},
                              {"type": "TOLD_BY", "from": "r", "to": "p"}]}


def test_a_person_is_not_approved_with_a_client_open_who_has_no_relation_of_theirs(driver, admin, client):  # noqa: F811
    """2027-01-02 河原さん 09:49（台帳 G-181）：続柄が一本も無い本人を開いて承認しても、人だけが有効にならない"""
    from nest.gate import approve as ga
    from nest.gate import review_window as rw
    other, person, ra, rb = _two(driver, admin, client)
    third = _code(driver, _second_client(driver, admin))
    target = {"label": "Person", "id": person}
    for act in (lambda: ga.approve(driver, admin, target, _rid(), client_code=third),
                lambda: ga.reject(driver, admin, target, _rid(), reason="別の人だった（架空）", client_code=third)):
        out = act()
        assert not out["ok"] and "この本人への未確定の続柄が無い" in out["errors"][0], out
        assert _code(driver, client) not in out["errors"][0] and _code(driver, other) not in out["errors"][0]
        assert _state(driver, person) == ("Pending", {client: "Pending", other: "Pending"})
    assert _audits(driver, person, "Approve", "Person") + _audits(driver, person, "Reject", "Person") == 0
    assert rw._read(driver, third, "Person", person)["errors"], "窓も出さない"


def test_a_teller_with_no_relation_is_approved_as_before(driver, admin, client):  # noqa: F811
    from nest.gate import approve as ga
    from nest.gate import write as gw
    out = gw.submit(teller_request(admin, client), driver)
    assert out["ok"], out["errors"]
    person = out["ids"]["p"]
    done = ga.approve(driver, admin, {"label": "Person", "id": person}, _rid(), client_code=_code(driver, client))
    assert done["ok"], done["errors"]
    assert (done["decided"], done["remaining"]) == ("person", 0)
    assert _count(driver, "MATCH (p:Person {personId: $p, status: 'Active'}) RETURN count(p) AS n", p=person) == 1
