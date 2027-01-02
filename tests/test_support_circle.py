"""L-3「支援の輪の確認事項」を本人ごとに出す（2027-01-02 河原さん。計画 docs/proposals/2027-01-02-l3-support-circle-plan.md の 4）。

DB を使わない。コードの受け持ち：27 項目を元の文のまま全部並べる／答えの欄を空ける／仮名だけ／「未確認」と「確認済み（0 件）」を分ける／
失効した禁忌は「失効（日付）」／確認した日と立場を添える／DB につながない。
"""
import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "nest" / "data" / "support-circle-v1.0.md"
SAMPLE = REPO / "tests" / "data" / "support_circle_kakuu.json"
SKILL = REPO / "claude-skills" / "support-circle-check" / "SKILL.md"
TODAY = dt.date(2027, 1, 2)
CODE = "C-7K3M9Q"
EMPTY_BOX = "□ はい　□ いいえ"
UNKNOWN = "記録からは分からない"
VIEW = "記録者の見立て（案）"


@pytest.fixture()
def sc():
    from nest import support_circle
    return support_circle


def material(**over):
    m = {"displayCode": CODE, "ngActions": [], "reviews": [], "items": {}}
    m.update(over)
    return m


def sample():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def review(domain="NgAction", **over):
    row = {"domain": domain, "lastReviewedAt": None, "informantKinds": [], "withdrawn": 0, "lastWithdrawnAt": None, "ended": 0,
           "lastEndedOn": None, "endedUndated": 0, "confirmed": False}
    row.update(over)
    return row


def ng(action="背後から急に体に触れる", **over):
    row = {"id": "NGA-" + "1" * 26, "action": action, "riskLevel": "Panic", "reason": "驚く", "status": "Active", "validTo": None,
           "expired": False, "evidence": [], "openContradictions": 0, "conditions": []}
    row.update(over)
    return row


def text_of(html):
    """タグを外した文。文の中のタグ（太字など）は詰め、ほかのタグは空白にする。全角の空白はそのまま残す"""
    inline = re.sub(r"</?(?:strong|span|small)[^>]*>", "", html)
    return re.sub(r"[ \t\n]+", " ", re.sub(r"<[^>]+>", " ", inline))


# ---- 1. 元の文 ----

def test_the_copy_of_the_source_is_the_recorded_one_and_has_seven_chapters_and_twenty_seven_items(sc):
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == "fefa5168dfe794a01e66075b47c51da4c5da1ed674cda5d9a7b5aa1745265eb3"
    chapters = sc.chapters()
    assert [c["no"] for c in chapters] == [1, 2, 3, 4, 5, 6, 7]
    assert [len(c["items"]) for c in chapters] == [3, 4, 3, 4, 4, 4, 5]
    ids = [i["id"] for c in chapters for i in c["items"]]
    assert len(ids) == 27 == len(set(ids)) and ids[0] == "1-1" and ids[-1] == "7-5"
    assert chapters[0]["title"] == "輪の網羅 —— 決定が起きる場面に、受け手がいるか"
    source = SOURCE.read_text(encoding="utf-8")
    for c in chapters:
        for i in c["items"]:
            assert "- [ ] %s\n" % i["text"] in source, i["id"]
            if i["note"]:
                assert "  > %s\n" % i["note"] in source


# ---- 2〜4. 27 項目・答えの欄・材料の無い項目・見立て ----

def test_all_twenty_seven_items_are_there_in_the_words_of_the_source_even_with_no_material(sc):
    html = sc.render(material(), today=TODAY)
    text = text_of(html)
    for c in sc.chapters():
        assert c["title"] in text
        for i in c["items"]:
            assert i["text"].replace("**", "") in text, i["id"]
            if i["note"]:
                assert i["note"].replace("**", "") in text
    assert html.count('class="item"') == 27


def test_the_answer_is_left_empty_in_every_item_and_nothing_ticks_it(sc):
    for m in (material(), sample()):
        html = sc.render(m, today=TODAY)
        assert text_of(html).count(EMPTY_BOX) == 27
        for mark in ("☑", "✓", "✔", "■ はい", "checked"):
            assert mark not in html, mark


@pytest.mark.parametrize("extra", [{"answer": "はい"}, {"yes": True}, {"checked": True}])
def test_a_material_that_carries_an_answer_is_stopped(sc, extra):
    m = material(items={"1-1": dict({"known": [{"text": "母がいる。"}]}, **extra)})
    with pytest.raises(sc.Stop) as e:
        sc.render(m, today=TODAY)
    assert "1-1" in str(e.value) and "決めた形に無い項目" in str(e.value)


def test_an_item_without_material_says_the_records_do_not_tell(sc):
    html = sc.render(material(items={"1-1": {"known": [{"text": "キーパーソンは母。"}]}}), today=TODAY)
    text = text_of(html)
    assert text.count(UNKNOWN) == 26 and "キーパーソンは母。" in text


def test_the_view_appears_only_in_its_own_box(sc):
    m = material(items={"2-1": {"known": [{"text": "母が通院に付き添っている。"}], "view": "役割の書き出しは一度の聞き取りで埋まる見込み。"}})
    html = sc.render(m, today=TODAY)
    assert html.count("役割の書き出しは一度の聞き取りで埋まる見込み。") == 1
    box = re.search(r'<div class="view">(.*?)</div>', html[html.index('id="item-2-1"'):], re.S).group(1)
    assert VIEW in box and "役割の書き出し" in box and "母が通院に付き添っている" not in box
    assert text_of(html).count(VIEW) >= 27, "見立ての欄は、どの項目にもある（無ければ空欄）"
    assert "DB には入っていない" in text_of(html)


def test_an_item_number_that_does_not_exist_is_stopped(sc):
    with pytest.raises(sc.Stop) as e:
        sc.render(material(items={"8-1": {"known": []}}), today=TODAY)
    assert "8-1" in str(e.value)


# ---- 5. 仮名だけ。実名・電話・住所・生年月日を出さない ----

def test_the_client_is_shown_by_the_display_code_only(sc):
    html = sc.render(material(), today=TODAY)
    assert "本人：%s" % CODE in text_of(html)
    for bad in ("架空 太郎", "C-7k3m9q", "", None, "CLI-" + "1" * 26):
        with pytest.raises(sc.Stop) as e:
            sc.render(material(displayCode=bad), today=TODAY)
        assert "仮名" in str(e.value)


@pytest.mark.parametrize("key", ["familyName", "givenName", "familyNameKana", "givenNameKana", "phone", "address", "birthDate"])
def test_a_field_of_name_phone_address_or_birth_date_anywhere_in_the_material_is_stopped(sc, key):
    for m in (material(**{key: "x"}), material(ngActions=[ng(**{key: "x"})]),
              material(items={"1-1": {"known": [{"text": "母。", "evidence": {"recordId": "REC-" + "1" * 26, key: "x"}}]}})):
        with pytest.raises(sc.Stop) as e:
            sc.render(m, today=TODAY)
        assert key in str(e.value)


@pytest.mark.parametrize("bad, what", [("母の携帯は 090-1234-5678。", "電話番号"), ("連絡は haha@example.com へ。", "メール"),
                                       ("本人は 1998年4月3日生まれ。", "生年月日"), ("生年月日：平成10年4月3日", "生年月日")])
def test_a_sentence_with_a_phone_a_mail_or_a_birth_date_is_stopped_without_repeating_it(sc, bad, what):
    for m in (material(items={"1-1": {"known": [{"text": bad}]}}), material(items={"3-2": {"view": bad}}),
              material(ngActions=[ng(reason=bad)])):
        with pytest.raises(sc.Stop) as e:
            sc.render(m, today=TODAY)
        said = str(e.value)
        assert what in said and "090" not in said and "example.com" not in said and "4月3日" not in said


def test_a_day_of_hearing_and_ids_are_not_taken_for_a_phone_or_a_birth_date(sc):
    m = material(items={"5-4": {"known": [{"text": "いちばん新しい記録は 2026-12-18。失効は 2026年11月30日。",
                                            "evidence": {"recordId": "REC-01KAKUU0000000000000000005", "heardOn": "2026-12-18"}}]}})
    assert "2026-12-18" in sc.render(m, today=TODAY)


# ---- 6. 禁忌と、確認の状況 ----

def test_contraindications_are_split_into_active_pending_and_expired_with_the_day(sc):
    html = text_of(sc.render(sample(), today=TODAY))
    assert "背後から急に体に触れる" in html and "パニックを招く" in html
    assert "予定を当日の朝に変える （未確定）" in html or "予定を当日の朝に変える（未確定）" in html
    assert "失効（2026-11-30 まで）" in html and html.index("失効（2026-11-30 まで）") > html.index("背後から急に体に触れる")
    assert "有効 1 件・未確定 1 件・失効 1 件" in html


def test_an_end_day_of_today_is_still_valid_and_the_day_is_shown(sc):
    html = text_of(sc.render(material(ngActions=[ng(validTo="2027-01-02")]), today=TODAY))
    assert "2027-01-02 まで有効" in html and "失効（" not in html
    after = text_of(sc.render(material(ngActions=[ng(validTo="2027-01-02")]), today=TODAY + dt.timedelta(days=1)))
    assert "失効（2027-01-02 まで）" in after


def test_zero_contraindications_are_confirmed_only_with_a_review_and_the_day_and_the_standing_are_shown(sc):
    confirmed = material(reviews=[review(lastReviewedAt="2026-12-01T05:00:00+00:00", informantKinds=["Family"], confirmed=True)])
    text = text_of(sc.render(confirmed, today=TODAY))
    assert "禁忌：確認済み（0 件）" in text and "確かめた日 2026-12-01" in text and "家族・親族" in text
    for m in (material(), material(reviews=[review()])):
        text = text_of(sc.render(m, today=TODAY))
        assert "禁忌：未確認" in text and "確認済み（0 件）" not in text.split("確認の状況")[1].split("1. 輪の網羅")[0].replace("「確認済み（0 件）」", "")
    assert "なし" not in text_of(sc.render(material(), today=TODAY)).split("1. 輪の網羅")[0]


def test_a_review_late_at_night_in_utc_is_shown_on_the_japanese_day(sc):
    m = material(reviews=[review(lastReviewedAt="2026-12-01T16:30:00.123456789+00:00", informantKinds=["Self"], confirmed=True)])
    assert "確かめた日 2026-12-02" in text_of(sc.render(m, today=TODAY))


def test_the_withdrawn_and_the_ended_are_counted_beside_unconfirmed(sc):
    m = material(reviews=[review(withdrawn=2), review("KeyPerson", ended=1, lastReviewedAt="2026-11-01T00:00:00+00:00", informantKinds=["Family"])])
    text = text_of(sc.render(m, today=TODAY))
    assert "未確認（取り消した禁忌が 2 件）" in text and "未確認（終わった人が 1 人）" in text


def test_only_expired_ones_are_not_called_confirmed_zero(sc):
    m = material(ngActions=[ng(validTo="2026-11-30", expired=True)],
                 reviews=[review(lastReviewedAt="2026-11-01T00:00:00+00:00", informantKinds=["Family"], confirmed=True)])
    text = text_of(sc.render(m, today=TODAY))
    assert "有効 0 件・未確定 0 件・失効 1 件" in text and "禁忌：未確認（失効の後の確認が無い）" in text
    later = copy.deepcopy(m)
    later["reviews"][0]["lastReviewedAt"] = "2026-12-05T00:00:00+00:00"
    assert "禁忌：確認済み（有効 0 件）" in text_of(sc.render(later, today=TODAY))


def test_the_six_domains_are_all_in_the_table_even_when_the_rows_are_missing(sc):
    text = text_of(sc.render(material(), today=TODAY))
    for name in ("禁忌", "推奨ケア", "キーパーソン", "後見", "手帳・受給者証", "親の担ってきた役割"):
        assert "%s：未確認" % name in text, name


# ---- 7. 根拠の表示 ----

def test_the_evidence_is_shown_with_certainty_informant_day_and_where_it_came_from(sc):
    text = text_of(sc.render(sample(), today=TODAY))
    assert "REC-01KAKUU0000000000000000001／伝聞／家族・親族／聞いた日 2026-12-01" in text
    assert "REC-01KAKUU0000000000000000003／確認済み／機関／聞いた日 2026-12-15／記録者の観察" in text
    assert "REC-01KAKUU0000000000000000005／確認済み／機関／聞いた日 2026-12-18／他の機関の人から聞いた話" in text
    assert "根拠の記録の添えなし" in text, "根拠を添えていない文は、そう分かる"


# ---- 8. 特別な文字 ----

def test_special_characters_stay_as_characters(sc):
    html = sc.render(material(items={"1-1": {"known": [{"text": "<script>alert(1)</script> & 母"}], "view": "<b>太字</b>"}}), today=TODAY)
    assert "<script>" not in html and "&lt;script&gt;" in html and "&lt;b&gt;太字&lt;/b&gt;" in html


# ---- 9. DB につながない。端末の道具 ----

def test_the_code_does_not_reach_a_database(sc):
    import inspect
    for path in (REPO / "nest" / "support_circle.py", REPO / "scripts" / "support_circle.py"):
        body = path.read_text(encoding="utf-8")
        for word in ("neo4j", "connections", "driver", "bolt://", "mcp_gate", "gate.write"):
            assert word not in body, (path.name, word)
    assert "neo4j" not in inspect.getsource(sc)


def test_the_terminal_tool_writes_the_file_and_prints_counts_and_the_place_only(sc, tmp_path, capsys):
    from scripts import support_circle as tool
    out = tmp_path / "out.html"
    assert tool.main(["--input", str(SAMPLE), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "27 項目" in printed and str(out) in printed and "材料のある項目 8 件" in printed
    assert "背後" not in printed and "母" not in printed
    assert out.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")


def test_the_terminal_tool_stops_without_a_file_when_the_material_is_bad(sc, tmp_path, capsys):
    from scripts import support_circle as tool
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(material(items={"1-1": {"known": [{"text": "母の携帯は 090-1234-5678。"}]}}), ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out.html"
    assert tool.main(["--input", str(bad), "--out", str(out)]) == 1
    assert not out.exists() and "電話番号" in capsys.readouterr().out


def test_the_terminal_tool_does_not_overwrite_the_material(sc, tmp_path):
    from scripts import support_circle as tool
    same = tmp_path / "m.json"
    same.write_text(SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    assert tool.main(["--input", str(same), "--out", str(same)]) == 1
    assert json.loads(same.read_text(encoding="utf-8"))["displayCode"] == CODE


# ---- 10. スキル ----

def _queries(path):
    return re.findall(r"```cypher\n(.*?)```", path.read_text(encoding="utf-8"), re.S)


def test_the_skill_uses_the_same_queries_as_the_reading_skill_and_writes_nothing():
    mine = _queries(SKILL)
    theirs = _queries(REPO / "claude-skills" / "neo4j-support-db" / "SKILL.md")
    assert len(mine) == 2 and all(q in theirs for q in mine), "照会は、neo4j-support-db の照会 2・9 と同じ文"
    assert "MUST_AVOID" in mine[0] and "Review" in mine[1]
    for q in mine:
        assert not re.search(r"\b(CREATE|MERGE|SET|DELETE|REMOVE)\b", q)


def test_the_skill_says_who_does_what():
    s = SKILL.read_text(encoding="utf-8")
    assert s.startswith("---\nname: support-circle-check\n")
    for words in ("答えを付けない", "はい・いいえ", "記録からは分からない", "記録者の見立て（案）", "DB に入れない", "名前を書かない",
                  "続柄と人の ID", "`submit_proposal` を呼ばない", "html-to-pdf", "scripts/support_circle.py", "27 項目", "read_personal_cypher",
                  "そのまま", "未確認", "確認済み（0 件）", "失効"):
        assert words in s, words
    for n in range(1, 8):
        assert "%d-1" % n in s or "`%d-" % n in s or "%d 章" % n in s


# ---- 11. 架空の材料の見本 ----

def test_the_fictional_sample_renders(sc):
    m = sample()
    assert sc.check(m) == []
    html = sc.render(m, today=TODAY)
    text = text_of(html)
    assert "本人：C-7K3M9Q" in text and "作った日：2027-01-02" in text
    assert text.count(UNKNOWN) == 27 - len(m["items"])
    assert "@page" in html and "A4" in html


def test_the_fields_the_code_stops_are_the_ones_the_reading_wrapper_does_not_return(sc):
    from nest import mcp_guard
    assert tuple(sc.SENSITIVE) == tuple(mcp_guard.SENSITIVE)
