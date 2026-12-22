"""はじめての方向けの一冊 docs/MANUAL.md（導入ガイドと取扱説明書。2026-12-23 河原さん。台帳 G-116）。DB を使わない。

- 実データを Claude に渡さないこと・練習用の印を実データの DB に付けないことを書いてある
- 書いた scripts/… の道具と、その引数が実在する。DB を使う試験を試走の DB に向ける書き方が無い
- 文書の中のリンクの先（見出し・文書）が実在する
- 前の版（docs/archive/）には「使わない」と書いてあり、バックアップの答えは今の手順になっている
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MANUAL = REPO / "docs" / "MANUAL.md"


def _text(path="docs/MANUAL.md"):
    return (REPO / path).read_text(encoding="utf-8")


def _commands():
    """```bash の枠の、道具を打つ行（道具の名前・副命令・-- の引数）"""
    out = []
    for block in re.findall(r"```bash\n(.*?)```", _text(), re.S):
        for line in block.splitlines():
            m = re.match(r"uv run python scripts/(\w+\.py)(.*)", line.split("  #")[0].strip())
            if m:
                words = m.group(2).split()
                sub = words[0] if words and re.fullmatch(r"[a-z]+", words[0]) else None
                out.append((m.group(1), sub, tuple(re.findall(r"(--[a-z-]+)", m.group(2)))))
    return sorted(set(out), key=str)


def test_the_limits_are_written_at_the_top():
    head = _text().split("## 目次", 1)[0]
    assert "実際の利用者の情報を Claude に渡しません" in head
    assert "手元の緊急連絡カードが先" in head
    assert "未確認" in head


def test_the_practice_mark_comes_with_a_warning():
    step = _text().split("### 手順 6：", 1)[1].split("### 手順 7：", 1)[0]
    assert "tests/live_mark.py" in step and "実際の利用者の情報を入れる DB では、絶対に打たないでください" in step


@pytest.mark.parametrize("script,sub,flags", _commands())
def test_commands_and_their_options_exist(script, sub, flags):
    args = [sys.executable, str(REPO / "scripts" / script)]
    out = subprocess.run(args + ([sub] if sub else []) + ["--help"], cwd=REPO, capture_output=True, text=True)
    if sub and out.returncode != 0:
        pytest.fail(out.stderr)
    top = subprocess.run(args + ["--help"], cwd=REPO, capture_output=True, text=True).stdout
    shown = out.stdout + top
    assert (sub is None or sub in top) and [f for f in flags if f not in shown] == []


def test_command_blocks_have_no_trailing_notes():
    """Mac の標準のターミナル（zsh）は、貼り付けた行の「# 説明」も引数として渡す。初心者は枠をそのまま貼るので、説明は枠の外に書く"""
    for block in re.findall(r"```bash\n(.*?)```", _text(), re.S):
        assert not [line for line in block.splitlines() if re.search(r"(^|\s)#", line)]
    for path in ("docs/OPERATIONS.md", "docs/SETUP_GUIDE.md", "docs/QUICK_START.md"):
        assert "`#` から後ろは説明なので、打たない" in _text(path), path


def test_every_command_in_the_manual_was_found():
    names = {s for s, _, _ in _commands()}
    assert {"apply_schema.py", "bootstrap_admin.py", "desktop_config.py", "gate_staff.py", "new_client.py", "review_proposals.py",
            "backup.py", "staff_token.py"} <= names


def test_links_inside_the_manual_point_at_a_heading():
    heads = set()
    for h in re.findall(r"^#+ (.+)$", _text(), re.M):
        heads.add(re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-"))
    links = re.findall(r"\]\(#([^)]+)\)", _text())
    assert links and [x for x in links if x not in heads] == []


def test_named_docs_exist():
    names = set(re.findall(r"`(docs/[\w./-]+\.md)`", _text()))
    assert names and [n for n in names if not (REPO / n).exists()] == []


def test_the_entry_docs_point_at_the_manual():
    for path in ("README.md", "docs/QUICK_START.md", "docs/SETUP_GUIDE.md", "docs/OPERATIONS.md", "docs/FAQ.md"):
        assert "docs/MANUAL.md" in _text(path), path


def test_the_old_manual_says_not_to_use_it():
    for path in ("docs/archive/COMPLETE_MANUAL.md", "docs/archive/COMPLETE_MANUAL.html"):
        assert "今は使えません" in _text(path) and "docs/MANUAL.md" in _text(path), path


def test_db_tests_are_never_shown_without_the_test_db():
    """DB を使う試験は試験用の DB だけ（台帳 G-103）。向き先の無い書き方を入口の文書に残さない"""
    for path in ("README.md", "docs/QUICK_START.md", "docs/SETUP_GUIDE.md", "docs/FAQ.md", "docs/MANUAL.md"):
        for line in _text(path).splitlines():
            assert "NEST_LIVE_DB=1" not in line or "NEST_DB_TARGET=test" in line, (path, line)


def test_faq_backup_answer_is_the_current_one():
    faq = _text("docs/FAQ.md")
    answer = faq.split("### Q: バックアップはどうすればよいですか？", 1)[1].split("\n### ", 1)[0]
    assert "scripts/backup.py dump" in answer and "手順はまだ" not in answer
