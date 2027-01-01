"""正典 v0.15：書面の提供元の、原文の名前と呼び名を残す（2026-12-31 河原さん。台帳 G-155・G-156。
変更案 docs/proposals/2026-12-31-l-canon-provider-name.md）。DB を使わない。

- PROVIDED_BY に任意の項目 nameInDocument（原文に書かれた提供元の名前）と searchedName（職員が窓に打った呼び名）。作った後に変えない
- nameInDocument は、受付が原文にあることを確かめた文字と一字も違わない。searchedName は、窓で打たれて点検を通った文字（前後の空白を除く）
- 二つとも、照会口では返さない：名前が照会の文にあれば流す前に止める。線・道筋をまるごと返したときも外す。同じ文字列を伏せる方法は使わない
- 書面（ProvisionDocument）の事実の情報源は DocumentOnly。受付がほかの値を止める。今ある記録（Agency）はそのまま
- 項目の無い古い線は、一覧・show・承認で「原文の名前の記録なし」と出し、止めない
- 記録の二重登録を見分ける値（sourceHash）は、線の項目で変わらない
"""
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from nest import canon, mcp_guard, mcp_personal
from nest.gate import approve as ap
from nest.gate import intake
from nest.gate import validate as gv
from nest.gate import write as gw
from tests.test_mcp_reasons import CRASH, call, world  # noqa: F401
from tests.test_provider_choice import NAME, _b3, _proposal
from tests.test_review_provider import ADDRESS, ORG, PLACES, Places
from tests.test_review_show_content import BASE, CODE, QUOTE, REC, FakeDriver, FakeTx, _Rec, _script

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = (ROOT / "docs" / "SCHEMA.md").read_text(encoding="utf-8")
SEMANTICS = (ROOT / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
C = canon.load(ROOT / "docs" / "SCHEMA.md")
CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
STAFF = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
PROVIDER = "ORG-01HPPPPPPPPPPPPPPPPPPPPPP1"
TYPED = "しらさぎ区役所 生活保護担当"
NAMES = ("nameInDocument", "searchedName")
NOW = datetime.datetime(2026, 12, 31, 12, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=9)))


# ---- 正典 ----

def test_the_schema_is_v015_and_the_drift_is_zero():
    assert SCHEMA.splitlines()[0].startswith("# nest-support スキーマ正典 — v0.1"), "後の版（v0.16 から）でも通す（台帳 G-167）"
    assert C["version"] == "0.5", "機械が読む JSON の形の版は変えない"
    (history,) = [l for l in SCHEMA.splitlines() if l.startswith("- v0.15（2026-12-31）")]
    for word in ("G-155", "nameInDocument", "searchedName", "PROVIDED_BY", "v0.16", "ChangeProposal"):
        assert word in history, word
    assert len([l for l in SCHEMA.splitlines() if l.startswith("- v0.14（2026-11-12）")]) == 1, "前の版の履歴は残す"
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_drift.py")], capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and "ずれ 0 件" in out.stdout, out.stdout[-300:]


def test_provided_by_has_the_two_optional_items_and_they_do_not_change():
    spec = C["personal"]["relationships"]["PROVIDED_BY"]
    assert spec == {"from": ["Record"], "to": ["Organization"], "required": [], "optional": list(NAMES)}
    assert C["personal"]["immutableByRelationship"]["PROVIDED_BY"] == list(NAMES)
    assert C["personal"]["immutableByRelationship"]["RELATED_TO"] == ["certainty"], "前からある決まりはそのまま"
    (row,) = [l for l in SCHEMA.splitlines() if l.startswith("| `PROVIDED_BY` | Record → Organization |")]
    assert "`nameInDocument`" in row and "`searchedName`" in row and "✅" not in row, "どちらも任意"
    assert C["personal"]["nodes"]["Record"]["optional"] == ["aboutDate", "heardOn", "documentHash", "providerCertainty", "receivedOn"], \
        "記録（Record）の項目は足さない"
    assert C["enums"]["informantKind"] == ["Self", "Family", "Agency", "Neighbor", "DocumentOnly"], "情報源の値は足さない"


def test_section_10_says_nest_support_only_and_nothing_about_the_other_side():
    (row,) = [l for l in SCHEMA.splitlines() if l.startswith("| `PROVIDED_BY.nameInDocument`・`PROVIDED_BY.searchedName` |")]
    cells = [c.strip() for c in row.strip("|").split("|")]
    assert cells[1] == "—" and cells[2] == "nest-support だけの項目", "tsunagu-net の側の形は書かない（2026-12-31 河原さん。台帳 G-136）"


def test_semantics_has_the_meaning_and_the_rules():
    i = SEMANTICS.index("### SEM-REC-07")
    s = SEMANTICS[i:SEMANTICS.index("\n## ", i)]
    for word in ("nameInDocument", "searchedName", "照会口では返さない", "DocumentOnly", "ProvisionDocument", "一字も違わない",
                 "原文の名前の記録なし", "強さの順を付けない", "作った後に変えない", "G-155"):
        assert word in s, word


# ---- 受付：線に項目を付ける ----

def _check(searched=None, **over):
    kw = {"searched_name": searched} if searched is not None else {}
    return intake.check(dict(_proposal(**over), clientId=CLIENT), _b3(), STAFF, "req-v015", provider_org_id=PROVIDER, **kw)


def _provided(rep):
    return [r for r in rep["request"]["relationships"] if r["type"] == "PROVIDED_BY"]


def test_the_written_name_goes_on_every_provided_by_exactly_as_checked():
    rep = _check()
    assert rep["ok"], rep["errors"]
    lines = _provided(rep)
    assert len(lines) == len(_proposal()["facts"]) >= 1
    for line in lines:
        assert line["properties"] == {"nameInDocument": NAME}, "呼び名で探していなければ、searchedName は持たない"
    assert NAME in _b3(), "原文にある文字"


def test_the_typed_name_goes_on_only_when_given():
    rep = _check(searched=TYPED)
    assert rep["ok"], rep["errors"]
    for line in _provided(rep):
        assert line["properties"] == {"nameInDocument": NAME, "searchedName": TYPED}


def test_the_proposal_cannot_write_the_two_items():
    for key in NAMES:
        rep = intake.check(dict(_proposal(), clientId=CLIENT, **{key: "架空"}), _b3(), STAFF, "req-v015", provider_org_id=PROVIDER)
        assert not rep["ok"] and any(key in e for e in rep["errors"]), "案に、この二つを書く欄は無い"


def test_an_own_record_has_no_provided_by_and_takes_no_typed_name():
    own = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
           "facts": [{"quote": _proposal()["facts"][0]["quote"], "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}]}
    rep = intake.check(own, _b3(), STAFF, "req-v015")
    assert rep["ok"], rep["errors"]
    assert _provided(rep) == []
    assert not intake.check(own, _b3(), STAFF, "req-v015", searched_name=TYPED)["ok"], "自分の記録に呼び名を渡さない"


@pytest.mark.parametrize("kind", ["Self", "Family", "Agency", "Neighbor"])
def test_a_document_fact_with_another_informant_kind_stops(kind):
    p = _proposal()
    p["facts"][0]["informantKind"] = kind
    rep = intake.check(dict(p, clientId=CLIENT), _b3(), STAFF, "req-v015", provider_org_id=PROVIDER)
    assert not rep["ok"]
    assert any("書面の事実の情報源は DocumentOnly" in e for e in rep["errors"]), rep["errors"]


def test_a_document_fact_with_document_only_goes_through_and_an_own_record_keeps_agency():
    assert _check()["ok"]
    assert all(f["informantKind"] == "DocumentOnly" for f in _proposal()["facts"])


def _plan(request):
    rep = gv.validate(request)
    assert rep["ok"], rep["errors"]
    n = {"i": 0}

    def new_id(prefix):
        n["i"] += 1
        return "%s-%s" % (prefix, ("%026d" % n["i"]).replace("0", "A"))
    return gw.build_plan(rep, request, NOW, new_id, lambda: "C-ABCDEF")


def test_the_gate_takes_the_items_and_the_source_hash_does_not_change():
    with_names = _plan(_check(searched=TYPED)["request"])
    bare = _check()["request"]
    for line in bare["relationships"]:
        if line["type"] == "PROVIDED_BY":
            line["properties"] = {}
    without = _plan(bare)
    assert sorted(with_names["hashes"]) == sorted(without["hashes"]), "二重登録を見分ける値は、線の項目で変わらない"
    (line,) = [r for r in with_names["relationships"] if r["type"] == "PROVIDED_BY"][:1]
    assert line["props"]["nameInDocument"] == NAME and line["props"]["searchedName"] == TYPED


def _request(props):
    req = _check()["request"]
    for line in req["relationships"]:
        if line["type"] == "PROVIDED_BY":
            line["properties"] = dict(props)
    return req


@pytest.mark.parametrize("props, word", [({"nameInDocument": ""}, "nameInDocument"), ({"nameInDocument": 3}, "nameInDocument"),
                                         ({"searchedName": TYPED}, "nameInDocument"), ({"nameInDocument": NAME, "searchedName": " "}, "searchedName"),
                                         ({"nameInDocument": NAME, "searchedName": "あ" * 61}, "searchedName"),
                                         ({"nameInDocument": NAME, "other": "x"}, "other")])
def test_the_gate_stops_malformed_items(props, word):
    rep = gv.validate(_request(props))
    assert not rep["ok"] and any(word in e for e in rep["errors"]), rep["errors"]


def test_the_gate_still_takes_a_provided_by_without_items():
    assert gv.validate(_request({}))["ok"], "項目の無い線（端末の道具・前からある試験の依頼）は止めない"


# ---- 照会口：返さない ----

STOPPED = ["MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.nameInDocument",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.searchedName AS x",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p . nameInDocument",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.`searchedName`",
           "MATCH (:Record)-[p:PROVIDED_BY {nameInDocument: '架空市'}]->() RETURN count(p)",
           "MATCH (:Record)-[p:PROVIDED_BY]->() WHERE p.searchedName STARTS WITH 'し' RETURN count(p)",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p{.nameInDocument}",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p{.searchedName, x: 1}",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p{x: 1, .*}",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN properties(p)",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN `properties`(p)",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN keys(p)",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p['nameInDocument']",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p['name' + 'InDocument']",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p[$k]",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.\\u006eameInDocument",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.searched\\u004eame",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.NAMEINDOCUMENT",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN 'nameInDocument' AS x",
           "MATCH (:Record)-[p:PROVIDED_BY]->() RETURN p.name\u200bInDocument"]


@pytest.mark.parametrize("query", STOPPED)
def test_a_query_that_reaches_for_the_items_is_stopped_before_it_runs(query):
    with pytest.raises(mcp_guard.NotReadOnly):
        mcp_guard.check_personal_text(query)


@pytest.mark.parametrize("name", NAMES)
def test_the_reason_reaches_claude_desktop_and_says_where_to_look(world, name):  # noqa: F811
    error, text = call(mcp_personal.server, "read_personal_cypher", {"query": "MATCH ()-[p:PROVIDED_BY]->() RETURN p.%s" % name})
    assert error and text.startswith(CRASH % "read_personal_cypher" + ": "), text
    for word in (name, "照会口では返さない", "review_proposals.py"):
        assert word in text, word


class Rel:
    type, start_node = "PROVIDED_BY", object()

    def __init__(self, **props):
        self.props = props

    def items(self):
        return self.props.items()


class Node(Rel):
    labels = frozenset({"Record"})


class Trail:
    def __init__(self, nodes, relationships):
        self.nodes, self.relationships = nodes, relationships


def test_a_whole_line_or_trail_comes_back_without_the_items():
    line = Rel(nameInDocument=NAME, searchedName=TYPED, other="残る")
    assert mcp_guard.to_plain(line, True) == {"_type": "PROVIDED_BY", "other": "残る"}
    trail = Trail([Node(recordId=REC)], [line])
    plain = mcp_guard.to_plain(trail, True)
    assert plain == {"nodes": [{"_labels": ["Record"], "recordId": REC}], "relationships": [{"_type": "PROVIDED_BY", "other": "残る"}]}
    nested = mcp_guard.to_plain([{"a": line, "b": {"nameInDocument": NAME, "searchedName": TYPED, "k": 1}}], True)
    assert nested == [{"a": {"_type": "PROVIDED_BY", "other": "残る"}, "b": {"k": 1}}], "入れ物に入っていても外す"
    text = json.dumps([plain, nested], ensure_ascii=False)
    assert NAME not in text and TYPED not in text and "nameInDocument" not in text and "searchedName" not in text


def test_the_same_string_elsewhere_is_not_masked():
    """値が同じ文字列を伏せる方法は使わない（機関の名前まで伏せるため）"""
    row = mcp_guard.to_plain({"orgName": NAME, "line": Rel(nameInDocument=NAME)}, True)
    assert row == {"orgName": NAME, "line": {"_type": "PROVIDED_BY"}}
    assert set(NAMES).isdisjoint(mcp_guard.SENSITIVE), "同じ値を伏せる一覧（SENSITIVE）には入れない"
    assert mcp_guard.to_plain(Rel(nameInDocument=NAME), False) == {"_type": "PROVIDED_BY", "nameInDocument": NAME}, "資源の側の包みは変えない"


def test_the_skills_do_not_use_the_two_items():
    for path in sorted((ROOT / "claude-skills").rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for name in NAMES:
            assert name not in text, "%s が %s を照会している（照会口で止まる）" % (path.name, name)


# ---- 表示：三つの名前を並べる ----

NODE = dict(BASE, recordId=REC, kind="Document", certainty="Hearsay", providerCertainty="Confirmed", informantKind="DocumentOnly",
            quote="本人からの申請により、生活保護を開始する。")
NO_RECORD = "原文の名前の記録なし"


class Tx(FakeTx):
    """提供元の線の項目も返す偽の DB。names が None なら、項目の無い古い線"""

    def run(self, query, **params):
        if "PROVIDED_BY]->(o:Organization)" in query:
            names = getattr(self, "names", None) or {}
            return [_Rec(orgId=o, nameInDocument=names.get("nameInDocument"), searchedName=names.get("searchedName"))
                    for o in getattr(self, "providers", [])]
        return super().run(query, **params)


def _driver(names, node=NODE, rows=()):
    d = FakeDriver(node=node, rows=rows)
    d.tx = Tx(node, list(rows))
    d.tx.providers, d.tx.names = [ORG], names
    return d


def _show(names, capsys, node=NODE, target=REC):
    assert _script().main(["show", "--id", target], driver=_driver(names, node), resource_driver=Places(PLACES)) == 0
    return capsys.readouterr().out


def test_show_puts_the_three_names_in_order(capsys):
    out = _show({"nameInDocument": "架空市しらさぎ区 保護課", "searchedName": TYPED}, capsys)
    a, b, c = "  原文の提供元の名前：架空市しらさぎ区 保護課", "  職員が打った呼び名：%s" % TYPED, "  提供元（職員が選んだ機関）：架空市しらさぎ区役所"
    assert a in out and b in out and c in out
    assert out.index(a) < out.index(b) < out.index(c) < out.index("根拠 %s" % REC)
    assert NO_RECORD not in out and "違っていれば差し戻す" in out


def test_show_without_a_typed_name_has_no_typed_line(capsys):
    out = _show({"nameInDocument": NAME}, capsys)
    assert "  原文の提供元の名前：%s" % NAME in out and "職員が打った呼び名" not in out


def test_an_old_line_without_items_says_no_record_and_does_not_stop(capsys):
    out = _show(None, capsys)
    assert "  原文の提供元の名前：%s" % NO_RECORD in out and "職員が打った呼び名" not in out
    assert "提供元（職員が選んだ機関）：架空市しらさぎ区役所" in out


def test_show_of_a_fact_adds_the_names_under_the_provider_of_its_evidence(capsys):
    fact = dict(BASE, publicAssistanceId="PAS-01AAAAAAAAAAAAAAAAAAAAAAAA", type="PublicAssistance", startDate="2026-12-01")
    out = _show({"nameInDocument": "架空市しらさぎ区 保護課", "searchedName": TYPED}, capsys, node=fact, target=fact["publicAssistanceId"])
    lines = out.splitlines()
    at = next(i for i, l in enumerate(lines) if l.startswith("  根拠 %s の提供元（職員が選んだ機関）" % REC))
    assert lines[at + 1] == "  根拠 %s の書面に書かれた名前：架空市しらさぎ区 保護課／職員が打った呼び名：%s" % (REC, TYPED)
    old = _show(None, capsys, node=fact, target=fact["publicAssistanceId"]).splitlines()
    at = next(i for i, l in enumerate(old) if l.startswith("  根拠 %s の提供元（職員が選んだ機関）" % REC))
    assert old[at + 1] == "  根拠 %s の書面に書かれた名前：%s" % (REC, NO_RECORD)


def test_list_adds_the_names_to_a_document_record(capsys):
    def row(names):
        return {"label": "Record", "origin": "AiExtracted", "at": "2026-12-31", "codes": [CODE], "node": {"recordId": REC, "quote": NODE["quote"]},
                "relations": [], "providerOrgs": [ORG], **({"providerNames": [names]} if names is not None else {})}
    for names, want, unwanted in (({"nameInDocument": "架空市しらさぎ区 保護課", "searchedName": TYPED},
                                   "原文の名前「架空市しらさぎ区 保護課」  呼び名「%s」" % TYPED, NO_RECORD),
                                  ({"nameInDocument": NAME, "searchedName": None}, "原文の名前「%s」" % NAME, "呼び名"),
                                  ({"nameInDocument": None, "searchedName": None}, NO_RECORD, "呼び名"),
                                  (None, NO_RECORD, "呼び名")):
        assert _script().main(["list"], driver=_driver(None, rows=[row(names)]), resource_driver=Places(PLACES)) == 0
        (line,) = [l for l in capsys.readouterr().out.splitlines() if l.startswith(REC)]
        assert want in line and unwanted not in line, line
        assert "提供元 架空市しらさぎ区役所 生活保護担当（架空）・所在地 %s" % ADDRESS in line


def test_the_list_query_reads_the_items_of_the_line():
    query = _script().PENDING
    assert "p.nameInDocument" in query and "p.searchedName" in query and "providerNames" in query


def test_the_approval_output_carries_the_names():
    places = {ORG: {"name": "架空の役所（架空）", "location": "架空市しらさぎ区", "detail": "種類 福祉事務所"}}
    got = ap.provider_content([ORG], places, {"nameInDocument": NAME, "searchedName": TYPED})
    assert got["nameInDocument"] == NAME and got["searchedName"] == TYPED and got["nameInDocumentNote"] is None
    old = ap.provider_content([ORG], places)
    assert old["nameInDocument"] is None and old["searchedName"] is None and old["nameInDocumentNote"] == NO_RECORD
    assert "p.nameInDocument AS nameInDocument" in ap.RECORD_PROVIDERS and "p.searchedName AS searchedName" in ap.RECORD_PROVIDERS


def test_deciding_a_document_record_prints_the_names(capsys, monkeypatch):
    for cmd in ("approve", "reject"):
        monkeypatch.setattr(ap, cmd, lambda *a, **kw: {"ok": True, "shown": [QUOTE], "selfApproval": False, "relations": []})
        argv = [cmd, "--staff", "STF-" + "0" * 26, "--id", REC] + (["--reason", "提供元が違う"] if cmd == "reject" else [])
        d = _driver({"nameInDocument": "架空市しらさぎ区 保護課", "searchedName": TYPED})
        assert _script().main(argv, driver=d, resource_driver=Places(PLACES)) == 0
        out = capsys.readouterr().out
        assert "  原文の提供元の名前：架空市しらさぎ区 保護課" in out and "  職員が打った呼び名：%s" % TYPED in out, cmd


# ---- 廃棄：線ごと消える（DB を使う確かめは tests/test_purge_live.py）----

def test_the_purge_deletes_records_with_their_lines():
    from nest.gate import purge
    assert re.search(r"DETACH DELETE", purge.DELETE), "記録を、結んだ線ごと消す（線の項目も一緒に消える）"
    assert "PROVIDED_BY" in purge.PROVIDED, "消す前に、他の機関から受けた記録の件数を出す"
