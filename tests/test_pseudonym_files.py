"""手元での仮名化の、原文・下書き・仮名の文を消す道具（2026-12-23 河原さんの決めごと）。DB は偽物、置き場所は一時の場所。架空の中身だけ。

1. 原文・下書き・仮名の文は、その documentHash の記録に未確定が一件も無くなったら消す。遅くとも 30 日で消す。
   記録が一件も DB に無いものは、30 日まで残す
2. 対応表（table.json）は残し、本人のデータの廃棄（scripts/purge_client.py）のときに消す
3. 既定は数えるだけで、--write のときだけ消す。DB を読めないときは 30 日過ぎだけを消す。
   決まった名前のファイルだけを一つずつ消し、知らないファイルがあれば残して知らせる。リンクはたどらない
4. 職員が用意した元の原文のファイルは道具では消さず、自分で消すよう画面で知らせる
"""
import hashlib
import importlib.util
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from nest import ids
from scripts import pseudonym_files as pf

REPO = Path(__file__).resolve().parents[1]
DEFAULTS = (pf.PRIVATE, pf.OUT)  # conftest が一時の場所に差し替える前の値
CODE = "C-" + ids.DISPLAY_ALPHABET[:6]
OTHER = "C-" + ids.DISPLAY_ALPHABET[6:12]
NOW = datetime(2026, 12, 23, 12, 0, 0)
NEW = "20261220-101500-000001"   # 3 日前
NEW2 = "20261221-101500-000002"
OLD = "20261120-101500-000001"   # 33 日前
SECRET = "（架空）ひみつの名前のメモ.txt"


def _h(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load(name):
    spec = importlib.util.spec_from_file_location(name[:-3], REPO / "scripts" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def places(tmp_path):
    private, out = tmp_path / "nest-private" / "pseudonym", tmp_path / "nest-intake"
    private.mkdir(parents=True)
    out.mkdir()
    return SimpleNamespace(private=private, out=out)


def _job(places, code, job, confirmed=True, intake=True):
    """架空の一件を置く。返り値は（フォルダ, 仮名の文, documentHash）。"""
    home = places.private / code
    home.mkdir(exist_ok=True)
    (home / "table.json").write_text("{}\n", encoding="utf-8")
    d = home / job
    d.mkdir()
    draft = "（架空）仮名の文 %s %s" % (code, job)
    (d / "original.txt").write_text("（架空）原文", encoding="utf-8")
    (d / "draft.md").write_text(draft, encoding="utf-8")
    (d / "found.json").write_text("[]\n", encoding="utf-8")
    digest = _h(draft) if confirmed else None
    (d / "record.json").write_text(json.dumps({"originalHash": _h("（架空）原文"), "documentHash": digest}), encoding="utf-8")
    to = places.out / ("%s-%s.md" % (code, job))
    if intake:
        to.write_text(draft, encoding="utf-8")
    return d, to, digest


def _states(**by):
    return lambda hashes: {h: v for h, v in by["of"].items() if h in hashes}


def _run(places, of, write=False):
    return pf.purge(places.private, places.out, _states(of=of), write=write, now=NOW)


# ---- 1：未確定が無くなったら消す。遅くとも 30 日 ----

def test_dry_run_counts_and_removes_nothing(places):
    d, to, h = _job(places, CODE, NEW)
    out = _run(places, {h: (2, 0)})
    assert out["settled"] == ["%s/%s" % (CODE, NEW)] and out["expired"] == [] and out["kept"] == [] and out["errors"] == []
    assert sorted(p.name for p in d.iterdir()) == ["draft.md", "found.json", "original.txt", "record.json"] and to.exists()


def test_a_record_with_nothing_pending_is_removed_with_its_intake_text(places):
    d, to, h = _job(places, CODE, NEW)
    out = _run(places, {h: (2, 0)}, write=True)
    assert out["settled"] == ["%s/%s" % (CODE, NEW)] and out["errors"] == []
    assert not d.exists() and not to.exists()


def test_a_pending_record_keeps_everything(places):
    d, to, h = _job(places, CODE, NEW)
    out = _run(places, {h: (3, 1)}, write=True)
    assert out["kept"] == ["%s/%s" % (CODE, NEW)] and out["settled"] == []
    assert (d / "original.txt").exists() and to.exists()


def test_no_record_in_the_db_is_kept_until_30_days(places):
    d, to, h = _job(places, CODE, NEW)
    d2, to2, _ = _job(places, CODE, NEW2, confirmed=False, intake=False)  # confirm の前（documentHash が無い）
    out = _run(places, {}, write=True)
    assert sorted(out["kept"]) == ["%s/%s" % (CODE, NEW), "%s/%s" % (CODE, NEW2)]
    assert (d / "original.txt").exists() and to.exists() and (d2 / "draft.md").exists()


def test_after_30_days_everything_goes_even_if_pending_or_not_in_the_db(places):
    d, to, h = _job(places, CODE, OLD)
    d2, to2, _ = _job(places, OTHER, OLD)
    out = _run(places, {h: (1, 1)}, write=True)
    assert sorted(out["expired"]) == sorted(["%s/%s" % (CODE, OLD), "%s/%s" % (OTHER, OLD)]) and out["settled"] == []
    assert not d.exists() and not to.exists() and not d2.exists() and not to2.exists()


def test_the_30_days_are_counted_from_the_day_the_original_was_put(places):
    d, _, _ = _job(places, CODE, "20261123-115959-000000")  # 30 日と 1 秒前
    d2, _, _ = _job(places, CODE, "20261123-120001-000000")  # 30 日に 1 秒足りない
    out = _run(places, {}, write=True)
    assert not d.exists() and d2.exists() and len(out["expired"]) == 1


# ---- 2：対応表は残す ----

def test_the_table_stays(places):
    d, _, h = _job(places, CODE, NEW)
    _job(places, CODE, OLD)
    _run(places, {h: (1, 0)}, write=True)
    assert [p.name for p in (places.private / CODE).iterdir()] == ["table.json"]


# ---- 3：DB を読めないとき・知らないファイル・リンク ----

def test_db_down_removes_only_the_expired_and_says_so(places):
    d, to, _ = _job(places, CODE, NEW)
    d2, to2, _ = _job(places, CODE, OLD)

    def down(hashes):
        raise RuntimeError("（架空）つながらない")
    out = pf.purge(places.private, places.out, down, write=True, now=NOW)
    assert d.exists() and to.exists() and not d2.exists() and not to2.exists()
    assert out["expired"] == ["%s/%s" % (CODE, OLD)] and len(out["errors"]) == 1 and "DB を読めない" in out["errors"][0]


def test_the_db_is_not_asked_when_there_is_nothing_to_ask(places):
    _job(places, CODE, NEW, confirmed=False, intake=False)

    def never(hashes):
        raise AssertionError("聞かない")
    assert pf.purge(places.private, places.out, never, now=NOW)["errors"] == []


def test_an_unknown_file_is_left_and_reported_without_its_name(places):
    d, to, h = _job(places, CODE, NEW)
    (d / SECRET).write_text("（架空）", encoding="utf-8")
    (d / ".DS_Store").write_bytes(b"x")  # Finder が作る。中身は見た目の設定だけなので、一緒に消す
    out = _run(places, {h: (1, 0)}, write=True)
    assert [p.name for p in d.iterdir()] == [SECRET] and not to.exists()
    assert out["unknown"] == [(str(d), 1)] and SECRET not in repr(out)


def test_unknown_things_beside_the_jobs_are_left_and_reported(places):
    _job(places, CODE, NEW)
    (places.private / "メモ").mkdir()
    (places.private / CODE / "note.txt").write_text("（架空）", encoding="utf-8")
    (places.private / CODE / "99999999-999999-999999").mkdir()  # 日付として読めない名前
    (places.out / "原文.txt").write_text("（架空）職員が置いた原文", encoding="utf-8")
    (places.out / "案.json").write_text("{}", encoding="utf-8")
    out = _run(places, {}, write=True)
    assert sorted(out["unknown"]) == sorted([(str(places.private), 1), (str(places.private / CODE), 2), (str(places.out), 2)])
    assert (places.out / "原文.txt").exists() and (places.private / CODE / "note.txt").exists()


def test_links_are_not_followed(places, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "original.txt").write_text("（架空）外の原文", encoding="utf-8")
    home = places.private / CODE
    home.mkdir()
    (home / OLD).symlink_to(outside, target_is_directory=True)   # フォルダのふりをしたリンク
    d, to, h = _job(places, CODE, "20261119-101500-000001")
    (d / "original.txt").unlink()
    (d / "original.txt").symlink_to(outside / "original.txt")     # ファイルのふりをしたリンク
    (places.out / ("%s-%s.md" % (OTHER, OLD))).symlink_to(outside / "original.txt")
    out = _run(places, {}, write=True)
    assert (outside / "original.txt").read_text(encoding="utf-8") == "（架空）外の原文"
    assert (home / OLD).is_symlink() and (d / "original.txt").is_symlink() and (places.out / ("%s-%s.md" % (OTHER, OLD))).is_symlink()
    assert not (d / "draft.md").exists()  # 決まった名前の本物のファイルは消える
    assert sorted(out["unknown"]) == sorted([(str(home), 1), (str(d), 1), (str(places.out), 1)])


def test_a_place_that_is_a_link_is_not_opened(places, tmp_path):
    real = tmp_path / "real"
    places.private.rename(real)
    d, _, _ = _job(SimpleNamespace(private=real, out=places.out), CODE, OLD)
    places.private.symlink_to(real, target_is_directory=True)
    out = _run(places, {}, write=True)
    assert (d / "original.txt").exists() and any("リンク" in e for e in out["errors"])


def test_an_intake_text_without_its_folder_goes_after_30_days(places):
    d, to, _ = _job(places, CODE, OLD)
    d2, to2, _ = _job(places, CODE, NEW)
    for folder in (d, d2):
        for p in folder.iterdir():
            p.unlink()
        folder.rmdir()
    out = _run(places, {}, write=True)
    assert not to.exists() and to2.exists()
    assert len(out["expired"]) == 1 and len(out["kept"]) == 1


def test_missing_places_are_fine(tmp_path):
    out = pf.purge(tmp_path / "none" / "pseudonym", tmp_path / "none-intake", lambda hashes: {}, write=True, now=NOW)
    assert out["errors"] == [] and out["kept"] == [] and out["unknown"] == []


def test_a_broken_record_file_counts_as_no_record(places):
    d, to, _ = _job(places, CODE, NEW)
    (d / "record.json").write_text("{こわれている", encoding="utf-8")
    assert _run(places, {}, write=True)["kept"] == ["%s/%s" % (CODE, NEW)]


def test_record_states_reads_counts_per_hash():
    seen = {}

    class Driver:
        def session(self, database):
            class S:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def execute_read(self, work):
                    class Tx:
                        def run(self, query, hashes):
                            seen.update(query=query, hashes=hashes)
                            return [{"h": "a" * 64, "n": 2, "pending": 1}]
                    return work(Tx())
            return S()
    assert pf.record_states(Driver(), {"b" * 64, "a" * 64}) == {"a" * 64: (2, 1)}
    assert seen["hashes"] == ["a" * 64, "b" * 64] and "$hashes" in seen["query"]
    # 台帳 G-121 (c)：記録だけでなく、記録に結ばれたもの・話し手・関わりの相手・続柄の人の未確定も見る（DB での確かめは tests/test_pseudonym_files_live.py）
    for word in ("EVIDENCED_BY", "TOLD_BY", "CONCERNS", "RELATED_TO", "evidenceRecordIds"):
        assert word in seen["query"], word
    assert not any(w in seen["query"].upper() for w in ("DELETE", "SET ", "CREATE", "MERGE", "REMOVE"))


def test_the_places_are_the_ones_the_pseudonymize_tool_writes_to():
    assert DEFAULTS == (Path.home() / "nest-private" / "pseudonym", Path.home() / "nest-intake")
    tool = _load("pseudonymize.py")
    assert (tool.PRIVATE, tool.OUT) == DEFAULTS
    assert pf.CODE.pattern == tool.CODE.pattern


# ---- 道具の入口（scripts/purge_pseudonym.py） ----

class FakeDriver:
    def __init__(self, states):
        self.states = states

    def session(self, database):
        outer = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute_read(self, work):
                class Tx:
                    def run(self, query, hashes):
                        return [{"h": h, "n": outer.states[h][0], "pending": outer.states[h][1]} for h in hashes if h in outer.states]
                return work(Tx())
        return S()


def _args(places, *more):
    return ["--private", str(places.private), "--out", str(places.out), *more]


def test_the_script_counts_by_default_and_tells_what_it_never_removes(places, capsys):
    d, to, h = _job(places, CODE, NEW)
    _job(places, CODE, OLD)
    _job(places, OTHER, NEW)
    (d / SECRET).write_text("（架空）", encoding="utf-8")
    assert _load("purge_pseudonym.py").main(_args(places), driver=FakeDriver({h: (1, 0)})) == 0
    text = capsys.readouterr().out
    assert "未確定なし 1 件" in text and "30 日過ぎ 1 件" in text and "残す 1 件" in text and "消していない" in text
    assert "知らないファイル" in text and str(d) in text and SECRET not in text
    assert "対応表" in text and "purge_client.py" in text
    assert "元の原文のファイル" in text and "自分で消す" in text
    assert (d / "original.txt").exists() and to.exists()


def test_the_script_removes_with_write(places, capsys):
    d, to, h = _job(places, CODE, NEW)
    d2, to2, _ = _job(places, OTHER, NEW)
    assert _load("purge_pseudonym.py").main(_args(places, "--write"), driver=FakeDriver({h: (1, 0)})) == 0
    assert not d.exists() and not to.exists() and d2.exists() and to2.exists()
    assert "消した" in capsys.readouterr().out


def test_the_script_says_when_the_db_cannot_be_read(places, capsys):
    d, _, _ = _job(places, CODE, NEW)
    d2, _, _ = _job(places, CODE, OLD)

    class Down:
        def session(self, database):
            raise RuntimeError("（架空）つながらない")
    assert _load("purge_pseudonym.py").main(_args(places, "--write"), driver=Down()) == 1
    assert d.exists() and not d2.exists() and "DB を読めない" in capsys.readouterr().out


# ---- 2：本人のデータの廃棄で、対応表ごと消す ----

def test_remove_client_takes_the_table_and_every_text_of_that_client_only(places):
    d, to, _ = _job(places, CODE, NEW)
    d2, to2, _ = _job(places, OTHER, NEW)
    dry = pf.remove_client(places.private, places.out, CODE)
    assert dry["files"] == 6 and dry["removed"] == 0 and (places.private / CODE / "table.json").exists()
    out = pf.remove_client(places.private, places.out, CODE, write=True)
    assert out["removed"] == 6 and out["errors"] == [] and out["unknown"] == []
    assert not (places.private / CODE).exists() and not to.exists()
    assert (places.private / OTHER / "table.json").exists() and d2.exists() and to2.exists()


def test_remove_client_leaves_unknown_files_and_reports(places):
    d, _, _ = _job(places, CODE, NEW)
    (places.private / CODE / SECRET).write_text("（架空）", encoding="utf-8")
    out = pf.remove_client(places.private, places.out, CODE, write=True)
    assert [p.name for p in (places.private / CODE).iterdir()] == [SECRET]
    assert out["unknown"] == [(str(places.private / CODE), 1)] and SECRET not in repr(out)


def test_remove_client_wants_a_display_code(places):
    with pytest.raises(ValueError):
        pf.remove_client(places.private, places.out, "../" + CODE, write=True)


DONE = {"ok": True, "written": True, "purgedCounts": [], "voiceFiles": 0, "voiceFilesRemoved": 0, "errors": [],
        "providedRecords": 0, "keptPersons": 0, "keptLinked": [], "retentionId": "RD-1", "auditId": "AUD-1"}


def _purge_script(monkeypatch, places, calls, dry_ok=True):
    mod = _load("purge_client.py")
    monkeypatch.setattr(pf, "PRIVATE", places.private)
    monkeypatch.setattr(pf, "OUT", places.out)

    def fake(d, admin, code, write=False, confirm=None):
        calls.append((write, (places.private / code / "table.json").exists()))
        if not dry_ok:
            return {"ok": False, "errors": ["（架空）保存の判断が無い"], "written": False}
        if write and confirm != code:
            return {"ok": False, "errors": ["仮名の打ち返しが合わない"], "written": False}
        return dict(DONE, written=write)
    monkeypatch.setattr(mod.purge, "purge", fake)
    return mod


def test_purge_client_dry_run_counts_the_local_files(monkeypatch, places, capsys):
    _job(places, CODE, NEW)
    mod = _purge_script(monkeypatch, places, [])
    assert mod._purge(None, SimpleNamespace(admin="STF-1", code=CODE, write=False, confirm=None)) == 0
    text = capsys.readouterr().out
    assert "手元の仮名化のファイル" in text and "6 件" in text
    assert (places.private / CODE / "table.json").exists()


def test_purge_client_removes_the_local_files_before_the_db(monkeypatch, places, capsys):
    _, to, _ = _job(places, CODE, NEW)
    calls = []
    mod = _purge_script(monkeypatch, places, calls)
    assert mod._purge(None, SimpleNamespace(admin="STF-1", code=CODE, write=True, confirm=CODE)) == 0
    assert calls == [(False, True), (True, False)]  # 確かめる（消さない）→ 手元を消す → DB を消す
    assert not (places.private / CODE).exists() and not to.exists()
    assert "手元の仮名化のファイル" in capsys.readouterr().out


@pytest.mark.parametrize("confirm, dry_ok", [("C-ZZZZZZ", True), (None, True), (CODE, False)])
def test_purge_client_keeps_the_local_files_when_the_purge_is_refused(monkeypatch, places, confirm, dry_ok):
    _, to, _ = _job(places, CODE, NEW)
    mod = _purge_script(monkeypatch, places, [], dry_ok=dry_ok)
    assert mod._purge(None, SimpleNamespace(admin="STF-1", code=CODE, write=True, confirm=confirm)) == 1
    assert (places.private / CODE / "table.json").exists() and to.exists()


def test_purge_client_does_not_touch_the_db_when_a_local_file_cannot_be_removed(monkeypatch, places, capsys):
    _job(places, CODE, NEW)
    calls = []
    mod = _purge_script(monkeypatch, places, calls)
    monkeypatch.setattr(pf, "remove_client", lambda *a, **k: {"files": 6, "removed": 5, "unknown": [], "errors": ["（架空）消せなかった"]})
    assert mod._purge(None, SimpleNamespace(admin="STF-1", code=CODE, write=True, confirm=CODE)) == 1
    assert [w for w, _ in calls] == [False] and "DB は消していない" in capsys.readouterr().out
