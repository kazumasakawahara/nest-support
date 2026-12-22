"""2026-11-06 河原さん：emergency-protocol は、連絡先をどこで確かめるかを具体的に一行で書く。「出せない」だけで終わらせない。DB を使わない。"""
import re
from pathlib import Path

TEXT = (Path(__file__).resolve().parents[1] / "claude-skills" / "emergency-protocol" / "SKILL.md").read_text(encoding="utf-8")


def test_output_template_names_where_to_confirm_contacts():
    blocks = re.findall(r"```text\n(.*?)```", TEXT, re.S)
    assert blocks, "出力の形が無い"
    lines = [l for b in blocks for l in b.splitlines() if "手元の緊急連絡カード" in l]
    assert lines, "出力の形に、手元の緊急連絡カードを一行で書く"
    assert not [l for l in lines if "SOS の画面" in l], "SOS の画面には連絡先が出ない（台帳 G-117）"


def test_situation_never_filters_ngactions_or_care():
    """2026-12-22 河原さん：状況の言葉は印と並べ替えにだけ使う。WHERE に入れると、生命に関わる禁忌が黙って落ちる。"""
    [query] = [q for q in re.findall(r"```cypher\n(.*?)```", TEXT, re.S) if "$situation" in q]
    wheres = re.findall(r"\bWHERE\b(.*?)(?=\b(?:OPTIONAL|MATCH|WITH|RETURN|ORDER)\b|\Z)", query, re.S)
    assert wheres and not [w for w in wheres if "situation" in w.lower()]
    assert "matchesSituation: ngMatch" in query and "matchesSituation: cpMatch" in query
