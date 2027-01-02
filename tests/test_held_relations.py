"""続柄・関わりの書き漏らしを、既にある記録を根拠に後から足す形（2027-01-02 河原さん。台帳 G-182。計画の 6 の (キ)）。DB を使わない。

- 新しい人（newPeople）の続柄に evidenceRecordId を書ける。照らし方は、事実だけを足す形と同じ（その本人の有効な記録、
  引用は記録の引用の中の文字と一字も違わない）。続柄の語の点検は、指した引用に当てる
- キーパーソンの根拠にできるのは、補足メモの一行だけの記録（受付も、ゲートも確かめる）
- 関わり（involvements）に evidenceRecordId を書ける。機関の名前が、指した引用の中にあること。後見（任意後見・任意代理を含む）は足せない
- 既にある記録だけを根拠にする案は、事実（facts）も原文も要らない
"""
import pytest

from nest.gate import intake
from nest.gate import proposal as gp
from nest.gate import validate as gv
from nest.gate import write as gw
from tests.test_existing_person import ACTOR, CLIENT, CODE, GOOD, MEMO, REC, Tx, World, _plan

KIN = "先週、姉から電話があった。"
KIN_RECORD = {"status": "Active", "mine": True, "quote": KIN + "元気そうだった。", "certainty": "Hearsay", "provided": False}
REC2 = "REC-" + "6" * 26
ORG = "架空相談支援センターつばさ"
ORG_RECORD = {"status": "Active", "mine": True, "quote": "月に一度、%sの職員が訪問している。" % ORG, "certainty": "Confirmed", "provided": False}


def _sister(**rel):
    return {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
            "newPeople": [{"ref": "sister", "relation": dict({"kind": "Sibling", "quote": "姉から電話があった", "evidenceRecordId": REC}, **rel)}]}


def _check(p, certainty=None, original=""):
    return intake.check(p, original, ACTOR, "req-held", held_certainty={REC: "Hearsay"} if certainty is None else certainty)


def _stops(rep, *words):
    assert not rep["ok"], "通ってしまった"
    assert any(all(w in e for w in words) for e in rep["errors"]), rep["errors"]


# ---- 新しい人の続柄 ----

def test_a_missed_relation_of_a_new_person_is_tied_to_a_held_record():
    rep = _check(_sister())
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    assert [n["label"] for n in req["nodes"]] == ["Person"], "新しい記録は作らない"
    (rel,) = req["relationships"]
    assert rel["from"] == "sister" and rel["properties"] == {"kind": "Sibling", "certainty": "Hearsay", "evidenceRecordIds": [REC]}
    assert rep["heldRelations"] == [{"where": "newPeople の sister の relation", "evidenceRecordId": REC, "quote": "姉から電話があった",
                                     "kind": "Sibling", "rank": None}]
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    assert out["relationships"][0]["properties"]["status"] == "Pending"


@pytest.mark.parametrize("change, words", [
    (dict(quote="母から電話があった"), ("Sibling",)),
    (dict(quote=""), ("quote",)),
    (dict(evidenceRecordId="REC-1"), ("evidenceRecordId", "REC-")),
    (dict(evidenceRecordId=None), ("evidenceRecordId", "REC-")),
    (dict(certainty="Confirmed"), ("certainty",)),
])
def test_what_stops_a_relation_on_a_held_record(change, words):
    _stops(_check(_sister(**change), original="架空の例"), *words)   # ID の欄が空の案は、原文の無い案として受けない（原文を付けて形を見る）


def test_a_relation_on_a_held_record_is_only_for_an_own_record():
    p = dict(_sister(), documentKind="ProvisionDocument", providerName="架空センター",
             facts=[{"quote": "架空センター", "recordKind": "Document", "certainty": "Hearsay", "providerCertainty": "Confirmed",
                     "informantKind": "DocumentOnly"}])
    rep = intake.check(p, "架空センター【確認済み】", ACTOR, "r", provider_org_id="ORG-" + "1" * 26, held_certainty={REC: "Hearsay"})
    _stops(rep, "evidenceRecordId", "自分の記録")


def test_without_the_certainty_of_the_record_nothing_is_made():
    _stops(_check(_sister(), certainty={}), "確度を読めていない")


def test_a_relation_with_a_doubtful_word_on_a_held_record_gets_the_note():
    rep = _check(_sister(quote="姉の友人から電話があった"))
    assert rep["ok"] and any(intake.DOUBT_NOTE in w for w in rep["warnings"])
    assert not any("友人" in w for w in rep["warnings"])


def _key_sister(**key):
    p = _sister()
    p["newPeople"][0]["relation"] = [p["newPeople"][0]["relation"], dict({"kind": "KeyPerson", "quote": MEMO, "rank": 1, "evidenceRecordId": REC2}, **key)]
    return p


def test_a_new_person_can_be_a_key_person_on_a_held_memo_record():
    rep = _check(_key_sister(), certainty={REC: "Hearsay", REC2: "Confirmed"})
    assert rep["ok"], rep["errors"]
    kinds = {r["properties"]["kind"]: r["properties"] for r in rep["request"]["relationships"]}
    assert kinds["KeyPerson"] == {"kind": "KeyPerson", "certainty": "Confirmed", "evidenceRecordIds": [REC2], "rank": 1}
    assert [h["evidenceRecordId"] for h in rep["heldRelations"]] == [REC, REC2]
    assert gv.validate(rep["request"])["ok"]


@pytest.mark.parametrize("key, words", [
    (dict(quote="姉がキーパーソン（順位 1）である。"), ("補足メモの一行",)),
    (dict(rank=2), ("順位", "違う")),
    (dict(quote="キーパーソン：母（順位 1）"), ("同じ語",)),
    (dict(quote="キーパーソン：既にいる人（順位 1）"), ("ちょうど一つ",)),
])
def test_what_stops_a_key_person_on_a_held_record(key, words):
    _stops(_check(_key_sister(**key), certainty={REC: "Hearsay", REC2: "Confirmed"}), *words)


def test_an_inference_record_cannot_hold_a_key_person():
    _stops(_check(_key_sister(), certainty={REC: "Hearsay", REC2: "Inference"}), "推測")


# ---- 受付：記録を読んで照らす ----

def _state(p, records):
    class Driver:
        def execute_query(self, query, params=None, **kw):
            assert query == gp.HELD_RELATION and params["clientId"] == CLIENT
            row = records.get(params["id"])
            return ([row] if row else []), None, None
    return gp.held_relation_state(Driver(), CLIENT, p)


def test_the_desk_reads_the_certainty_of_each_record():
    certainty, errors = _state(_key_sister(), {REC: KIN_RECORD, REC2: GOOD})
    assert errors == [] and certainty == {REC: "Hearsay", REC2: "Confirmed"}


@pytest.mark.parametrize("records, words", [
    ({}, ("この本人の有効な記録でない",)),
    ({REC: dict(KIN_RECORD, status="Inactive")}, ("この本人の有効な記録でない",)),
    ({REC: dict(KIN_RECORD, mine=False)}, ("この本人の有効な記録でない",)),
    ({REC: dict(KIN_RECORD, quote="姉から、電話があった。")}, ("引用の中に無い",)),
])
def test_the_desk_stops_a_relation_on_a_record_it_cannot_use(records, words):
    certainty, errors = _state(_sister(), records)
    assert certainty == {} and errors and all(w in errors[0] for w in words), errors
    assert "姉" not in errors[0] and REC in errors[0] and "newPeople の sister の relation" in errors[0]


@pytest.mark.parametrize("memo_record, words", [
    (dict(GOOD, quote="前は、キーパーソン：姉（順位 1）だった。"), ("補足メモの一行だけの記録",)),
    (dict(GOOD, certainty="Inference"), ("推測",)),
    (dict(GOOD, provided=True), ("他の機関の書面",)),
])
def test_the_desk_stops_a_key_person_of_a_new_person_on_a_record_that_is_not_the_memo(memo_record, words):
    _, errors = _state(_key_sister(), {REC: KIN_RECORD, REC2: memo_record})
    assert len(errors) == 1 and all(w in errors[0] for w in words) and REC2 in errors[0], errors


# ---- ゲート：書く前に、同じことを確かめる ----

def test_the_gate_checks_the_held_record_of_a_new_persons_relation():
    plan = _plan(_check(_sister())["request"])
    errors = []
    tx = Tx(record=KIN_RECORD)
    gw._check_relation_records(tx, plan, errors)
    assert errors == []
    assert [p for q, p in tx.asked if q == gw.RELATION_RECORD_NOW] == [{"id": REC, "client": CLIENT}]
    assert [q for q, _ in tx.asked if q == gw.SAME_RELATION] == [], "新しい人には、同じ続柄は無い"
    errors = []
    gw._check_relation_records(Tx(record=dict(KIN_RECORD, status="Pending")), plan, errors)
    assert errors and "この本人の有効な記録でない" in errors[0]


def test_the_gate_stops_a_key_person_of_a_new_person_on_a_record_that_is_not_the_memo():
    plan = _plan(_check(_key_sister(), certainty={REC: "Hearsay", REC2: "Confirmed"})["request"])
    errors = []
    gw._check_relation_records(Tx(record=KIN_RECORD), plan, errors)   # 二つの記録のどちらにも、続柄の記録の引用を返す
    assert len(errors) == 1 and "補足メモの一行だけの記録" in errors[0] and REC2 in errors[0] and "姉" not in errors[0]


def test_a_relation_on_a_new_record_is_not_read_from_the_db():
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT, "newPeople": [{"ref": "sister", "relation": {"kind": "Sibling", "quote": KIN}}],
         "facts": [{"quote": KIN, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "sister"}]}
    rep = intake.check(p, "例\n%s【伝聞】\n" % KIN, ACTOR, "r")
    assert rep["ok"] and "heldRelations" not in rep
    tx = Tx()
    errors = []
    gw._check_relation_records(tx, _plan(rep["request"]), errors)
    assert errors == [] and tx.asked == []


# ---- 受付からゲートまで（DB だけが偽物） ----

class Desk(World):
    def __init__(self, records, **kw):
        super().__init__(**kw)
        self.records = records

    def execute_query(self, query, params=None, **kw):
        if query == gp.HELD_RELATION:
            assert params["clientId"] == CLIENT
            row = self.records.get(params["id"])
            return ([row] if row else []), None, None
        return super().execute_query(query, params, **kw)

    def run(self, query, **p):
        if query == gw.RELATION_RECORD_NOW or "AS heardOn" in query:
            self.queries.append((query, p))
            row = self.records.get(p["id"])
            return [dict(row, heardOn=None, aboutDate=None)] if row else []
        if query == gw.SAME_INVOLVEMENT:
            self.queries.append((query, p))
            return [{"n": self.same}]
        return super().run(query, **p)


def _submit(p, desk):
    p = dict(p)
    p.pop("clientId", None)
    return gp.submit(desk, ACTOR, CODE, "", p)


def test_the_proposal_goes_through_to_the_gate_and_is_pending():
    desk = Desk({REC: KIN_RECORD})
    out = _submit(_sister(), desk)
    assert out["ok"], out
    assert out["pending"] == 1 and out["counts"] == {"Person": 1}, "件数は、今までどおり、作ったものの数（続柄の線は数えない）"
    (line,) = desk.written("RELATED_TO")
    assert line["props"]["status"] == "Pending" and line["props"]["evidenceRecordIds"] == [REC] and line["props"]["certainty"] == "Hearsay"
    assert desk.written("Record") == [] and len(desk.written("Person")) == 1


def test_the_proposal_stops_at_the_desk_without_the_words_of_the_record():
    desk = Desk({REC: dict(KIN_RECORD, quote="姉から、電話があった。")})
    out = _submit(_sister(), desk)
    assert not out["ok"] and out["stage"] == "intake" and "引用の中に無い" in out["errors"][0] and desk.queries == []
    assert "電話" not in out["errors"][0]


# ---- 関わり ----

def _visit(**inv):
    return {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
            "involvements": [dict({"kind": "Consultation", "quote": "%sの職員が訪問している" % ORG, "orgName": ORG, "evidenceRecordId": REC}, **inv)]}


def test_a_missed_involvement_is_tied_to_a_held_record():
    rep = _check(_visit(), certainty={REC: "Confirmed"})
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    (node,) = req["nodes"]
    assert node["label"] == "Involvement" and node["properties"] == {"kind": "Consultation", "howEnded": "Unknown", "certainty": "Confirmed"}
    assert {"type": "EVIDENCED_BY", "from": "involvement-1", "to": {"label": "Record", "id": REC}} in req["relationships"]
    assert rep["heldInvolvements"] == [{"where": "関わり 1", "evidenceRecordId": REC, "quote": "%sの職員が訪問している" % ORG}]
    assert gv.validate(req)["ok"]


@pytest.mark.parametrize("change, words", [
    (dict(orgName="架空の別の事業所"), ("orgName", "quote")),
    (dict(orgName=None), ("機関の名前",)),
    (dict(kind="Guardianship", guardianshipType="VoluntaryGuardianshipContracted"), ("後見", "後から足せない")),
    (dict(kind="AgencyContract"), ("任意代理", "後から足せない")),
    (dict(concerns="PER-" + "7" * 26), ("本人以外", "後から足せない")),
    (dict(endDate="2027-03-31"), ("endDate", "後から足す形では書けない")),
    (dict(evidenceRecordId="REC-1"), ("evidenceRecordId", "REC-")),
    (dict(quote=""), ("quote",)),
])
def test_what_stops_an_involvement_on_a_held_record(change, words):
    p = _visit(**change)
    if change.get("orgName", "x") is None:
        p["involvements"][0].pop("orgName")
    _stops(_check(p, certainty={REC: "Confirmed"}), *words)


def test_an_involvement_on_a_held_record_is_only_for_an_own_record():
    p = dict(_visit(), documentKind="ProvisionDocument", providerName="架空センター",
             facts=[{"quote": "架空センター", "recordKind": "Document", "certainty": "Hearsay", "providerCertainty": "Confirmed",
                     "informantKind": "DocumentOnly"}])
    rep = intake.check(p, "架空センター【確認済み】", ACTOR, "r", provider_org_id="ORG-" + "1" * 26, held_certainty={REC: "Confirmed"})
    _stops(rep, "evidenceRecordId", "自分の記録")


def test_the_desk_reads_the_record_of_an_involvement():
    certainty, errors = _state(_visit(), {REC: ORG_RECORD})
    assert errors == [] and certainty == {REC: "Confirmed"}
    _, errors = _state(_visit(), {REC: dict(ORG_RECORD, status="Pending")})
    assert errors and "関わり 1" in errors[0] and "この本人の有効な記録でない" in errors[0]
    _, errors = _state(_visit(quote="%sの職員が来ている" % ORG), {REC: ORG_RECORD})
    assert errors and "引用の中に無い" in errors[0] and "つばさ" not in errors[0]


def test_the_gate_checks_the_record_of_an_involvement_and_notes_a_twin():
    plan = _plan(_check(_visit(), certainty={REC: "Confirmed"})["request"])
    errors, warnings = [], []
    tx = Tx(record=dict(ORG_RECORD, heardOn=None, aboutDate=None))
    tx.run = lambda q, **p: ([dict(ORG_RECORD)] if q == gw.EVIDENCE_NOW else [{"n": 1}] if q == gw.SAME_INVOLVEMENT else [])
    gw._check_held_involvements(tx, plan, errors, warnings)
    assert errors == [] and len(warnings) == 1
    assert "同じ種類の関わり" in warnings[0] and REC in warnings[0] and "つばさ" not in warnings[0]
    errors = []
    tx.run = lambda q, **p: ([dict(ORG_RECORD, status="Inactive")] if q == gw.EVIDENCE_NOW else [{"n": 0}])
    gw._check_held_involvements(tx, plan, errors, [])
    assert errors and "この本人の有効な記録でない" in errors[0]


def test_the_gate_stops_a_guardianship_on_a_held_record_even_if_the_desk_is_skipped():
    req = _check(_visit(), certainty={REC: "Confirmed"})["request"]
    req["nodes"][0]["properties"]["kind"] = "AgencyContract"
    plan = _plan(req)
    errors = []
    tx = Tx()
    tx.run = lambda q, **p: [dict(ORG_RECORD)] if q == gw.EVIDENCE_NOW else [{"n": 0}]
    gw._check_held_involvements(tx, plan, errors, [])
    assert errors and "後から足せない" in errors[0]


def test_the_involvement_goes_through_to_the_gate_and_the_candidates_are_offered():
    desk = Desk({REC: ORG_RECORD})
    out = _submit(_visit(), desk)
    assert out["ok"], out
    assert out["counts"] == {"Involvement": 1} and len(desk.written("Involvement")) == 1 and desk.written("Record") == []
    assert [c["orgName"] for c in out["orgChoices"]] == [ORG], "機関の選び方（候補・窓）は今のまま"


def test_both_gate_checks_run_before_anything_is_written():
    import inspect
    body = inspect.getsource(gw._apply)
    assert body.index("_check_held_involvements(tx, plan, errors, warnings)") < body.index("raise Rejected(errors)")
    q = " ".join(gw.SAME_INVOLVEMENT.split())
    for part in ("(i:Involvement)-[:CONCERNS]->(:Client {clientId: $client})", "i.kind = $kind", "i.status IN ['Active', 'Pending']",
                 "(i)-[:EVIDENCED_BY]->(:Record {recordId: $record})", "count(i) AS n"):
        assert part in q, part
