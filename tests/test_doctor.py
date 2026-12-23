"""N-30：doctor.sh を新しい構成に合わせる。DB も本物の Docker も使わない（偽の HOME と偽の docker で確かめる）。

確かめる項目：
- 前の DB のコンテナが動いていない
- 新しい二つのコンテナは、動いていれば 127.0.0.1 だけで待ち受けている（止まっているのは正しい状態）
- 接続の設定のファイルがあり、権限が 600（中身は読まない）
- .mcp.json が nest-personal・nest-resource を持ち、前の neo4j・neo4j-shared を持たない
- スキルのリンクが、このリポジトリの claude-skills を指している。外したスキルのリンクが残っていない
- 正典のずれが 0 件
- FileVault が有効（fdesetup status。N-33）
- バックアップの置き場所 ~/nest-backup/ は、あれば権限 700・Time Machine の対象外（N-33。無ければ知らせるだけ）
- 音声の置き場所 nest_voice_data/ は、あれば権限 700・Time Machine の対象外（N-37。無ければ知らせるだけ）。
  試験では NEST_VOICE_DIR で一時の場所を指す（リポジトリの中に作らない）
"""
import os
import stat
import time
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DOCTOR = REPO / "scripts" / "doctor.sh"
SKILLS = sorted(p.name for p in (REPO / "claude-skills").iterdir() if (p / "SKILL.md").is_file())


def _run(tmp_path, ps_lines, *, env_mode=0o600, extra_links=(), drop_link=None, filevault="On", backup_mode=None,
         excluded=True, voice_mode=None, voice_ages=(), config_files=None, private_modes=None, intake_modes=None,
         pseudonym_days=3, intake_days=3):
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    if private_modes is not None:  # 手元での仮名化の置き場所（上のフォルダ, 中のフォルダ, ファイル）。中身は架空
        job = home / "nest-private" / "pseudonym" / "C-ZZZZZZ" / _job_name(pseudonym_days)
        job.mkdir(parents=True)
        (job / PRIVATE_FILE).write_text(PRIVATE_TEXT, encoding="utf-8")
        os.chmod(job / PRIVATE_FILE, private_modes[2])
        for d in (job, job.parent, job.parent.parent):
            os.chmod(d, private_modes[1])
        os.chmod(home / "nest-private", private_modes[0])
    if intake_modes is not None:   # （フォルダ, ファイル）
        (home / "nest-intake").mkdir()
        intake_file = home / "nest-intake" / ("C-ZZZZZZ-%s.md" % _job_name(intake_days))
        intake_file.write_text(PRIVATE_TEXT, encoding="utf-8")
        os.chmod(intake_file, intake_modes[1])
        (home / "nest-intake" / "原文.txt").write_text(PRIVATE_TEXT, encoding="utf-8")  # 職員が置いた、道具の知らないファイル（古くても数えない）
        os.chmod(home / "nest-intake" / "原文.txt", intake_modes[1])
        old = time.time() - 90 * 86400
        os.utime(home / "nest-intake" / "原文.txt", (old, old))
        os.chmod(home / "nest-intake", intake_modes[0])
    (home / ".config" / "nest").mkdir(parents=True)
    env_file = home / ".config" / "nest" / "neo4j-redesign.env"
    env_file.write_text("# 架空\n", encoding="utf-8")
    os.chmod(env_file, env_mode)
    for name, mode in (config_files or {}).items():  # ~/.config/nest/ のほかの設定のファイル（N-38）
        f = home / ".config" / "nest" / name
        f.write_text("{}\n", encoding="utf-8")
        os.chmod(f, mode)
    skills = home / ".claude" / "skills"
    skills.mkdir(parents=True)
    for s in SKILLS:
        if s != drop_link:
            (skills / s).symlink_to(REPO / "claude-skills" / s)
    for name in extra_links:
        (skills / name).symlink_to(tmp_path / "gone" / name)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "docker"
    fake.write_text("#!/bin/sh\n[ \"$1\" = ps ] && cat \"$FAKE_PS\"\nexit 0\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    # 偽の fdesetup・tmutil（N-33）。tmutil isexcluded は本物と同じ形で一行を返す
    for name, body in (("fdesetup", "echo \"FileVault is $FAKE_FV.\""),
                       ("tmutil", "echo \"[$FAKE_TM]  $2\"")):
        f = bin_dir / name
        f.write_text("#!/bin/sh\n%s\n" % body, encoding="utf-8")
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    if backup_mode is not None:
        (home / "nest-backup").mkdir()
        os.chmod(home / "nest-backup", backup_mode)
    voice = tmp_path / "nest_voice_data"
    if voice_mode is not None:
        voice.mkdir()
        os.chmod(voice, voice_mode)
        for n, (name, days) in enumerate(voice_ages):  # 音声の名前と、置いてからの日数
            f = voice / name
            f.write_bytes(b"x")
            old = time.time() - days * 86400
            os.utime(f, (old, old))
    ps = tmp_path / "ps.txt"
    ps.write_text("".join(line + "\n" for line in ps_lines), encoding="utf-8")
    env = dict(os.environ, HOME=str(home), PATH="%s:%s" % (bin_dir, os.environ["PATH"]), FAKE_PS=str(ps), FAKE_FV=filevault,
               FAKE_TM="Excluded" if excluded else "Included", NEST_VOICE_DIR=str(voice))
    return subprocess.run(["bash", str(DOCTOR)], cwd=REPO, env=env, capture_output=True, text=True, timeout=120)


def test_all_pass_when_the_dbs_are_stopped(tmp_path):
    out = _run(tmp_path, [])
    assert out.returncode == 0, out.stdout + out.stderr
    assert "FAIL" not in out.stdout


def test_all_pass_when_the_new_dbs_listen_on_localhost_only(tmp_path):
    out = _run(tmp_path, ["nest-redesign-personal 127.0.0.1:37474->7474/tcp, 127.0.0.1:37687->7687/tcp",
                          "nest-redesign-resource 127.0.0.1:38474->7474/tcp, 127.0.0.1:38687->7687/tcp"])
    assert out.returncode == 0, out.stdout + out.stderr


@pytest.mark.parametrize("line", ["nest-support-neo4j 0.0.0.0:7688->7687/tcp", "support-db-neo4j 0.0.0.0:7687->7687/tcp"])
def test_fails_when_an_old_db_runs(tmp_path, line):
    out = _run(tmp_path, [line])
    assert out.returncode == 1 and line.split()[0] in out.stdout


def test_fails_when_a_new_db_listens_on_all_addresses(tmp_path):
    out = _run(tmp_path, ["nest-redesign-personal 0.0.0.0:37687->7687/tcp"])
    assert out.returncode == 1 and "nest-redesign-personal" in out.stdout


def test_the_test_db_is_checked_like_the_others(tmp_path):
    # 2026-11-12 河原さん（案 A。台帳 G-103）：試験用の DB（nest-redesign-test。36687）も、動いていれば 127.0.0.1 だけで待ち受ける
    ok = _run(tmp_path / "a", ["nest-redesign-test 127.0.0.1:36474->7474/tcp, 127.0.0.1:36687->7687/tcp"])
    assert ok.returncode == 0 and "nest-redesign-test: 127.0.0.1 だけで待ち受けている" in ok.stdout, ok.stdout
    bad = _run(tmp_path / "b", ["nest-redesign-test 0.0.0.0:36687->7687/tcp"])
    assert bad.returncode == 1 and "nest-redesign-test" in bad.stdout
    stopped = _run(tmp_path / "c", [])
    assert "nest-redesign-test: 止まっている" in stopped.stdout


def test_fails_when_the_settings_file_is_readable_by_others(tmp_path):
    out = _run(tmp_path, [], env_mode=0o644)
    assert out.returncode == 1 and "600" in out.stdout


def test_fails_when_a_removed_skill_link_remains(tmp_path):
    out = _run(tmp_path, [], extra_links=["wamnet-provider-sync"])
    assert out.returncode == 1 and "wamnet-provider-sync" in out.stdout


def test_fails_when_a_skill_link_is_missing(tmp_path):
    out = _run(tmp_path, [], drop_link="neo4j-support-db")
    assert out.returncode == 1 and "neo4j-support-db" in out.stdout


def test_doctor_does_not_read_the_settings_file():
    text = DOCTOR.read_text(encoding="utf-8")
    for word in ("cat ", "source ", ". \"$", "grep", "dotenv"):
        for line in text.splitlines():
            if "neo4j-redesign.env" in line or "ENV_FILE" in line:
                assert word not in line, line


# ---- N-33（2026-11-06 河原さん。止まる点 F-1）：バックアップは要配慮個人情報の写し ----

def test_fails_when_filevault_is_off(tmp_path):
    out = _run(tmp_path, [], filevault="Off")
    assert out.returncode == 1 and "FileVault" in out.stdout


def test_backup_place_absent_is_only_info(tmp_path):
    out = _run(tmp_path, [])
    assert out.returncode == 0, out.stdout + out.stderr
    assert "nest-backup" in out.stdout


def test_backup_place_passes_when_private_and_excluded(tmp_path):
    out = _run(tmp_path, [], backup_mode=0o700)
    assert out.returncode == 0, out.stdout + out.stderr


def test_fails_when_the_backup_place_is_readable_by_others(tmp_path):
    out = _run(tmp_path, [], backup_mode=0o755)
    assert out.returncode == 1 and "700" in out.stdout


def test_fails_when_the_backup_place_is_in_time_machine(tmp_path):
    out = _run(tmp_path, [], backup_mode=0o700, excluded=False)
    assert out.returncode == 1 and "Time Machine" in out.stdout


# ---- N-37（2026-11-06 河原さん。止まる点 F-1）：音声は nest のデータの下、権限 700、Time Machine の対象外 ----

def test_voice_place_absent_is_only_info(tmp_path):
    out = _run(tmp_path, [])
    assert out.returncode == 0, out.stdout + out.stderr
    assert "nest_voice_data" in out.stdout


def test_voice_place_passes_when_private_and_excluded(tmp_path):
    out = _run(tmp_path, [], voice_mode=0o700)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "nest_voice_data: 権限 700" in out.stdout


def test_fails_when_the_voice_place_is_readable_by_others(tmp_path):
    out = _run(tmp_path, [], voice_mode=0o755)
    assert out.returncode == 1 and "nest_voice_data の権限が 755" in out.stdout


def test_fails_when_the_voice_place_is_in_time_machine(tmp_path):
    out = _run(tmp_path, [], voice_mode=0o700, excluded=False)
    assert out.returncode == 1 and "nest_voice_data が Time Machine の対象" in out.stdout


def test_the_default_voice_place_is_in_the_repository():
    assert 'VOICE_DIR="${NEST_VOICE_DIR:-${PROJECT_DIR}/nest_voice_data}"' in DOCTOR.read_text(encoding="utf-8")


# ---- G-77 の直し（2026-11-06 河原さん）：30 日を過ぎた音声が残っていれば知らせる ----

H = "a" * 64


def test_voice_older_than_30_days_is_flagged(tmp_path):
    out = _run(tmp_path, [], voice_mode=0o700, voice_ages=[(H + ".webm", 31), ("b" * 64 + ".m4a", 2)])
    assert out.returncode == 1
    assert "30 日を過ぎた音声が 1 件" in out.stdout and "purge_voice.py --write" in out.stdout


def test_recent_voice_and_other_files_are_fine(tmp_path):
    out = _run(tmp_path, [], voice_mode=0o700, voice_ages=[(H + ".webm", 2), ("README.txt", 90)])
    assert out.returncode == 0, out.stdout + out.stderr
    assert "30 日を過ぎた音声は無い" in out.stdout


# ---- N-38：新しい Mac の手順の結果。~/.config/nest/ のほかの設定のファイル ----

CONFIG_FILES = ("field-ui-staff.json", "external-api-record.json", "external-api-features.json", "nest-gate.env")  # nest-gate.env は G-96 (f)


def test_other_config_files_absent_are_warned(tmp_path):
    """無いのは新しい Mac では当然だが、設定済みの Mac では壊れている印。INFO ではなく WARN（止まる点 F-3、河原さん）。FAIL にはしない"""
    out = _run(tmp_path, [])
    assert out.returncode == 0, out.stdout
    lines = out.stdout.splitlines()
    for name in CONFIG_FILES:
        assert any("WARN" in line and name in line for line in lines), out.stdout
    assert "%d warned" % len(CONFIG_FILES) in out.stdout


def test_no_warning_when_the_other_config_files_are_there(tmp_path):
    out = _run(tmp_path, [], config_files={n: 0o600 for n in CONFIG_FILES})
    assert "0 warned" in out.stdout and not any("WARN" in l and (".json" in l or ".env" in l) for l in out.stdout.splitlines())


def test_other_config_files_pass_when_600(tmp_path):
    out = _run(tmp_path, [], config_files={n: 0o600 for n in CONFIG_FILES})
    assert out.returncode == 0, out.stdout


@pytest.mark.parametrize("name", CONFIG_FILES)
def test_fails_when_an_other_config_file_is_readable_by_others(tmp_path, name):
    out = _run(tmp_path, [], config_files={name: 0o644})
    assert out.returncode == 1
    assert any("FAIL" in line and name in line for line in out.stdout.splitlines()), out.stdout


def test_doctor_says_when_the_test_db_is_up(tmp_path):
    # 2026-11-12 河原さん：ふだんの down では試験用の DB が止まらないので、起きているときに一行で知らせる（止め忘れを防ぐ）
    up = _run(tmp_path / "a", ["nest-redesign-test 127.0.0.1:36474->7474/tcp, 127.0.0.1:36687->7687/tcp"])
    assert "試験用の DB が起きている（使い終わったら stop neo4j-test も打つ。down だけでは止まらない）" in up.stdout, up.stdout
    assert up.returncode == 0
    down = _run(tmp_path / "b", [])
    assert "試験用の DB が起きている" not in down.stdout


# ---- 2026-12-23 河原さん：手元での仮名化の置き場所（~/nest-private/・~/nest-intake/）。権限 700・600、Time Machine の対象外。中身は読まない・表示しない ----

PRIVATE_FILE = "original.txt"


def _job_name(days):
    """days 日前に原文を置いた一件の名前（scripts/pseudonymize.py の make が付ける形）。"""
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() - days * 86400)) + "-000001"

PRIVATE_TEXT = "DOCTOR-MUST-NOT-SHOW-THIS\n"
GOOD = dict(private_modes=(0o700, 0o700, 0o600), intake_modes=(0o700, 0o600))


def _lines(out, word):
    return [l for l in out.stdout.splitlines() if word in l]


def test_pseudonym_places_absent_are_only_info(tmp_path):
    out = _run(tmp_path, [])
    assert out.returncode == 0, out.stdout + out.stderr
    assert any("INFO" in l for l in _lines(out, "~/nest-private")) and any("INFO" in l for l in _lines(out, "~/nest-intake"))


def test_pseudonym_places_pass_when_private_and_excluded(tmp_path):
    out = _run(tmp_path, [], **GOOD)
    assert out.returncode == 0, out.stdout + out.stderr
    for place in ("~/nest-private", "~/nest-intake"):
        assert any("OK" in l and "700" in l and "600" in l for l in _lines(out, place)), out.stdout
        assert any("OK" in l and "Time Machine の対象外" in l for l in _lines(out, place)), out.stdout


@pytest.mark.parametrize("change, place, word", [
    (dict(private_modes=(0o755, 0o700, 0o600)), "~/nest-private", "755"),
    (dict(private_modes=(0o700, 0o755, 0o600)), "~/nest-private", "700 でないフォルダが 3 個"),
    (dict(private_modes=(0o700, 0o700, 0o644)), "~/nest-private", "600 でないファイルが 1 個"),
    (dict(intake_modes=(0o750, 0o600)), "~/nest-intake", "750"),
    (dict(intake_modes=(0o700, 0o644)), "~/nest-intake", "600 でないファイルが 2 個"),
])
def test_fails_when_a_pseudonym_place_is_open_to_others(tmp_path, change, place, word):
    out = _run(tmp_path, [], **dict(GOOD, **change))
    assert out.returncode == 1
    assert any("FAIL" in l and word in l for l in _lines(out, place)), out.stdout


def test_fails_when_the_pseudonym_places_are_in_time_machine(tmp_path):
    out = _run(tmp_path, [], excluded=False, **GOOD)
    assert out.returncode == 1
    for place in ("~/nest-private", "~/nest-intake"):
        assert any("FAIL" in l and "Time Machine の対象" in l for l in _lines(out, place)), out.stdout


def test_doctor_shows_nothing_from_inside_the_pseudonym_places(tmp_path):
    for n, kw in enumerate((GOOD, dict(private_modes=(0o700, 0o755, 0o644), intake_modes=(0o700, 0o644)))):
        out = _run(tmp_path / str(n), [], **kw)
        for word in ("DOCTOR-MUST-NOT-SHOW-THIS", "C-ZZZZZZ", _job_name(3)[:8], PRIVATE_FILE, "原文.txt"):
            assert word not in out.stdout + out.stderr, word


def test_doctor_does_not_read_inside_the_pseudonym_places():
    text = DOCTOR.read_text(encoding="utf-8")
    lines = [l for l in text.splitlines() if "PSEUDO_" in l or "nest-private" in l or "nest-intake" in l]
    assert lines
    for line in lines:
        for word in ("cat ", "grep -r", "head ", "tail ", "-print ", "-exec", "source "):
            assert word not in line, line


# ---- 台帳 G-121 (j)（2026-12-23 河原さん）：30 日を過ぎた原文・下書き・仮名の文が残っていれば FAIL（音声と同じ）。
#      日時はフォルダとファイルの名前から数える。中身は読まない。出すのは個数だけ ----

def test_recent_pseudonym_files_are_fine(tmp_path):
    out = _run(tmp_path, [], pseudonym_days=29, intake_days=29, **GOOD)
    assert out.returncode == 0, out.stdout + out.stderr
    assert any("OK" in l and "30 日を過ぎた原文・下書き・仮名の文は無い" in l for l in out.stdout.splitlines()), out.stdout


@pytest.mark.parametrize("days, word", [(dict(pseudonym_days=31), "原文・下書きが 1 件"), (dict(intake_days=31), "仮名の文が 1 件"),
                                        (dict(pseudonym_days=40, intake_days=40), "原文・下書きが 1 件")])
def test_pseudonym_files_older_than_30_days_are_flagged_by_count_only(tmp_path, days, word):
    out = _run(tmp_path, [], **dict(GOOD, **days))
    assert out.returncode == 1
    line = [l for l in out.stdout.splitlines() if "FAIL" in l and "30 日を過ぎた" in l and "purge_pseudonym.py --write" in l]
    assert len(line) == 1 and word in line[0], out.stdout
    for name in ("C-ZZZZZZ", _job_name(31)[:6], "原文.txt"):
        assert name not in out.stdout + out.stderr


def test_only_one_place_is_enough_for_the_age_check(tmp_path):
    out = _run(tmp_path, [], intake_modes=(0o700, 0o600), intake_days=31)
    assert out.returncode == 1 and "仮名の文が 1 件" in out.stdout
    none = _run(tmp_path / "none", [])
    assert "30 日を過ぎた原文" not in none.stdout
