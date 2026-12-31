"""E-2：別の呼び名を職員が窓に打って、提供元の候補を引き直す（2026-12-31 河原さん。台帳 G-154）。

前半（DB を使わない。いつも流す）：架空の機関の一覧（docs/fixtures/resource_kakuu.json）を、候補の照会と同じ比べ方
（全角半角をそろえ、空白を除き、名前に含まれるか）で数える。原文の名前「架空市しらさぎ区 保護課」は 0 件、
呼び名「しらさぎ区役所 生活保護担当」は 2 件。架空の機関は足していない。
後半（DB を使う）：同じ数を、MCP の道具（submit_proposal・provider_alias・choose_provider を MCPServer を通して呼ぶ）と、
架空の資源の DB（127.0.0.1:34687）で確かめ、書き込みが終わるところまで通す。個人の側は試験用の DB（36687）だけ。
流すのは NEST_LIVE_DB=1 と NEST_FICTIONAL_RESOURCE_DB=1 の両方があるときだけ。窓は偽の窓（本物の窓は出さない）。
出力は件数だけ。
"""
import json
import os
import re
import unicodedata
from pathlib import Path

import pytest

from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_provider_choice import NAME, _b3, _proposal

REPO = Path(__file__).resolve().parent.parent
DOC_NAME = "架空市しらさぎ区 保護課"       # 原文に書かれた提供元の名前（架空）。資源の側には、この名前の機関が無い
ALIAS = "しらさぎ区役所 生活保護担当"      # 職員が窓に打つ呼び名（架空）
WANT = {DOC_NAME: 0, ALIAS: 2}
live = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1" or os.environ.get("NEST_FICTIONAL_RESOURCE_DB") != "1",
                          reason="NEST_LIVE_DB=1 と NEST_FICTIONAL_RESOURCE_DB=1 の両方があるときだけ（架空の資源の DB 127.0.0.1:34687 を使う）")


def _document():
    """B-3 の書面の、提供元の名前だけを替えたもの（架空）"""
    return _b3().replace(NAME, DOC_NAME)


def _key(name):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))


# ---- 前半：DB を使わない ----

def test_the_fixture_gives_none_for_the_written_name_and_two_for_the_alias():
    from nest import org_candidates
    orgs = json.loads((REPO / "docs" / "fixtures" / "resource_kakuu.json").read_text(encoding="utf-8"))["organizations"]
    assert len(orgs) == 4, "架空の機関は足していない"
    for name, want in WANT.items():
        assert org_candidates._key(name) == _key(name), "照会と同じ比べ方"
        found = sum(1 for o in orgs if _key(name) in _key(o["name"]))
        assert found == want, "候補の数が合わない（%d 件。期待 %d 件）" % (found, want)
    for word in ("normalize(o.name, NFKC)", "own CONTAINS $name"):
        assert word in org_candidates.INVOLVEMENT_SEARCH, "照会の比べ方が変わったら、この試験の数え方も見直す"


def test_the_document_carries_the_written_name_and_not_the_alias():
    from nest.gate import provider_choice
    text = _document()
    assert DOC_NAME in text and ALIAS not in text and NAME not in text
    assert provider_choice.alias_problem(ALIAS, DOC_NAME) is None, "呼び名は、原文の名前と別の名前として通る"


# ---- 後半：MCP の道具と、架空の資源の DB ----

def _call(name, args):
    import asyncio

    from mcp import Client

    from nest import mcp_gate

    async def go():
        async with Client(mcp_gate.server) as client:
            result = await client.call_tool(name, args)
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    is_error, text = asyncio.run(go())
    assert not is_error, "道具が誤りで終わった"
    return text, json.loads(text)


@pytest.fixture
def fictional(monkeypatch):
    from tests import doc_commands
    tool = doc_commands.load("load_fictional_resource.py")
    with tool.open_driver() as d:  # 何度流しても同じ中身（消す処理は無い）
        tool.load(d, tool.URI, tool.read_fixture())
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")


@live
def test_the_written_name_finds_none_and_the_typed_alias_finds_two_and_the_write_completes(driver, setup, fictional):  # noqa: F811
    from nest import connections
    from nest.gate import provider_choice
    from tests.test_window import WRITE, chosen_in_the_window
    assert connections.uri("personal") == "bolt://127.0.0.1:36687" and connections.uri("resource") == "bolt://127.0.0.1:34687"
    before = _pending(driver)
    text, out = _call("submit_proposal", {"code": setup["code"], "original": _document(), "proposal": _proposal(providerName=DOC_NAME)})
    assert not out["ok"] and out["stage"] == "choice" and "providerChoice" not in out, "原文の名前では 0 件"
    assert sum(1 for e in out["errors"] if "候補が無い" in e) == 1 and _pending(driver) == before
    token = out["providerAlias"]["aliasToken"]
    with chosen_in_the_window(replies=[(0, "TEXT:%s\n" % ALIAS, "")]) as screen:  # 職員が、偽の窓に呼び名を打つ
        text, out = _call("provider_alias", {"code": setup["code"], "alias_token": token})
    assert len(screen.calls) == 1
    assert out["providerChoice"]["candidateCount"] == 2, "呼び名では 2 件（%d 件）" % out["providerChoice"]["candidateCount"]
    assert text.count(ALIAS) == 0 and text.count("生活保護担当") == 0, "呼び名も候補の中身も返らない"
    assert _pending(driver) == before
    token = out["providerChoice"]["choiceToken"]
    candidates = provider_choice.STORE[token]["candidates"]
    assert len(candidates) == 2 and sum(1 for c in candidates if c["selectable"]) == 2
    with chosen_in_the_window(replies=[(0, "PICK:1. 行\n", ""), WRITE]) as screen:
        text, out = _call("choose_provider", {"code": setup["code"], "choice_token": token})
    assert out["ok"], "書き込みが終わるところまで（止まった段：%s）" % out.get("stage")
    assert len(screen.calls) == 2 and sum(1 for c in screen.calls if DOC_NAME in c[4] and ALIAS in c[4]) == 2, "窓には、原文の名前と呼び名の両方"
    assert _pending(driver) > before
    linked = _q(driver, "MATCH (:Record)-[:PROVIDED_BY]->(o:Organization {orgId: $id}) RETURN count(*) AS n", id=candidates[0]["orgId"])[0]["n"]
    assert linked >= 1
    kept = _q(driver, "MATCH (n) WHERE any(k IN keys(n) WHERE toStringOrNull(n[k]) CONTAINS $alias AND NOT toStringOrNull(n[k]) CONTAINS $full) "
                      "RETURN count(n) AS n", alias=ALIAS, full=NAME)[0]["n"]
    assert kept == 0, "呼び名は、ノードの項目には入れない（%d 件）" % kept
    # 正典 v0.15：提供元の線に、原文の名前と、職員が窓に打った呼び名が入る（書き込みが終わったところを数える）
    on_line = _q(driver, "MATCH (:Record)-[p:PROVIDED_BY]->(:Organization {orgId: $id}) "
                         "WHERE p.nameInDocument = $doc AND p.searchedName = $alias RETURN count(p) AS n",
                 id=candidates[0]["orgId"], doc=DOC_NAME, alias=ALIAS)[0]["n"]
    assert on_line >= 1, "線に、原文の名前と呼び名が入っていない（%d 件）" % on_line
    # 照会口では返らない（線・道筋・入れ物のどれで返しても）。名前を書いた照会は、流す前に止まる
    from nest import mcp_personal
    from tests.test_mcp_reasons import call

    def read(query):
        return call(mcp_personal.server, "read_personal_cypher", {"query": query, "params": {"id": candidates[0]["orgId"]}})

    for query in ("MATCH (:Record)-[p:PROVIDED_BY]->(:Organization {orgId: $id}) RETURN p",
                  "MATCH path = (:Record)-[:PROVIDED_BY]->(:Organization {orgId: $id}) RETURN path",
                  "MATCH (:Record)-[p:PROVIDED_BY]->(:Organization {orgId: $id}) RETURN collect(p) AS lines, [p] AS one, {line: p} AS box"):
        is_error, body = read(query)
        assert not is_error, "線をまるごと返す照会は流れる（止まった）"
        assert body.count(ALIAS) == 0 and body.count(DOC_NAME) == 0 and body.count("searchedName") == 0 and body.count("nameInDocument") == 0, \
            "照会口の返事に、線の項目が出ている"
    for query in ("MATCH ()-[p:PROVIDED_BY]->() RETURN p.searchedName", "MATCH ()-[p:PROVIDED_BY]->() RETURN p.`nameInDocument`",
                  "MATCH ()-[p:PROVIDED_BY]->() RETURN p.\\u0073earchedName", "MATCH ()-[p:PROVIDED_BY]->() RETURN p{x: 1, .*}",
                  "MATCH ()-[p:PROVIDED_BY]->() RETURN `properties`(p)", "MATCH ()-[p:PROVIDED_BY {searchedName: 'x'}]->() RETURN count(p)"):
        is_error, body = read(query)
        assert is_error and body.count(ALIAS) == 0 and body.count(DOC_NAME) == 0, "名前を書いた照会・まるごと取り出す照会は止まる"
