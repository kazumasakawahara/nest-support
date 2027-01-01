"""受付が Mac に出す窓（案 B。2026-12-31 河原さん。台帳 G-142・G-145・G-148）。ゲートの一部。

職員が、Claude Desktop の会話ではなく、受付が出す窓で選ぶ。選んだ結果は Claude を通らない。
- 一覧から選ぶ窓（choose from list）に続けて、選んだものを数行で見せる確かめの窓（display dialog）を出す。両方を通ったときだけ「選んだ」
- Return キーだけでは決まらない：一覧の窓は、初めに選ばれた行を指定しない。確かめの窓の既定のボタンは「やめる」
- 窓の文字は、命令の文（下の二つの定数）に埋め込まない。osascript の引数として一つずつ渡す（on run argv）
- 二つの窓を合わせて WINDOW_SECONDS で閉じる。閉じたら「時間切れ」で、何も選ばれていない
- 選べない行（確かめの文が None）を選んだら、確かめの窓を出さずに「選べない」（refused）
- 窓が開いている間は、二つ目の窓を出さない（busy）。受付が終わるとき（shutdown）は、開いている窓を閉じ、その後は出さない
- 窓を出せないとき（Mac でない・osascript が無い・失敗した）は、理由を返す。理由に、窓に出した文字を入れない
- 試験の中（pytest）では、本物の窓を出さない。偽の窓（spawn）を渡す
- 何枚かに分けた窓（pages。L-エ。2027-01-01 河原さん。台帳 G-163）：中身を順に全部見せる。途中の窓は「やめる」「次へ」、既定は「やめる」。
  題に「2/3 枚目」。承認・差し戻しのボタンは最後の一枚にだけある。途中で時間が足りなくなったら、次を出さずに「続きがある」（more）を返す
- 文字を打つ窓（ask_text。E-2。2026-12-31 河原さん。台帳 G-154）：職員が一行を打つ。既定のボタンを指定しない
  （日本語の変換を確定した後の Return で、打った文字ごと閉じるのを防ぐ）。「やめる」は cancel button。打たれた文字は、
  呼んだ側に返すだけで、この部品は理由の文に入れない（どこに残すかは、呼んだ側が決める）。同じ鍵（同時に一つ）・同じ締め切り・同じ部品（_real）を通す
"""
import os
import re
import select
import subprocess
import sys
import threading
import time

# 一覧の窓と確かめの窓を合わせた上限（秒）。Claude Desktop が道具の返事を待つ上限は、130 秒と 310 秒の間
# （2026-12-31 河原さんの Mac で測った。70 秒・130 秒は返り、310 秒は「Request timed out」）。打ち切りは受付に伝わらないので、
# 受付の側で、上限より前に必ず終える。書き込みは、その後の WRITE_SECONDS まで。合わせて 120 秒
WINDOW_SECONDS = 110
# 時間切れの文に添える（2027-01-01 河原さん。台帳 G-165）：窓が出ている間にほかの画面を触ると、窓が Claude の後ろに隠れる
HIDDEN = "窓が見えなかったときは、Claude の画面の後ろに隠れていることがある。Claude の画面をよけて探す"
WRITE_SECONDS = 10

OSASCRIPT = "/usr/bin/osascript"
CANCEL = "やめる"
NEXT = "次へ"
NONE = "選ばない"
POLL_SECONDS = 0.1

LIST_SCRIPT = """on run argv
try
activate
end try
set picked to choose from list (items 5 thru -1 of argv) with title (item 1 of argv) with prompt (item 2 of argv) OK button name (item 3 of argv) cancel button name (item 4 of argv) without multiple selections allowed and empty selection allowed
if picked is false then return "CANCEL"
return "PICK:" & (item 1 of picked)
end run"""
CONFIRM_SCRIPT = """on run argv
try
activate
end try
set answer to display dialog (item 2 of argv) with title (item 1 of argv) buttons {item 3 of argv, item 4 of argv} default button 1 cancel button 1 with icon caution
if button returned of answer is (item 4 of argv) then return "WRITE"
return "CANCEL"
end run"""

INPUT_SCRIPT = """on run argv
try
activate
end try
set answer to display dialog (item 2 of argv) with title (item 1 of argv) default answer "" buttons {item 3 of argv, item 4 of argv} cancel button 1
if button returned of answer is (item 4 of argv) then return "TEXT:" & (text returned of answer)
return "CANCEL"
end run"""

# 承認・差し戻しの窓（L-エ。2027-01-01 河原さん。台帳 G-163）。最後の一枚。ボタンは「やめる」「差し戻す」「承認する」。既定は「やめる」
DECIDE_SCRIPT = """on run argv
try
activate
end try
set answer to display dialog (item 2 of argv) with title (item 1 of argv) buttons {item 3 of argv, item 4 of argv, item 5 of argv} default button 1 cancel button 1 with icon caution
if button returned of answer is (item 5 of argv) then return "APPROVE"
if button returned of answer is (item 4 of argv) then return "REJECT"
return "CANCEL"
end run"""
REJECT = "差し戻す"
APPROVE = "承認する"
PAGE_MARK = "%s　%d/%d 枚目"
RESERVE_SECONDS = 60  # 「次へ」の時に残りがこれより少なければ、次の一枚を出さずに続きの印を返す（一枚を読むのに 1 分ほど）

CLOSING = threading.Event()   # 受付が終わるとき。立った後は、窓を出さない
_OPEN = threading.Lock()      # 窓が開いている間
_current = {"proc": None}


def now():
    """窓の時間を測る時計（秒。進むだけ）。"""
    return time.monotonic()


def is_open():
    """窓が開いているか。"""
    return _OPEN.locked()


def shutdown():
    """受付が終わるとき。開いている窓を閉じる。この後は、窓を出さない（何も書かない）。"""
    CLOSING.set()
    proc = _current["proc"]
    if proc is not None:
        try:
            proc.kill()
        except Exception:
            pass


def watch(fd, on_end=shutdown, every=0.5):
    """受付の入力（Claude Desktop からの線）が閉じたら、窓を閉じる。道具が窓を待っている間でも気付けるよう、別の見張りで見る。
    fd は、受付を動かす前に写しておいた入力の番号。中身は読まない（閉じたかどうかだけを見る）。"""
    def loop():
        try:
            poller = select.poll()
            # 読める・書けるは見ない。閉じたこと（POLLHUP）だけを頼む。0 だと Mac では返らない（Linux では返る。
            # 2026-12-31 河原さんの Mac・Python 3.12 で、pipe と socketpair の両方で確かめた）
            poller.register(fd, select.POLLHUP)
            while not CLOSING.is_set():
                if any(event & (select.POLLHUP | select.POLLERR | select.POLLNVAL) for _, event in poller.poll(int(every * 1000))):
                    on_end()
                    return
        except Exception:
            return  # 見張れない環境では、何もしない（受付が終わるときの shutdown は別に呼ばれる）
    worker = threading.Thread(target=loop, daemon=True)
    worker.start()
    return worker


def _real(argv):
    if "PYTEST_CURRENT_TEST" in os.environ:
        raise RuntimeError("試験の中では、本物の窓を出さない")
    if sys.platform != "darwin":
        raise RuntimeError("Mac でない")
    return subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")


def _code(stderr):
    found = re.search(r"\((-?\d+)\)", stderr or "")
    return found.group(1) if found else None


def _show(spawn, argv, deadline, clock):
    """窓を一つ出して、閉じるまで待つ。返り値 (種類, 標準出力)。種類は done・cancel・timeout・closed・unavailable（そのとき 2 つ目は理由）"""
    if CLOSING.is_set():
        return "closed", ""
    if clock() >= deadline:
        return "timeout", ""
    try:
        proc = spawn(argv)
    except Exception as e:
        return "unavailable", "窓を出せない（%s）" % (str(e) if isinstance(e, RuntimeError) else type(e).__name__)
    _current["proc"] = proc
    try:
        while proc.poll() is None:
            if CLOSING.is_set() or clock() >= deadline:
                proc.kill()
                proc.wait()
                return ("closed" if CLOSING.is_set() else "timeout"), ""
            time.sleep(POLL_SECONDS)
        out, err = proc.communicate()
    finally:
        _current["proc"] = None
    if CLOSING.is_set():
        return "closed", ""
    if proc.returncode == 0:
        return "done", (out or "").rstrip("\n")
    if _code(err) == "-128":  # 「やめる」・Esc
        return "cancel", ""
    return "unavailable", "窓が失敗した（番号 %s）" % (_code(err) or proc.returncode)


def ask(title, prompt, rows, confirm_text, write_button, deadline, clock=None, spawn=None):
    """一覧の窓で rows から一つを選んでもらい、確かめの窓で確かめる。deadline は clock の時刻（二つの窓を合わせた締め切り）。
    confirm_text(番号) は、確かめの窓に出す文。None を返した行は選べない行で、確かめの窓を出さずに refused を返す。
    返り値 {"kind": chosen｜declined｜refused｜timeout｜busy｜closed｜unavailable, "index"?, "reason"?}。"""
    if not _OPEN.acquire(blocking=False):
        return {"kind": "busy"}
    try:
        spawn, clock = spawn or _real, clock or now
        lines = ["%d. %s" % (n, " ".join(str(r).split("\n"))) for n, r in enumerate(rows, start=1)]
        kind, out = _show(spawn, [OSASCRIPT, "-e", LIST_SCRIPT, title, prompt, NEXT, NONE] + lines, deadline, clock)
        if kind == "done":
            if out == "CANCEL":
                return {"kind": "declined"}
            found = re.match(r"PICK:(\d+)\. ", out)  # 行の頭の番号で読む（文字の細かな違いに左右されない）
            if not found or not 1 <= int(found.group(1)) <= len(lines):
                return {"kind": "unavailable", "reason": "窓の返事を読めない"}
            index = int(found.group(1)) - 1
            text = confirm_text(index)
            if text is None:
                return {"kind": "refused", "index": index}
            kind, out = _show(spawn, [OSASCRIPT, "-e", CONFIRM_SCRIPT, title, text, CANCEL, write_button], deadline, clock)
            if kind == "done":
                return {"kind": "chosen", "index": index} if out == "WRITE" else {"kind": "declined"}
        if kind == "cancel":
            return {"kind": "declined"}
        if kind == "unavailable":
            return {"kind": "unavailable", "reason": out}
        return {"kind": kind}
    finally:
        _OPEN.release()


def ask_text(title, prompt, button, deadline, clock=None, spawn=None):
    """文字を打つ窓を一つ出し、職員が打った一行を受ける。deadline は clock の時刻。
    返り値 {"kind": typed｜declined｜timeout｜busy｜closed｜unavailable, "text"?, "reason"?}。理由に、打たれた文字を入れない。"""
    if not _OPEN.acquire(blocking=False):
        return {"kind": "busy"}
    try:
        spawn, clock = spawn or _real, clock or now
        kind, out = _show(spawn, [OSASCRIPT, "-e", INPUT_SCRIPT, title, prompt, CANCEL, button], deadline, clock)
        if kind == "done":
            if out == "CANCEL":
                return {"kind": "declined"}
            if not out.startswith("TEXT:"):
                return {"kind": "unavailable", "reason": "窓の返事を読めない"}
            return {"kind": "typed", "text": out[len("TEXT:"):]}
        if kind == "cancel":
            return {"kind": "declined"}
        if kind == "unavailable":
            return {"kind": "unavailable", "reason": out}
        return {"kind": kind}
    finally:
        _OPEN.release()


def pages(title, texts, deadline, start=0, can_approve=True, reserve=RESERVE_SECONDS, clock=None, spawn=None):
    """中身 texts を、一枚ずつ順に見せる。start は、続きから出すときの最初の枚（0 から）。最後の一枚でだけ、承認・差し戻しを選べる。
    can_approve が偽なら、最後の一枚に承認のボタンを出さない（「やめる」「差し戻す」）。
    返り値 {"kind": approve｜reject｜declined｜more｜timeout｜busy｜closed｜unavailable, "seen"?, "reason"?}。
    seen は「次へ」を押し終えた枚数（次に出す枚の番号）。more は、残りの時間が reserve より少なく、次の一枚を出さなかったとき。
    timeout にも seen を付ける。理由に、窓に出した文字を入れない。"""
    if not _OPEN.acquire(blocking=False):
        return {"kind": "busy"}
    try:
        spawn, clock = spawn or _real, clock or now
        total, seen = len(texts), start
        for i in range(start, total):
            head = PAGE_MARK % (title, i + 1, total) if total > 1 else title
            last = i == total - 1
            if not last:
                argv = [OSASCRIPT, "-e", CONFIRM_SCRIPT, head, texts[i], CANCEL, NEXT]
            elif can_approve:
                argv = [OSASCRIPT, "-e", DECIDE_SCRIPT, head, texts[i], CANCEL, REJECT, APPROVE]
            else:
                argv = [OSASCRIPT, "-e", CONFIRM_SCRIPT, head, texts[i], CANCEL, REJECT]
            kind, out = _show(spawn, argv, deadline, clock)
            if kind == "cancel":
                return {"kind": "declined"}
            if kind == "unavailable":
                return {"kind": "unavailable", "reason": out}
            if kind != "done":
                return {"kind": kind, "seen": seen}
            if last:
                if can_approve and out == "APPROVE":
                    return {"kind": "approve"}
                if out == ("REJECT" if can_approve else "WRITE"):
                    return {"kind": "reject"}
                return {"kind": "declined"}
            if out != "WRITE":
                return {"kind": "declined"}
            seen = i + 1
            if deadline - clock() < reserve:
                return {"kind": "more", "seen": seen}
        return {"kind": "unavailable", "reason": "窓に出す中身が無い"}
    finally:
        _OPEN.release()
