"""手元での仮名化（nest/pseudonym.py・scripts/pseudonymize.py。2026-12-23 河原さん。台帳 G-118）。DB もモデルも使わない。

ローカル LLM の答えは偽のもので置き換える。人物・場所・番号はすべて架空。
"""
import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

from nest import pseudonym as ps

REPO = Path(__file__).resolve().parents[1]
CODE = "C-ZZZZZZ"
TEXT = ("相談者は桐谷 澄江さん（74）。長男の遼平と二人暮らし。\n"
        "遼平は平成4年6月3日生まれ、卵アレルギーがある。【確認済み】\n"
        "りょうちゃんと呼ぶと落ち着く。日中はつばさ工房わかばに通う。\n"
        "携帯は〇九〇の一二三四の五六七八、メールは hina.k@example.jp、受給者証番号は4099123456。\n")
FOUND = [{"text": "桐谷 澄江さん", "kind": "person"}, {"text": "遼平", "kind": "person"},
         {"text": "りょうちゃん", "kind": "person"}, {"text": "つばさ工房わかば", "kind": "facility"}]


def _reply(entities):
    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"entities": entities}, ensure_ascii=False)}}]}


# --- 送り先と、モデルの答え ---

@pytest.mark.parametrize("url", ["https://example.com", "http://192.168.0.2:1234", "http://localhost.example.com:1234", "http://127.0.0.1@evil.example"])
def test_only_this_mac_is_asked(url):
    with pytest.raises(ps.Stop):
        ps.detect(TEXT, "m", url=url, post=lambda u, b: _reply(FOUND))


def test_words_not_in_the_text_are_dropped():
    got = ps.detect(TEXT, "m", post=lambda u, b: _reply(FOUND + [{"text": "山田", "kind": "person"}]))
    assert "山田" not in [e["text"] for e in got] and "遼平" in [e["text"] for e in got]


@pytest.mark.parametrize("reply", [{}, _reply([]), {"choices": [{"finish_reason": "length", "message": {"content": '{"entities": []}'}}]},
                                   {"choices": [{"message": {"content": "わかりました"}}]}])
def test_a_broken_or_empty_answer_stops(reply):
    with pytest.raises(ps.Stop):
        ps.detect(TEXT, "m", post=lambda u, b: reply)


# --- 置き換え ---

def test_names_numbers_and_facilities_are_replaced_and_support_facts_stay():
    table = ps.new_table()
    ps.learn(table, FOUND)
    out = ps.render(TEXT, table, FOUND)
    for gone in ("桐谷", "澄江", "遼平", "りょう", "つばさ工房", "六七八", "hina", "4099123456", "6月3日"):
        assert gone not in out, gone
    for kept in ("卵アレルギー", "【確認済み】", "落ち着く", "（74）"):
        assert kept in out, kept


def test_the_honorific_goes_with_the_name():
    table = ps.new_table()
    ps.learn(table, FOUND)
    assert "相談者は人A（74）" in ps.render(TEXT, table, FOUND)


def test_the_same_person_keeps_the_label_in_the_next_text():
    table = ps.new_table()
    ps.learn(table, FOUND)
    ps.set_role(table, "人B", "本人")
    later = [{"text": "倉橋", "kind": "person"}, {"text": "遼平くん", "kind": "person"}]
    ps.learn(table, later)
    out = ps.render("倉橋さんから電話。遼平くんは元気。", table, later)
    assert out == "人Dから電話。本人は元気。"


def test_nobody_is_merged_on_the_word_of_the_model():
    """モデルが付けた「同じ人」の印は読まない。架空の文で、全員を同じ人と答えて母と本人が混ざった（2026-12-23）"""
    table = ps.new_table()
    ps.learn(table, [{"text": t, "kind": "person", "group": "1"} for t in ("桐谷 澄江さん", "遼平", "真鍋")])
    assert ps.render("澄江と遼平と真鍋", table) == "人Aと人Bと人C"
    assert "group" not in ps.PROMPT and "group" not in json.dumps(ps.SCHEMA)


@pytest.mark.parametrize("words", [["桐谷 澄江", "桐谷", "遼平"], ["桐谷遼平", "桐谷 澄江", "桐谷", "遼平"], ["桐谷", "桐谷澄江", "澄江"]])
def test_a_surname_alone_is_left_undecided(words):
    table = ps.new_table()
    ps.learn(table, [{"text": w, "kind": "person"} for w in words])
    assert ps.render("桐谷さんに電話。", table) == "（姓）に電話。"
    assert ps.check("（姓）に電話。", table)["review"]


def test_the_full_name_and_the_given_name_are_one_person():
    table = ps.new_table()
    ps.learn(table, [{"text": "澄江", "kind": "person"}])
    ps.learn(table, [{"text": "桐谷澄江さん", "kind": "person"}, {"text": "倉橋 ひなの", "kind": "person"}])
    assert ps.render("桐谷澄江、澄江、倉橋ひなの、ひなの", table) == "人A、人A、人B、人B"


def test_staff_can_join_a_nickname_to_a_person():
    table = ps.new_table()
    ps.learn(table, [{"text": "遼平", "kind": "person"}, {"text": "R.K.", "kind": "person"}])
    ps.set_role(table, "人A", "本人")
    ps.same(table, "人B", "人A")
    assert ps.render("R.K.と遼平", table) == "本人と本人"
    ps.learn(table, [{"text": "真鍋", "kind": "person"}])
    assert ps.render("真鍋", table) == "人C"  # 前に使った呼び名を、別の人に使い回さない


def test_a_one_letter_name_does_not_break_other_words():
    table = ps.new_table()
    found = [{"text": "光", "kind": "person"}]
    ps.learn(table, found)
    assert ps.render("光は日光が苦手。光くんは観光に行く。", table, found) == "人Aは日光が苦手。人Aは観光に行く。"


def test_public_offices_and_hospitals_stay():
    table = ps.new_table()
    found = [{"text": "西", "kind": "person"}, {"text": "架空西病院", "kind": "organization"}]
    ps.learn(table, found)
    assert ps.render("西さんは架空西病院に行った。", table, found) == "人Aは架空西病院に行った。"


@pytest.mark.parametrize("role", ["", "母\n", "桐谷の母", "人A", "とても長い役割の名前を書いてしまった場合", "母1"])
def test_a_role_that_could_carry_a_name_is_refused(role):
    table = ps.new_table()
    ps.learn(table, [{"text": "桐谷", "kind": "person"}])
    with pytest.raises(ps.Stop):
        ps.set_role(table, "人A", role)


def test_two_people_cannot_have_the_same_role():
    table = ps.new_table()
    ps.learn(table, FOUND)
    ps.set_role(table, "人A", "母")
    with pytest.raises(ps.Stop):
        ps.set_role(table, "人B", "母")


# --- 規則だけの点検（モデルなし） ---

@pytest.mark.parametrize("text", ["電話は090-1234-5678", "電話は０９０－１２３４－５６７８", "〇九〇の一二三四の五六七八", "a.b@example.jp", "@ryo_train_0603",
                                  "番号 21987651", "北九州500あ1234", "平成4年6月3日生まれ", "生年月日：1992年6月3日", "暗証番号は誕生日と同じ（0603）", "https://example.jp/x"])
def test_the_check_stops_on_things_that_point_at_a_person(text):
    assert ps.check(text, ps.new_table())["stop"], text


def test_the_check_stops_on_a_known_name():
    table = ps.new_table()
    ps.learn(table, FOUND)
    assert ps.check("澄江が来た", table)["stop"]


@pytest.mark.parametrize("text", ["西黒崎駅の3番ホームによくいる", "福津市にいて", "海音寺病院に運ばれた", "事故で亡くなり新聞にも載った", "元市議で", "本人と呼ぶと落ち着く",
                                  "古賀野さんに伝える", "人Aから電話"])
def test_the_check_asks_a_person_to_look(text):
    got = ps.check(text, ps.new_table())
    assert got["review"] and not got["stop"], got


@pytest.mark.parametrize("text", ["2026-10-15 初回面談。母から聞いた。", "療育手帳B1。次の更新は 2028年3月。", "11/2 14:10 電話。大きな音が苦手。【伝聞】",
                                  "体重は42kg、週4日通う。お母さんと暮らす。"])
def test_ordinary_support_records_pass(text):
    assert ps.check(text, ps.new_table()) == {"stop": [], "review": []}


# --- 端末の道具：原文と対応表は手元の決まったフォルダだけ。確かめるまで Claude に渡すフォルダに出ない ---

@pytest.fixture
def tool(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("pseudonymize_cli", REPO / "scripts" / "pseudonymize.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "PRIVATE", tmp_path / "private")
    monkeypatch.setattr(m, "OUT", tmp_path / "out")
    monkeypatch.setattr(m, "exclude_from_backup", lambda p: None)
    monkeypatch.setattr(m.ps, "detect", lambda text, model, **kw: [e for e in FOUND if e["text"] in text])
    src = tmp_path / "原文.txt"
    src.write_text(TEXT, encoding="utf-8")
    m.src = str(src)
    return m


def _make(tool):
    return tool.main(["make", "--code", CODE, "--source", tool.src])


def test_make_writes_only_in_the_private_folder(tool, tmp_path, capsys):
    assert _make(tool) == 0
    files = [p for p in (tmp_path / "private").rglob("*") if p.is_file()]
    assert files and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in files)
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o700 for p in [tmp_path / "private", *(tmp_path / "private").rglob("*")] if p.is_dir())
    assert not (tmp_path / "out").exists()
    assert "桐谷" not in capsys.readouterr().out


def test_confirm_needs_the_count_the_rare_check_and_the_fictional_flag(tool, tmp_path, capsys, monkeypatch):
    def deny(name):
        raise tool.egress.EgressDenied("無い")
    monkeypatch.setattr(tool.egress, "authorize", deny)
    _make(tool)
    tool.main(["role", "--code", CODE, "--label", "人A", "--role", "母"])
    tool.main(["role", "--code", CODE, "--label", "人B", "--role", "本人"])
    [draft] = (tmp_path / "private").rglob("draft.md")
    assert "長男の本人" in draft.read_text(encoding="utf-8")
    capsys.readouterr()
    base = ["confirm", "--code", CODE]
    assert tool.main(base) == 1
    n = capsys.readouterr().out.count("要確認：")
    assert n >= 1
    assert tool.main(base + ["--reviewed", str(n + 1), "--rare-checked", "--fictional"]) == 1
    assert tool.main(base + ["--reviewed", str(n), "--fictional"]) == 1
    assert tool.main(base + ["--reviewed", str(n), "--rare-checked"]) == 1
    assert not (tmp_path / "out").exists()
    assert tool.main(base + ["--reviewed", str(n), "--rare-checked", "--fictional"]) == 0
    [made] = (tmp_path / "out").iterdir()
    text = made.read_text(encoding="utf-8")
    assert "母（74）" in text and "遼平" not in text and "桐谷" not in text
    assert stat.S_IMODE(made.stat().st_mode) == 0o600


def test_confirm_stops_when_a_name_was_typed_back(tool, tmp_path, capsys):
    _make(tool)
    [draft] = (tmp_path / "private").rglob("draft.md")
    draft.write_text(draft.read_text(encoding="utf-8") + "澄江に電話。\n", encoding="utf-8")
    assert tool.main(["confirm", "--code", CODE, "--reviewed", "0", "--rare-checked", "--fictional"]) == 1
    assert "止める：" in capsys.readouterr().out and not (tmp_path / "out").exists()


def test_a_name_cut_short_is_shown_and_can_be_mended(tool, tmp_path, capsys, monkeypatch):
    """「はると」をモデルが「はる」と取ると、「本人との主治医」のように切れ端が残る"""
    src = tmp_path / "h.txt"
    src.write_text("はるとは春に生まれました。はるとの主治医は一人です。\n", encoding="utf-8")
    monkeypatch.setattr(tool.ps, "detect", lambda text, model, **kw: [{"text": "はる", "kind": "person"}] if "はる" in text else [])
    tool.main(["make", "--code", CODE, "--source", str(src)])
    tool.main(["role", "--code", CODE, "--label", "人A", "--role", "本人"])
    capsys.readouterr()
    tool.main(["confirm", "--code", CODE])
    assert "短いかなの名前" in capsys.readouterr().out
    assert tool.main(["add", "--code", CODE, "--name", "はると", "--label", "人A"]) == 0
    [draft] = (tmp_path / "private").rglob("draft.md")
    assert draft.read_text(encoding="utf-8") == "本人は春に生まれました。本人の主治医は一人です。\n"
    capsys.readouterr()
    tool.main(["confirm", "--code", CODE])
    assert "短いかなの名前" not in capsys.readouterr().out


def test_the_fingerprints_of_both_texts_are_kept_together(tool, tmp_path, capsys):
    import hashlib
    _make(tool)
    capsys.readouterr()
    tool.main(["confirm", "--code", CODE])
    n = capsys.readouterr().out.count("要確認：")
    assert tool.main(["confirm", "--code", CODE, "--reviewed", str(n), "--rare-checked", "--fictional"]) == 0
    [rec] = (tmp_path / "private").rglob("record.json")
    got = json.loads(rec.read_text(encoding="utf-8"))
    [made] = (tmp_path / "out").iterdir()
    assert got["originalHash"] == hashlib.sha256(TEXT.encode()).hexdigest()
    assert got["documentHash"] == hashlib.sha256(made.read_text(encoding="utf-8").encode()).hexdigest()


def _confirmed(tool, capsys):
    _make(tool)
    capsys.readouterr()
    tool.main(["confirm", "--code", CODE])
    n = capsys.readouterr().out.count("要確認：")
    assert tool.main(["confirm", "--code", CODE, "--reviewed", str(n), "--rare-checked", "--fictional"]) == 0


# --- 消す手順（2026-12-23 河原さん）。消す道具は scripts/pseudonym_files.py、試験は tests/test_pseudonym_files.py ---

def test_make_tells_the_staff_to_remove_their_own_source_file(tool, capsys):
    assert _make(tool) == 0
    out = capsys.readouterr().out
    assert "元の原文のファイル" in out and "自分で消す" in out
    assert Path(tool.src).exists()  # 道具は消さない


def test_both_folders_are_kept_out_of_time_machine(tool, tmp_path, capsys, monkeypatch):
    seen = []
    monkeypatch.setattr(tool, "exclude_from_backup", seen.append)
    _confirmed(tool, capsys)
    assert tmp_path / "out" in seen and tmp_path in seen  # 仮名の文の置き場所と、原文の置き場所（PRIVATE の親）


def test_what_the_tool_wrote_is_what_the_purge_tool_removes(tool, tmp_path, capsys):
    from datetime import datetime
    from scripts import pseudonym_files as pf
    _confirmed(tool, capsys)
    [rec] = (tmp_path / "private").rglob("record.json")
    digest = json.loads(rec.read_text(encoding="utf-8"))["documentHash"]
    out = pf.purge(tmp_path / "private", tmp_path / "out", lambda hashes: {digest: (1, 0)}, write=True, now=datetime.now())
    assert len(out["settled"]) == 1 and out["unknown"] == [] and out["errors"] == []
    assert [p.name for p in (tmp_path / "private" / CODE).iterdir()] == ["table.json"]
    assert list((tmp_path / "out").iterdir()) == []


def test_a_code_that_is_not_a_pseudonym_is_refused(tool):
    assert tool.main(["make", "--code", "桐谷遼平", "--source", tool.src]) == 1


def test_the_folders_are_outside_the_repository():
    spec = importlib.util.spec_from_file_location("pseudonymize_paths", REPO / "scripts" / "pseudonymize.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for p in (m.PRIVATE, m.OUT):
        assert REPO not in p.parents and Path(os.path.expanduser("~")) in p.parents
    assert m.PRIVATE not in m.OUT.parents and m.OUT not in m.PRIVATE.parents


def test_claude_side_code_does_not_touch_the_private_folder():
    for p in [*(REPO / "nest").glob("mcp_*.py"), *(REPO / "claude-skills").glob("*/SKILL.md")]:
        t = p.read_text(encoding="utf-8")
        assert "nest-private" not in t and "nest.pseudonym" not in t, p
