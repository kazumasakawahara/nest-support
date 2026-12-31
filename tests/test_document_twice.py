"""同じ書面を二度出したとき（2026-12-31 河原さん。台帳 G-143・G-144）。DB を使わない。

今までは、ゲートの「二重登録」（記録の中身と結び先が全部同じ）しか歯止めが無く、Claude の要約が一字違う・選んだ機関が違うと、
同じ書面が別の記録として入った。止まるのも、機関を選んだ後だった。
- 他の機関の書面：候補を引く前に見る。止めるのは、同じ書面（原本の指紋 documentHash が同じ）で、同じ引用の記録が
  未確定か有効で入っているときだけ。引用は空白と改行を除いて比べ、一方がもう一方を含むときも同じとみる
- 同じ書面でも、引用がすべて新しければ通し、「同じ書面からすでに n 件」と注意を出す（承認済みの書面に、書き漏らした事実を足せる）
- 新しい引用と既にある引用が混じるときは止め、どの引用が既にあるかを返す
- 案内は、未確定のときと承認済みのときで分ける（承認済みの記録は差し戻せない）
- 空白や改行だけが違う書面（指紋は違う）は、引用の比べで見つけて注意を出す。止めない
- 差し戻した記録は比べない
- 機関を選んだ後（二段目）も、書く前にもう一度見る（候補を出している間に入った場合）
- 自分の記録：止めずに、注意を出す（同じ原文から後で事実を足すことがある）
"""
import asyncio
import hashlib

import pytest
from mcp import Client

from nest import connections, egress, mcp_gate, org_candidates
from nest.gate import intake, proposal, provider_choice
from nest.gate import write as gw
from tests.test_provider_choice import C1, C2, CLIENT, CODE, QUOTE, STAFF, _b3, _proposal
from tests.test_window import staff_chooses

OWN_QUOTE = "本人は、音楽を聴くと落ち着くと話した"
OWN_ORIGINAL = "架空の面談記録\n本人は、音楽を聴くと落ち着くと話した【本人の話】\n"
OWN = {"documentKind": "OwnCaseRecord",
       "facts": [{"quote": OWN_QUOTE, "recordKind": "Interview", "certainty": "SelfReport", "informantKind": "Self", "toldBy": "client"}]}


TWO = "架空市しらさぎ区役所 生活保護担当からの文書（2026-12-01）\n\n本人からの申請により、2026 年 12 月 1 日付で生活保護を開始する。【確認済み】\n担当は、生活保護担当の第一係とする。【確認済み】\n"
Q2 = "担当は、生活保護担当の第一係とする。"


def _fact(quote):
    return {"quote": quote, "recordKind": "Document", "certainty": "Hearsay", "providerCertainty": "Confirmed", "informantKind": "DocumentOnly"}


def _held(quote=QUOTE, status="Pending", same=True):
    return {"same": same, "quote": quote, "status": status}


class Personal:
    """個人の側の偽の接続。rows は、同じ本人に入っている書面の記録（same＝指紋が同じ・quote・status）。asked は、照会に渡された値"""

    def __init__(self, rows=(), held=0):
        self.rows, self.held, self.asked = list(rows), held, []

    def execute_query(self, query, params=None, **kw):
        params = params or {}
        if "documentHash" in query:
            assert "'Pending'" in query and "'Active'" in query and "Inactive" not in query, "差し戻した記録は比べない"
            if "count(" in query:  # 自分の記録の注意
                return [{"n": self.held}], None, None
            self.asked.append(params)
            return list(self.rows), None, None
        if "NestFictionalResource" in query:  # 道具を通す試験では、資源の側の代わりも兼ねる（公開の DB。架空の印は無い）
            return [{"marked": False}], None, None
        if "NestLiveProbe" in query:
            return [{"marked": True}], None, None
        if "displayCode" in query and params.get("code") == CODE:
            return [{"id": CLIENT}], None, None
        return [], None, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def env(monkeypatch):
    state = {"sent": [], "looked": 0}

    def find(driver, name, **kw):
        state["looked"] += 1
        return {"query": name, "candidates": [dict(C1), dict(C2)], "truncated": False}

    def submit(req, driver, **kw):
        state["sent"].append(req)
        return {"ok": True, "errors": [], "ids": {n["ref"]: "X" for n in req["nodes"]}}
    monkeypatch.setattr(org_candidates, "for_involvement", find)
    monkeypatch.setattr(gw, "submit", submit)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return state


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- 指紋 ----

def test_the_document_hash_is_made_from_the_original_only():
    assert intake.document_hash(_b3()) == _hash(_b3())
    assert intake.document_hash(_b3()) != intake.document_hash(_b3() + "補足メモ")


# ---- 他の機関の書面 ----

def _offer(d, original=None, proposal_=None):
    return provider_choice.offer(d, object(), STAFF, CODE, original or _b3(), proposal_ or _proposal(), store=provider_choice.Store())


def test_a_new_document_goes_on_to_the_candidates(env):
    d = Personal()
    out = _offer(d)
    assert out["stage"] == "choice" and out["providerChoice"]["choiceToken"] and env["looked"] == 1
    assert d.asked == [{"clientId": CLIENT, "hash": _hash(_b3())}], "本人と指紋だけで見る"
    assert not any("同じ書面" in w for w in out["warnings"])


def test_the_same_quote_of_a_pending_record_stops_before_the_candidates(env):
    out = _offer(Personal([_held()]))
    assert not out["ok"] and out["stage"] == "duplicate" and "providerChoice" not in out
    assert env["looked"] == 0 and env["sent"] == [], "候補を引かない・何も書かない"
    text = "\n".join(out["errors"])
    assert "同じ書面" in text and QUOTE in text and "未確定" in text and "差し戻してから" in text
    assert "差し戻せない" not in text


def test_the_same_quote_of_an_approved_record_tells_that_it_cannot_be_rejected(env):
    out = _offer(Personal([_held(status="Active")]))
    assert out["stage"] == "duplicate" and env["looked"] == 0
    text = "\n".join(out["errors"])
    assert "承認済み" in text and "差し戻せない" in text and "新しい引用だけで案を作り直す" in text
    assert "差し戻してから" not in text, "承認済みの記録に、差し戻しを案内しない"


def test_a_different_summary_of_the_same_quote_still_stops(env):
    changed = _proposal()
    changed["facts"][0]["text"] = "生活保護が 12 月 1 日に始まった（言い換え）"
    assert _offer(Personal([_held()]), proposal_=changed)["stage"] == "duplicate", "要約が違っても止まる"


def test_a_held_agency_record_still_stops_the_same_quote_of_a_document_only_document(env):
    """正典 v0.15 より前に、情報源 Agency で入った書面の記録（今ある記録はそのまま残す）。同じ引用の書面を、
    今の決まり（DocumentOnly）で出しても止まる。比べるのは指紋と引用だけで、情報源の値は見ない"""
    from nest.gate import proposal as gp
    assert _proposal()["facts"][0]["informantKind"] == "DocumentOnly"
    for status in ("Pending", "Active"):
        d = Personal([dict(_held(status=status), informantKind="Agency")])
        out = _offer(d)
        assert out["stage"] == "duplicate" and env["looked"] == 0, status
        assert d.asked and all(set(a) == {"clientId", "hash"} for a in d.asked), "照会に渡すのは、本人と指紋だけ（情報源は渡さない）"
    held_queries = [v for k, v in vars(gp).items() if isinstance(v, str) and "documentHash" in v and "MATCH" in v]
    assert held_queries and all("informantKind" not in q for q in held_queries), "先に入っている記録を探す照会は、情報源で絞らない"


@pytest.mark.parametrize("held", ["本人からの申請により、2026 年 12 月 1 日付で\n生活保護を　開始する。",   # 空白と改行だけが違う
                                  "2026 年 12 月 1 日付で生活保護を開始する",                               # 既にある引用が、案の引用に含まれる
                                  "（通知）" + QUOTE + "以上"])                                            # 案の引用が、既にある引用に含まれる
def test_quotes_are_compared_without_spaces_and_by_containing(env, held):
    assert _offer(Personal([_held(quote=held)]))["stage"] == "duplicate"


def test_new_quotes_from_an_approved_document_go_on_with_a_warning(env):
    """行き止まりの一つ目：承認済みの書面に、書き漏らした事実を足せる"""
    d = Personal([_held(status="Active")])
    out = _offer(d, TWO, _proposal(facts=[_fact(Q2)], publicAssistances=[]))
    assert out["stage"] == "choice" and out["providerChoice"]["choiceToken"] and env["looked"] == 1, out
    assert any("同じ書面から、すでに 1 件" in w for w in out["warnings"]), out["warnings"]


def test_new_and_held_quotes_mixed_stop_and_tell_which_is_held(env):
    out = _offer(Personal([_held(status="Active")]), TWO, _proposal(facts=[_fact(QUOTE), _fact(Q2)]))
    assert out["stage"] == "duplicate" and env["looked"] == 0
    text = "\n".join(out["errors"])
    assert QUOTE in text and Q2 not in text, "既にある引用だけを名指しする"


def test_pending_and_approved_mixed_tell_both_ways(env):
    out = _offer(Personal([_held(status="Active"), _held(quote=Q2)]), TWO, _proposal(facts=[_fact(QUOTE), _fact(Q2)]))
    text = "\n".join(out["errors"])
    assert "差し戻せない" in text and "差し戻してから" in text


def test_the_same_quote_in_a_document_that_differs_only_in_spaces_goes_on_with_a_warning(env):
    """(d) は今のまま（指紋は原文だけ）。空白や改行だけが違う書面は、引用の比べで見つけて注意を出す"""
    out = _offer(Personal([_held(same=False)]))
    assert out["stage"] == "choice" and env["looked"] == 1
    assert any("別の書面" in w and "同じ引用" in w and QUOTE in w for w in out["warnings"]), out["warnings"]


def test_a_proposal_that_stops_for_another_reason_tells_that_reason_first(env):
    assert _offer(Personal([_held()]), proposal_=_proposal(facts=[]))["stage"] == "intake"


def _confirm(d, store, out, monkeypatch):
    """2026-12-31：職員が、受付の出す窓で一つ目（ORG1）を選ぶ（案 B。偽の窓）"""
    staff_chooses(monkeypatch, row=1)
    return provider_choice.confirm(d, STAFF, CODE, out["providerChoice"]["choiceToken"], store=store)


def test_the_second_step_looks_again_before_writing(env, monkeypatch):
    store, d = provider_choice.Store(), Personal()
    out = provider_choice.offer(d, object(), STAFF, CODE, _b3(), _proposal(), store=store)
    d.rows = [_held()]  # 候補を出している間に、同じ書面の同じ引用が入った
    done = _confirm(d, store, out, monkeypatch)
    assert not done["ok"] and done["stage"] == "duplicate" and env["sent"] == []


def test_the_second_step_writes_new_quotes_and_keeps_the_warning(env, monkeypatch):
    store, d = provider_choice.Store(), Personal([_held(status="Active")])
    out = provider_choice.offer(d, object(), STAFF, CODE, TWO, _proposal(facts=[_fact(Q2)], publicAssistances=[]), store=store)
    done = _confirm(d, store, out, monkeypatch)
    assert done["ok"] and len(env["sent"]) == 1, done
    assert any("同じ書面から、すでに 1 件" in w for w in done["warnings"])


def _through_server(d, monkeypatch, original, proposal_):
    monkeypatch.setattr(connections, "driver", lambda side: d)

    async def go():
        async with Client(mcp_gate.server) as client:
            r = await client.call_tool("submit_proposal", {"code": CODE, "original": original, "proposal": proposal_})
            return r.is_error, "\n".join(c.text for c in r.content if getattr(c, "text", None))
    return asyncio.run(go())


def test_the_tool_tells_a_pending_one_through_the_server(env, monkeypatch):
    error, text = _through_server(Personal([_held()]), monkeypatch, _b3(), _proposal())
    assert not error and "同じ書面" in text and "何も入れていない（0 件）" in text and "差し戻してから" in text and env["sent"] == []
    assert "stage" in mcp_gate.submit_proposal.__doc__ and "duplicate" in mcp_gate.submit_proposal.__doc__


def test_the_tool_tells_an_approved_one_through_the_server(env, monkeypatch):
    error, text = _through_server(Personal([_held(status="Active")]), monkeypatch, _b3(), _proposal())
    assert not error and "差し戻せない" in text and "新しい引用だけで案を作り直す" in text
    assert "差し戻してから" not in text and "差し戻して" not in text.replace("差し戻せない", ""), "承認済みだけのときに、差し戻しを案内しない"


def test_the_tool_passes_new_quotes_through_the_server(env, monkeypatch):
    error, text = _through_server(Personal([_held(status="Active")]), monkeypatch, TWO, _proposal(facts=[_fact(Q2)], publicAssistances=[]))
    assert not error and "choiceToken" in text and "同じ書面から、すでに 1 件" in text


# ---- 自分の記録 ----

def test_an_own_record_from_the_same_original_goes_in_with_a_warning(env):
    out = proposal.submit(Personal(held=3), STAFF, CODE, OWN_ORIGINAL, OWN)
    assert out["ok"] and len(env["sent"]) == 1, "止めない"
    assert any("同じ原文" in w and "3 件" in w and "二度" in w for w in out["warnings"]), out["warnings"]


def test_an_own_record_from_a_new_original_has_no_such_warning(env):
    out = proposal.submit(Personal(held=0), STAFF, CODE, OWN_ORIGINAL, OWN)
    assert out["ok"] and not any("同じ原文" in w for w in out["warnings"])
