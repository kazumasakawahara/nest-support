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

import pytest
from neo4j.exceptions import ServiceUnavailable

from nest.gate import org_link
from nest.gate import write as gw

STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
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
             "facts": dict(FACTS, quotes=["通っている「つばさ」の生活支援員から電話で聞き取った。"]), "t": 0.0, "gate": None}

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
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda driver, name, **kw: {"query": name, "candidates": list(state["found"]), "truncated": state["truncated"]})
    monkeypatch.setattr(mcp_gate.org_link, "_facts", lambda driver, code, inv: state["facts"])
    monkeypatch.setattr(window, "now", lambda: state["t"])
    monkeypatch.setattr(window, "POLL_SECONDS", 0)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    provider_choice.STORE.clear()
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
    assert sorted(tools) == ["choose_provider", "link_organization", "organization_candidates", "staff_id", "submit_proposal"], \
        "道具は増やさない（choice_result は作らない）"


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
