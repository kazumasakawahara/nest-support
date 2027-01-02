"""交代の案を、受付の道具から出す（2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない。道具は MCPServer を通して呼び、返った文を見る。

- 前の人は、受付が順位で読む一本（有効・終わりの日が空・この本人・キーパーソン）。0 本・2 本以上なら止める
- 次の人が新しい人・終わりだけの案は、submit_proposal だけで入る
- 次の人が既にいる人なら、人を選ぶ窓（choose_person）で職員が選ぶ。前の人と同じ人を選んだら止める
- 返事に、人の名前・続柄の語・日付を入れない
"""
import json

import pytest

from nest import connections, egress, mcp_gate
from nest.gate import person_choice, window
from nest.gate import proposal as gp
from nest.gate import write as gw
from tests.test_add_facts import _Opened
from tests.test_existing_person import ACTOR, CLIENT, CODE, HARUKA, MOTHER, World, _no_words, person
from tests.test_handover_intake import END, KIN, MEMO, _case
from tests.test_review_window import call
from tests.test_window import staff_chooses

DAYS = ("2027-01-09", "2027-01-10", "2027年1月10日")


class Desk(World):
    """前の人（順位で読む一本）を足した偽物。previous は、その順位の今のキーパーソンの人の ID の並び"""

    def __init__(self, previous=(MOTHER["id"],), **kw):
        super().__init__(**kw)
        self.previous, self.asked = list(previous), []

    def execute_query(self, query, params=None, **kw):
        if query == gp.HANDOVER_PREVIOUS:
            self.asked.append(params)
            return [{"id": p} for p in self.previous], None, None
        return super().execute_query(query, params, **kw)

    def run(self, query, **p):
        if query == gw.PREVIOUS_LINES:
            self.queries.append((query, p))
            return [{"since": None}]
        if query == gw.SUCCESSOR_NOW:
            self.queries.append((query, p))
            return [{"status": "Active"}]
        return super().run(query, **p)


@pytest.fixture
def desk(monkeypatch):
    world = Desk()
    monkeypatch.setattr(connections, "probe", lambda side: None)
    monkeypatch.setattr(connections, "driver", lambda side: _Opened(world))
    monkeypatch.setattr(connections, "resource_target", lambda: "public")
    monkeypatch.setattr(mcp_gate.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", ACTOR)
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return world


def _args(**kw):
    p, original = _case(**kw)
    p.pop("clientId")
    return {"code": CODE, "original": original, "proposal": p}


def _clean(text):
    _no_words(text)
    for day in DAYS:
        assert day not in text.replace(MEMO, "").replace(END, ""), day


def test_a_handover_to_a_new_person_goes_in_with_the_submit_tool(desk):
    is_error, text, out = call("submit_proposal", _args(new=("Sibling", KIN)))
    assert not is_error and out["ok"], text
    assert desk.asked == [{"clientId": CLIENT, "kind": "KeyPerson", "rank": 1}]
    (chp,) = desk.written("ChangeProposal")
    assert chp["props"]["kind"] == "Handover" and chp["props"]["targetId"] == MOTHER["id"] and chp["props"]["status"] == "Pending"
    (made,) = desk.written("Person")
    payload = json.loads(chp["props"]["payload"])
    assert payload == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-09", "successorPersonId": made["props"]["personId"]}
    lines = desk.written("RELATED_TO")
    assert sorted(l["props"]["kind"] for l in lines) == ["KeyPerson", "Sibling"] and all(l["props"]["status"] == "Pending" for l in lines)
    assert "交代の案" in out["next"] and "review_item" in out["next"] and "人の窓" in out["next"]
    assert out["counts"]["ChangeProposal"] == 1
    assert MOTHER["id"] not in text.replace(json.dumps(out["ids"]), ""), "前の人の ID は、案の ID と一緒に返るだけ"


def test_an_end_alone_goes_in_without_a_next_person(desk):
    is_error, text, out = call("submit_proposal", _args(memo=END))
    assert not is_error and out["ok"], text
    (chp,) = desk.written("ChangeProposal")
    assert json.loads(chp["props"]["payload"]) == {"kind": "KeyPerson", "rank": 1, "until": "2027-01-10"}
    assert desk.written("RELATED_TO") == [] and desk.written("Person") == []


@pytest.mark.parametrize("previous, n", [((), 0), ((MOTHER["id"], HARUKA["id"]), 2)])
def test_the_desk_stops_when_the_previous_person_is_not_exactly_one(desk, previous, n):
    desk.previous = list(previous)
    is_error, text, out = call("submit_proposal", _args(new=("Sibling", KIN)))
    assert not is_error and not out["ok"] and desk.queries == [], text
    assert any("順位 1" in e and "一本に決まらない（%d 本）" % n in e and "何も書いていない" in e for e in out["errors"]), out["errors"]
    _clean(text)
    assert MOTHER["id"] not in text and HARUKA["id"] not in text


def test_a_next_person_already_there_is_chosen_in_the_window(desk, monkeypatch):
    is_error, text, out = call("submit_proposal", _args())
    assert not is_error and out["ok"] is False and out["stage"] == "choice", text
    assert "choose_person" in out["next"] and desk.queries == []
    _clean(text)
    screen = staff_chooses(monkeypatch, row=desk.row(HARUKA))
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and out["ok"], text
    (chp,) = desk.written("ChangeProposal")
    assert chp["props"]["targetId"] == MOTHER["id"]
    assert json.loads(chp["props"]["payload"])["successorPersonId"] == HARUKA["id"]
    (rel,) = desk.written("RELATED_TO")
    assert rel["a"] == HARUKA["id"] and rel["props"]["kind"] == "KeyPerson" and rel["props"]["rank"] == 1
    assert str(rel["props"]["since"]) == "2027-01-10" and rel["props"]["status"] == "Pending"
    assert desk.written("Person") == []
    assert len(desk.asked) == 2, "窓の後にも、前の人を読み直す"
    shown = "\n".join(a for argv in screen.calls for a in argv[3:])
    for word in ("交代の次の人", "キーパーソン（順位 1）", "補足メモの呼び方：姉", "架空 春香（かくう はるか）", "交代の案を未確定で書き込みます"):
        assert word in shown, word
    assert "交代の案" in out["summary"] and "review_item" in out["next"] and "人の窓" in out["next"]
    _clean(text)


def test_choosing_the_previous_person_as_the_next_stops(desk, monkeypatch):
    _, _, out = call("submit_proposal", _args())
    staff_chooses(monkeypatch, row=desk.row(MOTHER))
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert not is_error and not out["ok"] and desk.queries == [], text
    assert any("前の人と次の人が同じ人" in e for e in out["errors"])
    _clean(text)


def test_a_person_who_is_second_can_be_chosen_as_the_first(desk, monkeypatch):
    second = person(1, given="春香", kana=("かくう", "はるか"), rels=(("Sibling", "Active", None, False), ("KeyPerson", "Active", 2, False)))
    desk.people = [second, MOTHER]
    _, _, out = call("submit_proposal", _args())
    screen = staff_chooses(monkeypatch, row=desk.row(second))
    is_error, text, out = call("choose_person", {"code": CODE, "choice_token": out["personChoice"]["choiceToken"]})
    assert out["ok"], text
    assert gw.SAME_RELATION not in [q for q, _ in desk.queries], "同じ種類の続柄の点検は、交代の次の人には当てない"
    assert "キーパーソン（順位 2）" in "\n".join(a for argv in screen.calls for a in argv[3:])


def test_the_previous_person_is_read_by_rank_with_no_end_day():
    q = " ".join(gp.HANDOVER_PREVIOUS.split())
    for part in ("{kind: $kind, status: 'Active'}", "r.rank = $rank", "r.until IS NULL", "clientId: $clientId", "p.personId AS id"):
        assert part in q, part


def test_the_tools_say_how_to_give_a_handover():
    doc = mcp_gate.submit_proposal.__doc__
    for word in ("Handover", "キーパーソンの交代：", "キーパーソンの終わり：", "successor", "choose_person", "前の人", "人の ID・日付・順位は書かない"):
        assert word in doc, word
    assert "交代の次の人" in mcp_gate.choose_person.__doc__
