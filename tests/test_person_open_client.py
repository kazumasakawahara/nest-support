"""人の承認・差し戻しは、開いている本人への続柄だけを変える（2027-01-02 河原さん。台帳 G-180。計画の 14 の直し 8、36 の 2・3）。
DB を使わない。

- 本人の指定（仮名）は任意の引数。道具（review_item・reject_reason）と端末は、必ず渡す
- 指定が無いとき：その人の未確定の続柄が一人の本人へのものだけなら、今のとおり変える。二人以上の本人へのものがあれば止める
- 新しい人（未確定）が二人の本人への未確定の続柄を持つとき：一人を開いて承認すると、人は有効になり、もう一人への続柄は未確定のまま。
  返事に、残っている件数だけを出す。差し戻しのとき、もう一人への続柄が残っているなら、人の状態は変えない
- 根拠の記録が未確定かどうかの点検も、開いている本人への続柄の根拠だけを見る
- 有効な人の未確定の続柄：承認の記録（監査）を続柄の分だけ残し、人の承認の記録は足さない
"""
import datetime as dt

import pytest

from nest.gate import approve as ga

NOW = dt.datetime(2027, 1, 2, 3, 0, tzinfo=dt.timezone.utc)
STAFF = "STF-" + "0" * 26
PER = "PER-" + "8" * 26
A, B = "C-AAAAAA", "C-BBBBBB"
REC_A, REC_B = "REC-" + "A" * 26, "REC-" + "B" * 26


def rel(code, kind="Parent", status="Pending", record=REC_A, record_status="Active"):
    return {"code": code, "kind": kind, "status": status, "certainty": "Hearsay", "record": record, "recordStatus": record_status}


class Tx:
    """人ひとりと、その人から本人への続柄だけを持つ、偽の DB。"""

    def __init__(self, status="Pending", rels=()):
        self.status, self.rels, self.queries = status, [dict(r) for r in rels], []

    def _mine(self, code, status="Pending"):
        return [r for r in self.rels if r["status"] == status and (code is None or r["code"] == code)]

    def run(self, query, **p):
        self.queries.append((query, p))
        if "MATCH (s:Staff {staffId: $id})" in query:
            return [{"status": "Active", "role": "Staff"}]
        if query == ga.PERSON_SCOPE:
            if self.status is None:
                return []
            codes = sorted({r["code"] for r in self._mine(None)})
            return [{"status": self.status, "code": c, "n": len(self._mine(c))} for c in codes] or [{"status": self.status, "code": None, "n": 0}]
        if "RETURN t.status AS status, t.origin AS origin" in query:
            return [{"status": self.status, "origin": "AiExtracted"}] if self.status else []
        if query == ga.RELATION_EVIDENCE:
            found = {r["record"]: r["recordStatus"] for r in self._mine(p["code"])}
            return [{"id": k, "status": v, "ended": []} for k, v in sorted(found.items())]
        if query == ga.CHANGE_RELATIONS:
            changed = self._mine(p["code"])
            for r in changed:
                r["status"] = p["status"]
            return [_Row({k: r[k] for k in ("kind", "status", "certainty", "code")}) for r in changed]
        if "SET t.status" in query:
            self.status = "Active" if "'Active'" in query else "Inactive"
            return [{"n": 1}]
        if "count(a) AS n" in query:
            return [{"n": 0}]
        return []

    def audits(self):
        return [(p["props"]["action"], p["props"]["targetLabel"]) for q, p in self.queries if "CREATE (a:AuditLog)" in q]


class _Row(dict):
    def data(self):
        return dict(self)


class _Session:
    def __init__(self, tx):
        self.tx = tx

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_write(self, fn, *a):
        return fn(self.tx, *a)


class Driver:
    def __init__(self, tx):
        self.tx = tx

    def session(self, database=None):
        return _Session(self.tx)


def approve(tx, **kw):
    return ga.approve(Driver(tx), STAFF, {"label": "Person", "id": PER}, "req-1", now=NOW, **kw)


def reject(tx, **kw):
    return ga.reject(Driver(tx), STAFF, {"label": "Person", "id": PER}, "req-1", now=NOW, reason="別の人だった（架空）", **kw)


# ---- 照会の文 ----

def test_the_queries_look_only_at_the_open_client():
    for q in (ga.CHANGE_RELATIONS, ga.RELATION_EVIDENCE, ga.RELATIONS):
        assert "$code IS NULL OR c.displayCode = $code" in " ".join(q.split()), q[:60]


# ---- 指定が無いとき ----

def test_without_a_client_one_client_goes_as_before():
    tx = Tx(rels=[rel(A), rel(A, "KeyPerson")])
    out = approve(tx)
    assert out["ok"], out["errors"]
    assert tx.status == "Active" and [r["status"] for r in tx.rels] == ["Active", "Active"]
    assert tx.audits() == [("Approve", "Person"), ("Approve", "RELATED_TO"), ("Approve", "RELATED_TO")]
    assert out["decided"] == "person" and out["remaining"] == 0


@pytest.mark.parametrize("act", [approve, reject])
def test_without_a_client_two_clients_stop_and_change_nothing(act):
    tx = Tx(rels=[rel(A), rel(B, record=REC_B)])
    out = act(tx)
    assert not out["ok"] and "二人以上の本人" in out["errors"][0] and "何も変えていない" in out["errors"][0]
    assert A not in out["errors"][0] and B not in out["errors"][0], "ほかの本人の仮名は出さない"
    assert tx.status == "Pending" and [r["status"] for r in tx.rels] == ["Pending", "Pending"] and tx.audits() == []


# ---- 新しい人が、二人の本人への未確定の続柄を持つ ----

def test_approving_for_one_client_leaves_the_other_relation_pending():
    tx = Tx(rels=[rel(A), rel(B, record=REC_B)])
    out = approve(tx, client_code=A)
    assert out["ok"], out["errors"]
    assert tx.status == "Active" and [(r["code"], r["status"]) for r in tx.rels] == [(A, "Active"), (B, "Pending")]
    assert out["decided"] == "person" and out["remaining"] == 1
    assert [r["code"] for r in out["relations"]] == [A]
    assert B not in repr(out), "ほかの本人の仮名・ID は返さない"
    assert tx.audits() == [("Approve", "Person"), ("Approve", "RELATED_TO")]


def test_then_the_rest_is_approved_with_the_other_client_open():
    tx = Tx(status="Active", rels=[rel(A, status="Active"), rel(B, record=REC_B)])
    out = approve(tx, client_code=B)
    assert out["ok"], out["errors"]
    assert [(r["code"], r["status"]) for r in tx.rels] == [(A, "Active"), (B, "Active")]
    assert out["decided"] == "relations" and out["remaining"] == 0
    assert tx.audits() == [("Approve", "RELATED_TO")], "人の承認の記録は足さない。続柄の分だけ"
    assert not [q for q, _ in tx.queries if "CREATE (s)-[:APPROVED" in q], "人への承認の線も足さない"


def test_rejecting_while_another_relation_waits_keeps_the_person():
    tx = Tx(rels=[rel(A), rel(B, record=REC_B)])
    out = reject(tx, client_code=A)
    assert out["ok"], out["errors"]
    assert tx.status == "Pending", "人の状態は変えない"
    assert [(r["code"], r["status"]) for r in tx.rels] == [(A, "Inactive"), (B, "Pending")]
    assert out["decided"] == "relations" and out["remaining"] == 1
    assert tx.audits() == [("Reject", "RELATED_TO")]
    (audit,) = [p["props"] for q, p in tx.queries if "CREATE (a:AuditLog)" in q]
    assert audit["reason"] == "別の人だった（架空）"


def test_rejecting_the_last_relation_rejects_the_person_too():
    tx = Tx(rels=[rel(A)])
    out = reject(tx, client_code=A)
    assert out["ok"], out["errors"]
    assert tx.status == "Inactive" and tx.rels[0]["status"] == "Inactive"
    assert out["decided"] == "person" and out["remaining"] == 0
    assert tx.audits() == [("Reject", "Person"), ("Reject", "RELATED_TO")]


def test_rejecting_for_a_client_with_no_pending_relation_stops_when_others_wait():
    tx = Tx(rels=[rel(B, record=REC_B)])
    out = reject(tx, client_code=A)
    assert not out["ok"] and "この本人への未確定の続柄が無い" in out["errors"][0] and "何も変えていない" in out["errors"][0]
    assert tx.status == "Pending" and tx.rels[0]["status"] == "Pending"


# ---- 根拠の記録の点検は、開いている本人への続柄の根拠だけ ----

def test_pending_evidence_of_another_client_does_not_stop():
    tx = Tx(rels=[rel(A), rel(B, record=REC_B, record_status="Pending")])
    assert approve(tx, client_code=A)["ok"]
    tx = Tx(rels=[rel(A), rel(B, record=REC_B, record_status="Pending")])
    out = approve(tx, client_code=B)
    assert not out["ok"] and REC_B in out["errors"][0] and "根拠の記録が未確定" in out["errors"][0]
    assert tx.status == "Pending"


def test_evidence_state_takes_the_open_client():
    tx = Tx(rels=[rel(A), rel(B, record=REC_B, record_status="Pending")])
    assert ga.evidence_state(tx, "Person", "personId", PER, A) == (None, [], None)
    assert ga.evidence_state(tx, "Person", "personId", PER, B)[:2] == ("pending", [REC_B])
    assert ga.evidence_state(tx, "Person", "personId", PER)[:2] == ("pending", [REC_B]), "指定が無ければ、今のとおり全部を見る"


# ---- 有効な人の未確定の続柄 ----

def test_a_pending_relation_of_an_active_person_can_be_approved():
    tx = Tx(status="Active", rels=[rel(A, status="Active"), rel(A, "KeyPerson")])
    out = approve(tx, client_code=A)
    assert out["ok"], out["errors"]
    assert [r["status"] for r in tx.rels] == ["Active", "Active"] and tx.status == "Active"
    assert out["decided"] == "relations" and [r["kind"] for r in out["relations"]] == ["KeyPerson"]
    assert tx.audits() == [("Approve", "RELATED_TO")]


def test_a_pending_relation_of_an_active_person_can_be_rejected():
    tx = Tx(status="Active", rels=[rel(A, status="Active"), rel(A, "KeyPerson")])
    out = reject(tx, client_code=A)
    assert out["ok"], out["errors"]
    assert [r["status"] for r in tx.rels] == ["Active", "Inactive"] and tx.status == "Active", "人も、前からの続柄も変えない"
    assert out["decided"] == "relations" and tx.audits() == [("Reject", "RELATED_TO")]


def test_without_a_client_the_relation_of_an_active_person_goes_if_one_client():
    tx = Tx(status="Active", rels=[rel(A, "KeyPerson")])
    out = approve(tx)
    assert out["ok"] and out["decided"] == "relations", out


@pytest.mark.parametrize("act", [approve, reject])
def test_an_active_person_with_nothing_pending_stops_as_before(act):
    tx = Tx(status="Active", rels=[rel(A, status="Active")])
    out = act(tx, client_code=A)
    assert not out["ok"] and "Pending でない（Active）" in out["errors"][0]
    assert tx.audits() == []


def test_an_active_person_with_pending_only_for_another_client_stops():
    tx = Tx(status="Active", rels=[rel(B, record=REC_B)])
    out = approve(tx, client_code=A)
    assert not out["ok"] and "Pending でない（Active）" in out["errors"][0] and tx.rels[0]["status"] == "Pending"


def test_the_pending_evidence_of_the_relation_of_an_active_person_stops():
    tx = Tx(status="Active", rels=[rel(A, "KeyPerson", record_status="Pending")])
    out = approve(tx, client_code=A)
    assert not out["ok"] and "根拠の記録が未確定" in out["errors"][0] and tx.rels[0]["status"] == "Pending"


# ---- 形 ----

@pytest.mark.parametrize("code", ["", 3, "CLI-" + "1" * 26, "C-aaaaaa1"])
def test_a_client_that_is_not_a_display_code_stops(code):
    tx = Tx(rels=[rel(A)])
    out = approve(tx, client_code=code)
    assert not out["ok"] and "本人の仮名" in out["errors"][0] and tx.status == "Pending"


def test_other_labels_ignore_nothing_and_need_no_client():
    import inspect
    for fn in (ga.approve, ga.reject):
        assert inspect.signature(fn).parameters["client_code"].default is None


# ---- DB を使う試験が入れる形・見る値を、DB なしでも確かめる ----

def test_what_the_live_test_puts_in_passes_the_gate_check():
    from nest.gate import validate as gv
    from tests import test_person_open_client_live as live
    out = gv.validate(live.two_client_request(STAFF, "CLI-" + "1" * 26, "CLI-" + "2" * 26))
    assert out["ok"], out["errors"]


def test_the_scope_the_live_test_expects_is_what_the_reader_builds():
    scope = ga.person_scope(Tx(status="Active", rels=[rel(A, status="Active"), rel(B, record=REC_B)]), PER, B)
    assert scope == {"status": "Active", "code": B, "here": 1, "elsewhere": 0, "many": False}
    assert ga.person_mode(scope, "Approve") == (None, "relations")


# ---- 開いている本人への未確定の続柄が無いとき（2027-01-02 河原さん 09:49。台帳 G-181）----

def test_approving_for_a_client_with_no_pending_relation_stops_when_others_wait():
    """未確定の人を、その人に続柄が一本も無い本人を開いて承認しても、人だけが有効にならない"""
    tx = Tx(rels=[rel(B, record=REC_B), rel(B, "KeyPerson", record=REC_B)])
    out = approve(tx, client_code=A)
    assert not out["ok"] and "この本人への未確定の続柄が無い" in out["errors"][0] and "何も変えていない" in out["errors"][0]
    assert B not in out["errors"][0], "ほかの本人の仮名は出さない"
    assert tx.status == "Pending" and [r["status"] for r in tx.rels] == ["Pending", "Pending"] and tx.audits() == []
    scope = ga.person_scope(Tx(rels=[rel(B, record=REC_B)]), PER, A)
    assert ga.person_mode(scope, "Approve") == (ga.NOT_HERE, None) and ga.person_mode(scope, "Reject") == (ga.NOT_HERE, None)


@pytest.mark.parametrize("act, status, action", [(approve, "Active", "Approve"), (reject, "Inactive", "Reject")])
def test_a_person_with_no_relation_at_all_is_decided_as_before(act, status, action):
    """続柄が一本も無い未確定の人（話した人など）は、今までどおり"""
    tx = Tx(rels=[])
    out = act(tx, client_code=A)
    assert out["ok"], out["errors"]
    assert tx.status == status and tx.audits() == [(action, "Person")] and out["decided"] == "person" and out["remaining"] == 0


def test_the_teller_the_live_test_puts_in_passes_the_gate_check():
    from nest.gate import validate as gv
    from tests import test_person_open_client_live as live
    out = gv.validate(live.teller_request(STAFF, "CLI-" + "1" * 26))
    assert out["ok"], out["errors"]
    assert not [r for r in out["relationships"] if r["type"] == "RELATED_TO"]
