"""既にいる人に続柄を足す（人を選ぶ窓）と、続柄・関わりを既にある記録を根拠に後から足す形（2027-01-02 河原さん。台帳 G-182）。
起動した試験用の DB で確かめる。NEST_LIVE_DB=1 のときだけ。架空の人だけ。窓は偽物（本物の窓は出さない）。

- 窓で選んだ人に、続柄が未確定で入る。承認すると有効になる（人の状態は変えない）
- 未確定の人は一覧に出ず、件数だけ。終わった続柄だけの人は「終了」と出る。続柄がすべて無効の人は出ない
- 同じ人に同じ種類の続柄が既にあれば、ゲートが止める
- 既にある記録を根拠にするキーパーソンは、補足メモの一行だけの記録のときだけ
- 新しい人の続柄・関わりを、既にある記録を根拠に足す
- 名前のある架空の人 20 人の一覧から、20 番目の人を選べる
ここで作る依頼の形（people_request など）は、DB を使わない試験（tests/test_existing_person_shapes.py）も、ゲートの検査に通す。
"""
import datetime as dt
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import _count, _one, admin, client, driver  # noqa: E402,F401  フィクスチャ

MEMO = "キーパーソン：姉（順位 1）"


def _rid():
    return "req-" + uuid.uuid4().hex


def people_request(admin, client_id, people):  # noqa: F811
    """人が作る依頼：有効な記録一件と、その記録を根拠に本人に結んだ人たち。people は [{given, kind, rank?, until?, status?}]"""
    text = "架空の話 %s：家族と支援者のことを、母が話した" % uuid.uuid4().hex[:8]
    c, staff = {"label": "Client", "id": client_id}, {"label": "Staff", "id": admin}
    nodes = [{"ref": "r", "label": "Record", "origin": "Human",
              "properties": {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}}]
    rels = [{"type": "ABOUT", "from": "r", "to": c}, {"type": "AUTHORED_BY", "from": "r", "to": staff}]
    for n, who in enumerate(people):
        ref = "p%d" % n
        props = {"familyName": "架空", "givenName": who["given"], "familyNameKana": "かくう"} if who.get("given") else {}
        nodes.append({"ref": ref, "label": "Person", "origin": "Human", "properties": props})
        line = {"kind": who.get("kind", "Sibling"), "certainty": "Hearsay", "evidenceRecordIds": ["r"], "status": who.get("status", "Active")}
        for key in ("rank", "until"):
            if who.get(key) is not None:
                line[key] = who[key]
        rels.append({"type": "RELATED_TO", "from": ref, "to": c, "properties": line})
    return {"requestId": _rid(), "actorStaffId": admin, "nodes": nodes, "relationships": rels}


def record_request(admin, client_id, quote, certainty="Confirmed"):  # noqa: F811
    """人が作る依頼：有効な記録一件（補足メモの一行だけの記録など）"""
    c, staff = {"label": "Client", "id": client_id}, {"label": "Staff", "id": admin}
    return {"requestId": _rid(), "actorStaffId": admin,
            "nodes": [{"ref": "r", "label": "Record", "origin": "Human",
                       "properties": {"kind": "Observation", "text": quote, "quote": quote, "certainty": certainty, "informantKind": "Agency"}}],
            "relationships": [{"type": "ABOUT", "from": "r", "to": c}, {"type": "AUTHORED_BY", "from": "r", "to": staff}]}


def pending_person_request(admin, client_id):  # noqa: F811
    """AI が出した形：未確定の記録と、未確定の新しい人と、その続柄"""
    text = "架空の話 %s：母から電話があった" % uuid.uuid4().hex[:8]
    c, staff = {"label": "Client", "id": client_id}, {"label": "Staff", "id": admin}
    return {"requestId": _rid(), "actorStaffId": admin,
            "nodes": [{"ref": "r", "label": "Record", "origin": "AiExtracted",
                       "properties": {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}},
                      {"ref": "p", "label": "Person", "origin": "AiExtracted", "properties": {}}],
            "relationships": [{"type": "ABOUT", "from": "r", "to": c}, {"type": "AUTHORED_BY", "from": "r", "to": staff},
                              {"type": "RELATED_TO", "from": "p", "to": c,
                               "properties": {"kind": "Parent", "certainty": "Hearsay", "evidenceRecordIds": ["r"]}}]}


def memo_proposal(memo=MEMO, rank=1):
    """既にいる人をキーパーソンにする案（補足メモの一行を原文にする）。返り値 (案, 原文)"""
    mark = uuid.uuid4().hex[:8]
    return ({"documentKind": "OwnCaseRecord",
             "facts": [{"quote": memo, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}],
             "relations": [{"kind": "KeyPerson", "quote": memo, "rank": rank}]},
            "架空の補足メモ %s\n%s【確認済み】\n" % (mark, memo))


def held_proposal(record_id, memo=MEMO, rank=1):
    return {"documentKind": "OwnCaseRecord", "relations": [{"kind": "KeyPerson", "quote": memo, "rank": rank, "evidenceRecordId": record_id}]}


def _code(driver, client_id):  # noqa: F811
    return _one(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", id=client_id)[0]["code"]


def _make(driver, req):  # noqa: F811
    from nest.gate import write as gw
    out = gw.submit(req, driver)
    assert out["ok"], out["errors"]
    return out["ids"]


def _lines(driver, person, client_id, kind="KeyPerson"):  # noqa: F811
    return _one(driver, "MATCH (p:Person {personId: $p})-[r:RELATED_TO {kind: $k}]->(:Client {clientId: $c}) "
                        "RETURN r.status AS status, r.rank AS rank, r.evidenceRecordIds AS records, p.status AS person ORDER BY status",
                p=person, c=client_id, k=kind)


def _choose(driver, admin, code, proposal, original, person):  # noqa: F811
    """受付の一段目 → 偽の窓で person を選ぶ → 二段目。返り値 (一段目の返事, 二段目の返事)"""
    from nest.gate import choice, person_choice
    from tests.test_window import chosen_in_the_window, row_of
    store = choice.Store()
    first = person_choice.offer(driver, admin, code, original, proposal, store=store)
    token = (first.get("personChoice") or {}).get("choiceToken")
    if not token:
        return first, None
    row = row_of(store, token, lambda c: c["personId"] == person)
    assert row, "選ぶ人が一覧にいない"
    with chosen_in_the_window(row=row):
        return first, person_choice.confirm(driver, admin, code, token, store=store)


def test_the_staff_chooses_a_person_and_the_key_person_is_pending_then_approved(driver, admin, client):  # noqa: F811
    from nest.gate import approve as ga
    ids_ = _make(driver, people_request(admin, client, [{"given": "春香"}, {"given": "冬子", "kind": "Parent"}]))
    sister, code = ids_["p0"], _code(driver, client)
    proposal, original = memo_proposal()
    first, out = _choose(driver, admin, code, proposal, original, sister)
    assert first["personChoice"]["candidateCount"] == 2 and first["personChoice"]["pendingPeople"] == 0
    assert out["ok"], out
    assert out["pending"] == 2 and out["counts"] == {"Record": 1, "RELATED_TO": 1}
    for word in ("春香", "冬子", "かくう"):
        assert word not in str(first) and word not in str(out), word
    assert [(r["status"], r["rank"], r["person"]) for r in _lines(driver, sister, client)] == [("Pending", 1, "Active")]
    assert _lines(driver, ids_["p1"], client) == [], "選ばなかった人には足さない"
    assert _count(driver, "MATCH (a:AuditLog {action: 'Create', targetLabel: 'RELATED_TO', targetId: $p, origin: 'AiExtracted'}) "
                          "RETURN count(a) AS n", p=sister) == 1
    record = _lines(driver, sister, client)[0]["records"][0]
    assert ga.approve(driver, admin, {"label": "Record", "id": record}, _rid())["ok"]
    done = ga.approve(driver, admin, {"label": "Person", "id": sister}, _rid(), client_code=code)
    assert done["ok"], done
    assert [(r["status"], r["person"]) for r in _lines(driver, sister, client)] == [("Active", "Active")]
    assert [r["status"] for r in _lines(driver, sister, client, kind="Sibling")] == ["Active"], "前からの続柄は変わらない"


def test_the_same_relation_is_not_added_twice_to_one_person(driver, admin, client):  # noqa: F811
    sister, code = _make(driver, people_request(admin, client, [{"given": "春香"}]))["p0"], _code(driver, client)
    _, out = _choose(driver, admin, code, *memo_proposal(), sister)
    assert out["ok"], out
    _, again = _choose(driver, admin, code, *memo_proposal(rank=2, memo="キーパーソン：姉（順位 2）"), sister)
    assert not again["ok"] and again["stage"] == "gate" and "同じ種類の続柄" in again["errors"][0]
    assert len(_lines(driver, sister, client)) == 1


def test_pending_people_are_counted_and_not_listed_and_ended_people_are_marked(driver, admin, client):  # noqa: F811
    from nest.gate import choice, person_choice
    yesterday = (dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date() - dt.timedelta(days=1)).isoformat()
    ids_ = _make(driver, people_request(admin, client, [
        {"given": "今の人"}, {"given": "終わった人", "kind": "KeyPerson", "rank": 1, "until": yesterday},
        {"given": "無効の人", "status": "Inactive"}]))
    _make(driver, pending_person_request(admin, client))
    store = choice.Store()
    proposal, original = memo_proposal()
    first = person_choice.offer(driver, admin, _code(driver, client), original, proposal, store=store)
    assert first["personChoice"]["candidateCount"] == 2 and first["personChoice"]["pendingPeople"] == 1, first
    assert any("先にその人を承認する" in w for w in first["warnings"])
    shown = {c["personId"]: c for c in store[first["personChoice"]["choiceToken"]]["candidates"]}
    assert set(shown) == {ids_["p0"], ids_["p1"]}
    assert shown[ids_["p1"]]["location"] == "キーパーソン（順位 1。終了）" and shown[ids_["p0"]]["location"] == "きょうだい"
    assert shown[ids_["p0"]]["detail"].startswith("登録 20") and len(shown[ids_["p0"]]["detail"]) == len("登録 2027-01-02")


def test_a_key_person_on_a_held_record_needs_a_record_that_is_only_the_memo(driver, admin, client):  # noqa: F811
    sister, code = _make(driver, people_request(admin, client, [{"given": "春香"}]))["p0"], _code(driver, client)
    long_record = _make(driver, record_request(admin, client, "前は、%sだった。%s" % (MEMO, uuid.uuid4().hex[:8])))["r"]
    first, out = _choose(driver, admin, code, held_proposal(long_record), "", sister)
    assert out is None and first["stage"] == "intake" and "補足メモの一行だけの記録" in first["errors"][0]
    memo_record = _make(driver, record_request(admin, client, MEMO))["r"]
    first, out = _choose(driver, admin, code, held_proposal(memo_record), "", sister)
    assert out["ok"], out
    assert out["pending"] == 1 and out["counts"] == {"RELATED_TO": 1}
    assert [(r["status"], r["records"]) for r in _lines(driver, sister, client)] == [("Pending", [memo_record])]


def test_twenty_named_people_are_listed_and_the_last_one_can_be_chosen(driver, admin, client):  # noqa: F811
    ids_ = _make(driver, people_request(admin, client, [{"given": "人%02d" % n} for n in range(1, 21)]))
    last, code = ids_["p19"], _code(driver, client)
    first, out = _choose(driver, admin, code, *memo_proposal(), last)
    assert first["personChoice"]["candidateCount"] == 20 and out["ok"], out
    assert _count(driver, "MATCH (:Person)-[r:RELATED_TO {kind: 'KeyPerson', status: 'Pending'}]->(:Client {clientId: $c}) RETURN count(r) AS n",
                  c=client) == 1
    assert len(_lines(driver, last, client)) == 1


def test_a_missed_relation_of_a_new_person_and_a_missed_involvement_are_added_on_held_records(driver, admin, client):  # noqa: F811
    from nest.gate import proposal as gp
    org = "架空相談支援センターつばさ"
    kin = _make(driver, record_request(admin, client, "先週、姉から電話があった。%s" % uuid.uuid4().hex[:8], certainty="Hearsay"))["r"]
    visit = _make(driver, record_request(admin, client, "月に一度、%sの職員が訪問している。%s" % (org, uuid.uuid4().hex[:8])))["r"]
    code = _code(driver, client)
    out = gp.submit(driver, admin, code, "", {"documentKind": "OwnCaseRecord", "newPeople": [
        {"ref": "sister", "relation": {"kind": "Sibling", "quote": "姉から電話があった", "evidenceRecordId": kin}}]})
    assert out["ok"], out
    rows = _one(driver, "MATCH (p:Person {personId: $p})-[r:RELATED_TO]->(:Client {clientId: $c}) RETURN p.status AS person, r.status AS status, "
                        "r.certainty AS certainty, r.evidenceRecordIds AS records", p=out["ids"]["sister"], c=client)
    assert rows == [{"person": "Pending", "status": "Pending", "certainty": "Hearsay", "records": [kin]}]
    inv = {"documentKind": "OwnCaseRecord", "involvements": [
        {"kind": "Consultation", "quote": "%sの職員が訪問している" % org, "orgName": org, "evidenceRecordId": visit}]}
    out = gp.submit(driver, admin, code, "", inv)
    assert out["ok"], out
    assert _count(driver, "MATCH (i:Involvement {status: 'Pending', certainty: 'Confirmed'})-[:EVIDENCED_BY]->(:Record {recordId: $r}) "
                          "MATCH (i)-[:CONCERNS]->(:Client {clientId: $c}) RETURN count(i) AS n", r=visit, c=client) == 1
    again = gp.submit(driver, admin, code, "", inv)
    assert again["ok"] and any("同じ種類の関わり" in w and visit in w for w in again["warnings"]), again
    stopped = gp.submit(driver, admin, code, "", dict(inv, involvements=[dict(inv["involvements"][0], quote="%sの職員が来ている" % org)]))
    assert not stopped["ok"] and stopped["stage"] == "intake" and "引用の中に無い" in stopped["errors"][0]
