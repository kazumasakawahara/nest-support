"""候補の印（2026-12-30 河原さん。台帳 G-132・G-133）。提供元（provider_choice）と関わりの機関（org_link）が同じものを使う。

- 印は推測できない文字列。受付が、印ごとに「何の候補を、誰に、いつまで」を控える。控えはこのプロセスのメモリにだけ置く
- 一度だけ、短い時間（VALID_SECONDS）だけ有効。使えば、通っても止まっても捨てる
- 選ぶのは、受付が Mac に出す窓（window）で、職員が行う（案 B。2026-12-31 河原さん。台帳 G-148）。候補の中身と、選んだ機関 ID は
  Claude を通らない。窓の時間（一覧と確かめを合わせて window.WINDOW_SECONDS）を過ぎたら、選んでいても書かない
"""
import secrets

from nest.gate import window

VALID_SECONDS = 300
MISSING = "候補の印が無いか、使用済み（印は一度だけ使える）"
# 2026-12-31 河原さん（台帳 G-152）：Claude Desktop は受付を二組動かすことがある。控えは組ごとなので、印を出した組と別の組に
# 届くと、その組には印が無い。使い切った印とは見分けられないので、同じ文で、起こりうることとやり直し方を伝える
TWO_GATES = ("受付が二組動いていると、印を出した組と別の組に届いて、印が無いと出ることがある。何も書いていない。"
             "やり直しても同じなら、管理者に知らせる")


class Store(dict):
    """印 → 控え。メモリの中だけ。name は、断るときの文に出す印の呼び名（候補の印・続きの印・差し戻しの印）。"""

    def __init__(self, name="候補の印"):
        super().__init__()
        self.name = name

    def sweep(self, now):
        for token in [t for t, e in self.items() if e["expires"] < now]:
            del self[token]

    def issue(self, entry, now):
        self.sweep(now)
        token = secrets.token_urlsafe(24)
        self[token] = dict(entry, expires=now + VALID_SECONDS)
        return token

    def take(self, token, now):
        """印を使う（捨てる）。返り値 (控え, 止める理由)。"""
        entry = self.pop(token, None) if isinstance(token, str) else None
        self.sweep(now)
        if entry is None:
            return None, MISSING.replace("候補の印", self.name, 1) + "。" + TWO_GATES
        if entry["expires"] < now:
            return None, "%sの有効な時間（%d 秒）を過ぎた" % (self.name, VALID_SECONDS)
        return entry, None


TITLE = "nest 書き込み受付"
UNSELECTABLE = "（見分けられないので選べない）"
TRUNCATED = "候補が多く、全部は出ていない。"
STOPS = {
    "declined": "職員が窓で選ばなかった（「%s」か「%s」）。何も書いていない" % (window.NONE, window.CANCEL),
    "refused": "職員が窓で選んだ機関は、名前も所在地も見分ける情報も同じ機関がほかにあり、見分けられない。選べない。何も書いていない",
    "timeout": "時間切れ（窓は %d 秒で閉じる）。何も書いていない。もう一度出す。%s" % (window.WINDOW_SECONDS, window.HIDDEN),
    "busy": "別の窓が開いている。その窓が閉じるまで、新しい窓を出さない。何も書いていない（候補の印は使っていない）",
    "closed": "受付が終わるところなので、窓を閉じた。何も書いていない",
}
UNAVAILABLE = "%s。何も書いていない。管理者が確かめる"


def stop(kind, reason=None):
    """窓で決まらなかったときの理由。返り値 {"kind", "errors"}。"""
    return {"kind": kind, "errors": [UNAVAILABLE % reason if kind == "unavailable" else STOPS[kind]]}


def row(candidate):
    """一覧の窓の一行。名前・所在地・見分ける情報。"""
    text = "%s｜%s｜%s" % (candidate["name"], candidate["location"], candidate["detail"])
    return text if candidate["selectable"] else text + UNSELECTABLE


def pick(prompt, candidates, confirm_text, write_button, deadline):
    """窓で、職員に候補から一つを選んでもらう。返り値 (選ばれた候補, None) か (None, 止まった理由 {"kind", "errors"})。
    confirm_text(候補) は、確かめの窓に出す文。deadline は window.now() の時刻で、過ぎていれば選んでいても通さない。"""
    out = window.ask(TITLE, prompt, [row(c) for c in candidates],
                     lambda i: confirm_text(candidates[i]) if candidates[i]["selectable"] else None, write_button, deadline)
    if out["kind"] != "chosen":
        return None, stop(out["kind"], out.get("reason"))
    if window.now() >= deadline:
        return None, stop("timeout")
    return candidates[out["index"]], None
