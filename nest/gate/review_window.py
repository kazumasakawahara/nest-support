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
    return {"Inactive": "（差し戻し済み）", "Pending": "（未確定）"}.get(e.get("status"), "")


def _name(node):
    name = " ".join(x for x in (node.get("familyName"), node.get("givenName")) if x)
    kana = " ".join(x for x in (node.get("familyNameKana"), node.get("givenNameKana")) if x)
    if not name and not kana:
        return "登録なし"
    return "%s（%s）" % (name, kana) if name and kana else name or kana


def _relation(r):
    from nest import semantics
    return "本人 %s の%s" % (r["code"], semantics.enum_names()["clientRelationKind"].get(r["kind"], r["kind"]))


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


def compose(raw, places):
    """窓に出す文（頭の行と末尾の ID の行を除く）。計画の 4 の形。英語の値・由来・機関の番号を出さない。"""
    from nest import semantics
    label, node = raw["label"], raw["node"]
    if label == "ChangeProposal":
        return _compose_change(raw, places)
    out = [_head(label, node)]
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
    out.append("同じ記録を根拠にする、ほかの未確定：%d 件" % raw.get("others", 0))
    return "\n".join(out)


def _short(text):
    text = " ".join(str(text).split())
    return text if len(text) <= RECAP_CHARS else text[:RECAP_CHARS] + "…"


def recap(raw):
    """最後の一枚（承認のボタンがある枚）にもう一度出す、確かめているもの：事実の文。人は名前と続柄、記録は引用の初めの部分。"""
    label, node = raw["label"], raw["node"]
    if label == "ChangeProposal":
        found = ap.gv.payload_of(node.get("payload"))
        main = ap.change_subject((raw.get("change") or {}).get("label"), (raw.get("change") or {}).get("node"))[2]
        return "確かめているもの：%s　%s　終わりの日 %s" % (_change_head(raw), _short(main or ""), found["validTo"] if found else "読めない")
    head = "確かめているもの：%s" % _head(label, node)
    if label == "Record":
        return "%s　「%s」" % (head, _short(node.get("quote") or ""))
    if label == "Person":
        relations = raw.get("relations") or []
        return "%s　%s%s" % (head, _name(node), "／%s" % _relation(relations[0]) if relations else "")
    main = SHAPES.get(label, (None, None))[1]
    return "%s　%s" % (head, _short(node[main])) if main and node.get(main) not in (None, "") else head


def _found(raw, body):
    """窓に出すものの一式。text は分ける元の文、head・foot・recap は枚ごとに繰り返す行。"""
    found = {"text": _with_note(body, raw["state"]), "head": "%s の未確定を確かめる（1 件）" % raw["code"],
             "foot": "（対象の ID：%s）" % raw["id"], "recap": recap(raw), "evidence": raw["state"]}
    if raw["label"] == "ChangeProposal":  # 窓が見た、対象の今の終わりの日。書く直前に、ゲートが同じかを確かめる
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
        if not mine:
            return {"errors": ["%s %s は未確定でない（承認済み・差し戻し済み・無い）。何も書いていない" % (label, target_id)]}
        if code not in mine[0]["codes"]:
            return {"errors": ["%s %s は、本人 %s の未確定に無い。何も書いていない" % (label, target_id, code)]}
        raw = {"code": code, "label": label, "id": target_id, "node": {k: _plain(v) for k, v in dict(mine[0]["node"]).items()},
               "evidence": [], "record": None, "relations": [], "toldOther": 0, "orgs": [], "twins": [], "others": 0,
               "state": s.execute_read(ap.evidence_state, label, key, target_id)}
        if label == "Person":
            relations = s.execute_read(ap.relations, target_id)
            raw["relations"] = [dict(r, evidence=[_with_providers(s, e) for e in r.get("evidence") or []]) for r in relations]
            skip = sorted({e["recordId"] for r in relations for e in r.get("evidence") or []})
            told = s.execute_read(lambda tx: [r["n"] for r in tx.run(TOLD_OTHER, id=target_id, skip=skip)])
            raw["toldOther"] = told[0] if told else 0
            return raw
        quotes = s.execute_read(ap._quotes, label, key, target_id)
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
    kind, records = found["evidence"]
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
    out = window.pages(TITLE, texts, deadline, start=start, can_approve=kind != "rejected")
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
    now = load(driver, code, label, target_id, open_resource)  # 書く直前：窓に出した中身のままか
    if now.get("errors") or mark_of(now) != mark:
        return dict(base, errors=[CHANGED], restart=True)
    saw = {"expect": found["expect"]} if "expect" in found else {}  # 失効の案：窓が見た終わりの日を渡す
    done = _within(lambda: ap.approve(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex, **saw))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=done["errors"])
    out = dict(base, ok=True, decision="approved", selfApproval=bool(done.get("selfApproval")),
               relations=len(done.get("relations") or []))
    if done.get("changes"):  # 失効の案を当てた対象（ラベルと ID だけ。日付・事実の文は返さない）
        out["applied"] = [{"label": c["label"], "id": c["id"]} for c in done["changes"]]
    return out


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
    if now.get("errors") or mark_of(now) != mark:
        return dict(base, errors=[CHANGED], restart=True)
    kept = out["text"].strip()
    done = _within(lambda: ap.reject(driver, staff, base["target"], "req-window-" + uuid.uuid4().hex, reason=kept))
    if done is None:
        return dict(base, errors=[UNKNOWN], unknown=True)
    if not done["ok"]:
        return dict(base, errors=["差し戻しをゲートが止めた。何も書いていない。管理者が確かめる"])
    return dict(base, ok=True, decision="rejected", dependents=done.get("dependents") or [],
                relations=len(done.get("relations") or []))
