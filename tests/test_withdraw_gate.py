"""取り消し（正典 v0.17。2027-01-01 河原さん。台帳 G-169・G-170。計画 `docs/proposals/2027-01-01-withdraw-plan.md`）：
正典・ゲート・承認。DB を使わない。

- 正典 v0.17：changeKind に Withdraw、TARGETS の終点に Record と ChangeProposal。新しいラベル・項目は足さない
- 取り消しの案は未確定で入る。根拠の線は結ばない。payload は {}。対象はまだ変えない
- 禁忌・推奨ケアを作るときの validTo は、ゲートが止める（終わりの日は、失効の案の承認だけが書く）
- 一緒に外れるもの：取り消す記録だけを根拠にする事実・続柄・確認の記録（Review は CONFIRMS）・承認済みの失効の案
- 失効の案は、残る根拠だけで出せるとき（禁忌は推測だけでない・終わりの日が残る根拠と合う）だけ残す
- 終わりの日は、取り消されていない承認済みの失効の案のうち、承認がいちばん新しいものの日付に決め直す。無ければ空
- 承認には理由が要る。理由は、取り消しの案の Approve の記録一件にだけ書く。外したものは Inactivate を一件ずつ
"""
import datetime as dt
import subprocess
import sys
from pathlib import Path

import pytest

from nest import canon, semantics
from nest.gate import approve as ga
from nest.gate import validate as gv
from nest.gate import write as gw

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = (ROOT / "docs" / "SCHEMA.md").read_text(encoding="utf-8")
SEMANTICS = (ROOT / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
C = canon.load(ROOT / "docs" / "SCHEMA.md")
NOW = dt.datetime(2027, 1, 1, 3, 0, tzinfo=dt.timezone.utc)
STAFF = "STF-" + "0" * 26
CLIENT = "CLI-" + "1" * 26
NGA = "NGA-" + "2" * 26
NGA2 = "NGA-" + "B" * 26
CPF = "CPF-" + "3" * 26
REC = "REC-" + "4" * 26
REC2 = "REC-" + "A" * 26
CHP = "CHP-" + "5" * 26      # 取り消しの案
EXP = "CHP-" + "6" * 26      # 承認済みの失効の案
EXP2 = "CHP-" + "7" * 26
PER = "PER-" + "8" * 26
REV = "REV-" + "9" * 26
WHY = "別の人の書面を取り違えた（架空）"
TODAY = "2027-01-01"
TARGET_ID = {"NgAction": NGA, "CarePreference": CPF, "Record": REC, "ChangeProposal": EXP}


# ---- 正典 ----

def test_the_schema_is_v017_and_the_drift_is_zero():
    assert SCHEMA.splitlines()[0] == "# nest-support スキーマ正典 — v0.18"  # 2027-01-02：交代で v0.18（台帳 G-176）。v0.17 の履歴は下で確かめる
    (history,) = [l for l in SCHEMA.splitlines() if l.startswith("- v0.17（2027-01-01）")]
    for word in ("G-170", "Withdraw", "TARGETS", "Record", "reason", "validTo", "Inactivate"):
        assert word in history, word
    assert len([l for l in SCHEMA.splitlines() if l.startswith("- v0.16（2027-01-01）")]) == 1, "前の版の履歴は残す"
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_drift.py")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and "ずれ 0 件" in out.stdout, out.stdout[-300:]


def test_withdraw_is_added_without_a_new_label_or_item():
    assert C["enums"]["changeKind"] == ["Expire", "Withdraw", "Handover"], "交代は v0.18 で足した（台帳 G-176）"
    rels = C["personal"]["relationships"]
    assert rels["TARGETS"] == {"from": ["ChangeProposal"], "to": ["NgAction", "CarePreference", "Record", "ChangeProposal", "Person"],
                               "required": [], "optional": []}
    assert C["personal"]["nodes"]["ChangeProposal"] == {
        "required": ["changeProposalId", "kind", "targetLabel", "targetId", "payload"], "optional": [], "unique": ["changeProposalId"]}
    assert C["personal"]["nodes"]["AuditLog"]["optional"] == ["selfApproval", "retentionId", "purgedCounts", "keptPersons", "reason"]
    assert "Inactivate" in C["enums"]["auditAction"] and "Withdraw" not in C["enums"]["auditAction"]
    assert gv.WITHDRAW_TARGETS == {"NgAction": "禁忌", "CarePreference": "推奨ケア", "Record": "記録", "ChangeProposal": "承認済みの失効の案"}


def test_the_words_shown_to_people_are_in_semantics():
    assert semantics.enum_names()["changeKind"] == {"Expire": "失効", "Withdraw": "取り消し", "Handover": "交代"}
    (start,) = [i for i, l in enumerate(SEMANTICS.splitlines()) if l.startswith("### SEM-WDR-01")]
    body = "\n".join(SEMANTICS.splitlines()[start:start + 45])
    for word in ("そもそも事実でなかった", "Inactive", "Inactivate", "CONFIRMS", "未確認", "より後", "同じ書面", "G-170", "理由"):
        assert word in body, word


# ---- 依頼の形 ----

def _change(label="NgAction", origin="AiExtracted", **props):
    return {"ref": "change-1", "label": "ChangeProposal", "origin": origin,
            "properties": dict({"kind": "Withdraw", "targetLabel": label, "targetId": TARGET_ID[label], "payload": "{}"}, **props)}


def _rels(label="NgAction", target=None, more=()):
    return [{"type": "ABOUT", "from": "change-1", "to": {"label": "Client", "id": CLIENT}},
            {"type": "TARGETS", "from": "change-1", "to": {"label": label, "id": target or TARGET_ID[label]}}] + list(more)


def _req(nodes=None, rels=None):
    return {"requestId": "req-1", "actorStaffId": STAFF, "nodes": [_change()] if nodes is None else nodes,
            "relationships": _rels() if rels is None else rels}


@pytest.mark.parametrize("label", sorted(TARGET_ID))
def test_a_withdraw_request_passes_for_each_kind_of_target_and_is_pending(label):
    rep = gv.validate(_req([_change(label)], _rels(label)))
    assert rep["ok"], rep["errors"]
    (node,) = rep["nodes"]
    assert node["status"] == "Pending" and node["properties"]["payload"] == "{}"


EVIDENCE = {"type": "EVIDENCED_BY", "from": "change-1", "to": {"label": "Record", "id": REC2}}


@pytest.mark.parametrize("nodes, rels, word", [
    ([_change(origin="Human")], None, "未確定"),
    ([_change(payload='{"validTo":"2027-01-10"}')], None, "payload"),
    ([_change(payload="取り違え")], None, "payload"),
    ([_change(payload='{"reason":"取り違え"}')], None, "payload"),
    ([_change(reason="取り違え")], None, "reason"),
    ([_change(targetId="NGA-bad")], None, "targetId"),
    ([_change("Record", targetId=NGA)], _rels("Record"), "targetId"),
    ([_change(targetLabel="Person", targetId=PER)], _rels("NgAction"), "targetLabel"),
    (None, _rels(more=[EVIDENCE]), "根拠"),
    (None, _rels()[1:], "ABOUT"),
    (None, _rels()[:1], "TARGETS"),
    (None, _rels("CarePreference"), "TARGETS"),
])
def test_a_withdraw_request_of_the_wrong_shape_is_stopped_before_the_db(nodes, rels, word):
    rep = gv.validate(_req(nodes, rels))
    assert not rep["ok"] and any(word in e for e in rep["errors"]), rep["errors"]


def test_an_expire_request_still_needs_its_evidence_and_its_day():
    node = {"ref": "change-1", "label": "ChangeProposal", "origin": "AiExtracted",
            "properties": {"kind": "Expire", "targetLabel": "NgAction", "targetId": NGA, "payload": '{"validTo":"2027-01-10"}'}}
    assert gv.validate(_req([node], _rels(more=[EVIDENCE])))["ok"]
    assert any("根拠" in e for e in gv.validate(_req([node], _rels()))["errors"])
    bad = dict(node, properties=dict(node["properties"], payload="{}"))
    assert any("payload" in e for e in gv.validate(_req([bad], _rels(more=[EVIDENCE])))["errors"])
    rec = dict(node, properties=dict(node["properties"], targetLabel="Record", targetId=REC))
    assert any("targetLabel" in e for e in gv.validate(_req([rec], _rels("Record", more=[EVIDENCE])))["errors"]), "失効にできるのは禁忌と推奨ケアだけ"


@pytest.mark.parametrize("label, props, tie", [
    ("NgAction", {"action": "大きな音を立てる（架空）", "riskLevel": "Panic"}, "MUST_AVOID"),
    ("CarePreference", {"category": "Communication", "instruction": "ゆっくり話す（架空）"}, "REQUIRES")])
def test_a_last_day_cannot_be_written_when_a_fact_is_made(label, props, tie):
    """終わりの日は、根拠つきの失効の案の承認だけが書く（2027-01-01 河原さん。計画の 6 の (エ)）"""
    def req(**more):
        node = {"ref": "f", "label": label, "origin": "AiExtracted", "properties": dict(props, **more)}
        return {"requestId": "r", "actorStaffId": STAFF, "nodes": [node], "relationships": [
            {"type": tie, "from": {"label": "Client", "id": CLIENT}, "to": "f"},
            {"type": "EVIDENCED_BY", "from": "f", "to": {"label": "Record", "id": REC}}]}
    ok = gv.validate(req())
    assert ok["ok"], ok["errors"]
    rep = gv.validate(req(validTo="2027-03-31"))
    assert not rep["ok"] and any("validTo" in e and "失効の案" in e for e in rep["errors"]), rep["errors"]
    assert gv.validate(req(validFrom="2026-04-01"))["ok"], "始まりの日は、今までどおり書ける"


# ---- ゲートが未確定で書く（偽の DB） ----

class _Tx:
    def __init__(self, target=None, pending=()):
        self.target = {"status": "Active", "mine": True, "kind": None, "subjectStatus": None} if target is None else target
        self.pending, self.queries, self.sets = list(pending), [], []

    def run(self, query, **p):
        self.queries.append((query, p))
        if "MATCH (s:Staff {staffId: $id})" in query:
            return [{"status": "Active", "role": "Staff"}]
        if "SET " in query and "CREATE" not in query:
            self.sets.append((query, p))
            return [{"n": 1}]
        if "AS subjectStatus" in query:
            return [self.target] if self.target else []
        if "ChangeProposal {status: 'Pending'}" in query:
            return [{"id": i} for i in self.pending if p.get("kind") == "Withdraw"]
        if "RETURN count(n) AS n" in query or "RETURN count(r) AS n" in query:
            return [{"n": 1}]
        if "RETURN t.status AS status, t.origin AS origin" in query:
            return [{"status": "Pending", "origin": "AiExtracted"}]
        if "count(a) AS n" in query:
            return [{"n": 0}]
        return []


class _Driver:
    def __init__(self, tx):
        self.tx = tx

    def session(self, **kw):
        driver = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute_write(self, fn, *args):
                return fn(driver.tx, *args)
        return S()


def _submit(label="NgAction", **world):
    tx = _Tx(**world)
    return gw.submit(_req([_change(label)], _rels(label)), _Driver(tx), now=NOW), tx


def _created(tx, what):
    return [(q, p) for q, p in tx.queries if q.startswith("CREATE (n:%s)" % what) or ("-[r:%s]->" % what) in q]


@pytest.mark.parametrize("label", ["NgAction", "CarePreference", "Record"])
def test_the_gate_writes_the_proposal_as_pending_and_leaves_the_target_alone(label):
    out, tx = _submit(label)
    assert out["ok"], out["errors"]
    ((_, p),) = _created(tx, "ChangeProposal")
    props = p["props"]
    assert props["status"] == "Pending" and props["kind"] == "Withdraw" and props["payload"] == "{}"
    assert props["targetLabel"] == label and props["targetId"] == TARGET_ID[label]
    assert len(_created(tx, "ABOUT")) == 1 and len(_created(tx, "TARGETS")) == 1 and _created(tx, "EVIDENCED_BY") == []
    assert tx.sets == [], "対象は、承認まで変えない"


def test_an_approved_expire_proposal_can_be_the_target():
    out, tx = _submit("ChangeProposal", target={"status": "Active", "mine": True, "kind": "Expire", "subjectStatus": "Active"})
    assert out["ok"], out["errors"]
    assert len(_created(tx, "ChangeProposal")) == 1


@pytest.mark.parametrize("label, target, word", [
    ("NgAction", False, "この本人の"), ("Record", {"status": "Active", "mine": False, "kind": None, "subjectStatus": None}, "この本人の"),
    ("NgAction", {"status": "Pending", "mine": True, "kind": None, "subjectStatus": None}, "差し戻し"),
    ("Record", {"status": "Inactive", "mine": True, "kind": None, "subjectStatus": None}, "有効"),
    ("ChangeProposal", {"status": "Pending", "mine": True, "kind": "Expire", "subjectStatus": "Active"}, "差し戻し"),
    ("ChangeProposal", {"status": "Active", "mine": True, "kind": "Withdraw", "subjectStatus": "Active"}, "失効の案"),
    ("ChangeProposal", {"status": "Active", "mine": True, "kind": "Expire", "subjectStatus": "Inactive"}, "対象"),
])
def test_the_gate_stops_a_target_that_cannot_be_withdrawn(label, target, word):
    out, tx = _submit(label, target=target)
    assert not out["ok"] and any(word in e for e in out["errors"]), out["errors"]
    assert _created(tx, "ChangeProposal") == []


def test_a_second_pending_withdraw_for_the_same_target_is_stopped_and_names_the_first():
    out, tx = _submit(pending=[EXP2])
    assert not out["ok"] and any(EXP2 in e and "未確定の取り消しの案" in e for e in out["errors"]), out["errors"]
    (q, p) = next((q, p) for q, p in tx.queries if "ChangeProposal {status: 'Pending'}" in q)
    assert p["kind"] == "Withdraw", "未確定の失効の案は、取り消しの案を止めない（計画の 6 の (ウ)）"


# ---- 一緒に外れるものを数える（DB を読んだ後の計算だけ） ----

def _rec(rid=REC, status="Active", certainty="Hearsay", quote="母から聞いた（架空）。", heard=None, about=None):
    return {"id": rid, "status": status, "certainty": certainty, "quote": quote, "heardOn": heard, "aboutDate": about}


def _fact(label="NgAction", fid=NGA, status="Active", evidence=None, **node):
    return {"label": label, "id": fid, "status": status, "node": node, "evidence": [_rec()] if evidence is None else evidence}


def _expire(eid=EXP, day="2026-12-20", subject=None, evidence=None, status="Active"):
    return {"label": "ChangeProposal", "id": eid, "status": status, "kind": "Expire", "day": day, "node": {},
            "subject": {"label": "NgAction", "id": NGA2, "status": "Active", "validTo": day, "node": {}} if subject is None else subject,
            "evidence": [_rec()] if evidence is None else evidence}


def _world(label="Record", **over):
    world = {"change": {"id": CHP, "kind": "Withdraw", "status": "Pending", "targetLabel": label, "targetId": TARGET_ID[label],
                        "payload": "{}", "client": CLIENT, "code": "C-7K3M9Q"},
             "target": {"label": label, "id": TARGET_ID[label], "status": "Active", "mine": True, "node": {}},
             "dependents": [], "relations": [], "reviews": [], "siblings": [], "expires": {}, "pendingChanges": [],
             "counts": {"NgAction": 2, "CarePreference": 2, "KeyPerson": 2, "Guardianship": 0, "Certificate": 0, "CareRole": 0},
             "reviewCounts": {}, "today": TODAY}
    world.update(over)
    return world


def _ids(items):
    return sorted((i["label"], i["id"]) for i in items)


def test_a_fact_alone_is_withdrawn_and_pending_expire_proposals_stay():
    plan = ga.withdraw_plan(_world("NgAction", pendingChanges=[{"id": EXP2, "kind": "Expire"}]))
    assert plan["errors"] == [] and _ids(plan["items"]) == [("NgAction", NGA)]
    assert plan["relations"] == [] and plan["validTo"] == [] and plan["kept"]["pendingChanges"] == [EXP2]


def test_a_record_takes_the_facts_that_stand_on_it_alone():
    world = _world(dependents=[
        _fact(),                                                               # この記録だけ → 外す
        _fact("CarePreference", CPF, evidence=[_rec(), _rec(REC2)]),            # ほかに有効な根拠 → 残す
        _fact("Condition", "CND-" + "1" * 26, evidence=[_rec(), _rec(REC2, "Pending")]),   # ほかの根拠は未確定 → 外す
        _fact("Wish", "WSH-" + "1" * 26, evidence=[_rec(), _rec(REC2, "Inactive")]),       # ほかの根拠は差し戻し済み → 外す
        _fact("Certificate", "CRT-" + "1" * 26, status="Pending")])             # 未確定 → 状態を変えずに残す
    plan = ga.withdraw_plan(world)
    assert plan["errors"] == []
    assert _ids(plan["items"]) == sorted([("Record", REC), ("NgAction", NGA), ("Condition", "CND-" + "1" * 26), ("Wish", "WSH-" + "1" * 26)])
    assert plan["items"][0] == {"label": "Record", "id": REC}, "対象を先に"
    assert plan["kept"]["facts"] == 1 and plan["kept"]["pending"] == [{"label": "Certificate", "id": "CRT-" + "1" * 26}]


def test_a_relation_is_counted_by_its_record_ids_and_the_person_is_left():
    world = _world(relations=[
        {"personId": PER, "kind": "KeyPerson", "status": "Active", "rank": 1, "evidence": [{"id": REC, "status": "Active"}]},
        {"personId": PER, "kind": "Parent", "status": "Active", "rank": None,
         "evidence": [{"id": REC, "status": "Active"}, {"id": REC2, "status": "Active"}]},
        {"personId": "PER-" + "7" * 26, "kind": "Sibling", "status": "Pending", "rank": None, "evidence": [{"id": REC, "status": "Active"}]}])
    plan = ga.withdraw_plan(world)
    assert plan["relations"] == [{"personId": PER, "kind": "KeyPerson"}]
    assert not any(i["label"] == "Person" for i in plan["items"]), "人は Inactive にしない"
    assert plan["kept"]["facts"] == 1 and plan["kept"]["pending"] == [{"label": "Person", "id": "PER-" + "7" * 26}]


def test_a_review_that_confirms_only_this_record_goes_with_it():
    """確認の記録は CONFIRMS で結ばれる（EVIDENCED_BY ではない）。数え落とすと、書面を取り消した後も「確認済み（0 件）」と出る"""
    other = "REV-" + "8" * 26
    world = _world(reviews=[
        {"id": REV, "domain": "NgAction", "status": "Active", "reviewedAt": "2026-12-01T00:00:00Z", "confirms": [{"id": REC, "status": "Active"}]},
        {"id": other, "domain": "CarePreference", "status": "Active", "reviewedAt": "2026-12-01T00:00:00Z",
         "confirms": [{"id": REC, "status": "Active"}, {"id": REC2, "status": "Active"}]}],
        counts={"NgAction": 0, "CarePreference": 0, "KeyPerson": 0, "Guardianship": 0, "Certificate": 0, "CareRole": 0},
        reviewCounts={"NgAction": 1, "CarePreference": 1})
    plan = ga.withdraw_plan(world)
    assert ("Review", REV) in _ids(plan["items"]) and ("Review", other) not in _ids(plan["items"])
    assert plan["unconfirmed"] == ["NgAction"], "有効が 0 件で、残る確認も無い領域は、確認済み（0 件）から未確認に変わる"


def test_a_domain_that_becomes_empty_is_named():
    world = _world(dependents=[_fact(), _fact("NgAction", NGA2)],
                   counts={"NgAction": 2, "CarePreference": 1, "KeyPerson": 0, "Guardianship": 0, "Certificate": 0, "CareRole": 0})
    assert ga.withdraw_plan(world)["emptied"] == ["NgAction"]
    world["counts"]["NgAction"] = 3
    assert ga.withdraw_plan(world)["emptied"] == []


def test_other_records_from_the_same_document_are_reported_not_withdrawn():
    world = _world(siblings=[{"id": REC2, "status": "Active"}, {"id": "REC-" + "C" * 26, "status": "Pending"}])
    plan = ga.withdraw_plan(world)
    assert _ids(plan["items"]) == [("Record", REC)]
    assert plan["kept"]["siblings"] == {"active": [REC2], "pending": ["REC-" + "C" * 26]}


# (ア) 承認済みの失効の案

def _expires(*rows):
    return {NGA2: [{"id": i, "day": d, "at": at} for i, d, at in rows]}


def test_an_expire_proposal_that_stands_on_this_record_alone_goes_and_the_fact_is_valid_again():
    world = _world(dependents=[_expire()], expires=_expires((EXP, "2026-12-20", "2026-12-21T00:00:00Z")))
    plan = ga.withdraw_plan(world)
    assert plan["errors"] == [] and ("ChangeProposal", EXP) in _ids(plan["items"])
    assert plan["validTo"] == [{"label": "NgAction", "id": NGA2, "before": "2026-12-20", "after": None}]
    assert plan["restored"] == [{"label": "NgAction", "id": NGA2}]


@pytest.mark.parametrize("other, stays", [
    (_rec(REC2, heard="2026-12-20"), True),                                              # 残る根拠の日付と合う
    (_rec(REC2, quote="卵は 2026 年 12 月 20 日から食べてよいと聞いた（架空）。"), True),   # 残る根拠の引用に日がある
    (_rec(REC2, heard="2026-12-19"), False),                                             # 日が合わない
    (_rec(REC2, certainty="Inference", heard="2026-12-20"), False),                      # 禁忌は、推測だけでは外さない
    (_rec(REC2, "Pending", heard="2026-12-20"), False),                                  # 未確定は、有効な根拠でない
])
def test_an_expire_proposal_stays_only_if_what_is_left_could_have_made_it(other, stays):
    world = _world(dependents=[_expire(evidence=[_rec(), other])], expires=_expires((EXP, "2026-12-20", "2026-12-21T00:00:00Z")))
    plan = ga.withdraw_plan(world)
    assert (("ChangeProposal", EXP) not in _ids(plan["items"])) is stays, plan
    assert (plan["validTo"] == []) is stays


def test_a_view_alone_keeps_the_expire_of_a_care_preference():
    subject = {"label": "CarePreference", "id": CPF, "status": "Active", "validTo": "2026-12-20", "node": {}}
    world = _world(dependents=[_expire(subject=subject, evidence=[_rec(), _rec(REC2, certainty="Inference", heard="2026-12-20")])],
                   expires={CPF: [{"id": EXP, "day": "2026-12-20", "at": "2026-12-21T00:00:00Z"}]})
    assert ("ChangeProposal", EXP) not in _ids(ga.withdraw_plan(world)["items"])


def test_when_the_fact_goes_with_the_record_its_expire_proposal_goes_without_a_new_last_day():
    subject = {"label": "NgAction", "id": NGA, "status": "Active", "validTo": "2026-12-20", "node": {}}
    world = _world(dependents=[_fact(), _expire(subject=subject, evidence=[_rec(), _rec(REC2, heard="2026-12-20")])],
                   expires={NGA: [{"id": EXP, "day": "2026-12-20", "at": "2026-12-21T00:00:00Z"}]})
    plan = ga.withdraw_plan(world)
    assert _ids(plan["items"]) == sorted([("Record", REC), ("NgAction", NGA), ("ChangeProposal", EXP)])
    assert plan["validTo"] == [] and plan["restored"] == [], "対象ごと外れるので、終わりの日は決め直さない"


# (イ) 終わりの日を、残った案から決め直す

FIRST, SECOND = (EXP, "2027-03-31", "2026-12-01T00:00:00Z"), (EXP2, "2027-06-30", "2026-12-10T00:00:00Z")


def _direct(target=EXP, day="2027-06-30", valid_to="2027-06-30", rows=(FIRST, SECOND), status="Active", **more):
    subject = dict({"label": "NgAction", "id": NGA2, "status": status, "validTo": valid_to, "node": {}}, **more)
    world = _world("ChangeProposal", expires=_expires(*rows))
    world["change"]["targetId"] = target
    world["target"] = {"label": "ChangeProposal", "id": target, "status": "Active", "mine": True, "node": {}, "kind": "Expire",
                       "day": day, "subject": subject}
    return world


def test_withdrawing_the_later_one_brings_back_the_earlier_day():
    plan = ga.withdraw_plan(_direct(EXP2))
    assert plan["errors"] == [] and _ids(plan["items"]) == [("ChangeProposal", EXP2)]
    assert plan["validTo"] == [{"label": "NgAction", "id": NGA2, "before": "2027-06-30", "after": "2027-03-31"}]


def test_withdrawing_the_earlier_one_leaves_the_day_and_names_the_one_that_stays():
    plan = ga.withdraw_plan(_direct(EXP, day="2027-03-31"))
    assert plan["errors"] == [] and _ids(plan["items"]) == [("ChangeProposal", EXP)]
    assert plan["validTo"] == [] and plan["unchanged"] == [{"label": "NgAction", "id": NGA2, "by": EXP2}]


@pytest.mark.parametrize("order", [(FIRST, SECOND), (SECOND, FIRST)])
def test_both_orders_end_with_no_last_day(order):
    rows, valid_to = [FIRST, SECOND], "2027-06-30"
    for gone in order:
        plan = ga.withdraw_plan(_direct(gone[0], day=gone[1], valid_to=valid_to, rows=rows))
        assert plan["errors"] == [], plan["errors"]
        rows = [r for r in rows if r is not gone]
        valid_to = plan["validTo"][0]["after"] if plan["validTo"] else valid_to
    assert rows == [] and valid_to is None


def test_the_one_approved_later_wins_not_the_later_day():
    rows = ((EXP, "2027-06-30", "2026-12-01T00:00:00Z"), (EXP2, "2027-03-31", "2026-12-10T00:00:00Z"))  # 後の承認で、日を前に直した
    plan = ga.withdraw_plan(_direct(EXP2, day="2027-03-31", valid_to="2027-03-31", rows=rows))
    assert plan["validTo"] == [{"label": "NgAction", "id": NGA2, "before": "2027-03-31", "after": "2027-06-30"}]


def test_nothing_is_planned_when_the_day_on_the_fact_is_not_what_the_proposals_say():
    plan = ga.withdraw_plan(_direct(EXP2, valid_to="2027-12-31"))
    assert plan["items"] == [] and any("管理者" in e and NGA2 in e for e in plan["errors"]), plan["errors"]


def test_the_expire_proposal_of_a_fact_that_is_no_longer_valid_cannot_be_withdrawn():
    plan = ga.withdraw_plan(_direct(EXP2, status="Inactive"))
    assert plan["items"] == [] and any("有効でない" in e for e in plan["errors"]), plan["errors"]


@pytest.mark.parametrize("before, after, today, restored", [
    ("2026-12-20", None, "2027-01-01", True), ("2026-12-20", "2027-03-31", "2027-01-01", True),
    ("2027-03-31", None, "2027-01-01", False), ("2026-12-20", "2026-11-30", "2027-01-01", False),
    ("2026-12-31", None, "2026-12-31", False), ("2026-12-31", None, "2027-01-01", True)])
def test_valid_again_means_expired_today_and_not_after(before, after, today, restored):
    rows = [(EXP2, before, "2026-12-10T00:00:00Z")] + ([(EXP, after, "2026-12-01T00:00:00Z")] if after else [])
    world = _direct(EXP2, day=before, valid_to=before, rows=rows)
    world["today"] = today
    assert bool(ga.withdraw_plan(world)["restored"]) is restored


@pytest.mark.parametrize("change, word", [
    ({"target": None}, "対象"), ({"target": {"label": "Record", "id": REC, "status": "Inactive", "mine": True, "node": {}}}, "有効でない"),
    ({"target": {"label": "Record", "id": REC, "status": "Active", "mine": False, "node": {}}}, "この本人の"),
    ({"target": {"label": "Record", "id": REC2, "status": "Active", "mine": True, "node": {}}}, "対象")])
def test_a_target_that_changed_is_not_planned(change, word):
    plan = ga.withdraw_plan(_world(**change))
    assert plan["items"] == [] and any(word in e for e in plan["errors"]), plan["errors"]


def test_the_mark_changes_with_what_would_be_written():
    a = ga.withdraw_plan(_world(dependents=[_fact()]))
    b = ga.withdraw_plan(_world(dependents=[_fact(), _fact("NgAction", NGA2)]))
    assert ga.withdraw_mark(a) == ga.withdraw_mark(ga.withdraw_plan(_world(dependents=[_fact()]))) != ga.withdraw_mark(b)


# ---- 承認で、同じまとまりで書く ----

def _decide(world, reason=WHY, expect="same", monkeypatch=None, action="approve"):
    monkeypatch.setattr(ga, "withdraw_world", lambda tx, change_id, row=None: world)
    tx = _Tx()
    tx.run_plain = tx.run

    def run(query, **p):
        if "p.payload AS payload" in query:
            c, t = world["change"], world.get("target") or {}
            return [{"kind": c["kind"], "targetLabel": c["targetLabel"], "targetId": c["targetId"], "payload": c["payload"],
                     "label": t.get("label"), "id": t.get("id"), "status": t.get("status"), "mine": t.get("mine"),
                     "validTo": None, "validFrom": None, "node": {}, "registered": 0}]
        return tx.run_plain(query, **p)
    tx.run = run
    target = {"label": "ChangeProposal", "id": CHP}
    if action == "reject":
        return ga.reject(_Driver(tx), STAFF, target, "req-1", reason="取り消さない（架空）"), tx
    kw = {}
    if expect is not None:
        kw["expect"] = {"withdraw": ga.withdraw_mark(ga.withdraw_plan(world)) if expect == "same" else expect}
    if reason == "no-reason-call":  # 理由を受けない、ふつうの承認で呼ぶ
        return ga.approve(_Driver(tx), STAFF, target, "req-1", now=NOW, **kw), tx
    return ga.approve_withdraw(_Driver(tx), STAFF, target, "req-1", reason, now=NOW, **kw), tx


def _audits(tx):
    return [p["props"] for q, p in tx.queries if "CREATE (a:AuditLog)" in q]


def test_approving_writes_everything_with_the_reason_in_one_place(monkeypatch):
    world = _world(dependents=[_fact(), _expire()], expires=_expires((EXP, "2026-12-20", "2026-12-21T00:00:00Z")),
                   relations=[{"personId": PER, "kind": "KeyPerson", "status": "Active", "rank": 1, "evidence": [{"id": REC, "status": "Active"}]}],
                   reviews=[{"id": REV, "domain": "NgAction", "status": "Active", "reviewedAt": "2026-12-01T00:00:00Z",
                             "confirms": [{"id": REC, "status": "Active"}]}])
    out, tx = _decide(world, monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]
    audits = _audits(tx)
    (approve,) = [a for a in audits if a["action"] == "Approve"]
    assert approve["targetLabel"] == "ChangeProposal" and approve["targetId"] == CHP and approve["reason"] == WHY
    inactivated = [a for a in audits if a["action"] == "Inactivate"]
    assert sorted((a["targetLabel"], a["targetId"]) for a in inactivated) == sorted(
        [("Record", REC), ("NgAction", NGA), ("ChangeProposal", EXP), ("Review", REV), ("RELATED_TO", PER)])
    assert all("reason" not in a for a in inactivated), "理由は、取り消しの案の Approve の記録一件にだけ"
    assert {a["requestId"] for a in audits} == {"req-1"} and len(audits) == 6
    status = [(q, p) for q, p in tx.sets if "status = 'Inactive'" in q]
    assert len(status) == 5 and all("status = 'Active'" in q or "status: 'Active'" in q for q, _ in status), "有効なものだけを変える"
    assert not any("Person" in q and "RELATED_TO" not in q for q, _ in status), "人の状態は変えない"
    (day,) = [(q, p) for q, p in tx.sets if "validTo" in q]
    assert "(t:NgAction {ngActionId: $id})" in day[0] and day[1]["id"] == NGA2 and day[1]["day"] is None
    found = out["withdrawn"]
    assert _ids(found["items"]) == sorted([("Record", REC), ("NgAction", NGA), ("ChangeProposal", EXP), ("Review", REV)])
    assert found["relations"] == [{"personId": PER, "kind": "KeyPerson"}] and found["restored"] == [{"label": "NgAction", "id": NGA2}]


@pytest.mark.parametrize("reason, word", [(None, "理由"), ("", "理由"), ("  ", "理由"), ("短い", "4 字"), ("あ" * 201, "200 字"), ("一行目\n二行目", "一行")])
def test_approving_a_withdraw_needs_a_reason(monkeypatch, reason, word):
    out, tx = _decide(_world("NgAction"), reason=reason, monkeypatch=monkeypatch)
    assert not out["ok"] and any(word in e for e in out["errors"]), out["errors"]
    assert tx.sets == [] and _audits(tx) == []


def test_nothing_is_written_when_what_goes_with_it_changed_after_the_window(monkeypatch):
    out, tx = _decide(_world(dependents=[_fact()]), expect="before", monkeypatch=monkeypatch)
    assert not out["ok"] and any("変わった" in e for e in out["errors"]), out["errors"]
    assert tx.sets == [] and _audits(tx) == []


def test_nothing_is_written_when_the_plan_has_a_problem(monkeypatch):
    out, tx = _decide(_direct(EXP2, status="Inactive"), monkeypatch=monkeypatch)
    assert not out["ok"] and tx.sets == [] and _audits(tx) == []


def test_the_terminal_may_approve_without_the_mark_of_a_window(monkeypatch):
    out, tx = _decide(_world("NgAction"), expect=None, monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]


def test_rejecting_a_withdraw_changes_the_proposal_alone(monkeypatch):
    out, tx = _decide(_world(dependents=[_fact()]), action="reject", monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]
    assert len(tx.sets) == 1 and [a["action"] for a in _audits(tx)] == ["Reject"] and "withdrawn" not in out


def test_a_reason_is_not_taken_for_other_approvals():
    import inspect
    assert "reason" not in inspect.signature(ga.approve).parameters, "ふつうの承認は、理由を受けない"
    tx = _Tx()
    out = ga.approve_withdraw(_Driver(tx), STAFF, {"label": "NgAction", "id": NGA}, "req-1", WHY, now=NOW)
    assert not out["ok"] and any("取り消し" in e for e in out["errors"]) and tx.sets == []


def test_a_withdraw_cannot_be_approved_by_the_ordinary_approval(monkeypatch):
    out, tx = _decide(_world("NgAction"), reason="no-reason-call", monkeypatch=monkeypatch)
    assert not out["ok"] and any("理由" in e for e in out["errors"]) and tx.sets == [] and _audits(tx) == []


def test_what_the_gate_says_holds_no_words_of_the_facts(monkeypatch):
    world = _world(dependents=[_fact(action="卵を食べさせる（架空）")])
    out, _ = _decide(world, expect="before", monkeypatch=monkeypatch)
    text = "".join(out["errors"]) + repr(out.get("withdrawn"))
    assert "卵" not in text and WHY not in text
