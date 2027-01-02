"""キーパーソンを案に書けるのは、補足メモの決まった一行だけ（2027-01-02 河原さん 09:49。台帳 G-181）。入口の点検。DB を使わない。

河原さんが Mac で入口の点検に通して、止まるべきなのに通った文を、そのまま入れる：
- 補足メモの呼び方と人の取り違え（メモが「母」で人の引用が「父」、メモが「姉」で人の引用が「弟」。kind だけを比べていた）
- 補足メモの呼び方にほかの字（姉ではない・姉に頼みたい・姉と母・姉または兄）
- 原文の事実（打ち消し・昔の話・別の人・キーパーソンの語が無い）
直し：書けるのは補足メモの一行だけ。呼び方は続柄の語ちょうど一つ。人の続柄の引用に同じ語（言い換えの組は表）があり、ほかの続柄の語が無いこと。
同じ呼び方に当たる新しい人が二人いれば止める。
"""
import re

import pytest

from nest import semantics
from nest.gate import intake

CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
MEMO = "キーパーソン：姉（順位 1）"
ASK = "キーパーソン：〈呼び方〉（順位 n）"


def _case(memo=MEMO, kin=("Sibling", "姉から電話があった。"), rank=1, memo_line=None, more_people=()):
    facts = [{"quote": kin[1], "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "who"},
             {"quote": memo, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}]
    people = [{"ref": "who", "relation": [{"kind": kin[0], "quote": kin[1]}, {"kind": "KeyPerson", "quote": memo, "rank": rank}]}]
    lines = ["架空の面接記録（例）", "2026-12-20 電話", kin[1] + "【伝聞】"]
    for n, (kind, quote) in enumerate(more_people):
        people.append({"ref": "other%d" % n, "relation": {"kind": kind, "quote": quote}})
        facts.append({"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"})
        lines.append(quote + "【伝聞】")
    lines.append((memo_line or memo) + "【確認済み】")
    return {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "newPeople": people, "facts": facts}, "\n".join(lines) + "\n"


def _check(**kw):
    p, original = _case(**kw)
    return intake.check(p, original, ACTOR, "req-kp")


def _stops(rep, *words):
    assert not rep["ok"], "通ってしまった"
    assert any("KeyPerson" in e and all(w in e for w in words) for e in rep["errors"]), rep["errors"]


# ---- 通るもの ----

@pytest.mark.parametrize("memo, kin", [
    (MEMO, ("Sibling", "姉から電話があった。")),
    ("キーパーソン:姉(順位1)", ("Sibling", "姉から電話があった。")),
    ("キーパーソン：母（順位 1）", ("Parent", "お母さんが来所した。")),       # 言い換えの組（母・お母さん）
    ("キーパーソン：お姉さん（順位 2）", ("Sibling", "姉から電話があった。姉は市内に住んでいる。")),   # 同じ語が二度
    ("キーパーソン：祖母（順位 1）", ("Grandparent", "おばあちゃんと暮らしている。")),
    ("キーパーソン：近所の人（順位 3）", ("Neighbor", "隣の人が様子を見に来る。")),
])
def test_the_right_memo_and_a_quote_that_reads_as_that_person_pass(memo, kin):
    rank = int(re.search(r"順位\s*([0-9]+)", memo)[1])
    rep = _check(memo=memo, kin=kin, rank=rank)
    assert rep["ok"], rep["errors"]
    kinds = [(r["properties"]["kind"], r["properties"].get("rank")) for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]
    assert kinds == [(kin[0], None), ("KeyPerson", rank)]


# ---- 補足メモの呼び方と人の取り違え（kind が同じでも、語が違えば止める） ----

@pytest.mark.parametrize("memo, kin", [
    ("キーパーソン：母（順位 1）", ("Parent", "父から電話があった。")),
    ("キーパーソン：姉（順位 1）", ("Sibling", "弟から電話があった。")),
    ("キーパーソン：祖父（順位 1）", ("Grandparent", "祖母と暮らしている。")),
    ("キーパーソン：姉（順位 1）", ("Sibling", "妹から電話があった。")),
    ("キーパーソン：母（順位 1）", ("Parent", "養母から電話があった。")),
    ("キーパーソン：叔母（順位 1）", ("OtherRelative", "伯母から電話があった。")),
])
def test_a_memo_for_another_person_of_the_same_kind_stops(memo, kin):
    _stops(_check(memo=memo, kin=kin), "呼び方", "引用に無い")


# ---- 補足メモの呼び方に、ほかの字 ----

@pytest.mark.parametrize("who", ["姉ではない", "姉に頼みたい", "姉と母", "姉または兄", "姉か母", "前の姉", "あの人", "姉、母"])
def test_a_memo_whose_name_is_not_one_word_of_the_list_stops(who):
    _stops(_check(memo="キーパーソン：%s（順位 1）" % who), "呼び方", "ちょうど一つ")


# ---- 原文の事実からは書けない ----

@pytest.mark.parametrize("quote", [
    "母がキーパーソン（順位 1）で、姉は別居している。",
    "姉はキーパーソン（順位 1）ではない。",
    "姉はキーパーソン（順位 1）を辞めた。",
    "姉はキーパーソン（順位 1）を断った。",
    "前は姉がキーパーソン（順位 1）だった。",
    "姉は相続順位 1 位である。",
    "母がキーパーソン（順位 1）、姉が順位 2 である。",
    "緊急時は姉が対応することで、本人・家族・事業所が合意した（順位 1）。",
    "姉がキーパーソン（順位 1）である。",
    "緊急時は姉に対応してほしいと、母は希望している（順位 1）。",
])
def test_a_fact_of_the_original_is_not_enough(quote):
    rep = _check(memo=quote)
    _stops(rep, "補足メモの一行", ASK, "職員に")


def test_the_words_of_a_wish_are_no_longer_a_list():
    assert not hasattr(intake, "NOT_A_FACT_WORDS")


# ---- 補足メモは、原文の一行がそれだけであること ----

@pytest.mark.parametrize("line", ["前は、キーパーソン：姉（順位 1）だった", "キーパーソン：姉（順位 1）ではない", "母の希望　キーパーソン：姉（順位 1）",
                                  "キーパーソン：姉（順位 1）、キーパーソン：母（順位 2）"])
def test_a_memo_that_is_part_of_a_longer_line_stops(line):
    _stops(_check(memo_line=line), "一行", "それだけ")


# ---- 人の続柄の引用に、続柄の語が二つ以上 ----

@pytest.mark.parametrize("quote", ["母と姉が来た。", "姉と兄から電話があった。", "姉の夫から電話があった。"])
def test_a_quote_with_two_relation_words_stops(quote):
    _stops(_check(kin=("Sibling", quote)), "続柄の語が二つ以上", "一つだけ読める引用")


# ---- 同じ呼び方に当たる新しい人が二人 ----

def test_two_new_people_who_fit_the_same_name_stop():
    _stops(_check(more_people=[("Sibling", "お姉さんも同席した。")]), "二人", "決まらない")
    assert _check(more_people=[("Sibling", "弟も同席した。")])["ok"], "別の語の人がいても、止めない"
    assert _check(more_people=[("Parent", "母も同席した。")])["ok"]


def test_two_key_persons_on_one_memo_stop():
    p, original = _case(more_people=[("Parent", "母も同席した。")])
    p["newPeople"][1]["relation"] = [p["newPeople"][1]["relation"], {"kind": "KeyPerson", "quote": MEMO, "rank": 1}]
    rep = intake.check(p, original, ACTOR, "req-kp")
    _stops(rep, "呼び方", "引用に無い")


# ---- 同じ語とみなす組の表（SEMANTICS SEM-REC-06） ----

def test_the_groups_are_words_of_the_list_within_one_value_and_no_word_is_in_two():
    groups = semantics.same_relation_words()
    words = {w: v for v, ws in semantics.relation_words().items() for w in ws}
    seen = set()
    for group in groups:
        assert len(group) >= 2, group
        assert len({words[w] for w in group}) == 1, group     # KeyError なら、語の一覧に無い語
        assert not seen & set(group), group
        seen |= set(group)
    by_word = {w: set(g) for g in groups for w in g}
    assert {"母", "母親", "お母さん"} <= by_word["母"] and "父" not in by_word["母"] and "養母" not in by_word["母"]
    assert {"姉", "お姉さん"} <= by_word["姉"] and not {"弟", "妹", "兄"} & by_word["姉"]
    assert "祖父" not in by_word["祖母"] and "伯母" not in by_word.get("叔母", {"叔母"})


# ---- ゲートの検査も、補足メモの一行だけを根拠に受ける（受付を通らない依頼にも効くように） ----

def _request():
    from nest.gate import validate as gv
    rep = _check()
    assert rep["ok"], rep["errors"]
    assert gv.validate(rep["request"])["ok"]
    return rep["request"], gv


@pytest.mark.parametrize("quote", ["姉はキーパーソン（順位 1）ではない。", "前は姉がキーパーソン（順位 1）だった。", "キーパーソン：姉（順位 2）",
                                   "キーパーソン：姉ではない（順位 1）", "キーパーソン：姉"])
def test_the_gate_stops_a_key_person_whose_record_is_not_the_memo_line(quote):
    req, gv = _request()
    (key,) = [r for r in req["relationships"] if r["type"] == "RELATED_TO" and r["properties"]["kind"] == "KeyPerson"]
    (node,) = [n for n in req["nodes"] if n["ref"] == key["properties"]["evidenceRecordIds"][0]]
    node["properties"].update(quote=quote, text=quote)
    out = gv.validate(req)
    assert not out["ok"] and any("KeyPerson" in e and "補足メモ" in e for e in out["errors"]), out["errors"]


# ---- 補足メモの数字の全角（2027-01-02 河原さん 10:08。台帳 G-182）----

@pytest.mark.parametrize("memo, rank", [("キーパーソン：姉（順位１）", 1), ("キーパーソン：姉（順位 １２）", 12), ("キーパーソン：姉(順位２)", 2)])
def test_a_rank_in_wide_digits_is_read_as_a_number(memo, rank):
    rep = _check(memo=memo, rank=rank)
    assert rep["ok"], rep["errors"]
    (key,) = [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO" and r["properties"]["kind"] == "KeyPerson"]
    assert key["properties"]["rank"] == rank
    (node,) = [n for n in rep["request"]["nodes"] if n["ref"] == key["properties"]["evidenceRecordIds"][0]]
    assert node["properties"]["quote"] == memo, "引用は一字も変えない"
    from nest.gate import validate as gv
    assert gv.validate(rep["request"])["ok"], "ゲートも、全角の数字を同じ数と読む"
    assert intake.memo_of(memo) == ("姉", rank)


def test_a_rank_in_wide_digits_that_differs_stops():
    _stops(_check(memo="キーパーソン：姉（順位２）", rank=1), "順位", "違う")


# ---- 続柄の引用の読み違い：語のすぐ後ろが「の」か打ち消し ----

@pytest.mark.parametrize("quote", ["姉の友人から電話があった。", "姉ではない人から電話があった。", "姉でない人から電話があった。",
                                   "姉じゃない人から電話があった。", "姉ではなく、その友人が来た。", "姉の春香さんから電話があった。",
                                   "お姉さんの知り合いが来た。"])
def test_a_key_person_whose_quote_has_no_or_a_denial_after_the_word_stops(quote):
    _stops(_check(kin=("Sibling", quote)), "すぐ後ろ", "一つだけ、はっきり読める引用")


@pytest.mark.parametrize("memo, kin", [("キーパーソン：近所の人（順位 1）", ("Neighbor", "近所の人が様子を見に来る。")),
                                       ("キーパーソン：隣の人（順位 1）", ("Neighbor", "隣の人が様子を見に来る。")),
                                       ("キーパーソン：かかりつけの医師（順位 1）", ("PrimaryDoctor", "かかりつけの医師に相談した。"))])
def test_a_word_that_has_no_in_itself_does_not_stop(memo, kin):
    assert _check(memo=memo, kin=kin)["ok"]


NOTE = "続柄の語の後ろに「の」か打ち消しがある。別の人のことでないかを、職員が承認の窓で引用を見て確かめる"


@pytest.mark.parametrize("quote", ["姉の友人から電話があった。", "姉ではない人から電話があった。"])
def test_an_ordinary_relation_with_the_same_quote_passes_with_a_note(quote):
    p, original = _case(kin=("Sibling", quote))
    p["newPeople"][0]["relation"] = {"kind": "Sibling", "quote": quote}
    p["facts"] = p["facts"][:1]
    rep = intake.check(p, original, ACTOR, "req-kp")
    assert rep["ok"], rep["errors"]
    (note,) = [w for w in rep["warnings"] if NOTE in w]
    assert "who" in note and "友人" not in note and "電話" not in note, "引用の中身は注意に入れない"


def test_an_ordinary_relation_with_a_plain_quote_has_no_note():
    p, original = _case()
    p["newPeople"][0]["relation"] = {"kind": "Sibling", "quote": "姉から電話があった。"}
    p["facts"] = p["facts"][:1]
    rep = intake.check(p, original, ACTOR, "req-kp")
    assert rep["ok"] and not [w for w in rep["warnings"] if "続柄の語の後ろ" in w]
