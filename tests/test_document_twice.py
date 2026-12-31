"""同じ書面を二度出したとき（2026-12-31 河原さん。台帳 G-143）。DB を使わない。

今までは、ゲートの「二重登録」（記録の中身と結び先が全部同じ）しか歯止めが無く、Claude の要約が一字違う・選んだ機関が違うと、
同じ書面が別の記録として入った。止まるのも、機関を選んだ後だった。
- 他の機関の書面：候補を引く前に、原本の指紋（documentHash。原文から作る値）で見る。同じ本人に、同じ指紋の記録が
  未確定か有効で入っていれば、何も書かずに止まる。差し戻した記録だけなら通す（出し直しのため）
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
from tests.test_provider_choice import C1, C2, CLIENT, CODE, NAME, ORG1, STAFF, _b3, _proposal

OWN_QUOTE = "本人は、音楽を聴くと落ち着くと話した"
OWN_ORIGINAL = "架空の面談記録\n本人は、音楽を聴くと落ち着くと話した【本人の話】\n"
OWN = {"documentKind": "OwnCaseRecord",
       "facts": [{"quote": OWN_QUOTE, "recordKind": "Interview", "certainty": "SelfReport", "informantKind": "Self", "toldBy": "client"}]}


class Personal:
    """個人の側の偽の接続。held は、同じ指紋で入っている未確定・有効の記録の数。asked は、指紋の照会に渡された値"""

    def __init__(self, held=0):
        self.held, self.asked = held, []

    def execute_query(self, query, params=None, **kw):
        params = params or {}
        if "documentHash" in query:
            self.asked.append(params)
            assert "'Pending'" in query and "'Active'" in query and "Inactive" not in query, "差し戻した記録は数えない"
            return [{"n": self.held}], None, None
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

def test_a_new_document_goes_on_to_the_candidates(env):
    d = Personal(held=0)
    out = provider_choice.offer(d, object(), STAFF, CODE, _b3(), _proposal(), store=provider_choice.Store())
    assert out["stage"] == "choice" and out["providerChoice"]["choiceToken"] and env["looked"] == 1
    assert d.asked == [{"clientId": CLIENT, "hash": _hash(_b3())}], "本人と指紋だけで見る"


def test_a_document_already_in_stops_before_the_candidates(env):
    d = Personal(held=2)
    out = provider_choice.offer(d, object(), STAFF, CODE, _b3(), _proposal(), store=provider_choice.Store())
    assert not out["ok"] and out["stage"] == "duplicate" and "providerChoice" not in out
    assert env["looked"] == 0 and env["sent"] == [], "候補を引かない・何も書かない"
    (reason,) = out["errors"]
    assert "同じ書面がすでに入っている" in reason and "2 件" in reason and "差し戻" in reason


def test_a_different_summary_of_the_same_document_still_stops(env):
    changed = _proposal()
    changed["facts"][0]["text"] = "生活保護が 12 月 1 日に始まった（言い換え）"
    changed["facts"][0]["informantKind"] = "Agency"
    out = provider_choice.offer(Personal(held=1), object(), STAFF, CODE, _b3(), changed, store=provider_choice.Store())
    assert out["stage"] == "duplicate", "要約や情報源の値が違っても、原文が同じなら止まる"


def test_a_proposal_that_stops_for_another_reason_tells_that_reason_first(env):
    out = provider_choice.offer(Personal(held=1), object(), STAFF, CODE, _b3(), _proposal(facts=[]), store=provider_choice.Store())
    assert out["stage"] == "intake"


def test_the_second_step_looks_again_before_writing(env):
    store, d = provider_choice.Store(), Personal(held=0)
    out = provider_choice.offer(d, object(), STAFF, CODE, _b3(), _proposal(), store=store)
    chosen = next(c for c in out["providerChoice"]["candidates"] if c["orgId"] == ORG1)
    d.held = 2  # 候補を出している間に、同じ書面が入った
    done = provider_choice.confirm(d, STAFF, CODE, out["providerChoice"]["choiceToken"], NAME, ORG1, chosen["name"],
                                   chosen["location"], chosen["detail"], store=store)
    assert not done["ok"] and done["stage"] == "duplicate" and env["sent"] == []


def test_the_tool_tells_it_through_the_server(env, monkeypatch):
    d = Personal(held=2)
    monkeypatch.setattr(connections, "driver", lambda side: d)

    async def go():
        async with Client(mcp_gate.server) as client:
            r = await client.call_tool("submit_proposal", {"code": CODE, "original": _b3(), "proposal": _proposal()})
            return r.is_error, "\n".join(c.text for c in r.content if getattr(c, "text", None))
    error, text = asyncio.run(go())
    assert not error and "同じ書面がすでに入っている" in text and "何も入れていない（0 件）" in text
    assert "差し戻" in text and env["sent"] == []
    assert "stage" in mcp_gate.submit_proposal.__doc__ and "duplicate" in mcp_gate.submit_proposal.__doc__


# ---- 自分の記録 ----

def test_an_own_record_from_the_same_original_goes_in_with_a_warning(env):
    out = proposal.submit(Personal(held=3), STAFF, CODE, OWN_ORIGINAL, OWN)
    assert out["ok"] and len(env["sent"]) == 1, "止めない"
    assert any("同じ原文" in w and "3 件" in w and "二度" in w for w in out["warnings"]), out["warnings"]


def test_an_own_record_from_a_new_original_has_no_such_warning(env):
    out = proposal.submit(Personal(held=0), STAFF, CODE, OWN_ORIGINAL, OWN)
    assert out["ok"] and not any("同じ原文" in w for w in out["warnings"])
