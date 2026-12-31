"""案 B：受付が Mac に出す窓の部品（nest/gate/window.py。2026-12-31 河原さん。台帳 G-148）。DB を使わない。本物の窓は出さない。

- 機関を選ぶ窓は、一覧から選ぶ窓。続けて、選んだ機関を数行で見せる確かめの窓。両方を通ったときだけ「選んだ」になる
- どの窓も、Return キーだけで書き込みにならない：一覧の窓は、初めに選ばれた行を指定しない。確かめの窓の既定のボタンは「やめる」
- 窓の文字は、命令の文（スクリプト）に埋め込まず、引数で渡す。引用符や改行や命令の形の文字で、命令の文は変わらない
- 二つの窓を合わせて、決めた時間（110 秒）で閉じる。時間は一か所の定数
- 窓が開いている間は、二つ目の窓を出さない
- 受付が終わるときは、窓を閉じる。窓を出せないときは、理由を返す
- 試験の中では、本物の窓を出さない（偽の窓を渡さなければ「出せない」になる）
"""
import contextlib
import os
import threading

import pytest

from nest.gate import window

ROWS = ["架空の役所（架空）｜架空市しらさぎ区架空町 1-1｜種類 福祉事務所",
        "架空の役所 分室（架空）｜架空市しらさぎ区かもめ台 2-2｜種類 福祉事務所"]
NASTY = ['名前に " と \' と \\ がある（架空）', '一行目\n二行目', '" & (do shell script "touch /tmp/x") & "', "$(touch /tmp/y) `id`"]


class Proc:
    """偽の窓。reply は (終了の番号, 標準出力, 標準エラー)。None なら、閉じるまで開いたまま"""

    def __init__(self, reply):
        self.reply, self.killed, self.returncode = reply, False, None

    def poll(self):
        if self.reply is not None and not self.killed:
            self.returncode = self.reply[0]
        return self.returncode

    def kill(self):
        self.killed, self.returncode = True, -9

    def wait(self, timeout=None):
        return self.returncode

    def communicate(self):
        return ("", "") if self.reply is None or self.killed else (self.reply[1], self.reply[2])


class Screen:
    """偽の Mac。replies を順に返す。calls は、窓ごとに渡された引数の並び"""

    def __init__(self, *replies):
        self.replies, self.calls, self.procs = list(replies), [], []

    def __call__(self, argv):
        self.calls.append(list(argv))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        self.procs.append(Proc(reply))
        return self.procs[-1]


def _pick(n, rows=ROWS):
    return (0, "PICK:%d. %s\n" % (n, rows[n - 1].replace("\n", " ")), "")


CANCEL_LIST = (0, "CANCEL\n", "")
WRITE = (0, "WRITE\n", "")
CANCEL_DIALOG = (1, "", "execution error: ユーザによってキャンセルされました。 (-128)\n")


def staff_chooses(monkeypatch, row=1):
    """ほかの試験から使う：職員が、一覧の窓で row 番を選び、確かめの窓で書き込むを押す（偽の窓）"""
    screen = Screen((0, "PICK:%d. 行\n" % row, ""), WRITE)
    monkeypatch.setattr(window, "_real", screen)
    monkeypatch.setattr(window, "now", lambda: 0.0)
    return screen


@contextlib.contextmanager
def chosen_in_the_window(row=1, replies=None):
    """DB を使う試験など、monkeypatch を持たない所から使う：この中では、職員が偽の窓で row 番を選んで書き込むを押す
    （replies を渡せば、その返事の窓）。出るときに元に戻す"""
    saved = window._real, window.now
    window._real = Screen(*(replies or ((0, "PICK:%d. 行\n" % row, ""), WRITE)))
    window.now = lambda: 0.0
    try:
        yield window._real
    finally:
        window._real, window.now = saved


def row_of(store, token, match):
    """印の控え（窓に出る候補）の中で、match(候補) が真になる最初の行の番号（1 から）。無ければ None"""
    return next((n for n, c in enumerate(store[token]["candidates"], start=1) if match(c)), None)


def _ask(screen, rows=ROWS, clock=lambda: 0.0, deadline=110.0, confirm=lambda i: "選んだ機関：%d 番" % (i + 1)):
    return window.ask("題", "本人 C-ABCDEF", rows, confirm, "この機関で書き込む", deadline, clock=clock, spawn=screen)


def test_the_times_are_constants_in_one_place():
    assert (window.WINDOW_SECONDS, window.WRITE_SECONDS) == (110, 10)
    assert window.WINDOW_SECONDS + window.WRITE_SECONDS < 130, "測った上限（130〜310 秒の間）より内側"


def test_choosing_a_row_and_confirming_gives_the_row():
    screen = Screen(_pick(2), WRITE)
    assert _ask(screen) == {"kind": "chosen", "index": 1}
    assert len(screen.calls) == 2, "一覧の窓と、確かめの窓"


def test_the_confirm_window_shows_what_was_chosen():
    screen = Screen(_pick(2), WRITE)
    _ask(screen, confirm=lambda i: "選んだ機関：%s" % ROWS[i])
    assert "選んだ機関：" + ROWS[1] in screen.calls[1]


@pytest.mark.parametrize("replies", [(CANCEL_LIST,), (_pick(1), CANCEL_DIALOG)])
def test_not_choosing_or_stopping_at_the_confirm_window_gives_declined(replies):
    assert _ask(Screen(*replies))["kind"] == "declined"


def test_the_scripts_do_not_change_with_the_words_shown():
    plain, nasty = Screen(_pick(1), WRITE), Screen(_pick(1, NASTY), WRITE)
    _ask(plain)
    out = window.ask(NASTY[0], NASTY[2], NASTY, lambda i: NASTY[3], "この機関で書き込む", 110.0, clock=lambda: 0.0, spawn=nasty)
    assert out == {"kind": "chosen", "index": 0}
    for a, b in zip(plain.calls, nasty.calls):
        assert a[:3] == b[:3] and a[1] == "-e", "命令の文は、出す文字によらず同じ"
    assert nasty.calls[0][:3] == [window.OSASCRIPT, "-e", window.LIST_SCRIPT]
    assert nasty.calls[1][:3] == [window.OSASCRIPT, "-e", window.CONFIRM_SCRIPT]
    assert nasty.calls[0][3:5] == [NASTY[0], NASTY[2]], "題と問いは、引数として一つずつ渡る"
    assert nasty.calls[0][5:7] == [window.NEXT, window.NONE]
    assert nasty.calls[0][7:] == ["%d. %s" % (n, r.replace("\n", " ")) for n, r in enumerate(NASTY, start=1)]
    for word in NASTY:
        assert word not in window.LIST_SCRIPT and word not in window.CONFIRM_SCRIPT


def test_the_scripts_take_their_words_from_the_arguments_only():
    for script in (window.LIST_SCRIPT, window.CONFIRM_SCRIPT):
        assert script.startswith("on run argv") and "do shell script" not in script and "run script" not in script
        assert "%" not in script and "{}" not in script.replace("{item", "").replace("argv}", ""), "文を組み立てる穴が無い"


def test_return_alone_does_not_write():
    assert "default items" not in window.LIST_SCRIPT, "一覧の窓は、初めに何も選ばれていない"
    assert "empty selection allowed" in window.LIST_SCRIPT and "without multiple selections allowed and empty selection allowed" in window.LIST_SCRIPT
    assert "default button 1" in window.CONFIRM_SCRIPT and "cancel button 1" in window.CONFIRM_SCRIPT
    screen = Screen(_pick(1), WRITE)
    _ask(screen)
    assert screen.calls[1][5:7] == [window.CANCEL, "この機関で書き込む"], "一つ目（既定）のボタンは「やめる」"
    assert window.CANCEL == "やめる"


@pytest.mark.parametrize("replies", [(None,), (_pick(1), None)])
def test_both_windows_close_at_the_deadline_and_nothing_is_chosen(replies):
    now = {"t": 0.0}

    def clock():
        now["t"] += 30.0
        return now["t"]
    screen = Screen(*replies)
    out = _ask(screen, clock=clock, deadline=110.0)
    assert out["kind"] == "timeout" and screen.procs[-1].killed, "開いたままの窓を閉じる"


def test_a_window_is_not_opened_after_the_deadline():
    screen = Screen(_pick(1), WRITE)
    assert _ask(screen, clock=lambda: 200.0, deadline=110.0)["kind"] == "timeout" and screen.calls == []


def test_a_second_window_is_not_opened_while_one_is_open():
    inner = {}

    class Nested(Screen):
        def __call__(self, argv):
            if not self.calls:
                inner["out"] = _ask(Screen(_pick(1), WRITE))
            return super().__call__(argv)
    assert _ask(Nested(_pick(1), WRITE))["kind"] == "chosen"
    assert inner["out"]["kind"] == "busy"
    assert _ask(Screen(_pick(1), WRITE))["kind"] == "chosen", "一つ目が閉じた後は出せる"


@pytest.mark.parametrize("reply", [FileNotFoundError("osascript"), (1, "", "execution error: (-1743)\n"), (0, "PICK:一覧に無い行\n", "")])
def test_a_window_that_cannot_be_shown_or_read_gives_unavailable(reply):
    out = _ask(Screen(reply))
    assert out["kind"] == "unavailable" and out["reason"]
    assert "架空" not in out["reason"], "理由に、窓に出した文字を入れない"


def test_no_real_window_is_opened_in_the_tests(_no_real_window):
    """偽の窓に替えない試験が窓を出そうとしたら、窓は出ず、その試験は落ちる（tests/conftest.py）。元の部品も、試験の中では出さない"""
    out = window.ask("題", "問い", ROWS, lambda i: "確かめ", "この機関で書き込む", 110.0, clock=lambda: 0.0)
    assert out["kind"] == "unavailable" and "試験" in out["reason"]
    assert _no_real_window.called == 1, "呼ぼうとしたことが数えられ、試験の終わりに落ちる"
    _no_real_window.called = 0  # この試験は、その見張りそのものを確かめている。落とさない
    with pytest.raises(RuntimeError, match="試験"):
        _no_real_window.original(["osascript", "-e", "return 1"])


def test_a_test_that_reaches_for_the_real_window_fails(_no_real_window):
    """本物の窓を呼ぼうとした試験は、返事が何であっても、終わりに落ちる"""
    from tests import conftest
    conftest.fail_if_real_window_was_called(_no_real_window)  # 呼んでいなければ、何も起きない
    _no_real_window.called = 2
    with pytest.raises(pytest.fail.Exception, match="本物の窓"):
        conftest.fail_if_real_window_was_called(_no_real_window)
    _no_real_window.called = 0


def test_shutting_down_closes_the_open_window():
    screen = Screen(None)
    ticks = {"n": 0}

    def clock():
        ticks["n"] += 1
        if ticks["n"] == 3:
            window.shutdown()
        return 0.0
    try:
        out = _ask(screen, clock=clock)
        assert out["kind"] == "closed" and screen.procs[0].killed
        assert _ask(Screen(_pick(1), WRITE))["kind"] == "closed", "受付が終わった後は、窓を出さない"
    finally:
        window.CLOSING.clear()


def test_the_window_closes_when_the_line_from_claude_desktop_closes():
    read_end, write_end = os.pipe()
    ended = threading.Event()
    worker = window.watch(read_end, on_end=ended.set, every=0.05)
    try:
        os.write(write_end, b"unread")
        assert not ended.wait(0.3), "線が開いている間は、閉じない（読まれていない中身があっても）"
        os.close(write_end)
        assert ended.wait(3), "線が閉じたら、窓を閉じる"
    finally:
        window.CLOSING.set()
        worker.join(3)
        window.CLOSING.clear()
        os.close(read_end)


def test_the_window_closes_when_a_socket_line_closes():
    """線が socket のときも同じ（Mac では、見るものを 0 にすると閉じたことが返らない。2026-12-31 河原さんの Mac の結果）"""
    import socket
    ours, theirs = socket.socketpair()
    ended = threading.Event()
    worker = window.watch(ours.fileno(), on_end=ended.set, every=0.05)
    try:
        theirs.sendall(b"unread")
        assert not ended.wait(0.3), "線が開いている間は、閉じない（読まれていない中身があっても）"
        theirs.close()
        assert ended.wait(3), "線が閉じたら、窓を閉じる"
    finally:
        window.CLOSING.set()
        worker.join(3)
        window.CLOSING.clear()
        ours.close()


def test_the_watch_asks_for_the_hang_up_by_name(monkeypatch):
    """見張りは、閉じたこと（POLLHUP）を名指しで頼む。0 だと Mac では返らない（Linux では返るので、Linux の試験だけでは気付けない）"""
    asked = []

    class Poller:
        def register(self, fd, mask):
            asked.append(mask)

        def poll(self, ms):
            return [(0, window.select.POLLHUP)]

    monkeypatch.setattr(window.select, "poll", Poller)
    ended = threading.Event()
    window.watch(0, on_end=ended.set, every=0.05).join(3)
    assert ended.is_set() and asked == [window.select.POLLHUP]


def test_a_row_that_cannot_be_chosen_is_refused_without_the_confirm_window():
    screen = Screen(_pick(2))
    out = _ask(screen, confirm=lambda i: None if i == 1 else "確かめ")
    assert out == {"kind": "refused", "index": 1} and len(screen.calls) == 1


# ---- 文字を打つ窓（E-2。2026-12-31 河原さん。台帳 G-154）----

def _typed(text):
    return (0, "TEXT:%s\n" % text, "")


def _ask_text(screen, clock=lambda: 0.0, deadline=110.0, prompt="本人 C-ABCDEF"):
    return window.ask_text("題", prompt, "この呼び名で探す", deadline, clock=clock, spawn=screen)


def test_typing_and_pressing_the_search_button_gives_the_text():
    screen = Screen(_typed("しらさぎ区役所 生活保護担当"))
    assert _ask_text(screen) == {"kind": "typed", "text": "しらさぎ区役所 生活保護担当"}
    assert len(screen.calls) == 1


def test_the_text_window_takes_its_words_from_the_arguments_only():
    screen = Screen(_typed("呼び名"))
    _ask_text(screen, prompt=NASTY[2])
    assert screen.calls[0] == [window.OSASCRIPT, "-e", window.INPUT_SCRIPT, "題", NASTY[2], window.CANCEL, "この呼び名で探す"]
    script = window.INPUT_SCRIPT
    assert script.startswith("on run argv") and "do shell script" not in script and "run script" not in script
    assert "%" not in script and "{}" not in script.replace("{item", "").replace("argv}", ""), "文を組み立てる穴が無い"
    for word in NASTY:
        assert word not in script


def test_the_text_window_has_no_default_button():
    """日本語の変換を確定した後の Return で、打った文字ごと閉じるのを防ぐ（2026-12-31 河原さん）。既定のボタンを指定しない"""
    assert "default button" not in window.INPUT_SCRIPT
    assert "cancel button 1" in window.INPUT_SCRIPT and 'default answer ""' in window.INPUT_SCRIPT
    assert "default button 1" in window.CONFIRM_SCRIPT, "確かめの窓の既定は、今のまま「やめる」"


@pytest.mark.parametrize("reply", [CANCEL_DIALOG, (0, "CANCEL\n", "")])
def test_stopping_at_the_text_window_gives_declined(reply):
    assert _ask_text(Screen(reply)) == {"kind": "declined"}


def test_the_text_window_closes_at_the_deadline():
    now = {"t": 0.0}

    def clock():
        now["t"] += 30.0
        return now["t"]
    screen = Screen(None)
    assert _ask_text(screen, clock=clock)["kind"] == "timeout" and screen.procs[-1].killed
    late = Screen(_typed("呼び名"))
    assert _ask_text(late, clock=lambda: 200.0)["kind"] == "timeout" and late.calls == []


def test_the_text_window_is_not_opened_while_another_window_is_open():
    inner = {}

    class Nested(Screen):
        def __call__(self, argv):
            if not self.calls:
                inner["out"] = _ask_text(Screen(_typed("呼び名")))
            return super().__call__(argv)
    assert _ask(Nested(_pick(1), WRITE))["kind"] == "chosen"
    assert inner["out"] == {"kind": "busy"}


@pytest.mark.parametrize("reply", [FileNotFoundError("osascript"), (1, "", "execution error: (-1743)\n"), (0, "読めない返事\n", "")])
def test_a_text_window_that_cannot_be_shown_or_read_gives_unavailable(reply):
    out = _ask_text(Screen(reply), prompt="架空の問い")
    assert out["kind"] == "unavailable" and out["reason"] and "架空" not in out["reason"]
    assert "読めない返事" not in out["reason"], "理由に、窓から返った文字を入れない"


def test_the_text_window_goes_through_the_same_guard(_no_real_window):
    """文字を打つ窓も、同じ部品（window._real）を通す。試験の見張り（tests/conftest.py）がそのまま効く"""
    out = window.ask_text("題", "問い", "この呼び名で探す", 110.0, clock=lambda: 0.0)
    assert out["kind"] == "unavailable" and "試験" in out["reason"] and _no_real_window.called == 1
    _no_real_window.called = 0
