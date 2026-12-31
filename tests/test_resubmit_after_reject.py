"""差し戻した記録と同じ内容を入れ直す（2026-12-31 河原さん。台帳 G-145）。DB を使わない。

- ゲートの二重登録（sourceHash）が比べる相手は、未確定と有効の記録だけ。差し戻した記録と同じ内容は、止めずに注意を出す
- 注意には、差し戻した日と理由（AuditLog の reason）を出す。理由が無ければ「理由の記入なし」
- 「差し戻した」と書くのは、AuditLog の Reject がある記録だけ。ほかの無効の記録（失効など）は「差し戻した」と書かない
- 比べる相手を絞るのは、ゲートの一か所だけ。ほかの経路（自分の記録・書面・field-ui・端末の道具）は、どれもゲートを通る
- 記録を差し戻したときの出力に、その記録を根拠にしている未確定の事実の件数と ID を出す。自動では差し戻さない
DB を使う試験は tests/test_resubmit_after_reject_live.py。
"""
import asyncio
import datetime as dt
import importlib.util
import re
from pathlib import Path

import pytest
from mcp import Client

from nest import connections, egress, mcp_gate, org_candidates
from nest.gate import approve as ap
from nest.gate import proposal, provider_choice
from nest.gate import validate as gv
from nest.gate import write as gw
from tests.test_document_twice import OWN, OWN_ORIGINAL, Personal
from tests.test_provider_choice import C1, C2, CODE, NAME, ORG1, STAFF, _b3, _proposal

REPO = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 12, 31, 9, 0, tzinfo=dt.timezone.utc)
CLIENT = "CLI-" + "1" * 26
OLD = "REC-" + "9" * 26
PAS = "PAS-" + "3" * 26
WARN = "差し戻した記録 %s（差し戻した日 2026-12-30、理由：提供元が違う）と同じ内容" % OLD


def _req():
    props = {"kind": "Interview", "text": "架空の記録", "quote": "架空の記録", "certainty": "Hearsay", "informantKind": "Family"}
    return {"requestId": "req-1", "actorStaffId": STAFF,
            "nodes": [{"ref": "r", "label": "Record", "origin": "AiExtracted", "properties": props}],
            "relationships": [{"type": "ABOUT", "from": "r", "to": {"label": "Client", "id": CLIENT}, "properties": {}},
                              {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": STAFF}, "properties": {}}]}


def _plan():
    req = _req()
    rep = gv.validate(req)
    assert rep["ok"], rep["errors"]
    n = {"i": 0}

    def new_id(prefix):
        n["i"] += 1
        return "%s-%s" % (prefix, ("%026d" % n["i"]).replace("0", "A"))
    return gw.build_plan(rep, req, NOW, new_id, lambda: "C-ABCDEF")


class Tx:
    """ゲートの書き込みの偽の相手。same は、同じ sourceHash で既にある記録（status・at・reason。h は後で埋める）"""

    def __init__(self, same=()):
        self.same, self.queries, self.created = list(same), [], 0

    def run(self, query, **params):
        self.queries.append(query)
        if "sourceHash IN" in query:
            return [dict(row, h=params["hashes"][0], id=row.get("id", OLD)) for row in self.same]
        if query.startswith("MATCH (s:Staff"):
            return [{"status": "Active", "role": "Administrator"}]
        if query.startswith("CREATE (n:"):
            self.created += 1
        return [{"n": 1}]


AT = dt.datetime(2026, 12, 30, 3, 0, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize("status", ["Pending", "Active"])
def test_the_same_content_as_a_pending_or_active_record_still_stops(status):
    tx = Tx([{"status": status, "at": None, "reason": None}])
    with pytest.raises(gw.Rejected) as e:
        gw._apply(tx, _plan())
    assert any("二重登録" in x and OLD in x for x in e.value.errors) and tx.created == 0


def test_the_same_content_as_a_rejected_record_goes_in_with_the_day_and_the_reason():
    tx = Tx([{"status": "Inactive", "at": AT, "reason": "提供元が違う"}])
    out = gw._apply(tx, _plan())
    assert tx.created == 1, "書く"
    (w,) = out["warnings"]
    assert w.startswith(WARN), w
    assert "未確定で入れた" in w


def test_a_reject_without_a_reason_says_so():
    tx = Tx([{"status": "Inactive", "at": AT, "reason": None}])
    (w,) = gw._apply(tx, _plan())["warnings"]
    assert "差し戻した日 2026-12-30" in w and "理由の記入なし" in w


def test_an_inactive_record_without_a_reject_is_not_called_rejected():
    """失効した記録も Inactive になりうる。AuditLog の Reject があるものだけを「差し戻した」と書く"""
    tx = Tx([{"status": "Inactive", "at": None, "reason": None}])
    out = gw._apply(tx, _plan())
    (w,) = out["warnings"]
    assert tx.created == 1 and "差し戻" not in w and "無効の記録 %s" % OLD in w


def test_the_query_reads_the_reject_from_the_audit_log():
    tx = Tx()
    gw._apply(tx, _plan())
    (q,) = [q for q in tx.queries if "sourceHash IN" in q]
    assert "AuditLog {action: 'Reject'}" in q and "AUDIT_FOR" in q


class Session:
    def __init__(self, tx):
        self.tx = tx

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_write(self, fn, *args):
        return fn(self.tx, *args)


class Driver:
    def __init__(self, tx):
        self.tx = tx

    def session(self, **kw):
        return Session(self.tx)


def test_submit_returns_the_warnings():
    out = gw.submit(_req(), Driver(Tx([{"status": "Inactive", "at": AT, "reason": "提供元が違う"}])), now=NOW)
    assert out["ok"] and out["warnings"][0].startswith(WARN)
    assert gw.submit(_req(), Driver(Tx()), now=NOW)["warnings"] == []


# ---- 絞るのは一か所。ほかの経路は、どれもゲートを通る ----

def _sources():
    files = [p for d in ("nest", "field-ui", "sos", "scripts") for p in sorted((REPO / d).rglob("*.py"))]
    return {str(p.relative_to(REPO)): p.read_text(encoding="utf-8") for p in files}


def test_the_only_place_that_compares_source_hashes_is_the_gate():
    assert [name for name, text in _sources().items() if "sourceHash IN" in text or "r.sourceHash" in text] == ["nest/gate/write.py"]
    assert len(re.findall(r"sourceHash IN", (REPO / "nest/gate/write.py").read_text(encoding="utf-8"))) == 1


def test_no_other_path_creates_a_record_by_itself():
    made = [name for name, text in _sources().items() if re.search(r"CREATE \([a-z]*:Record\b", text)]
    assert made == [], "記録を作るのはゲート（CREATE (n:%s) の一か所）だけ"
    src = _sources()
    assert "gw.submit(req, d)" in src["field-ui/server.py"] and "proposal.submit(" in src["scripts/submit_proposal.py"]
    assert "gw.submit(" in src["nest/gate/proposal.py"] and "gw.submit(" in src["nest/gate/provider_choice.py"]


@pytest.fixture
def gate(monkeypatch):
    sent = []

    def submit(req, driver, **kw):
        sent.append(req)
        return {"ok": True, "errors": [], "warnings": [WARN + "。未確定で入れた"], "ids": {n["ref"]: "X" for n in req["nodes"]}}
    monkeypatch.setattr(gw, "submit", submit)
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda d, name, **kw: {"query": name, "candidates": [dict(C1), dict(C2)], "truncated": False})
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return sent


def test_an_own_record_carries_the_gate_warning(gate):
    out = proposal.submit(Personal(), STAFF, CODE, OWN_ORIGINAL, OWN)
    assert out["ok"] and any(w.startswith(WARN) for w in out["warnings"])


def test_a_document_carries_the_gate_warning(gate):
    store, d = provider_choice.Store(), Personal()
    out = provider_choice.offer(d, object(), STAFF, CODE, _b3(), _proposal(), store=store)
    chosen = next(c for c in out["providerChoice"]["candidates"] if c["orgId"] == ORG1)
    done = provider_choice.confirm(d, STAFF, CODE, out["providerChoice"]["choiceToken"], NAME, ORG1, chosen["name"],
                                   chosen["location"], chosen["detail"], store=store)
    assert done["ok"] and any(w.startswith(WARN) for w in done["warnings"])


def test_the_tool_tells_the_warning_through_the_server(gate, monkeypatch):
    monkeypatch.setattr(connections, "driver", lambda side: Personal())

    async def go():
        async with Client(mcp_gate.server) as client:
            r = await client.call_tool("submit_proposal", {"code": CODE, "original": OWN_ORIGINAL, "proposal": OWN})
            return r.is_error, "\n".join(c.text for c in r.content if getattr(c, "text", None))
    error, text = asyncio.run(go())
    assert not error and "差し戻した記録" in text and "提供元が違う" in text and "未確定（Pending）で 1 件" in text


def test_the_terminal_tool_prints_the_warning(gate, capsys, tmp_path):
    spec = importlib.util.spec_from_file_location("submit_proposal_script", REPO / "scripts" / "submit_proposal.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    import json
    (tmp_path / "o.txt").write_text(OWN_ORIGINAL, encoding="utf-8")
    (tmp_path / "p.json").write_text(json.dumps(OWN, ensure_ascii=False), encoding="utf-8")

    class A:
        staff, code, original, proposal = STAFF, CODE, str(tmp_path / "o.txt"), str(tmp_path / "p.json")
    assert mod._run(Personal(), A) == 0
    assert "注意：" + WARN in capsys.readouterr().out


# ---- 記録を差し戻したときの出力 ----

def test_the_reject_output_names_the_pending_facts_that_stand_on_the_record(capsys, monkeypatch):
    from tests import test_review_provider as t
    script = t._script()
    monkeypatch.setattr(ap, "reject", lambda *a, **kw: {"ok": True, "shown": [], "relations": [],
                                                        "dependents": [{"label": "PublicAssistance", "id": PAS}]})
    assert script.main(["reject", "--staff", STAFF, "--id", t.REC, "--reason", "提供元が違う"], driver=t._driver()) == 0
    out = capsys.readouterr().out
    assert "この記録を根拠にしている未確定の事実が 1 件" in out and PAS in out
    assert "残りも差し戻すか、確かめる" in out and "自動では差し戻していない" in out


def test_the_reject_output_says_nothing_when_no_fact_stands_on_it(capsys, monkeypatch):
    from tests import test_review_provider as t
    monkeypatch.setattr(ap, "reject", lambda *a, **kw: {"ok": True, "shown": [], "relations": [], "dependents": []})
    assert t._script().main(["reject", "--staff", STAFF, "--id", t.REC], driver=t._driver()) == 0
    assert "根拠にしている未確定" not in capsys.readouterr().out


def test_dependents_are_read_only_for_a_rejected_record():
    class DepTx:
        def __init__(self):
            self.queries = []

        def run(self, query, **params):
            self.queries.append(query)
            return [{"label": "PublicAssistance", "id": PAS}]
    tx = DepTx()
    assert ap.pending_dependents(tx, "Record", OLD) == [{"label": "PublicAssistance", "id": PAS}]
    assert "EVIDENCED_BY" in tx.queries[0] and "'Pending'" in tx.queries[0] and "SET" not in tx.queries[0], "読むだけ。自動で差し戻さない"
    assert ap.pending_dependents(DepTx(), "PublicAssistance", PAS) == [], "記録のときだけ"
