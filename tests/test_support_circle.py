"""L-3「支援の輪の確認事項」を本人ごとに出す（2027-01-02 河原さん。計画 docs/proposals/2027-01-02-l3-support-circle-plan.md の 4）。

DB を使わない。コードの受け持ち：28 項目（元の一覧 v1.1。2027-01-02 15:30 河原さん。台帳 G-189）を元の文のまま全部並べる／答えの欄を空ける／仮名だけ／「未確認」と「確認済み（0 件）」を分ける／
失効した禁忌は「失効（日付）」／確認した日と立場を添える／DB に書かない。
2027-01-02 14:04 河原さん（台帳 G-187）：照会口の道具 support_circle_pdf にした。禁忌・確認の状況・件数・根拠の記録の確度などは道具が DB から読み、
Claude が渡すのは、本人の仮名と、項目ごとの材料（文と recordId）だけ。ここでは、DB から読んだもの（world）を手で作って確かめる。
DB を使う試験は tests/test_support_circle_live.py。
"""
import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "nest" / "data" / "support-circle-v1.1.md"
SAMPLE = REPO / "tests" / "data" / "support_circle_kakuu.json"
SKILL = REPO / "claude-skills" / "support-circle-check" / "SKILL.md"
TODAY = dt.date(2027, 1, 2)
CODE = "C-7K3M9Q"
EMPTY_BOX = "□ はい　□ 一部　□ いいえ　□ 当てはまらない"
UNKNOWN = "記録からは分からない"
VIEW = "記録者の見立て（案）"


@pytest.fixture()
def sc():
    from nest import support_circle
    return support_circle


R1, R2, R3 = ("REC-01KAKUU" + "0" * 18 + str(n) for n in (1, 2, 3))
P1, P2 = ("PER-01KAKUU" + "0" * 18 + str(n) for n in (1, 2))


def record(**over):
    row = {"status": "Active", "mine": True, "certainty": "Hearsay", "informantKind": "Family", "heardOn": "2026-12-01",
           "kind": "Interview", "provided": False, "told": False}
    row.update(over)
    return row


def world(**over):
    """道具が DB から読んだもの。"""
    w = {"found": True, "ngActions": [], "reviews": [], "counts": {}, "records": {}, "people": {}, "values": []}
    w.update(over)
    return w


def sample():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def page(sc, items=None, code=CODE, today=TODAY, **over):
    return sc.render(code, world(**over), items or {}, today=today)


def sample_page(sc, today=TODAY):
    s = sample()
    return sc.render(s["displayCode"], s["world"], s["items"], today=today)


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


def body_of(html):
    """番号と ID の一覧より前（読む所）"""
    return html[:html.index('id="refs"')]


# ---- 1. 元の文 ----

def test_the_copy_of_the_source_is_the_recorded_one_and_has_seven_chapters_and_twenty_seven_items(sc):
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == "4fabe6a6df049c3a23ddcdd895bdb41fb5bf88789c7e08793d92187540095c6b"
    chapters = sc.chapters()
    assert [c["no"] for c in chapters] == [1, 2, 3, 4, 5, 6, 7]
    assert [len(c["items"]) for c in chapters] == [3, 5, 3, 4, 4, 4, 5]
    ids = [i["id"] for c in chapters for i in c["items"]]
    assert len(ids) == 28 == len(set(ids)) and ids[0] == "1-1" and ids[-1] == "7-5"
    assert chapters[0]["title"] == "本人の意思を聞く人が、場面ごとにいるか" and [i["id"] for i in chapters[1]["items"]] == ["2-1", "2-2", "2-3", "2-4", "2-5"]
    assert "**職員**" in chapters[1]["items"][2]["text"] and "**事業所**" in chapters[1]["items"][3]["text"] and sc.VERSION == "v1.1"
    assert not (REPO / "nest" / "data" / "support-circle-v1.0.md").exists()
    source = SOURCE.read_text(encoding="utf-8")
    for c in chapters:
        for i in c["items"]:
            assert "- [ ] %s\n" % i["text"] in source, i["id"]
            if i["note"]:
                assert "  > %s\n" % i["note"] in source


# ---- 2〜4. 28 項目・答えの欄・材料の無い項目・見立て・メモ ----

def test_all_twenty_seven_items_are_there_in_the_words_of_the_source_even_with_no_material(sc):
    html = page(sc)
    text = text_of(html)
    for c in sc.chapters():
        assert c["title"] in text
        for i in c["items"]:
            assert i["text"].replace("**", "") in text, i["id"]
            if i["note"]:
                assert i["note"].replace("**", "") in text
    assert html.count('class="item"') == 28


def test_the_answer_is_left_empty_in_every_item_and_nothing_ticks_it(sc):
    for html in (page(sc), sample_page(sc)):
        assert text_of(html).count(EMPTY_BOX) == 28
        for mark in ("☑", "✓", "✔", "■ はい", "checked"):
            assert mark not in html, mark


@pytest.mark.parametrize("extra", [{"answer": "はい"}, {"yes": True}, {"checked": True}])
def test_a_material_that_carries_an_answer_is_stopped(sc, extra):
    with pytest.raises(sc.Stop) as e:
        page(sc, {"1-1": dict({"known": [{"text": "母がいる。"}]}, **extra)})
    assert "1-1" in str(e.value) and "決めた形に無い項目" in str(e.value)


@pytest.mark.parametrize("extra", [{"evidence": {"recordId": R1, "certainty": "Confirmed"}}, {"certainty": "Confirmed"},
                                   {"heardOn": "2026-12-01"}, {"informantKind": "Self"}])
def test_one_piece_of_material_is_a_sentence_and_a_record_id_only(sc, extra):
    """確度・情報源・聞いた日・出どころは、道具が記録から読む。Claude に書かせない（2027-01-02 河原さんの決定 1）"""
    with pytest.raises(sc.Stop) as e:
        page(sc, {"1-1": {"known": [dict({"text": "母がいる。", "recordId": R1}, **extra)]}}, records={R1: record()})
    assert "1-1" in str(e.value) and "決めた形に無い項目" in str(e.value)


def test_an_item_without_material_says_so_in_one_line_and_has_no_empty_view_box(sc):
    html = page(sc, {"1-1": {"known": [{"text": "キーパーソンは母。"}]}})
    text = text_of(html)
    assert text.count(UNKNOWN) == 27 and "キーパーソンは母。" in text
    assert html.count('class="view"') == 0, "見立ての無い項目に、空の欄を出さない"
    assert html.count('class="known none"') == 27


def test_every_item_has_a_line_for_the_staff_to_write_a_memo(sc):
    for html in (page(sc), sample_page(sc)):
        assert html.count('class="memo"') == 28
        assert text_of(html).count("メモ：") == 28


def test_the_view_appears_only_in_its_own_box(sc):
    items = {"2-1": {"known": [{"text": "母が通院に付き添っている。"}], "view": "役割の書き出しは一度の聞き取りで埋まる見込み。"}}
    html = page(sc, items)
    assert html.count("役割の書き出しは一度の聞き取りで埋まる見込み。") == 1
    box = re.search(r'<div class="view">(.*?)</div>', html[html.index('id="item-2-1"'):], re.S).group(1)
    assert VIEW in box and "役割の書き出し" in box and "母が通院に付き添っている" not in box
    assert html.count('class="view"') == 1
    assert "DB には入っていない" in text_of(html)


def test_an_item_number_that_does_not_exist_is_stopped(sc):
    with pytest.raises(sc.Stop) as e:
        page(sc, {"8-1": {"known": []}})
    assert "8-1" in str(e.value)


# ---- 5. 仮名だけ。実名・電話・住所・生年月日を出さない ----

def test_the_client_is_shown_by_the_display_code_only(sc):
    assert "本人：%s" % CODE in text_of(page(sc))
    for bad in ("架空 太郎", "C-7k3m9q", "", None, "CLI-" + "1" * 26):
        with pytest.raises(sc.Stop) as e:
            page(sc, code=bad)
        assert "仮名" in str(e.value)


def test_a_client_that_is_not_found_is_stopped(sc):
    with pytest.raises(sc.Stop) as e:
        page(sc, found=False)
    assert "見つからない" in str(e.value)


@pytest.mark.parametrize("key", ["familyName", "givenName", "familyNameKana", "givenNameKana", "phone", "address", "birthDate"])
def test_a_field_of_name_phone_address_or_birth_date_anywhere_in_the_material_is_stopped(sc, key):
    for items in ({"1-1": {key: "x"}}, {"1-1": {"known": [{"text": "母。", key: "x"}]}}):
        with pytest.raises(sc.Stop) as e:
            page(sc, items)
        assert key in str(e.value)


@pytest.mark.parametrize("bad, what", [("母の携帯は 090-1234-5678。", "電話番号"), ("連絡は haha@example.com へ。", "メール"),
                                       ("本人は 1998年4月3日生まれ。", "生年月日"), ("生年月日：平成10年4月3日", "生年月日")])
def test_a_sentence_with_a_phone_a_mail_or_a_birth_date_is_stopped_without_repeating_it(sc, bad, what):
    for items, over in (({"1-1": {"known": [{"text": bad}]}}, {}), ({"3-2": {"view": bad}}, {}), ({}, {"ngActions": [ng(reason=bad)]})):
        with pytest.raises(sc.Stop) as e:
            page(sc, items, **over)
        said = str(e.value)
        assert what in said and "090" not in said and "example.com" not in said and "4月3日" not in said


def test_a_day_of_hearing_and_ids_are_not_taken_for_a_phone_or_a_birth_date(sc):
    items = {"5-4": {"known": [{"text": "いちばん新しい記録は 2026-12-18。失効は 2026年11月30日。", "recordId": R1}]}}
    assert "2026-12-18" in page(sc, items, records={R1: record()})


@pytest.mark.parametrize("where", ["known", "view"])
def test_a_sentence_with_a_registered_name_is_stopped_without_repeating_it(sc, where):
    """登録済みの実名などと同じ文字（read_quote と同じ照会 mcp_guard.SENSITIVE_VALUES で読んだ値）。2027-01-02 河原さんの決定 3"""
    bad = "母の架空山花子さんが付き添う。"
    items = {"2-1": {"known": [{"text": bad}]} if where == "known" else {"view": bad}}
    with pytest.raises(sc.Stop) as e:
        page(sc, items, values=["架空山花子", "かくうやま", ""])
    said = str(e.value)
    assert "2-1" in said and "登録済み" in said and "架空山" not in said
    assert "母が付き添う。" in page(sc, {"2-1": {"known": [{"text": "母が付き添う。"}]}}, values=["架空山花子", ""])


# ---- 5b. 材料にしてよいのは、この本人の、承認済みの記録だけ（2027-01-02 河原さんの決定 2） ----

@pytest.mark.parametrize("row", [None, record(status="Pending"), record(status="Inactive"), record(mine=False)])
def test_a_record_that_is_not_an_active_record_of_this_client_is_stopped_in_the_same_words(sc, row):
    items = {"3-1": {"known": [{"text": "本人が話した。", "recordId": R2}]}}
    with pytest.raises(sc.Stop) as e:
        page(sc, items, records={} if row is None else {R2: row})
    said = str(e.value)
    assert "3-1" in said and "この本人の、承認済みの記録として見つからない" in said
    for word in ("Pending", "Inactive", "ほかの本人の記録である"):
        assert word not in said, "どの理由で止まったかを言い分けない（ほかの本人の記録があることを知らせない）"


def test_an_active_record_of_this_client_passes_and_a_sentence_without_a_record_is_marked(sc):
    items = {"3-1": {"known": [{"text": "本人が話した。", "recordId": R2}, {"text": "記録の無い話。"}]}}
    text = text_of(page(sc, items, records={R2: record()}))
    assert "本人が話した。 〔記録1〕" in text.replace("。〔", "。 〔") and "根拠の記録なし" in text
    assert "根拠の記録の添えなし" not in text


# ---- 6. 禁忌と、確認の状況 ----

def test_contraindications_are_split_into_active_pending_and_expired_with_the_day(sc):
    html = text_of(sample_page(sc))
    assert "背後から急に体に触れる" in html and "パニックを招く" in html
    assert "予定を当日の朝に変える （未確定）" in html or "予定を当日の朝に変える（未確定）" in html
    assert "失効（2026-11-30 まで）" in html and html.index("失効（2026-11-30 まで）") > html.index("背後から急に体に触れる")
    assert "有効 1 件・未確定 1 件・失効 1 件" in html


def test_an_end_day_of_today_is_still_valid_and_the_day_is_shown(sc):
    html = text_of(page(sc, ngActions=[ng(validTo="2027-01-02")]))
    assert "2027-01-02 まで有効" in html and "失効（" not in html
    after = text_of(page(sc, ngActions=[ng(validTo="2027-01-02")], today=TODAY + dt.timedelta(days=1)))
    assert "失効（2027-01-02 まで）" in after


def test_zero_contraindications_are_confirmed_only_with_a_review_and_the_day_and_the_standing_are_shown(sc):
    text = text_of(page(sc, reviews=[review(lastReviewedAt="2026-12-01T05:00:00+00:00", informantKinds=["Family"], confirmed=True)]))
    assert "禁忌：確認済み（0 件）（確かめた日 2026-12-01／聞いた相手の立場：家族・親族）" in text
    for over in ({}, {"reviews": [review()]}):
        text = text_of(page(sc, **over))
        assert "禁忌：未確認" in text and "確認済み（0 件）" not in text
    assert "なし" not in text_of(page(sc)).split("1. 本人の意思を聞く人")[0].replace("根拠の記録なし", "")


def test_the_status_is_said_with_the_number_and_not_with_a_condition(sc):
    """2027-01-02 河原さんの直し 4：件数で言い切る。「0 件のときは…と言える」の文はやめる"""
    seen = "（確かめた日 2026-12-01／聞いた相手の立場：家族・親族）"
    ok = dict(lastReviewedAt="2026-12-01T05:00:00+00:00", informantKinds=["Family"], confirmed=True)
    text = text_of(page(sc, counts={"KeyPerson": 2, "Guardianship": 0, "Certificate": 1, "CareRole": 3},
                        reviews=[review("KeyPerson", **ok), review("Guardianship", **ok), review("CareRole", **ok)]))
    assert "キーパーソン：今 2 人" + seen in text
    assert "後見：確認済み（0 件）" + seen in text
    assert "推奨ケア：未確認" in text
    assert "手帳・受給者証：今 1 件（ほかに無いかは未確認）" in text
    assert "親の担ってきた役割：今 3 件" + seen in text
    assert "と言える" not in text and "確認あり" not in text


def test_the_number_of_contraindications_is_said_in_the_status_too(sc):
    ok = review(lastReviewedAt="2026-12-01T05:00:00+00:00", informantKinds=["Family"], confirmed=True)
    text = text_of(page(sc, ngActions=[ng(), ng("予定を当日の朝に変える", status="Pending")], reviews=[ok]))
    assert "禁忌：今 1 件・未確定 1 件（確かめた日 2026-12-01／聞いた相手の立場：家族・親族）" in text
    assert "禁忌：今 1 件（ほかに無いかは未確認）" in text_of(page(sc, ngActions=[ng()]))


def test_a_review_late_at_night_in_utc_is_shown_on_the_japanese_day(sc):
    r = review(lastReviewedAt="2026-12-01T16:30:00.123456789+00:00", informantKinds=["Self"], confirmed=True)
    assert "確かめた日 2026-12-02" in text_of(page(sc, reviews=[r]))


def test_the_withdrawn_and_the_ended_are_counted_beside_unconfirmed(sc):
    reviews = [review(withdrawn=2), review("KeyPerson", ended=1, lastReviewedAt="2026-11-01T00:00:00+00:00", informantKinds=["Family"])]
    text = text_of(page(sc, reviews=reviews))
    assert "未確認（取り消した禁忌が 2 件）" in text and "未確認（終わった人が 1 人）" in text


def test_only_expired_ones_are_not_called_confirmed_zero(sc):
    r = review(lastReviewedAt="2026-11-01T00:00:00+00:00", informantKinds=["Family"], confirmed=True)
    text = text_of(page(sc, ngActions=[ng(validTo="2026-11-30", expired=True)], reviews=[r]))
    assert "有効 0 件・未確定 0 件・失効 1 件" in text and "禁忌：未確認（失効の後の確認が無い）" in text
    later = dict(r, lastReviewedAt="2026-12-05T00:00:00+00:00")
    assert "禁忌：確認済み（有効 0 件）" in text_of(page(sc, ngActions=[ng(validTo="2026-11-30", expired=True)], reviews=[later]))


def test_the_six_domains_are_all_in_the_table_even_when_the_rows_are_missing(sc):
    text = text_of(page(sc))
    for name in ("禁忌", "推奨ケア", "キーパーソン", "後見", "手帳・受給者証", "親の担ってきた役割"):
        assert "%s：未確認" % name in text, name


# ---- 7. 本文は番号、ID と確度などは最後の一覧（2027-01-02 河原さんの直し 3） ----

def test_long_ids_are_numbers_in_the_body_and_listed_at_the_end(sc):
    items = {"1-1": {"known": [{"text": "キーパーソンは母（%s。順位 1）と姉（%s）。" % (P1, P2), "recordId": R1}]},
             "2-2": {"known": [{"text": "姉（%s）が話した。" % P2, "recordId": R2}], "view": "母（%s）に集まっている。" % P1}}
    html = page(sc, items, records={R1: record(), R2: record(certainty="Confirmed", informantKind="Agency", heardOn="2026-12-15",
                                                           kind="Observation")})
    body, refs = text_of(body_of(html)), text_of(html[html.index('id="refs"'):])
    assert "キーパーソンは母〔人1〕（順位 1）と姉〔人2〕。" in body and "姉〔人2〕が話した。" in body and "母〔人1〕に集まっている。" in body
    assert not re.search(r"(PER|REC|NGA|ORG)-[0-9A-Z]{26}", body), "本文に長い ID を出さない"
    assert "〔人1〕 この本人との続柄の記録なし/%s" % P1 in refs and "〔人2〕 この本人との続柄の記録なし/%s" % P2 in refs
    assert "〔記録1〕 %s／伝聞／家族・親族／聞いた日 2026-12-01" % R1 in refs
    assert "〔記録2〕 %s／確認済み／機関／聞いた日 2026-12-15／記録者の観察" % R2 in refs


def test_the_relation_in_the_database_is_shown_beside_each_person_so_that_a_reader_can_compare(sc):
    """2027-01-02 14:33 河原さんの直し 2：Claude が「母」と「妹」を取り違えて書いても、紙から照らせる。止めない"""
    items = {"1-1": {"known": [{"text": "キーパーソンは母（%s）と姉（%s）。" % (P1, P2)}]}}
    people = {P1: [{"kind": "Sibling", "rank": None}, {"kind": "KeyPerson", "rank": 2}], P2: [{"kind": "Parent", "rank": None}]}
    html = page(sc, items, people=people)
    refs = text_of(html[html.index('id="refs"'):])
    assert "〔人1〕 きょうだい・キーパーソン（順位 2）/%s" % P1 in refs and "〔人2〕 親/%s" % P2 in refs
    assert "母〔人1〕と姉〔人2〕" in text_of(body_of(html)), "本文は、渡された文のまま"


def test_the_ids_of_people_in_the_sentences_are_collected_for_the_reading(sc):
    items = {"1-1": {"known": [{"text": "母（%s）と姉（%s）。" % (P1, P2)}], "view": "母（%s）に集まる。" % P1}, "2-1": {"view": "%s" % R1}}
    assert sc.person_ids(items) == [P1, P2]


@pytest.mark.parametrize("value, text, stops", [
    ("きく", "声を大きくすると驚く。", False), ("桜", "桜の花見の外出を楽しみにしている。", False), ("ハナ", "ハナミズキの道を歩く。", False),
    ("きく", "きくさんが付き添う。", True), ("桜", "桜ちゃんと出かける。", True), ("桜", "桜様に連絡した。", True), ("ハナ", "ハナ氏が話した。", True),
    ("桜", "桜くんと桜君。", True), ("きく", "きくさまが来た。", True),
    ("桜子", "桜子の花見。", True), ("さくら", "さくらの花見。", True), ("山田", "山田の畑。", True), ("架空町一丁目", "架空町一丁目の家に住む。", True),
])
def test_a_short_registered_value_stops_only_before_an_honorific(sc, value, text, stops):
    """2027-01-02 14:33 河原さんの直し 1：一文字の値と、かなだけで二文字以下の値は、すぐ後ろに敬称が続くときだけ止める"""
    items = {"5-1": {"known": [{"text": "前の文。"}, {"text": text}]}}
    if stops:
        with pytest.raises(sc.Stop) as e:
            page(sc, items, values=[value])
        assert "登録済み" in str(e.value) and value not in str(e.value)
    else:
        assert "前の文。" in page(sc, items, values=[value])


def test_the_honorifics_are_the_seven_decided_ones(sc):
    assert tuple(sc.HONORIFICS) == ("さん", "様", "さま", "氏", "君", "くん", "ちゃん")


def test_the_reason_tells_which_sentence_without_the_registered_letters(sc):
    items = {"5-1": {"known": [{"text": "前の文。"}, {"text": "架空山さんが来た。"}]}, "2-1": {"view": "架空山さんに集まる。"}}
    with pytest.raises(sc.Stop) as e:
        page(sc, items, values=["架空山"])
    said = str(e.value)
    assert "項目 5-1 の 2 件目の文" in said and "項目 2-1 の見立て" in said and "項目 5-1 の 1 件目" not in said and "架空山" not in said


def test_the_records_behind_the_contraindications_are_numbered_and_listed_too(sc):
    html = sample_page(sc)
    body, refs = text_of(body_of(html)), text_of(html[html.index('id="refs"'):])
    assert "根拠：〔記録1〕" in body
    assert "〔記録1〕 REC-01KAKUU0000000000000000001／伝聞／家族・親族／聞いた日 2026-12-01" in refs
    assert "／確認済み／機関／聞いた日 2026-12-15／記録者の観察" in refs
    assert "／確認済み／機関／聞いた日 2026-12-18／他の機関の人から聞いた話" in refs
    assert not re.search(r"(PER|REC|NGA|ORG)-[0-9A-Z]{26}", body)


# ---- 8. 特別な文字・紙の形 ----

def test_special_characters_stay_as_characters(sc):
    html = page(sc, {"1-1": {"known": [{"text": "<script>alert(1)</script> & 母"}], "view": "<b>太字</b>"}})
    assert "<script>" not in html and "&lt;script&gt;" in html and "&lt;b&gt;太字&lt;/b&gt;" in html


def test_the_answer_has_four_empty_boxes_on_its_own_line_below_the_question(sc):
    """2027-01-02 15:30 河原さんの直し 2：四つの欄。空けたまま。問いが長くても、読みにくく折り返さない（問いの下の行に置く）"""
    html = page(sc)
    first = html[html.index('id="item-1-1"'):html.index('id="item-1-2"')]
    assert re.search(r'<div class="q">.*?</div>\s*<div class="answer">□ はい　□ 一部　□ いいえ　□ 当てはまらない</div>', first, re.S)
    assert re.search(r"\.answer\s*{[^}]*white-space:\s*nowrap", html)
    assert "「一部」のときは、何が足りないかをメモに書きます" in text_of(html)


def test_the_list_of_numbers_and_ids_is_not_cut_across_pages(sc):
    assert re.search(r"\.refs\s*{[^}]*break-inside:\s*avoid", sample_page(sc))


def test_the_tool_describes_the_new_list(sc):
    from nest import mcp_personal
    doc = mcp_personal.support_circle_pdf.__doc__
    assert "7 章 28 項目" in doc and "27 項目" not in doc
    body = (REPO / "nest" / "support_circle.py").read_text(encoding="utf-8")
    assert "27 項目" not in body and "27 の項目" not in body and "v1.0" not in body
    assert "28 項目に無い番号" in "".join(sc.check(CODE, {"9-9": {}}))


def test_the_line_for_the_writer_and_the_day_does_not_wrap(sc):
    html = page(sc)
    line = re.search(r'<div class="sign">(.*?)</div>', html, re.S).group(1)
    assert "答えを書いた人" in line and "書いた日" in line and "本人：" not in line
    assert re.search(r"\.sign\s*{[^}]*white-space:\s*nowrap", html)
    assert "@page" in html and "A4" in html


# ---- 9. DB から読む所（偽の DB） ----

class Tx:
    """偽の DB。照会ごとに、決めた行を返す。流した照会を覚える"""

    def __init__(self, found=1, ngs=(), reviews=(), counts=None, records=(), values=(), people=()):
        self.ran = []
        self.rows = {"client": [{"n": found}], "ng": list(ngs), "reviews": list(reviews),
                     "counts": [counts or {"CarePreference": 0, "KeyPerson": 0, "Guardianship": 0, "Certificate": 0, "CareRole": 0}],
                     "records": list(records), "people": list(people), "values": [{"vs": list(values)}]}

    def run(self, query, params=None, **kw):
        from nest import mcp_guard, support_circle as sc
        names = {sc.CLIENT: "client", sc.NG: "ng", sc.REVIEWS: "reviews", sc.COUNTS: "counts", sc.RECORDS: "records", sc.PEOPLE: "people",
                 mcp_guard.SENSITIVE_VALUES: "values"}
        self.ran.append((names[query], dict(params or {}, **kw)))
        return iter(self.rows[names[query]])


def test_the_world_is_read_with_the_code_and_the_record_ids_only(sc):
    tx = Tx(ngs=[ng()], reviews=[review()], records=[dict(record(), recordId=R1)], values=["架空山"],
            people=[{"personId": P1, "kind": "Parent", "rank": None}, {"personId": P1, "kind": "KeyPerson", "rank": 1}])
    w = sc.read_world(tx, CODE, [R1], [P1])
    assert [name for name, _ in tx.ran] == ["client", "ng", "reviews", "counts", "records", "people", "values"]
    assert all(p.get("code", CODE) == CODE for _, p in tx.ran) and tx.ran[4][1]["ids"] == [R1] and tx.ran[5][1]["people"] == [P1]
    assert w["people"] == {P1: [{"kind": "Parent", "rank": None}, {"kind": "KeyPerson", "rank": 1}]}
    assert w["found"] and w["ngActions"][0]["action"] == "背後から急に体に触れる" and w["reviews"][0]["domain"] == "NgAction"
    assert w["counts"]["KeyPerson"] == 0 and w["records"][R1]["status"] == "Active" and w["values"] == ["架空山"]


def test_nothing_else_is_read_when_the_client_is_not_found(sc):
    tx = Tx(found=0)
    assert sc.read_world(tx, CODE, [R1])["found"] is False
    assert [name for name, _ in tx.ran] == ["client"]


def _skill_queries(name):
    return re.findall(r"```cypher\n(.*?)```", (REPO / "claude-skills" / name / "SKILL.md").read_text(encoding="utf-8"), re.S)


def test_the_queries_are_the_ones_of_the_reading_skill_and_only_read(sc):
    theirs = [q.strip() for q in _skill_queries("neo4j-support-db")]
    assert sc.NG.strip() in theirs and sc.REVIEWS.strip() in theirs, "禁忌と確認の状況は、neo4j-support-db の照会 2・9 と同じ文"
    assert "MUST_AVOID" in sc.NG and "n.validTo" in sc.NG and "Review" in sc.REVIEWS and "AS confirmed" in sc.REVIEWS
    assert "MUST_AVOID" not in (REPO / "nest" / "support_circle.py").read_text(encoding="utf-8"), "写しを持たず、スキルのファイルから読む"
    for q in (sc.CLIENT, sc.NG, sc.REVIEWS, sc.COUNTS, sc.RECORDS, sc.PEOPLE):
        assert not re.search(r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|FOREACH|CALL)\b", q)
        assert "$code" in q
    for key in ("familyName", "givenName", "phone", "address", "birthDate", ".text", ".quote"):
        assert all(key not in q for q in (sc.CLIENT, sc.NG, sc.REVIEWS, sc.COUNTS, sc.RECORDS, sc.PEOPLE)), key
    assert "r.since IS NULL OR r.since <= today" in sc.PEOPLE and "r.until IS NULL OR r.until >= today" in sc.PEOPLE and "status: 'Active'" in sc.PEOPLE


def test_the_counts_are_of_today_like_the_withdraw_window(sc):
    from nest.gate import approve
    for part in ("r.since IS NULL OR r.since <= today", "r.until IS NULL OR r.until >= today", "i.howEnded IN ['Ongoing', 'Unknown']",
                 "i.endDate IS NULL OR i.endDate >= today", "p.validTo IS NULL OR p.validTo >= today"):
        assert part in sc.COUNTS and part in approve.W_COUNTS, part


def test_the_code_writes_nothing_to_the_database(sc):
    body = (REPO / "nest" / "support_circle.py").read_text(encoding="utf-8")
    for word in ("execute_write", "gate.write", "mcp_gate", "submit", "record_review"):
        assert word not in body, word
    assert not (REPO / "scripts" / "support_circle.py").exists(), "端末の道具は外した（照会口の道具が同じ部品を呼ぶ）"


# ---- 10. 照会口の道具（MCPServer を通して呼ぶ） ----

class Db(Tx):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def session(self, **kw):
        return self

    def execute_read(self, work):
        return work(self)

    def execute_write(self, work):
        raise AssertionError("書かない")


def tool(monkeypatch, tmp_path, args, db=None, pdf=True):
    """返すのは（偽の DB, 止まったか, 届いた文, 出力のフォルダ）"""
    import asyncio

    from mcp import Client

    from nest import connections, mcp_guard, mcp_personal, support_circle as sc
    db = db or Db()
    out = tmp_path / "out"
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: db)
    monkeypatch.setattr(mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setattr(sc, "OUT_DIR", out)

    def fake_pdf(html_path, pdf_path):
        if not pdf:
            raise sc.Stop(["Google Chrome が見つからない"])
        Path(pdf_path).write_bytes(b"%PDF-1.4 " + Path(html_path).read_bytes())
    monkeypatch.setattr(sc, "to_pdf", fake_pdf)

    async def go():
        async with Client(mcp_personal.server) as client:
            result = await client.call_tool("support_circle_pdf", args)
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    is_error, said = asyncio.run(go())
    return db, is_error, said, out


ITEMS = {"1-1": {"known": [{"text": "キーパーソンは母（%s）。" % P1, "recordId": R1}], "view": "母に集まっている。"},
         "3-1": {"known": [{"text": "本人が話した。"}]}}


def test_the_tool_makes_the_pdf_and_tells_the_place_and_the_numbers_only(monkeypatch, tmp_path):
    db = Db(ngs=[ng()], records=[dict(record(), recordId=R1)], people=[{"personId": P1, "kind": "Parent", "rank": 1}], counts={"CarePreference": 0, "KeyPerson": 1, "Guardianship": 0,
                                                                       "Certificate": 0, "CareRole": 0})
    db, is_error, said, out = tool(monkeypatch, tmp_path, {"display_code": CODE, "items": ITEMS}, db)
    assert not is_error, said
    reply = json.loads(said)
    files = sorted(p.name for p in out.iterdir())
    assert len(files) == 1 and files[0].endswith(".pdf") and CODE in files[0], "HTML は残さない"
    assert reply["made"] is True and reply["path"] == str(out / files[0])
    assert (reply["items"], reply["withKnown"], reply["withView"], reply["unknown"], reply["records"]) == (28, 2, 1, 26, 1)
    for word in ("母", "背後", "本人が話した", P1, R1):
        assert word not in said, "返事に中身を入れない（所在と件数だけ）"
    page_ = (out / files[0]).read_bytes().decode("utf-8")
    assert "キーパーソン：今 1 人（ほかに無いかは未確認）" in text_of(page_) and "母〔人1〕" in page_ and "〔記録1〕 " + R1 in text_of(page_)
    assert "〔人1〕 親/" + P1 in text_of(page_)
    assert [name for name, _ in db.ran] == ["client", "ng", "reviews", "counts", "records", "people", "values"]
    assert db.ran[5][1]["people"] == [P1]


@pytest.mark.parametrize("args, db, word", [
    ({"display_code": CODE, "items": ITEMS}, dict(records=[dict(record(status="Pending"), recordId=R1)]), "承認済みの記録として見つからない"),
    ({"display_code": CODE, "items": ITEMS}, dict(records=[dict(record(mine=False), recordId=R1)]), "承認済みの記録として見つからない"),
    ({"display_code": CODE, "items": ITEMS}, dict(records=[]), "承認済みの記録として見つからない"),
    ({"display_code": CODE, "items": ITEMS}, dict(records=[dict(record(), recordId=R1)], values=["本人が話"]), "登録済み"),
    ({"display_code": CODE, "items": ITEMS}, dict(found=0), "見つからない"),
])
def test_the_tool_stops_with_the_reason_and_makes_no_file(monkeypatch, tmp_path, args, db, word):
    _, is_error, said, out = tool(monkeypatch, tmp_path, args, Db(**db))
    assert is_error and word in said and "何も作っていない" in said
    assert not out.exists() or not list(out.iterdir())
    assert "本人が話" not in said and "母" not in said


@pytest.mark.parametrize("items", [{"1-1": {"known": [{"text": "母。"}], "answer": "はい"}}, {"9-9": {}},
                                   {"1-1": {"known": [{"text": "母。", "certainty": "Confirmed"}]}}])
def test_a_material_in_a_wrong_shape_is_stopped_before_the_database_is_read(monkeypatch, tmp_path, items):
    db, is_error, said, out = tool(monkeypatch, tmp_path, {"display_code": CODE, "items": items})
    assert is_error and "何も作っていない" in said and db.ran == []


def test_the_tool_works_with_no_material_at_all(monkeypatch, tmp_path):
    _, is_error, said, out = tool(monkeypatch, tmp_path, {"display_code": CODE})
    assert not is_error, said
    assert json.loads(said)["unknown"] == 28


def test_when_the_pdf_cannot_be_made_the_html_stays_and_the_reply_says_so(monkeypatch, tmp_path):
    _, is_error, said, out = tool(monkeypatch, tmp_path, {"display_code": CODE, "items": {}}, pdf=False)
    assert not is_error, said
    reply = json.loads(said)
    files = sorted(p.name for p in out.iterdir())
    assert reply["made"] is False and len(files) == 1 and files[0].endswith(".html") and reply["path"] == str(out / files[0])
    assert "html-to-pdf" in reply["note"]


def test_the_tool_checks_before_reading_and_takes_no_name():
    import inspect

    from nest import mcp_personal
    body = inspect.getsource(mcp_personal.support_circle_pdf)
    assert "require_personal_allowed" in body and "execute_read" in body and "execute_write" not in body
    assert set(inspect.signature(mcp_personal.support_circle_pdf).parameters) == {"display_code", "items"}


def test_the_pdf_is_printed_by_a_headless_chrome_with_its_own_profile(sc, monkeypatch, tmp_path):
    calls = []

    def run(argv, **kw):
        calls.append((argv, kw))
        target = [a for a in argv if a.startswith("--print-to-pdf=")][0].split("=", 1)[1]
        Path(target).write_bytes(b"%PDF-1.4")
    source, target = tmp_path / "a b.html", tmp_path / "out.pdf"
    source.write_text("<html></html>", encoding="utf-8")
    chrome = tmp_path / "chrome"
    chrome.write_text("", encoding="utf-8")
    monkeypatch.setattr(sc, "CHROME", str(chrome))
    monkeypatch.setattr(sc.subprocess, "run", run)
    sc.to_pdf(source, target)
    argv, kw = calls[0]
    assert argv[0] == str(chrome) and "--headless" in argv and "--no-pdf-header-footer" in argv
    assert any(a.startswith("--user-data-dir=") for a in argv) and argv[-1] == source.as_uri() and "timeout" in kw
    monkeypatch.setattr(sc, "CHROME", str(tmp_path / "none"))
    with pytest.raises(sc.Stop) as e:
        sc.to_pdf(source, tmp_path / "x.pdf")
    assert "Google Chrome" in str(e.value)


# ---- 11. スキル ----

def test_the_skill_says_who_does_what():
    s = SKILL.read_text(encoding="utf-8")
    assert s.startswith("---\nname: support-circle-check\n")
    for words in ("答えを付けない", "はい・いいえ", "記録からは分からない", "記録者の見立て（案）", "DB に入れない", "名前を書かない",
                  "続柄と人の ID", "`submit_proposal` を呼ばない", "support_circle_pdf", "28 項目", "read_personal_cypher", "`2-1`〜`2-5`", "一部", "当てはまらない",
                  "同じ機関が複数の関わりを担っていないか", "一人や一か所に頼りすぎていないか", "前回からどう変わったか",
                  "未確認", "確認済み（0 件）", "失効", "承認済み", "文と `recordId`", "所在と件数"):
        assert words in s, words
    for gone in ("27 項目", "輪の網羅", "`2-1`〜`2-4`", "scripts/support_circle.py", "そのまま**写して添える", "材料のファイル"):
        assert gone not in s, gone
    assert not _skill_queries("support-circle-check"), "禁忌と確認の状況は道具が読む。スキルに照会を写さない"


# ---- 12. 架空の材料の見本 ----

def test_the_fictional_sample_renders(sc):
    s = sample()
    html = sample_page(sc)
    text = text_of(html)
    assert "本人：C-7K3M9Q" in text and "作った日：2027-01-02" in text
    assert text.count(UNKNOWN) == 28 - len(s["items"])
    assert html.count('class="view"') == sum(1 for i in s["items"].values() if i.get("view"))


def test_the_fields_the_code_stops_are_the_ones_the_reading_wrapper_does_not_return(sc):
    from nest import mcp_guard
    assert tuple(sc.SENSITIVE) == tuple(mcp_guard.SENSITIVE)
