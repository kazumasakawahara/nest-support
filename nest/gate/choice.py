"""候補の印（2026-12-30 河原さん。台帳 G-132・G-133）。提供元（provider_choice）と関わりの機関（org_link）が同じものを使う。

- 印は推測できない文字列。受付が、印ごとに「何の候補を、誰に、いつまで」を控える。控えはこのプロセスのメモリにだけ置く
- 一度だけ、短い時間（VALID_SECONDS）だけ有効。使えば、通っても止まっても捨てる
"""
import re
import secrets
import unicodedata

VALID_SECONDS = 300


class Store(dict):
    """候補の印 → 控え。メモリの中だけ。"""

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
            return None, "候補の印が無いか、使用済み（印は一度だけ使える）"
        if entry["expires"] < now:
            return None, "候補の印の有効な時間（%d 秒）を過ぎた" % VALID_SECONDS
        return entry, None


def same(a, b):
    def norm(x):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", x)) if isinstance(x, str) else None
    return norm(a) is not None and norm(a) == norm(b)


def chosen_errors(candidates, org_id, shown_name, shown_location, shown_detail):
    """職員が選んだ機関（ID・名前・所在地・見分ける情報）が、控えた候補の一覧と合うか。止める理由の一覧と、選ばれた候補を返す。"""
    chosen = next((c for c in candidates if c["orgId"] == org_id), None)
    if chosen is None:
        return ["機関 ID %r は候補の一覧に無い（候補の中から職員が選んだ機関だけを通す）" % (org_id,)], None
    if not chosen["selectable"]:
        return ["機関 ID %s は、名前も所在地も見分ける情報も同じ機関がほかにあり、見分けられない。選べない" % org_id], chosen
    errors = []
    if not same(shown_name, chosen["name"]):
        errors.append("選んだ機関の名前が、機関 ID %s の名前（%s）と合わない" % (org_id, chosen["name"]))
    if not same(shown_location, chosen["location"]):
        errors.append("選んだ機関の所在地が、機関 ID %s の所在地（%s）と合わない" % (org_id, chosen["location"]))
    if not same(shown_detail, chosen["detail"]):
        errors.append("選んだ機関の見分ける情報が、機関 ID %s のもの（%s）と合わない" % (org_id, chosen["detail"]))
    return errors, chosen
