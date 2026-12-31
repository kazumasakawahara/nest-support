"""手元で機関を結ぶ道具（scripts/pseudonymize.py の org。2026-12-23 河原さん。台帳 G-119）。DB を使わない。

仮名の文では事業所の名が「施設A」のような置き換えになり、書き込み受付は候補を出せない。職員が手元のターミナルで、
対応表の元の名前から候補を引き、選んだ機関を未確定の関わりに結ぶ。人物・事業所はすべて架空。

- 引用にあるのは置き換え、候補を引くのは対応表の元の名前。二つを分けて渡せるのは手元の道具だけ（MCP は今までどおり）
- 元の名前は、ゲートに渡る依頼にも、止まったときの文にも出ない
- 選ぶのは職員。候補が一件でも自動で結ばない。未確定で、機関の無い、その本人の関わりだけに結ぶ
"""
import importlib.util
import inspect
import json
from pathlib import Path

import pytest

from nest import org_candidates
from nest.gate import org_link
from nest.gate import write as gw

REPO = Path(__file__).resolve().parents[1]
STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
CODE = "C-ZZZZZZ"
INV = "INV-01AAAAAAAAAAAAAAAAAAAAAAAA"
INV2 = "INV-01BBBBBBBBBBBBBBBBBBBBBBBB"
ORG = "ORG-01AAAAAAAAAAAAAAAAAAAAAAAA"
ORG2 = "ORG-01BBBBBBBBBBBBBBBBBBBBBBBB"
REAL = "つばさ工房わかば"
REAL2 = "ひなた相談室みどり"
TABLE = {"version": 1, "people": {}, "shared": [], "facilities": {REAL: "施設A", REAL2: "相談支援事業所A", "わかば": "施設B"}}
QUOTE = "日中は施設Aに通う。生活支援員から電話で聞いた。"
FACTS = {"status": "Pending", "mine": True, "quotes": [QUOTE], "orgs": 0, "kind": "ServiceProvision", "service": "生活介護"}


def _cands(name):
    hit = {REAL: [(ORG, "つばさ工房わかば（架空）")], "わかば": [(ORG, "つばさ工房わかば（架空）")], REAL2: [(ORG2, "ひなた相談室みどり（架空）")]}
    return {"query": name, "truncated": False,
            "candidates": [{"orgId": o, "name": n, "kind": "DisabilityServiceOffice", "matchedBy": "name", "areas": ["架空市"],
                            "serviceTypes": ["生活介護"]} for o, n in hit.get(name, [])]}


class NoDB:
    def __getattr__(self, name):
        raise AssertionError("DB に触れた")


@pytest.fixture
def tool(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("pseudonymize_org", REPO / "scripts" / "pseudonymize.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "PRIVATE", tmp_path / "private")
    (tmp_path / "private" / CODE).mkdir(parents=True)
    (tmp_path / "private" / CODE / "table.json").write_text(json.dumps(TABLE, ensure_ascii=False), encoding="utf-8")
    m.sent, m.asked, m.facts = [], [], dict(FACTS)
    monkeypatch.setattr(org_link, "_facts", lambda driver, code, inv: m.facts)
    monkeypatch.setattr(org_link, "unlinked", lambda driver, code: [
        {"id": INV, "kind": "ServiceProvision", "service": "生活介護", "quotes": [QUOTE]},
        {"id": INV2, "kind": "Medical", "service": None, "quotes": ["月に一度、通院している。"]}])
    monkeypatch.setattr(org_candidates, "for_involvement", lambda driver, name, **kw: m.asked.append(name) or _cands(name))
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: m.sent.append(req) or {"ok": True, "errors": [], "ids": {}})
    m.run = lambda *args: m.main(["org", "--code", CODE, *args], driver=object(), resource_driver=object())
    return m


# ---- 一覧・候補・結ぶ ----

def test_the_list_shows_the_unlinked_involvements_that_quote_a_replaced_name(tool, capsys):
    assert tool.run() == 0
    out = capsys.readouterr().out
    assert INV in out and "施設A" in out and INV2 not in out
    assert "置き換えた名前の無い" in out and "1 件" in out
    assert REAL not in out and not tool.asked and not tool.sent


def test_the_candidates_are_looked_up_by_the_original_name_and_nothing_is_written(tool, capsys):
    assert tool.run("--id", INV) == 0
    out = capsys.readouterr().out
    assert tool.asked == [REAL]
    assert "Claude に貼らない" in out and "1. " in out and ORG in out and "架空市" in out and "生活介護" in out
    assert QUOTE in out and "ServiceProvision" in out  # どの関わりかを、種類と引用（仮名の文）で確かめられる
    assert not tool.sent  # 候補が一件でも、自動で結ばない


def test_the_chosen_org_is_linked_through_the_gate(tool, capsys):
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG) == 0
    (req,) = tool.sent
    assert req["actorStaffId"] == STAFF
    assert [n["properties"] for n in req["nodes"]] == [{"orgId": ORG}]
    assert [(r["type"], r["to"]) for r in req["relationships"]] == [("HAS_INVOLVEMENT", {"label": "Involvement", "id": INV})]
    out = capsys.readouterr().out
    assert "結んだ" in out and "未確定" in out and "Claude に貼らない" in out


def test_either_spelling_of_the_same_office_links_it(tool):
    """同じ事業所の正式な名と呼び名は、別の置き換えになりうる。どちらからでも結べる"""
    tool.facts["quotes"] = ["施設Bの職員と話した。"]
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG) == 0
    assert tool.asked[0] == "わかば" and len(tool.sent) == 1


def test_a_longer_kind_is_not_read_as_a_shorter_one(tool, capsys):
    """「相談支援事業所A」を「事業所A」と読まない"""
    tool.facts["quotes"] = ["相談支援事業所Aの相談員が計画を作る。"]
    table = dict(TABLE, facilities=dict(TABLE["facilities"], あおぞら作業="事業所A"))
    (tool.PRIVATE / CODE / "table.json").write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
    assert tool.run("--id", INV) == 0
    assert tool.asked == [REAL2]


def test_two_replaced_names_in_one_quote_need_the_label(tool, capsys):
    """一つの引用に施設が二つあると、どちらの関わりか道具には分からない。職員が置き換えた名前で指す"""
    tool.facts["quotes"] = ["月曜は施設A、水曜は相談支援事業所Aに通う。"]
    assert tool.run("--id", INV) == 0
    out = capsys.readouterr().out
    assert "--label" in out and ORG in out and ORG2 in out
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG) == 1
    assert "--label" in capsys.readouterr().out and not tool.sent
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG2, "--label", "施設A") == 1  # 指した名前の候補に無い
    assert "候補に無い" in capsys.readouterr().out and not tool.sent
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG, "--label", "施設C") == 1  # 引用に無い名前
    assert not tool.sent
    capsys.readouterr()
    tool.asked.clear()
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG, "--label", "施設A") == 0
    assert tool.asked[0] == REAL and REAL2 not in tool.asked and len(tool.sent) == 1


def test_a_name_too_short_to_look_up_does_not_block_the_other(tool, capsys, monkeypatch):
    def lookup(driver, name, **kw):
        if name == REAL2:
            raise ValueError("名前が短すぎる")
        return _cands(name)
    monkeypatch.setattr(org_candidates, "for_involvement", lookup)
    tool.facts["quotes"] = ["月曜は施設A、水曜は相談支援事業所Aに通う。"]
    assert tool.run("--id", INV) == 0
    out = capsys.readouterr().out
    assert ORG in out and "短すぎ" in out
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG, "--label", "施設A") == 0


def test_a_replaced_name_is_found_next_to_a_space(tool):
    tool.facts["quotes"] = ["施設A B棟に通う。"]
    assert tool.run("--id", INV) == 0 and tool.asked == [REAL]


def test_a_label_without_a_letter_is_not_matched_to_an_ordinary_word(tool, capsys):
    """27 か所目からの置き換えは英字が無く、「入所施設」のような普通の語と区別できない。結ばずに止める"""
    table = dict(TABLE, facilities=dict(TABLE["facilities"], あおぞら="施設"))
    (tool.PRIVATE / CODE / "table.json").write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
    tool.facts["quotes"] = ["入所施設を探している。"]
    assert tool.run("--id", INV) == 1
    assert "置き換えた名前" in capsys.readouterr().out and not tool.asked


def test_without_a_table_it_stops(tool, capsys):
    (tool.PRIVATE / CODE / "table.json").unlink()
    for args in ((), ("--id", INV)):
        assert tool.run(*args) == 1
        assert "対応表が無い" in capsys.readouterr().out


def test_a_truncated_candidate_list_says_so(tool, capsys, monkeypatch):
    monkeypatch.setattr(org_candidates, "for_involvement", lambda driver, name, **kw: dict(_cands(name), truncated=True))
    assert tool.run("--id", INV) == 0
    assert "この一覧に無いものは" in capsys.readouterr().out


def test_the_list_query_counts_an_involvement_of_a_family_member():
    """本人以外の人（母など）の関わりも、根拠の記録が本人のものなら一覧に入る（結ぶ側の決まりと同じ）"""
    q = org_link.UNLINKED
    assert "CONCERNS" in q and "EVIDENCED_BY" in q and "ABOUT" in q and q.count("displayCode: $code") == 2


# ---- 止める。何も書かない。元の名前を出さない ----

@pytest.mark.parametrize("change, words", [
    ({"quotes": ["日中は施設Cに通う。"]}, ("置き換えた名前",)),          # 表に無い置き換え
    ({"quotes": ["日中は通所先に通う。"]}, ("置き換えた名前",)),          # 引用に無い置き換え
    ({"mine": False}, ("本人のものでない",)),                              # 別の本人の関わり
    ({"status": "Active"}, ("未確定でない",)),                             # 確定済みの関わり
    ({"orgs": 1}, ("すでに機関",)),                                        # すでに機関がある関わり
    ({"status": None}, ("無い",)),                                         # 関わりが無い
])
def test_it_stops_and_writes_nothing(tool, capsys, change, words):
    tool.facts.update(change)
    for args in (("--id", INV), ("--id", INV, "--staff", STAFF, "--org", ORG)):
        assert tool.run(*args) == 1
        out = capsys.readouterr().out
        assert "止めた" in out and all(w in out for w in words), out
        assert REAL not in out and "わかば" not in out
    assert not tool.sent and not tool.asked  # 止まる関わりでは、候補も引かない


def test_an_org_outside_the_candidates_stops(tool, capsys):
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG2) == 1
    out = capsys.readouterr().out
    assert "候補に無い" in out and REAL not in out and not tool.sent


@pytest.mark.parametrize("args", [("--id", INV, "--org", ORG), ("--id", INV, "--staff", "STF-x", "--org", ORG),
                                  ("--id", "INV-x"), ("--id", INV, "--staff", STAFF, "--org", "ORG-x"), ("--staff", STAFF, "--org", ORG)])
def test_malformed_arguments_stop_before_the_db(tool, capsys, args):
    assert tool.main(["org", "--code", CODE, *args], driver=NoDB(), resource_driver=NoDB()) == 1
    assert "止めた" in capsys.readouterr().out and not tool.sent


def test_a_gate_refusal_is_shown_without_the_original_name(tool, capsys, monkeypatch):
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: {"ok": False, "errors": ["職員が見つからない（試験）"]})
    assert tool.run("--id", INV, "--staff", STAFF, "--org", ORG) == 1
    out = capsys.readouterr().out
    assert "職員が見つからない" in out and REAL not in out


def test_the_original_name_never_reaches_the_gate_or_the_stop_messages(tool, capsys):
    tool.run("--id", INV, "--staff", STAFF, "--org", ORG)
    capsys.readouterr()
    tool.run("--id", INV, "--staff", STAFF, "--org", ORG2)
    stopped = capsys.readouterr().out
    assert "止めた" in stopped
    for name in TABLE["facilities"]:
        assert name not in json.dumps(tool.sent, ensure_ascii=False) and name not in stopped
    assert "つばさ" not in json.dumps(tool.sent, ensure_ascii=False)


def test_the_tool_has_no_argument_for_the_original_name(tool):
    """元の名前は表から引く。職員が引数で打たない（打ち間違いと、端末の履歴）"""
    a = tool.parse(["org", "--code", CODE, "--id", INV, "--staff", STAFF, "--org", ORG])
    keys = {"cmd", "code", "id", "staff", "org", "label"}  # label は置き換えた名前（施設A）。元の名前ではない
    assert set(vars(a)) == keys


# ---- ゲートの側：名前を二つに分けられるのは手元の道具だけ ----

def test_link_checks_the_quote_with_one_name_and_looks_up_with_the_other(monkeypatch):
    sent, asked = [], []
    monkeypatch.setattr(org_link, "_facts", lambda driver, code, inv: FACTS)
    monkeypatch.setattr(org_candidates, "for_involvement", lambda driver, name, **kw: asked.append(name) or _cands(name))
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: sent.append(req) or {"ok": True, "errors": [], "ids": {}})
    out = org_link.link(None, None, STAFF, CODE, INV, "施設A", ORG, lookup_name=REAL)
    assert out["ok"] and asked == [REAL] and len(sent) == 1 and sent[0]["requestId"].startswith("req-link-org-")
    bad = org_link.link(None, None, STAFF, CODE, INV, "施設C", ORG, lookup_name=REAL)  # 引用に無い置き換え
    assert not bad["ok"] and len(sent) == 1 and REAL not in "".join(bad["errors"])
    bad = org_link.link(None, None, STAFF, CODE, INV, "施設A", ORG2, lookup_name=REAL)
    assert not bad["ok"] and len(sent) == 1 and REAL not in "".join(bad["errors"])


def test_the_mcp_tool_cannot_look_up_by_a_name_that_is_not_in_the_quote(monkeypatch):
    """MCP の道具は、引用に無い名前で候補を引けない（lookup_name を渡す道が無い）。
    2026-12-30：link_organization は候補の印を受ける形になった（台帳 G-133 の B）。候補を引くところ（organization_candidates）で止まる"""
    from nest import mcp_gate
    assert "lookup_name" not in inspect.signature(mcp_gate.link_organization).parameters
    assert list(inspect.signature(mcp_gate._candidates).parameters) == ["driver", "resource_driver", "code", "involvement_id", "org_name"]
    for p in (REPO / "nest").glob("mcp_*.py"):
        assert "lookup_name" not in p.read_text(encoding="utf-8"), p
    sent = []
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setattr(mcp_gate.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setattr(org_link, "_facts", lambda driver, code, inv: FACTS)
    monkeypatch.setattr(org_candidates, "for_involvement", lambda driver, name, **kw: _cands(name))
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: sent.append(req) or {"ok": True, "errors": [], "ids": {}})
    out = mcp_gate._candidates(None, None, CODE, INV, REAL)  # 元の名前を当てても、引用に無いので候補を引けない
    assert not out["ok"] and any("引用に無い" in e for e in out["errors"]) and not sent
    out = mcp_gate._candidates(None, None, CODE, INV, "施設A")  # 置き換えは引用にあるが、その名前の候補は無い。印が出ない
    assert out["ok"] and out["candidateCount"] == 0 and out["choiceToken"] is None and not sent
    from nest.gate import window
    from tests.test_window import Screen
    screen = Screen()
    monkeypatch.setattr(window, "_real", screen)
    out = mcp_gate._link(None, None, CODE, INV, "印では無い文字")  # 2026-12-31：選んだ機関は引数で受けない（案 B）
    assert not out["ok"] and not sent, "印が無ければ結べない"
    assert screen.calls == [], "正しい印が無いときは、窓を一度も出さない"
    from nest.gate import choice  # 2026-12-31 河原さん（台帳 G-152）：受付が二組動いていると起こりうることと、やり直し方を返す
    assert any(choice.TWO_GATES in e and "organization_candidates で候補を引き直す" in e for e in out["errors"])


def test_only_the_local_tool_reads_the_table():
    for p in [*(REPO / "nest").rglob("*.py"), *(REPO / "claude-skills").glob("*/SKILL.md")]:
        t = p.read_text(encoding="utf-8")
        assert "nest-private" not in t and "table.json" not in t, p
