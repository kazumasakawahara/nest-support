"""L-3「支援の輪の確認事項」を、本人（仮名）ごとに PDF にする（2027-01-02 河原さん。計画 docs/proposals/2027-01-02-l3-support-circle-plan.md）。

照会口（MCP nest-personal）の道具 support_circle_pdf が呼ぶ部品。読むだけで、DB に書かない（台帳 G-186・G-187）。
- Claude が渡すのは、本人の仮名と、項目ごとの材料（文と recordId、見立ての案）だけ
- 禁忌・確認の状況・今の件数は、ここが DB から直接読む。根拠の記録の確度・情報源・聞いた日・出どころも、recordId からここが読む
- 材料にしてよいのは、この本人の、承認済み（Active）の記録だけ。違えば止める（どの理由かは言い分けない）
- 28 項目（7 章）を、元の文のまま全部並べる（元の文は nest/data/support-circle-v1.1.md。公開の oya-inai-keikaku-soudan の cd4ac58 の写し。一字も変えない）
- 答えの欄（はい・一部・いいえ・当てはまらない）は空ける。答えを受け取る所が無い（材料に、決めた形に無い項目があれば止める）
- 本人は仮名だけ。実名・かな・電話・住所・生年月日の項目、文の中の電話番号・メール・生年月日の形、登録済みの実名などと同じ文字
  （read_quote と同じ照会 mcp_guard.SENSITIVE_VALUES で読む）があれば止める
- 本文に長い ID を出さない。人は〔人1〕、記録は〔記録1〕の番号にし、番号と ID・確度・聞いた日・出どころの対応を最後に並べる
- PDF は、手元の決まったフォルダ（OUT_DIR）に作る。返すのは所在と件数だけ
登録されていない名前と住所は、形が決まらないので、ここでは見つけられない（スキルの決まりと、職員が読むことで守る）。
"""
import datetime as dt
import html
import os
import re
import subprocess
import tempfile
from pathlib import Path

from nest import mcp_guard, pseudonym, semantics

SOURCE = Path(__file__).resolve().parent / "data" / "support-circle-v1.1.md"
VERSION = "v1.1"
OUT_DIR = Path.home() / "nest-output" / "support-circle"   # 手元の決まったフォルダ（持ち主だけが読める）
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PDF_SECONDS = 60
CODE = re.compile(r"C-[0-9A-Z]{6}")
LONG_ID = r"[A-Z]{3}-[0-9A-Z]{26}"
REF_NAMES = {"PER": "人", "REC": "記録", "ORG": "機関"}   # ほかの ID は「番号」
SENSITIVE = mcp_guard.SENSITIVE   # 照会口が返さない項目と同じ
ITEM_KEYS = ("known", "view")
KNOWN_KEYS = ("text", "recordId")
SHAPES = ("メール", "電話番号", "生年月日")   # 文の中に見つけたら止める形（nest/pseudonym.py の規則のうち、この三つ）
DOMAINS = (("NgAction", "禁忌"), ("CarePreference", "推奨ケア"), ("KeyPerson", "キーパーソン"), ("Guardianship", "後見"),
           ("Certificate", "手帳・受給者証"), ("CareRole", "親の担ってきた役割"))
EMPTY_ANSWER = "□ はい　□ 一部　□ いいえ　□ 当てはまらない"
UNKNOWN = "記録からは分からない"
VIEW = "記録者の見立て（案）"
NO_EVIDENCE = "根拠の記録なし"
NOT_MINE = "%s の記録（%s）は、この本人の、承認済みの記録として見つからない（未確定・取り消し済みの記録と、ほかの記録は、材料にできない）"
REGISTERED = "%s に、登録済みの実名・電話・住所・生年月日と同じ文字がある。出していない。その所を、続柄や役割の言葉に直す"
# 一文字の値と、かなだけで二文字以下の値は、すぐ後ろにこの敬称が続くときだけ止める（2027-01-02 河原さん。台帳 G-188。これ以上増やさない）
HONORIFICS = ("さん", "様", "さま", "氏", "君", "くん", "ちゃん")
KANA_ONLY = re.compile(r"[\u3041-\u309f\u30a0-\u30ff]+")
NO_RELATION = "この本人との続柄の記録なし"

# ---- DB から読む照会（読むだけ） ----
CLIENT = "MATCH (c:Client {displayCode: $code}) RETURN count(c) AS n"
# 禁忌と確認の状況は、スキル neo4j-support-db の照会 2・9 を、そのスキルのファイルから読んで使う（写しを持たない。照会が直れば、ここも同じに直る）
SKILL_QUERIES = Path(__file__).resolve().parents[1] / "claude-skills" / "neo4j-support-db" / "SKILL.md"


def _skill_query(number):
    found = re.search(r"### %d\.[^\n]*\n(?:[^`]*?)```cypher\n(.*?)```" % number, SKILL_QUERIES.read_text(encoding="utf-8"), re.S)
    return found.group(1).strip()


NG = _skill_query(2)
REVIEWS = _skill_query(9)
# 今の件数。数え方は、取り消しの窓（nest/gate/approve.py の W_COUNTS）と同じ（今日のものだけ）
COUNTS = """MATCH (c:Client {displayCode: $code})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
RETURN COUNT { (c)-[:REQUIRES]->(p:CarePreference {status: 'Active'})
               WHERE p.validTo IS NULL OR p.validTo >= today } AS CarePreference,
       COUNT { (:Person)-[r:RELATED_TO {kind: 'KeyPerson', status: 'Active'}]->(c)
               WHERE (r.since IS NULL OR r.since <= today) AND (r.until IS NULL OR r.until >= today) } AS KeyPerson,
       COUNT { (i:Involvement {kind: 'Guardianship', status: 'Active'})-[:CONCERNS]->(c)
               WHERE i.howEnded IN ['Ongoing', 'Unknown'] AND (i.startDate IS NULL OR i.startDate <= today)
                 AND (i.endDate IS NULL OR i.endDate >= today) } AS Guardianship,
       COUNT { (c)-[:HAS_CERTIFICATE]->(:Certificate {status: 'Active'}) } AS Certificate,
       COUNT { (:CareRole {status: 'Active'})-[:ROLE_FOR]->(c) } AS CareRole"""
# 材料に添えた記録。この本人のものか（mine）と状態、表示に使う項目だけ（原文・引用は読まない）
RECORDS = """MATCH (r:Record) WHERE r.recordId IN $ids
OPTIONAL MATCH (r)-[:ABOUT]->(c:Client {displayCode: $code})
WITH r, count(c) > 0 AS mine
RETURN r.recordId AS recordId, r.status AS status, mine, r.certainty AS certainty, r.informantKind AS informantKind,
       r.heardOn AS heardOn, r.kind AS kind,
       EXISTS { (r)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (r)-[:TOLD_BY]->(:Person) } AS told"""

# 文に出てきた人の、この本人との今の続柄（有効で、今日のものだけ。名前は読まない）
PEOPLE = """MATCH (p:Person)-[r:RELATED_TO {status: 'Active'}]->(:Client {displayCode: $code})
WHERE p.personId IN $people
WITH p, r, date({timezone: 'Asia/Tokyo'}) AS today
WHERE (r.since IS NULL OR r.since <= today) AND (r.until IS NULL OR r.until >= today)
RETURN p.personId AS personId, r.kind AS kind, r.rank AS rank
ORDER BY personId, CASE r.kind WHEN 'KeyPerson' THEN 1 ELSE 0 END, kind"""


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


def record_ids(items):
    """材料に添えた記録の ID（順に、重ねずに）。形の違う所は飛ばす（形は check が止める）。"""
    out = []
    for item in (items or {}).values() if isinstance(items, dict) else []:
        for entry in (item.get("known") or []) if isinstance(item, dict) and isinstance(item.get("known", []), list) else []:
            if isinstance(entry, dict) and isinstance(entry.get("recordId"), str) and entry["recordId"] not in out:
                out.append(entry["recordId"])
    return out


def person_ids(items):
    """文と見立てに出てきた人の ID（PER-…。順に、重ねずに）。"""
    out = []
    for item in (items or {}).values() if isinstance(items, dict) else []:
        if not isinstance(item, dict):
            continue
        known = item.get("known") if isinstance(item.get("known"), list) else []
        texts = [e.get("text") for e in known if isinstance(e, dict)] + [item.get("view")]
        for text in texts:
            for found in re.findall(r"PER-[0-9A-Z]{26}", text) if isinstance(text, str) else []:
                if found not in out:
                    out.append(found)
    return out


def _rows(result):
    return [mcp_guard.to_plain(dict(r), False) for r in result]


def read_world(tx, code, ids, people=()):
    """DB から読む（読むだけ）。本人が見つからなければ、ほかは読まない。"""
    if not _rows(tx.run(CLIENT, code=code))[0]["n"]:
        return {"found": False}
    world = {"found": True, "ngActions": _rows(tx.run(NG, code=code)), "reviews": _rows(tx.run(REVIEWS, code=code))}
    counts = _rows(tx.run(COUNTS, code=code))
    world["counts"] = {k: (v or 0) for k, v in counts[0].items()} if counts else {}
    world["records"] = {r["recordId"]: r for r in _rows(tx.run(RECORDS, code=code, ids=list(ids)))}
    world["people"] = {}
    for r in _rows(tx.run(PEOPLE, code=code, people=list(people))):
        world["people"].setdefault(r["personId"], []).append({"kind": r["kind"], "rank": r["rank"]})
    world["values"] = list(_rows(tx.run(mcp_guard.SENSITIVE_VALUES, names=list(mcp_guard.SENSITIVE)))[0]["vs"])
    return world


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
            errors.append("%s に、決めた形に無い項目（%s）がある。出していない（一件に書けるのは文と recordId だけ。"
                          "答えは職員が紙に書く。確度や聞いた日は、道具が記録から読む）" % (where, key))


def check(code, items):
    """渡された材料の形の点検（DB を読む前）。止める理由の一覧（空なら通る）。"""
    errors = []
    if not isinstance(code, str) or not CODE.fullmatch(code):
        errors.append("本人の仮名（displayCode。C- と英数字 6 文字）が無いか、形が違う。名前や ID では出さない")
    if not isinstance(items, dict):
        return errors + ["items は、項目の番号（1-1 など）ごとの組で渡す"]
    _sensitive(items, "材料", errors)
    known_ids = {i["id"] for c in chapters() for i in c["items"]}
    for item_id, item in items.items():
        where = "項目 %s" % item_id
        if item_id not in known_ids:
            errors.append("%s は、28 項目に無い番号（1-1 から 7-5 まで）" % where)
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
            if entry.get("recordId") is not None and not isinstance(entry["recordId"], str):
                errors.append("%s の recordId は、記録の ID（REC-…）を一つ" % where)
    return list(dict.fromkeys(errors))


def _registered(text, values):
    """文に、登録済みの値があるか。一文字の値と、かなだけで二文字以下の値は、すぐ後ろに敬称が続くときだけ。"""
    for v in values:
        if len(v) == 1 or (len(v) <= 2 and KANA_ONLY.fullmatch(v)):
            if any(v + h in text for h in HONORIFICS):
                return True
        elif v in text:
            return True
    return False


def judge(world, items):
    """DB から読んだものと照らす点検。止める理由の一覧（文の中身・登録済みの値は、理由に出さない）。"""
    if not world.get("found"):
        return ["この仮名の本人が見つからない。仮名を確かめる"]
    errors = []
    for n, row in enumerate(world.get("ngActions") or [], 1):
        for field in ("action", "reason"):
            _shapes(row.get(field) if isinstance(row, dict) else None, "禁忌の %d 件目" % n, errors)
    values = [v for v in world.get("values") or [] if isinstance(v, str) and v]
    records = world.get("records") or {}
    for item_id, item in items.items():
        where = "項目 %s" % item_id
        for n, entry in enumerate(item.get("known") or [], 1):
            if _registered(entry["text"], values):
                errors.append(REGISTERED % ("%s の %d 件目の文" % (where, n)))
        if item.get("view") and _registered(item["view"], values):
            errors.append(REGISTERED % ("%s の見立て" % where))
        for entry in item.get("known") or []:
            rid = entry.get("recordId")
            row = records.get(rid) if rid else None
            if rid and not (row and row.get("status") == "Active" and row.get("mine")):
                errors.append(NOT_MINE % (where, rid))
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


class Refs:
    """長い ID を、出てきた順の番号にする（〔人1〕〔記録1〕）。番号と ID の対応は、最後の一覧に出す。"""

    def __init__(self):
        self.seen = {}   # 種類 → [ID, …]

    def mark(self, long_id):
        kind = REF_NAMES.get(long_id[:3], "番号")
        ids = self.seen.setdefault(kind, [])
        if long_id not in ids:
            ids.append(long_id)
        return "〔%s%d〕" % (kind, ids.index(long_id) + 1)

    def text(self, text):
        """文の中の ID を番号にする。「母（PER-…）」は「母〔人1〕」、「母（PER-…。順位 1）」は「母〔人1〕（順位 1）」。"""
        pattern = r"[（(]\s*(%s)\s*[）)]|[（(]\s*(%s)\s*[。、,]\s*|(?<![0-9A-Za-z])(%s)(?![0-9A-Za-z])" % (LONG_ID, LONG_ID, LONG_ID)

        def number(m):   # 出てきた順に番号を付ける
            if m.group(2):
                return self.mark(m.group(2)) + "（"
            return self.mark(m.group(1) or m.group(3))
        return re.sub(pattern, number, text)


def _record_line(long_id, meta):
    parts = [long_id]
    if meta:
        if meta.get("certainty") or meta.get("informantKind"):
            parts.append(semantics.marks(meta.get("certainty"), meta.get("informantKind")))
        if meta.get("heardOn"):
            parts.append("聞いた日 %s" % semantics.iso_day(meta["heardOn"]))
        source = semantics.source_of(meta.get("informantKind"), meta.get("provided"), meta.get("told"), meta.get("kind"))
        if source:
            parts.append(source)
    return "／".join(parts)


def _person_line(long_id, relations):
    """人の行：DB にある、この本人との今の続柄（キーパーソンなら順位も）を添える。読む人が、文の呼び方と照らせるように。"""
    names = semantics.enum_names().get("clientRelationKind", {})
    parts = []
    for r in relations or []:
        name = names.get(r.get("kind"), str(r.get("kind")))
        parts.append("%s（順位 %s）" % (name, r["rank"]) if r.get("kind") == "KeyPerson" and r.get("rank") is not None else name)
    return "%s/%s" % ("・".join(parts) or NO_RELATION, long_id)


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


def _status(domain, name, row, split, count):
    """領域ごとの確認の状況の一行。件数で言い切る。0 件のときの言い方は、照会の confirmed で決める（時刻を自分で比べない）。"""
    row = row or {}
    now = "今 %d %s" % (count, "人" if domain == "KeyPerson" else "件")
    if domain == "NgAction":
        active, pending, expired = split
        count = len(active) + len(pending)
        now = "今 %d 件%s" % (len(active), "・未確定 %d 件" % len(pending) if pending else "")
        if not count and expired:   # 有効 0 件で、失効だけ：失効の後の確認が要る
            last = max(semantics.iso_day(x.get("validTo")) for x in expired)
            reviewed = _japan_day(row.get("lastReviewedAt"))
            if row.get("confirmed") and reviewed and reviewed > last:
                return "%s：確認済み（有効 0 件）（%s）" % (name, _asked(row))
            return "%s：未確認（失効の後の確認が無い）" % name
    if count:
        return "%s：%s（%s）" % (name, now, _asked(row) if row.get("confirmed") else "ほかに無いかは未確認")
    if row.get("confirmed"):
        return "%s：確認済み（0 件）（%s）" % (name, _asked(row))
    why = []
    if row.get("withdrawn"):
        why.append("取り消した%sが %d 件" % (name, row["withdrawn"]))
    if row.get("ended"):
        why.append("終わった人が %d 人" % row["ended"] if domain == "KeyPerson" else "終わった%sが %d 件" % (name, row["ended"]))
    return "%s：未確認%s" % (name, "（%s）" % "・".join(why) if why else "")


def _ng_line(row, refs, metas, expired=False):
    risk = _names("riskLevel", [row.get("riskLevel")])
    text = _e(refs.text(row.get("action") or ""))
    if expired:
        return "<li>%s　失効（%s まで）</li>" % (text, _e(semantics.iso_day(row.get("validTo"))))
    marks = "（未確定）" if row.get("status") == "Pending" else ""
    until = "（%s まで有効）" % _e(semantics.iso_day(row["validTo"])) if row.get("validTo") else ""
    reason = "　理由：%s" % _e(refs.text(row["reason"])) if row.get("reason") else ""
    numbers = []
    for e in row.get("evidence") or []:
        if e and e.get("recordId"):
            metas.setdefault(e["recordId"], e)
            numbers.append(refs.mark(e["recordId"]))
    evidence = '　<span class="ev">根拠：%s</span>' % "".join(numbers) if numbers else ""
    return "<li>%s%s%s　［%s］%s%s</li>" % (text, marks, until, _e(risk), reason, evidence)


CSS = """@page { size: A4; margin: 12mm 13mm; }
body { font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic", "Noto Sans CJK JP", sans-serif; font-size: 10.5pt; line-height: 1.5; color: #111; }
h1 { font-size: 16pt; margin: 0 0 1.5mm; }
h2 { font-size: 12pt; margin: 4mm 0 1mm; padding-bottom: 0.5mm; border-bottom: 1.5pt solid #333; break-after: avoid; }
.meta, .sign { font-size: 10pt; }
.sign { white-space: nowrap; margin-bottom: 2mm; }
.notice, .safety, .refs { border: 0.8pt solid #666; padding: 2mm 3mm; margin: 2mm 0; font-size: 9.5pt; }
.notice ul, .safety ul, .refs ul { margin: 0.5mm 0; padding-left: 5mm; }
.item { border-bottom: 0.6pt solid #999; padding: 1mm 0 1.5mm; break-inside: avoid; }
.q { font-weight: bold; padding-left: 9mm; text-indent: -9mm; }
.no { display: inline-block; min-width: 9mm; text-indent: 0; }
.answer { white-space: nowrap; font-size: 11pt; margin: 0.5mm 0 0.5mm 9mm; }
.note { font-size: 9pt; color: #444; margin: 0 0 0.5mm 9mm; }
.known, .view, .memo { margin-left: 9mm; }
.label { font-size: 9pt; font-weight: bold; color: #333; }
.known ul { margin: 0; padding-left: 5mm; }
.ev { font-size: 8.5pt; color: #555; }
.view { border-left: 2pt solid #999; padding-left: 2mm; margin-top: 0.5mm; }
.memo { display: flex; gap: 1mm; margin-top: 1mm; font-size: 9pt; color: #333; }
.memo .line { flex: 1; border-bottom: 0.5pt dotted #666; min-height: 5mm; }
.refs { break-inside: avoid; }
.refs li { font-size: 8.5pt; word-break: break-all; }
.foot { font-size: 8.5pt; color: #555; margin-top: 3mm; }"""


def render(code, world, items, today=None):
    """DB から読んだもの（world）と、渡された材料（items）から HTML を作る。点検で止まれば Stop（何も作らない）。"""
    items = {} if items is None else items
    errors = check(code, items)
    if not errors:
        errors = judge(world, items)
    if errors:
        raise Stop(errors)
    today = today or semantics.today()
    refs, metas = Refs(), dict(world.get("records") or {})
    split = _split(world.get("ngActions"), today)
    active, pending, expired = split
    reviews = {r.get("domain"): r for r in world.get("reviews") or [] if isinstance(r, dict)}
    counts = world.get("counts") or {}
    out = ["<!DOCTYPE html>", '<html lang="ja"><head><meta charset="utf-8">',
           "<title>支援の輪の確認事項 %s</title>" % _e(code), "<style>%s</style></head><body>" % CSS,
           "<h1>支援の輪の確認事項（%s）</h1>" % VERSION,
           '<div class="meta">本人：%s　／　作った日：%s</div>' % (_e(code), today.isoformat()),
           '<div class="sign">答えを書いた人：＿＿＿＿＿＿＿＿＿＿　書いた日：＿＿＿＿年＿＿月＿＿日</div>',
           '<div class="notice"><ul>'
           "<li>28 の項目は、元の一覧の文のままです。<strong>答えの欄は空けてあります。職員が読んで、紙に書きます。</strong>Claude もプログラムも、答えを付けていません。「一部」のときは、何が足りないかをメモに書きます。</li>"
           "<li>「記録から分かること」は、承認済みの記録から Claude が短くまとめたものです。材料が無い項目は、その旨を一行で書いています。読んで、違っていれば直してください。</li>"
           "<li>「%s」は、Claude が書いた案です。事実ではありません。<strong>DB には入っていない</strong>ので、残すかどうかは職員が決めます。</li>"
           "<li>〔人1〕〔記録1〕などの番号は、最後の「番号と ID の対応」で引けます。</li>"
           "</ul></div>" % VIEW,
           '<div class="safety"><div class="label">確認の状況（プログラムが DB から読んで並べた欄）</div><ul>']
    for domain, name in DOMAINS:
        out.append("<li>%s</li>" % _e(_status(domain, name, reviews.get(domain), split, counts.get(domain) or 0)))
    out.append("</ul>")
    out.append('<div class="label">禁忌：有効 %d 件・未確定 %d 件・失効 %d 件</div><ul>' % (len(active), len(pending), len(expired)))
    out += [_ng_line(r, refs, metas) for r in active + pending]
    out += [_ng_line(r, refs, metas, expired=True) for r in expired]
    out.append("</ul></div>")
    for chapter in chapters():
        out.append("<h2>%d. %s</h2>" % (chapter["no"], _e(chapter["title"])))
        for item in chapter["items"]:
            given = items.get(item["id"]) or {}
            out.append('<div class="item" id="item-%s">' % item["id"])
            out.append('<div class="q"><span class="no">%s</span>%s</div>\n<div class="answer">%s</div>'
                       % (item["id"], _bold(item["text"]), EMPTY_ANSWER))
            if item["note"]:
                out.append('<div class="note">%s</div>' % _bold(item["note"]))
            known = given.get("known") or []
            if known:
                lines = "".join('<li>%s <span class="ev">%s</span></li>'
                                % (_e(refs.text(k["text"])), refs.mark(k["recordId"]) if k.get("recordId") else NO_EVIDENCE) for k in known)
                out.append('<div class="known"><span class="label">記録から分かること</span><ul>%s</ul></div>' % lines)
            else:
                out.append('<div class="known none"><span class="label">記録から分かること：</span>%s</div>' % UNKNOWN)
            if given.get("view"):
                out.append('<div class="view"><span class="label">%s：</span>%s</div>' % (VIEW, _e(refs.text(given["view"]))))
            out.append('<div class="memo"><span>メモ：</span><span class="line"></span></div>')
            out.append("</div>")
    out.append('<div class="refs" id="refs"><div class="label">番号と ID の対応</div><ul>')
    for kind, ids in refs.seen.items():
        for n, long_id in enumerate(ids, 1):
            line = long_id
            if kind == "記録":
                line = _record_line(long_id, metas.get(long_id))
            elif kind == "人":
                line = _person_line(long_id, (world.get("people") or {}).get(long_id))
            out.append("<li>〔%s%d〕 %s</li>" % (kind, n, _e(line)))
    if not refs.seen:
        out.append("<li>この紙に、番号は出ていません。</li>")
    out.append("</ul></div>")
    out.append('<div class="foot">元の一覧：支援の輪の確認事項 %s（7 章 28 項目）。本人は仮名で表しています。'
               "連絡先・氏名・住所は、この紙には出ません。手元の台帳で確かめてください。</div>" % VERSION)
    out.append("</body></html>")
    return "\n".join(out)


def counts(items):
    """返事に入れる件数（中身は入れない）。"""
    items = items or {}
    total = sum(len(c["items"]) for c in chapters())
    with_known = sum(1 for i in items.values() if isinstance(i, dict) and i.get("known"))
    return {"items": total, "withKnown": with_known, "unknown": total - with_known,
            "withView": sum(1 for i in items.values() if isinstance(i, dict) and i.get("view")), "records": len(record_ids(items))}


def to_pdf(html_path, pdf_path):
    """HTML を PDF にする（スキル html-to-pdf と同じ、画面を出さない Chrome。自分だけの一時の設定フォルダで動かす）。"""
    if not Path(CHROME).exists():
        raise Stop(["Google Chrome が見つからない"])
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--user-data-dir=%s" % profile, "--no-pdf-header-footer",
                        "--print-to-pdf=%s" % pdf_path, Path(html_path).resolve().as_uri()],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=PDF_SECONDS, check=False)
    if not Path(pdf_path).exists():
        raise Stop(["Chrome が PDF を作らなかった"])


def make(code, world, items, today=None, now=None):
    """点検して、手元の決まったフォルダに PDF を作る。返すのは所在と件数だけ。止まれば Stop（何も作らない）。"""
    page = render(code, world, items, today=today)
    stamp = (now or dt.datetime.now(semantics.JAPAN)).strftime("%Y%m%d-%H%M%S")
    OUT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    source = OUT_DIR / ("支援の輪の確認事項_%s_%s.html" % (code, stamp))
    target = source.with_suffix(".pdf")
    fd = os.open(source, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(page)
    out = dict(counts(items))
    try:
        to_pdf(source, target)
    except (Stop, OSError, subprocess.SubprocessError) as e:
        why = "・".join(e.errors) if isinstance(e, Stop) else type(e).__name__
        return dict(out, made=False, path=str(source),
                    note="PDF にできなかった（%s）。HTML は作った。スキル html-to-pdf で PDF にする" % why)
    os.chmod(target, 0o600)
    source.unlink()
    return dict(out, made=True, path=str(target))
