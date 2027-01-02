"""L-4（2027-01-02 河原さん）：職員向けの「頼み方の紙」と、各スキルの冒頭の「呼ぶ言い方」の一行。

確かめるのは二つだけ：紙の文が各スキルの一行と同じであること、紙が A4 で 1 枚に収まること（HTML から）。DB を使わない。
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "docs" / "asking-sheet.md"
PRINT = ROOT / "docs" / "asking-sheet.html"
SKILLS = sorted(p.parent.name for p in (ROOT / "claude-skills").glob("*/SKILL.md"))
LINE = re.compile(r"^\*\*呼ぶ言い方：\*\*「([^「」]+)」$", re.M)
# 紙に文を載せるスキル（場面ごとに一つか二つ。ほかのスキルは、冒頭の一行だけを持つ）
ON_SHEET = ("neo4j-support-db", "visit-prep", "emergency-protocol", "narrative-extractor", "onboarding-wizard",
            "support-circle-check", "ecomap-generator")
BROWSERS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/opt/pw-browsers/chromium")


def _call(skill):
    """スキルの冒頭（題の次の段）にある「呼ぶ言い方」の文。一行だけ。"""
    text = (ROOT / "claude-skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    found = LINE.findall(text)
    assert len(found) == 1, "%s：呼ぶ言い方の一行が %d 個" % (skill, len(found))
    body = text.split("\n---\n", 1)[1].strip().splitlines()
    assert body[0].startswith("# ") and LINE.match(body[2]), "%s：呼ぶ言い方は、題のすぐ下に置く" % skill
    return found[0]


@pytest.mark.parametrize("skill", SKILLS)
def test_every_skill_opens_with_one_line_that_says_how_to_call_it(skill):
    assert _call(skill)


@pytest.mark.parametrize("skill", ON_SHEET)
def test_the_sentence_on_the_sheet_is_the_same_as_the_line_of_the_skill(skill):
    said = re.findall(r"^- 「([^「」]+)」", SHEET.read_text(encoding="utf-8"), re.M)
    assert _call(skill) in said, "%s：紙（Markdown）に同じ文が無い" % skill
    assert "「%s」" % _call(skill) in PRINT.read_text(encoding="utf-8"), "%s：印刷用の HTML に同じ文が無い" % skill


def test_the_sheet_fits_on_one_a4_page():
    browser = next((b for b in BROWSERS if Path(b).exists()), None) or shutil.which("google-chrome") or shutil.which("chromium")
    if not browser:
        pytest.skip("Chrome が無い（Mac か、Chrome のある所で流す）")
    with tempfile.TemporaryDirectory() as work:
        pdf = Path(work) / "sheet.pdf"
        subprocess.run([browser, "--headless", "--no-sandbox", "--disable-gpu", "--user-data-dir=%s/profile" % work,
                        "--no-pdf-header-footer", "--print-to-pdf=%s" % pdf, PRINT.resolve().as_uri()],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120, check=False)
        assert pdf.exists(), "PDF ができなかった"
        pages = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf.read_bytes()))
    assert pages == 1, "頼み方の紙が %d 枚になった" % pages
