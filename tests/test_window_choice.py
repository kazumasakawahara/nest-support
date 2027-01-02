"""案 B：受付が Mac に窓を出し、職員がそこで選ぶ（2026-12-31 河原さん。台帳 G-142・G-148）。DB を使わない。本物の窓は出さない。

前半：ゲートの書き込みの時間の上限（write.submit の任意の引数 time_limit）。
後半：受付の道具を、MCPServer を通して呼び（mcp の Client を同じプロセスでつなぐ）、返った文を見る。窓は偽の窓。

河原さんの決定：
- 道具は一つ（choose_provider・link_organization）。選んだ機関を受け取らない。候補の中身は Claude に返さない（数だけ）
- 一覧の窓と確かめの窓の両方を通ったときだけ書く。「選ばない」「やめる」・時間切れ・窓を出せないときは、何も書かない
- 二つの窓を合わせて 110 秒で閉じる。書く直前にも始めからの時間を見て、過ぎていれば、選んでいても書かない。書き込みは 10 秒まで
- 書かれたかどうかが分からないときは、「書かれなかった」と言わず、「分からない。未確定の一覧で確かめる」と返す
- 窓が開いている間は、二つ目の窓を出さない。会話で選ぶ形（可否の画面）に戻す道は作らない

"""
import threading
from pathlib import Path

import pytest
from neo4j.exceptions import ServiceUnavailable

from nest.gate import org_link
from nest.gate import write as gw

STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
REPO = Path(__file__).resolve().parent.parent
REQ = org_link.link_request(STAFF, "INV-01DDDDDDDDDDDDDDDDDDDDDDDD", "ORG-01HPPPPPPPPPPPPPPPPPPPPPP1", "req-test-time-limit")


class Session:
    def __init__(self, run):
        self.run = run

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_write(self, fn, *args):
        return self.run(fn, *args)


class Driver:
    def __init__(self, run):
        self.run, self.kw = run, []

    def session(self, **kw):
        self.kw.append(kw)
        return Session(self.run)


@pytest.fixture
def applied(monkeypatch):
    calls = []
    monkeypatch.setattr(gw, "_apply", lambda tx, plan: calls.append(1) or {"warnings": []})
    return calls


def test_without_a_limit_it_works_as_before(applied):
    d = Driver(lambda fn, *a: fn(object(), *a))
    out = gw.submit(REQ, d)
    assert out["ok"] and applied == [1] and "unknown" not in out
    assert d.kw == [{"database": "neo4j"}], "接続の設定を足さない"


def test_with_a_limit_a_quick_write_goes_in(applied):
    d = Driver(lambda fn, *a: fn(object(), *a))
    out = gw.submit(REQ, d, time_limit=10)
    assert out["ok"] and applied == [1] and "unknown" not in out
    assert d.kw[0]["connection_acquisition_timeout"] == 10 and d.kw[0]["max_transaction_retry_time"] == 10, \
        "接続を待つ時間と、自動のやり直しの時間も、上限の中に収める"


def test_a_write_that_does_not_finish_in_time_is_unknown_not_unwritten(applied):
    hold = threading.Event()

    def slow_commit(fn, *a):
        fn(object(), *a)
        hold.wait(5)  # 確定の返事が来ない
    try:
        out = gw.submit(REQ, Driver(slow_commit), time_limit=0.2)
    finally:
        hold.set()
    assert not out["ok"] and out["unknown"] is True and applied == [1]
    text = "".join(out["errors"])
    assert "分からない" in text and "未確定の一覧" in text
    assert "書いていない" not in text and "書かれなかった" not in text


def test_a_limit_passed_while_waiting_for_the_connection_writes_nothing_even_later(applied):
    release, finished = threading.Event(), threading.Event()

    def slow_connection(fn, *a):
        release.wait(5)  # 接続を待っている
        try:
            return fn(object(), *a)
        finally:
            finished.set()
    out = gw.submit(REQ, Driver(slow_connection), time_limit=0.2)
    assert not out["ok"] and "unknown" not in out and "書いていない" in "".join(out["errors"])
    release.set()
    assert finished.wait(5) and applied == [], "上限の後で接続がつながっても、書かない"


def test_a_lost_connection_after_the_write_started_is_unknown(applied):
    def lost(fn, *a):
        fn(object(), *a)
        raise ServiceUnavailable("lost")
    out = gw.submit(REQ, Driver(lost), time_limit=10)
    assert not out["ok"] and out["unknown"] is True and "分からない" in "".join(out["errors"])
    assert "lost" not in "".join(out["errors"]), "DB の返した文を出さない"


def test_a_failure_before_the_write_started_is_raised_as_before(applied):
    def down(fn, *a):
        raise ServiceUnavailable("down")
    with pytest.raises(ServiceUnavailable):
        gw.submit(REQ, Driver(down), time_limit=10)
    assert applied == []


def test_a_rejected_write_is_not_unknown(monkeypatch):
    def reject(tx, plan):
        raise gw.Rejected(["止めた理由"])
    monkeypatch.setattr(gw, "_apply", reject)
    out = gw.submit(REQ, Driver(lambda fn, *a: fn(object(), *a)), time_limit=10)
    assert not out["ok"] and out["errors"] == ["止めた理由"] and "unknown" not in out


# ======== 後半：受付の道具を、MCPServer を通して呼ぶ ========

import asyncio  # noqa: E402
import inspect  # noqa: E402
import json  # noqa: E402

from mcp import Client  # noqa: E402

from nest import connections, egress, mcp_gate, org_candidates  # noqa: E402
from nest.gate import choice, provider_choice, window  # noqa: E402
from tests.test_org_link import FACTS, INV  # noqa: E402
from tests.test_provider_choice import C1, C2, CODE, LOC1, NAME, _b3, _proposal  # noqa: E402
from tests.test_submit_resource_down import Personal, Resource  # noqa: E402
from tests.test_window import CANCEL_DIALOG, CANCEL_LIST, WRITE, Screen  # noqa: E402

INV_NAME = "つばさ"
I1 = {"orgId": "ORG-01HPPPPPPPPPPPPPPPPPPPPPP5", "name": "つばさ（架空）", "kind": "DisabilityServiceOffice", "matchedBy": "name",
      "areas": ["架空市"], "address": "架空市架空町 1-1（架空）", "serviceTypes": ["生活介護"]}
I2 = dict(I1, orgId="ORG-01HPPPPPPPPPPPPPPPPPPPPPP6", name="つばさ第二（架空）", address=None, serviceTypes=[])
SECRET_WORDS = (C1["orgId"], C2["orgId"], C2["name"], I1["orgId"], I2["orgId"], I2["name"])


def call(name, args):
    """道具を MCPServer を通して呼ぶ。返り値 (誤りか, 返った文, 返った文を JSON として読んだもの)。"""
    async def go():
        async with Client(mcp_gate.server) as client:
            result = await client.call_tool(name, args)
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    is_error, text = asyncio.run(go())
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    return is_error, text, data


def pick(n):
    return (0, "PICK:%d. 行\n" % n, "")


@pytest.fixture
def world(monkeypatch):
    """偽の接続・偽のゲート・偽の窓。sent はゲートに届いた依頼、screen は窓、t は窓の時計"""
    state = {"sent": [], "limits": [], "personal": Personal(), "resource": Resource(), "found": [C1, C2], "truncated": False,
             "facts": dict(FACTS, quotes=["通っている「つばさ」の生活支援員から電話で聞き取った。"]), "t": 0.0, "gate": None,
             "asked": [], "by_name": None, "truncated_names": set(), "search_error": None}

    def fake_submit(req, driver, **kw):
        state["limits"].append(kw.get("time_limit"))
        if state["gate"]:
            return state["gate"]
        state["sent"].append(req)
        return {"ok": True, "errors": [], "ids": {n["ref"]: "%s-X" % n["ref"] for n in req["nodes"]}}

    def screen(*replies):
        state["screen"] = Screen(*replies)
        monkeypatch.setattr(window, "_real", state["screen"])
        return state["screen"]
    state["set_screen"] = screen
    screen()
    monkeypatch.setattr(connections, "driver", lambda side: state[side])
    monkeypatch.setattr(gw, "submit", fake_submit)
    def fake_candidates(driver, name, **kw):  # by_name があれば、名前ごとの候補（E-2）。asked は、引いた名前の並び
        state["asked"].append(name)
        if state["search_error"]:
            raise state["search_error"]
        found = state["by_name"].get(name, state["found"]) if state["by_name"] is not None else state["found"]
        cut = state["truncated_names"]
        return {"query": name, "candidates": list(found), "truncated": state["truncated"] or name in cut}
    monkeypatch.setattr(org_candidates, "for_involvement", fake_candidates)
    monkeypatch.setattr(mcp_gate.org_link, "_facts", lambda driver, code, inv: state["facts"])
    monkeypatch.setattr(window, "now", lambda: state["t"])
    monkeypatch.setattr(window, "POLL_SECONDS", 0)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    provider_choice.STORE.clear()
    provider_choice.ALIAS_STORE.clear()
    mcp_gate.org_link.STORE.clear()
    return state


def document_token(world):
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": _b3(), "proposal": _proposal()})
    assert not is_error and not out["ok"] and out["stage"] == "choice" and world["sent"] == []
    return out["providerChoice"]["choiceToken"], text, out


def involvement_token(world):
    world["found"] = [I1, I2]
    is_error, text, out = call("organization_candidates", {"code": CODE, "involvement_id": INV, "org_name_in_document": INV_NAME})
    assert not is_error and out["ok"] and world["sent"] == []
    return out["choiceToken"], text, out


# ---- 道具の形 ----

def test_the_tools_do_not_take_the_chosen_organization():
    assert list(inspect.signature(mcp_gate.choose_provider).parameters) == ["code", "choice_token"]
    assert list(inspect.signature(mcp_gate.link_organization).parameters) == ["code", "involvement_id", "choice_token"]
    tools = [n for n, f in inspect.getmembers(mcp_gate, inspect.isfunction) if f.__module__ == mcp_gate.__name__ and not n.startswith("_")]
    assert sorted(tools) == ["choose_person", "choose_provider", "link_organization", "organization_candidates", "provider_alias", "reject_reason",
                             "review_item", "staff_id", "submit_proposal", "withdraw_reason"], \
        "choice_result は作らない。足したのは provider_alias（E-2。台帳 G-154）と、review_item・reject_reason（L-エ。台帳 G-163）と、" \
        "withdraw_reason（取り消し。台帳 G-170）"


@pytest.mark.parametrize("tool", ["choose_provider", "link_organization"])
def test_the_descriptions_say_the_window_and_what_to_do_after_a_cut_off(tool):
    doc = getattr(mcp_gate, tool).__doc__
    for word in ("窓", "職員", "110 秒", "分からない", "未確定の一覧で確かめる", "確かめずに出し直さない", "選んだ機関を受け取らない"):
        assert word in doc, word
    for word in ("常に許可", "可否の画面"):
        assert word not in doc, "案 A の歯止めの文を残さない：" + word


# ---- 候補の中身は Claude に返さない ----

def test_a_document_returns_only_the_number_of_candidates(world):
    token, text, out = document_token(world)
    assert token and out["providerChoice"] == {"providerName": NAME, "candidateCount": 2, "choiceToken": token,
                                               "validSeconds": out["providerChoice"]["validSeconds"]}
    for word in SECRET_WORDS + (C1["name"], LOC1):
        assert word not in text, "候補の中身を返さない"
    assert "窓" in out["next"] and "choose_provider" in out["next"] and "未確定の一覧で確かめる" in out["next"]
    assert world["screen"].calls == [], "案を出しただけでは窓を出さない"


def test_the_candidates_of_an_involvement_return_only_the_number(world):
    token, text, out = involvement_token(world)
    assert token and out["candidateCount"] == 2 and "candidates" not in out
    for word in SECRET_WORDS + (I1["name"],):
        assert word not in text
    assert "窓" in out["next"] and "link_organization" in out["next"]


def test_an_own_record_with_a_named_involvement_returns_only_the_number(world):
    from tests.test_submit_resource_down import NAMED, ORIGINAL
    world["found"] = [I1, I2]
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": ORIGINAL, "proposal": NAMED})
    assert not is_error and out["ok"] and len(world["sent"]) == 1
    (item,) = out["orgChoices"]
    assert item["candidateCount"] == 2 and item["choiceToken"] and "candidates" not in item
    for word in SECRET_WORDS + (I1["name"],):
        assert word not in text


# ---- 提供元を窓で選ぶ ----

def test_choosing_in_both_windows_writes_the_document(world):
    token, _, _ = document_token(world)
    screen = world["set_screen"](pick(1), WRITE)
    is_error, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not is_error and out["ok"] and out["pending"] == 2 and len(world["sent"]) == 1
    assert world["limits"] == [window.WRITE_SECONDS], "書き込みは 10 秒まで"
    for word in (CODE, NAME, C1["name"], LOC1, "未確定", "窓で選んだ"):
        assert word in out["summary"], word
    assert C1["orgId"] not in text and C2["name"] not in text, "選んだ機関 ID と、選ばれなかった候補を返さない"
    list_call, confirm_call = screen.calls
    assert len(list_call) == 7 + 2 and C1["name"] in list_call[7] and LOC1 in list_call[7] and C2["name"] in list_call[8]
    assert CODE in list_call[4] and NAME in list_call[4]
    for word in (CODE, NAME, C1["name"], LOC1, "未確定"):
        assert word in confirm_call[4], word
    assert confirm_call[5:] == [window.CANCEL, provider_choice.WRITE_BUTTON]
    sent = json.dumps(world["sent"][0], ensure_ascii=False)
    assert "PROVIDED_BY" in sent and C1["orgId"] in sent and C2["orgId"] not in sent, "窓で選んだ機関が提供元になる"


def test_the_second_row_gives_the_second_organization(world):
    token, _, _ = document_token(world)
    world["set_screen"](pick(2), WRITE)
    _, _, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert out["ok"] and out["provider"]["name"] == C2["name"]
    assert C2["orgId"] in json.dumps(world["sent"][0], ensure_ascii=False) and C1["orgId"] not in json.dumps(world["sent"][0])


def test_one_candidate_still_goes_through_the_windows(world):
    world["found"] = [C1]
    token, _, out = document_token(world)
    assert out["providerChoice"]["candidateCount"] == 1
    screen = world["set_screen"](CANCEL_LIST)
    _, _, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and world["sent"] == [] and len(screen.calls) == 1, "候補が一つでも、窓で職員が決める"


@pytest.mark.parametrize("replies,kind", [((CANCEL_LIST,), "declined"), ((pick(1), CANCEL_DIALOG), "declined"),
                                          ((None,), "timeout"), ((pick(1), None), "timeout")],
                         ids=["選ばない", "確かめの窓でやめる", "一覧の窓で時間切れ", "確かめの窓で時間切れ"])
def test_not_choosing_or_running_out_of_time_writes_nothing(world, replies, kind):
    token, _, _ = document_token(world)
    screen = world["set_screen"](*replies)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        return 0.0 if ticks["n"] < 6 else 200.0
    if kind == "timeout":
        window.now = clock  # world の monkeypatch が元に戻す
    is_error, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not is_error and not out["ok"] and out["stage"] == "window" and out["window"] == kind
    assert world["sent"] == [] and out["pending"] == 0 and "何も入れていない" in out["summary"]
    assert "何も書いていない" in text
    if kind == "timeout":
        assert "時間切れ" in text and "もう一度出す" in text and screen.procs[-1].killed
    _, _, again = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not again["ok"] and world["sent"] == [], "印は一度だけ"


def test_a_choice_made_after_the_time_is_not_written(world):
    """窓では選べたが、書く直前に見ると、始めから 110 秒を過ぎている"""
    token, _, _ = document_token(world)
    world["set_screen"](pick(1), WRITE)
    ticks = {"n": 0}

    def clock():  # 窓の間は 100 秒、窓が閉じた後に 111 秒
        ticks["n"] += 1
        return 0.0 if ticks["n"] == 1 else 100.0 if len(world["screen"].replies) else 111.0
    window.now = clock
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and out["window"] == "timeout" and world["sent"] == [] and world["limits"] == []
    assert "時間切れ" in text


def test_a_write_whose_result_is_unknown_is_not_reported_as_unwritten(world):
    token, _, _ = document_token(world)
    world["set_screen"](pick(1), WRITE)
    world["gate"] = {"ok": False, "unknown": True, "errors": [gw.UNKNOWN % "時間の上限 10 秒を超えた"], "ids": {}}
    is_error, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not is_error and not out["ok"] and out["unknown"] is True
    assert "分からない" in out["summary"] and "未確定の一覧" in text and "出し直さない" in out["next"]
    assert "何も入れていない" not in text and "何も書いていない" not in text and "やり直す" not in out["summary"]


def test_a_window_that_cannot_be_shown_writes_nothing_and_does_not_fall_back(world):
    token, _, _ = document_token(world)
    world["set_screen"](FileNotFoundError("osascript"))
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and out["window"] == "unavailable" and world["sent"] == []
    assert "窓を出せない" in text and "管理者" in text and "会話で選ぶ形に戻さない" in out["next"]


def test_a_second_window_is_refused_while_one_is_open_and_the_token_is_kept(world):
    token, _, _ = document_token(world)
    world["set_screen"](pick(1), WRITE)
    assert window._OPEN.acquire(blocking=False)
    try:
        _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
        assert not out["ok"] and out["window"] == "busy" and world["sent"] == [] and world["screen"].calls == []
        assert "別の窓が開いている" in text
    finally:
        window._OPEN.release()
    _, _, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert out["ok"], "一つ目が閉じた後は、同じ印で出せる"


def test_a_row_that_cannot_be_told_apart_cannot_be_chosen(world):
    twin = dict(C1, orgId="ORG-01HPPPPPPPPPPPPPPPPPPPPPP9")
    world["found"] = [C1, twin, C2]
    token, _, out = document_token(world)
    assert out["providerChoice"]["candidateCount"] == 3
    screen = world["set_screen"](pick(1))
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and out["window"] == "refused" and world["sent"] == [] and "見分けられない" in text
    assert "選べない" in screen.calls[0][7] and "選べない" not in screen.calls[0][9]


def test_a_token_of_another_client_opens_no_window(world):
    token, _, _ = document_token(world)
    screen = world["set_screen"](pick(1), WRITE)
    _, _, out = call("choose_provider", {"code": "C-YYYYYY", "choice_token": token})
    assert not out["ok"] and world["sent"] == [] and screen.calls == []


def test_words_from_the_document_cannot_change_the_script(world):
    nasty = '区役所" & (do shell script "touch /tmp/nest-x") & "\n二行目'
    world["found"] = [dict(C1, name='名前 " と \\ と $(id)（架空）'), C2]
    is_error, _, out = call("submit_proposal", {"code": CODE, "original": _b3() + "\n提供元：" + nasty + "\n",
                                                "proposal": _proposal(providerName=nasty)})
    token = (out.get("providerChoice") or {}).get("choiceToken")
    if token is None:  # 入口の点検が、この名前を止めた（それでよい。窓は出ない）
        assert world["screen"].calls == []
        return
    screen = world["set_screen"](pick(1), WRITE)
    call("choose_provider", {"code": CODE, "choice_token": token})
    assert [c[:3] for c in screen.calls] == [[window.OSASCRIPT, "-e", window.LIST_SCRIPT], [window.OSASCRIPT, "-e", window.CONFIRM_SCRIPT]]


# ---- 関わりの機関を窓で選ぶ ----

def test_choosing_in_both_windows_links_the_involvement(world):
    token, _, _ = involvement_token(world)
    screen = world["set_screen"](pick(2), WRITE)
    is_error, text, out = call("link_organization", {"code": CODE, "involvement_id": INV, "choice_token": token})
    assert not is_error and out["ok"] and len(world["sent"]) == 1 and world["limits"] == [window.WRITE_SECONDS]
    assert I2["orgId"] in json.dumps(world["sent"][0]) and I1["orgId"] not in json.dumps(world["sent"][0])
    for word in (CODE, INV, INV_NAME, I2["name"], "窓で選んだ", "未確定"):
        assert word in out["summary"], word
    assert I2["orgId"] not in text and I1["name"] not in text
    assert INV in screen.calls[0][4] and INV_NAME in screen.calls[1][4] and I2["name"] in screen.calls[1][4]


@pytest.mark.parametrize("replies,kind", [((CANCEL_LIST,), "declined"), ((pick(1), CANCEL_DIALOG), "declined"), ((None,), "timeout")])
def test_not_choosing_leaves_the_involvement_without_an_organization(world, replies, kind):
    token, _, _ = involvement_token(world)
    world["set_screen"](*replies)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        return 0.0 if ticks["n"] < 6 else 200.0
    if kind == "timeout":
        window.now = clock
    _, text, out = call("link_organization", {"code": CODE, "involvement_id": INV, "choice_token": token})
    assert not out["ok"] and out["window"] == kind and world["sent"] == []
    assert "結んでいない" in out["summary"] and "何も書いていない" in text


def test_a_link_made_after_the_time_is_not_written(world):
    token, _, _ = involvement_token(world)
    world["set_screen"](pick(1), WRITE)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        return 0.0 if ticks["n"] == 1 else 100.0 if len(world["screen"].replies) else 111.0
    window.now = clock
    _, text, out = call("link_organization", {"code": CODE, "involvement_id": INV, "choice_token": token})
    assert not out["ok"] and out["window"] == "timeout" and world["sent"] == [] and "時間切れ" in text


def test_a_link_whose_result_is_unknown_is_not_reported_as_unwritten(world):
    token, _, _ = involvement_token(world)
    world["set_screen"](pick(1), WRITE)
    world["gate"] = {"ok": False, "unknown": True, "errors": [gw.UNKNOWN % "時間の上限 10 秒を超えた"], "ids": {}}
    _, text, out = call("link_organization", {"code": CODE, "involvement_id": INV, "choice_token": token})
    assert not out["ok"] and out["unknown"] is True and "分からない" in out["summary"] and "未確定の一覧" in text
    assert "結んでいない" not in text and "何も書いていない" not in text


def test_the_terminal_route_still_links_without_a_window_or_a_time_limit(world):
    """端末の道具（scripts/pseudonymize.py org）が使う org_link.link は、今までどおり"""
    world["found"] = [I1, I2]
    out = mcp_gate.org_link.link(world["personal"], world["resource"], STAFF, CODE, INV, INV_NAME, I1["orgId"])
    assert out["ok"] and world["limits"] == [None] and world["screen"].calls == []


# ---- 印が無いとき（2026-12-31 河原さん。台帳 G-152。受付が二組動いていると、印を出した組と別の組に届くことがある）----

def test_a_token_this_gate_does_not_hold_says_two_gates_and_to_start_over(world):
    """書面：印を出した組と別の組に届いたとき（その組の控えに印が無い）。窓を出さず、理由とやり直し方が届く"""
    token, _, _ = document_token(world)
    provider_choice.STORE.clear()  # 別の組の控えには、この印が無い
    screen = world["set_screen"](pick(1), WRITE)
    is_error, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not is_error and not out["ok"] and out["stage"] == "choice"
    assert world["sent"] == [] and screen.calls == [], "印が無いときは、窓を出さず、何も書かない"
    assert choice.MISSING in text and choice.TWO_GATES in text and "submit_proposal からやり直す" in text
    assert "何も入れていない" in out["summary"] and "submit_proposal からやり直す" in out["next"]
    assert token not in text, "返事に印を写さない"


def test_a_link_token_this_gate_does_not_hold_says_two_gates_and_to_pull_again(world):
    """関わり：記録はもう未確定で入っているので、submit_proposal からではなく、候補を引き直す"""
    token, _, _ = involvement_token(world)
    mcp_gate.org_link.STORE.clear()
    screen = world["set_screen"](pick(1), WRITE)
    is_error, text, out = call("link_organization", {"code": CODE, "involvement_id": INV, "choice_token": token})
    assert not is_error and not out["ok"] and world["sent"] == [] and screen.calls == []
    assert choice.MISSING in text and choice.TWO_GATES in text and "organization_candidates で候補を引き直す" in text
    assert "submit_proposal からやり直す" not in text, "記録はもう入っている。出し直させない"
    assert "organization_candidates" in out["next"] and token not in text


def test_a_used_token_gets_the_same_words(world):
    """使い切った印と、別の組の印は、受付からは見分けられない。同じ文が届く"""
    token, _, _ = document_token(world)
    world["set_screen"](CANCEL_LIST)
    call("choose_provider", {"code": CODE, "choice_token": token})
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and choice.MISSING in text and choice.TWO_GATES in text and world["sent"] == []


def test_the_words_for_two_gates_say_what_to_do_and_name_no_one():
    assert "二組" in choice.TWO_GATES and "管理者" in choice.TWO_GATES
    store = choice.Store()
    entry, reason = store.take("無い印", 0.0)
    assert entry is None and reason == choice.MISSING + "。" + choice.TWO_GATES
    token = store.issue({"code": CODE}, 0.0)
    entry, reason = store.take(token, choice.VALID_SECONDS + 1.0)  # この組が出した印で、時間が過ぎただけ
    assert entry is None and "有効な時間" in reason and choice.TWO_GATES not in reason, "時間切れは、二組のせいではない"


# ---- E-2：別の呼び名を、職員が受付の窓に打って候補を引き直す（2026-12-31 河原さん。台帳 G-154）----
# 呼び名は Claude を通らない。道具の引数に呼び名は無く、返事・理由・注意・次にすることのどこにも出ない

ALIAS = "しらさぎ区役所 生活保護担当"
DOC_NAME = "架空市しらさぎ区 保護課"


def typed(text):
    return (0, "TEXT:%s\n" % text, "")


def _doc(name=DOC_NAME):
    """B-3 の書面の、提供元の名前だけを替えたもの（架空）"""
    return _b3().replace(NAME, name)


def alias_token(world, names=None, cut=()):
    """原文の名前では候補が無い（cut にあれば、多すぎる）書面を出し、引き直しの印を受ける"""
    world["by_name"] = {DOC_NAME: [], ALIAS: [C1, C2]} if names is None else names
    world["truncated_names"] = set(cut)
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": _doc(), "proposal": _proposal(providerName=DOC_NAME)})
    assert not is_error and not out["ok"] and out["stage"] == "choice" and world["sent"] == []
    return (out.get("providerAlias") or {}).get("aliasToken"), text, out


def no_alias(text):
    for word in (ALIAS, "しらさぎ区役所", "生活保護担当"):
        assert word not in text, "打たれた呼び名を、Claude への返事に入れない：" + word


def test_the_alias_tool_takes_only_the_code_and_the_token():
    assert list(inspect.signature(mcp_gate.provider_alias).parameters) == ["code", "alias_token"], "呼び名を受ける引数が無い"
    assert list(inspect.signature(mcp_gate.submit_proposal).parameters) == ["code", "original", "proposal"], "メモや呼び名の引数を足さない"
    doc = mcp_gate.provider_alias.__doc__
    for word in ("窓", "職員", "110 秒", "呼び名を尋ねない", "受け取らない", "考えない", "providerName を書き換えて出し直さない", "返らない"):
        assert word in doc, word
    assert "providerName を書き換えて出し直さない" in mcp_gate.submit_proposal.__doc__


def test_no_candidates_gives_a_token_for_typing_another_name(world):
    token, text, out = alias_token(world)
    assert isinstance(token, str) and len(token) >= 20 and "providerChoice" not in out
    assert out["providerAlias"] == {"providerName": DOC_NAME, "aliasToken": token, "validSeconds": out["providerAlias"]["validSeconds"]}
    assert 0 < out["providerAlias"]["validSeconds"] <= 600
    assert any("候補が無い" in e for e in out["errors"]) and "何も入れていない" in out["summary"]
    for word in ("provider_alias", "窓", "尋ねない", "書き換えて出し直さない"):
        assert word in out["next"], word
    assert world["screen"].calls == [] and world["asked"] == [DOC_NAME], "案を出しただけでは窓を出さない"


def test_too_many_candidates_also_gives_the_token(world):
    token, text, out = alias_token(world, names={DOC_NAME: [C1, C2], ALIAS: [C1, C2]}, cut=(DOC_NAME,))
    assert token and "providerChoice" not in out and any("候補が多く" in e for e in out["errors"])
    assert "provider_alias" in out["next"]


def test_candidates_that_can_be_shown_give_no_alias_token(world):
    _, _, out = document_token(world)
    assert "providerAlias" not in out, "候補が出ているときは、今のまま窓で選ぶ"
    world["found"] = [C1, dict(C1, orgId=C2["orgId"])]
    is_error, text, out = call("submit_proposal", {"code": CODE, "original": _b3(), "proposal": _proposal()})
    assert out["providerChoice"]["choiceToken"] is None and "providerAlias" not in out, "どれも見分けられないときも、今のまま"


def test_the_typed_name_finds_the_candidates_and_never_reaches_claude(world):
    token, _, _ = alias_token(world)
    screen = world["set_screen"](typed(ALIAS))
    is_error, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert not is_error and not out["ok"] and out["stage"] == "choice" and world["sent"] == []
    assert world["asked"] == [DOC_NAME, ALIAS], "打たれた呼び名で引いた"
    ch = out["providerChoice"]
    assert ch["providerName"] == DOC_NAME and ch["candidateCount"] == 2 and ch["byAlias"] is True
    assert isinstance(ch["choiceToken"], str) and ch["choiceToken"] != token and "candidates" not in ch
    no_alias(text)
    for word in SECRET_WORDS + (C1["name"], LOC1):
        assert word not in text
    assert "choose_provider" in out["next"] and "窓" in out["next"]
    (argv,) = screen.calls
    assert argv[:3] == [window.OSASCRIPT, "-e", window.INPUT_SCRIPT] and argv[5:] == [window.CANCEL, provider_choice.SEARCH_BUTTON]
    assert CODE in argv[4] and DOC_NAME in argv[4] and "呼び名" in argv[4]


def test_choosing_after_the_typed_name_writes_and_both_windows_show_both_names(world):
    token, _, _ = alias_token(world)
    world["set_screen"](typed(ALIAS))
    _, _, out = call("provider_alias", {"code": CODE, "alias_token": token})
    screen = world["set_screen"](pick(1), WRITE)
    is_error, text, out = call("choose_provider", {"code": CODE, "choice_token": out["providerChoice"]["choiceToken"]})
    assert not is_error and out["ok"] and out["pending"] == 2 and len(world["sent"]) == 1, "書き込みが終わるところまで"
    assert world["limits"] == [window.WRITE_SECONDS]
    assert DOC_NAME in screen.calls[0][4] and ALIAS in screen.calls[0][4], "一覧の窓に、原文の名前と呼び名"
    assert DOC_NAME in screen.calls[1][4] and ALIAS in screen.calls[1][4], "確かめの窓にも、両方"
    assert "職員が打った呼び名" in screen.calls[1][4]
    assert out["provider"]["providerName"] == DOC_NAME and "呼び名で探した" in out["summary"]
    assert ALIAS not in text.replace(C1["name"], ""), "選ばれた機関の名前（公開の情報）のほかに、呼び名は出ない"
    record = [n for n in world["sent"][0]["nodes"] if n["label"] == "Record"][0]
    assert ALIAS not in json.dumps(record, ensure_ascii=False).replace(C1["name"], ""), "呼び名は、記録（Record）の項目には入れない（入るのは、提供元の線の searchedName。正典 v0.15）"


def test_a_document_found_by_its_own_name_shows_no_alias_line(world):
    token, _, _ = document_token(world)
    screen = world["set_screen"](pick(1), WRITE)
    _, _, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert out["ok"] and "呼び名" not in screen.calls[0][4] and "呼び名" not in screen.calls[1][4] and "呼び名で探した" not in out["summary"]


SAME = "架空市　しらさぎ区　保護課"  # 空白と全角半角だけが違う
BAD = [("", "empty"), ("   ", "empty"), ("γ", "short"), (DOC_NAME, "same"), (SAME, "same"), ("ｶｸｳ" * 30, "long"),
       ("呼び\u200b名のなまえ", "chars"), ("呼び\x07名のなまえ", "chars"),
       # 空白を除けば 60 字までだが、残す文字（前後の空白を除いたもの）は 60 字を超える。ゲートの searchedName の上限と同じ数え方で止める
       (" ".join(["架空"] * 30), "long"), ("架空　" * 29 + "架空", "long"), ("  " + "架 空" * 21 + "  ", "long")]


@pytest.mark.parametrize("text_in,kind", BAD, ids=[k + str(n) for n, (_, k) in enumerate(BAD)])
def test_a_name_that_cannot_be_used_is_not_searched_and_is_not_returned(world, text_in, kind):
    token, _, _ = alias_token(world)
    world["set_screen"](typed(text_in))
    is_error, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert not is_error and not out["ok"] and out["stage"] == "alias" and out["alias"] == kind
    assert world["asked"] == [DOC_NAME] and world["sent"] == [], "引かずに止まる"
    assert "providerChoice" not in out and "何も入れていない" in out["summary"] and "submit_proposal" in out["next"]
    if text_in.strip() and kind != "same":
        assert text_in not in text, "打たれた字は返さない"
    assert text.count(DOC_NAME) <= 3 and SAME not in text
    _, _, again = call("provider_alias", {"code": CODE, "alias_token": token})
    assert not again["ok"] and world["asked"] == [DOC_NAME], "引き直しの印は一度だけ"


@pytest.mark.parametrize("names,cut,word", [({DOC_NAME: [], ALIAS: []}, (), "候補が無い"),
                                            ({DOC_NAME: [], ALIAS: [C1, C2]}, (ALIAS,), "候補が多く"),
                                            ({DOC_NAME: [], ALIAS: [C1, dict(C1, orgId=C2["orgId"])]}, (), "見分けられない")],
                         ids=["呼び名でも無い", "呼び名でも多すぎる", "どれも見分けられない"])
def test_a_typed_name_that_gives_nothing_to_choose_stops_without_a_choice_token(world, names, cut, word):
    token, _, _ = alias_token(world, names=names)
    world["truncated_names"] = set(cut)
    world["set_screen"](typed(ALIAS))
    is_error, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert not is_error and not out["ok"] and world["sent"] == [] and word in text
    assert not (out.get("providerChoice") or {}).get("choiceToken") and "providerAlias" not in out
    no_alias(text)
    assert provider_choice.STORE == {} and "choose_provider" not in out["next"]


@pytest.mark.parametrize("reply,kind", [(CANCEL_DIALOG, "declined"), (None, "timeout"), (FileNotFoundError("osascript"), "unavailable")],
                         ids=["やめる", "時間切れ", "窓を出せない"])
def test_not_typing_searches_nothing_and_writes_nothing(world, reply, kind):
    token, _, _ = alias_token(world)
    screen = world["set_screen"](reply)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        return 0.0 if ticks["n"] < 4 else 200.0
    if kind == "timeout":
        window.now = clock  # world の monkeypatch が元に戻す
    is_error, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert not is_error and not out["ok"] and out["stage"] == "window" and out["window"] == kind
    assert world["asked"] == [DOC_NAME] and world["sent"] == [] and "何も書いていない" in text
    if kind == "timeout":
        assert screen.procs[-1].killed
    if kind == "unavailable":
        assert "会話で" in out["next"] and "管理者" in text


def test_the_alias_window_is_refused_while_one_is_open_and_the_token_is_kept(world):
    token, _, _ = alias_token(world)
    world["set_screen"](typed(ALIAS))
    assert window._OPEN.acquire(blocking=False)
    try:
        _, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
        assert not out["ok"] and out["window"] == "busy" and world["screen"].calls == [] and "別の窓が開いている" in text
    finally:
        window._OPEN.release()
    _, _, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert out["providerChoice"]["choiceToken"], "一つ目が閉じた後は、同じ印で出せる"


def test_the_two_kinds_of_token_do_not_stand_in_for_each_other(world):
    choice_token, _, _ = document_token(world)
    screen = world["set_screen"](typed(ALIAS), pick(1), WRITE)
    _, text, out = call("provider_alias", {"code": CODE, "alias_token": choice_token})
    # 呼び名を打つ窓の印の呼び名は「引き直しの印」（2027-01-01 河原さん。台帳 G-165・G-167）
    assert not out["ok"] and screen.calls == [] and choice.TWO_GATES in text
    assert choice.MISSING.replace("候補の印", "引き直しの印", 1) in text and "候補の印" not in text
    token, _, _ = alias_token(world)
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and screen.calls == [] and world["sent"] == [] and choice.MISSING in text
    _, _, out = call("provider_alias", {"code": "C-YYYYYY", "alias_token": token})
    assert not out["ok"] and screen.calls == [], "別の本人の印では、窓を出さない"


@pytest.mark.parametrize("error", [RuntimeError("知らない誤り：%s" % ALIAS), ValueError("名前「%s」は引けない" % ALIAS),
                                   KeyError(ALIAS)], ids=["知らない例外", "引けない名前", "別の例外"])
def test_an_error_while_searching_does_not_carry_the_typed_name(world, error):
    token, _, _ = alias_token(world)
    world["set_screen"](typed(ALIAS))
    world["search_error"] = error
    is_error, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    no_alias(text)
    assert world["sent"] == []
    if isinstance(error, ValueError):
        assert not is_error and not out["ok"] and out["alias"] == "unusable"
    else:
        assert is_error and text.strip() == "Error executing tool provider_alias", "知らない例外の文は、外に出さない"


def _by_alias(world):
    token, _, _ = alias_token(world)
    world["set_screen"](typed(ALIAS))
    _, _, out = call("provider_alias", {"code": CODE, "alias_token": token})
    return out["providerChoice"]["choiceToken"]


def test_a_choice_by_alias_made_after_the_time_is_not_written(world):
    token = _by_alias(world)
    world["set_screen"](pick(1), WRITE)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        return 0.0 if ticks["n"] == 1 else 100.0 if len(world["screen"].replies) else 111.0
    window.now = clock
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and out["window"] == "timeout" and world["sent"] == [] and "時間切れ" in text
    no_alias(text)


def test_a_choice_by_alias_is_refused_while_a_window_is_open_and_the_token_is_kept(world):
    token = _by_alias(world)
    world["set_screen"](pick(1), WRITE)
    assert window._OPEN.acquire(blocking=False)
    try:
        _, _, out = call("choose_provider", {"code": CODE, "choice_token": token})
        assert not out["ok"] and out["window"] == "busy" and world["sent"] == []
    finally:
        window._OPEN.release()
    _, _, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert out["ok"] and len(world["sent"]) == 1


@pytest.mark.parametrize("when", ["窓の前", "窓の間"])
def test_a_choice_by_alias_stops_when_the_same_quote_is_already_in(world, monkeypatch, when):
    """書く直前の点検（同じ書面の同じ引用）は、呼び名で引いた印でも同じように働く"""
    token = _by_alias(world)
    screen = world["set_screen"](pick(1), WRITE)
    seen = {"n": 0}

    def same(driver, client_id, original, proposal):
        seen["n"] += 1
        hit = when == "窓の前" or seen["n"] >= 2
        return (["同じ書面の、同じ引用の記録がすでに入っている。何も書いていない"], []) if hit else ([], [])
    monkeypatch.setattr(provider_choice, "same_document", same)
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert not out["ok"] and out["stage"] == "duplicate" and world["sent"] == []
    assert len(screen.calls) == (0 if when == "窓の前" else 2)
    no_alias(text)


def test_the_alias_step_also_stops_when_the_same_quote_is_already_in(world, monkeypatch):
    token, _, _ = alias_token(world)
    screen = world["set_screen"](typed(ALIAS))
    monkeypatch.setattr(provider_choice, "same_document", lambda *a: (["同じ書面の、同じ引用の記録がすでに入っている。何も書いていない"], []))
    _, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert not out["ok"] and out["stage"] == "duplicate" and screen.calls == [] and world["asked"] == [DOC_NAME]


def test_the_skill_tells_claude_not_to_take_or_make_another_name():
    skill = (REPO / "claude-skills" / "narrative-extractor" / "SKILL.md").read_text(encoding="utf-8").replace("`", "")
    for word in ("provider_alias", "呼び名を尋ねない", "providerName を書き換えて出し直さない", "窓に打って"):
        assert word in skill, word


# ---- 正典 v0.15：原文の名前と呼び名を、提供元の線に残す（2026-12-31 河原さん。台帳 G-155・G-156）----

def _provided(world):
    return [r for r in world["sent"][0]["relationships"] if r["type"] == "PROVIDED_BY"]


def test_the_typed_name_is_kept_on_the_line_and_still_never_reaches_claude(world):
    token, _, _ = alias_token(world)
    world["set_screen"](typed("  %s　" % ALIAS))  # 前後に空白（半角・全角）
    _, _, out = call("provider_alias", {"code": CODE, "alias_token": token})
    world["set_screen"](pick(1), WRITE)
    is_error, text, out = call("choose_provider", {"code": CODE, "choice_token": out["providerChoice"]["choiceToken"]})
    assert not is_error and out["ok"]
    lines = _provided(world)
    assert lines and all(r["properties"] == {"nameInDocument": DOC_NAME, "searchedName": ALIAS} for r in lines), \
        "原文の名前は案のまま、呼び名は前後の空白を除いたもの"
    assert ALIAS not in text.replace(C1["name"], ""), "記録には残すが、Claude への返事には入れない"
    assert "searchedName" not in text and "nameInDocument" not in text
    assert "記録に残した" in out["summary"] and "残していない" not in text


def test_a_document_found_by_its_own_name_keeps_only_the_written_name(world):
    token, _, _ = document_token(world)
    world["set_screen"](pick(1), WRITE)
    _, text, out = call("choose_provider", {"code": CODE, "choice_token": token})
    assert out["ok"] and all(r["properties"] == {"nameInDocument": NAME} for r in _provided(world))


def test_the_typing_window_says_the_name_is_kept_and_what_not_to_type(world):
    token, _, _ = alias_token(world)
    screen = world["set_screen"](typed(ALIAS))
    call("provider_alias", {"code": CODE, "alias_token": token})
    prompt = screen.calls[0][4]
    for word in ("記録に残ります", "承認する人が確かめられるよう", "Claude には渡りません", "機関の名前だけ", "人の名前や事情は書かないで"):
        assert word in prompt, word
    assert "残りません" not in prompt


def test_nothing_in_the_gate_says_the_typed_name_is_not_kept():
    for path in (REPO / "nest" / "mcp_gate.py", REPO / "nest" / "gate" / "provider_choice.py", REPO / "nest" / "gate" / "window.py"):
        text = path.read_text(encoding="utf-8")
        for word in ("記録にも残りません", "記録に残していない", "DB にもファイルにも残さない", "記録にも入れない"):
            assert word not in text, "%s に「%s」が残っている" % (path.name, word)


# ---- 呼び名の上限の数え方を、窓の点検とゲートでそろえる（2026-12-31 河原さん。台帳 G-158） ----

def test_a_name_the_window_lets_through_always_passes_the_gates_length_rule():
    """窓の点検を通った呼び名は、残す文字（前後の空白を除いたもの）がゲートの上限（searchedName）を超えない。
    超えるものは、候補を引く前に窓の点検で止まる（機関を選んだ後にゲートで止まらない）"""
    from nest.gate import validate as gv
    assert provider_choice.ALIAS_MAX == gv.SEARCHED_NAME_MAX == 60
    edge = "架" * 60
    cases = [edge, "  " + edge + "　", "架 空" * 20, "架 空" * 20 + "架", " ".join(["架空"] * 30), "架空" * 30 + "あ",
             "架　空　" * 15, "ｶｸｳ" * 20, "㈱" * 20, "㈱" * 21, "a b " * 15, "a b " * 15 + "c"]
    kept_long = passed = 0
    for text in cases:
        kept = text.strip()
        problem = provider_choice.alias_problem(text, DOC_NAME)
        if problem is None:
            passed += 1
            assert len(kept) <= gv.SEARCHED_NAME_MAX, "窓を通った呼び名が、ゲートの上限を超える（%d 字）" % len(kept)
        if len(kept) > gv.SEARCHED_NAME_MAX:
            kept_long += 1
            assert problem == "long", "残す文字が %d 字なのに、窓の点検が止めない" % len(kept)
    assert passed >= 4 and kept_long >= 4, "通る場面と止まる場面の両方を見ている"


@pytest.mark.parametrize("text_in", ["架" * 60, "  " + "架" * 60 + "　", "架 空" * 20], ids=["60 字", "前後に空白", "間に空白で 60 字"])
def test_a_name_of_exactly_the_limit_goes_all_the_way_to_the_write(world, text_in):
    """上限ちょうどの呼び名は、窓を通り、機関を選んだ後のゲートの点検も通って、線に残る"""
    from nest.gate import validate as gv
    token, _, _ = alias_token(world, names={DOC_NAME: [], text_in.strip(): [C1]})
    world["set_screen"](typed(text_in))
    _, text, out = call("provider_alias", {"code": CODE, "alias_token": token})
    assert "providerChoice" in out and "alias" not in out, "窓の点検を通り、候補が引けた（止まった種類：%s）" % out.get("alias")
    world["set_screen"](pick(1), WRITE)
    _, _, done = call("choose_provider", {"code": CODE, "choice_token": out["providerChoice"]["choiceToken"]})
    assert done["ok"], done.get("stage")
    (line,) = [r for r in world["sent"][0]["relationships"] if r["type"] == "PROVIDED_BY"]
    assert line["properties"]["searchedName"] == text_in.strip() and len(text_in.strip()) == 60
    assert gv.validate(world["sent"][0])["ok"]
