"""承認・差し戻しを、受付が Mac に出す窓で行う（L-エ。2027-01-01 河原さん。台帳 G-161〜G-163）。ゲートの一部。

- 職員が、Claude Desktop の会話ではなく、受付が出す窓で、一件の中身を読んで「承認する」「差し戻す」「やめる」を選ぶ。
  窓に出す中身（事実の文・引用・人や機関の名前）と、差し戻しの理由は、Claude に返さない
- 中身は、端末の道具（scripts/review_proposals.py の show）と同じものを出す。一枚（PAGE_CHARS）に収まらないときは、何枚かに分けて
  順に全部見せる。承認・差し戻しのボタンは最後の一枚にだけある。分けたものをつなぐと、元の文と一字も違わない（split）
- 一回の呼び出しの窓は window.WINDOW_SECONDS で閉じる。「次へ」の時に残りが window.RESERVE_SECONDS より少なければ、次の一枚を
  出さずに、読んだ所までの印（続きの印）を返す。途中の窓・最後の窓で時間切れになったときも、「次へ」を押した所までの印を返す。
  一枚も送っていないとき（一枚だけのときを含む）は、印を返さず時間切れを返す。「やめる」・受付の終わりでは印を返さない
- 印（続きの印・差し戻しの理由の窓のための印）は、候補の印と同じ作り（choice.Store。メモリの中だけ・一回・choice.VALID_SECONDS）。
  受付が終われば使えない。別の組の受付に届いたときの文も同じ（choice.TWO_GATES）
- 窓を出す前に、承認のゲートと同じ点検をする（approve.evidence_state）。根拠の記録が未確定なら、窓を出さずに「先に REC-… を確かめる」。
  根拠がすべて差し戻し済みなら、承認のボタンの無い窓を出す。ゲートの点検は残る
- 窓を出した時と、書く直前とで、窓に出す中身の全部（事実・根拠の記録・提供元・続柄）が同じかを確かめる。違えば書かない。
  続きの印で続きを出す前にも確かめ、違えば初めから
- 差し戻しは二つの道具：確かめの窓で「差し戻す」→ 理由を打つ窓（reason）。理由は必須で、approve.REASON_MAX 字まで
- 書くのはゲートの承認（approve.approve・approve.reject）。書き込みは window.WRITE_SECONDS まで待ち、返らなければ「分からない」
"""
import contextlib
import hashlib
import importlib.util
import re
import threading
import unicodedata
import uuid
from pathlib import Path

from nest.gate import approve as ap
from nest.gate import choice, window
from nest.gate import write as gw

REPO = Path(__file__).resolve().parents[2]
PAGE_CHARS = 600   # 一枚の字数の上限（Mac の試しで直す）
REASON_MIN = 4     # 差し戻しの理由の短すぎ
TITLE = "nest 承認・差し戻し"
STORE = choice.Store()         # 続きの印
REJECT_STORE = choice.Store()  # 差し戻しの理由の窓のための印

CLOSERS = "）)」』】〕］]》〉”’"
_BREAK = re.compile(r"。[%s]*(?:【[^【】\n]{0,20}】)*|\n" % re.escape(CLOSERS))
HEAD_NO = CLOSERS + "。、"  # 枚の頭に置かない字
_JOINERS = {0x200D}  # 合成の字・絵文字をつなぐ字（この後では切らない）

STOPS = {
    "declined": "職員が窓で「%s」を選んだ。何も書いていない" % window.CANCEL,
    "timeout": "時間切れ（窓は %d 秒で閉じる）。何も書いていない" % window.WINDOW_SECONDS,
    "busy": "別の窓が開いている。その窓が閉じるまで、新しい窓を出さない。何も書いていない",
    "closed": "受付が終わるところなので、窓を閉じた。何も書いていない",
}
UNAVAILABLE = "%s。何も書いていない。管理者が確かめる"
CHANGED = "窓に出す中身が、前に見た時から変わった。何も書いていない。初めから確かめ直す"
UNKNOWN = "書かれたかどうかは分からない（%d 秒で返らなかった、またはつながりが切れた）。未確定の一覧で確かめる" % window.WRITE_SECONDS
REASON_STOPS = {
    "empty": "理由が空。何も書いていない",
    "short": "理由が短すぎる（%d 字以上）。何も書いていない" % REASON_MIN,
    "long": "理由が長すぎる（%d 字まで）。何も書いていない" % ap.REASON_MAX,
    "lines": "理由は一行で書く（改行は不可）。何も書いていない",
}

_script = {}
_SHOW = threading.Lock()  # 中身を作る間（端末の道具の出力を受ける先を、一度に一つにする）


def _terminal():
    """端末の道具（scripts/review_proposals.py）。窓に出す中身を、端末の show と同じ元から作る。"""
    if "mod" not in _script:
        spec = importlib.util.spec_from_file_location("nest_review_proposals", REPO / "scripts" / "review_proposals.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _script["mod"] = mod
    return _script["mod"]


def label_of(target_id):
    return _terminal().label_of(target_id) if isinstance(target_id, str) else None


def is_display_code(code):
    return isinstance(code, str) and _terminal().is_display_code(code)


def _no_cut(text, i):
    """i の位置で切ってよくないか（合成の字・絵文字の途中）。"""
    ch = ord(text[i])
    if unicodedata.combining(text[i]) or ch in _JOINERS or 0xFE00 <= ch <= 0xFE0F or 0xE0100 <= ch <= 0xE01EF \
            or 0x1F3FB <= ch <= 0x1F3FF or 0xE0020 <= ch <= 0xE007F:
        return True
    prev = ord(text[i - 1])
    if prev in _JOINERS:
        return True
    if 0x1F1E6 <= ch <= 0x1F1FF and 0x1F1E6 <= prev <= 0x1F1FF:  # 国旗（二字で一つ）。前から数えて偶数番目の後でだけ切る
        run = 0
        while i - 1 - run >= 0 and 0x1F1E6 <= ord(text[i - 1 - run]) <= 0x1F1FF:
            run += 1
        return run % 2 == 1
    return False


def _cut(text, limit):
    """text を limit 字までで切る位置。文の切れ目（「。」と、その直後の閉じ括弧・【…】の印、改行）を先に使い、無ければ字数。"""
    best = 0
    for m in _BREAK.finditer(text):
        if m.end() > limit:
            break
        best = m.end()
    if best:
        return best
    i = limit
    # 字数で切るとき：閉じ括弧・句読点・「。」の直後の【…】の印が次の枚の頭に来ない位置、合成の字や絵文字の途中でない位置まで戻る
    while i > 1 and (text[i] in HEAD_NO or (text[i] == "【" and text[i - 1] in "。" + CLOSERS) or _no_cut(text, i)):
        i -= 1
    return i


def split(text, limit=PAGE_CHARS):
    """中身を、一枚 limit 字までの何枚かに分ける。つなぐと元の文と一字も違わない（足さない・削らない・並べ替えない）。"""
    pages, rest = [], text
    while len(rest) > limit:
        i = _cut(rest, limit)
        pages.append(rest[:i])
        rest = rest[i:]
    if rest or not pages:
        pages.append(rest)
    return pages


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load(driver, code, label, target_id, open_resource=None):
    """窓に出す中身と、窓を出す前の点検の結果を読む（読むだけ）。
    返り値 {"errors": [...]} か {"text": 中身, "evidence": (種類, 記録の ID の並び)}。"""
    term = _terminal()
    key = gw.key_of(label)
    with driver.session(database="neo4j") as s:
        rows = s.execute_read(lambda tx: [r.data() for r in tx.run(term.PENDING, labels=sorted(ap.DECIDABLE))])
        mine = [r for r in rows if r["label"] == label and r["node"].get(key) == target_id]
        if not mine:
            return {"errors": ["%s %s は未確定でない（承認済み・差し戻し済み・無い）。何も書いていない" % (label, target_id)]}
        if code not in mine[0]["codes"]:
            return {"errors": ["%s %s は、本人 %s の未確定に無い。何も書いていない" % (label, target_id, code)]}
        evidence = s.execute_read(ap.evidence_state, label, key, target_id)
    resource, lines = None, []
    from nest import resource_target
    with _SHOW, contextlib.ExitStack() as stack:
        if label == "Involvement" and open_resource is not None:  # 関わりの機関の名前は資源の側から引く（端末の show と同じ）
            try:
                resource = stack.enter_context(open_resource())
            except resource_target.Stop as e:  # 端末の道具と同じ：機関の名前を引けないまま承認させない。理由は設定の文で、中身を含まない
                return {"errors": ["%s。窓は出していない。何も書いていない" % e]}
        # 端末の道具の出力を、標準出力（受付と Claude Desktop をつなぐ線）に出さず、ここで受ける。この部品が読み込んだ写しの print だけを替える
        term.print = lambda *a, **k: lines.append(" ".join(str(x) for x in a))
        try:
            status = term._show(driver, label, target_id, resource, None if resource is not None else open_resource)
        finally:
            del term.print
    if status != 0:
        return {"errors": ["%s %s の中身を読めなかった。何も書いていない" % (label, target_id)]}
    return {"text": _with_note("本人 %s の未確定を確かめる（1 件）\n\n%s" % (code, "\n".join(lines)), evidence), "evidence": evidence}


def _within(fn, seconds=window.WRITE_SECONDS):
    """書き込みを seconds だけ待つ。返らない・誤りで終わったときは None（書かれたかどうかは分からない）。誤りの文は外に出さない。"""
    box = {}

    def run():
        try:
            box["out"] = fn()
        except Exception:
            box["out"] = None
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    return box.get("out")


def _stop(base, kind, reason=None, **more):
    errors = [UNAVAILABLE % reason] if kind == "unavailable" else [STOPS[kind]]
    return dict(base, errors=errors, window=kind, **more)


def review(driver, staff, code, target_id, token=None, open_resource=None):
    """一件の未確定について、確かめの窓を出す。承認ならその場で書く。差し戻しなら、理由の窓のための印を返す。
    token は続きの印（前の呼び出しで読み切れなかったとき）。返り値に、窓に出した中身は入れない。"""
    base = {"ok": False, "errors": [], "code": code, "decision": None}
    if not is_display_code(code):
        return dict(base, errors=["本人の仮名（C-と 6 字）の形でない。何も書いていない"])
    label = label_of(target_id)
    if label is None:
        return dict(base, errors=["承認・差し戻しの対象の ID の形でない。何も書いていない"])
    base["target"] = {"label": label, "id": target_id}
    start, seen_digest = 0, None
    if token:
        entry, why = STORE.take(token, window.now())
        if entry is None:
            return dict(base, errors=[why], restart=True)
        if entry["code"] != code or entry["id"] != target_id:
            return dict(base, errors=["続きの印は、別の本人・別の対象のもの。何も書いていない。印は使い切った。初めから確かめ直す"], restart=True)
        start, seen_digest = entry["seen"], entry["digest"]
    found = load(driver, code, label, target_id, open_resource)
    if found.get("errors"):
        return dict(base, errors=found["errors"])
    kind, records = found["evidence"]
    if kind == "pending":  # 職員が全部読んだ後に、承認のゲートで止まらないように（2027-01-01 河原さん）
        return dict(base, first=records, errors=["%s %s の根拠の記録が未確定（%s）。窓は出していない。先に根拠の記録を一件ずつ確かめる"
                                                 % (label, target_id, "・".join(records))])
    text = found["text"]
    mark = digest(text)
    if seen_digest is not None and seen_digest != mark:
        return dict(base, errors=[CHANGED], restart=True)
    texts = split(text)
    if start >= len(texts):
        return dict(base, errors=[CHANGED], restart=True)
    base["pages"] = len(texts)
    deadline = window.now() + window.WINDOW_SECONDS
    out = window.pages(TITLE, texts, deadline, start=start, can_approve=kind != "rejected")
    if out["kind"] in ("more", "timeout") and out.get("seen", 0) > 0:
        again = STORE.issue({"code": code, "id": target_id, "seen": out["seen"], "digest": mark}, window.now())
        note = "続きがある。%d 枚のうち %d 枚まで見た。何も書いていない" % (len(texts), out["seen"])
        if out["kind"] == "timeout":
            note = "時間切れ（窓は %d 秒で閉じる）。%d 枚のうち %d 枚まで見た。何も書いていない" % (window.WINDOW_SECONDS, len(texts), out["seen"])
        return dict(base, decision="more", seen=out["seen"], continueToken=again, errors=[note], window=out["kind"])
    if out["kind"] not in ("approve", "reject"):
        return _stop(base, out["kind"], out.get("reason"))
    if window.now() >= deadline:
        return _stop(base, "timeout")
    if out["kind"] == "reject":
        again = REJECT_STORE.issue({"code": code, "label": label, "id": target_id, "digest": mark}, window.now())
        return dict(base, decision="reject", rejectToken=again)
    now = load(driver, code, label, target_id, open_resource)  # 書く直前：窓に出した中身のままか
    if now.get("errors") or digest(now["text"]) != mark:
        return dict(base, errors=[CHANGED], restart=True)
    done = _within(lambda: ap.approve(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=done["errors"])
    return dict(base, ok=True, decision="approved", selfApproval=bool(done.get("selfApproval")),
                relations=len(done.get("relations") or []))


def _with_note(text, evidence):
    kind, records = evidence
    if kind == "rejected":
        return text + "\n\n根拠の記録がすべて差し戻し済み（%s）。この対象は承認できない。差し戻すか、やめる" % "・".join(records)
    return text


def reason_problem(text):
    """打たれた理由が使えないときの種類（empty・short・long・lines）。使えれば None。"""
    if "\n" in text or "\r" in text:
        return "lines"
    kept = text.strip()
    if not kept:
        return "empty"
    if len(kept) < REASON_MIN:
        return "short"
    if len(kept) > ap.REASON_MAX:
        return "long"
    return None


def reason(driver, staff, code, token, open_resource=None):
    """理由を打つ窓を出し、打たれた理由で差し戻す。token は、確かめの窓で「差し戻す」が選ばれたときの印。理由は返さない。"""
    base = {"ok": False, "errors": [], "code": code, "decision": None}
    if not is_display_code(code):
        return dict(base, errors=["本人の仮名（C-と 6 字）の形でない。何も書いていない"])
    entry, why = REJECT_STORE.take(token, window.now())
    if entry is None:
        return dict(base, errors=[why], restart=True)
    if entry["code"] != code:
        return dict(base, errors=["差し戻しの印は、別の本人のもの。何も書いていない。印は使い切った。初めから確かめ直す"], restart=True)
    label, target_id, mark = entry["label"], entry["id"], entry["digest"]
    base["target"] = {"label": label, "id": target_id}

    def keep():
        return REJECT_STORE.issue({"code": code, "label": label, "id": target_id, "digest": mark}, window.now())
    deadline = window.now() + window.WINDOW_SECONDS
    prompt = ("%s を差し戻す理由を打つ（%d 字まで）。\n承認する人の控えとして記録に残る。Claude には渡らない。人の名前は書かない"
              % (target_id, ap.REASON_MAX))
    out = window.ask_text(TITLE, prompt, window.REJECT, deadline)
    if out["kind"] == "busy":
        return _stop(base, "busy", rejectToken=keep())
    if out["kind"] == "timeout":
        return _stop(base, "timeout", rejectToken=keep())
    if out["kind"] != "typed":
        return _stop(base, out["kind"], out.get("reason"))
    problem = reason_problem(out["text"])
    if problem:
        return dict(base, errors=[REASON_STOPS[problem]], reason=problem, rejectToken=keep())
    if window.now() >= deadline:
        return _stop(base, "timeout", rejectToken=keep())
    now = load(driver, code, label, target_id, open_resource)
    if now.get("errors") or digest(now["text"]) != mark:
        return dict(base, errors=[CHANGED], restart=True)
    kept = out["text"].strip()
    done = _within(lambda: ap.reject(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex, reason=kept))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=["差し戻しをゲートが止めた。何も書いていない。管理者が確かめる"])
    return dict(base, ok=True, decision="rejected", dependents=done.get("dependents") or [],
                relations=len(done.get("relations") or []))
