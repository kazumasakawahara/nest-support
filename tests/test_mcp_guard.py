"""N-22：読み取りだけの MCP の包み（DB を使わない部分）。

手本：tsunagu-net の枝 claude/tender-dijkstra-xo3wwc のコミット d8e6e2d の tests/test_mcp_resource.py（読むだけ）の例を写した。
強めたところ（2026-11-05 河原さん）：行は流しながら 500 行で止める。EXPLAIN・PROFILE つきと空も拒否。
個人の側は、実名・かな・電話・住所・生年月日を返さない（Residence.address を含む）。
DB の試験は tests/test_mcp_read_live.py（NEST_LIVE_DB=1 のときだけ）。
"""
import datetime as dt
from pathlib import Path

import pytest

from nest import canon, mcp_guard

REPO = Path(__file__).resolve().parents[1]


def _plan(*ops, children=None):
    node = None
    for op, details in reversed(ops):
        node = {"operatorType": op + "@neo4j", "args": {"Details": details},
                "children": [node] if node else list(children or [])}
    return node


READ_PLAN = _plan(("ProduceResults", "n"), ("NodeByLabelScan", "n:Record"))


class FakeSummary:
    def __init__(self, query_type, plan):
        self.query_type, self.plan = query_type, plan


class FakeDriver:
    def __init__(self, query_type, plan=READ_PLAN):
        self.query_type, self.plan, self.calls = query_type, plan, []

    def execute_query(self, query, parameters=None, **kw):
        self.calls.append((query, kw))
        return [], FakeSummary(self.query_type, self.plan), []


def _refused(driver, query="MATCH (n) RETURN n", personal=False):
    with pytest.raises(mcp_guard.NotReadOnly) as e:
        mcp_guard.check_read_only(driver, query, {}, personal=personal)
    assert all(c[0].startswith("EXPLAIN ") for c in driver.calls)  # EXPLAIN だけ。本体は流さない
    return str(e.value)


@pytest.mark.parametrize("query_type", ["w", "rw", "s"])
def test_non_read_queries_are_refused_before_running(query_type):
    _refused(FakeDriver(query_type), "CREATE INDEX x FOR (n:A) ON (n.b)")


def test_read_query_passes():
    assert mcp_guard.check_read_only(FakeDriver("r"), "MATCH (n:Record) RETURN n.quote", {}) == "MATCH (n:Record) RETURN n.quote"


@pytest.mark.parametrize("query", ["EXPLAIN MATCH (n) RETURN n", "PROFILE MATCH (n) RETURN n", "explain MATCH (n) RETURN n", "", "   ", None])
def test_prefixed_or_empty_queries_are_refused(query):
    d = FakeDriver("r")
    _refused(d, query)
    assert d.calls == []


def test_load_csv_is_refused_although_it_is_a_read():
    msg = _refused(FakeDriver("r", _plan(("ProduceResults", "r"), ("LoadCSV", "r"))))
    assert "LOAD CSV" in msg


def test_load_csv_deep_in_a_branching_plan_is_refused():
    branch = [_plan(("NodeByLabelScan", "n:Record")), _plan(("Apply", ""), ("LoadCSV", "r"))]
    _refused(FakeDriver("r", _plan(("ProduceResults", "n"), ("CartesianProduct", ""), children=branch)))


@pytest.mark.parametrize("proc", sorted(mcp_guard.ALLOWED_PROCEDURES))
def test_allowed_procedures_pass(proc):
    plan = _plan(("ProduceResults", "x"), ("ProcedureCall", "%s() :: (x :: STRING)" % proc))
    mcp_guard.check_read_only(FakeDriver("r", plan), "CALL %s()" % proc, {})


@pytest.mark.parametrize("details", [
    "db.info() :: (id :: STRING, name :: STRING, creationDate :: STRING)",
    "dbms.components() :: (name :: STRING)",
    "apoc.meta.schema() :: (value :: MAP)",
    "db.labelsX() :: (label :: STRING)",
    "db.labels",
    "",
])
def test_other_procedures_are_refused(details):
    _refused(FakeDriver("r", _plan(("ProduceResults", "x"), ("ProcedureCall", details))))


def test_allowlist_is_small_and_has_no_apoc():
    assert mcp_guard.ALLOWED_PROCEDURES == {"db.labels", "db.relationshipTypes", "db.propertyKeys"}


@pytest.mark.parametrize("plan", [None, {}, "plan", {"operatorType": ""}])
def test_unreadable_plan_is_refused(plan):
    _refused(FakeDriver("r", plan))


# --- 行は流しながら 500 行で止める ---

class _Rec:
    def __init__(self, i):
        self.i = i

    def items(self):
        return [("i", self.i)]


class _Tx:
    def __init__(self, counter):
        self.counter = counter

    def run(self, query, params=None):
        def gen():
            i = 0
            while True:  # 終わりの無い結果。全部を受け取ってから切る作りなら、ここで止まらない
                self.counter["pulled"] += 1
                yield _Rec(i)
                i += 1
        return gen()


def test_rows_stop_at_the_limit_while_streaming():
    counter = {"pulled": 0}
    rows = mcp_guard.stream_rows(_Tx(counter), "UNWIND range(1, 1000000) AS i RETURN i", {}, personal=False)
    assert len(rows) == mcp_guard.MAX_ROWS == 500
    assert counter["pulled"] == 501  # 上限の次の 1 行だけ読んで、切れたかを知る（台帳 G-87）


def test_limit_is_not_injected_into_the_query():
    src = (REPO / "nest" / "mcp_guard.py").read_text(encoding="utf-8")
    assert "LIMIT" not in src.replace("上限", "")


# --- 個人の側の伏せ字 ---

SENSITIVE = ["familyName", "givenName", "familyNameKana", "givenNameKana", "phone", "address", "birthDate"]


def test_sensitive_names_exist_in_the_canon():
    c = canon.load(REPO / "docs" / "SCHEMA.md")
    props = {p for spec in c["personal"]["nodes"].values() for p in spec["required"] + spec["optional"]}
    assert set(mcp_guard.SENSITIVE) == set(SENSITIVE)
    assert set(SENSITIVE) <= props


@pytest.mark.parametrize("query", [
    "MATCH (c:Client) RETURN c.familyName",
    "MATCH (c:Client) RETURN c.FAMILYNAME",
    "MATCH (c:Client) RETURN c.`givenNameKana`",
    "MATCH (p:Person) RETURN p.phone",
    "MATCH (r:Residence) RETURN r.address",
    "MATCH (c:Client) WHERE c.birthDate > date('2000-01-01') RETURN c.clientId",
    "MATCH (c:Client) RETURN properties(c)",
    "MATCH (c:Client) RETURN keys(c)",
    "MATCH (c:Client) RETURN c {.*}",
    "MATCH (c:Client) RETURN c { .* }",
    "MATCH (c:Client) RETURN c['family' + 'Name']",
    "MATCH (c:Client) RETURN c [$k]",
    "MATCH (c:Client) WITH c, 'x' AS k RETURN c[k]",
    "MATCH (c:Client) RETURN (c)['x']",
    # 注釈をはさんで角かっこの前を隠す（2026-11-05 自動のセキュリティ点検の指摘）
    "MATCH (c:Client) RETURN c/**/['family' + 'Name']",
    "MATCH (c:Client) RETURN c //\n['family' + 'Name']",
    "MATCH (c:Client) RETURN c.clientId // 注釈",
    "MATCH (c:Client) RETURN {a: c}['a']['family' + 'Name']",
    "MATCH (c:Client) RETURN c\t['x']",
    # 語の後ろだけが IN などに見える変数名（2 回目の自動の点検の指摘）
    "MATCH (あIN:Client) RETURN あIN['family' + 'Name']",
    "MATCH (c1IN:Client) RETURN c1IN['family' + 'Name']",
    "MATCH (c:Client) WITH c AS ｃIN RETURN ｃIN['x']",
])
def test_personal_side_refuses_sensitive_or_dynamic_access(query):
    d = FakeDriver("r")
    _refused(d, query, personal=True)
    assert d.calls == []


@pytest.mark.parametrize("query", [
    "MATCH (c:Client) RETURN c.displayCode, c.clientId",
    "RETURN [1, 2, 3][0]",
    "WITH [1, 2, 3] AS xs RETURN xs[1..2], xs[-1]",
    # 引用（quote）を自由な Cypher で読む例は、台帳 G-42 で拒否する側に移した（tests/test_mcp_personal_gate.py）
    "UNWIND [1, 2] AS i RETURN i",
    "MATCH (c:Client) WHERE c.clientId IN ['CLI-1'] RETURN c",
])
def test_personal_side_lets_ordinary_reads_through(query):
    assert mcp_guard.check_read_only(FakeDriver("r"), query, {}, personal=True) == query


def test_resource_side_does_not_apply_the_personal_masks():
    mcp_guard.check_read_only(FakeDriver("r"), "MATCH (o:Organization) RETURN o.phone, o.address", {}, personal=False)


class FakeNode(dict):
    def __init__(self, labels, props):
        super().__init__(props)
        self.labels = frozenset(labels)


def test_redaction_of_nodes_maps_and_lists():
    node = FakeNode(["Client"], {"clientId": "CLI-1", "displayCode": "C-ABCDEF", "familyName": "架空",
                                 "birthDate": dt.date(2000, 1, 1)})
    out = mcp_guard.to_plain({"c": node, "m": {"address": "架空市", "areaCode": "401307"}, "xs": [node]}, personal=True)
    assert out["c"] == {"_labels": ["Client"], "clientId": "CLI-1", "displayCode": "C-ABCDEF"}
    assert out["m"] == {"areaCode": "401307"}
    assert out["xs"][0]["_labels"] == ["Client"] and "familyName" not in out["xs"][0]


def test_exact_sensitive_values_are_masked_wherever_they_appear():
    out = mcp_guard.to_plain({"x": "架空", "q": "架空の人が言った"}, personal=True, sensitive_values={"架空"})
    assert out == {"x": mcp_guard.MASK, "q": "架空の人が言った"}  # 文の中の部分一致は伏せない。引用は read_quote でだけ返す（台帳 G-42）


def test_resource_side_returns_nodes_as_they_are():
    node = FakeNode(["Organization"], {"orgId": "ORG-1", "phone": "000"})
    assert mcp_guard.to_plain(node, personal=False) == {"_labels": ["Organization"], "orgId": "ORG-1", "phone": "000"}


def test_each_server_connects_to_its_own_side_only():
    personal = (REPO / "nest" / "mcp_personal.py").read_text(encoding="utf-8")
    resource = (REPO / "nest" / "mcp_resource.py").read_text(encoding="utf-8")
    assert 'driver("personal")' in personal and 'driver("resource")' not in personal
    # 2026-12-31（D-1）：資源の側は、印を確かめる所（nest/resource_target.py）を通して開く
    assert 'resource_target.driver()' in resource and 'driver("personal")' not in resource
    assert "personal=True" in personal


class _FiniteTx:
    def __init__(self, n):
        self.n = n

    def run(self, query, params=None):
        return (_Rec(i) for i in range(self.n))


def test_cut_rows_are_marked_truncated():
    """合流前の直し 2（2026-11-06 河原さん。台帳 G-87）：上限より多ければ truncated と上限の値を返す。行の形は変えない"""
    out = mcp_guard.stream(_Tx({"pulled": 0}), "UNWIND range(1, 1000000) AS i RETURN i", {}, personal=False)
    assert out["truncated"] is True and out["maxRows"] == mcp_guard.MAX_ROWS and len(out["rows"]) == mcp_guard.MAX_ROWS
    assert out["rows"][0] == {"i": 0}


@pytest.mark.parametrize("n", [0, 3, 500])
def test_rows_up_to_the_limit_are_not_truncated(n):
    out = mcp_guard.stream(_FiniteTx(n), "MATCH (n) RETURN n", {}, personal=False)
    assert out["truncated"] is False and len(out["rows"]) == n


# --- 差し戻しの理由（AuditLog.reason）を返さない。今の main にあった穴をふさぐ（2026-12-31 河原さん。台帳 G-149・G-150） ---

def _guarded(var):
    return "CASE WHEN %s:NgAction OR %s:RetentionDecision THEN %s.reason END" % (var, var, var)


def _passes(query):
    d = FakeDriver("r")
    out = mcp_guard.check_read_only(d, query, {}, personal=True)
    assert d.calls and d.calls[0][0] == "EXPLAIN " + out, "書き換えた後の文で、読み取りだけかを見る"
    return out


def _stopped(query):
    d = FakeDriver("r")
    reason = _refused(d, query, personal=True)
    assert d.calls == [], "流す前（EXPLAIN の前）に止める"
    return reason


@pytest.mark.parametrize("query", [
    "MATCH (c:Client) RETURN c.\\u0070hone",          # SENSITIVE の項目
    "MATCH (c:Client) RETURN c.family\\u004eame",
    "MATCH (r:Record) RETURN r.\\u0074ext",           # 記録の原文
    "MATCH (r:Record) RETURN r.\\u0071uote",          # 引用
    "MATCH (a:AuditLog) RETURN a.\\u0072eason",       # 差し戻しの理由
    "MATCH (a) RETURN a.`\\u0072eason`",
    "MATCH (c:Client) RETURN c.clientId, '\\u0041' AS x",  # 文字列の中でも止める
    "MATCH (c:Client) RETURN c.\\U00000070hone",
])
def test_unicode_escapes_are_refused_on_the_personal_side(query):
    """項目の名前を \\u で書くと、文字の並びを見る歯止めをすり抜ける（Mac の試験用の DB で、原文・引用・差し戻しの理由が返った）"""
    assert "\\u" in _stopped(query)


def test_unicode_escapes_are_left_alone_on_the_resource_side():
    mcp_guard.check_read_only(FakeDriver("r"), "MATCH (o:Organization) RETURN '\\u0041' AS x", {}, personal=False)


@pytest.mark.parametrize("query", [
    "MATCH (a:AuditLog) RETURN a{x: 1, .*}",
    "MATCH (a:AuditLog) RETURN a {.auditId, .*}",
    "MATCH (a:AuditLog) RETURN a{x: 1,\n .\n *}",
    "MATCH (a:AuditLog) RETURN `properties`(a)",
    "MATCH (a:AuditLog) RETURN `keys`(a)",
    "MATCH (a:AuditLog) RETURN `PROPERTIES` (a)",
    "MATCH (a:AuditLog) RETURN properties\n(a)",
])
def test_whole_properties_are_refused_wherever_and_however_they_are_written(query):
    _stopped(query)


@pytest.mark.parametrize("query, expected", [
    ("MATCH (n:NgAction) RETURN n.reason AS reason", "MATCH (n:NgAction) RETURN %s AS reason" % _guarded("n")),
    ("MATCH (n:NgAction) RETURN n.reason", "MATCH (n:NgAction) RETURN %s" % _guarded("n")),
    ("MATCH (d:RetentionDecision) RETURN d.reason, d.decision", "MATCH (d:RetentionDecision) RETURN %s, d.decision" % _guarded("d")),
    ("MATCH (n:NgAction) WHERE coalesce(n.reason, '') CONTAINS $s RETURN collect({action: n.action, reason: n.reason,\n status: n.status}) AS xs",
     "MATCH (n:NgAction) WHERE coalesce(%s, '') CONTAINS $s RETURN collect({action: n.action, reason: %s,\n status: n.status}) AS xs"
     % (_guarded("n"), _guarded("n"))),
    # たどった先にラベルが書かれていなくても、読む所で DB が種類を確かめる（計画の 3 の抜け道）
    ("MATCH (n:NgAction)<-[:AUDIT_FOR]-(a) RETURN a.reason", "MATCH (n:NgAction)<-[:AUDIT_FOR]-(a) RETURN %s" % _guarded("a")),
    ("MATCH (n:NgAction)<--(a) WITH a.reason AS x RETURN x", "MATCH (n:NgAction)<--(a) WITH %s AS x RETURN x" % _guarded("a")),
    ("MATCH (n:NgAction)<--(a) WHERE a.reason STARTS WITH 'あ' RETURN count(a) AS n",
     "MATCH (n:NgAction)<--(a) WHERE %s STARTS WITH 'あ' RETURN count(a) AS n" % _guarded("a")),
    ("MATCH (n:NgAction)<--(a) RETURN [x IN collect(a) | x.reason] AS xs, size(a.reason) AS s ORDER BY a.reason",
     "MATCH (n:NgAction)<--(a) RETURN [x IN collect(a) | %s] AS xs, size(%s) AS s ORDER BY %s"
     % (_guarded("x"), _guarded("a"), _guarded("a"))),
    # 文字列の中は書き換えない
    ("MATCH (n:NgAction) WHERE n.action CONTAINS 'a.reason' RETURN n.reason AS r",
     "MATCH (n:NgAction) WHERE n.action CONTAINS 'a.reason' RETURN %s AS r" % _guarded("n")),
    ("MATCH (n:NgAction) WHERE n.action = 'it\\'s a.reason' RETURN n.reason AS r",
     "MATCH (n:NgAction) WHERE n.action = 'it\\'s a.reason' RETURN %s AS r" % _guarded("n")),
])
def test_reason_is_read_only_where_the_db_confirms_the_kind(query, expected):
    assert _passes(query) == expected


@pytest.mark.parametrize("query", [
    "MATCH (c:Client) RETURN c.displayCode AS reason ORDER BY reason",   # 別名の reason は項目の読みではない
    "MATCH (a:AuditLog)-[:AUDIT_FOR]->(t) RETURN a.at AS at, a.action AS action, a.targetId AS targetId",
])
def test_queries_that_do_not_read_reason_are_not_changed(query):
    assert _passes(query) == query


@pytest.mark.parametrize("query", [
    "MATCH (a:AuditLog) RETURN a.reason",                                   # AuditLog と書いてある
    "MATCH (a:AuditLog), (n:NgAction) RETURN n.reason",
    "MATCH (a:`AuditLog`)-->(n:NgAction) RETURN n.reason",
    "MATCH (a:auditlog)-->(n:NgAction) RETURN n.reason",
    "MATCH (n:NgAction) WHERE NOT n:AuditLog RETURN n.reason",
    "MATCH (a) RETURN a.reason",                                            # ラベルが無い
    "MATCH (a) WHERE a.reason IS NOT NULL RETURN count(a) AS n",
    "MATCH (c:Client)--(a) RETURN a.reason",
    "MATCH (a) WHERE 'NgAction' IN labels(a) RETURN a.reason",              # ラベルの書き方でない
])
def test_reason_needs_a_label_and_no_audit_log_in_the_query(query):
    assert "差し戻しの理由は照会口では読めない" in _stopped(query)


@pytest.mark.parametrize("query", [
    "MATCH (n:NgAction)<--(a) RETURN a . reason",
    "MATCH (n:NgAction)<--(a) RETURN a.\nreason",
    "MATCH (n:NgAction)<--(a) RETURN a\n.reason",
    "MATCH (n:NgAction)<--(a) RETURN a.`reason`",
    "MATCH (n:NgAction)<--(`b c`) RETURN `b c`.reason",
    "MATCH (n:NgAction)<--(変数) RETURN 変数.reason",
    "MATCH (n:NgAction)<--(変a) RETURN 変a.reason",
    "MATCH (n:NgAction)<--(a) RETURN (a).reason",
    "MATCH (n:NgAction)<--(a) RETURN head(collect(a)).reason",
    "MATCH (n:NgAction)<--(a) WITH collect(a) AS xs RETURN xs[0].reason",
    "MATCH (n:NgAction)<--(a) RETURN a{.reason}",
    "MATCH (n:NgAction)<--(a) RETURN a{.auditId, .reason}",
    "MATCH (n:NgAction)<--(a) RETURN {x: a}.x.reason",
    "MATCH (n:NgAction)<--(a) WITH {x: a} AS m RETURN m.x.reason",
    "MATCH (n:NgAction)<--(a) RETURN $p.reason",
    "MATCH (n:NgAction)<--(a) RETURN a.reason.x",
])
def test_a_reason_that_cannot_be_rewritten_is_always_refused(query):
    assert "差し戻しの理由は照会口では読めない" in _stopped(query)


@pytest.mark.parametrize("query", [
    "MATCH (a {reason: '架空の理由'}) RETURN count(a) AS n",
    "MATCH (n:NgAction)<--(a {reason: '架空の理由'}) RETURN count(a) AS n",
    "MATCH (a {`reason`: '架空の理由'}) RETURN count(a) AS n",
    "MATCH (a {reason : $guess}) RETURN count(a) AS n",
    "MATCH (a {action: 'Reject', reason: '架空の理由'}) RETURN count(a) AS n",
    "MATCH (n:NgAction) RETURN {reason: 'x'} AS m",
    "MATCH (n:NgAction) RETURN {reason: n.reason + 'x'} AS m",
    "MATCH (n:NgAction) RETURN {reason: n.action} AS m",
    "MATCH (r:Record {text: '架空の文'}) RETURN count(r) AS n",
    "MATCH (r:Record {quote: $guess}) RETURN count(r) AS n",
    "MATCH (r {`text`: '架空の文'}) RETURN count(r) AS n",
    "MATCH (r:Record) RETURN {quote: 'x'} AS m",
])
def test_free_text_items_cannot_be_written_as_a_condition(query):
    """条件に書く形（{reason: '…'}）は、推測した文と同じかどうかを確かめられる。reason・text・quote を止める。
    スキルが使う、入れ物を作る形（{reason: 変数.reason}）だけを通す"""
    _stopped(query)


def test_column_names_are_given_back_as_written():
    """別名の無い RETURN n.reason は、列の名前が書き換え後の文になる。返す前に、元の書き方に戻す"""
    class Rec:
        def items(self):
            return [(_guarded("n"), "息が苦しくなる"), ("size(%s)" % _guarded("a"), None), ("action", "x")]

    class Tx:
        def run(self, query, params=None):
            return iter([Rec()])

    out = mcp_guard.stream(Tx(), "q", {}, True)
    assert out["rows"] == [{"n.reason": "息が苦しくなる", "size(a.reason)": None, "action": "x"}]
    assert list(mcp_guard.stream(Tx(), "q", {}, False)["rows"][0])[0] == _guarded("n"), "資源の側は触らない"


def test_a_returned_audit_log_loses_its_reason_and_an_ng_action_keeps_it():
    """返す値の段（ア）：差し戻しの記録から来た値だけを外す。禁忌の理由は、差し戻しの理由と一字も違わない文でも読める"""
    same = "引用と中身が合わない（架空）"
    log = FakeNode(["AuditLog"], {"auditId": "AUD-1", "action": "Reject", "reason": same})
    ng = FakeNode(["NgAction"], {"ngActionId": "NG-1", "action": "x", "reason": same})
    kept = FakeNode(["RetentionDecision"], {"retentionId": "RET-1", "reason": same})
    out = mcp_guard.to_plain({"a": log, "n": ng, "d": kept, "xs": [log, ng], "same": same}, personal=True)
    assert out["a"] == {"_labels": ["AuditLog"], "auditId": "AUD-1", "action": "Reject"}
    assert out["n"]["reason"] == same and out["d"]["reason"] == same
    assert "reason" not in out["xs"][0] and out["xs"][1]["reason"] == same
    assert out["same"] == same, "同じ文字列かどうかでは伏せない"

    class Path:
        nodes, relationships = [log, ng], []
    path = mcp_guard.to_plain(Path(), personal=True)
    assert "reason" not in path["nodes"][0] and path["nodes"][1]["reason"] == same
    assert mcp_guard.to_plain(log, personal=False)["reason"] == same, "資源の側は触らない"


def test_a_reason_read_off_a_map_gets_a_plain_refusal():
    """入れ物から読み直す形（m.reason）は、書き換えた後に DB が型の誤りで断る。DB の文をそのまま出さず、読み方を返す"""
    from neo4j.exceptions import ClientError

    class Driver(FakeDriver):
        def execute_query(self, query, parameters=None, **kw):
            self.calls.append((query, kw))
            raise ClientError("Type mismatch: expected Node but was Map 架空の DB の文")

    d = Driver("r")
    with pytest.raises(mcp_guard.NotReadOnly) as e:
        mcp_guard.check_read_only(d, "MATCH (n:NgAction) WITH {reason: n.reason} AS m RETURN m.reason", {}, personal=True)
    assert "入れ物" in str(e.value) and "架空の DB の文" not in str(e.value)
    with pytest.raises(ClientError):  # reason を読まない照会の誤りは、今までどおり
        mcp_guard.check_read_only(Driver("r"), "MATCH (n:NgAction) RETURN n.action", {}, personal=True)


# --- 照会口の道具を MCPServer を通して呼ぶ（Claude Desktop に届く文と値を見る） ---

class _ToolDb:
    """偽の個人の側。ran は、本体として流れた照会の文。rows は、返す行（列の名前は、DB が付ける名前＝流れた文の書き方）"""

    def __init__(self, rows, explain_fails=False):
        self.rows, self.ran, self.explained, self.explain_fails = rows, [], [], explain_fails

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_query(self, query, parameters=None, **kw):
        self.explained.append(query)
        if self.explain_fails:
            from neo4j.exceptions import ClientError
            raise ClientError("Type mismatch: expected Node but was Map 架空の DB の文")
        return [], FakeSummary("r", READ_PLAN), []

    def session(self, **kw):
        return self

    def execute_read(self, work):
        return work(self)

    def run(self, query, params=None, **kw):
        if query == mcp_guard.SENSITIVE_VALUES:
            return iter([{"vs": []}])
        self.ran.append(query)

        class Rec:
            def __init__(self, row):
                self.row = row

            def items(self):
                return list(self.row.items())
        return iter([Rec(r) for r in self.rows])


def _tool(monkeypatch, query, rows=(), explain_fails=False):
    import asyncio
    import json

    from mcp import Client

    from nest import connections, mcp_personal
    db = _ToolDb(list(rows), explain_fails)
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: db)
    monkeypatch.setattr(mcp_guard, "require_personal_allowed", lambda d: None)

    async def go():
        async with Client(mcp_personal.server) as client:
            result = await client.call_tool("read_personal_cypher", {"query": query})
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    is_error, text = asyncio.run(go())
    return db, is_error, text, (None if is_error else json.loads(text))


@pytest.mark.parametrize("query", [
    "MATCH (a:AuditLog) RETURN a.reason",
    "MATCH (a) RETURN a.reason",
    "MATCH (n:NgAction)<--(a) RETURN (a).reason",
    "MATCH (a {reason: '架空の理由'}) RETURN count(a) AS n",
])
def test_the_tool_tells_claude_why_the_reason_cannot_be_read(monkeypatch, query):
    db, is_error, text, _ = _tool(monkeypatch, query)
    assert is_error and "差し戻しの理由は照会口では読めない" in text and "review_proposals.py" in text
    assert db.explained == [] and db.ran == [], "DB には何も流れない"


def test_the_tool_stops_unicode_escapes_with_a_reason(monkeypatch):
    db, is_error, text, _ = _tool(monkeypatch, "MATCH (r:Record) RETURN r.\\u0074ext")
    assert is_error and "\\u" in text and db.explained == [] and db.ran == []


def test_the_tool_reads_the_ng_action_reason_and_keeps_the_column_name(monkeypatch):
    same = "引用と中身が合わない（架空）"
    log = FakeNode(["AuditLog"], {"auditId": "AUD-1", "reason": same})
    db, is_error, text, out = _tool(monkeypatch, "MATCH (n:NgAction)<-[:AUDIT_FOR]-(a) RETURN n.reason, a.reason, a",
                                    rows=[{_guarded("n"): same, _guarded("a"): None, "a": log}])
    assert not is_error, text
    assert db.ran == ["MATCH (n:NgAction)<-[:AUDIT_FOR]-(a) RETURN %s, %s, a" % (_guarded("n"), _guarded("a"))]
    assert out["rows"] == [{"n.reason": same, "a.reason": None, "a": {"_labels": ["AuditLog"], "auditId": "AUD-1"}}]


# --- 止まったときに届く文の形。DB を使う試験（tests/test_mcp_read_live.py）も、同じ一覧と同じ期待値を使う ---
# 2026-12-31 河原さん：DB が無くても確かめられる期待値は、同じ期待値を DB なしの試験でも確かめてから push する

TOOL_PREFIX = "Error executing tool read_personal_cypher: "  # 道具が決まった理由で止まったときも、届く文の頭はこの形
NO_REASON = "差し戻しの理由は照会口では読めない（職員が自由に書く文のため）。端末の道具（review_proposals.py）で見る"
NO_WHOLE = "個人の側では properties()・keys()・{.*} を使わない"
NO_ESCAPE = "個人の側では \\u（字を番号で書く書き方）を使わない"
NO_TEXT_KEY = "個人の側では text を条件に書く形（{text: …}）は使えない"
NOT_ACCEPTED = "reason を読む照会を DB が受け付けなかった"
# （照会, 頭の後に続く理由の文の始まり, DB が EXPLAIN で断る場合か）
WAYS_AROUND = [
    ("MATCH (a:AuditLog {targetId: $gone}) RETURN a.reason", NO_REASON, False),
    ("MATCH (a {targetId: $gone}) RETURN a.reason", NO_REASON, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN a.`reason`", NO_REASON, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN (a).reason", NO_REASON, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN a{.reason}", NO_REASON, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN a{x: 1, .*}", NO_WHOLE, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN `properties`(a)", NO_WHOLE, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a) RETURN a.\\u0072eason", NO_ESCAPE, False),
    ("MATCH (n:NgAction {ngActionId: $gone})<--(a {reason: '架空'}) RETURN count(a) AS n", NO_REASON + "。reason を条件に書く形", False),
    ("MATCH (r:Record {recordId: $gone}) RETURN r.\\u0074ext", NO_ESCAPE, False),
    ("MATCH (r:Record {recordId: $gone}) RETURN r.\\u0071uote", NO_ESCAPE, False),
    ("MATCH (r:Record {text: '架空'}) RETURN count(r) AS n", NO_TEXT_KEY, False),
    ("MATCH (c:Client) RETURN c.family\\u004eame", NO_ESCAPE, False),
    # 入れ物から読み直す形。書き換えた後に、DB が型の誤りで断る
    ("MATCH (n:NgAction {ngActionId: $gone}) WITH {reason: n.reason} AS m RETURN m.reason", NOT_ACCEPTED, True),
]


def stopped_with(text, expected):
    """届いた文が、頭の後に、決めた理由の文で続いているか。頭だけの文（知らない誤り）は偽"""
    return text.startswith(TOOL_PREFIX + expected) and len(text) > len(TOOL_PREFIX)


def test_the_reason_texts_are_the_ones_the_guard_says():
    assert mcp_guard.REASON_REFUSED == NO_REASON
    assert not stopped_with(TOOL_PREFIX.rstrip(": "), ""), "頭だけの文は、知らない誤り"
    assert not stopped_with("Error executing tool read_personal_cypher", NO_REASON)


@pytest.mark.parametrize("query, expected, explain_fails", WAYS_AROUND)
def test_each_way_around_is_stopped_with_its_own_reason(monkeypatch, query, expected, explain_fails):
    db, is_error, text, _ = _tool(monkeypatch, query, explain_fails=explain_fails)
    assert is_error and stopped_with(text, expected), text
    assert db.ran == [] and bool(db.explained) == explain_fails
    assert "架空の DB の文" not in text


def test_the_tool_reads_the_retention_reason_even_when_a_reject_reason_is_the_same_text(monkeypatch):
    """保存の判断の理由も、禁忌の理由と同じく読める（DB を使う試験の同じ形）"""
    same = "引用と中身が合わない（架空）"
    kept = FakeNode(["RetentionDecision"], {"retentionId": "RET-1", "decision": "Keep", "reason": same})
    query = "MATCH (d:RetentionDecision)-[:DECIDES_ON]->(c:Client {clientId: $c}) RETURN d.reason AS reason, d.reason, d"
    db, is_error, text, out = _tool(monkeypatch, query, rows=[{"reason": same, _guarded("d"): same, "d": kept}])
    assert not is_error, text
    assert db.ran == [query.replace("d.reason", _guarded("d"))]
    assert [list(r) for r in out["rows"]] == [["reason", "d.reason", "d"]]
    assert out["rows"][0]["reason"] == same and out["rows"][0]["d.reason"] == same and out["rows"][0]["d"]["reason"] == same


# --- 見えない文字（版が変わったときの備え。neo4j 5.26.32 では漏れなかった。2026-12-31 河原さん） ---

@pytest.mark.parametrize("ch", ["\u180e", "\u200b", "\ufeff", "\u00ad", "\u200d", "\u2060", "\u0000", "\u0008", "\u001f", "\u007f", "\u0085"])
@pytest.mark.parametrize("template", [
    "MATCH (n:NgAction)<--(a) RETURN a.%sreason",
    "MATCH (r:Record) RETURN r.%stext",
    "MATCH (r:Record) RETURN r.qu%sote",
    "MATCH (c:Client) RETURN c.pho%sne",
    "MATCH (a:AuditLog) RETURN a{.%s*}",
    "MATCH (a:AuditLog) RETURN properties%s(a)",
    "MATCH (c:Client) RETURN c.clientId, 'x%sy' AS s",
])
def test_invisible_characters_are_refused_on_the_personal_side(ch, template):
    assert "見えない文字" in _stopped(template % ch)


@pytest.mark.parametrize("query", [
    "MATCH (c:Client)\n\tWHERE c.status = 'Active'\r\nRETURN c.displayCode AS code",
    "MATCH (c:Client) WHERE c.status = 'Active'　RETURN c.displayCode AS 仮名",  # 全角の空白と日本語は止めない
])
def test_tabs_line_breaks_and_japanese_are_not_invisible_characters(query):
    assert _passes(query) == query


def test_invisible_characters_are_left_alone_on_the_resource_side():
    mcp_guard.check_read_only(FakeDriver("r"), "MATCH (o:Organization) RETURN '\u200b' AS x", {}, personal=False)

