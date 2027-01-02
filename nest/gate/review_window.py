"""承認・差し戻しを、受付が Mac に出す窓で行う（L-エ。2027-01-01 河原さん。台帳 G-161〜G-163）。ゲートの一部。

- 職員が、Claude Desktop の会話ではなく、受付が出す窓で、一件の中身を読んで「承認する」「差し戻す」「やめる」を選ぶ。
  窓に出す中身（事実の文・引用・人や機関の名前）と、差し戻しの理由は、Claude に返さない
- 窓の文は、端末の show の写しにせず、ここで組み立てる（compose。2027-01-01 河原さん。台帳 G-164）。読む元（DB から取る所）は端末と共通。
  順は、本人の仮名 → 種類と危険度など → 事実の文 → 引用 → 確度／情報源 → 出どころと提供元 → 日付 → 同じ記録を根拠にするほかの未確定の件数。
  英語の値・由来・機関の番号は出さない。人の名前は窓にだけ出す。人の窓は続柄とその根拠の記録だけで、その人が話したほかの記録は件数だけ
- 機関の名前が要る中身（関わり・提供元の線がある記録・根拠の記録に提供元の線がある事実）は、資源の側を読めない・一つでも引けないとき、窓を出さない
- 一枚（PAGE_CHARS 字・PAGE_LINES 行）に収まらないときは、何枚かに分けて順に全部見せる。承認・差し戻しのボタンは最後の一枚にだけある。
  分けたものをつなぐと、元の文と一字も違わない（split）。どの枚にも本人の仮名（頭の行）と対象の ID（末尾の行）を出し、
  最後の一枚には、確かめているもの（事実の文。人は名前と続柄、記録は引用の初め）をもう一度出す（sheets。繰り返しの行は split の外）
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
- 失効の案（ChangeProposal。正典 v0.16。台帳 G-167）の窓は、前の事実の文・今と新しい終わりの日・終わりの日の出どころ・承認するとどう出るか・
  根拠の記録（引用を全部）・登録したときの根拠の記録の件数を出す。承認のとき、窓が見た今の終わりの日をゲートに渡す（書く直前に同じかを確かめる）
- 書くのはゲートの承認（approve.approve・approve.reject）。書き込みは window.WRITE_SECONDS まで待ち、返らなければ「分からない」
"""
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
PAGE_LINES = 20    # 一枚の行数の上限（Mac の試しで直す）
RECAP_CHARS = 60   # 最後の一枚に繰り返す事実の文の字数
REASON_MIN = 4     # 差し戻しの理由の短すぎ
TITLE = "nest 承認・差し戻し"
STORE = choice.Store("続きの印")
REJECT_STORE = choice.Store("差し戻しの印")  # 差し戻しの理由の窓のための印
WITHDRAW_STORE = choice.Store("取り消しの印")  # 取り消しの理由の窓のための印（正典 v0.17。台帳 G-170）
WITHDRAW = "取り消す"  # 取り消しの理由の窓のボタン

CLOSERS = "）)」』】〕］]》〉”’"
_BREAK = re.compile(r"。[%s]*(?:【[^【】\n]{0,20}】)*|\n" % re.escape(CLOSERS))
HEAD_NO = CLOSERS + "。、"  # 枚の頭に置かない字
_JOINERS = {0x200D}  # 合成の字・絵文字をつなぐ字（この後では切らない）

STOPS = {
    "declined": "職員が窓で「%s」を選んだ。何も書いていない" % window.CANCEL,
    "timeout": "時間切れ（窓は %d 秒で閉じる）。何も書いていない。%s" % (window.WINDOW_SECONDS, window.HIDDEN),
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


def _terminal():
    """端末の道具（scripts/review_proposals.py）。未確定の一覧の照会・ID の形の点検を、端末と同じ元から使う（文は写さない）。"""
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


def _line_end(text, lines):
    """lines 行目の終わり（改行の後）の位置。text が lines 行以内なら None。"""
    pos = -1
    for _ in range(lines):
        pos = text.find("\n", pos + 1)
        if pos < 0:
            return None
    return pos + 1 if pos + 1 < len(text) else None


def split(text, limit=PAGE_CHARS, lines=PAGE_LINES):
    """中身を、一枚 limit 字・lines 行までの何枚かに分ける。つなぐと元の文と一字も違わない（足さない・削らない・並べ替えない）。"""
    pages, rest = [], text
    while True:
        by_lines = _line_end(rest, lines)
        if len(rest) <= limit and by_lines is None:
            break
        i = by_lines if by_lines is not None and by_lines <= limit else _cut(rest, limit)
        pages.append(rest[:i])
        rest = rest[i:]
    if rest or not pages:
        pages.append(rest)
    return pages


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- 窓に出す文を組み立てる ----

LABELS = {"Record": "記録", "NgAction": "禁忌", "CarePreference": "推奨ケア", "Condition": "特性・診断", "Wish": "本人の願い",
          "LifeHistory": "生活の歴史", "CareRole": "親が担ってきた役割", "Certificate": "手帳・受給者証",
          "PublicAssistance": "年金・手当・生活保護", "Residence": "住まい", "SupportLog": "支援の記録", "Involvement": "関わり",
          "Person": "人", "Review": "確認の記録", "RetentionDecision": "保存の判断", "Client": "本人", "ChangeProposal": "変更の案"}
# ラベルごとの (頭の行の括弧に出す項目, 事実の文にする項目)
SHAPES = {"Record": ("kind", None), "NgAction": ("riskLevel", "action"), "CarePreference": ("category", "instruction"),
          "Condition": (None, "name"), "Wish": (None, "content"), "LifeHistory": (None, "episode"), "CareRole": (None, "name"),
          "Certificate": ("type", None), "PublicAssistance": ("type", None), "SupportLog": ("contactKind", None),
          "Involvement": ("kind", None), "Review": ("domain", None), "RetentionDecision": ("decision", None)}
# 窓でも出さない項目（電話・住所・生年月日、内部の値）。人の名前とかなは、人の窓の「名前」の行にだけ出す
HIDDEN = {"familyName", "givenName", "familyNameKana", "givenNameKana", "phone", "address", "birthDate", "sourceHash", "documentHash"}
RECORD_OWN = {"kind", "text", "quote", "certainty", "informantKind", "aboutDate", "heardOn", "receivedOn", "providerCertainty"}
DATES = (("aboutDate", "出来事の日"), ("heardOn", "聞いた日"), ("receivedOn", "書面を受けた日"))
NO_RESOURCE = "資源の DB を読めなかった。窓は出していない。何も書いていない。管理者が確かめる"
NO_NAME = "機関の名前を引けないものがある（%d 件）。窓は出していない。何も書いていない。管理者が資源の DB を確かめる"
PERSON_NODE = "MATCH (p:Person {personId: $id}) RETURN p AS node"
RELATIONS_HEAD = "続柄（人は承認済み）"   # 有効な人の未確定の続柄を確かめる窓の頭の行（2027-01-02 河原さん。台帳 G-180）
TOLD_OTHER = """MATCH (t:Record)-[:TOLD_BY]->(:Person {personId: $id})
WHERE t.status IN ['Pending', 'Active'] AND NOT t.recordId IN $skip
RETURN count(DISTINCT t) AS n"""
OTHERS = """MATCH (n:%s {%s: $id})-[:EVIDENCED_BY]->(:Record)<-[:EVIDENCED_BY]-(t)
WHERE t.status = 'Pending' AND t <> n
RETURN count(DISTINCT t) AS n"""


def _shown(label, key, value):
    """項目の値を、窓に出す言葉にする（列挙値は日本語の表示名。英語の値を出さない。表示名の無い値は、値のまま出す）。"""
    from nest import canon, semantics
    enum = canon.load(_terminal().SCHEMA)["enumBindings"].get("%s.%s" % (label, key))
    return semantics.enum_names().get(enum, {}).get(value, value) if enum else value


def _head(label, node):
    key = SHAPES.get(label, (None, None))[0]
    value = node.get(key) if key else None
    name = LABELS.get(label, "未確定のもの")
    return "%s（%s）" % (name, _shown(label, key, value)) if value not in (None, "") else name


def _fields(label, node, skip=()):
    """頭の行・事実の文・出さない項目のほかの項目を、正典の順で「  表示名：値」の行にする。"""
    from nest import canon, semantics
    spec = canon.load(_terminal().SCHEMA)["personal"]["nodes"].get(label, {"required": [], "optional": []})
    names = semantics.field_names().get(label, {})
    head, main = SHAPES.get(label, (None, None))
    out = []
    for key in spec["required"] + spec["optional"]:
        value = node.get(key)
        if key in (gw.key_of(label), head, main) or key in HIDDEN or key in skip or value in (None, ""):
            continue
        out.append("  %s：%s" % (names.get(key, "ほかの項目"), _shown(label, key, value)))
    return out


def _marks(certainty, informant):
    from nest import semantics
    names = semantics.enum_names()
    return "%s／%s" % (names["certainty"].get(certainty, certainty or "記載なし"), names["informantKind"].get(informant, informant or "記載なし"))


def _record_lines(e, places, extra=()):
    """記録の一件の行：引用 → 確度／情報源 → 出どころと提供元 → 日付。"""
    from nest import semantics
    out = ["  引用：「%s」" % (e.get("quote") or ""), "  確度／情報源：%s" % _marks(e.get("certainty"), e.get("informantKind"))]
    providers = list(e.get("providers") or [])
    source = semantics.source_of(e.get("informantKind"), e.get("provided") or bool(providers), e.get("told"), e.get("kind"))
    if source:
        out.append("  出どころ：%s" % source)
    for o in providers:
        p = places[o]
        out.append("  提供元（職員が選んだ機関）：%s・所在地 %s／見分ける情報：%s" % (p["name"], p["location"], p["detail"]))
    if providers:
        out.append("  書面に書かれた名前：%s" % (e.get("nameInDocument") or ap.NAME_NOT_HELD))
        if e.get("searchedName"):
            out.append("  職員が打った呼び名：%s" % e["searchedName"])
    out += list(extra)
    out += ["  %s：%s" % (name, e[key]) for key, name in DATES if e.get(key)]
    return out


def _state(e):
    from nest.gate import approve as ap
    if e.get("status") == "Inactive":  # 取り消したものは「取り消し済み」（2027-01-01 河原さん。台帳 G-174）
        return "（%s）" % ap.gone_word(e.get("ended"))
    return {"Pending": "（未確定）"}.get(e.get("status"), "")


def _name(node):
    name = " ".join(x for x in (node.get("familyName"), node.get("givenName")) if x)
    kana = " ".join(x for x in (node.get("familyNameKana"), node.get("givenNameKana")) if x)
    if not name and not kana:
        return "登録なし"
    return "%s（%s）" % (name, kana) if name and kana else name or kana


def _relation(r):
    from nest import semantics
    rank = "・順位 %s" % r["rank"] if r.get("rank") is not None else ""   # キーパーソンの順位（台帳 G-180）
    return "本人 %s の%s%s" % (r["code"], semantics.enum_names()["clientRelationKind"].get(r["kind"], r["kind"]), rank)


def _as_record(raw):
    """記録そのものを確かめるとき：項目は対象の記録から、線（提供元・話した人）は読んだ一件から。"""
    node = raw["node"]
    return dict(raw.get("record") or {}, **{k: node.get(k) for k in ("quote", "certainty", "informantKind", "kind",
                                                                    "aboutDate", "heardOn", "receivedOn")})


def _change_head(raw):
    """失効の案の頭の行：「失効の案（禁忌・生命に関わる）」。"""
    from nest import semantics
    change = raw.get("change") or {}
    name, shown, _ = ap.change_subject(change.get("label"), change.get("node"))
    kind = semantics.enum_names().get("changeKind", {}).get(raw["node"].get("kind"), "変更")
    return "%sの案（%s）" % (kind, "・".join(x for x in (name, shown) if x))


def _compose_change(raw, places):
    """失効の案（正典 v0.16。2027-01-01 河原さん。台帳 G-167）：種類と危険度 → 前の事実の文 → 終わりの日（今と新しい） → 出どころ →
    承認するとどう出るか → 根拠の記録（引用を全部） → この禁忌を登録したときの根拠の記録の件数。対象の ID は出さない。"""
    change = raw.get("change") or {}
    name, _, main = ap.change_subject(change.get("label"), change.get("node"))
    out = [_change_head(raw)]
    if main not in (None, ""):
        out.append("  %s" % main)
    out += ap.change_lines(change, raw["node"].get("payload"), raw.get("evidence") or [], raw.get("today"))
    if not raw.get("evidence"):
        out.append("根拠の記録：無い")
    for e in raw.get("evidence") or []:
        out.append("根拠の記録 %s%s" % (e["recordId"], _state(e)))
        out += _record_lines(e, places)
    out.append("この%sを登録したときの根拠の記録：%d 件（ここには出さない）" % (name, change.get("registered") or 0))
    return "\n".join(out)


# ---- 交代の案の窓（正典 v0.18。SEM-HND-01。2027-01-02 河原さん。台帳 G-183） ----
def _is_handover(raw):
    return raw["label"] == "ChangeProposal" and raw["node"].get("kind") == "Handover"


def _handover_plan(raw):
    return ap.handover_plan(raw.get("handover") or {})


def _handover_head(raw):
    """交代の案の頭の行：「交代の案（キーパーソン・順位 1）」。次の人のいない案は「終わりの案」。"""
    from nest import semantics
    plan = _handover_plan(raw)
    kind = semantics.enum_names()["clientRelationKind"].get(plan.get("kind"), "続柄")
    rank = "・順位 %s" % plan["rank"] if plan.get("rank") is not None else ""
    return "%sの案（%s%s）" % ("交代" if plan.get("next") or not plan.get("until") else "終わり", kind, rank)


def _compose_handover(raw, places):
    """交代の案：頭の行 → 前の人と今の続柄 → 終わりの日 → 次の人と今の続柄 → 始まりの日 → 今日の緊急時に出る人 → 根拠の記録（引用を全部）。
    人の ID は出さない。名前が出るのは、この窓だけ。"""
    import datetime
    from nest import semantics
    today = datetime.date.fromisoformat(raw["today"]) if raw.get("today") else semantics.today()
    out = [_handover_head(raw)]
    out += ap.handover_lines(raw.get("handover") or {}, _handover_plan(raw), raw.get("evidence") or [], today)
    if not raw.get("evidence"):
        out.append("根拠の記録：無い")
    for e in raw.get("evidence") or []:
        out.append("根拠の記録 %s%s" % (e["recordId"], _state(e)))
        out += _record_lines(e, places)
    return "\n".join(out)


def _recap_handover(raw):
    world, plan = raw.get("handover") or {}, _handover_plan(raw)
    prev = ap.person_name(world.get("prevNode"))
    if plan.get("next"):
        return "確かめているもの：%s　%sから、%sへ　%s から" % (_handover_head(raw), prev, ap.person_name(world.get("nextNode")), plan.get("since"))
    return "確かめているもの：%s　%s　%s まで" % (_handover_head(raw), prev, plan.get("until") or "読めない")


# ---- 取り消しの案の窓（正典 v0.17。SEM-WDR-01。2027-01-01 河原さん。台帳 G-170。計画の 3 と 6 の (オ)） ----
WITHDRAW_NOTE = ("  取り消しは、そもそも事実でなかったものに使う（取り違え・別人の書面・読み違い）。\n"
                 "  前は事実で、今は当てはまらなくなったものは、失効で扱う。")


def _back_lines(world, plan):
    """交代の取り消しの行（前の人が戻るか・次の人の線・今日の緊急時に出る人）。名前が出るのは、この窓だけ。"""
    import datetime
    from nest import semantics
    today = world.get("today")
    day = datetime.date.fromisoformat(today) if isinstance(today, str) else today or semantics.today()
    return ap.handover_back_lines(world, plan, day)


def _is_withdraw(raw):
    return raw.get("label") == "ChangeProposal" and (raw.get("node") or {}).get("kind") == "Withdraw"


def _fact_line(label, node):
    """「禁忌（生命に関わる）　卵を食べさせる」の形。事実の文の無いものは、頭だけ。"""
    main = SHAPES.get(label, (None, None))[1]
    head = _head(label, node or {})
    return "%s　%s" % (head, node[main]) if main and (node or {}).get(main) not in (None, "") else head


def _japan_day(text):
    """日時の文字を、日本の日付（YYYY-MM-DD）にする。読めなければ初めの 10 字。"""
    import datetime as dt
    from nest import semantics
    try:
        at = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        return (at.astimezone(semantics.JAPAN) if at.tzinfo else at).date().isoformat()
    except ValueError:
        return str(text)[:10]


def _valid_lines(subject, plan, today, pad):
    """失効の案を取り消すと、対象の終わりの日がどうなるか（計画の 6 の (オ)）。subject は失効の案の対象（禁忌・推奨ケア）。"""
    from nest import semantics
    name = ap.gv.CHANGE_TARGETS.get(subject.get("label"), "対象")
    before = semantics.iso_day(subject.get("validTo"))
    was = semantics.expired(before, today)
    out = ["%s今の終わりの日：%s" % (pad, "無い（有効）" if before is None else "%s（今は%s）" % (before, "失効" if was else "有効"))]
    same = next((u for u in plan["unchanged"] if u["id"] == subject.get("id")), None)
    if same:
        return out + ["%s取り消すと：終わりの日は変わらない。後の失効の案 %s が残る" % (pad, same["by"])]
    new = next((v for v in plan["validTo"] if v["id"] == subject.get("id")), None)
    if new is None:
        return out + ["%s対象ごと取り消す（終わりの日は決め直さない）" % pad]
    after = new["after"]
    will = semantics.expired(after, today)
    base = "%s取り消すと：終わりの日が%s" % (pad, "無くなる" if after is None else " %s に戻る" % after)
    if was and not will:
        to = ("緊急時の表示の、有効な禁忌に戻る" if subject.get("label") == "NgAction" else "有効な%sに戻る" % name) if after is None \
            else "%s までは、有効な%sとして出る" % (after, name)
        return out + [base, "%s【この%sは、また有効になる】%s" % (pad, name, to)]
    if not was and will:
        return out + [base, "%s【この%sは、失効になる】今日から、失効として出る" % (pad, name)]
    if was:
        return out + [base + "。失効のまま（失効の日付が変わる）"]
    return out + [base + ("。今も有効で、この先も有効のまま" if after is None else "。今も有効で、%s までは有効のまま" % after)]


def _restored_mark(world, plan):
    """最後の一枚にもう一度出す印：有効に戻るもの、失効に変わるもの（2027-01-01 河原さん。台帳 G-171）"""
    out = ""
    for key, words in (("restored", "また有効になる"), ("expired", "失効になる")):
        names = []
        for r in plan[key]:
            name = ap.gv.CHANGE_TARGETS.get(r["label"], "対象")
            if name not in names:
                names.append(name)
        out += "".join("　【この%sは、%s】" % (n, words) for n in names)
    return out


STATE_WORDS = {"Inactive": "差し戻し済みか、取り消し済み", "Pending": "未確定"}


def _stop_line(stop):
    """承認できない理由を、窓の言葉で（英語の値・ラベル・ID を出さない。2027-01-01 河原さん。台帳 G-171）。ゲートの理由の文は別にある。"""
    kind = stop.get("kind")
    name = ap.gv.CHANGE_TARGETS.get(stop.get("label")) or ap.gv.WITHDRAW_TARGETS.get(stop.get("label"), "対象")
    if kind == "shape":
        return "この案は、取り消しの案の形でない。管理者が確かめる"
    if kind == "missing":
        return "取り消す対象が見つからない。管理者が確かめる"
    if kind == "notMine":
        return "取り消す対象は、この本人の%sでない" % (ap.gv.withdraw_not_mine(stop.get("label")) if stop.get("label") in ap.gv.WITHDRAW_TARGETS else name)
    if kind == "notActive":
        return "取り消す対象は、有効でない（%s）。取り消せるのは、有効なものだけ" % STATE_WORDS.get(stop.get("status"), "状態を読めない")
    if kind == "notExpire":
        return "取り消す対象は、失効の案でも交代の案でもない。取り消せる変更の案は、承認済みの失効の案と交代の案だけ"
    if kind == "subjectNotActive":
        return "失効の案の対象（禁忌・推奨ケア）が有効でない。この失効の案は取り消せない"
    if kind == "dayMismatch":
        return "%sの終わりの日が、承認済みの失効の案から決まる日と合わない。管理者が確かめる" % name
    if kind == "laterHandover":   # 後の案の ID は出す（どれから取り消すかを、職員が読むため。2027-01-02 河原さん。台帳 G-184）
        return "同じ順位に、後から承認された交代・終わりの案がある（%s）。新しいものから順に取り消す" % "・".join(stop.get("ids") or [])
    return "この案は承認できない。管理者が確かめる"


def _domain_name(domain):
    from nest import semantics
    return semantics.enum_names().get("reviewDomain", {}).get(domain, "この領域")


def _emptied_line(domain, later):
    """取り消しの後、今日のものが 0 件になる領域の一行。始まりの日が先のものが残るときは、いちばん早い始まりの日と数を添える
    （2027-01-02 河原さん。台帳 G-177）。人の名前・ID は出さない。"""
    name = _domain_name(domain)
    if not later:
        return "  この後、有効な%sは 0 件になる。%sは「未確認」と出る。" % (name, name)
    what, unit = ("後見", "件") if domain == "Guardianship" else ("人", "人")
    first = len([d for d in later if d == later[0]])
    rest = "。その後から始まる%sが %d %s" % (what, len(later) - first, unit) if len(later) > first else ""
    return "  この後、今の%sは 0 件になる（%s から始まる%sが %d %s%s）。それまで、%sは「未確認」と出る。" % (
        name, later[0], what, first, unit, rest, name)


def _compose_withdraw(raw, places):
    """取り消しの案：何を取り消すか → 取り消しと失効の違い → 一緒に取り消すもの（一つずつ。数だけにしない） → 残すもの → 承認するとどう出るか。
    対象の ID・英語の値は出さない。止まる理由があるとき（plan の errors）は、承認のボタンを出さない（_found の blocked）。"""
    from nest import semantics
    world = raw.get("withdraw") or {}
    plan = ap.withdraw_plan(world)
    target = world.get("target") or {}
    label, node, today = target.get("label"), target.get("node") or {}, world.get("today")
    name = ap.gv.WITHDRAW_TARGETS.get(label, "対象")
    evidence = raw.get("evidence") or []
    if label == "Record":
        out = ["取り消しの案（記録）"]
        out += _record_lines(evidence[0], places) if evidence else ["  引用：「%s」" % (node.get("quote") or "")]
    elif label == "ChangeProposal" and target.get("kind") == "Handover":
        out = ["取り消しの案（承認済みの交代の案）"]
        if not plan["errors"]:
            out += ["  " + x for x in _back_lines(world, plan)]
    elif label == "ChangeProposal":
        subject = target.get("subject") or {}
        out = ["取り消しの案（承認済みの失効の案）", "  %s" % _fact_line(subject.get("label"), subject.get("node"))]
        if not plan["errors"]:
            out += _valid_lines(subject, plan, today, "  ")
    else:
        _, shown, main = ap.change_subject(label, node)
        out = ["取り消しの案（%s）" % "・".join(x for x in (name, shown) if x)]
        if main not in (None, ""):
            out.append("  %s" % main)
    if plan["errors"]:
        return "\n".join(out + ["承認できない：%s" % _stop_line(s) for s in plan["stops"]] + ["差し戻すか、やめる"])
    out.append(WITHDRAW_NOTE)
    kept = []
    if label == "Record":
        by_id = {d["id"]: d for d in world.get("dependents") or []}
        reviews = {v["id"]: v for v in world.get("reviews") or []}
        people = {(r["personId"], r["kind"]): r for r in world.get("relations") or []}
        facts_out = {i["id"] for i in plan["items"]}
        lines, n = [], 0
        for item in [i for i in plan["items"][1:] if i["label"] != "Review"]:
            n += 1
            d = by_id.get(item["id"]) or {}
            if item["label"] == "ChangeProposal" and d.get("kind") == "Handover":   # 承認済みの交代の案（前の人が戻る）
                one = [h for h in plan["handovers"] if h["id"] == item["id"]]
                lines.append("  %d 交代の案（キーパーソン・順位 %s）" % (n, one[0]["rank"] if one else "?"))
                lines += ["    " + x for x in _back_lines(world, dict(plan, handovers=one))]
            elif item["label"] == "ChangeProposal":
                subject = d.get("subject") or {}
                lines.append("  %d 失効の案　%s" % (n, _fact_line(subject.get("label"), subject.get("node"))))
                lines += ["    対象ごと取り消す（終わりの日は決め直さない）"] if subject.get("id") in facts_out or subject.get("status") != "Active" \
                    else _valid_lines(subject, plan, today, "    ")
            else:
                lines.append("  %d %s" % (n, _fact_line(item["label"], d.get("node"))))
        for r in plan["relations"]:
            n += 1
            p = people.get((r["personId"], r["kind"])) or {}
            lines.append("  %d 続柄　%s　%s" % (n, _relation({"code": raw["code"], "kind": r["kind"]}),
                                            " ".join(x for x in (p.get("familyName"), p.get("givenName")) if x) or "名前の登録なし"))
        for item in [i for i in plan["items"][1:] if i["label"] == "Review"]:
            n += 1
            v = reviews.get(item["id"]) or {}
            lines.append("  %d 確認の記録（%s・確認した日 %s）" % (n, _domain_name(v.get("domain")), _japan_day(v.get("reviewedAt"))))
            if v.get("domain") in plan["unconfirmed"]:
                lines.append("    %sは、確認済み（0 件）から、未確認に変わる" % _domain_name(v.get("domain")))
        out += ["一緒に取り消すもの（この記録だけを根拠にしている。%d 件）" % n] + lines if n else ["一緒に取り消すもの：無い"]
        if plan["kept"]["facts"]:
            kept.append("  ほかに有効な根拠がある事実：%d 件（有効のまま残る）" % plan["kept"]["facts"])
        if plan["kept"]["pending"]:
            kept.append("  この記録を根拠にする未確定の事実：%d 件（未確定のまま残る。後で差し戻す）" % len(plan["kept"]["pending"]))
        siblings = len(plan["kept"]["siblings"]["active"]) + len(plan["kept"]["siblings"]["pending"])
        if siblings:
            kept.append("  同じ書面から入った、ほかの有効・未確定の記録：%d 件。別人の書面なら、残りも一件ずつ取り消す（未確定は差し戻す）" % siblings)
        done = "承認すると：上の記録%sは、どの表示にも出なくなる。数だけ出る。" % ("と %d 件" % n if n else "")
    else:
        handed = label == "ChangeProposal" and target.get("kind") == "Handover"
        what = "交代の案" if handed else "失効の案" if label == "ChangeProposal" else name
        for e in evidence:
            out.append("%sの根拠の記録 %s%s" % (what if label == "ChangeProposal" else "この" + name, e["recordId"], _state(e)))
            out += _record_lines(e, places)
        staying = len([e for e in evidence if e.get("status") == "Active"])
        if label in ("NgAction", "CarePreference") and staying:  # 2027-01-01 河原さん。台帳 G-171
            kept.append("  根拠の記録：%d 件（有効のまま残る）。記録そのものが取り違えなら、記録のほうを取り消す" % staying)
        if plan["kept"]["pendingChanges"]:
            kept.append("  この%sの未確定の失効の案：%d 件（未確定のまま残る。取り消しの後、差し戻す）" % (name, len(plan["kept"]["pendingChanges"])))
        done = "承認すると：この交代の案は、無かったことになる。" if handed else "承認すると：この失効の案は、無かったことになる。" if label == "ChangeProposal" \
            else "承認すると：この%sは、どの表示にも出なくなる。「取り消した%sが 1 件」と数だけ出る。" % (what, what)
    if kept:
        out += ["残すもの"] + kept
    out.append(done)
    out += [_emptied_line(d, (plan.get("later") or {}).get(d)) for d in plan["emptied"]]
    return "\n".join(out)


def _recap_withdraw(raw):
    world = raw.get("withdraw") or {}
    plan = ap.withdraw_plan(world)
    target = world.get("target") or {}
    label, node = target.get("label"), target.get("node") or {}
    if label == "Record":
        n = max(len(plan["items"]) - 1, 0) + len(plan["relations"])
        text = "確かめているもの：取り消しの案（記録）　「%s」%s" % (_short(node.get("quote") or ""), "　一緒に取り消すもの %d 件" % n if n else "")
    elif label == "ChangeProposal" and target.get("kind") == "Handover":
        h = (world.get("handovers") or {}).get(target.get("id")) or {}
        text = "確かめているもの：取り消しの案（承認済みの交代の案）　%s%s" % (
            ap.person_name(h.get("prevNode")), "から、%sへ" % ap.person_name(h.get("nextNode")) if h.get("next") else "（終わりだけ）")
    elif label == "ChangeProposal":
        subject = target.get("subject") or {}
        main = SHAPES.get(subject.get("label"), (None, None))[1]
        text = "確かめているもの：取り消しの案（承認済みの失効の案）　%s　%s" % (
            _head(subject.get("label"), subject.get("node") or {}), _short((subject.get("node") or {}).get(main) or ""))
    else:
        name, shown, main = ap.change_subject(label, node)
        text = "確かめているもの：取り消しの案（%s）　%s" % ("・".join(x for x in (name, shown) if x), _short(main or ""))
    return text + _restored_mark(world, plan)


def twin_lines(label, twins):
    """同じ記録を根拠にする、同じ内容の事実の行（台帳 G-173）：前に取り消した・差し戻したもの（日付と理由）と、危険度の違う同じ禁忌。
    理由は、窓と端末にだけ出す。受付の返事には入れない。"""
    from nest import semantics
    what, out, keep, drop = LABELS.get(label, label), [], [], []
    for t in twins or []:
        if t["kind"] == "risk":
            names, state = semantics.enum_names()["riskLevel"], "未確定" if t.get("status") == "Pending" else "有効"
            name = "%s：%s" % (names.get(t.get("riskLevel"), "記載なし"), t["id"])
            if t.get("lower"):  # 軽くなる案：重いほうを消す向きの案内をしない（2027-01-01 河原さん。台帳 G-174）
                keep.append("  今の危険度（%s）が正しければ、この案を差し戻す" % name)
                out.append("  危険度が下がる：%s → %s（同じ記録を根拠に、同じ禁忌が%s：%s）" % (
                    names.get(t.get("riskLevel"), "記載なし"), names.get(t.get("newRiskLevel"), "記載なし"), state, t["id"]))
                continue
            # 未確定のものは、取り消しの案が止まるので、差し戻しで扱う
            drop.append("  承認した後に、軽いほう（%s）を差し戻す（未確定のものは、取り消しでなく差し戻しで扱う）" % name
                        if t.get("status") == "Pending" else
                        "  承認した後に、軽いほう（%s）を取り消す（先に取り消すと、その間、緊急時に出ない）" % name)
            out.append("  同じ記録を根拠に、危険度の違う同じ禁忌が%s：%s（今の危険度：%s）" % (
                state, t["id"], names.get(t.get("riskLevel"), "記載なし")))
        else:
            word = "取り消" if t["kind"] == "withdrawn" else "差し戻"
            out.append("  同じ記録を根拠に、同じ内容の%sが前に%sされた：%s（%sした日 %s）理由：%s" % (
                what, word, t["id"], word, t["day"], t.get("reason") or "―（書いていない）"))
    # どれのことかが分かるように、古いものごとに一行で、対象の ID と危険度を書く（2027-01-02 河原さん。台帳 G-176）
    return out + keep + drop


def older_of(twins):
    """同じ記録を根拠にする、危険度の違う古い禁忌（ラベル・ID・状態・危険度の向き。事実の文も理由も入れない）。
    riskChange は、新しいほうが軽ければ Lower、重ければ Higher。古いほうをどうするかは、状態と向きで案内を分ける（台帳 G-174）。"""
    return [{"label": "NgAction", "id": t["id"], "status": t.get("status"), "riskChange": "Lower" if t.get("lower") else "Higher"}
            for t in twins or [] if t["kind"] == "risk"]


def compose(raw, places):
    """窓に出す文（頭の行と末尾の ID の行を除く）。計画の 4 の形。英語の値・由来・機関の番号を出さない。"""
    from nest import semantics
    label, node = raw["label"], raw["node"]
    if _is_withdraw(raw):
        return _compose_withdraw(raw, places)
    if _is_handover(raw):
        return _compose_handover(raw, places)
    if label == "ChangeProposal":
        return _compose_change(raw, places)
    out = [_person_head(raw) if label == "Person" else _head(label, node)]
    if label == "Record":
        e = _as_record(raw)
        if node.get("text") and node.get("text") != node.get("quote"):
            out.append("  要約：%s" % node["text"])
        extra = []
        if node.get("providerCertainty"):
            extra.append("  提供元の確度：%s" % _shown("Record", "providerCertainty", node["providerCertainty"]))
        if e.get("providers"):
            extra.append("  原文の提供元と、選んだ機関が違っていれば差し戻す")
        out += _record_lines(e, places, extra)
        out += _fields(label, node, skip=RECORD_OWN)
        out += ["  前に差し戻した同じ内容の記録：%s（差し戻した日 %s）理由：%s" % (t["id"], t["at"], t["reason"] or "―（書いていない）")
                for t in raw.get("twins") or []]
        out.append("この記録を根拠にする未確定：%d 件" % raw.get("others", 0))
        return "\n".join(out)
    if label == "Person":
        out.append("  名前：%s" % _name(node))
        out += _fields(label, node)
        names = semantics.enum_names()
        if not raw.get("relations"):
            out.append("続柄：無い")
        for r in raw.get("relations") or []:
            status = "" if r.get("status") == "Pending" else "・%s" % names["status"].get(r.get("status"), "状態の記載なし")
            out.append("続柄：%s（確度 %s%s）" % (_relation(r), names["certainty"].get(r.get("certainty"), r.get("certainty") or "記載なし"), status))
            for e in r.get("evidence") or []:
                out.append("続柄の根拠の記録 %s%s" % (e["recordId"], _state(e)))
                out += _record_lines(e, places)
        out += _scope_lines(raw)
        out.append("この人が話した、ほかの記録：%d 件（ここには出さない。それぞれ別に確かめる）" % raw.get("toldOther", 0))
        return "\n".join(out)
    main = SHAPES.get(label, (None, None))[1]
    if main and node.get(main) not in (None, ""):
        out.append("  %s" % node[main])
    out += _fields(label, node)
    if label == "Involvement":
        out += ["  機関：%s・所在地 %s／見分ける情報：%s" % (places[o]["name"], places[o]["location"], places[o]["detail"])
                for o in raw.get("orgs") or []] or ["  機関：機関未確定"]
    if not raw.get("evidence"):
        out.append("根拠の記録：無い")
    for e in raw.get("evidence") or []:
        out.append("根拠の記録 %s%s" % (e["recordId"], _state(e)))
        out += _record_lines(e, places)
    out += twin_lines(label, raw.get("factTwins"))
    out.append("同じ記録を根拠にする、ほかの未確定：%d 件" % raw.get("others", 0))
    return "\n".join(out)


def _person_head(raw):
    scope = raw.get("scope") or {}
    return RELATIONS_HEAD if scope.get("status") == "Active" else _head("Person", raw["node"])


def _scope_lines(raw):
    """人の窓の、何が変わるかの行（2027-01-02 河原さん。台帳 G-180）。ほかの本人のことは、件数だけ。"""
    scope = raw.get("scope") or {}
    out = []
    if scope.get("status") == "Active":
        out.append("承認・差し戻しで変わるのは、未確定の続柄（%d 本）だけ。人の状態は変えない" % scope.get("here", 0))
    if scope.get("elsewhere"):
        out.append("ほかの本人への未確定の続柄：%d 件（ここでは変えない。その本人を開いて確かめる）" % scope["elsewhere"])
        if scope.get("status") == "Pending":
            out.append("差し戻すと、この本人への続柄だけを差し戻す（人は未確定のまま残る）")
    return out


def _short(text):
    text = " ".join(str(text).split())
    return text if len(text) <= RECAP_CHARS else text[:RECAP_CHARS] + "…"


def recap(raw):
    """最後の一枚（承認のボタンがある枚）にもう一度出す、確かめているもの：事実の文。人は名前と続柄、記録は引用の初めの部分。"""
    label, node = raw["label"], raw["node"]
    if _is_withdraw(raw):
        return _recap_withdraw(raw)
    if _is_handover(raw):
        return _recap_handover(raw)
    if label == "ChangeProposal":
        found = ap.gv.payload_of(node.get("payload"))
        main = ap.change_subject((raw.get("change") or {}).get("label"), (raw.get("change") or {}).get("node"))[2]
        return "確かめているもの：%s　%s　終わりの日 %s" % (_change_head(raw), _short(main or ""), found["validTo"] if found else "読めない")
    head = "確かめているもの：%s" % (_person_head(raw) if label == "Person" else _head(label, node))
    if label == "Record":
        return "%s　「%s」" % (head, _short(node.get("quote") or ""))
    if label == "Person":
        relations = raw.get("relations") or []
        if (raw.get("scope") or {}).get("status") == "Active":   # 続柄だけを確かめる窓：未確定の続柄を先に
            relations = [r for r in relations if r.get("status") == "Pending"] or relations
        return "%s　%s%s" % (head, _name(node), "／%s" % _relation(relations[0]) if relations else "")
    main = SHAPES.get(label, (None, None))[1]
    return "%s　%s" % (head, _short(node[main])) if main and node.get(main) not in (None, "") else head


def _found(raw, body):
    """窓に出すものの一式。text は分ける元の文、head・foot・recap は枚ごとに繰り返す行。"""
    found = {"text": _with_note(body, raw["state"]), "head": "%s の未確定を確かめる（1 件）" % raw["code"],
             "foot": "（対象の ID：%s）" % raw["id"], "recap": recap(raw), "evidence": raw["state"]}
    if older_of(raw.get("factTwins")):
        found["older"] = older_of(raw.get("factTwins"))
    if _is_withdraw(raw):  # 窓が見た、外すものの指紋。書く直前に、ゲートが同じかを確かめる。止まる理由があれば、承認のボタンを出さない
        plan = ap.withdraw_plan(raw.get("withdraw") or {})
        found.update(expect={"withdraw": ap.withdraw_mark(plan)}, withdraw=True, blocked=bool(plan["errors"]))
    elif _is_handover(raw):  # 窓が見た、前の人・次の人の続柄の印。書く直前に、ゲートが同じかを確かめる。止まる理由があれば、承認のボタンを出さない
        plan = _handover_plan(raw)
        found.update(expect={"handover": plan["mark"]}, blocked=bool(plan["errors"]))
    elif raw["label"] == "ChangeProposal":  # 窓が見た、対象の今の終わりの日。書く直前に、ゲートが同じかを確かめる
        found["expect"] = {"validTo": (raw.get("change") or {}).get("validTo")}
    return found


def sheets(found):
    """窓の一枚ずつの文。どの枚にも本人の仮名（頭）と対象の ID（末尾）。二枚以上のとき、最後の一枚には確かめているものをもう一度出す。"""
    pieces = split(found["text"])
    out = []
    for n, piece in enumerate(pieces):
        again = found["recap"] + "\n\n" if len(pieces) > 1 and n == len(pieces) - 1 else ""
        out.append("%s\n\n%s%s\n\n%s" % (found["head"], again, piece, found["foot"]))
    return out


def mark_of(found):
    """窓に出す中身の全部の指紋（前に見た時と同じかを比べる）。"""
    return digest("\n".join((found["head"], found["text"], found["foot"])))


def _with_providers(s, e):
    orgs = s.execute_read(ap.record_providers, [e["recordId"]]).get(e["recordId"]) or []
    names = s.execute_read(ap.provider_names, e["recordId"]) if orgs else {}
    return dict(e, providers=orgs, nameInDocument=names.get("nameInDocument"), searchedName=names.get("searchedName"))


def _read(driver, code, label, target_id):
    """窓の文のもとになるものを、個人の側から読む（読むだけ）。返り値 {"errors": [...]} か、compose に渡す形。
    人（Person）は、続柄とその根拠の記録だけを読む。その人が話したほかの記録は、件数だけ。"""
    term = _terminal()
    key = gw.key_of(label)
    with driver.session(database="neo4j") as s:
        rows = s.execute_read(lambda tx: [r.data() for r in tx.run(term.PENDING, labels=sorted(ap.DECIDABLE))])
        mine = [r for r in rows if r["label"] == label and r["node"].get(key) == target_id]
        scope = s.execute_read(ap.person_scope, target_id, code) if label == "Person" else None
        if not mine and scope and scope["status"] == "Active" and scope["here"]:
            # 有効な人に足した、この本人への未確定の続柄（2027-01-02 河原さん。台帳 G-180）。人は未確定の一覧に出ない
            found = s.execute_read(lambda tx: [r.data() for r in tx.run(PERSON_NODE, id=target_id)])
            mine = [{"node": found[0]["node"], "codes": [code]}] if found else []
        if scope and scope["status"] == "Active" and not scope["here"]:   # 有効な人で、この本人への未確定の続柄が無い
            mine = []
        if not mine:
            return {"errors": ["%s %s は未確定でない（承認済み・差し戻し済み・無い）。何も書いていない" % (label, target_id)]}
        if code not in mine[0]["codes"]:
            return {"errors": ["%s %s は、本人 %s の未確定に無い。何も書いていない" % (label, target_id, code)]}
        raw = {"code": code, "label": label, "id": target_id, "node": {k: _plain(v) for k, v in dict(mine[0]["node"]).items()},
               "evidence": [], "record": None, "relations": [], "toldOther": 0, "orgs": [], "twins": [], "others": 0,
               "state": s.execute_read(ap.evidence_state, label, key, target_id, *([code] if label == "Person" else []))}
        if label == "Person":
            held = s.execute_read(ap.handover_hold, target_id, code)
            if held:   # 交代の一組に入っている未確定の続柄：人の窓は出さない（台帳 G-183）
                return {"errors": [held + "。窓は出していない"]}
            if scope:   # 何が変わるか（人と続柄か、続柄だけか）と、ほかの本人への未確定の続柄の件数
                stop = ap.person_mode(scope, "Approve")[0]
                if stop == ap.NOT_HERE:   # 続柄が、ほかの本人へのものだけ：窓を出さない（台帳 G-181）
                    return {"errors": [stop % target_id]}
                raw["scope"] = {"mode": ap.person_mode(scope, "Approve")[1], "here": scope["here"], "elsewhere": scope["elsewhere"],
                                "status": scope["status"]}
            relations = s.execute_read(ap.relations, target_id, code)
            raw["relations"] = [dict(r, evidence=[_with_providers(s, e) for e in r.get("evidence") or []]) for r in relations]
            skip = sorted({e["recordId"] for r in relations for e in r.get("evidence") or []})
            told = s.execute_read(lambda tx: [r["n"] for r in tx.run(TOLD_OTHER, id=target_id, skip=skip)])
            raw["toldOther"] = told[0] if told else 0
            return raw
        quotes = s.execute_read(ap._quotes, label, key, target_id)
        if _is_withdraw(raw):  # 取り消しの案：対象のまわり（一緒に外れるもの）を読む。根拠の線は無いので、対象の側の記録を読む
            world = s.execute_read(ap.withdraw_world, target_id)
            target = (world or {}).get("target")
            if not world or not target:
                return {"errors": ["ChangeProposal %s の対象を読めない。窓は出していない。何も書いていない。管理者が確かめる" % target_id]}
            raw["withdraw"] = world
            found = s.execute_read(ap._quotes, target["label"], gw.key_of(target["label"]), target["id"])
            if target["label"] == "Record":
                found = [q for q in found if q["recordId"] == target["id"]]
            raw["evidence"] = [_with_providers(s, q) for q in found]
            return raw
        if _is_handover(raw):  # 交代の案：前の人・次の人の今の様子と、日本の日付の「今日」を読む
            from nest import semantics
            world = s.execute_read(ap.handover_world, target_id)
            if not world or not world.get("prev") or not world.get("client"):
                return {"errors": ["ChangeProposal %s の対象を読めない。窓は出していない。何も書いていない。管理者が確かめる" % target_id]}
            raw["handover"] = world
            raw["today"] = semantics.today().isoformat()
            raw["evidence"] = [_with_providers(s, q) for q in quotes]
            return raw
        if label == "ChangeProposal":  # 失効の案：対象の今の様子と、日本の日付の「今日」も読む
            from nest import semantics
            row = s.execute_read(ap.change_target, target_id)
            if not row or not row.get("label") or not row.get("id"):
                return {"errors": ["ChangeProposal %s の対象を読めない。窓は出していない。何も書いていない。管理者が確かめる" % target_id]}
            raw["change"] = {"label": row["label"], "id": row["id"], "node": {k: _plain(v) for k, v in dict(row.get("node") or {}).items()},
                             "status": row.get("status"), "validTo": semantics.iso_day(row.get("validTo")),
                             "validFrom": semantics.iso_day(row.get("validFrom")), "registered": row.get("registered") or 0}
            raw["today"] = semantics.today().isoformat()
            raw["evidence"] = [_with_providers(s, q) for q in quotes]
            return raw
        if label == "Record":
            own = [q for q in quotes if q["recordId"] == target_id]
            raw["record"] = _with_providers(s, own[0] if own else {"recordId": target_id})
            raw["twins"] = [{"id": t["id"], "at": gw.day(t["at"]), "reason": t["reason"]} for t in s.execute_read(gw.rejected_twins, target_id)]
            raw["others"] = len(s.execute_read(ap.pending_dependents, label, target_id))
            return raw
        raw["evidence"] = [_with_providers(s, q) for q in quotes]
        raw["factTwins"] = s.execute_read(gw.fact_twins, label, target_id)
        others = s.execute_read(lambda tx: [r["n"] for r in tx.run(OTHERS % (label, key), id=target_id)])
        raw["others"] = others[0] if others else 0
        if label == "Involvement":
            raw["orgs"] = s.execute_read(lambda tx: [r["orgId"] for r in tx.run(ap.INVOLVEMENT_ORGS, id=target_id)])
    return raw


def _plain(value):
    """DB の日付などを、窓に出す文字にする。"""
    return value if value is None or isinstance(value, (str, int, float, bool, list)) else str(value)


def _org_ids(raw):
    records = [raw.get("record") or {}] + list(raw.get("evidence") or []) + [e for r in raw.get("relations") or [] for e in r.get("evidence") or []]
    return sorted(set(raw.get("orgs") or []) | {o for e in records for o in e.get("providers") or []})


def load(driver, code, label, target_id, open_resource=None):
    """窓に出すものと、窓を出す前の点検の結果を読む（読むだけ）。返り値 {"errors": [...]} か、_found の形。
    機関の名前が要る中身は、資源の側を読めない・一つでも引けないとき、窓を出さずに止める（2027-01-01 河原さん。台帳 G-164）。"""
    from nest import resource_target
    raw = _read(driver, code, label, target_id)
    if raw.get("errors"):
        return {"errors": raw["errors"]}
    orgs, places = _org_ids(raw), {}
    if orgs:
        if open_resource is None:
            return {"errors": [NO_RESOURCE]}
        try:
            with open_resource() as resource:
                places = ap._org_places(resource, orgs)
        except resource_target.Stop as e:  # 理由は設定の文で、中身を含まない
            return {"errors": ["%s。窓は出していない。何も書いていない" % e]}
        except Exception:  # 知らない誤りの文は外に出さない
            return {"errors": [NO_RESOURCE]}
        missing = [o for o in orgs if not (places.get(o) or {}).get("name")]
        if missing:
            return {"errors": [NO_NAME % len(missing)]}
    return _found(raw, compose(raw, places))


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
    kind, records = found["evidence"][:2]
    if kind == "pending":  # 職員が全部読んだ後に、承認のゲートで止まらないように（2027-01-01 河原さん）
        return dict(base, first=records, errors=["%s %s の根拠の記録が未確定（%s）。窓は出していない。先に根拠の記録を一件ずつ確かめる"
                                                 % (label, target_id, "・".join(records))])
    mark = mark_of(found)
    if seen_digest is not None and seen_digest != mark:
        return dict(base, errors=[CHANGED], restart=True)
    texts = sheets(found)
    if start >= len(texts):
        return dict(base, errors=[CHANGED], restart=True)
    base["pages"] = len(texts)
    deadline = window.now() + window.WINDOW_SECONDS
    out = window.pages(TITLE, texts, deadline, start=start, can_approve=kind != "rejected" and not found.get("blocked"))
    if out["kind"] in ("more", "timeout") and out.get("seen", 0) > 0:
        again = STORE.issue({"code": code, "id": target_id, "seen": out["seen"], "digest": mark}, window.now())
        note = "続きがある。%d 枚のうち %d 枚まで見た。何も書いていない" % (len(texts), out["seen"])
        if out["kind"] == "timeout":
            note = "時間切れ（窓は %d 秒で閉じる）。%d 枚のうち %d 枚まで見た。何も書いていない。%s" % (
                window.WINDOW_SECONDS, len(texts), out["seen"], window.HIDDEN)
        return dict(base, decision="more", seen=out["seen"], continueToken=again, errors=[note], window=out["kind"])
    if out["kind"] not in ("approve", "reject"):
        return _stop(base, out["kind"], out.get("reason"))
    if window.now() >= deadline:
        return _stop(base, "timeout")
    if out["kind"] == "reject":
        again = REJECT_STORE.issue({"code": code, "label": label, "id": target_id, "digest": mark}, window.now())
        return dict(base, decision="reject", rejectToken=again)
    if found.get("withdraw"):  # 取り消しの案は、ここでは書かない。理由を打つ窓（withdraw）で、理由と一緒に書く
        again = WITHDRAW_STORE.issue({"code": code, "label": label, "id": target_id, "digest": mark, "expect": found["expect"]}, window.now())
        return dict(base, decision="withdraw", withdrawToken=again)
    now = load(driver, code, label, target_id, open_resource)  # 書く直前：窓に出した中身のままか
    if now.get("errors") or mark_of(now) != mark:
        return dict(base, errors=[CHANGED], restart=True)
    saw = {"expect": found["expect"]} if "expect" in found else {}  # 失効の案：窓が見た終わりの日を渡す
    if label == "Person":   # 人：開いている本人を必ず渡す（その本人への続柄だけを変える。2027-01-02 河原さん。台帳 G-180）
        saw["client_code"] = code
    done = _within(lambda: ap.approve(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex, **saw))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=done["errors"])
    out = dict(base, ok=True, decision="approved", selfApproval=bool(done.get("selfApproval")),
               relations=len(done.get("relations") or []), **_decided(label, done))
    if done.get("changes"):  # 失効の案を当てた対象（ラベルと ID だけ。日付・事実の文は返さない）
        out["applied"] = [{"label": c["label"], "id": c["id"]} for c in done["changes"]]
    if done.get("handover"):  # 交代を当てた（人の ID と、次の人に残る順位だけ。名前・日付は返さない）
        h = done["handover"]
        out["handover"] = {"previousPersonId": h["previousPersonId"], "successorPersonId": h.get("successorPersonId"),
                           "personActivated": bool(h.get("personActivated")), "otherRanks": list(h.get("otherRanks") or [])}
    if found.get("older"):  # 危険度の違う古い禁忌（ラベル・ID・状態・危険度の向き）
        out["older"] = found["older"]
    return out


def _decided(label, done):
    """人を対象にしたときの、変えた種類（person・relations）と、ほかの本人への未確定の続柄の件数。ほかの本人の仮名・ID は入れない。"""
    if label != "Person" or "decided" not in done:
        return {}
    return {"decided": done["decided"], "remaining": int(done.get("remaining") or 0)}


def _with_note(text, evidence):
    from nest.gate import approve as ap
    kind, records, word = evidence
    if kind == "rejected":
        word = word or ap.GONE_EITHER
        return text + "\n\n根拠の記録がすべて%s（%s）。この対象は承認できない。差し戻すか、やめる" % (word, "・".join(records))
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
    if now.get("errors") or mark_of(now) != mark:
        return dict(base, errors=[CHANGED], restart=True)
    kept = out["text"].strip()
    more = {"client_code": code} if label == "Person" else {}
    done = _within(lambda: ap.reject(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex, reason=kept, **more))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=["差し戻しをゲートが止めた。何も書いていない。管理者が確かめる"])
    return dict(base, ok=True, decision="rejected", dependents=done.get("dependents") or [],
                relations=len(done.get("relations") or []), **_decided(label, done))


def withdraw(driver, staff, code, token, open_resource=None):
    """取り消しの理由を打つ窓を出し、打たれた理由で、取り消しの案を承認する（正典 v0.17。2027-01-01 河原さん。台帳 G-170）。
    token は、確かめの窓で「承認する」が選ばれたときの印。理由は返さない。返すのは、外したもの・残したもののラベルと ID だけ。"""
    base = {"ok": False, "errors": [], "code": code, "decision": None}
    if not is_display_code(code):
        return dict(base, errors=["本人の仮名（C-と 6 字）の形でない。何も書いていない"])
    entry, why = WITHDRAW_STORE.take(token, window.now())
    if entry is None:
        return dict(base, errors=[why], restart=True)
    if entry["code"] != code:
        return dict(base, errors=["取り消しの印は、別の本人のもの。何も書いていない。印は使い切った。初めから確かめ直す"], restart=True)
    label, target_id, mark, expect = entry["label"], entry["id"], entry["digest"], entry["expect"]
    base["target"] = {"label": label, "id": target_id}

    def keep():
        return WITHDRAW_STORE.issue({"code": code, "label": label, "id": target_id, "digest": mark, "expect": expect}, window.now())
    deadline = window.now() + window.WINDOW_SECONDS
    prompt = ("%s を承認して取り消す理由を打つ（%d 字まで）。例：別の人の書面を取り違えた\n"
              "記録に残り、管理者が端末で読む。Claude には渡らない。人の名前は書かない" % (target_id, ap.REASON_MAX))
    out = window.ask_text(TITLE, prompt, WITHDRAW, deadline)
    if out["kind"] == "busy":
        return _stop(base, "busy", withdrawToken=keep())
    if out["kind"] == "timeout":
        return _stop(base, "timeout", withdrawToken=keep())
    if out["kind"] != "typed":
        return _stop(base, out["kind"], out.get("reason"))
    problem = reason_problem(out["text"])
    if problem:
        return dict(base, errors=[REASON_STOPS[problem]], reason=problem, withdrawToken=keep())
    if window.now() >= deadline:
        return _stop(base, "timeout", withdrawToken=keep())
    now = load(driver, code, label, target_id, open_resource)  # 書く直前：窓に出した中身のままか
    if now.get("errors") or mark_of(now) != mark or now.get("expect") != expect:
        return dict(base, errors=[CHANGED], restart=True)
    kept = out["text"].strip()
    done = _within(lambda: ap.approve_withdraw(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex, kept, expect=expect))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=["取り消しの承認をゲートが止めた。何も変えていない。初めから確かめ直す（%s %s）" % (label, target_id)])
    found = done.get("withdrawn") or {}
    return dict(base, ok=True, decision="withdrawn", selfApproval=bool(done.get("selfApproval")),
                withdrawn=[{"label": i["label"], "id": i["id"]} for i in found.get("items") or []],
                relations=[{"label": "Person", "id": r["personId"]} for r in found.get("relations") or []],
                restored=[{"label": r["label"], "id": r["id"]} for r in found.get("restored") or []],
                handovers=list(found.get("handovers") or []),
                expired=[{"label": r["label"], "id": r["id"]} for r in found.get("expired") or []],
                kept={"facts": (found.get("kept") or {}).get("facts", 0), "pending": (found.get("kept") or {}).get("pending") or [],
                      "pendingChanges": (found.get("kept") or {}).get("pendingChanges") or [],
                      "siblings": (found.get("kept") or {}).get("siblings") or {"active": [], "pending": []}})
