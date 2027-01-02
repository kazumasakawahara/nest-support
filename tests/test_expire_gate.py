"""失効（正典 v0.16。2027-01-01 河原さん。台帳 G-167。計画 `docs/proposals/2027-01-01-expire-plan.md`）：正典・ゲート・承認・廃棄。DB を使わない。

- 正典 v0.16：変更の案（ChangeProposal。ID の頭 CHP）、関係 TARGETS、ABOUT・EVIDENCED_BY の出どころに ChangeProposal、
  列挙 changeKind の値は Expire だけ（取り消しは v0.17、交代は v0.18）
- 変更の案は未確定（Pending）で入り、対象の禁忌・推奨ケアはまだ変えない。承認のとき、対象の validTo を同じまとまりで書く。
  承認の記録（AuditLog）は、変更の案の Approve 一件だけ
- ゲートが止める：対象がその本人の有効な禁忌・推奨ケアでない／同じ対象に未確定の案がある（先にある案の ID を返す）／今の終わりの日と同じ日／
  有効の始まりより前／根拠の記録が有効でない・ほかの本人のもの／根拠が見立て（Inference）だけの禁忌（推奨ケアは注意で通す）／
  終わりの日が、根拠の引用に「日」まで書かれた日付とも、根拠の記録の聞いた日・出来事の日とも合わない
- 書く直前に、対象が今も有効で、終わりの日が窓を出した時と同じであることを確かめ、違えば書かない。差し戻しでは対象は変わらない
- 廃棄で、変更の案も一緒に消える
"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

from nest import canon, ids, schema_apply, semantics
from nest.gate import approve as ga
from nest.gate import purge
from nest.gate import validate as gv
from nest.gate import write as gw

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = (ROOT / "docs" / "SCHEMA.md").read_text(encoding="utf-8")
SEMANTICS = (ROOT / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
C = canon.load(ROOT / "docs" / "SCHEMA.md")
NOW = dt.datetime(2027, 1, 15, 3, 0, tzinfo=dt.timezone.utc)
STAFF = "STF-" + "0" * 26
CLIENT = "CLI-" + "1" * 26
NGA = "NGA-" + "2" * 26
CPF = "CPF-" + "3" * 26
REC = "REC-" + "4" * 26
CHP = "CHP-" + "5" * 26
OLDER = "CHP-" + "6" * 26
DAY = "2027-01-10"
QUOTE = "母から、卵はもう食べられるようになったと聞いた（架空）。"


# ---- 正典 ----

def test_the_schema_is_v016_and_the_drift_is_zero():
    assert SCHEMA.splitlines()[0] == "# nest-support スキーマ正典 — v0.18"  # 2027-01-02：交代で v0.18（台帳 G-176）。2027-01-01：取り消しで v0.17（台帳 G-170）。v0.16 の履歴は下で確かめる
    assert C["version"] == "0.5", "機械が読む JSON の形の版は変えない"
    (history,) = [l for l in SCHEMA.splitlines() if l.startswith("- v0.16（2027-01-01）")]
    for word in ("G-167", "ChangeProposal", "TARGETS", "changeKind", "Expire", "v0.17", "v0.18"):
        assert word in history, word
    assert len([l for l in SCHEMA.splitlines() if l.startswith("- v0.15（2026-12-31）")]) == 1, "前の版の履歴は残す"
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_drift.py")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and "ずれ 0 件" in out.stdout, out.stdout[-300:]


def test_the_change_proposal_has_its_shape_and_only_expire():
    spec = C["personal"]["nodes"]["ChangeProposal"]
    assert spec == {"required": ["changeProposalId", "kind", "targetLabel", "targetId", "payload"], "optional": [],
                    "unique": ["changeProposalId"]}
    assert C["enums"]["changeKind"] == ["Expire", "Withdraw", "Handover"], "取り消しは v0.17（台帳 G-170）、交代は v0.18 で足した（台帳 G-176。当てる処理ができるまで、ゲートが止める）"
    assert C["enumBindings"]["ChangeProposal.kind"] == "changeKind"
    assert C["idPrefixes"]["ChangeProposal"] == "CHP" and ids.LABEL_PREFIX["ChangeProposal"] == "CHP"
    assert C["personal"]["immutableByLabel"]["ChangeProposal"] == ["kind", "targetLabel", "targetId", "payload"]
    rels = C["personal"]["relationships"]
    assert rels["TARGETS"] == {"from": ["ChangeProposal"], "to": ["NgAction", "CarePreference", "Record", "ChangeProposal", "Person"],
                               "required": [], "optional": []}  # v0.17：終点の Record・ChangeProposal は、取り消しの案だけ
    assert "ChangeProposal" in rels["ABOUT"]["from"] and "ChangeProposal" in rels["EVIDENCED_BY"]["from"]
    assert "Expire" not in C["enums"]["auditAction"], "記録の種類に Expire は足さない（2026-12-30 の決定）"
    assert "CREATE CONSTRAINT ChangeProposal_changeProposalId_unique IF NOT EXISTS FOR (n:ChangeProposal) " \
           "REQUIRE n.changeProposalId IS UNIQUE" in schema_apply.statements(C)
    assert "ChangeProposal" in ga.DECIDABLE, "承認・差し戻しの対象になる"


def test_the_words_shown_to_people_are_in_semantics():
    fields, enums = semantics.field_names(), semantics.enum_names()
    assert set(fields["ChangeProposal"]) == {"kind", "targetLabel", "targetId", "payload"}
    assert enums["changeKind"] == {"Expire": "失効", "Withdraw": "取り消し", "Handover": "交代"}  # v0.17（台帳 G-170）、v0.18（台帳 G-176）
    (start,) = [i for i, l in enumerate(SEMANTICS.splitlines()) if l.startswith("### SEM-EXP-01")]
    body = "\n".join(SEMANTICS.splitlines()[start:start + 40])
    for word in ("当日まで有効", "翌日から失効", "Asia/Tokyo", "until", "endDate", "今日以前なら終了", "交代の計画", "Inactive", "G-167"):
        assert word in body, word


@pytest.mark.parametrize("today, valid_to, expired", [
    ("2027-01-10", None, False), ("2027-01-10", "2027-01-11", False), ("2027-01-10", "2027-01-10", False),
    ("2027-01-11", "2027-01-10", True)])
def test_the_day_itself_is_still_valid_and_the_next_day_is_expired(today, valid_to, expired):
    assert semantics.expired(valid_to, today) is expired
    assert semantics.expired(valid_to and dt.date.fromisoformat(valid_to), dt.date.fromisoformat(today)) is expired


@pytest.mark.parametrize("utc, day, expired", [
    (dt.datetime(2027, 1, 10, 15, 30, tzinfo=dt.timezone.utc), "2027-01-11", True),    # 日本時間 01-11 0:30
    (dt.datetime(2027, 1, 10, 14, 30, tzinfo=dt.timezone.utc), "2027-01-10", False)])  # 日本時間 01-10 23:30
def test_today_is_the_japanese_date(utc, day, expired):
    assert semantics.today(utc).isoformat() == day
    assert semantics.expired("2027-01-10", semantics.today(utc)) is expired


# ---- 依頼の形 ----

def _payload(day=DAY):
    return json.dumps({"validTo": day})


def _change(label="NgAction", target=NGA, origin="AiExtracted", **props):
    return {"ref": "change-1", "label": "ChangeProposal", "origin": origin,
            "properties": dict({"kind": "Expire", "targetLabel": label, "targetId": target, "payload": _payload()}, **props)}


def _record(certainty="Hearsay", **over):
    props = dict({"kind": "Interview", "text": QUOTE, "quote": QUOTE, "certainty": certainty, "informantKind": "Family",
                  "heardOn": DAY}, **over)
    return {"ref": "fact-1", "label": "Record", "origin": "AiExtracted", "properties": {k: v for k, v in props.items() if v is not None}}


def _rels(label="NgAction", target=NGA, evidence=({"label": "Record", "id": REC},)):
    return [{"type": "ABOUT", "from": "change-1", "to": {"label": "Client", "id": CLIENT}},
            {"type": "TARGETS", "from": "change-1", "to": {"label": label, "id": target}}] + \
           [{"type": "EVIDENCED_BY", "from": "change-1", "to": e} for e in evidence]


def _req(nodes=None, rels=None):
    return {"requestId": "req-1", "actorStaffId": STAFF, "nodes": [_change()] if nodes is None else nodes,
            "relationships": _rels() if rels is None else rels}


def _new(certainty="Hearsay", label="NgAction", target=NGA, **over):
    """(ア)：新しい自分の記録を根拠にする依頼"""
    return _req([_record(certainty, **over), _change(label, target)],
                _rels(label, target, ("fact-1",)) + [{"type": "ABOUT", "from": "fact-1", "to": {"label": "Client", "id": CLIENT}},
                                                      {"type": "AUTHORED_BY", "from": "fact-1", "to": {"label": "Staff", "id": STAFF}}])


def test_a_change_request_of_the_right_shape_passes_and_is_pending():
    rep = gv.validate(_req())
    assert rep["ok"], rep["errors"]
    (node,) = rep["nodes"]
    assert node["status"] == "Pending" and node["properties"]["payload"] == '{"validTo":"2027-01-10"}', "書き方をそろえて持つ"
    assert gv.payload_of(node["properties"]["payload"]) == {"validTo": DAY}


@pytest.mark.parametrize("nodes, rels, word", [
    ([_change(origin="Human")], None, "未確定"),                                   # 人が直接作ると、承認を通らずに有効になる
    ([_change(kind="Withdraw")], None, "payload"),                                  # v0.17：取り消しの案に、終わりの日と根拠は書けない
    ([_change(kind="Handover")], None, "交代の案の targetLabel は Person"),   # 交代の案は、人を指す（台帳 G-183）
    ([_change(label="Record", target=REC)], _rels("Record", REC), "禁忌"),
    ([_change(target="NGA-bad")], None, "targetId"),
    ([_change(label="CarePreference")], None, "targetId"),                          # ラベルと ID の頭が合わない
    ([_change(payload="卵は大丈夫")], None, "payload"),
    ([_change(payload=json.dumps({"validTo": DAY, "status": "Inactive"}))], None, "payload"),
    ([_change(payload=json.dumps({"validTo": "2027-02-30"}))], None, "payload"),
    ([_change(payload=json.dumps({"validTo": None}))], None, "payload"),
    ([_change(payload=json.dumps({}))], None, "payload"),
    ([_change(note="余計")], None, "note"),
    (None, _rels(evidence=()), "根拠"),
    (None, _rels()[1:], "ABOUT"),
    (None, [r for r in _rels() if r["type"] != "TARGETS"], "TARGETS"),
    (None, _rels("CarePreference", CPF), "TARGETS"),                                # 項目と線で対象が違う
    (None, _rels() + [{"type": "TARGETS", "from": "change-1", "to": {"label": "NgAction", "id": "NGA-" + "9" * 26}}], "TARGETS"),
])
def test_a_change_request_of_the_wrong_shape_is_stopped_before_the_db(nodes, rels, word):
    rep = gv.validate(_req(nodes, rels))
    assert not rep["ok"] and any(word in e for e in rep["errors"]), rep["errors"]


# ---- ゲートが未確定で書く（偽の DB） ----

class _Tx:
    """職員は有効。target は対象の今の様子、pending は同じ対象の未確定の案、records は既にある根拠の記録。"""
    def __init__(self, target=None, pending=(), records=None, staff_role="Staff"):
        self.target = {"status": "Active", "validTo": None, "validFrom": None, "mine": True} if target is None else target
        self.pending, self.role, self.queries = list(pending), staff_role, []
        self.records = {REC: {"status": "Active", "certainty": "Hearsay", "quote": QUOTE, "heardOn": DAY, "aboutDate": None,
                              "mine": True}} if records is None else records
        self.set_valid_to, self.set_status = [], []

    def run(self, query, **p):
        self.queries.append((query, p))
        if "MATCH (s:Staff {staffId: $id})" in query:
            return [{"status": "Active", "role": self.role}]
        if "SET t.validTo" in query:
            self.set_valid_to.append(p)
            return [{"n": 1}]
        if "SET t.status" in query:
            self.set_status.append(query)
            return [{"n": 1}]
        if "AS validFrom" in query and "ChangeProposal" not in query:      # 対象の今の様子（ゲートの書き込み）
            return [self.target] if self.target else []
        if "ChangeProposal {status: 'Pending'}" in query:                   # 同じ対象の未確定の案
            return [{"id": i} for i in self.pending]
        if "AS heardOn" in query and "r.status AS status" in query:         # 既にある根拠の記録
            row = self.records.get(p["id"])
            return [row] if row else []
        if "RETURN count(n) AS n" in query:
            return [{"n": 1}]
        if "sourceHash IN $hashes" in query:
            return []
        if "RETURN count(r) AS n" in query:
            return [{"n": 1}]
        if "RETURN t.status AS status, t.origin AS origin" in query:
            return [{"status": "Pending", "origin": "AiExtracted"}]
        if "-[:EVIDENCED_BY]->(e:Record) RETURN" in query:
            return [{"id": REC, "status": "Active"}]
        if "p.payload AS payload" in query:                                 # 承認のとき：変更の案と対象
            return [self.change] if getattr(self, "change", None) else []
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


def _submit(req, **world):
    tx = _Tx(**world)
    return gw.submit(req, _Driver(tx), now=NOW), tx


def _created(tx, what):
    return [(q, p) for q, p in tx.queries if q.startswith("CREATE (n:%s)" % what) or ("-[r:%s]->" % what) in q]


def test_the_gate_writes_the_proposal_as_pending_and_leaves_the_target_alone():
    out, tx = _submit(_req())
    assert out["ok"], out["errors"]
    ((_, p),) = _created(tx, "ChangeProposal")
    props = p["props"]
    assert props["status"] == "Pending" and props["origin"] == "AiExtracted" and props["kind"] == "Expire"
    assert props["targetLabel"] == "NgAction" and props["targetId"] == NGA and props["payload"] == '{"validTo":"2027-01-10"}'
    assert ids.is_valid_id(props["changeProposalId"], "CHP") and out["ids"]["change-1"] == props["changeProposalId"]
    assert len(_created(tx, "ABOUT")) == 1 and len(_created(tx, "TARGETS")) == 1 and len(_created(tx, "EVIDENCED_BY")) == 1
    assert tx.set_valid_to == [] and tx.set_status == [], "対象の禁忌は、承認まで変えない"


def test_a_new_record_can_be_the_evidence_in_the_same_request():
    out, tx = _submit(_new())
    assert out["ok"], out["errors"]
    assert len(_created(tx, "Record")) == 1 and len(_created(tx, "ChangeProposal")) == 1 and tx.set_valid_to == []


@pytest.mark.parametrize("target, word", [
    (False, "この本人の"), ({"status": "Active", "validTo": None, "validFrom": None, "mine": False}, "この本人の"),
    ({"status": "Pending", "validTo": None, "validFrom": None, "mine": True}, "有効"),
    ({"status": "Inactive", "validTo": None, "validFrom": None, "mine": True}, "有効"),
    ({"status": "Active", "validTo": DAY, "validFrom": None, "mine": True}, "同じ日"),
    ({"status": "Active", "validTo": None, "validFrom": "2027-01-11", "mine": True}, "始まり"),
])
def test_the_gate_stops_a_target_that_cannot_be_expired(target, word):
    out, tx = _submit(_req(), target=target)
    assert not out["ok"] and any(word in e for e in out["errors"]), out["errors"]
    assert _created(tx, "ChangeProposal") == [] and tx.set_valid_to == []


def test_the_start_day_itself_and_a_changed_day_pass():
    assert _submit(_req(), target={"status": "Active", "validTo": None, "validFrom": DAY, "mine": True})[0]["ok"]
    assert _submit(_req(), target={"status": "Active", "validTo": "2027-03-31", "validFrom": None, "mine": True})[0]["ok"], \
        "一度書いた終わりの日を変えるのも、新しい変更の案で行う"


def test_a_second_pending_proposal_for_the_same_target_is_stopped_and_names_the_first():
    out, tx = _submit(_req(), pending=[OLDER])
    assert not out["ok"] and any(OLDER in e and "未確定" in e for e in out["errors"]), out["errors"]
    assert _created(tx, "ChangeProposal") == []


@pytest.mark.parametrize("record, word", [
    (None, "有効な記録"), ({"status": "Pending"}, "有効な記録"), ({"status": "Inactive"}, "有効な記録"), ({"mine": False}, "有効な記録")])
def test_the_evidence_must_be_an_active_record_of_the_same_person(record, word):
    base = {"status": "Active", "certainty": "Hearsay", "quote": QUOTE, "heardOn": DAY, "aboutDate": None, "mine": True}
    out, tx = _submit(_req(), records={} if record is None else {REC: dict(base, **record)})
    assert not out["ok"] and any(word in e and REC in e for e in out["errors"]), out["errors"]
    assert _created(tx, "ChangeProposal") == []


def _existing(**over):
    return {REC: dict({"status": "Active", "certainty": "Hearsay", "quote": QUOTE, "heardOn": DAY, "aboutDate": None, "mine": True}, **over)}


def test_a_view_alone_cannot_expire_an_ng_action_in_either_form():
    """根拠が見立て（Inference）だけ：禁忌は止める。(ア) 新しい記録でも、(イ) 既にある記録でも、ゲートで止まる"""
    for out, tx in (_submit(_req(), records=_existing(certainty="Inference")), _submit(_new("Inference"))):
        assert not out["ok"] and any("見立て" in e and "禁忌" in e for e in out["errors"]), out["errors"]
        assert _created(tx, "ChangeProposal") == [] and _created(tx, "Record") == []


def test_a_view_alone_expires_a_care_preference_with_a_warning_in_either_form():
    care = [_change("CarePreference", CPF)], _rels("CarePreference", CPF)
    for out, tx in (_submit(_req(*care), records=_existing(certainty="Inference")), _submit(_new("Inference", "CarePreference", CPF))):
        assert out["ok"], out["errors"]
        assert any("見立て" in w and "推奨ケア" in w for w in out["warnings"]), out["warnings"]


def test_one_record_that_is_not_a_view_is_enough():
    other = "REC-" + "7" * 26
    records = dict(_existing(certainty="Inference"), **{other: _existing()[REC]})
    out, _ = _submit(_req(rels=_rels(evidence=({"label": "Record", "id": REC}, {"label": "Record", "id": other}))), records=records)
    assert out["ok"] and not any("見立て" in w for w in out["warnings"]), (out["errors"], out["warnings"])


@pytest.mark.parametrize("record", [
    {"heardOn": DAY}, {"heardOn": None, "aboutDate": DAY},
    {"heardOn": None, "quote": "2027 年 1 月 10 日の面談で、卵はもう食べられると聞いた（架空）。"},
    {"heardOn": None, "quote": "令和 9 年 1 月 10 日に、卵はもう食べられると聞いた（架空）。"},
    {"heardOn": "2026-12-01", "quote": "卵を避けるのは 2027 年 1 月 10 日まででよいと聞いた（架空）。"}])
def test_the_last_day_comes_from_the_quote_or_the_dates_of_the_record(record):
    assert _submit(_req(), records=_existing(**record))[0]["ok"]
    assert _submit(_new(**dict({"aboutDate": None}, **record)))[0]["ok"]


def test_the_end_of_a_month_in_the_quote_is_the_last_day_of_the_month():
    node = _change(payload=_payload("2027-01-31"))
    assert _submit(_req([node]), records=_existing(heardOn=None, quote="卵を避けるのは 2027 年 1 月末まででよい（架空）。"))[0]["ok"]


@pytest.mark.parametrize("record", [
    {"heardOn": None}, {"heardOn": "2027-01-09"}, {"heardOn": None, "aboutDate": "2027-01-11"},
    {"heardOn": None, "quote": "1 月 10 日に、卵はもう食べられると聞いた（架空）。"},          # 年が無い
    {"heardOn": None, "quote": "2027 年 1 月ごろから、卵はもう食べられる（架空）。"}])
def test_a_last_day_that_comes_from_nowhere_is_stopped_with_the_way_to_go_on(record):
    for out, tx in (_submit(_req(), records=_existing(**record)), _submit(_new(**dict({"aboutDate": None}, **record)))):
        assert not out["ok"], record
        (why,) = [e for e in out["errors"] if "終わりの日" in e]
        for word in ("引用", "聞いた日", "出来事の日", "補足メモ", "出し直す"):
            assert word in why, (word, why)
        assert _created(tx, "ChangeProposal") == []


def test_what_the_gate_says_holds_no_words_of_the_record():
    out, _ = _submit(_req(), records=_existing(certainty="Inference", heardOn=None), pending=[OLDER])
    assert not out["ok"] and "卵" not in "".join(out["errors"]) and "母" not in "".join(out["errors"])


# ---- 承認で、対象の終わりの日を同じまとまりで書く ----

def _decide(action="approve", change=None, expect="absent", **world):
    tx = _Tx(**world)
    tx.change = dict({"kind": "Expire", "targetLabel": "NgAction", "targetId": NGA, "payload": _payload(), "label": "NgAction",
                      "id": NGA, "status": "Active", "validTo": None, "validFrom": None, "mine": True}, **(change or {}))
    target = {"label": "ChangeProposal", "id": CHP}
    if action == "reject":
        return ga.reject(_Driver(tx), STAFF, target, "req-1", reason="日付の読み違い（架空）"), tx
    kw = {} if expect == "absent" else {"expect": {"validTo": expect}}
    return ga.approve(_Driver(tx), STAFF, target, "req-1", now=NOW, **kw), tx


def _audits(tx):
    return [p["props"] for q, p in tx.queries if "CREATE (a:AuditLog)" in q]


def test_approving_writes_the_last_day_on_the_target_with_one_audit_log():
    out, tx = _decide()
    assert out["ok"], out["errors"]
    assert tx.set_valid_to == [{"id": NGA, "day": DAY}] and len(tx.set_status) == 1
    (set_query,) = [q for q, _ in tx.queries if "SET t.validTo" in q]
    assert "(t:NgAction {ngActionId: $id})" in set_query and "t.status = 'Active'" in set_query and "date($day)" in set_query
    (audit,) = _audits(tx)
    assert audit["action"] == "Approve" and audit["targetLabel"] == "ChangeProposal" and audit["targetId"] == CHP, \
        "承認の記録は、変更の案の Approve 一件だけ（変更案 1-3 の決定）"
    assert out["changes"] == [{"label": "NgAction", "id": NGA, "validTo": DAY, "before": None}]
    assert "SET t.status = 'Inactive'" not in "".join(tx.set_status), "失効しても、対象の状態は有効のまま"


def test_approving_a_care_preference_and_changing_a_day_already_written():
    out, tx = _decide(change={"targetLabel": "CarePreference", "targetId": CPF, "label": "CarePreference", "id": CPF,
                              "validTo": "2027-03-31"}, expect="2027-03-31")
    assert out["ok"], out["errors"]
    assert tx.set_valid_to == [{"id": CPF, "day": DAY}] and out["changes"][0]["before"] == "2027-03-31"


@pytest.mark.parametrize("change, expect, word", [
    ({"status": "Inactive"}, "absent", "有効"), ({"status": "Pending"}, "absent", "有効"), ({"mine": False}, "absent", "この本人の"),
    ({"label": None, "id": None, "status": None}, "absent", "対象"), ({"validTo": DAY}, "absent", "同じ日"),
    ({"validFrom": "2027-02-01"}, "absent", "始まり"), ({"validTo": "2027-03-31"}, None, "変わった"),
    ({"validTo": None}, "2027-03-31", "変わった"), ({"payload": "{}"}, "absent", "payload"), ({"kind": "Withdraw"}, "absent", "理由"),  # v0.17：取り消しの案は、理由なしでは承認できない
    ({"label": "CarePreference"}, "absent", "対象")])
def test_nothing_is_written_when_the_target_changed_before_the_write(change, expect, word):
    out, tx = _decide(change=change, expect=expect)
    assert not out["ok"] and any(word in e for e in out["errors"]), out["errors"]
    assert tx.set_valid_to == [] and tx.set_status == [] and _audits(tx) == [], "変更の案も対象も、何も変えない"


def test_rejecting_changes_the_proposal_alone():
    out, tx = _decide("reject")
    assert out["ok"], out["errors"]
    assert tx.set_valid_to == [] and len(tx.set_status) == 1 and "Inactive" in tx.set_status[0]
    (audit,) = _audits(tx)
    assert audit["action"] == "Reject" and audit["targetLabel"] == "ChangeProposal" and "changes" not in out


def test_other_labels_are_approved_as_before():
    tx = _Tx()
    out = ga.approve(_Driver(tx), STAFF, {"label": "NgAction", "id": NGA}, "req-1", now=NOW)
    assert out["ok"] and tx.set_valid_to == [] and "changes" not in out


# ---- 廃棄 ----

def test_the_purge_takes_the_change_proposals_with_the_person():
    assert purge.PARENTS["ChangeProposal"] == {("ABOUT", True)}
    client, change, nga = ("Client", 1), ("ChangeProposal", 2), ("NgAction", 3)
    plan = purge.plan(client, [{"child": change, "type": "ABOUT", "out": True, "parent": client},
                               {"child": nga, "type": "MUST_AVOID", "out": False, "parent": client}])
    assert change in plan["delete"] and nga in plan["delete"]
