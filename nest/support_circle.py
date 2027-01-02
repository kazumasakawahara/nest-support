"""L-3「支援の輪の確認事項」を、本人（仮名）ごとに HTML にする（2027-01-02 河原さん。計画 docs/proposals/2027-01-02-l3-support-circle-plan.md）。

読むだけ。DB につながない。入るのは、Claude が照会口で読んで作った材料のファイル（JSON）。
- 27 項目（7 章）を、元の文のまま全部並べる（元の文は nest/data/support-circle-v1.0.md。一字も変えない）
- 答えの欄（はい・いいえ）は空ける。答えを受け取る所が無い（材料に、決めた形に無い項目があれば止める）
- 項目ごとに「記録から分かること」（無ければ「記録からは分からない」）と「記録者の見立て（案）」を分ける
- 本人は仮名だけ。実名・かな・電話・住所・生年月日の項目、文の中の電話番号・メール・生年月日の形があれば止める
- 禁忌は有効・未確定・「失効（日付）」に分ける。0 件は、確認の記録があるときだけ「確認済み（0 件）」。確認した日と立場を添える
文の中に書かれた名前と住所は、形が決まらないので、ここでは見つけられない（スキルの決まりと、職員が読むことで守る）。
"""
import datetime as dt
import html
import re
from pathlib import Path

from nest import pseudonym, semantics

SOURCE = Path(__file__).resolve().parent / "data" / "support-circle-v1.0.md"
VERSION = "v1.0"
CODE = re.compile(r"C-[0-9A-Z]{6}")
SENSITIVE = ("familyName", "givenName", "familyNameKana", "givenNameKana", "phone", "address", "birthDate")  # 照会口が返さない項目と同じ
TOP_KEYS = ("displayCode", "ngActions", "reviews", "items")
ITEM_KEYS = ("known", "view")
KNOWN_KEYS = ("text", "evidence")
EVIDENCE_KEYS = ("recordId", "certainty", "informantKind", "heardOn", "aboutDate", "kind", "provided", "told", "toldBy")
SHAPES = ("メール", "電話番号", "生年月日")   # 文の中に見つけたら止める形（nest/pseudonym.py の規則のうち、この三つ）
DOMAINS = (("NgAction", "禁忌"), ("CarePreference", "推奨ケア"), ("KeyPerson", "キーパーソン"), ("Guardianship", "後見"),
           ("Certificate", "手帳・受給者証"), ("CareRole", "親の担ってきた役割"))
EMPTY_ANSWER = "□ はい　□ いいえ"
UNKNOWN = "記録からは分からない"
VIEW = "記録者の見立て（案）"
NO_EVIDENCE = "根拠の記録の添えなし"


class Stop(Exception):
    """止める。ファイルを作らない。"""

    def __init__(self, errors):
        super().__init__("\n".join(errors))
        self.errors = list(errors)


def chapters():
    """元の文から、章と項目を読む。[{no, title, items: [{id: "1-1", text, note}]}]。文は一字も変えない。"""
    out = []
    for line in SOURCE.read_text(encoding="utf-8").splitlines():
        head = re.fullmatch(r"## (\d+)\. (.+)", line)
        if head:
            out.append({"no": int(head.group(1)), "title": head.group(2), "items": []})
        elif line.startswith("- [ ] ") and out:
            chapter = out[-1]
            chapter["items"].append({"id": "%d-%d" % (chapter["no"], len(chapter["items"]) + 1), "text": line[6:], "note": None})
        elif line.startswith("  > ") and out and out[-1]["items"]:
            out[-1]["items"][-1]["note"] = line[4:]
    return out


def _sensitive(value, where, errors):
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in SENSITIVE:
                errors.append("%s に、実名・かな・電話・住所・生年月日の項目（%s）がある。出していない" % (where, key))
            _sensitive(inner, where, errors)
    elif isinstance(value, list):
        for inner in value:
            _sensitive(inner, where, errors)


def _shapes(text, where, errors):
    """文の中の、電話番号・メール・生年月日の形。見つけた文の中身は、理由に出さない。"""
    if not isinstance(text, str):
        return
    for what in dict.fromkeys(name for name, pattern, _ in pseudonym.RULES if name in SHAPES and pattern.search(text)):
        errors.append("%s の文に、%sの形がある。出していない。その所を外して、材料を作り直す" % (where, what))


def _extra(value, allowed, where, errors):
    for key in value:
        if key not in allowed and key not in SENSITIVE:
            errors.append("%s に、決めた形に無い項目（%s）がある。出していない（答えを書く欄は、材料に無い。答えは職員が紙に書く）" % (where, key))


def check(material):
    """材料の点検。止める理由の一覧（空なら通る）。"""
    errors = []
    if not isinstance(material, dict):
        return ["材料のファイルの形が違う（一番外側は、項目と値の組）"]
    code = material.get("displayCode")
    if not isinstance(code, str) or not CODE.fullmatch(code):
        errors.append("本人の仮名（displayCode。C- と英数字 6 文字）が無いか、形が違う。名前や ID では出さない")
    _extra(material, TOP_KEYS, "材料", errors)
    _sensitive(material, "材料", errors)
    for key in ("ngActions", "reviews"):
        if not isinstance(material.get(key, []), list):
            errors.append("%s は、照会の結果の行の一覧で渡す" % key)
    for n, row in enumerate(material.get("ngActions") or [] if isinstance(material.get("ngActions", []), list) else [], 1):
        for field in ("action", "reason"):
            _shapes((row or {}).get(field) if isinstance(row, dict) else None, "禁忌の %d 件目" % n, errors)
    items = material.get("items", {})
    if not isinstance(items, dict):
        return errors + ["items は、項目の番号（1-1 など）ごとの組で渡す"]
    known_ids = {i["id"] for c in chapters() for i in c["items"]}
    for item_id, item in items.items():
        where = "項目 %s" % item_id
        if item_id not in known_ids:
            errors.append("%s は、27 項目に無い番号（1-1 から 7-5 まで）" % where)
            continue
        if not isinstance(item, dict):
            errors.append("%s の形が違う" % where)
            continue
        _extra(item, ITEM_KEYS, where, errors)
        if "view" in item and item["view"] is not None and not isinstance(item["view"], str):
            errors.append("%s の見立ては、一つの文章で渡す" % where)
        _shapes(item.get("view"), where, errors)
        known = item.get("known", [])
        if not isinstance(known, list):
            errors.append("%s の known は、一覧で渡す" % where)
            continue
        for entry in known:
            if not isinstance(entry, dict) or not isinstance(entry.get("text"), str) or not entry["text"].strip():
                errors.append("%s の「記録から分かること」の一件に、文（text）が無い" % where)
                continue
            _extra(entry, KNOWN_KEYS, where, errors)
            _shapes(entry["text"], where, errors)
            evidence = entry.get("evidence")
            if evidence is not None and not isinstance(evidence, dict):
                errors.append("%s の根拠（evidence）の形が違う" % where)
            elif evidence:
                _extra(evidence, EVIDENCE_KEYS, where + " の根拠", errors)
    return list(dict.fromkeys(errors))


def _e(text):
    return html.escape("" if text is None else str(text))


def _bold(text):
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", _e(text))


def _japan_day(value):
    """日時（UTC などの時差つきの文字列）を、日本の日付（YYYY-MM-DD）にする。読めなければ、初めの 10 文字。"""
    if not value:
        return None
    text = str(value)
    try:
        moment = dt.datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", text).replace("Z", "+00:00"))
    except ValueError:
        return text[:10]
    return (moment.astimezone(semantics.JAPAN) if moment.tzinfo else moment).date().isoformat()


def _names(group, values):
    names = semantics.enum_names().get(group, {})
    return "・".join(names.get(v, str(v)) for v in values if v)


def _evidence(evidence):
    if not evidence:
        return NO_EVIDENCE
    parts = [evidence.get("recordId") or "記録の ID なし"]
    if evidence.get("certainty") or evidence.get("informantKind"):
        parts.append(semantics.marks(evidence.get("certainty"), evidence.get("informantKind")))
    if evidence.get("heardOn"):
        parts.append("聞いた日 %s" % semantics.iso_day(evidence["heardOn"]))
    source = semantics.source_of(evidence.get("informantKind"), evidence.get("provided"), evidence.get("told"), evidence.get("kind"))
    if source:
        parts.append(source)
    return "／".join(parts)


def _split(rows, today):
    """禁忌を、有効・未確定・失効に分ける（失効は、終わりの日が昨日以前。当日までは有効）。"""
    active, pending, expired = [], [], []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if semantics.expired(row.get("validTo"), today):
            expired.append(row)
        elif row.get("status") == "Pending":
            pending.append(row)
        else:
            active.append(row)
    return active, pending, expired


def _asked(row):
    kinds = _names("informantKind", row.get("informantKinds") or [])
    return "確かめた日 %s／聞いた相手の立場：%s" % (_japan_day(row.get("lastReviewedAt")), kinds or "記録が無い")


def _status(domain, name, row, split):
    """領域ごとの確認の状況の一行。0 件のときの言い方は、照会の confirmed で決める（時刻を自分で比べない）。"""
    row = row or {}
    reviewed = _japan_day(row.get("lastReviewedAt"))
    if domain == "NgAction":
        active, pending, expired = split
        if not active and not pending and expired:   # 有効 0 件で、失効だけ：失効の後の確認が要る
            last = max(semantics.iso_day(x.get("validTo")) for x in expired)
            if row.get("confirmed") and reviewed and reviewed > last:
                return "%s：確認済み（有効 0 件）（%s）" % (name, _asked(row))
            return "%s：未確認（失効の後の確認が無い）" % name
        if not active and not pending and row.get("confirmed"):
            return "%s：確認済み（0 件）（%s）" % (name, _asked(row))
    if row.get("confirmed"):
        if domain == "NgAction":
            return "%s：確認あり（%s）" % (name, _asked(row))
        return "%s：確認あり（%s）。0 件のときは「確認済み（0 件）」と言える" % (name, _asked(row))
    why = []
    if row.get("withdrawn"):
        why.append("取り消した%sが %d 件" % (name, row["withdrawn"]))
    if row.get("ended"):
        why.append("終わった人が %d 人" % row["ended"] if domain == "KeyPerson" else "終わった%sが %d 件" % (name, row["ended"]))
    return "%s：未確認%s" % (name, "（%s）" % "・".join(why) if why else "")


def _ng_line(row, today, expired=False):
    risk = _names("riskLevel", [row.get("riskLevel")])
    text = _e(row.get("action"))
    if expired:
        return "<li>%s　失効（%s まで）</li>" % (text, _e(semantics.iso_day(row.get("validTo"))))
    marks = "（未確定）" if row.get("status") == "Pending" else ""
    until = "（%s まで有効）" % _e(semantics.iso_day(row["validTo"])) if row.get("validTo") else ""
    reason = "　理由：%s" % _e(row["reason"]) if row.get("reason") else ""
    evidence = "".join('<div class="ev">根拠：%s</div>' % _e(_evidence(e)) for e in row.get("evidence") or [] if e and e.get("recordId"))
    return "<li>%s%s%s　［%s］%s%s</li>" % (text, marks, until, _e(risk), reason, evidence)


CSS = """@page { size: A4; margin: 14mm 13mm; }
body { font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic", "Noto Sans CJK JP", sans-serif; font-size: 10.5pt; line-height: 1.6; color: #111; }
h1 { font-size: 16pt; margin: 0 0 2mm; }
h2 { font-size: 12.5pt; margin: 7mm 0 2mm; padding-bottom: 1mm; border-bottom: 1.5pt solid #333; break-after: avoid; }
.meta { font-size: 10pt; margin-bottom: 3mm; }
.notice, .safety { border: 0.8pt solid #666; padding: 2.5mm 3.5mm; margin: 3mm 0; font-size: 9.5pt; }
.notice ul, .safety ul { margin: 1mm 0; padding-left: 5mm; }
.item { border: 0.8pt solid #999; margin: 3mm 0; padding: 2.5mm 3.5mm; break-inside: avoid; }
.q { font-weight: bold; }
.no { display: inline-block; min-width: 9mm; }
.note { font-size: 9pt; color: #444; margin: 1mm 0 1.5mm 9mm; }
.answer { margin: 1.5mm 0; font-size: 11pt; }
.answer small { font-size: 8.5pt; color: #555; }
.label { font-size: 9pt; font-weight: bold; color: #333; }
.known ul { margin: 0.5mm 0 1mm; padding-left: 5mm; }
.ev { font-size: 8.5pt; color: #555; }
.view { border-top: 0.6pt dashed #999; margin-top: 1.5mm; padding-top: 1mm; min-height: 9mm; }
.foot { font-size: 8.5pt; color: #555; margin-top: 6mm; }"""


def render(material, today=None):
    """材料から HTML を作る。点検で止まれば Stop（何も作らない）。"""
    errors = check(material)
    if errors:
        raise Stop(errors)
    today = today or semantics.today()
    code = material["displayCode"]
    split = _split(material.get("ngActions"), today)
    active, pending, expired = split
    reviews = {r.get("domain"): r for r in material.get("reviews") or [] if isinstance(r, dict)}
    out = ["<!DOCTYPE html>", '<html lang="ja"><head><meta charset="utf-8">',
           "<title>支援の輪の確認事項 %s</title>" % _e(code), "<style>%s</style></head><body>" % CSS,
           "<h1>支援の輪の確認事項（%s）</h1>" % VERSION,
           '<div class="meta">本人：%s　／　作った日：%s　／　答えを書いた人：＿＿＿＿＿＿＿＿　書いた日：＿＿＿＿＿＿</div>' % (_e(code), today.isoformat()),
           '<div class="notice"><ul>'
           "<li>27 の項目は、元の一覧の文のままです。<strong>答えの欄は空けてあります。職員が読んで、紙に書きます。</strong>Claude もプログラムも、答えを付けていません。</li>"
           "<li>「記録から分かること」は、承認の前の記録（未確定）も含めて、DB の記録から Claude が短くまとめたものです。材料が無い項目には、その旨を書いています。読んで、違っていれば直してください。</li>"
           "<li>「%s」は、Claude が書いた案です。事実ではありません。<strong>DB には入っていない</strong>ので、残すかどうかは職員が決めます。</li>"
           "<li>全部に「はい」が並ぶことは目的ではありません。空欄が見つかったときが、この一覧の役に立った時です。</li>"
           "</ul></div>" % VIEW,
           '<div class="safety"><div class="label">確認の状況（照会の結果から、プログラムが並べた欄）</div><ul>']
    for domain, name in DOMAINS:
        out.append("<li>%s</li>" % _e(_status(domain, name, reviews.get(domain), split)))
    out.append("</ul>")
    out.append('<div class="label">禁忌：有効 %d 件・未確定 %d 件・失効 %d 件</div><ul>' % (len(active), len(pending), len(expired)))
    out += [_ng_line(r, today) for r in active + pending]
    out += [_ng_line(r, today, expired=True) for r in expired]
    out.append("</ul></div>")
    items = material.get("items") or {}
    for chapter in chapters():
        out.append("<h2>%d. %s</h2>" % (chapter["no"], _e(chapter["title"])))
        for item in chapter["items"]:
            given = items.get(item["id"]) or {}
            out.append('<div class="item" id="item-%s">' % item["id"])
            out.append('<div class="q"><span class="no">%s</span>%s</div>' % (item["id"], _bold(item["text"])))
            if item["note"]:
                out.append('<div class="note">%s</div>' % _bold(item["note"]))
            out.append('<div class="answer">%s　<small>（職員が書く）</small></div>' % EMPTY_ANSWER)
            out.append('<div class="known"><span class="label">記録から分かること</span>')
            known = given.get("known") or []
            if known:
                out.append("<ul>%s</ul>" % "".join('<li>%s<div class="ev">%s</div></li>' % (_e(k["text"]), _e(_evidence(k.get("evidence"))))
                                                   for k in known))
            else:
                out.append("<div>%s</div>" % UNKNOWN)
            out.append("</div>")
            out.append('<div class="view"><span class="label">%s</span>%s</div>'
                       % (VIEW, "<div>%s</div>" % _e(given["view"]) if given.get("view") else ""))
            out.append("</div>")
    out.append('<div class="foot">元の一覧：支援の輪の確認事項 %s（7 章 27 項目）。本人は仮名で表しています。'
               "連絡先・氏名・住所は、この紙には出ません。手元の台帳で確かめてください。</div>" % VERSION)
    out.append("</body></html>")
    return "\n".join(out)


def counts(material):
    """端末に出す件数（中身は出さない）。"""
    items = material.get("items") or {}
    return {"items": sum(len(c["items"]) for c in chapters()),
            "withKnown": sum(1 for i in items.values() if isinstance(i, dict) and i.get("known")),
            "withView": sum(1 for i in items.values() if isinstance(i, dict) and i.get("view"))}
