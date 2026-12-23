# -*- coding: utf-8 -*-
"""手元での仮名化のファイルを消す日（2026-12-23 河原さん。台帳 G-122）。音声と同じ、週に一度・金曜日のバックアップの日に流す。

- 手順書（docs/OPERATIONS.md）の 7 の最初の枠で、DB を起こす → purge_pseudonym（数える → 消す）→ DB を止める → バックアップ、の順
- その枠の purge_pseudonym の行を、そのまま流す（置き場所だけ一時の場所に。DB は偽物）と、未確定が無いものと 30 日過ぎを消し、ほかを残す
"""
from test_pseudonym_files import CODE, NEW, NEW2, OLD, FakeDriver, _job, places  # noqa: F401  places はフィクスチャ
from test_voice_purge_day import _first_block, _section, dc


def test_backup_block_runs_purge_pseudonym_between_up_and_down():
    cmds = [l.split("  #")[0].strip() for l in _first_block(7).splitlines()]
    at = lambda s: next(i for i, c in enumerate(cmds) if c.endswith(s))  # noqa: E731
    assert at("up -d") < at("scripts/purge_pseudonym.py") < at("scripts/purge_pseudonym.py --write") < at(" down") < at("backup.py dump")


def test_backup_block_purge_pseudonym_lines_run_as_written(places):  # noqa: F811
    settled, to, h = _job(places, CODE, NEW)
    old, _, _ = _job(places, CODE, OLD)
    new, _, _ = _job(places, CODE, NEW2)
    lines = [l for l in dc.lines("purge_pseudonym.py") if l in _first_block(7)]
    assert len(lines) == 2
    m = dc.load("purge_pseudonym.py")
    for line in lines:
        assert m.main(dc.argv(line, {}) + ["--private", str(places.private), "--out", str(places.out)], driver=FakeDriver({h: (1, 0)})) == 0
    assert not settled.exists() and not to.exists() and not old.exists() and new.exists()
    assert (places.private / CODE / "table.json").exists()


def test_step7_says_the_pseudonym_files_go_on_the_same_day():
    s = _section(7)
    assert "purge_pseudonym" in s and "PSEUDONYM_INTAKE.md" in s
