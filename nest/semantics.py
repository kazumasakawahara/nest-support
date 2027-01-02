"""意味の文書（docs/SEMANTICS.md）の表を読む（N-27。台帳 G-47）。列挙値と項目の日本語の表示名と、原文の確度の印。

コードに日本語名の対応表を直に書かず、ここから読む。
"""
import datetime as dt
import functools
import re
from zoneinfo import ZoneInfo
from pathlib import Path

SEMANTICS = Path(__file__).resolve().parents[1] / "docs" / "SEMANTICS.md"
ROW = re.compile(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$")
MARK_ROW = re.compile(r"^\|\s*(.+?)\s*\|\s*`(\w+)`\s*\|\s*$")


def _section(title):
    text = SEMANTICS.read_text(encoding="utf-8")
    start = text.index("### " + title)
    end = text.find("\n#", start + 1)
    return text[start:] if end < 0 else text[start:end]


@functools.cache
def _enum_names():
    out = {}
    for line in _section("SEM-ENUM-01").splitlines():
        m = ROW.match(line)
        if not m or not m.group(1).startswith("`"):
            continue
        enum, value, name = m.group(1).strip("`"), m.group(2).strip("`"), m.group(3)
        out.setdefault(enum, {})[value] = name
    return out


def enum_names():
    """{列挙の名前: {値: 表示名}}。"""
    return {k: dict(v) for k, v in _enum_names().items()}


@functools.cache
def _field_names():
    out = {}
    for line in _section("SEM-FIELD-01").splitlines():
        m = ROW.match(line)
        if not m or not m.group(1).startswith("`"):
            continue
        out.setdefault(m.group(1).strip("`"), {})[m.group(2).strip("`")] = m.group(3)
    return out


def field_names():
    """{ラベル: {項目: 表示名}}（SEM-FIELD-01。2026-11-11 河原さん）。"""
    return {k: dict(v) for k, v in _field_names().items()}


def certainty_marks():
    """[(印の語, 確度), …]。弱い順。"""
    return [(m.group(1), m.group(2)) for m in map(MARK_ROW.match, _section("SEM-ENUM-02").splitlines())
            if m and m.group(1) != "印"]


WORD_ROW = re.compile(r"^\|\s*(`\w+`|（続柄にしない語）)\s*\|\s*(.+?)\s*\|\s*$")
NEUTRAL = "（続柄にしない語）"


@functools.cache
def _relation_words():
    values, neutral = {}, []
    for m in map(WORD_ROW.match, _section("SEM-REC-06").splitlines()):
        if not m:
            continue
        words = [w for w in m.group(2).split("・") if w]
        if m.group(1) == NEUTRAL:
            neutral = words
        else:
            values[m.group(1).strip("`")] = words
    return values, neutral


def relation_words():
    """{続柄の値: [語, …]}（SEM-REC-06 の語の一覧。2026-11-12 河原さん。台帳 G-102）。"""
    return {k: list(v) for k, v in _relation_words()[0].items()}


SAME_HEAD = "同じ人を指すとみなす語の組"
SAME_ROW = re.compile(r"^\|\s*[^`|\s][^`|]*?\s*\|\s*(.+?)\s*\|\s*$")


@functools.cache
def _same_relation_words():
    text = _section("SEM-REC-06")
    rows = text[text.index("\n" + SAME_HEAD + "（"):].lstrip("\n").split("\n\n")[1].splitlines()[2:]   # 見出しの行と区切りの行を除く
    return tuple(tuple(w for w in m.group(1).split("・") if w) for m in map(SAME_ROW.match, rows) if m)


def same_relation_words():
    """同じ人を指すとみなす語の組（SEM-REC-06。2027-01-02 河原さん。台帳 G-181）。補足メモの呼び方と、人の続柄の引用を照らすのに使う。
    組に無い語は、その語だけを同じとみなす（父と母、姉と弟、祖父と祖母は別）。"""
    return [list(g) for g in _same_relation_words()]


def neutral_relation_words():
    """続柄の語を含むが続柄にしない語（「大丈夫」の「夫」、「母方」の「母」など）。"""
    return list(_relation_words()[1])


# ---- 確度と情報源を並べる表示・記録の出どころ（L-エ。2027-01-01 河原さん。台帳 G-161・G-163。SEM-REC-04） ----
SOURCE_DOCUMENT = "他の機関の書面"
SOURCE_TOLD = "他の機関の人から聞いた話"
SOURCE_OBSERVED = "記録者の観察"
SOURCE_UNKNOWN = "機関の情報（出どころの記録なし）"


def marks(certainty, informant_kind):
    """確度と情報源を、並べて日本語の表示名で（例：「伝聞／家族・親族」。区切りは「／」。2027-01-01 河原さん。台帳 G-164）。表示名の無い値は、値のまま出す。"""
    names = enum_names()
    return "%s／%s" % (names.get("certainty", {}).get(certainty, certainty), names.get("informantKind", {}).get(informant_kind, informant_kind))


def source_of(informant_kind, provided, told, kind):
    """記録の出どころの表示。提供元の線があれば「他の機関の書面」。情報源が機関（Agency）で線が無いときは、
    話した人の線があれば「他の機関の人から聞いた話」、記録の種類が観察なら「記録者の観察」、どれでもなければ「出どころの記録なし」。
    情報源が機関でなく、提供元の線も無い記録（本人・家族の話など）は、出どころを出さない（None）。"""
    if provided:
        return SOURCE_DOCUMENT
    if informant_kind != "Agency":
        return None
    if told:
        return SOURCE_TOLD
    if kind == "Observation":
        return SOURCE_OBSERVED
    return SOURCE_UNKNOWN


# ---- 失効の読み方（SEM-EXP-01。2027-01-01 河原さん。台帳 G-167） ----
JAPAN = ZoneInfo("Asia/Tokyo")


def today(now=None):
    """日本の日付の「今日」。now は時差つきの日時（渡さなければ今）。"""
    return (now or dt.datetime.now(dt.timezone.utc)).astimezone(JAPAN).date()


def iso_day(value):
    """日付（文字列・Python の日付・neo4j の日付）を YYYY-MM-DD の文字列にする。空は None。"""
    if value is None or value == "":
        return None
    if hasattr(value, "iso_format"):
        return value.iso_format()[:10]
    return value.isoformat()[:10] if hasattr(value, "isoformat") else str(value)[:10]


def expired(valid_to, day):
    """終わりの日（validTo）の日までは有効（当日を含む）。翌日から失効。終わりの日が空なら有効。"""
    end, now = iso_day(valid_to), iso_day(day)
    return end is not None and now > end
