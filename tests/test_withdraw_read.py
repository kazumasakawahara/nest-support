"""取り消しの後に読む所（正典 v0.17。2027-01-01 河原さん。台帳 G-170 の直し 9・10・14）。DB を使わない。

- 照会口の read_quote は、取り消した・差し戻した記録（Inactive）の引用を返さず、状態だけを返す。道具は MCPServer を通して呼ぶ
- 端末の list --withdrawn は、取り消したものを理由と一緒に出す（差し戻しの --rejected と同じ作り）
- 端末の show は、取り消した後も中身を出せる（出し直しのため）。取り消しの日・人・理由も出す
- 端末の withdraw は、取り消しの案を、理由（--reason。必須）を書いて承認する。approve は理由を受けない
"""
import asyncio
import contextlib
import json

import pytest
from mcp import Client

from nest import connections, mcp_guard, mcp_personal
from tests.test_review_show_content import BASE, FakeDriver, FakeTx, _Rec, _script

CODE = "C-7K3M9Q"
STAFF = "STF-" + "0" * 26
NGA = "NGA-" + "2" * 26
REC = "REC-" + "4" * 26
REC2 = "REC-" + "A" * 26
CHP = "CHP-" + "5" * 26
EXP = "CHP-" + "6" * 26
PER = "PER-" + "8" * 26
REV = "REV-" + "9" * 26
QUOTE = "卵アレルギーがあり、食べると呼吸が苦しくなる（架空）。"
WHY = "別の人の書面を取り違えた（架空）"


# ---- 照会口 read_quote ----

class _Tx:
    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def run(self, query, **p):
        self.queries.append(query)
        if "AS vs" in query:
            return [{"vs": []}]
        return list(self.rows)


class _Driver:
    def __init__(self, rows):
        self.tx = _Tx(rows)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def session(self, **kw):
        driver = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute_read(self, fn, *args):
                return fn(driver.tx, *args)
        return S()


def quote(monkeypatch, rows):
    driver = _Driver(rows)
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: driver)
    monkeypatch.setattr(mcp_guard, "require_personal_allowed", lambda d: None)

    async def go():
        async with Client(mcp_personal.server) as client:
            result = await client.call_tool("read_quote", {"record_id": REC})
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    is_error, text = asyncio.run(go())
    return is_error, text, json.loads(text) if not is_error else None, driver.tx


@pytest.mark.parametrize("status", ["Active", "Pending"])
def test_the_quote_of_a_valid_or_pending_record_is_returned_with_its_state(monkeypatch, status):
    is_error, text, out, tx = quote(monkeypatch, [{"q": QUOTE, "status": status}])
    assert not is_error and out["found"] and out["quote"] == QUOTE and out["status"] == status and "withheld" not in out


def test_the_quote_of_a_withdrawn_or_rejected_record_is_not_returned(monkeypatch):
    """DB が引用を返してきても（照会の文が古くても）、道具は出さない"""
    is_error, text, out, tx = quote(monkeypatch, [{"q": QUOTE, "status": "Inactive"}])
    assert not is_error and out["found"] and out["status"] == "Inactive" and out["withheld"] is True
    assert "quote" not in out and "卵" not in text
    assert "取り消した" in out["note"] and "差し戻した" in out["note"]


def test_the_query_itself_does_not_bring_the_quote_of_an_inactive_record(monkeypatch):
    _, _, _, tx = quote(monkeypatch, [{"q": None, "status": "Inactive"}])
    (query,) = [q for q in tx.queries if "AS vs" not in q]
    assert "r.status = 'Inactive' THEN null" in query and "r.status AS status" in query


def test_a_record_that_is_not_there_is_told(monkeypatch):
    is_error, text, out, tx = quote(monkeypatch, [])
    assert out == {"recordId": REC, "found": False}


def test_the_tool_says_that_the_quote_of_a_withdrawn_record_is_not_returned():
    async def go():
        async with Client(mcp_personal.server) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    words = asyncio.run(go())["read_quote"]
    for word in ("取り消した", "差し戻した", "状態だけ"):
        assert word in words, word


# ---- 端末 ----

WITHDRAWN = {"id": CHP, "label": "Record", "target": REC, "code": CODE, "at": "2027-01-01T12:00:00+09:00", "reason": WHY, "by": STAFF,
             "items": [{"label": "Record", "id": REC}, {"label": "NgAction", "id": NGA}, {"label": "Review", "id": REV},
                       {"label": "RELATED_TO", "id": PER}]}


class _WithdrawTx(FakeTx):
    withdrawn, why = [], []

    def run(self, query, **params):
        self.seen = getattr(self, "seen", []) + [query]
        if "kind: 'Withdraw'" in query and "action: 'Approve'" in query and "$id" not in query:
            return [_Rec(r) for r in self.withdrawn]
        if "action: 'Inactivate', targetId: $id" in query:
            return [_Rec(r) for r in self.why]
        if "p.payload AS payload" in query:
            return [_Rec(kind="Withdraw", targetLabel="Record", targetId=REC, payload="{}", label="Record", id=None, status="Active",
                         validTo=None, validFrom=None, mine=False, registered=0, node={})]
        return super().run(query, **params)


def _driver(node=None, **more):
    d = FakeDriver(node=node)
    d.tx.__class__ = _WithdrawTx
    for k, v in more.items():
        setattr(d.tx, k, v)
    return d


def test_the_list_of_withdrawn_things_comes_with_the_reason(capsys):
    d = _driver(withdrawn=[WITHDRAWN])
    assert _script().main(["list", "--withdrawn"], driver=d) == 0
    out = capsys.readouterr().out
    for line in ("取り消したもの 1 件（取り消した順）", "%s  本人 %s  対象 Record %s" % (CHP, CODE, REC),
                 "  取り消し 2027-01-01 12:00（日本時間）（%s）理由：%s" % (STAFF, WHY),  # 2027-01-01（台帳 G-173）：端末の日時は日本時間で出す
                 "  一緒に取り消したもの 3 件：NgAction %s・Review %s・続柄 %s" % (NGA, REV, PER),
                 "  中身は、show --id で読める（取り消した後も出る）"):
        assert line in out, (line, out)
    assert not any("n.status = 'Pending'" in q for q in d.tx.seen), "未確定の一覧は読まない"


def test_an_empty_list_of_withdrawn_things_says_zero(capsys):
    assert _script().main(["list", "--withdrawn"], driver=_driver()) == 0
    assert "取り消したもの 0 件" in capsys.readouterr().out


def test_show_still_prints_what_was_withdrawn_with_the_day_and_the_reason(capsys):
    """間違えて取り消したときに、出し直すための中身を読める（2027-01-01 河原さん。直し 10・14）"""
    node = dict(BASE, status="Inactive", ngActionId=NGA, action="卵を食べさせる（架空）", riskLevel="LifeThreatening")
    d = _driver(node=node, why=[{"proposal": CHP, "at": "2027-01-01T12:00:00+09:00", "reason": WHY, "by": STAFF}])
    assert _script().main(["show", "--id", NGA], driver=d) == 0
    out = capsys.readouterr().out
    assert "%s  NgAction  状態 Inactive" % NGA in out and "卵を食べさせる（架空）" in out and "根拠 " in out
    assert "  取り消し 2027-01-01 12:00（日本時間）（%s）取り消しの案 %s　理由：%s" % (STAFF, CHP, WHY) in out  # 台帳 G-173


def test_show_of_a_pending_withdraw_lists_what_goes_with_it_by_id(capsys, monkeypatch):
    script = _script()
    from tests.test_withdraw_gate import _fact, _world
    world = _world(dependents=[_fact()], siblings=[{"id": REC2, "status": "Active"}])
    world["change"]["targetId"] = world["target"]["id"] = REC
    world["dependents"][0]["evidence"][0]["id"] = REC
    world["dependents"][0]["id"] = NGA
    monkeypatch.setattr(script.ap, "withdraw_world", lambda tx, change_id, row=None: world)
    node = dict(BASE, changeProposalId=CHP, kind="Withdraw", targetLabel="Record", targetId=REC, payload="{}")
    assert script.main(["show", "--id", CHP], driver=_driver(node=node)) == 0
    out = capsys.readouterr().out
    for line in ("  変更の種類：Withdraw（取り消し）", "  取り消す対象：Record %s" % REC, "  一緒に取り消すもの：NgAction %s" % NGA,
                 "  同じ書面から入った、ほかの記録：有効 1 件（%s）・未確定 0 件" % REC2,
                 "  承認には理由が要る：withdraw --staff STF-… --id %s --reason \"…\"" % CHP):
        assert line in out, (line, out)
    assert "新しい終わりの日" not in out


def _approve(monkeypatch, argv, result):
    script = _script()
    calls = []

    def fake_approve(d, staff, target, rid, *reason, **kw):
        calls.append((staff, target, reason, kw))
        return result
    monkeypatch.setattr(script.ap, "approve", fake_approve)
    monkeypatch.setattr(script.ap, "approve_withdraw", fake_approve)
    return script.main(argv, driver=_driver()), calls


def test_the_terminal_passes_the_reason_of_a_withdraw_to_the_gate_and_prints_what_was_done(capsys, monkeypatch):
    done = {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
            "withdrawn": {"items": [{"label": "Record", "id": REC}, {"label": "NgAction", "id": NGA}],
                          "relations": [{"personId": PER, "kind": "KeyPerson"}],
                          "validTo": [{"label": "NgAction", "id": "NGA-" + "B" * 26, "before": "2026-12-20", "after": None}],
                          "restored": [{"label": "NgAction", "id": "NGA-" + "B" * 26}],
                          "kept": {"facts": 1, "pending": [{"label": "Wish", "id": "WSH-" + "1" * 26}], "pendingChanges": [],
                                   "siblings": {"active": [REC2], "pending": []}}}}
    code, calls = _approve(monkeypatch, ["withdraw", "--staff", STAFF, "--id", CHP, "--reason", WHY], done)
    assert code == 0 and calls == [(STAFF, {"label": "ChangeProposal", "id": CHP}, (WHY,), {})]
    out = capsys.readouterr().out
    for line in ("承認した：ChangeProposal %s → Active" % CHP, "取り消した：Record %s → Inactive" % REC, "取り消した：NgAction %s → Inactive" % NGA,
                 "続柄を外した：Person %s" % PER, "終わりの日を決め直した：NgAction NGA-%s（前は 2026-12-20 → 無い）" % ("B" * 26),
                 "有効に戻った：NgAction NGA-%s" % ("B" * 26), "未確定のまま残した 1 件（後で差し戻す）：", "  WSH-%s  Wish" % ("1" * 26),
                 "同じ書面から入った、ほかの記録が残っている：有効 1 件（%s）・未確定 0 件。別人の書面なら、残りも一件ずつ取り消す" % REC2):
        assert line in out, (line, out)


def test_an_ordinary_approval_passes_no_reason(capsys, monkeypatch):
    done = {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": []}
    code, calls = _approve(monkeypatch, ["approve", "--staff", STAFF, "--id", NGA], done)
    assert code == 0 and calls == [(STAFF, {"label": "NgAction", "id": NGA}, (), {})]
    script = _script()
    for argv in (["approve", "--staff", STAFF, "--id", CHP, "--reason", WHY], ["withdraw", "--staff", STAFF, "--id", CHP]):
        with pytest.raises(SystemExit):
            script.parse(argv)   # approve は理由を受けない。withdraw は理由が無ければ始まらない


def test_what_the_gate_stops_is_printed(capsys, monkeypatch):
    code, calls = _approve(monkeypatch, ["approve", "--staff", STAFF, "--id", CHP],
                           {"ok": False, "errors": ["取り消しの承認には、理由が要る（職員が、窓か端末で書く）。何も変えていない"]})
    assert code == 1 and "止めた：取り消しの承認には、理由が要る" in capsys.readouterr().out


# ---- 照会口（read_personal_cypher）：記録の原文と引用は、状態によらず読めない（前からの作り。計画の直し 9 の確かめ） ----

@pytest.mark.parametrize("query", [
    "MATCH (r:Record {status: 'Inactive'}) RETURN r.quote AS q", "MATCH (r:Record {status: 'Inactive'}) RETURN r.text AS t",
    "MATCH (r:Record) WHERE r.status = 'Inactive' AND r.quote CONTAINS '卵' RETURN r.recordId AS id",
    "MATCH (r:Record {status: 'Inactive'}) RETURN r{.*} AS m", "MATCH (r:Record {status: 'Inactive'}) RETURN r['quote'] AS q"])
def test_the_read_tool_stops_a_query_that_reads_the_quote_or_text_of_a_withdrawn_record(query):
    from nest import mcp_guard
    with pytest.raises(mcp_guard.NotReadOnly):
        mcp_guard.check_personal_text(query)


def test_a_withdrawn_record_returned_whole_comes_without_its_quote_and_text():
    from nest import mcp_guard
    node = {"recordId": REC, "status": "Inactive", "quote": "架空：卵で息が苦しくなる", "text": "架空：卵で息が苦しくなる", "kind": "Interview"}
    assert mcp_guard._props(node.items(), True, set()) == {"recordId": REC, "status": "Inactive", "kind": "Interview"}
