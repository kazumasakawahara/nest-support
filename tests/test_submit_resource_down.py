"""資源の DB が起きていないときの書き込み受付（2026-12-31 河原さん。台帳 G-139。G-138 (g) を改めた）。DB を使わない。

026ed37 は、向き先が公開（既定）で資源の DB（38687）が起きていないとき、機関の名前の無い自分の記録まで断った
（main は未確定で入る）。「何も設定しなければ今と同じ動き」に反していた。見落としたのは、内側の `_submit` だけを試していたため。
ここは、公開している道具 `submit_proposal` そのものを、偽の接続で通す。

| 向き先 | 案 | 資源の側 | 動き |
| 公開 | 自分の記録。機関の名前なし | 開かない（開いた回数 0） | 待たずに入る |
| 公開 | 自分の記録。機関の名前あり | つながらない | main と同じく未確定で入れ、orgChoices に「候補を引けなかった」 |
| 公開 | 他の機関の書面 | つながらない | 何も書かずに止まる。理由は「資源の DB が起きていない。管理者が起動する」 |
| 公開 | 資源の側を使う案 | 架空の印がある | 書く前に止まる（今のとおり） |
| 架空 | どの案でも | 印を読めない | 止まる（今のとおり。機関の名前の有無にかかわらない） |

つながらないこと（Unreachable）と、印が合わないこと（Stop）は、別の理由として扱う。
向き先が公開のときの案内に「公開に戻すには」を出さない。
"""
import pytest

from nest import connections, db_marks, egress, mcp_gate, org_candidates, resource_target as rt
from nest.gate import write as gw

STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
CLIENT = "CLI-01BBBBBBBBBBBBBBBBBBBBBBBB"
CODE = "C-ZZZZZZ"
QUOTE = "通っている「つばさ」の生活支援員から電話で聞き取った。"
ORIGINAL = "架空の面接記録（例）\n2026-11-05 電話\n" + QUOTE + "\n"
FACT = {"quote": QUOTE, "recordKind": "Interview", "certainty": "Unspecified", "informantKind": "Agency"}
PLAIN = {"documentKind": "OwnCaseRecord", "facts": [FACT]}
NAMED = dict(PLAIN, involvements=[{"quote": QUOTE, "kind": "ServiceProvision", "orgName": "つばさ"}])
UNNAMED_INVOLVEMENT = dict(PLAIN, involvements=[{"quote": QUOTE, "kind": "ServiceProvision"}])
DOCUMENT = {"documentKind": "ProvisionDocument", "providerName": "つばさ", "facts": [FACT]}


class Down(Exception):
    """偽の「つながらない」。neo4j の ServiceUnavailable の代わり"""


class Personal:
    """個人の側の偽の接続。架空の印がある。仮名から本人を引ける"""

    def __init__(self, fictional=True):
        self.fictional = fictional

    def execute_query(self, query, params=None, **kw):
        if query == db_marks.MARKS:
            return [{"fictional": self.fictional, "real": False}], None, None
        if "NestLiveProbe" in query:
            return [{"marked": self.fictional}], None, None
        if "displayCode" in query:
            return [{"id": CLIENT}], None, None
        return [], None, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Resource:
    """資源の側の偽の接続。down なら、どの照会もつながらない。照会の回数を数える"""

    def __init__(self, down=False, marked=False):
        self.down, self.marked, self.queries = down, marked, 0

    def execute_query(self, query, params=None, **kw):
        self.queries += 1
        if self.down:
            raise Down("つながらない（試験）")
        if query == db_marks.RESOURCE_MARK:
            return [{"marked": self.marked}], None, None
        return [], None, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def world(monkeypatch):
    """偽の接続と偽のゲート。opened は開いた回数、sent はゲートに届いた依頼"""
    state = {"opened": {"personal": 0, "resource": 0}, "sent": [], "resource": Resource(), "personal": Personal()}

    def fake_driver(side):
        state["opened"][side] += 1
        return state[side]

    def fake_submit(req, driver, **kw):
        state["sent"].append(req)
        return {"ok": True, "errors": [], "ids": {n["ref"]: "%s-X" % n["ref"] for n in req["nodes"]}}
    monkeypatch.setattr(connections, "driver", fake_driver)
    monkeypatch.setattr(gw, "submit", fake_submit)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return state


# ---- 向き先が公開（既定）----

@pytest.mark.parametrize("proposal", [PLAIN, UNNAMED_INVOLVEMENT], ids=["関わりなし", "機関の名前の無い関わり"])
def test_an_own_record_without_an_org_name_never_opens_the_resource_side(world, proposal):
    world["resource"] = Resource(down=True)
    out = mcp_gate.submit_proposal(CODE, ORIGINAL, proposal)
    assert out["ok"] and out["pending"] >= 1 and len(world["sent"]) == 1
    assert world["opened"]["resource"] == 0 and world["resource"].queries == 0, "資源の側を開かない（待たない）"
    assert out["orgChoices"] == []


def test_an_own_record_without_an_org_name_goes_in_even_if_the_public_db_has_the_fictional_mark(world):
    world["resource"] = Resource(marked=True)  # 資源の側を使わない案は、資源の側を見ない
    out = mcp_gate.submit_proposal(CODE, ORIGINAL, PLAIN)
    assert out["ok"] and world["opened"]["resource"] == 0


def test_an_own_record_with_an_org_name_goes_in_as_pending_when_the_resource_side_is_down(world):
    world["resource"] = Resource(down=True)
    out = mcp_gate.submit_proposal(CODE, ORIGINAL, NAMED)
    assert out["ok"] and out["pending"] >= 1 and len(world["sent"]) == 1, "main と同じく、記録は未確定で入る"
    (choice,) = out["orgChoices"]
    assert choice["candidateCount"] == 0 and choice["choiceToken"] is None
    assert "候補を引けなかった" in choice["note"] and "機関未確定" in choice["note"] and "Down" in choice["note"]
    assert world["resource"].queries == 1, "つながらないと分かった後に、もう一度待たない"


def test_an_own_record_with_an_org_name_gets_candidates_when_the_resource_side_is_up(world, monkeypatch):
    seen = []
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda driver, name, **kw: seen.append(driver) or {"query": name, "candidates": [], "truncated": False})
    out = mcp_gate.submit_proposal(CODE, ORIGINAL, NAMED)
    assert out["ok"] and seen == [world["resource"]] and world["opened"]["resource"] == 1
    assert "候補が無い" in out["orgChoices"][0]["note"]


def test_a_document_stops_with_the_reason_when_the_resource_side_is_down(world):
    world["resource"] = Resource(down=True)
    with pytest.raises(rt.Unreachable) as e:
        mcp_gate.submit_proposal(CODE, ORIGINAL, DOCUMENT)
    text = str(e.value)
    assert "資源の DB が起きていない" in text and "管理者が起動する" in text
    assert "公開に戻すには" not in text and "desktop_config.py public" not in text
    assert world["sent"] == [], "何も書かない"


@pytest.mark.parametrize("proposal", [NAMED, DOCUMENT], ids=["機関の名前のある自分の記録", "書面"])
def test_a_proposal_that_uses_the_resource_side_stops_before_writing_when_the_public_db_has_the_fictional_mark(world, proposal):
    world["resource"] = Resource(marked=True)
    with pytest.raises(rt.Stop) as e:
        mcp_gate.submit_proposal(CODE, ORIGINAL, proposal)
    assert not isinstance(e.value, rt.Unreachable), "印が合わないことは、つながらないこととは別の理由"
    assert "架空の印" in str(e.value) and "公開に戻すには" not in str(e.value)
    assert world["sent"] == [] and world["resource"].queries == 1


# ---- 向き先が架空 ----

@pytest.mark.parametrize("proposal", [PLAIN, NAMED, DOCUMENT], ids=["機関の名前なし", "機関の名前あり", "書面"])
def test_with_the_fictional_target_an_unreadable_mark_stops_whatever_the_proposal(world, monkeypatch, proposal):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    world["resource"] = Resource(down=True)
    with pytest.raises(rt.Unreachable) as e:
        mcp_gate.submit_proposal(CODE, ORIGINAL, proposal)
    assert "公開に戻すには" in str(e.value), "向き先が架空のときは、戻し方を出す"
    assert world["sent"] == []


@pytest.mark.parametrize("proposal", [PLAIN, NAMED], ids=["機関の名前なし", "機関の名前あり"])
def test_with_the_fictional_target_a_missing_mark_stops_whatever_the_proposal(world, monkeypatch, proposal):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    world["resource"] = Resource(marked=False)
    with pytest.raises(rt.Stop) as e:
        mcp_gate.submit_proposal(CODE, ORIGINAL, proposal)
    assert not isinstance(e.value, rt.Unreachable) and world["sent"] == []


def test_with_the_fictional_target_and_both_marks_an_own_record_goes_in(world, monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    world["resource"] = Resource(marked=True)
    out = mcp_gate.submit_proposal(CODE, ORIGINAL, PLAIN)
    assert out["ok"] and world["opened"]["resource"] == 1 and len(world["sent"]) == 1


# ---- 理由の分け方と案内（nest/resource_target.py）----

def test_unreachable_is_a_kind_of_stop_and_keeps_the_cause():
    assert issubclass(rt.Unreachable, rt.Stop)
    with pytest.raises(rt.Unreachable) as e:
        rt.require(Personal(), Resource(down=True), "public")
    assert isinstance(e.value.cause, Down)


def test_the_public_guidance_names_the_administrator_and_not_the_way_back():
    with pytest.raises(rt.Unreachable) as e:
        rt.require(None, Resource(down=True), "public")
    assert "資源の DB が起きていない" in str(e.value) and "管理者が起動する" in str(e.value) and rt.BACK not in str(e.value)
    with pytest.raises(rt.Unreachable) as e:
        rt.require(Personal(), Resource(down=True), "fictional")
    assert rt.BACK in str(e.value) and "印が無いとは扱わず" in str(e.value)


def test_a_failed_open_of_the_public_resource_side_is_unreachable_without_the_way_back(monkeypatch):
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(connections, "driver", lambda side: (_ for _ in ()).throw(Down("開けない（試験）")))
    with pytest.raises(rt.Unreachable) as e:
        with rt.driver():
            pass
    assert "資源の DB が起きていない" in str(e.value) and rt.BACK not in str(e.value)


# ---- ほかの道具は今のとおり（資源の側が要る）----

def test_the_candidates_tool_stops_with_the_same_reason_when_the_resource_side_is_down(world):
    world["resource"] = Resource(down=True)
    with pytest.raises(rt.Unreachable, match="資源の DB が起きていない"):
        mcp_gate.organization_candidates(CODE, "INV-01AAAAAAAAAAAAAAAAAAAAAAAA", "つばさ")
