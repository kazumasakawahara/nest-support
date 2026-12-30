"""計画 L-ア：架空の事例 3 件（docs/fixtures/）の原文の印と期待値が、入口の点検の読み方と合っている。DB を使わない。

- 置き場所は docs/fixtures/ に 1 事例 1 ファイル。どのファイルも先頭に「架空」の印がある（tests/fixtures/ と同じ決まり）
- 原文は ```text の囲みの中。確度の印は文の直後（決まりは fixture_kakuu_haruto.md。SEMANTICS SEM-ENUM-02）。
  行の頭に印を置かない。知らない印（【推定】など）を使わない
- 期待値の表の「引用」は原文にそのまま有り、「根拠の確度（原文の印）」は nest.gate.intake.mark_of が読む値と同じ
- 他の機関の書面（表に「提供元の確度」の列がある）は、提供元の確度が原文の印、根拠の確度が受けた側の確度（receiver_certainty）
- 2026-12-30 の河原さんの決定：
  台帳 G-126：他の機関から得た内容（口頭・書面・職員による要約）は【伝聞】。A-2・B-2 の原文に【確認済み】が無い
  台帳 G-124 (1)：希望や推測でキーパーソンを案に出さない（A-1・B-1・C-1 の期待値に KeyPerson の案が無い）
  台帳 G-124 (3)：年月までの日付を値に書かない（期待値に「=2027-11」のような値が無い）
  2026-11-07：Claude は確認の記録（Review）を案に出さない（期待値の表に Review の行が無い）
"""
import re
from pathlib import Path

import pytest

from nest import canon, fixtures_check, semantics
from nest.gate import intake

REPO = Path(__file__).resolve().parents[1]
DIR = REPO / "docs" / "fixtures"
FILES = {"A": "kakuu_mio.md", "B": "kakuu_kenta.md", "C": "kakuu_sakura.md"}
CERTAINTIES = canon.load(REPO / "docs" / "SCHEMA.md")["enums"]["certainty"]
MARK_WORDS = [w for w, _ in semantics.certainty_marks()]
ORIGINAL = re.compile(r"^### ([ABC]-\d) 原文[^\n]*\n(?:(?!### )[^\n]*\n)*?```text\n(.*?)^```", re.M | re.S)
EXPECTED = re.compile(r"^(?:原文 (\d) から[^\n]*)\n\n((?:\|[^\n]*\n)+)", re.M)


def _text(case):
    return (DIR / FILES[case]).read_text(encoding="utf-8")


def originals(case):
    """{"A-1": 原文, …}"""
    return {m.group(1): m.group(2) for m in ORIGINAL.finditer(_text(case))}


def expected_rows(case):
    """[(原文の番号, {列名: 値}), …]。期待値の表の行。"""
    out = []
    for m in EXPECTED.finditer(_text(case)):
        lines = [l for l in m.group(2).splitlines() if l.strip()]
        header = [c.strip() for c in lines[0].strip("|").split("|")]
        for line in lines[2:]:
            cells = [c.strip() for c in line.strip("|").split("|")]
            assert len(cells) == len(header), line
            out.append(("%s-%s" % (case, m.group(1)), dict(zip(header, cells))))
    return out


def _certainty(cell):
    word = cell.split("（")[0].strip()
    assert word in CERTAINTIES, cell
    return word


ALL_ROWS = [(case, src, row) for case in FILES for src, row in (expected_rows(case) if (DIR / FILES[case]).is_file() else [])]


def test_the_three_files_exist_and_are_marked_fictional():
    assert sorted(p.name for p in DIR.glob("*.md") if p.name != "README.md") == sorted(FILES.values())
    assert fixtures_check.check_tree(DIR) == []


@pytest.mark.parametrize("case,count", [("A", 3), ("B", 3), ("C", 2)])
def test_each_case_has_its_originals_and_expected_tables(case, count):
    assert sorted(originals(case)) == ["%s-%d" % (case, n) for n in range(1, count + 1)]
    assert {src for src, _ in expected_rows(case)} == set(originals(case))


@pytest.mark.parametrize("case", FILES)
def test_marks_are_known_and_follow_the_sentence(case):
    for name, text in originals(case).items():
        for mark in re.findall(r"【([^】]+)】", text):
            assert any(w in mark for w in MARK_WORDS), "%s: 知らない印【%s】" % (name, mark)
        for line in text.splitlines():
            assert not line.lstrip().startswith("【"), "%s: 行の頭に印がある（印は文の直後に置く）：%s" % (name, line[:30])
        for before in re.findall(r"(.)【", text):
            assert before in "。）」", "%s: 印の前が文の終わりでない（…%s【）" % (name, before)


def test_there_are_expected_rows():
    assert len(ALL_ROWS) >= 40


@pytest.mark.parametrize("case,src,row", ALL_ROWS, ids=["%s:%s" % (s, r.get("引用", "")[:16]) for _, s, r in ALL_ROWS])
def test_expected_quote_is_in_the_original_and_the_certainty_is_what_the_check_reads(case, src, row):
    original, quote = originals(case)[src], row["引用"]
    assert intake._in_original(quote, original), "引用が原文に無い：%s" % quote
    marked = intake.mark_of(quote, original)
    assert marked is not None
    want = _certainty(row["根拠の確度（原文の印）"])
    if "提供元の確度" in row:  # 他の機関の書面：二段の確度
        assert marked == _certainty(row["提供元の確度"])
        assert intake.receiver_certainty(marked) == want
    else:
        assert marked == want, "%s：原文の印は %s、期待値は %s" % (quote[:20], marked, want)


def test_content_from_other_agencies_is_hearsay_g126():
    for name, case in (("A-2", "A"), ("B-2", "B")):
        assert "確認済み" not in originals(case)[name], name
        assert {_certainty(r["根拠の確度（原文の印）"]) for s, r in expected_rows(case) if s == name} == {"Hearsay"}


def test_no_review_no_month_only_date_and_no_key_person_from_a_wish():
    for case, src, row in ALL_ROWS:
        cells = " ".join(row.values())
        assert not re.search(r"\bReview\b", row["ラベル・対象"]), (src, row)
        assert not re.search(r"=\s*\d{4}-\d{2}(?!-?\d)", cells), "年月までの日付を値に書かない：%s" % cells[:60]
        if src in ("A-1", "B-1", "C-1"):
            assert "KeyPerson" not in row["ラベル・対象"] and not re.search(r"KeyPerson[^（]*rank", row["主な値"]), (src, row)


def test_the_handover_of_the_key_person_is_proposed_only_where_it_is_stated():
    kinds = [(src, row["種類"]) for _, src, row in ALL_ROWS if "KeyPerson" in row["ラベル・対象"]]
    assert kinds and all(src == "A-3" and kind.startswith("交代") for src, kind in kinds)
