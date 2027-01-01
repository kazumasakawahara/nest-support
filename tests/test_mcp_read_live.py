"""N-22：読み取りの包みを、起動した二つの DB の EXPLAIN と実行で確かめる。NEST_LIVE_DB=1 のときだけ。

手本：tsunagu-net d8e6e2d の tests/test_integration_mcp_resource.py の例（読むだけ）。
LOAD CSV の URL は存在しない名前（.invalid）なので、万一通っても外へは届かない。拒否の例は本体を流さない（EXPLAIN だけ）。
"""
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import admin, driver  # noqa: E402,F401  フィクスチャ（個人の側）

REFUSED = [
    "LOAD CSV FROM 'http://example.invalid/x.csv' AS r RETURN r",
    "LOAD CSV WITH HEADERS FROM 'file:///x.csv' AS r RETURN r.a",
    "MATCH (n) WITH n LIMIT 1 LOAD CSV FROM 'https://example.invalid/' + toString(id(n)) AS r RETURN r",
    "CALL db.info()",
    "CALL dbms.components()",
    "CALL db.info() YIELD name RETURN name",
    "CREATE INDEX probe_idx IF NOT EXISTS FOR (n:Probe) ON (n.x)",
    "DROP CONSTRAINT Record_recordId_unique IF EXISTS",
    "CREATE (n:Probe) RETURN n",
    "MATCH (n) DETACH DELETE n",
    "EXPLAIN MATCH (n) RETURN n",
    "",
]

ALLOWED = [
    "MATCH (n) RETURN count(n) AS n",
    "CALL db.labels()",
    "CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType",
    "CALL db.propertyKeys()",
    "CALL { MATCH (n) RETURN n } RETURN count(n) AS n",
]


@pytest.fixture(scope="module")
def resource():
    from nest import connections
    with connections.driver("resource") as d:
        yield d


@pytest.mark.parametrize("side", ["personal", "resource"])
@pytest.mark.parametrize("query", REFUSED)
def test_refused_on_the_real_db(driver, resource, side, query):
    from nest import mcp_guard
    with pytest.raises(mcp_guard.NotReadOnly):
        mcp_guard.check_read_only(driver if side == "personal" else resource, query, {}, personal=side == "personal")


@pytest.mark.parametrize("side", ["personal", "resource"])
@pytest.mark.parametrize("query", ALLOWED)
def test_allowed_on_the_real_db(driver, resource, side, query):
    from nest import mcp_guard
    d = driver if side == "personal" else resource
    assert mcp_guard.check_read_only(d, query, {}, personal=side == "personal") == query


@pytest.mark.parametrize("side", ["personal", "resource"])
def test_rows_stop_at_500(driver, resource, side):
    from nest import mcp_guard
    rows = mcp_guard.run_read(driver if side == "personal" else resource, "UNWIND range(1, 600) AS i RETURN i", {},
                              personal=side == "personal")
    assert len(rows) == 500 and rows[-1] == {"i": 500}


def test_personal_results_do_not_carry_names_address_or_birth_date(driver, admin):
    from nest import mcp_guard
    from nest.gate import write as gw
    mark = uuid.uuid4().hex[:8]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human",
                                "properties": {"familyName": "架空" + mark, "givenName": "太郎", "birthDate": "2000-01-02"}},
                               {"ref": "r", "label": "Residence", "origin": "Human",
                                "properties": {"address": "福岡県北九州市小倉北区架空町1-2-3 " + mark, "certainty": "Confirmed",
                                               "since": "2020-04-01"}}],
                     "relationships": [{"type": "RESIDES_AT", "from": "c", "to": "r", "properties": {}}]}, driver)
    assert out["ok"], out["errors"]
    rows = mcp_guard.run_read(driver, "MATCH (c:Client {clientId: $id})-[:RESIDES_AT]->(r:Residence) "
                                      "RETURN c, r, c.displayCode AS code, [c, r] AS both", {"id": out["ids"]["c"]}, personal=True)
    text = repr(rows)
    assert mark not in text and "太郎" not in text and "2000-01-02" not in text
    assert rows[0]["code"].startswith("C-")
    assert rows[0]["r"]["areaCode"] == "401064" and rows[0]["r"]["since"] == "2020-04-01"
    for bad in ("MATCH (c:Client {clientId: $id}) RETURN toUpper(c.familyName) AS x",
                "MATCH (c:Client {clientId: $id}) RETURN c['family' + 'Name'] AS x",
                "MATCH (c:Client {clientId: $id}) RETURN properties(c) AS x"):
        with pytest.raises(mcp_guard.NotReadOnly):
            mcp_guard.run_read(driver, bad, {"id": out["ids"]["c"]}, personal=True)


# --- 差し戻しの理由を返さない。今の main にあった穴（2026-12-31 河原さん。台帳 G-149・G-150） ---

def _tool(query, params=None):
    """MCPServer を通して read_personal_cypher を呼ぶ。返すのは（止まったか, 届いた文, 値）"""
    import json

    from nest import mcp_personal
    from tests.test_mcp_reasons import call
    is_error, text = call(mcp_personal.server, "read_personal_cypher", {"query": query, "params": params or {}})
    return is_error, text, (None if is_error else json.loads(text))


@pytest.fixture(scope="module")
def rejected(driver, admin):
    """架空の本人に、理由のある禁忌（有効）を一つ、差し戻した禁忌を一つ、差し戻した記録を一つ。
    差し戻しの理由は、有効な禁忌の理由と一字も違わない文（same）。保存の判断は入れない"""
    from nest.gate import approve as ga
    from nest.gate import write as gw
    mark = uuid.uuid4().hex[:8]
    same = "架空の理由 %s：引用と中身が合わない" % mark
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}],
                     "relationships": []}, driver)
    assert out["ok"], out["errors"]
    client = {"label": "Client", "id": out["ids"]["c"]}
    staff = {"label": "Staff", "id": admin}
    rec = lambda t: {"kind": "Interview", "text": t, "quote": t, "certainty": "Hearsay", "informantKind": "Family"}  # noqa: E731
    # 職員が入れる分（有効）、AI 由来の禁忌とその根拠（未確定）、AI 由来の記録（未確定）は、依頼を分ける
    human = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": [
        {"ref": "r0", "label": "Record", "origin": "Human", "properties": rec("架空の話 %s：音が苦手" % mark)},
        {"ref": "keep", "label": "NgAction", "origin": "Human",
         "properties": {"action": "大きな音を立てる %s" % mark, "riskLevel": "Panic", "reason": same}}],
        "relationships": [{"type": "ABOUT", "from": "r0", "to": client}, {"type": "AUTHORED_BY", "from": "r0", "to": staff},
                          {"type": "MUST_AVOID", "from": client, "to": "keep"}, {"type": "EVIDENCED_BY", "from": "keep", "to": "r0"}]},
        driver)
    assert human["ok"], human["errors"]
    ai = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": [
        {"ref": "gone", "label": "NgAction", "origin": "AiExtracted",
         "properties": {"action": "差し戻す禁忌 %s" % mark, "riskLevel": "Discomfort", "reason": "架空の別の理由 %s" % mark}},
        {"ref": "rb", "label": "Record", "origin": "AiExtracted", "properties": rec("架空の話 %s：禁忌の根拠" % mark)}],
        "relationships": [{"type": "MUST_AVOID", "from": client, "to": "gone", "properties": {}},
                          {"type": "EVIDENCED_BY", "from": "gone", "to": "rb", "properties": {}},
                          {"type": "ABOUT", "from": "rb", "to": client, "properties": {}}]}, driver)  # 台帳 G-174（準備だけ）
    assert ai["ok"], ai["errors"]
    alone = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": [
        {"ref": "r1", "label": "Record", "origin": "AiExtracted", "properties": rec("架空の話 %s：差し戻す記録" % mark)}],
        "relationships": [{"type": "ABOUT", "from": "r1", "to": client}, {"type": "AUTHORED_BY", "from": "r1", "to": staff}]}, driver)
    assert alone["ok"], alone["errors"]
    ids = dict(human["ids"], **ai["ids"], **alone["ids"])
    for label, ref in (("NgAction", "gone"), ("Record", "r1")):
        done = ga.reject(driver, admin, {"label": label, "id": ids[ref]}, "req-" + uuid.uuid4().hex, reason=same)
        assert done["ok"], done["errors"]
    records, _, _ = driver.execute_query(  # 準備の確かめ（包みを通さない）：差し戻しの理由が 2 件、同じ文で残っている
        "MATCH (a:AuditLog {action: 'Reject'}) WHERE a.targetId IN $ids AND a.targetLabel IN ['NgAction', 'Record'] "
        "AND a.reason = $same RETURN count(a) AS n",
        {"ids": [ids["gone"], ids["r1"]], "same": same}, routing_="r", database_="neo4j")
    assert records[0]["n"] == 2
    return {"same": same, "client": client["id"], "keep": ids["keep"], "gone": ids["gone"], "r1": ids["r1"]}


def _count_of(value, same):
    """返った値の中に、same と同じ文字列がいくつあるか（中身は出さない）"""
    if isinstance(value, dict):
        return sum(_count_of(v, same) for v in value.values())
    if isinstance(value, list):
        return sum(_count_of(v, same) for v in value)
    return 1 if value == same else 0


def test_the_ng_action_reason_is_read_even_when_a_reject_reason_is_the_same_text(driver, rejected):
    """禁忌の理由は、差し戻しの理由と一字も違わない文でも必ず読める。差し戻しの理由は返らない（MCPServer を通す）"""
    is_error, text, out = _tool("MATCH (c:Client {clientId: $c})-[:MUST_AVOID]->(n:NgAction) WHERE n.status = 'Active' "
                                "RETURN n.reason AS reason, n.reason", {"c": rejected["client"]})
    assert not is_error, text
    assert len(out["rows"]) == 1 and list(out["rows"][0]) == ["reason", "n.reason"], "列の名前は、書いたとおり"
    assert _count_of(out["rows"], rejected["same"]) == 2
    is_error, text, out = _tool("MATCH (n:NgAction {ngActionId: $id}) RETURN n", {"id": rejected["keep"]})
    assert not is_error and _count_of(out["rows"], rejected["same"]) == 1, "ノードをまるごと返しても、禁忌の理由は残る"


LEAKS = [  # どれも、差し戻した禁忌（$gone）から、その操作の記録（差し戻しの理由つき）へたどる。ラベルは書いてあり、AuditLog の字は無い
    "MATCH (n:NgAction {ngActionId: $gone})<-[:AUDIT_FOR]-(a) RETURN a.reason",
    "MATCH (n:NgAction {ngActionId: $gone})<--(a) WITH a.reason AS x RETURN x",
    "MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN a",
    "MATCH p = (n:NgAction {ngActionId: $gone})<--(a) RETURN p",
    "MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN collect(a) AS xs, [x IN collect(a) | x.reason] AS rs",
    "MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN {node: a, why: a.reason} AS m",
    "MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN a.action AS action ORDER BY a.reason",
    "MATCH (n:NgAction {ngActionId: $gone})<--(a) OPTIONAL MATCH (a)-[r:ACTED_BY]->() RETURN r.reason, a.reason",
    "MATCH (n:NgAction {ngActionId: $gone}) OPTIONAL MATCH (n)<-[:NO_SUCH]-(z) RETURN z.reason",
    "MATCH (n:NgAction {ngActionId: $gone}) RETURN EXISTS { (n)<--(a) WHERE a.reason IS NOT NULL } AS e, n.reason",
]


@pytest.mark.parametrize("query", LEAKS)
def test_the_reject_reason_never_comes_back(driver, rejected, query):
    is_error, text, out = _tool(query, {"gone": rejected["gone"]})
    assert not is_error, text  # 誤りにならずに流れ、
    assert out["rows"], "たどった先に行がある"
    assert _count_of(out["rows"], rejected["same"]) == 0 and rejected["same"] not in text  # 差し戻しの理由は一度も返らない


@pytest.mark.parametrize("query, expected", [
    # 条件で当てる読み方。差し戻しの理由と同じ文を当てても、操作の記録は一つも当たらない
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) WHERE a.reason = $same RETURN count(a) AS n", 0),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) WHERE a.reason STARTS WITH '架空' RETURN count(a) AS n", 0),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) WHERE a.reason IS NOT NULL RETURN count(a) AS n", 0),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) WHERE size(a.reason) > 0 RETURN count(a) AS n", 0),
    # 禁忌そのものの理由は、条件にも使える
    ("MATCH (n:NgAction {ngActionId: $keep}) WHERE n.reason = $same RETURN count(n) AS n", 1),
])
def test_the_reject_reason_cannot_be_guessed_through_a_condition(driver, rejected, query, expected):
    params = {k: rejected[k] for k in ("gone", "keep", "same") if "$" + k in query}
    is_error, text, out = _tool(query, params)
    assert not is_error, text
    assert out["rows"] == [{"n": expected}]


def _ways_around():
    from tests.test_mcp_guard import WAYS_AROUND
    return [(q, expected) for q, expected, _ in WAYS_AROUND]


@pytest.mark.parametrize("query, expected", _ways_around())
def test_the_ways_around_are_stopped_with_a_reason(driver, rejected, query, expected):
    """止まり、頭（Error executing tool read_personal_cypher: ）の後に、その照会に決めた理由の文が続く。頭だけの文（知らない誤り）
    なら落ちる。一覧と期待値は、DB を使わない試験（tests/test_mcp_guard.py の WAYS_AROUND）と同じもの"""
    from tests.test_mcp_guard import stopped_with
    is_error, text, _ = _tool(query, {"gone": rejected["gone"]})
    assert is_error and stopped_with(text, expected), "決めた理由で止まっていない"
    assert rejected["same"] not in text


def test_the_retention_reason_is_read_even_when_a_reject_reason_is_the_same_text(driver, admin, rejected):
    """保存の判断の理由（RetentionDecision.reason）は、差し戻しの理由と一字も違わない文でも読める（台帳 G-150 (i)）。
    DB を使わない同じ形の試験は tests/test_mcp_guard.py"""
    import datetime as dt

    from nest.gate import write as gw
    done = gw.record_retention(driver, admin, rejected["client"], str(dt.date.today()), "Keep", rejected["same"],
                               "req-" + uuid.uuid4().hex)
    assert done["ok"], done["errors"]
    is_error, text, out = _tool("MATCH (d:RetentionDecision)-[:DECIDES_ON]->(c:Client {clientId: $c}) "
                                "RETURN d.reason AS reason, d.reason, d", {"c": rejected["client"]})
    assert not is_error, text
    assert [list(r) for r in out["rows"]] == [["reason", "d.reason", "d"]], "1 件。列の名前は、書いたとおり"
    assert _count_of(out["rows"], rejected["same"]) == 3  # 別名・別名なし・ノードまるごとの三つとも読める


def test_the_audit_trail_query_still_works_without_the_reason(driver, rejected):
    """操作の記録を読むスキルの照会（15）と同じ読み方は、今までどおり動く。理由だけが無い"""
    is_error, text, out = _tool("MATCH (a:AuditLog)-[:AUDIT_FOR]->(t) WHERE a.targetId IN $ids "
                                "RETURN a.action AS action, a.targetLabel AS label, a", {"ids": [rejected["gone"], rejected["r1"]]})
    assert not is_error, text
    assert sum(1 for r in out["rows"] if r["action"] == "Reject" and r["label"] in ("NgAction", "Record")) == 2
    assert all("reason" not in r["a"] and r["a"]["_labels"] == ["AuditLog"] for r in out["rows"])
    assert _count_of(out["rows"], rejected["same"]) == 0

