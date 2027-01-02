"""既にいる人に続柄を足す案（relations）と、人を選ぶ窓（2027-01-02 河原さん。台帳 G-182。計画の 4 の (2)・6 の (ク)）。DB を使わない。

- 案の形：relations は一件だけ。人の ID・名前は案に書かない。人は、受付が Mac に出す窓で職員が選ぶ
- キーパーソンは、補足メモの一行だけ。呼び方は続柄の語一つか「既にいる人」（続柄の語が無い支援者など）
- 既にある記録を根拠にできる（evidenceRecordId）。キーパーソンの根拠にできるのは、補足メモの一行だけの記録
- 窓：名前・かな・続柄は窓にだけ出す。返事・理由・注意・next のどこにも入れない
"""
import datetime as dt

import pytest

from nest.gate import intake, person_choice
from nest.gate import validate as gv
from nest.gate import write as gw

CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
PER = "PER-" + "7" * 26
REC = "REC-" + "5" * 26
MEMO = "キーパーソン：姉（順位 1）"
KIN = "姉から電話があった。"


def _case(relation=None, memo=MEMO, **more):
    relation = relation or {"kind": "KeyPerson", "quote": memo, "rank": 1}
    quote = relation["quote"]
    mark, certainty, kind, informant = ("【確認済み】", "Confirmed", "Observation", "Agency") if quote.startswith("キーパーソン") else \
        ("【伝聞】", "Hearsay", "Interview", "Family")
    p = dict({"documentKind": "OwnCaseRecord", "clientId": CLIENT, "relations": [relation],
              "facts": [{"quote": quote, "recordKind": kind, "certainty": certainty, "informantKind": informant}]}, **more)
    return p, "架空の補足メモ（例）\n2026-12-28\n%s%s\n" % (quote, mark)


def _check(person=PER, **kw):
    p, original = _case(**kw)
    return intake.check(p, original, ACTOR, "req-rel", existing_person_id=person)


def _stops(rep, *words):
    assert not rep["ok"], "通ってしまった"
    assert any(all(w in e for w in words) for e in rep["errors"]), rep["errors"]


# ---- 入口の点検 ----

def test_before_the_choice_it_stops_and_says_what_to_choose():
    rep = _check(person=None)
    assert not rep["ok"] and rep["request"] is None
    assert [e for e in rep["errors"] if e.startswith(intake.PERSON_CHOICE_ERROR)] == rep["errors"]
    assert rep["needsPersonChoice"] == {"kind": "KeyPerson", "rank": 1, "name": "姉"}


def test_after_the_choice_the_line_goes_from_the_chosen_person_and_no_person_is_made():
    rep = _check()
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    assert [n["label"] for n in req["nodes"]] == ["Record"]
    (rel,) = [r for r in req["relationships"] if r["type"] == "RELATED_TO"]
    assert rel["from"] == {"label": "Person", "id": PER} and rel["to"] == {"label": "Client", "id": CLIENT}
    assert rel["origin"] == "AiExtracted"
    assert rel["properties"] == {"kind": "KeyPerson", "certainty": "Confirmed", "evidenceRecordIds": ["fact-1"], "rank": 1}
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    (rel,) = [r for r in out["relationships"] if r["type"] == "RELATED_TO"]
    assert rel["properties"]["status"] == "Pending", "既にいる人への続柄も、未確定で入る"


def test_a_person_with_no_relation_word_is_written_as_the_one_already_there():
    rep = _check(memo="キーパーソン：既にいる人（順位 2）", relation={"kind": "KeyPerson", "quote": "キーパーソン：既にいる人（順位 2）", "rank": 2})
    assert rep["ok"], rep["errors"]
    assert gv.validate(rep["request"])["ok"]
    rep = _check(person=None, memo="キーパーソン：既にいる人（順位 2）", relation={"kind": "KeyPerson", "quote": "キーパーソン：既にいる人（順位 2）", "rank": 2})
    assert rep["needsPersonChoice"]["name"] == "既にいる人"


def test_the_one_already_there_is_not_a_name_for_a_new_person():
    memo = "キーパーソン：既にいる人（順位 1）"
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "newPeople": [{"ref": "who", "relation": [{"kind": "Sibling", "quote": KIN}, {"kind": "KeyPerson", "quote": memo, "rank": 1}]}],
         "facts": [{"quote": KIN, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "who"},
                   {"quote": memo, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}]}
    rep = intake.check(p, "例\n%s【伝聞】\n%s【確認済み】\n" % (KIN, memo), ACTOR, "req-rel")
    _stops(rep, "KeyPerson", "ちょうど一つ")


def test_an_ordinary_relation_can_be_added_to_a_person_already_there():
    rep = _check(relation={"kind": "Sibling", "quote": KIN})
    assert rep["ok"], rep["errors"]
    (rel,) = [r for r in rep["request"]["relationships"] if r["type"] == "RELATED_TO"]
    assert rel["properties"] == {"kind": "Sibling", "certainty": "Hearsay", "evidenceRecordIds": ["fact-1"]}
    assert _check(person=None, relation={"kind": "Sibling", "quote": KIN})["needsPersonChoice"] == {"kind": "Sibling", "rank": None, "name": None}


@pytest.mark.parametrize("relation, words", [
    ({"kind": "KeyPerson", "quote": "姉がキーパーソン（順位 1）である。", "rank": 1}, ("補足メモの一行",)),
    ({"kind": "KeyPerson", "quote": MEMO, "rank": 2}, ("順位", "違う")),
    ({"kind": "KeyPerson", "quote": MEMO}, ("順位",)),
    ({"kind": "KeyPerson", "quote": "キーパーソン：姉ではない（順位 1）", "rank": 1}, ("呼び方",)),
    ({"kind": "KeyPerson", "quote": "キーパーソン：あの人（順位 1）", "rank": 1}, ("呼び方",)),
    ({"kind": "Helper", "quote": KIN}, ("Helper",)),
    ({"kind": "Sibling", "quote": "母から電話があった。"}, ("Sibling",)),
    ({"kind": "Sibling", "quote": KIN, "rank": 1}, ("rank",)),
    ({"kind": "Sibling", "quote": KIN, "personId": PER}, ("personId",)),
    ({"kind": "Sibling", "quote": KIN, "name": "架空 春香"}, ("name",)),
    ({"kind": "Sibling", "quote": KIN, "since": "2027-01-01"}, ("since",)),
])
def test_what_stops(relation, words):
    p, original = _case(relation=dict(relation))
    if relation["quote"] != p["facts"][0]["quote"]:
        raise AssertionError("手本の誤り")
    _stops(intake.check(p, original, ACTOR, "req-rel", existing_person_id=PER), *words)
    _stops(intake.check(p, original, ACTOR, "req-rel"), *words)


def test_the_quote_must_be_a_fact_of_the_proposal_or_point_at_a_record():
    p, original = _case()
    p["facts"] = [{"quote": "2026-12-28", "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}]
    _stops(intake.check(p, original, ACTOR, "req-rel", existing_person_id=PER), "relations 1", "事実の引用")


def test_one_at_a_time_and_nothing_else_with_it():
    p, original = _case()
    _stops(intake.check(dict(p, relations=p["relations"] * 2), original, ACTOR, "r", existing_person_id=PER), "relations", "一件")
    _stops(intake.check(dict(p, relations=[]), original, ACTOR, "r", existing_person_id=PER), "relations", "一件")
    _stops(intake.check(dict(p, relations="x"), original, ACTOR, "r", existing_person_id=PER), "relations", "一件")
    for key, value in (("newPeople", [{"ref": "who"}]), ("ngActions", [{"quote": MEMO, "action": "x", "riskLevel": "Panic"}]),
                       ("involvements", [{"kind": "Medical", "quote": MEMO}]), ("supportLog", {"contactKind": "Phone"}),
                       ("changes", [{"kind": "Withdraw", "targetId": REC}])):
        rep = intake.check(dict(p, **{key: value}), original, ACTOR, "r", existing_person_id=PER)
        _stops(rep, "relations", "それだけで出す")


def test_a_document_of_another_agency_cannot_add_a_relation_to_a_person():
    p, original = _case(relation={"kind": "Sibling", "quote": KIN})
    p.update(documentKind="ProvisionDocument", providerName="架空相談支援センター")
    rep = intake.check(p, "架空相談支援センター\n" + original, ACTOR, "r", existing_person_id=PER, provider_org_id="ORG-" + "1" * 26)
    _stops(rep, "relations", "自分の記録")


def test_the_chosen_person_must_be_an_id_of_a_person():
    for bad in ("x", CLIENT, "PER-1", 1):
        _stops(_check(person=bad), "人の ID")


def test_a_proposal_without_the_field_is_not_touched():
    p, original = _case()
    p.pop("relations")
    rep = intake.check(p, original, ACTOR, "r")
    assert rep["ok"], rep["errors"]
    assert "needsPersonChoice" not in rep and "heldRelations" not in rep


# ---- 既にある記録を根拠にする ----

def _held(kind="KeyPerson", quote=MEMO, **more):
    rel = dict({"kind": kind, "quote": quote, "evidenceRecordId": REC}, **more)
    if kind == "KeyPerson":
        rel.setdefault("rank", 1)
    return {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "relations": [rel]}


def test_a_relation_on_a_held_record_needs_no_fact_and_no_original():
    rep = intake.check(_held(), "", ACTOR, "r", existing_person_id=PER, held_certainty={REC: "Confirmed"})
    assert rep["ok"], rep["errors"]
    assert rep["request"]["nodes"] == []
    (rel,) = rep["request"]["relationships"]
    assert rel["properties"] == {"kind": "KeyPerson", "certainty": "Confirmed", "evidenceRecordIds": [REC], "rank": 1, "status": "Pending"}
    assert rel["origin"] == "AiExtracted" and rel["from"] == {"label": "Person", "id": PER}
    assert rep["heldRelations"] == [{"where": "relations 1", "evidenceRecordId": REC, "quote": MEMO, "kind": "KeyPerson", "rank": 1}]
    out = gv.validate(rep["request"])
    assert out["ok"], out["errors"]
    assert out["relationships"][0]["properties"]["status"] == "Pending", "新しい記録の無い依頼でも、未確定で入る"
    assert out["relationships"][0]["origin"] == "AiExtracted"


def test_without_the_certainty_of_the_record_the_gate_stops_it():
    rep = intake.check(_held(), "", ACTOR, "r", existing_person_id=PER)
    assert not (rep["ok"] and gv.validate(rep["request"])["ok"]), "確度を読めていない線は、入らない"


@pytest.mark.parametrize("rel, words", [
    (dict(kind="KeyPerson", quote="姉がキーパーソン（順位 1）である。"), ("補足メモの一行",)),
    (dict(kind="KeyPerson", quote=MEMO, rank=3), ("順位", "違う")),
    (dict(kind="KeyPerson", quote=MEMO, evidenceRecordId="REC-1"), ("evidenceRecordId", "REC-")),
    (dict(kind="Sibling", quote=""), ("quote",)),
    (dict(kind="Sibling", quote="母から電話があった。"), ("Sibling",)),
])
def test_a_held_relation_is_checked_on_the_pointed_quote(rel, words):
    p = _held(**rel)
    _stops(intake.check(p, "", ACTOR, "r", existing_person_id=PER, held_certainty={REC: "Confirmed"}), *words)


# ---- ゲートの検査 ----

def test_the_gate_takes_the_mark_only_on_a_relation_from_a_person_already_there():
    req = _check()["request"]
    (rel,) = [r for r in req["relationships"] if r["type"] == "RELATED_TO"]
    rel["properties"]["status"] = "Active"
    out = gv.validate(req)
    assert not out["ok"] and any("Pending" in e for e in out["errors"]), out["errors"]
    req = _check()["request"]
    [r for r in req["relationships"] if r["type"] == "ABOUT"][0]["origin"] = "AiExtracted"
    out = gv.validate(req)
    assert not out["ok"] and any("origin" in e for e in out["errors"]), out["errors"]
    req = _check()["request"]
    [r for r in req["relationships"] if r["type"] == "RELATED_TO"][0]["origin"] = "Human"
    out = gv.validate(req)
    assert not out["ok"], "印が AiExtracted でなければ、今までどおり止まる"
    req = _check()["request"]
    [r for r in req["relationships"] if r["type"] == "RELATED_TO"][0]["properties"]["evidenceRecordIds"] = []
    assert not gv.validate(req)["ok"], "根拠の無い線は入らない"


def _plan(req):
    from nest import ids
    rep = gv.validate(req)
    assert rep["ok"], rep["errors"]
    return gw.build_plan(rep, req, dt.datetime(2027, 1, 2, 3, 0, tzinfo=dt.timezone.utc), ids.new_id, gw.new_display_code)


def test_the_audit_of_the_line_says_it_came_from_a_proposal():
    plan = _plan(_check()["request"])
    (row,) = [a for a in plan["audits"] if a["props"]["targetLabel"] == "RELATED_TO"]
    assert row["props"]["origin"] == "AiExtracted" and row["props"]["targetId"] == PER


class Tx:
    def __init__(self, record=None, same=0):
        self.record, self.same, self.asked = record, same, []

    def run(self, query, **p):
        self.asked.append((query, p))
        if query == gw.RELATION_RECORD_NOW:
            return [self.record] if self.record else []
        if query == gw.SAME_RELATION:
            return [{"n": self.same}]
        return []


def _held_plan(**kw):
    rep = intake.check(_held(**kw), "", ACTOR, "r", existing_person_id=PER, held_certainty={REC: "Confirmed"})
    assert rep["ok"], rep["errors"]
    return _plan(rep["request"])


GOOD = {"status": "Active", "mine": True, "quote": MEMO, "certainty": "Confirmed", "provided": False}


def test_the_gate_reads_the_held_record_of_a_key_person():
    errors = []
    tx = Tx(record=GOOD)
    gw._check_relation_records(tx, _held_plan(), errors)
    assert errors == []
    assert [p for q, p in tx.asked if q == gw.RELATION_RECORD_NOW] == [{"id": REC, "client": CLIENT}]
    assert [p for q, p in tx.asked if q == gw.SAME_RELATION] == [{"person": PER, "client": CLIENT, "kind": "KeyPerson", "today": "2027-01-02"}]


@pytest.mark.parametrize("record, words", [
    (None, ("この本人の有効な記録でない",)),
    (dict(GOOD, status="Pending"), ("この本人の有効な記録でない",)),
    (dict(GOOD, status="Inactive"), ("この本人の有効な記録でない",)),
    (dict(GOOD, mine=False), ("この本人の有効な記録でない",)),
    (dict(GOOD, quote="前は、キーパーソン：姉（順位 1）だった。"), ("補足メモの一行だけの記録",)),
    (dict(GOOD, quote="姉がキーパーソン（順位 1）である。"), ("補足メモの一行だけの記録",)),
    (dict(GOOD, quote="キーパーソン：姉（順位 2）"), ("補足メモの一行だけの記録",)),
    (dict(GOOD, certainty="Inference"), ("推測",)),
    (dict(GOOD, provided=True), ("他の機関の書面",)),
])
def test_the_gate_stops_a_key_person_on_a_record_that_is_not_the_memo(record, words):
    errors = []
    gw._check_relation_records(Tx(record=record), _held_plan(), errors)
    assert errors and all(w in errors[0] for w in words), errors
    assert "姉" not in errors[0] and REC in errors[0], "理由の文に、記録の引用を入れない"


def test_the_gate_stops_the_same_relation_twice_for_one_person():
    errors = []
    gw._check_relation_records(Tx(record=GOOD, same=1), _held_plan(), errors)
    assert errors and "同じ種類の続柄" in errors[0] and "何も書いていない" in errors[0]
    errors = []
    gw._check_relation_records(Tx(same=1), _plan(_check()["request"]), errors)
    assert errors and "同じ種類の続柄" in errors[0], "新しい記録を根拠にする線でも、二重は止める"


def test_the_gate_check_runs_before_anything_is_written():
    import inspect
    body = inspect.getsource(gw._apply)
    assert "_check_relation_records(tx, plan, errors)" in body
    assert body.index("_check_relation_records(tx, plan, errors)") < body.index("raise Rejected(errors)")
    q = " ".join(gw.SAME_RELATION.split())
    for part in ("r.kind = $kind", "r.status IN ['Active', 'Pending']", "r.until IS NULL OR r.until >= date($today)", "count(r) AS n"):
        assert part in q, part


# ---- 人の一覧 ----

def person(n, family="架空", given=None, kana=("かくう", None), status="Active", rels=(("Sibling", "Active", None, False),), day="2026-12-0%d"):
    return {"id": "PER-%026d" % n, "status": status, "familyName": family, "givenName": given, "familyNameKana": kana[0],
            "givenNameKana": kana[1], "registeredOn": day % n if "%" in day else day,
            "rels": [{"kind": k, "status": s, "rank": r, "ended": e} for k, s, r, e in rels]}


def test_the_list_shows_the_name_the_kana_the_relations_and_the_day():
    found = person_choice.shown([person(1, given="春香", kana=("かくう", "はるか"), rels=(("Sibling", "Active", None, False), ("KeyPerson", "Active", 1, False)))])
    (c,) = found["candidates"]
    assert c == {"personId": "PER-%026d" % 1, "name": "架空 春香（かくう はるか）", "location": "キーパーソン（順位 1）・きょうだい",
                 "detail": "登録 2026-12-01", "selectable": True, "kinds": ["KeyPerson", "Sibling"], "now": ["Sibling"]}
    assert found["pending"] == 0


def test_a_person_without_a_name_is_shown_as_such_and_twins_cannot_be_chosen():
    rows = [person(1, family=None, kana=(None, None), day="2026-12-01"), person(2, family=None, kana=(None, None), day="2026-12-01"),
            person(3, family=None, kana=(None, None), day="2026-12-02")]
    found = person_choice.shown(rows)
    assert [c["name"] for c in found["candidates"]] == ["名前の記録なし"] * 3
    assert [c["selectable"] for c in found["candidates"]] == [False, False, True], "並べても見分けられない二人は選べない"


def test_only_active_people_with_a_live_relation_are_listed():
    rows = [person(1, given="有効"),
            person(2, given="未確定の人", status="Pending", rels=(("Parent", "Pending", None, False),)),
            person(3, given="続柄が未確定", rels=(("Parent", "Pending", None, False),)),
            person(4, given="取り消し", rels=(("Parent", "Inactive", None, False),)),
            person(5, given="終わった", rels=(("KeyPerson", "Active", 1, True),)),
            person(6, given="差し戻した人", status="Inactive", rels=(("Parent", "Inactive", None, False),)),
            person(7, given="両方", rels=(("Parent", "Active", None, False), ("KeyPerson", "Inactive", 1, False)))]
    found = person_choice.shown(rows)
    by_name = {c["name"].split("（")[0]: c for c in found["candidates"]}
    assert sorted(by_name) == sorted(["架空 有効", "架空 終わった", "架空 両方"])
    assert by_name["架空 終わった"]["location"] == "キーパーソン（順位 1。終了）", "終わった続柄だけの人は、終了と添えて出す（戻る人がいる）"
    assert by_name["架空 両方"]["location"] == "親", "取り消した続柄は出さない"
    assert found["pending"] == 2


def test_twenty_named_people_are_all_listed_in_order():
    rows = [person(n, given="人%02d" % n, kana=("かくう", "ひと"), day="2026-11-%02d" % n) for n in range(20, 0, -1)]
    found = person_choice.shown(rows)
    assert len(found["candidates"]) == 20 and all(c["selectable"] for c in found["candidates"])
    assert [c["name"] for c in found["candidates"]] == sorted(c["name"] for c in found["candidates"])


def test_the_query_reads_only_the_people_of_the_open_client():
    q = " ".join(person_choice.PEOPLE.split())
    assert "(p:Person)-[r:RELATED_TO]->(:Client {displayCode: $code})" in q
    assert "r.until < date({timezone: 'Asia/Tokyo'})" in q
    assert "date({date: datetime({datetime: p.registeredAt, timezone: 'Asia/Tokyo'})})" in q, "登録の日は日本の日付で出す"


# ---- 人を選ぶ窓（受付 → 窓 → ゲート。DB だけが偽物） ----
import json  # noqa: E402

from nest import connections, egress, mcp_gate  # noqa: E402
from nest.gate import choice, window  # noqa: E402
from nest.gate import proposal as gp  # noqa: E402
from tests.test_add_facts import _Opened  # noqa: E402
from tests.test_review_window import call  # noqa: E402
from tests.test_window import CANCEL_LIST, WRITE, Screen, staff_chooses  # noqa: E402

CODE = "C-7K3M9Q"
HARUKA = person(1, given="春香", kana=("かくう", "はるか"))
MOTHER = person(2, given="冬子", kana=("かくう", "ふゆこ"), rels=(("Parent", "Active", None, False),))
HIDDEN_WORDS = ("春香", "はるか", "冬子", "ふゆこ", "架空 ", "かくう", "きょうだい")


class World:
    """個人の側の偽物。people は本人の周りの人、record は既にある記録、same は同じ種類の続柄の数"""

    def __init__(self, people=(HARUKA, MOTHER), record=None, same=0):
        self.people, self.record, self.same, self.queries, self.read = list(people), record, same, [], []

    def execute_query(self, query, params=None, **kw):
        self.read.append(query)
        if query == person_choice.PEOPLE:
            assert params == {"code": CODE}
            return self.people, None, None
        if "displayCode: $code" in query:
            return [{"id": CLIENT}], None, None
        if "documentHash" in query:
            return [{"n": 0}], None, None
        if query == gp.HELD_RELATION:
            assert params == {"id": REC, "clientId": CLIENT}
            return ([self.record] if self.record else []), None, None
        raise AssertionError(query)

    def run(self, query, **p):
        self.queries.append((query, p))
        if "MATCH (s:Staff {staffId: $id})" in query:
            return [{"status": "Active", "role": "Staff"}]
        if query == gw.RELATION_RECORD_NOW:
            return [self.record] if self.record else []
        if query == gw.SAME_RELATION:
            return [{"n": self.same}]
        if query == gw.RANK_TAKEN:
            return [{"n": 0}]
        if "RETURN count(n) AS n" in query or "CREATE (a)-[r:" in query:
            return [{"n": 1}]
        return []

    def session(self, **kw):
        world = self

        class S:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute_write(self, fn, *args):
                return fn(world, *args)
        return S()

    def written(self, what):
        return [p for q, p in self.queries if ("CREATE (a)-[r:%s]->" % what) in q or q.startswith("CREATE (n:%s)" % what)]

    def row(self, who):
        """窓の一覧で、その人が何番目か（1 から）"""
        return [c["personId"] for c in person_choice.shown(self.people)["candidates"]].index(who["id"]) + 1


def _offer(world, **kw):
    p, original = _case(**kw)
    p["clientId"] = "CLI-…"
    return person_choice.offer(world, ACTOR, CODE, original, p, store=STORE), world


STORE = choice.Store()


def _no_words(value):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    for word in HIDDEN_WORDS:
        assert word not in text, word


def test_the_first_step_returns_only_the_count_and_a_token_and_writes_nothing():
    out, world = _offer(World())
    assert not out["ok"] and out["stage"] == "choice" and world.queries == []
    assert out["personChoice"]["candidateCount"] == 2 and out["personChoice"]["pendingPeople"] == 0
    assert out["personChoice"]["choiceToken"] and out["personChoice"]["validSeconds"] == choice.VALID_SECONDS
    assert set(out["personChoice"]) == {"candidateCount", "pendingPeople", "choiceToken", "validSeconds"}
    _no_words(out)


def test_pending_people_are_only_counted_and_the_reply_says_to_approve_them_first():
    waiting = person(3, given="秋子", status="Pending", rels=(("Parent", "Pending", None, False),))
    out, _ = _offer(World(people=(HARUKA, waiting)))
    assert out["personChoice"] == dict(out["personChoice"], candidateCount=1, pendingPeople=1)
    assert any("1 人" in w and "先にその人を承認する" in w for w in out["warnings"]), out["warnings"]
    assert "秋子" not in json.dumps(out, ensure_ascii=False)
    out, _ = _offer(World(people=(waiting,)))
    assert "personChoice" not in out and out["stage"] == "choice"
    assert any("先にその人を承認する" in e and "1 人" in e for e in out["errors"]), out["errors"]
    out, _ = _offer(World(people=()))
    assert "personChoice" not in out and any("続柄のある有効な人がいない" in e for e in out["errors"])


def test_a_proposal_that_stops_for_another_reason_does_not_read_the_people():
    out, world = _offer(World(), relation={"kind": "KeyPerson", "quote": MEMO, "rank": 2})
    assert out["stage"] == "intake" and person_choice.PEOPLE not in world.read
    assert not any(e.startswith(intake.PERSON_CHOICE_ERROR) for e in out["errors"])


def test_people_who_cannot_be_told_apart_give_no_token():
    twins = [person(1, family=None, kana=(None, None), day="2026-12-01"), person(2, family=None, kana=(None, None), day="2026-12-01")]
    out, _ = _offer(World(people=twins))
    assert out["personChoice"]["choiceToken"] is None and any("見分けられない" in e for e in out["errors"])


def _confirm(monkeypatch, world, row=HARUKA, screen=None, **kw):
    out, _ = _offer(world, **kw)
    token = out["personChoice"]["choiceToken"]
    if screen is None:
        screen = staff_chooses(monkeypatch, row=world.row(row) if isinstance(row, dict) else row)
    else:
        monkeypatch.setattr(window, "_real", screen)
        monkeypatch.setattr(window, "now", lambda: 0.0)
    return person_choice.confirm(world, ACTOR, CODE, token, store=STORE), screen, token


def _shown(screen):
    return "\n".join(a for argv in screen.calls for a in argv[3:])


def test_the_staff_chooses_in_the_window_and_the_line_is_written_as_pending(monkeypatch):
    world = World()
    out, screen, token = _confirm(monkeypatch, world)
    assert out["ok"], out
    (line,) = world.written("RELATED_TO")
    assert line["a"] == HARUKA["id"] and line["b"] == CLIENT
    assert line["props"]["status"] == "Pending" and line["props"]["kind"] == "KeyPerson" and line["props"]["rank"] == 1
    assert len(world.written("Record")) == 1 and world.written("Person") == []
    assert out["pending"] == 2 and out["counts"] == {"Record": 1, "RELATED_TO": 1}
    assert out["relation"] == {"kind": "KeyPerson", "rank": 1}
    _no_words(out)
    shown = _shown(screen)
    for word in ("架空 春香（かくう はるか）", "きょうだい", "登録 2026-12-01", "補足メモの呼び方：姉", CODE, "この人で書き込む",
                 "一覧に出るのは、この本人に続柄のある有効な人だけ"):
        assert word in shown, word
    assert token not in STORE, "印は一度だけ"


def test_the_window_tells_when_the_chosen_person_does_not_fit_the_name_in_the_memo(monkeypatch):
    out, screen, _ = _confirm(monkeypatch, World(), row=MOTHER)
    assert out["ok"], "止めない。決めるのは職員"
    confirm_text = screen.calls[1][4]
    assert "補足メモの呼び方「姉」と合いません" in confirm_text and "架空 冬子" in confirm_text
    _no_words(out)
    out, screen, _ = _confirm(monkeypatch, World(), row=HARUKA)
    assert "合いません" not in screen.calls[1][4]
    memo = "キーパーソン：既にいる人（順位 2）"
    out, screen, _ = _confirm(monkeypatch, World(), row=MOTHER, memo=memo, relation={"kind": "KeyPerson", "quote": memo, "rank": 2})
    assert out["ok"] and "合いません" not in screen.calls[1][4] and "補足メモの呼び方：既にいる人" in _shown(screen)


def test_not_choosing_writes_nothing(monkeypatch):
    world = World()
    out, _, token = _confirm(monkeypatch, world, screen=Screen(CANCEL_LIST))
    assert not out["ok"] and out["stage"] == "window" and out["window"] == "declined" and world.queries == []
    assert token not in STORE


def test_a_person_who_cannot_be_told_apart_cannot_be_chosen(monkeypatch):
    twins = [person(1, family=None, kana=(None, None), day="2026-12-01"), person(2, family=None, kana=(None, None), day="2026-12-01"),
             HARUKA]
    world = World(people=twins)
    out, screen, _ = _confirm(monkeypatch, world, screen=Screen((0, "PICK:2. 行\n", "")))
    assert not out["ok"] and out["window"] == "refused" and world.queries == []
    assert "人" in out["errors"][0] and "機関" not in out["errors"][0]
    assert choice.UNSELECTABLE in _shown(screen)


def test_after_the_time_limit_nothing_is_written_even_if_chosen(monkeypatch):
    world = World()
    out, _ = _offer(world)
    screen = Screen((0, "PICK:1. 行\n", ""), WRITE)
    monkeypatch.setattr(window, "_real", screen)
    monkeypatch.setattr(window, "now", lambda: 0.0 if len(screen.calls) < 2 else 500.0)   # 確かめの窓が出た後に、時間を過ぎる
    got = person_choice.confirm(world, ACTOR, CODE, out["personChoice"]["choiceToken"], store=STORE)
    assert not got["ok"] and got["window"] == "timeout" and world.written("RELATED_TO") == []


def test_the_token_is_for_one_client_and_one_staff():
    out, world = _offer(World())
    got = person_choice.confirm(world, ACTOR, "C-OTHER1", out["personChoice"]["choiceToken"], store=STORE)
    assert not got["ok"] and "別の本人か別の職員" in got["errors"][0]


def test_the_gate_stop_comes_back_without_names(monkeypatch):
    world = World(same=1)
    out, _, _ = _confirm(monkeypatch, world)
    assert not out["ok"] and out["stage"] == "gate" and "同じ種類の続柄" in out["errors"][0]
    assert world.written("RELATED_TO") == []
    _no_words(out)


def test_twenty_people_are_shown_in_the_window(monkeypatch):
    rows = [person(n, given="人%02d" % n, kana=("かくう", "ひと"), day="2026-11-%02d" % n) for n in range(1, 21)]
    world = World(people=rows)
    out, screen, _ = _confirm(monkeypatch, world, row=20)
    assert out["ok"] and len(screen.calls[0]) == 7 + 20
    (line,) = world.written("RELATED_TO")
    assert line["a"] == "PER-%026d" % 20


# 既にある記録を根拠にする（キーパーソンは、補足メモの一行だけの記録）
def _held_offer(world, **kw):
    p = dict(_held(**kw), clientId="CLI-…")
    return person_choice.offer(world, ACTOR, CODE, "", p, store=STORE)


def test_a_key_person_on_a_held_memo_record_is_written_without_a_new_record(monkeypatch):
    world = World(record=dict(GOOD))
    out = _held_offer(world)
    assert out["stage"] == "choice" and out["personChoice"]["choiceToken"], out
    staff_chooses(monkeypatch, row=world.row(HARUKA))
    got = person_choice.confirm(world, ACTOR, CODE, out["personChoice"]["choiceToken"], store=STORE)
    assert got["ok"], got
    (line,) = world.written("RELATED_TO")
    assert line["props"]["evidenceRecordIds"] == [REC] and line["props"]["certainty"] == "Confirmed" and line["props"]["status"] == "Pending"
    assert world.written("Record") == [] and got["pending"] == 1 and got["counts"] == {"RELATED_TO": 1}


@pytest.mark.parametrize("record, words", [
    (None, ("この本人の有効な記録でない",)),
    (dict(GOOD, status="Pending"), ("この本人の有効な記録でない",)),
    (dict(GOOD, mine=False), ("この本人の有効な記録でない",)),
    (dict(GOOD, quote="前は、キーパーソン：姉（順位 1）だった。"), ("補足メモの一行だけの記録",)),
    (dict(GOOD, quote="キーパーソン：姉（順位 1）\n姉はもう来ない。"), ("補足メモの一行だけの記録",)),
    (dict(GOOD, certainty="Inference"), ("推測",)),
    (dict(GOOD, provided=True), ("他の機関の書面",)),
])
def test_the_desk_stops_a_key_person_on_a_record_that_is_not_the_memo(record, words):
    world = World(record=record)
    out = _held_offer(world)
    assert out["stage"] == "intake" and "personChoice" not in out, out
    assert all(w in out["errors"][0] for w in words), out["errors"]
    assert "姉" not in out["errors"][0] and person_choice.PEOPLE not in world.read, "理由に記録の引用を入れない。人の一覧も読まない"


def test_an_ordinary_relation_on_a_held_record_needs_the_quote_inside_the_record(monkeypatch):
    world = World(record=dict(GOOD, quote="先週、姉から電話があった。元気そうだった。", certainty="Hearsay"))
    out = _held_offer(world, kind="Sibling", quote="姉から電話があった")
    assert out["stage"] == "choice", out
    out = _held_offer(world, kind="Sibling", quote="姉から電話が来た")
    assert out["stage"] == "intake" and "引用の中に無い" in out["errors"][0] and "姉" not in out["errors"][0]


# ---- 道具（MCPServer を通して呼ぶ） ----

@pytest.fixture
def desk(monkeypatch):
    world = World()
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: _Opened(world))
    monkeypatch.setattr(connections, "resource_target", lambda: "public")
    monkeypatch.setattr(mcp_gate.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", ACTOR)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return world


def _proposal_args(**kw):
    p, original = _case(**kw)
    p.pop("clientId")
    return {"code": CODE, "original": original, "proposal": p}


def test_the_tools_go_from_the_proposal_to_the_window_and_return_no_names(desk, monkeypatch):
    is_error, text, out = call("submit_proposal", _proposal_args())
    assert not is_error and out["ok"] is False and out["stage"] == "choice", text
    assert out["pending"] == 0 and "何も入れていない" in out["summary"] and "choose_person" in out["next"] and "窓" in out["next"]
    assert desk.queries == []
    _no_words(text)
    screen = staff_chooses(monkeypatch, row=desk.row(HARUKA))
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and out["ok"], text
    assert len(desk.written("RELATED_TO")) == 1 and len(screen.calls) == 2
    assert CODE in out["summary"] and "未確定" in out["summary"] and "キーパーソン（順位 1）" in out["summary"] and "review_item" in out["next"]
    _no_words(text)


def test_the_tool_counts_pending_people_and_tells_to_approve_them_first(desk):
    desk.people = [HARUKA, person(3, given="秋子", status="Pending", rels=(("Parent", "Pending", None, False),))]
    is_error, text, out = call("submit_proposal", _proposal_args())
    assert out["personChoice"]["pendingPeople"] == 1 and "先にその人を承認する" in text and "秋子" not in text


def test_the_tool_says_when_nothing_was_chosen(desk, monkeypatch):
    _, _, out = call("submit_proposal", _proposal_args())
    monkeypatch.setattr(window, "_real", Screen(CANCEL_LIST))
    monkeypatch.setattr(window, "now", lambda: 0.0)
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and out["ok"] is False and "何も入れていない" in out["summary"] and "submit_proposal" in out["next"]
    assert desk.queries == []
    _no_words(text)


def test_the_tool_with_a_used_token_stops():
    import inspect
    assert list(inspect.signature(mcp_gate.choose_person).parameters) == ["code", "choice_token"], "選んだ人は受け取らない"
    body = inspect.getsource(mcp_gate._choose_person)
    assert body.index("require_personal_allowed") < body.index("person_choice.confirm")
    doc = mcp_gate.choose_person.__doc__
    for word in ("職員", "窓", "選んだ人を受け取らない", "名前", "何も書かない", "未確定の一覧で確かめる", "先にその人を承認"):
        assert word in doc, word


def test_the_submit_tool_says_how_to_add_a_relation_to_a_person_already_there():
    doc = mcp_gate.submit_proposal.__doc__
    for word in ("relations", "choose_person", "既にいる人", "キーパーソン：既にいる人（順位 n）"):
        assert word in doc, word


# ---- 同じ続柄の値の人がほかにもいるとき（父と母、姉と兄は値では分けられない。2027-01-02 河原さん。台帳 G-183） ----

FATHER = person(4, given="秋夫", kana=("かくう", "あきお"), rels=(("Parent", "Active", None, False),))
BROTHER = person(5, given="夏男", kana=("かくう", "なつお"))


def test_the_window_tells_when_others_have_the_same_relation_value(monkeypatch):
    memo = "キーパーソン：母（順位 1）"
    kw = dict(memo=memo, relation={"kind": "KeyPerson", "quote": memo, "rank": 1})
    out, screen, _ = _confirm(monkeypatch, World(people=(HARUKA, MOTHER, FATHER)), row=FATHER, **kw)
    assert out["ok"], "止めない。決めるのは職員"
    text = screen.calls[1][4]
    assert "同じ「親」の人が、ほかに 1 人います。名前で確かめてください" in text and "合いません" not in text
    assert "冬子" not in text, "ほかの人の名前は、確かめの窓に出さない（一覧で見る）"
    assert "秋夫" not in json.dumps(out, ensure_ascii=False) and "ほかに" not in json.dumps(out, ensure_ascii=False)
    out, screen, _ = _confirm(monkeypatch, World(people=(HARUKA, MOTHER, FATHER, BROTHER)), row=HARUKA)
    assert "同じ「きょうだい」の人が、ほかに 1 人います。名前で確かめてください" in screen.calls[1][4]


def test_the_window_says_nothing_when_no_one_else_has_the_same_value(monkeypatch):
    out, screen, _ = _confirm(monkeypatch, World(), row=HARUKA)
    assert out["ok"] and "ほかに" not in screen.calls[1][4]
    key = person(6, given="次郎", rels=(("KeyPerson", "Active", 2, False), ("Helper", "Active", None, False)))
    other = person(7, given="三郎", rels=(("KeyPerson", "Active", 3, False), ("Neighbor", "Active", None, False)))
    memo = "キーパーソン：既にいる人（順位 1）"
    out, screen, _ = _confirm(monkeypatch, World(people=(key, other)), row=key, memo=memo, relation={"kind": "KeyPerson", "quote": memo, "rank": 1})
    assert "ほかに" not in screen.calls[1][4], "キーパーソンどうしは数えない（役割で、続柄ではない）"


def test_ended_relations_are_not_counted_as_the_same_value(monkeypatch):
    gone = person(8, given="昔子", rels=(("Parent", "Active", None, True),))
    memo = "キーパーソン：母（順位 1）"
    out, screen, _ = _confirm(monkeypatch, World(people=(MOTHER, gone)), row=MOTHER, memo=memo, relation={"kind": "KeyPerson", "quote": memo, "rank": 1})
    assert out["ok"] and "ほかに" not in screen.calls[1][4]
