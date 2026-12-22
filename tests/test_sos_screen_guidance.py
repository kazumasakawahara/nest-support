"""緊急時の案内（2026-12-23 河原さん。台帳 G-117）。DB を使わない。

SOS の画面に出るのは仮名と SOS のボタンだけで、禁忌も連絡先も出ない。
「SOS の画面で確かめる」と案内すると、緊急時に無いものを探させるので、確かめる先は手元の緊急連絡カードだけにする。
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GUIDES = [REPO / p for p in ("CLAUDE.md", "docs/OPERATIONS.md", "docs/MANUAL.md", "docs/PRIVACY_GUIDELINES.md",
                             "docs/external-api.md", "sos/README.md", "sos/api_server.py")]
GUIDES += sorted((REPO / "claude-skills").glob("*/SKILL.md")) + sorted((REPO / "manifesto").rglob("*.md"))
SENDS_TO_THE_SCREEN = re.compile(r"カード(?:」)?(?:と|、|や) ?SOS ?の画面|SOS ?の画面(?:（[^）]*）)?で、?[^。\n]*確かめ")


def test_no_guide_sends_people_to_the_sos_screen():
    assert len(GUIDES) > 15
    bad = [(p.relative_to(REPO).as_posix(), n) for p in GUIDES
           for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if SENDS_TO_THE_SCREEN.search(line)]
    assert bad == []


def test_operations_says_what_the_sos_screen_does_not_show():
    text = (REPO / "docs" / "OPERATIONS.md").read_text(encoding="utf-8")
    first = text.split("## 0. 最初の 5 つの操作", 1)[1].split("\n## 1.", 1)[0]
    assert "手元の緊急連絡カード" in first and "SOS の画面には、禁忌も連絡先も出ません" in first


def test_the_sos_screen_really_shows_only_the_code():
    """画面に禁忌や連絡先を出すように変えたら、この試験が落ちる。案内の文も一緒に見直す"""
    html = (REPO / "sos" / "app" / "index.html").read_text(encoding="utf-8")
    assert "禁忌" not in html and "連絡先" not in html
    assert "getElementById('userName').textContent = clientId" in html
