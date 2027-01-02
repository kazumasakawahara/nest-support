"""新しい人をキーパーソンにする案（2027-01-02 河原さん。台帳 G-180。計画の 4 の (1)、36 の 4）。入口の点検。DB を使わない。

- newPeople の relation は、一つ（今のまま）か、二つの一覧（姉などの続柄一つ＋KeyPerson 一つ）
- KeyPerson を書けるのは、自分の記録の案で、補足メモに決まった一行 `キーパーソン：〈呼び方〉（順位 n）` があるときだけ
  （2027-01-02 河原さん 09:49。台帳 G-181 で、「原文に事実として書いてある」場合を外した。抜けの文は tests/test_key_person_memo_only.py）
- 止める場面：希望だけ、推測だけ、他の機関の書面だけ、順位が書かれていない、補足メモの書き方が違う、
  補足メモの呼び方と newPeople の人が合わない（同じ順位で期間が重なる人がいる、はゲートが止める）
- 順位は、引用に書かれた数字と同じ（Claude が番号を決めない）
"""
import pytest

from nest.gate import intake

CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
REDO = "続柄を書かない案で出し直せる。その人は本人と結ばれないので、後で結ぶ必要がある"
SISTER = "姉から電話があった。"
MEMO = "キーパーソン：姉（順位 1）"
AGREED = "緊急時は姉が対応することで、本人・家族・事業所が合意した（順位 1）。"


def _case(key_quote=MEMO, rank=1, key_mark="【確認済み】", key_certainty="Confirmed", kin=("Sibling", SISTER), doc="OwnCaseRecord", **key_more):
    relation = []
    if kin:
        relation.append({"kind": kin[0], "quote": kin[1]})
    key = dict({"kind": "KeyPerson", "quote": key_quote}, **key_more)
    if rank is not None:
        key["rank"] = rank
    relation.append(key)
    facts = [{"quote": SISTER, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "sister"}]
    if key_quote != SISTER:
        facts.append({"quote": key_quote, "recordKind": "Observation", "certainty": key_certainty, "informantKind": "Agency"})
    p = {"documentKind": doc, "clientId": CLIENT, "newPeople": [{"ref": "sister", "relation": relation}], "facts": facts}
    original = "架空の面接記録（例）\n2026-12-20 電話\n%s【伝聞】\n%s%s\n" % (SISTER, key_quote, key_mark)
    return p, original


def _check(**kw):
    p, original = _case(**kw)
    return intake.check(p, original, ACTOR, "req-kp")


def _stops(rep, *words):
    assert not rep["ok"], "通ってしまった"
    assert any(all(w in e for w in words) for e in rep["errors"]), rep["errors"]
    assert all("KeyPerson" not in e or ("案に書けない" in e and REDO in e) for e in rep["errors"]), rep["errors"]


def _related(rep):
    return [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]


# ---- 書ける二つの場合 ----

@pytest.mark.parametrize("quote", [MEMO, "キーパーソン:姉(順位1)"])
def test_a_memo_line_or_a_fact_of_the_original_passes(quote):   # 台帳 G-181：原文の事実（AGREED）は通さなくなった（下の試験で止まる）
    rep = _check(key_quote=quote)
    assert rep["ok"], rep["errors"]
    kin, key = _related(rep)
    assert kin["properties"] == {"kind": "Sibling", "certainty": "Hearsay", "evidenceRecordIds": ["fact-1"]}
    assert key["from"] == "sister" and key["to"] == {"label": "Client", "id": CLIENT}
    assert key["properties"] == {"kind": "KeyPerson", "certainty": "Confirmed", "evidenceRecordIds": ["fact-2"], "rank": 1}


def test_one_relation_written_as_before_still_passes():
    p, original = _case()
    p["newPeople"][0]["relation"] = {"kind": "Sibling", "quote": SISTER}
    p["facts"] = p["facts"][:1]
    rep = intake.check(p, original, ACTOR, "req-kp")
    assert rep["ok"], rep["errors"]
    assert [r["properties"]["kind"] for r in _related(rep)] == ["Sibling"]


def test_the_rank_of_the_memo_is_the_rank_of_the_line():
    rep = _check(key_quote="キーパーソン：姉（順位 2）", rank=2)
    assert rep["ok"] and _related(rep)[1]["properties"]["rank"] == 2


# ---- 止める場面 ----

def test_a_wish_alone_stops():
    _stops(_check(key_quote="緊急時は姉に対応してほしいと、母は希望している（順位 1）。", key_mark="【伝聞】", key_certainty="Hearsay"),
           "補足メモの一行", "職員に")   # 台帳 G-181：語の一覧ではなく、補足メモでないことで止める


@pytest.mark.parametrize("quote", ["緊急時は姉が対応するつもりらしい（順位 1）。", "緊急時は姉が対応するかもしれない（順位 1）。"])
def test_words_of_a_wish_or_a_guess_stop(quote):
    _stops(_check(key_quote=quote, key_mark="【伝聞】", key_certainty="Hearsay"), "補足メモの一行")


def test_a_guess_alone_stops():
    _stops(_check(key_quote=AGREED, key_mark="【推測】", key_certainty="Inference"), "推測")
    _stops(_check(key_quote=MEMO, key_mark="【推測】", key_certainty="Inference"), "推測")


def test_a_document_of_another_agency_alone_stops():
    p, original = _case(key_quote=AGREED, key_mark="【確認済み】")
    p.update(documentKind="ProvisionDocument", providerName="架空相談支援センター", receivedOn="2026-12-21")
    for f in p["facts"]:
        f.update(informantKind="DocumentOnly", recordKind="Document", providerCertainty=f["certainty"], certainty="Hearsay")
        f.pop("toldBy", None)
    original = "架空相談支援センター\n" + original
    rep = intake.check(p, original, ACTOR, "req-kp", provider_org_id="ORG-" + "1" * 26)
    _stops(rep, "他の機関の書面")


@pytest.mark.parametrize("rank", [None, 0, -1, "1", 1.0, True])
def test_no_rank_or_a_rank_that_is_not_a_number_stops(rank):
    _stops(_check(rank=rank), "順位", "職員に")


@pytest.mark.parametrize("quote", ["キーパーソン：姉"])
def test_a_rank_that_is_not_in_the_quote_stops(quote):
    """順位は、補足メモでは書かなくてもよい。書かれていなければ、Claude は番号を決めず、職員に尋ねる"""
    _stops(_check(key_quote=quote), "順位", "引用に書かれていない", "職員に")


def test_a_rank_different_from_the_quote_stops():
    _stops(_check(rank=2), "順位", "引用", "違う")


@pytest.mark.parametrize("quote", ["キーパーソンは姉（順位 1）", "キーパーソン：（順位 1）", "キーパーソン：姉（順位 一）", "キーパーソン：姉 順位 1",
                                   "キーパーソン：姉（順位 1）にしたい"])
def test_a_memo_written_in_another_way_stops(quote):
    _stops(_check(key_quote=quote), "補足メモの書き方", "キーパーソン：〈呼び方〉（順位 n）")


def test_a_memo_whose_word_does_not_fit_the_person_stops():
    _stops(_check(key_quote="キーパーソン：母（順位 1）"), "呼び方", "引用に無い")
    _stops(_check(key_quote="キーパーソン：あの人（順位 1）"), "呼び方", "ちょうど一つ")


def test_a_fact_whose_word_does_not_fit_the_person_stops():
    _stops(_check(key_quote=AGREED.replace("姉", "母")), "補足メモの一行")
    _stops(_check(key_quote=AGREED), "補足メモの一行")


def test_a_key_person_without_the_other_relation_stops():
    _stops(_check(kin=None), "続柄", "一緒に")


def test_the_key_person_quote_must_be_one_of_the_facts():
    p, original = _case()
    p["facts"] = p["facts"][:1]
    _stops(intake.check(p, original, ACTOR, "req-kp"), "事実の引用")


# ---- 形 ----

def test_a_list_takes_one_relation_and_one_key_person_at_most():
    p, original = _case()
    rel = p["newPeople"][0]["relation"]
    for bad in ([], rel + [dict(rel[0])], [rel[1], dict(rel[1])], [rel[0], {"kind": "Parent", "quote": SISTER}], "Sibling", [rel[0], "x"]):
        p["newPeople"][0]["relation"] = bad
        rep = intake.check(p, original, ACTOR, "req-kp")
        assert not rep["ok"], bad


def test_rank_is_only_for_the_key_person_and_no_other_item_is_taken():
    p, original = _case()
    p["newPeople"][0]["relation"][0]["rank"] = 1
    rep = intake.check(p, original, ACTOR, "req-kp")
    assert not rep["ok"] and any("rank" in e and "項目は無い" in e for e in rep["errors"]), rep["errors"]
    for extra in ("since", "until", "certainty", "personId"):
        assert not _check(**{extra: "2027-01-01"})["ok"], extra


def test_a_proposal_without_the_field_or_with_an_empty_one_is_not_touched():
    p, original = _case()
    for people in (None, []):
        q = dict(p, facts=p["facts"][:1])
        for f in q["facts"]:
            f = dict(f)
        q["facts"] = [{k: v for k, v in p["facts"][0].items() if k != "toldBy"}]
        if people is None:
            q.pop("newPeople")
        else:
            q["newPeople"] = people
        rep = intake.check(q, original, ACTOR, "req-kp")
        assert rep["ok"], rep["errors"]
        assert not [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]


def test_the_request_passes_the_gate_check_and_enters_pending():
    from nest.gate import validate as gv
    rep = _check()
    out = gv.validate(rep["request"])
    assert out["ok"], out["errors"]
    rels = [r for r in out["relationships"] if r["type"] == "RELATED_TO"]
    assert [r["properties"]["status"] for r in rels] == ["Pending", "Pending"]
    assert rels[1]["properties"]["rank"] == 1
