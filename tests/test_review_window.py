"""L-エ：承認・差し戻しを、受付が Mac に出す窓で行う（2027-01-01 河原さん。台帳 G-161〜G-163）。DB を使わない。本物の窓は出さない。

前半：分け方（review_window.split）と、何枚かの窓の部品（window.pages）。
後半：受付の道具 review_item・reject_reason を、MCPServer を通して呼び（mcp の Client を同じプロセスでつなぐ）、返った文を見る。

河原さんの決定：
- 窓に出す中身（事実の文・引用・人や機関の名前）と差し戻しの理由は、Claude に返さない
- 長い中身は何枚かの窓に分けて全部見せる。途中の窓は「やめる」「次へ」、既定は「やめる」、題に「2/3 枚目」。承認・差し戻しは最後の一枚だけ
- 分けたものをつなぐと、元の文と一字も違わない。「。」の直後の閉じ括弧と【…】の印は前の枚に付ける。合成の字や絵文字の途中で切らない
- 「次へ」の時に残りが 60 秒未満なら、次を出さずに続きの印を返す。時間切れのときも、「次へ」を押した所までの印を返す
  （一枚も送っていなければ、今までどおり時間切れ）。「やめる」・⌘Q では印を返さない
- 印はメモリの中だけ・一回・300 秒。受付が終わったら使えない。途中で対象（窓に出す中身の全部）が変わっていたら初めから
- 根拠の記録が未確定なら、窓を出さずに「先に REC-… を確かめる」。根拠がすべて差し戻し済みなら、承認のボタンの無い窓
- 差し戻しの理由は必須（200 字まで）。理由を打つ窓は、既定のボタンを指定しない
"""
import asyncio
import json
import threading

import pytest
from mcp import Client

from nest import connections, egress, mcp_gate
from nest.gate import approve as ap
from nest.gate import choice, review_window as rw, window
from tests.test_window import CANCEL_DIALOG, Screen

STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
CODE = "C-7K3M9Q"
OTHER = "C-2B4D6F"
REC = "REC-01AAAAAAAAAAAAAAAAAAAAAAAA"
NGA = "NGA-01BBBBBBBBBBBBBBBBBBBBBBBB"
NEXT = (0, "WRITE\n", "")      # 途中の窓の「次へ」（確かめの窓と同じ命令の文）
APPROVE = (0, "APPROVE\n", "")
REJECT = (0, "REJECT\n", "")
CANCEL = (0, "CANCEL\n", "")
OPEN = None                    # 閉じない窓（時間切れまで開いたまま）


def typed(text):
    return (0, "TEXT:%s\n" % text, "")


# ======== 前半：分け方 ========

SAMPLES = [
    "短い文。",
    "あ" * 599 + "。" + "い" * 10,                          # ちょうど上限で文が終わる
    "あ" * 600 + "。" + "い" * 10,                          # 上限より一字長い所で文が終わる
    "あ" * 1500,                                            # 切れ目が無い
    ("卵は食べさせない（母の話）。【伝聞】\n" * 60),         # 印と改行
    "本人は「大丈夫。」と言った。" * 80,                     # 「。」の直後の閉じ括弧
    "か\u3099" * 700,                                       # 合成の字（濁点が別の字）
    "👨‍👩‍👧‍👦" * 200 + "🇯🇵" * 300 + "👍🏽" * 300,        # つないだ絵文字・国旗・肌の色
    "",
]


@pytest.mark.parametrize("text", SAMPLES)
def test_the_pieces_put_together_are_the_original_to_the_letter(text):
    pages = rw.split(text)
    assert "".join(pages) == text, "足さない・削らない・並べ替えない"
    assert all(len(p) <= rw.PAGE_CHARS for p in pages) and all(pages) or text == ""
    assert len(pages) >= 1


def test_the_size_of_a_page_is_six_hundred_letters():
    assert rw.PAGE_CHARS == 600
    assert len(rw.split("あ" * 600)) == 1 and len(rw.split("あ" * 601)) == 2, "ちょうど上限は一枚。一字長ければ二枚"


def test_a_page_ends_at_the_end_of_a_sentence_when_there_is_one():
    text = "あ" * 400 + "。" + "い" * 400 + "。"
    first, second = rw.split(text)
    assert first == "あ" * 400 + "。" and second == "い" * 400 + "。"


@pytest.mark.parametrize("tail", ["）", "」", "』", "】", "）」", "【推測】", "）【伝聞】", "」【本人の話】【推測】"])
def test_what_closes_a_sentence_stays_on_the_page_of_the_sentence(tail):
    """「。」の直後の閉じ括弧と【…】の印は、前の枚に付く。次の枚の頭に来ない"""
    for lead in range(590, 601):  # 切れ目が、上限の前後のどこに来ても
        text = "あ" * lead + "。" + tail + "い" * 300
        pages = rw.split(text)
        assert "".join(pages) == text
        for page in pages[1:]:
            assert page[0] not in rw.CLOSERS + "。、", (lead, tail, page[:5])
            assert not page.startswith("【"), (lead, tail, page[:8])


def test_a_combined_letter_or_an_emoji_is_not_cut_in_the_middle():
    for unit in ("か\u3099", "👨‍👩‍👧‍👦", "🇯🇵", "👍🏽", "✌\ufe0f"):
        for lead in range(0, len(unit) + 1):
            text = "あ" * (600 - lead) + unit * 50
            pages = rw.split(text)
            assert "".join(pages) == text
            for page in pages:
                rest = page.replace(unit, "").replace("あ", "")
                assert rest == "", "途中で切れたかけらが残らない：%r" % (rest[:6],)


# ======== 前半：何枚かの窓の部品 ========

def _pages(screen, texts, clock=lambda: 0.0, deadline=110.0, **kw):
    return window.pages("題", texts, deadline, clock=clock, spawn=screen, **kw)


def test_one_page_shows_the_three_buttons_and_return_alone_decides_nothing():
    screen = Screen(APPROVE)
    assert _pages(screen, ["中身"]) == {"kind": "approve"}
    (argv,) = screen.calls
    assert argv[2] == window.DECIDE_SCRIPT and argv[3:] == ["題", "中身", "やめる", "差し戻す", "承認する"]
    assert "default button 1" in window.DECIDE_SCRIPT and "cancel button 1" in window.DECIDE_SCRIPT, "既定のボタンは一つ目（やめる）"


def test_the_middle_pages_have_only_stop_and_next_and_the_last_alone_decides():
    screen = Screen(NEXT, NEXT, REJECT)
    assert _pages(screen, ["一", "二", "三"]) == {"kind": "reject"}
    first, second, last = screen.calls
    for argv, n in ((first, 1), (second, 2)):
        assert argv[2] == window.CONFIRM_SCRIPT and argv[5:] == ["やめる", "次へ"], "途中の窓に承認・差し戻しのボタンは無い"
        assert argv[3] == "題　%d/3 枚目" % n
    assert last[2] == window.DECIDE_SCRIPT and last[3] == "題　3/3 枚目"
    assert "default button 1" in window.CONFIRM_SCRIPT and "cancel button 1" in window.CONFIRM_SCRIPT, "途中の窓の既定も「やめる」"


def test_the_words_are_arguments_and_never_part_of_the_script():
    nasty = ['名前に " と \' と \\ がある', '一行目\n二行目', '" & (do shell script "touch /tmp/x") & "', "$(touch /tmp/y) `id`"]
    screen = Screen(NEXT, NEXT, NEXT, APPROVE)
    _pages(screen, nasty)
    for argv, text in zip(screen.calls, nasty):
        assert argv[4] == text and argv[2] in (window.CONFIRM_SCRIPT, window.DECIDE_SCRIPT)
        assert text not in argv[2]


@pytest.mark.parametrize("replies, at", [((CANCEL,), 0), ((CANCEL_DIALOG,), 0), ((NEXT, CANCEL), 1), ((NEXT, NEXT, CANCEL), 2),
                                         ((NEXT, NEXT, CANCEL_DIALOG), 2)])
def test_stopping_on_any_page_decides_nothing_and_leaves_no_place_to_go_on_from(replies, at):
    out = _pages(Screen(*replies), ["一", "二", "三"])
    assert out == {"kind": "declined"}, "「やめる」では、続きの印のもと（seen）を返さない"


def test_without_the_approve_button_the_last_page_offers_only_stop_and_reject():
    screen = Screen(NEXT, (0, "WRITE\n", ""))
    assert _pages(screen, ["一", "二"], can_approve=False) == {"kind": "reject"}
    last = screen.calls[-1]
    assert last[2] == window.CONFIRM_SCRIPT and last[5:] == ["やめる", "差し戻す"] and "承認する" not in last


def test_an_approve_answer_is_not_taken_when_there_is_no_approve_button():
    assert _pages(Screen(APPROVE), ["一"], can_approve=False) == {"kind": "declined"}


@pytest.mark.parametrize("left, kind", [(60.0, "next"), (59.9, "more"), (0.5, "more"), (61.0, "next")])
def test_sixty_seconds_left_is_the_line_for_showing_the_next_page(left, kind):
    """「次へ」の時の残りが 60 秒より少なければ、次の一枚を出さない"""
    assert window.RESERVE_SECONDS == 60
    screen = Screen(NEXT, APPROVE)
    out = _pages(screen, ["一", "二"], clock=lambda: 110.0 - left)
    if kind == "more":
        assert out == {"kind": "more", "seen": 1} and len(screen.calls) == 1
    else:
        assert out == {"kind": "approve"} and len(screen.calls) == 2


def test_the_last_page_is_shown_even_with_little_time_when_nothing_follows_it():
    assert _pages(Screen(APPROVE), ["一"], clock=lambda: 100.0) == {"kind": "approve"}


def test_running_out_of_time_tells_how_far_next_was_pressed():
    t = {"now": 0.0}

    class Late(Screen):
        def __call__(self, argv):
            proc = super().__call__(argv)
            if len(self.calls) == 3:
                t["now"] = 200.0  # 三枚目が開いている間に時間が過ぎる
            return proc
    screen = Late(NEXT, NEXT, OPEN)
    out = window.pages("題", ["一", "二", "三", "四"], 500.0, clock=lambda: t["now"] if t["now"] < 200 else 600.0, spawn=screen, reserve=0)
    assert out == {"kind": "timeout", "seen": 2}
    assert screen.procs[-1].killed, "開いていた窓は閉じる"


def test_going_on_starts_from_the_page_after_the_last_next():
    screen = Screen(NEXT, APPROVE)
    assert _pages(screen, ["一", "二", "三"], start=1) == {"kind": "approve"}
    assert [argv[4] for argv in screen.calls] == ["二", "三"] and screen.calls[0][3] == "題　2/3 枚目"


def test_a_second_window_is_not_opened_while_one_is_open():
    gate, inside = threading.Event(), threading.Event()

    class Slow(Screen):
        def __call__(self, argv):
            inside.set()
            gate.wait(5)
            return super().__call__(argv)
    box = {}
    worker = threading.Thread(target=lambda: box.update(out=_pages(Slow(APPROVE), ["一"])))
    worker.start()
    assert inside.wait(5)
    assert _pages(Screen(APPROVE), ["一"]) == {"kind": "busy"}
    gate.set()
    worker.join(5)
    assert box["out"] == {"kind": "approve"}


def test_a_window_that_cannot_be_shown_gives_a_reason_without_the_words():
    out = _pages(Screen(OSError("中身の文")), ["秘密の中身"])
    assert out["kind"] == "unavailable" and "秘密の中身" not in out["reason"] and "中身の文" not in out["reason"]


# ======== 後半：受付の道具を、MCPServer を通して呼ぶ ========

FACT = "卵を食べさせない（架空の禁忌の文）"
QUOTE = "母は「卵は絶対にだめ」と話した（架空の引用）"
PERSON_NAME = "架空 花子"
ORG_NAME = "架空市しらさぎ区役所 生活保護担当（架空）"
REASON = "別の人の書面だった（架空の理由）"
SECRETS = (FACT, QUOTE, PERSON_NAME, ORG_NAME, REASON, "卵", "花子", "しらさぎ", "別の人")
SHORT = "%s\n  根拠の引用：%s\n  提供元：%s\n  話した人：%s" % (FACT, QUOTE, ORG_NAME, PERSON_NAME)
LONG = SHORT + "\n" + "".join("引用の続き %03d。母はこう話した（架空）。\n" % n for n in range(120))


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


class _Driver:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def found_of(text, evidence=(None, [], None), code=None, target_id=None):
    """窓に出すものの一式（rw._found と同じ形）。text は分ける元の文。頭の行・末尾の ID の行・繰り返しの行は枚ごとに付く"""
    return {"text": rw._with_note(text, evidence), "head": "%s の未確定を確かめる（1 件）" % (code or CODE),
            "foot": "（対象の ID：%s）" % (target_id or REC), "recap": "確かめているもの：記録（聞き取り）", "evidence": evidence}


@pytest.fixture
def world(monkeypatch):
    """偽の接続・偽の中身・偽の承認・偽の窓。approved・rejected はゲートに届いた承認・差し戻し、loads は中身を読んだ回数"""
    state = {"text": SHORT, "evidence": (None, [], None), "errors": None, "approved": [], "rejected": [], "loads": 0, "t": 0.0,
             "gate": None, "dependents": [], "codes": {REC: CODE, NGA: CODE}}

    def fake_load(driver, code, label, target_id, open_resource=None):
        state["loads"] += 1
        if state["errors"]:
            return {"errors": list(state["errors"])}
        if state["codes"].get(target_id) != code:
            return {"errors": ["%s %s は、本人 %s の未確定に無い。何も書いていない" % (label, target_id, code)]}
        return found_of(state["text"], state["evidence"], code, target_id)

    def fake_approve(driver, staff, target, request_id, **kw):
        if state["gate"]:
            return state["gate"]()
        state["approved"].append((staff, target))
        return {"ok": True, "errors": [], "selfApproval": True, "relations": [], "shown": [{"quote": QUOTE}]}

    def fake_reject(driver, staff, target, request_id, reason=None, **kw):
        if state["gate"]:
            return state["gate"]()
        state["rejected"].append((staff, target, reason))
        return {"ok": True, "errors": [], "relations": [], "dependents": list(state["dependents"]), "shown": [{"quote": QUOTE}]}

    def screen(*replies):
        state["screen"] = Screen(*replies)
        monkeypatch.setattr(window, "_real", state["screen"])
        return state["screen"]
    state["set_screen"] = screen
    screen()
    monkeypatch.setattr(rw, "load", fake_load)
    monkeypatch.setattr(ap, "approve", fake_approve)
    monkeypatch.setattr(ap, "reject", fake_reject)
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: _Driver())
    monkeypatch.setattr(mcp_gate.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setattr(window, "now", lambda: state["t"])
    monkeypatch.setattr(window, "POLL_SECONDS", 0)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    rw.STORE.clear()
    rw.REJECT_STORE.clear()
    return state


def no_secret(text):
    for word in SECRETS:
        assert word not in text, "窓に出す中身・理由が返事にある：%s" % word


def untouched(world):
    assert world["approved"] == [] and world["rejected"] == []


def review(target=REC, code=CODE, token=None):
    args = {"code": code, "target_id": target}
    if token is not None:
        args["continue_token"] = token
    return call("review_item", args)


# ---- 道具の形 ----

def test_the_tools_take_no_decision_and_no_reason():
    import inspect
    assert list(inspect.signature(mcp_gate.review_item).parameters) == ["code", "target_id", "continue_token"]
    assert inspect.signature(mcp_gate.review_item).parameters["continue_token"].default == ""
    assert list(inspect.signature(mcp_gate.reject_reason).parameters) == ["code", "reject_token"], "理由を引数で受けない"

    async def go():
        async with Client(mcp_gate.server) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    tools = asyncio.run(go())
    for name in ("review_item", "reject_reason"):
        for word in ("窓", "職員", "110 秒", "分からない", "未確定の一覧"):
            assert word in tools[name], (name, word)
    assert "会話で理由を尋ねない" in tools["reject_reason"]
    assert "まとめて承認する道具は無い" in tools["review_item"]


# ---- 承認 ----

def test_approving_in_the_window_approves_once_and_returns_only_the_id_and_the_result(world):
    world["set_screen"](APPROVE)
    is_error, text, out = review()
    assert not is_error and out["ok"] and out["decision"] == "approved"
    assert world["approved"] == [(STAFF, {"label": "Record", "id": REC})] and world["rejected"] == []
    assert out["target"] == {"label": "Record", "id": REC} and out["code"] == CODE and out["selfApproval"] is True
    assert REC in out["summary"] and "承認した" in out["summary"]
    no_secret(text)
    (argv,) = world["screen"].calls
    assert SHORT in argv[4] and CODE in argv[4], "窓には中身の全部が出る"
    assert argv[5:] == ["やめる", "差し戻す", "承認する"]


@pytest.mark.parametrize("replies, kind", [((CANCEL,), "declined"), ((CANCEL_DIALOG,), "declined"), ((OSError("x"),), "unavailable")])
def test_stopping_or_no_window_writes_nothing(world, replies, kind):
    world["set_screen"](*replies)
    is_error, text, out = review()
    assert not is_error and not out["ok"] and out["window"] == kind and out["decision"] is None
    untouched(world)
    assert "何も書いていない" in "".join(out["errors"]) and "continueToken" not in out and "rejectToken" not in out
    assert len(rw.STORE) == 0 and len(rw.REJECT_STORE) == 0, "「やめる」では印を作らない"
    no_secret(text)
    if kind == "unavailable":
        assert "会話で承認・差し戻しを受ける形に戻さない" in out["next"]


def test_one_page_that_runs_out_of_time_is_a_plain_timeout_with_no_token(world):
    world["set_screen"](OPEN)
    clock = iter([0.0, 0.0, 0.0] + [200.0] * 50)
    world_t = lambda: next(clock)  # noqa: E731
    import nest.gate.window as w
    w.now = world_t
    try:
        is_error, text, out = review()
    finally:
        w.now = lambda: world["t"]
    assert not out["ok"] and out["window"] == "timeout" and "continueToken" not in out and len(rw.STORE) == 0
    untouched(world)


def test_a_decision_made_after_the_time_is_not_written(world):
    screen = world["set_screen"](APPROVE)

    class Late(Screen):
        pass
    original = screen.__call__

    def late(argv):
        proc = original(argv)
        world["t"] = 500.0  # 押した時には、もう時間が過ぎている
        return proc
    world["screen"] = late
    window._real = late
    is_error, text, out = review()
    assert not out["ok"] and out["window"] == "timeout"
    untouched(world)


def test_a_second_window_is_refused_while_one_is_open(world):
    assert window._OPEN.acquire(blocking=False)
    try:
        is_error, text, out = review()
    finally:
        window._OPEN.release()
    assert not out["ok"] and out["window"] == "busy" and "別の窓" in out["next"]
    untouched(world)


def test_a_write_whose_result_is_unknown_is_not_reported_as_unwritten(world):
    world["set_screen"](APPROVE)
    world["gate"] = lambda: (_ for _ in ()).throw(RuntimeError("DB の返した文 " + QUOTE))
    is_error, text, out = review()
    assert not out["ok"] and out["unknown"] is True
    assert "分からない" in "".join(out["errors"]) and "未確定の一覧" in out["next"]
    assert "書いていない" not in "".join(out["errors"]) and "DB の返した文" not in text
    no_secret(text)


def test_a_write_that_does_not_return_in_time_is_unknown(world, monkeypatch):
    hold = threading.Event()
    world["set_screen"](APPROVE)
    world["gate"] = lambda: hold.wait(5)
    monkeypatch.setattr(window, "WRITE_SECONDS", 0.2)
    monkeypatch.setattr(rw._within, "__defaults__", (0.2,))
    try:
        is_error, text, out = review()
    finally:
        hold.set()
    assert not out["ok"] and out["unknown"] is True


def test_what_the_gate_stops_is_returned_without_the_words(world):
    world["set_screen"](APPROVE)
    world["gate"] = lambda: {"ok": False, "errors": ["Record %s は Pending でない（Active）" % REC]}
    is_error, text, out = review()
    assert not out["ok"] and "unknown" not in out and "Pending でない" in "".join(out["errors"])
    no_secret(text)


# ---- 窓を出す前の点検 ----

@pytest.mark.parametrize("code, target, word", [
    ("C-123", REC, "仮名"), (CODE, "XYZ-1", "ID の形"), (CODE, "STF-01AAAAAAAAAAAAAAAAAAAAAAAA", "ID の形"),
    (CODE, "AUD-01AAAAAAAAAAAAAAAAAAAAAAAA", "ID の形")])
def test_a_wrong_code_or_id_opens_no_window_and_reads_nothing(world, code, target, word):
    is_error, text, out = review(target, code)
    assert not out["ok"] and word in "".join(out["errors"])
    assert world["loads"] == 0 and world["screen"].calls == []
    untouched(world)


def test_an_item_of_another_client_opens_no_window(world):
    world["set_screen"](APPROVE)
    is_error, text, out = review(REC, OTHER)
    assert not out["ok"] and "未確定に無い" in "".join(out["errors"]) and world["screen"].calls == []
    untouched(world)


def test_an_item_that_is_not_pending_opens_no_window(world):
    world["errors"] = ["Record %s は未確定でない（承認済み・差し戻し済み・無い）。何も書いていない" % REC]
    world["set_screen"](APPROVE)
    is_error, text, out = review()
    assert not out["ok"] and world["screen"].calls == []
    untouched(world)


def test_pending_evidence_opens_no_window_and_names_the_record_to_check_first(world):
    """承認のゲートと同じ点検を、窓を出す前にする。職員が全部読んだ後に止まらない"""
    world["evidence"] = ("pending", [REC], None)
    world["set_screen"](APPROVE)
    is_error, text, out = review(NGA)
    assert not out["ok"] and out["first"] == [REC] and world["screen"].calls == []
    assert "窓は出していない" in "".join(out["errors"]) and REC in "".join(out["errors"])
    assert "先に" in out["next"] and "review_item" in out["next"]
    untouched(world)


def test_evidence_that_was_all_rejected_shows_a_window_without_the_approve_button(world):
    world["evidence"] = ("rejected", [REC], None)
    world["set_screen"]((0, "WRITE\n", ""))
    is_error, text, out = review(NGA)
    (argv,) = world["screen"].calls
    assert argv[5:] == ["やめる", "差し戻す"] and "承認する" not in argv
    assert "承認できない" in argv[4] and REC in argv[4], "なぜ承認のボタンが無いかを窓に出す"
    assert out["decision"] == "reject" and out["rejectToken"]
    untouched(world)


def test_an_approve_answer_cannot_approve_when_the_evidence_was_all_rejected(world):
    world["evidence"] = ("rejected", [REC], None)
    world["set_screen"](APPROVE)
    is_error, text, out = review(NGA)
    assert not out["ok"] and out["decision"] is None
    untouched(world)


def test_the_check_of_the_gate_itself_is_still_there():
    import inspect
    src = inspect.getsource(ap._decide_all)
    assert "_evidence_errors" in src, "窓の前の点検を足しても、ゲートの点検は残す"
    assert "evidence_state" in inspect.getsource(ap._evidence_errors), "窓の前の点検とゲートの点検は、同じ読み方を使う"


# ---- 中身が変わったとき ----

def test_words_that_changed_between_the_window_and_the_write_are_not_written(world):
    screen = world["set_screen"](APPROVE)
    original = screen.__call__

    def changed(argv):
        world["text"] = SHORT + "\n  提供元：別の機関（架空）"  # 窓が開いている間に、提供元が変わった
        return original(argv)
    window._real = changed
    is_error, text, out = review()
    assert not out["ok"] and "変わった" in "".join(out["errors"]) and out["restart"] is True
    untouched(world)
    no_secret(text)


# ---- 長い中身：何枚かの窓 ----

def test_a_long_item_is_shown_in_pages_and_only_the_last_page_can_decide(world):
    world["text"] = LONG
    pages = rw.sheets(found_of(LONG))
    assert len(pages) >= 3
    world["set_screen"](*([NEXT] * (len(pages) - 1) + [APPROVE]))
    is_error, text, out = call("review_item", {"code": CODE, "target_id": REC})
    # 時計は止めてあるので、残りは 110 秒のまま。全部の枚が出る
    assert out["ok"] and out["decision"] == "approved" and out["pages"] == len(pages)
    shown = [argv[4] for argv in world["screen"].calls]
    assert shown == pages, "窓に出した文は、枚ごとに、頭の行・中身・末尾の ID の行"
    assert "".join(rw.split(rw._with_note(LONG, (None, [], None)))) == LONG, "分けた中身をつなぐと、元の中身と一字も違わない（繰り返しの行は別）"
    for n, argv in enumerate(world["screen"].calls[:-1], start=1):
        assert argv[5:] == ["やめる", "次へ"] and argv[3].endswith("%d/%d 枚目" % (n, len(pages)))
    assert world["screen"].calls[-1][5:] == ["やめる", "差し戻す", "承認する"]
    no_secret(text)


@pytest.mark.parametrize("stop_at", [0, 1, 2])
def test_stopping_on_the_way_writes_nothing(world, stop_at):
    world["text"] = LONG
    world["set_screen"](*([NEXT] * stop_at + [CANCEL]))
    is_error, text, out = review()
    assert not out["ok"] and out["window"] == "declined" and "continueToken" not in out
    untouched(world)


def test_an_approve_answer_on_a_middle_page_approves_nothing(world):
    """全部の窓を見る前に承認できない：途中の窓が「承認」と返しても、承認にならない"""
    world["text"] = LONG
    world["set_screen"](APPROVE)
    is_error, text, out = review()
    assert not out["ok"] and out["decision"] is None
    untouched(world)


def _clocked(world, monkeypatch, per_page):
    """「次へ」を押すたびに per_page 秒が過ぎる時計"""
    screen = world["screen"]
    original = screen.__call__

    def slow(argv):
        proc = original(argv)
        world["t"] += per_page
        return proc
    monkeypatch.setattr(window, "_real", slow)


def test_when_time_is_short_the_rest_is_shown_in_the_next_call(world, monkeypatch):
    world["text"] = LONG
    total = len(rw.sheets(found_of(LONG)))
    world["set_screen"](*([NEXT] * (total - 1) + [APPROVE]))
    _clocked(world, monkeypatch, 30.0)  # 一枚に 30 秒。二枚送ると残り 50 秒（60 秒未満）
    is_error, text, out = review()
    assert not out["ok"] and out["decision"] == "more" and out["seen"] == 2 and out["window"] == "more"
    assert "continueToken" in out and "続きがある" in "".join(out["errors"]) and "continue" in out["next"]
    untouched(world)
    no_secret(text)
    token, seen = out["continueToken"], out["seen"]
    while True:  # 続きの印で、続きから出す。時間は呼び出しごとに数え直す
        world["t"] += 1.0
        is_error, text, out = review(token=token)
        no_secret(text)
        if out["decision"] != "more":
            break
        assert out["seen"] > seen
        token, seen = out["continueToken"], out["seen"]
    assert out["ok"] and out["decision"] == "approved" and len(world["approved"]) == 1
    shown = [argv[4] for argv in world["screen"].calls]
    assert len(shown) == total and len(set(shown)) == total, "どの枚も一度ずつ出た（飛ばさない・繰り返さない）"


def test_after_a_timeout_on_the_way_the_rest_can_be_shown(world, monkeypatch):
    """途中の窓で時間切れ：「次へ」を押した所までの印を返す。何も書かない"""
    world["text"] = LONG
    world["set_screen"](NEXT, OPEN)
    original = world["screen"].__call__

    def slow(argv):
        proc = original(argv)
        if len(world["screen"].calls) == 2:
            world["t"] = 500.0  # 二枚目が開いている間に時間が過ぎる
        return proc
    monkeypatch.setattr(window, "_real", slow)
    is_error, text, out = review()
    assert not out["ok"] and out["decision"] == "more" and out["window"] == "timeout" and out["seen"] == 1
    assert "時間切れ" in "".join(out["errors"]) and out["continueToken"]
    untouched(world)
    total = out["pages"]
    world["set_screen"](*([NEXT] * (total - 2) + [APPROVE]))
    world["t"] = 510.0
    is_error, text, out = review(token=out["continueToken"])
    assert out["ok"] and out["decision"] == "approved"
    assert world["screen"].calls[0][3].endswith("2/%d 枚目" % total), "続きは、時間切れになった枚から出す"


def test_a_timeout_on_the_last_page_also_gives_the_place_to_go_on_from(world, monkeypatch):
    world["text"] = LONG
    total = len(rw.sheets(found_of(LONG)))
    world["set_screen"](*([NEXT] * (total - 1) + [OPEN]))
    original = world["screen"].__call__

    def slow(argv):
        proc = original(argv)
        if len(world["screen"].calls) == total:
            world["t"] = 500.0
        return proc
    monkeypatch.setattr(window, "_real", slow)
    monkeypatch.setattr(window, "RESERVE_SECONDS", 0)
    monkeypatch.setattr(window.pages, "__defaults__", (0, True, 0, None, None))
    is_error, text, out = review()
    assert out["decision"] == "more" and out["window"] == "timeout" and out["seen"] == total - 1
    untouched(world)


# ---- 続きの印 ----

def _more(world, monkeypatch):
    world["text"] = LONG
    world["set_screen"](*([NEXT] * 40 + [APPROVE]))
    _clocked(world, monkeypatch, 30.0)
    is_error, text, out = review()
    assert out["decision"] == "more"
    world["t"] += 1.0
    return out["continueToken"]


def test_a_continue_token_works_only_once(world, monkeypatch):
    token = _more(world, monkeypatch)
    _, _, first = review(token=token)
    assert first["decision"] in ("more", "approved")
    before = len(world["screen"].calls)
    _, text, again = review(token=token)
    assert not again["ok"] and again["restart"] is True and len(world["screen"].calls) == before, "使った印では窓を出さない"
    assert "続きの印が無いか、使用済み（印は一度だけ使える）" in "".join(again["errors"]) and choice.TWO_GATES in "".join(again["errors"]), \
        "受付の別の組に届いたときの文も同じ"
    assert "初めから" in again["next"]


def test_a_continue_token_runs_out_after_three_hundred_seconds(world, monkeypatch):
    assert choice.VALID_SECONDS == 300 and isinstance(rw.STORE, choice.Store) and isinstance(rw.REJECT_STORE, choice.Store)
    token = _more(world, monkeypatch)
    world["t"] += 301.0
    before = len(world["screen"].calls)
    _, _, out = review(token=token)
    assert not out["ok"] and out["restart"] is True and len(world["screen"].calls) == before
    untouched(world)


@pytest.mark.parametrize("code, target", [(OTHER, REC), (CODE, NGA)])
def test_a_continue_token_is_not_good_for_another_client_or_another_item(world, monkeypatch, code, target):
    token = _more(world, monkeypatch)
    world["codes"][REC] = code if code != CODE else CODE
    before = len(world["screen"].calls)
    _, _, out = review(target, code, token=token)
    assert not out["ok"] and out["restart"] is True and len(world["screen"].calls) == before
    assert token not in rw.STORE, "止まっても、印は捨てる"
    untouched(world)


@pytest.mark.parametrize("token", ["made-up-token", "0", "2", "seen=5"])
def test_a_made_up_token_or_a_page_number_opens_no_window(world, token):
    world["text"] = LONG
    world["set_screen"](APPROVE)
    _, _, out = review(token=token)
    assert not out["ok"] and out["restart"] is True and world["screen"].calls == []
    untouched(world)


def test_if_the_item_changed_on_the_way_it_starts_over(world, monkeypatch):
    """「対象」は、窓に出す中身の全部（事実、根拠の記録、提供元、続柄）"""
    token = _more(world, monkeypatch)
    world["text"] = LONG.replace("提供元：" + ORG_NAME, "提供元：別の機関（架空）")
    before = len(world["screen"].calls)
    _, text, out = review(token=token)
    assert not out["ok"] and out["restart"] is True and "変わった" in "".join(out["errors"])
    assert len(world["screen"].calls) == before and len(rw.STORE) == 0, "続きの窓を出さない。印は捨てる"
    assert "初めから" in out["next"]
    untouched(world)
    no_secret(text)


def test_when_the_gate_ends_the_tokens_are_gone(world, monkeypatch):
    """⌘Q で中断した会話を開き直すと、Claude が前の印で道具を呼ぼうとする。受付を起こし直した後は、前の印は使えない"""
    token = _more(world, monkeypatch)
    world["set_screen"](REJECT)
    world["text"] = SHORT
    _, _, out = review(NGA)
    reject_token = out["rejectToken"]
    import importlib
    fresh = importlib.reload(rw)  # 受付を起こし直す（控えはメモリの中だけ）
    monkeypatch.setattr(mcp_gate, "review_window", fresh)
    monkeypatch.setattr(fresh, "load", rw.load)
    assert len(fresh.STORE) == 0 and len(fresh.REJECT_STORE) == 0
    world["set_screen"](APPROVE, typed(REASON))
    _, _, a = review(token=token)
    _, _, b = call("reject_reason", {"code": CODE, "reject_token": reject_token})
    assert not a["ok"] and a["restart"] is True and not b["ok"] and b["restart"] is True
    assert world["screen"].calls == []
    untouched(world)
    import inspect
    assert "open(" not in inspect.getsource(choice.Store), "控えをファイルに置かない"


# ---- 差し戻し ----

def _chosen_reject(world, target=REC):
    world["set_screen"](REJECT)
    is_error, text, out = review(target)
    assert not out["ok"] and out["decision"] == "reject" and out["rejectToken"] and "reject_reason" in out["next"]
    untouched(world)
    no_secret(text)
    return out["rejectToken"]


def test_rejecting_asks_for_the_reason_in_a_second_window_and_never_returns_it(world):
    token = _chosen_reject(world)
    world["dependents"] = [{"label": "NgAction", "id": NGA}]
    world["set_screen"](typed("  " + REASON + " "))
    is_error, text, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not is_error and out["ok"] and out["decision"] == "rejected"
    assert world["rejected"] == [(STAFF, {"label": "Record", "id": REC}, REASON)], "前後の空白を除いた理由で、一回だけ差し戻す"
    assert out["dependents"] == [{"label": "NgAction", "id": NGA}] and "自動では差し戻していない" in out["next"]
    no_secret(text)
    (argv,) = world["screen"].calls
    assert argv[2] == window.INPUT_SCRIPT and "default button" not in window.INPUT_SCRIPT, "理由の窓は既定のボタンを指定しない"
    assert REC in argv[4] and "Claude には渡らない" in argv[4] and "人の名前は書かない" in argv[4] and argv[5:] == ["やめる", "差し戻す"]


def test_the_reason_may_be_two_hundred_letters():
    assert ap.REASON_MAX == 200
    assert rw.reason_problem("あ" * 200) is None and rw.reason_problem("あ" * 201) == "long"
    assert rw.reason_problem(" " + "あ" * 200 + " ") is None, "数えるのは、残す文字（前後の空白を除いたもの）"


@pytest.mark.parametrize("text_in, kind", [("", "empty"), ("   ", "empty"), ("あ", "short"), ("だめ", "short"), ("あ" * 201, "long")])
def test_a_reason_that_cannot_be_used_writes_nothing_and_gives_a_new_token(world, text_in, kind):
    token = _chosen_reject(world)
    world["set_screen"](typed(text_in))
    is_error, text, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not out["ok"] and out["reason"] == kind and out["rejectToken"] and out["rejectToken"] != token
    untouched(world)
    if text_in.strip():
        assert text_in not in text, "打たれた理由を返さない"
    world["set_screen"](typed(REASON))
    _, text, out = call("reject_reason", {"code": CODE, "reject_token": out["rejectToken"]})
    assert out["ok"] and len(world["rejected"]) == 1
    no_secret(text)


@pytest.mark.parametrize("reply, kind", [(CANCEL, "declined"), (CANCEL_DIALOG, "declined"), (OSError("x"), "unavailable")])
def test_not_typing_a_reason_writes_nothing(world, reply, kind):
    token = _chosen_reject(world)
    world["set_screen"](reply)
    is_error, text, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not out["ok"] and out["window"] == kind and "rejectToken" not in out
    untouched(world)


@pytest.mark.parametrize("bad", ["made-up", "", None])
def test_without_a_good_reject_token_no_window_is_opened(world, bad):
    _chosen_reject(world)
    world["set_screen"](typed(REASON))
    is_error, text, out = call("reject_reason", {"code": CODE, "reject_token": bad if bad is not None else "x"})
    assert not out["ok"] and out["restart"] is True and world["screen"].calls == []
    untouched(world)


def test_a_reject_token_works_once_and_not_for_another_client(world):
    token = _chosen_reject(world)
    world["set_screen"](typed(REASON), typed(REASON))
    _, _, out = call("reject_reason", {"code": OTHER, "reject_token": token})
    assert not out["ok"] and world["screen"].calls == []
    _, _, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not out["ok"] and world["screen"].calls == [], "別の本人で使った印も、使い切り"
    untouched(world)


def test_the_two_kinds_of_token_do_not_stand_in_for_each_other(world, monkeypatch):
    reject_token = _chosen_reject(world)
    world["set_screen"](APPROVE)
    _, _, out = review(token=reject_token)
    assert not out["ok"] and world["screen"].calls == []
    rw.REJECT_STORE.clear()
    token = _more(world, monkeypatch)
    before = len(world["screen"].calls)
    _, _, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not out["ok"] and len(world["screen"].calls) == before
    untouched(world)


def test_a_reject_after_the_item_changed_is_not_written(world):
    token = _chosen_reject(world)
    world["text"] = SHORT + "\n  続柄：母（架空）"
    world["set_screen"](typed(REASON))
    is_error, text, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not out["ok"] and out["restart"] is True and "変わった" in "".join(out["errors"])
    untouched(world)
    no_secret(text)


def test_a_reject_whose_result_is_unknown_says_so(world):
    token = _chosen_reject(world)
    world["set_screen"](typed(REASON))
    world["gate"] = lambda: (_ for _ in ()).throw(RuntimeError(REASON))
    is_error, text, out = call("reject_reason", {"code": CODE, "reject_token": token})
    assert not out["ok"] and out["unknown"] is True and "分からない" in "".join(out["errors"])
    no_secret(text)


def test_an_error_no_one_expected_does_not_carry_the_words(world, monkeypatch):
    monkeypatch.setattr(rw, "load", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("壊れた " + QUOTE + PERSON_NAME)))
    is_error, text, out = review()
    assert is_error
    no_secret(text)


# ---- 窓に出す中身を読む所（文の形は tests/test_review_window_text.py） ----

def test_reading_the_item_never_reaches_stdout_and_stops_for_another_client_or_a_decided_item(capsys, monkeypatch):
    term = rw._terminal()
    monkeypatch.setattr(term, "PENDING", "PENDING")

    class Tx:
        def run(self, query, **kw):
            class Row(dict):
                def data(self):
                    return dict(self)
            if query == "PENDING":
                return [Row(label="Record", node={"recordId": REC, "kind": "Interview", "quote": QUOTE}, codes=[CODE])]
            return []

    class S:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute_read(self, fn, *args):
            return fn(Tx(), *args)

    class D:
        def session(self, **kw):
            return S()

    monkeypatch.setattr(ap, "evidence_state", lambda tx, label, key, target_id: (None, [], None))
    monkeypatch.setattr(term, "_show", lambda *a, **k: pytest.fail("端末の show を写さない（2027-01-01 河原さん。台帳 G-164）"))
    found = rw.load(D(), CODE, "Record", REC)
    assert found["evidence"] == (None, [], None) and QUOTE in found["text"] and found["head"].startswith("%s の未確定を確かめる" % CODE)
    assert capsys.readouterr().out == "", "受付と Claude Desktop をつなぐ線（標準出力）に、中身を出さない"
    assert "print" not in vars(term), "端末の道具の出力の先を替えない"
    assert rw.load(D(), OTHER, "Record", REC) == {"errors": ["Record %s は、本人 %s の未確定に無い。何も書いていない" % (REC, OTHER)]}
    assert "未確定でない" in rw.load(D(), CODE, "NgAction", NGA)["errors"][0]


def test_an_involvement_is_not_shown_when_the_resource_side_cannot_be_read(monkeypatch):
    """端末の道具と同じ：機関の名前を引けないまま、関わりを承認させない。理由は設定の文"""
    from nest import resource_target
    term = rw._terminal()
    monkeypatch.setattr(term, "PENDING", "PENDING")
    inv = "INV-01CCCCCCCCCCCCCCCCCCCCCCCC"

    class Row(dict):
        def data(self):
            return dict(self)

    class Tx:
        def run(self, query, **kw):
            if query == ap.INVOLVEMENT_ORGS:
                return [Row(orgId="ORG-01DDDDDDDDDDDDDDDDDDDDDDDD")]
            return [Row(label="Involvement", node={"involvementId": inv}, codes=[CODE])] if query == "PENDING" else []

    class S:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute_read(self, fn, *args):
            return fn(Tx(), *args)

    class D:
        def session(self, **kw):
            return S()

    def closed():
        raise resource_target.Unreachable(resource_target.DOWN % "38687", None)
    monkeypatch.setattr(ap, "evidence_state", lambda tx, label, key, target_id: (None, [], None))
    out = rw.load(D(), CODE, "Involvement", inv, closed)
    assert list(out) == ["errors"] and "資源の DB が起きていない" in out["errors"][0] and "窓は出していない" in out["errors"][0]


# ---- 表示：確度と情報源を並べる・出どころの四つ（SEM-REC-04。窓・端末・スキルで同じ言葉） ----

def test_certainty_and_informant_are_shown_side_by_side_in_japanese_for_every_value():
    from nest import semantics
    names = semantics.enum_names()
    assert len(names["certainty"]) == 5 and len(names["informantKind"]) == 5
    for c, c_name in names["certainty"].items():
        for i, i_name in names["informantKind"].items():
            assert semantics.marks(c, i) == "%s／%s" % (c_name, i_name)
    assert semantics.marks("Hearsay", "Family") == "伝聞／家族・親族"
    assert semantics.marks("Xx", "Yy") == "Xx／Yy", "表示名の無い値は、値のまま出す（黙って落とさない）"


@pytest.mark.parametrize("informant, provided, told, kind, shown", [
    ("DocumentOnly", True, False, "Document", "他の機関の書面"),
    ("Agency", True, False, "Document", "他の機関の書面"),  # 正典 v0.15 より前に入った書面
    ("Agency", False, True, "Interview", "他の機関の人から聞いた話"),
    ("Agency", False, False, "Observation", "記録者の観察"),
    ("Agency", False, False, "Interview", "機関の情報（出どころの記録なし）"),
    ("Agency", False, True, "Observation", "他の機関の人から聞いた話"),  # 順は、話した人の線が先
    ("Family", False, True, "Interview", None), ("Self", False, False, "Interview", None)])
def test_the_source_of_a_record_is_one_of_four(informant, provided, told, kind, shown):
    from nest import semantics
    assert semantics.source_of(informant, provided, told, kind) == shown


def test_the_semantics_and_the_three_skills_use_the_same_four_words():
    from pathlib import Path

    from nest import semantics
    repo = Path(rw.__file__).resolve().parents[2]
    words = (semantics.SOURCE_DOCUMENT, semantics.SOURCE_TOLD, semantics.SOURCE_OBSERVED, semantics.SOURCE_UNKNOWN)
    texts = [repo / "docs" / "SEMANTICS.md"] + [repo / "claude-skills" / s / "SKILL.md"
                                                for s in ("neo4j-support-db", "visit-prep", "emergency-protocol")]
    for path in texts:
        text = path.read_text(encoding="utf-8")
        for word in words:
            assert word in text, (path.name, word)
    assert "を「記録者の観察」と表示する（段階 L の L-2・L-3 の条件）" not in texts[0].read_text(encoding="utf-8"), "前の一行は置き換えた"


@pytest.mark.parametrize("skill, count", [("neo4j-support-db", 3), ("visit-prep", 1), ("emergency-protocol", 1)])
def test_the_skill_queries_return_the_informant_and_pass_the_read_tool(skill, count):
    """禁忌・推奨ケアの根拠に情報源を足した照会が、照会口の点検で一つも止まらない"""
    import re
    from pathlib import Path

    from nest import mcp_guard
    text = (Path(rw.__file__).resolve().parents[2] / "claude-skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    queries = [q for q in re.findall(r"```cypher\n(.*?)```", text, re.S) if "informantKind" in q and "EVIDENCED_BY" in q]
    assert len(queries) == count
    for q in queries:
        mcp_guard.check_personal_text(q)
        assert "provided" in q and "told" in q and "PROVIDED_BY" in q and "TOLD_BY" in q
        assert "nameInDocument" not in q and "searchedName" not in q
    assert "collect(DISTINCT nr.certainty)" not in text and "collect(DISTINCT pr.certainty)" not in text, "確度だけを出す所を残さない"


def test_the_terminal_list_shows_certainty_and_informant_and_stops_as_before():
    term = rw._terminal()
    row = {"label": "NgAction", "node": {}, "evidenceMarks": [["Hearsay", "Family"]], "relationMarks": []}
    assert term._marks(row) == "確度／情報源 伝聞／家族・親族"
    assert term._marks({"label": "Record", "node": {"certainty": "Confirmed", "informantKind": "DocumentOnly"}}) \
        == "確度／情報源 確認済み／記録を見ただけ"
    assert term._marks({"label": "Person", "node": {}}) == "確度／情報源 無い"
    assert term.main(["show", "--id", "XYZ-1"]) == 1 and term.main(["list", "--code", "C-1"]) == 1, "止まり方と終わりの番号は前と同じ"
