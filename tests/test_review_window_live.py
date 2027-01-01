"""L-エ：承認・差し戻しを受付の窓で行う。起動した個人の側（試験用の DB。36687）で流す。NEST_LIVE_DB=1 のときだけ。架空のデータだけ。

道具は MCPServer を通して呼び、返った文を見る。窓は偽物（本物の窓は出さない）。確かめは件数で行い、書き込みが終わるところまで見る
（2026-12-31 河原さん。台帳 G-145）。計画 `docs/proposals/2026-12-31-l-e-plan.md` の 6 の 15〜20・16-2。

- 窓で承認 → 有効になり、承認の記録（AuditLog）が一件増える
- 窓で差し戻し → 理由の窓 → 差し戻し済みになり、理由が記録に残る。照会口からは理由が読めない
- 長い記録を、何枚かの窓で最後まで見て承認する。途中でやめたときは件数が変わらない。続きの印をまたいでも承認できる
- 記録を差し戻した後、根拠にしていた未確定の事実が残り、件数と ID が返る。その事実は、承認のボタンの無い窓になる
- 根拠の記録が未確定の事実は、窓が出ない。先に確かめる記録の ID が返る
- 「やめる」と時間切れで、件数が変わらない
- 続柄（人）・関わり・他の機関の書面（提供元の線つき。項目の無い古い線も）でも、承認と差し戻しが通る
"""
import contextlib
import json
import os
import uuid

import pytest

from tests.test_gate_write_live import _count
from tests.test_mcp_gate_live import _pending, _proposal, _q, driver, setup  # noqa: F401
from tests.test_window import Screen

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

ORG = "ORG-01HYYYYYYYYYYYYYYYYYYYYYYY"
NEXT, APPROVE, REJECT, CANCEL, OPEN = (0, "WRITE\n", ""), (0, "APPROVE\n", ""), (0, "REJECT\n", ""), (0, "CANCEL\n", ""), None
REASON = "別の人の書面だった（架空の理由 %s）" % uuid.uuid4().hex[:6]


def typed(text):
    return (0, "TEXT:%s\n" % text, "")


@contextlib.contextmanager
def windows(*replies, per_window=0.0, start=0.0):
    """この中では、職員が偽の窓で replies の順に押す。per_window は、窓一枚ごとに過ぎる秒数。出るときに元に戻す"""
    from nest.gate import window
    saved = window._real, window.now, window.POLL_SECONDS
    clock = {"t": start}
    screen = Screen(*replies)

    def spawn(argv):
        proc = screen(argv)
        clock["t"] += per_window
        return proc
    window._real, window.now, window.POLL_SECONDS = spawn, (lambda: clock["t"]), 0
    try:
        yield screen
    finally:
        window._real, window.now, window.POLL_SECONDS = saved


def call(name, args):
    import asyncio

    from mcp import Client

    from nest import mcp_gate

    async def go():
        async with Client(mcp_gate.server) as client:
            result = await client.call_tool(name, args)
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    is_error, text = asyncio.run(go())
    assert not is_error, "道具が誤りで終わった"
    return text, json.loads(text)


def _status(driver, label, key, target_id):  # noqa: F811
    return _q(driver, "MATCH (n:%s {%s: $id}) RETURN n.status AS s" % (label, key), id=target_id)[0]["s"]


def _audits(driver, action, target_id):  # noqa: F811
    return _count(driver, "MATCH (a:AuditLog {action: $a, targetId: $id}) RETURN count(a) AS n", a=action, id=target_id)


def _put(driver, setup, nodes, rels):  # noqa: F811
    """ゲートを通して架空の未確定を入れる（AI の案の形）。返り値は発番された ID"""
    from nest.gate import write as gw
    client, staff = {"label": "Client", "id": setup["client"]}, {"label": "Staff", "id": setup["admin"]}
    for r in rels:
        for end in ("from", "to"):
            r[end] = {"client": client, "staff": staff}.get(r[end], r[end]) if isinstance(r[end], str) else r[end]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": setup["admin"],
                     "nodes": [{"ref": ref, "label": label, "origin": "AiExtracted", "properties": props} for ref, label, props in nodes],
                     "relationships": rels}, driver)
    assert out["ok"], out["errors"]
    return out["ids"]


def _rec(text, **extra):
    return dict({"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}, **extra)


def _record(driver, setup, text, **extra):  # noqa: F811
    return _put(driver, setup, [("r", "Record", _rec(text, **extra))],
                [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"}])["r"]


def _record_and_ng(driver, setup, word):  # noqa: F811
    ids = _put(driver, setup, [("r", "Record", _rec("架空 %s：母によると、卵で息が苦しくなる" % word)),
                               ("ng", "NgAction", {"action": "卵を食べさせる（架空 %s）" % word, "riskLevel": "LifeThreatening"})],
               [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"},
                {"type": "MUST_AVOID", "from": "client", "to": "ng"}, {"type": "EVIDENCED_BY", "from": "ng", "to": "r"}])
    return ids["r"], ids["ng"]


# ---- 15：窓で承認 ----

def test_approving_in_the_window_makes_it_active_and_adds_one_audit(driver, setup):  # noqa: F811
    word = uuid.uuid4().hex[:8]
    text_in = "架空 %s：母は、朝は機嫌がよいと話した" % word
    rec = _record(driver, setup, text_in)
    before = _pending(driver)
    with windows(APPROVE) as screen:
        text, out = call("review_item", {"code": setup["code"], "target_id": rec})
    assert out["ok"] and out["decision"] == "approved", out
    assert len(screen.calls) == 1 and screen.calls[0][4].count(text_in) >= 1, "窓には中身が出る"
    assert text.count(word) == 0, "返事に中身が無い"
    assert (_status(driver, "Record", "recordId", rec), _audits(driver, "Approve", rec), _pending(driver)) == ("Active", 1, before - 1)
    with windows(APPROVE) as screen:
        _, again = call("review_item", {"code": setup["code"], "target_id": rec})
    assert not again["ok"] and len(screen.calls) == 0 and _audits(driver, "Approve", rec) == 1, "承認済みのものは窓を出さない"


# ---- 16：窓で差し戻し → 理由の窓 ----

def test_rejecting_in_the_window_keeps_the_reason_out_of_the_reply_and_the_read_tool(driver, setup):  # noqa: F811
    from nest import mcp_personal
    word = uuid.uuid4().hex[:8]
    rec = _record(driver, setup, "架空 %s：別の人の書面から写した一文" % word)
    before = _pending(driver)
    with windows(REJECT):
        text, out = call("review_item", {"code": setup["code"], "target_id": rec})
    assert out["decision"] == "reject" and out["rejectToken"] and text.count(word) == 0
    assert (_status(driver, "Record", "recordId", rec), _audits(driver, "Reject", rec), _pending(driver)) == ("Pending", 0, before), \
        "理由を打つまでは何も書かない"
    with windows(typed(REASON)) as screen:
        text, done = call("reject_reason", {"code": setup["code"], "reject_token": out["rejectToken"]})
    assert done["ok"] and done["decision"] == "rejected", done
    assert len(screen.calls) == 1 and text.count(REASON) == 0 and text.count("別の人") == 0, "理由を返さない"
    assert (_status(driver, "Record", "recordId", rec), _audits(driver, "Reject", rec), _pending(driver)) == ("Inactive", 1, before - 1)
    assert _count(driver, "MATCH (a:AuditLog {action: 'Reject', targetId: $id}) WHERE a.reason = $r RETURN count(a) AS n",
                  id=rec, r=REASON) == 1, "理由は記録に残る"
    import asyncio

    from mcp import Client

    async def read():
        async with Client(mcp_personal.server) as client:
            result = await client.call_tool("read_personal_cypher", {
                "query": "MATCH (a:AuditLog {targetId: $id}) RETURN a", "params": {"id": rec}})
            return "\n".join(c.text for c in result.content if getattr(c, "text", None))
    assert asyncio.run(read()).count(REASON) == 0, "照会口からは理由が読めない（台帳 G-146）"
    with windows(typed(REASON)) as screen:
        _, again = call("reject_reason", {"code": setup["code"], "reject_token": out["rejectToken"]})
    assert not again["ok"] and len(screen.calls) == 0 and _audits(driver, "Reject", rec) == 1, "印は一回だけ"


# ---- 16-2：長い記録を何枚かの窓で ----

def _pieces(calls, code, target_id):
    """窓の一枚ずつから、枚ごとに繰り返す行（頭の仮名の行・末尾の ID の行・最後の枚の「確かめているもの」）を外した中身。
    どの枚にも仮名と対象の ID があり、二枚以上なら最後の枚に「確かめているもの」があることも見る"""
    head, foot, out = "%s の未確定を確かめる（1 件）\n\n" % code, "\n\n（対象の ID：%s）" % target_id, []
    for n, argv in enumerate(calls):
        page = argv[4]
        assert page.startswith(head) and page.endswith(foot), "どの枚にも、本人の仮名と対象の ID"
        piece = page[len(head):len(page) - len(foot)]
        if len(calls) > 1 and n == len(calls) - 1:
            again, _, piece = piece.partition("\n\n")
            assert again.startswith("確かめているもの："), "最後の枚に、確かめているものをもう一度"
        out.append(piece)
    return out


def _long(word):
    return "架空 %s：" % word + "".join("母はこう話した（架空の長い聞き取り %03d）。" % n for n in range(150))


def test_a_long_record_is_read_to_the_end_in_pages_and_then_approved(driver, setup):  # noqa: F811
    from nest.gate import review_window as rw
    word = uuid.uuid4().hex[:8]
    long_text = _long(word)
    rec = _record(driver, setup, long_text)
    before = _pending(driver)
    with windows(NEXT, NEXT, CANCEL) as screen:  # 途中でやめる
        _, out = call("review_item", {"code": setup["code"], "target_id": rec})
    assert not out["ok"] and out["window"] == "declined" and len(screen.calls) == 3
    assert (_status(driver, "Record", "recordId", rec), _pending(driver), len(rw.STORE)) == ("Pending", before, 0)
    with windows(NEXT, CANCEL):
        _, probe = call("review_item", {"code": setup["code"], "target_id": rec})
    total = probe["pages"]
    assert total >= 4, "長い記録は何枚かに分かれる"
    with windows(*([NEXT] * (total - 1) + [APPROVE])) as screen:
        text, out = call("review_item", {"code": setup["code"], "target_id": rec})
    assert out["ok"] and out["decision"] == "approved" and out["pages"] == total and text.count(word) == 0
    shown = "".join(_pieces(screen.calls, setup["code"], rec))
    assert len(screen.calls) == total and shown.count(long_text) == 1, "繰り返しの行を外してつなぐと、記録の引用がそのまま一度入っている"
    assert "架空 %s" % word in screen.calls[-1][4].split("\n\n")[1], "最後の枚に、引用の初めの部分"
    assert all(len(p) <= rw.PAGE_CHARS and p.count("\n") <= rw.PAGE_LINES for p in _pieces(screen.calls, setup["code"], rec))
    assert all(argv[5:] == ["やめる", "次へ"] for argv in screen.calls[:-1]) and screen.calls[-1][5:] == ["やめる", "差し戻す", "承認する"]
    assert (_status(driver, "Record", "recordId", rec), _audits(driver, "Approve", rec), _pending(driver)) == ("Active", 1, before - 1)


def test_a_long_record_can_be_approved_across_continue_tokens(driver, setup):  # noqa: F811
    word = uuid.uuid4().hex[:8]
    rec = _record(driver, setup, _long(word))
    before = _pending(driver)
    calls, token, seen, pages, windows_shown = 0, "", 0, 61, 0
    while True:
        calls += 1
        assert calls < 30, "終わらない"
        args = {"code": setup["code"], "target_id": rec}
        if token:
            args["continue_token"] = token
        # 一枚に 30 秒。二枚送ると残りが 60 秒を切り、続きの印が返る。最後の一枚でだけ「承認する」を押す
        with windows(*([NEXT] * (pages - seen - 1) + [APPROVE]), per_window=30.0) as screen:
            text, out = call("review_item", args)
            windows_shown += len(screen.calls)
        assert text.count(word) == 0
        if out.get("decision") != "more":
            break
        assert out["seen"] > seen and _status(driver, "Record", "recordId", rec) == "Pending", "続きの間は何も書かない"
        token, seen, pages = out["continueToken"], out["seen"], out["pages"]
    assert calls >= 2, "一回では読み切れない長さで確かめる"
    assert out["ok"] and out["decision"] == "approved", out
    assert windows_shown == out["pages"], "どの枚も一度ずつ出た"
    assert (_status(driver, "Record", "recordId", rec), _audits(driver, "Approve", rec), _pending(driver)) == ("Active", 1, before - 1)


# ---- 17・根拠の点検 ----

def test_pending_evidence_opens_no_window_then_the_fact_is_approved_after_its_record(driver, setup):  # noqa: F811
    rec, ng = _record_and_ng(driver, setup, uuid.uuid4().hex[:8])
    before = _pending(driver)
    with windows(APPROVE) as screen:
        _, out = call("review_item", {"code": setup["code"], "target_id": ng})
    assert not out["ok"] and out["first"] == [rec] and len(screen.calls) == 0, "根拠が未確定なら窓を出さない"
    assert _pending(driver) == before
    with windows(APPROVE):
        _, a = call("review_item", {"code": setup["code"], "target_id": rec})
    with windows(APPROVE) as screen:
        _, b = call("review_item", {"code": setup["code"], "target_id": ng})
    assert a["ok"] and b["ok"] and screen.calls[0][5:] == ["やめる", "差し戻す", "承認する"]
    assert (_status(driver, "NgAction", "ngActionId", ng), _pending(driver)) == ("Active", before - 2)


def test_after_the_record_is_rejected_the_fact_stays_and_its_window_has_no_approve_button(driver, setup):  # noqa: F811
    rec, ng = _record_and_ng(driver, setup, uuid.uuid4().hex[:8])
    before = _pending(driver)
    with windows(REJECT):
        _, out = call("review_item", {"code": setup["code"], "target_id": rec})
    with windows(typed(REASON)):
        _, done = call("reject_reason", {"code": setup["code"], "reject_token": out["rejectToken"]})
    assert done["ok"] and done["dependents"] == [{"label": "NgAction", "id": ng}], "根拠にしていた未確定の事実の ID を返す"
    assert (_status(driver, "NgAction", "ngActionId", ng), _pending(driver)) == ("Pending", before - 1), "事実は自動では差し戻さない"
    with windows(APPROVE) as screen:  # 承認のボタンの無い窓。「承認」と返っても承認にならない
        _, out = call("review_item", {"code": setup["code"], "target_id": ng})
    assert len(screen.calls) == 1 and screen.calls[0][5:] == ["やめる", "差し戻す"] and not out["ok"]
    assert _status(driver, "NgAction", "ngActionId", ng) == "Pending"
    with windows(NEXT):  # 二つのボタンの窓の二つ目（差し戻す）
        _, out = call("review_item", {"code": setup["code"], "target_id": ng})
    with windows(typed(REASON)):
        _, done = call("reject_reason", {"code": setup["code"], "reject_token": out["rejectToken"]})
    assert done["ok"] and (_status(driver, "NgAction", "ngActionId", ng), _pending(driver)) == ("Inactive", before - 2)


# ---- 18：「やめる」と時間切れ ----

@pytest.mark.parametrize("replies, per_window, kind", [((CANCEL,), 0.0, "declined"), ((OPEN,), 500.0, "timeout")])
def test_stopping_and_running_out_of_time_change_nothing(driver, setup, replies, per_window, kind):  # noqa: F811
    rec = _record(driver, setup, "架空 %s：短い一文" % uuid.uuid4().hex[:8])
    before = _pending(driver)
    logs = _count(driver, "MATCH (a:AuditLog) RETURN count(a) AS n")
    with windows(*replies, per_window=per_window):
        _, out = call("review_item", {"code": setup["code"], "target_id": rec})
    assert not out["ok"] and out["window"] == kind and "continueToken" not in out
    assert (_status(driver, "Record", "recordId", rec), _pending(driver),
            _count(driver, "MATCH (a:AuditLog) RETURN count(a) AS n")) == ("Pending", before, logs)


# ---- 19・20：続柄・関わり・他の機関の書面（項目の無い古い線も） ----

def test_a_person_with_a_relation_is_approved_in_the_window_after_the_record(driver, setup):  # noqa: F811
    from nest.gate import intake
    from nest.gate import write as gw
    quote = "母が電話で話した %s。" % uuid.uuid4().hex[:8]
    other = "母は、夜はよく眠れていると話した %s。" % uuid.uuid4().hex[:8]  # 続柄の根拠でない、同じ人が話した記録
    p = {"documentKind": "OwnCaseRecord", "clientId": setup["client"],
         "newPeople": [{"ref": "mother", "relation": {"kind": "Parent", "quote": quote}}],
         "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "mother"},
                   {"quote": other, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "mother"}]}
    rep = intake.check(p, "架空の面接記録\n2026-11-12 電話\n%s【伝聞】\n%s【伝聞】\n" % (quote, other), setup["admin"],
                       "req-" + uuid.uuid4().hex)
    assert rep["ok"], rep["errors"]
    ids = gw.submit(rep["request"], driver)["ids"]
    person, rec = ids["mother"], ids["fact-1"]
    with windows(APPROVE) as screen:
        _, out = call("review_item", {"code": setup["code"], "target_id": person})
    assert not out["ok"] and out["first"] == [rec] and len(screen.calls) == 0, "続柄の根拠が未確定なら窓を出さない"
    with windows(APPROVE):
        _, a = call("review_item", {"code": setup["code"], "target_id": rec})
    with windows(APPROVE) as screen:
        text, b = call("review_item", {"code": setup["code"], "target_id": person})
    assert a["ok"] and b["ok"], (a, b)
    shown = screen.calls[0][4]
    assert shown.count(quote) == 1 and text.count(quote) == 0, "続柄の根拠の引用は窓に出て、返事には無い"
    assert shown.count(other) == 0, "その人が話したほかの記録の引用は、人の窓に出さない（それぞれ別に確かめる）"
    assert shown.count("この人が話した、ほかの記録：1 件") == 1 and shown.count("名前：登録なし") == 1
    assert shown.count("続柄：本人 %s の親" % setup["code"]) == 1 and shown.count("Pending") == 0 and shown.count("Parent") == 0
    assert _q(driver, "MATCH (:Person {personId: $p})-[r:RELATED_TO]->(:Client) RETURN r.status AS s", p=person) == [{"s": "Active"}]


def test_an_involvement_and_a_document_with_an_old_provider_line_go_through_the_window(driver, setup, monkeypatch):  # noqa: F811
    from nest import resource_target
    from nest.gate import approve as ap
    # 試験は試験用の DB（36687）だけで流す。資源の側は開かず、機関の名前は偽の答えで返す（架空の機関）
    monkeypatch.setattr(resource_target, "driver", lambda *a, **k: contextlib.nullcontext(None))
    name = "架空市しらさぎ区 相談の窓口（架空）"
    places = {"on": True}
    monkeypatch.setattr(ap, "_org_places", lambda resource, ids: {
        o: {"name": name, "location": "架空市しらさぎ区", "detail": "相談の窓口"} for o in ids} if places["on"] else {})
    word = uuid.uuid4().hex[:8]
    ids = _put(driver, setup, [
        ("ra", "Record", _rec("架空 %s：週一回、事業所に通っている" % word)),
        ("rp", "Record", _rec("架空 %s：相談の窓口からの書面" % word, kind="Document", informantKind="Agency", providerCertainty="Confirmed")),
        ("i", "Involvement", {"kind": "ServiceProvision", "howEnded": "Ongoing", "certainty": "Hearsay"}),
        ("org", "Organization", {"orgId": ORG})],
        [{"type": "ABOUT", "from": "ra", "to": "client"}, {"type": "AUTHORED_BY", "from": "ra", "to": "staff"},
         {"type": "ABOUT", "from": "rp", "to": "client"}, {"type": "AUTHORED_BY", "from": "rp", "to": "staff"},
         {"type": "PROVIDED_BY", "from": "rp", "to": "org"},  # 項目の無い線（正典 v0.15 より前の形）
         {"type": "CONCERNS", "from": "i", "to": "client"}, {"type": "HAS_INVOLVEMENT", "from": "org", "to": "i"},
         {"type": "EVIDENCED_BY", "from": "i", "to": "ra"}])
    before = _pending(driver)
    places["on"] = False  # 機関の名前を引けない：書面も関わりも、窓を出さずに止まる（2027-01-01 河原さん。台帳 G-164）
    for target in (ids["rp"], ids["i"]):
        with windows(APPROVE) as screen:
            text, stopped = call("review_item", {"code": setup["code"], "target_id": target})
        assert not stopped["ok"] and len(screen.calls) == 0 and "機関の名前を引けない" in "".join(stopped["errors"]), stopped
        assert text.count(ORG) == 0 and _pending(driver) == before
    places["on"] = True
    with windows(APPROVE) as screen:  # 他の機関の書面（古い線）
        text, doc = call("review_item", {"code": setup["code"], "target_id": ids["rp"]})
    assert doc["ok"], doc
    shown = screen.calls[0][4]
    assert shown.count("原文の名前の記録なし") == 1 and text.count("原文の名前の記録なし") == 0
    assert shown.count("出どころ：他の機関の書面") == 1 and shown.count(name) == 1 and text.count(name) == 0
    assert shown.count(ORG) == 0 and shown.count("確度／情報源") == 1 and shown.count("Agency") == 0, "機関の番号と英語の値を出さない"
    with windows(APPROVE):
        _, a = call("review_item", {"code": setup["code"], "target_id": ids["ra"]})
    with windows(REJECT):  # 関わりは差し戻す
        _, inv = call("review_item", {"code": setup["code"], "target_id": ids["i"]})
    with windows(typed(REASON)):
        _, done = call("reject_reason", {"code": setup["code"], "reject_token": inv["rejectToken"]})
    assert a["ok"] and done["ok"], (a, done)
    assert (_status(driver, "Record", "recordId", ids["rp"]), _status(driver, "Record", "recordId", ids["ra"]),
            _status(driver, "Involvement", "involvementId", ids["i"]), _pending(driver)) == ("Active", "Active", "Inactive", before - 3)
