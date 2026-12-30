"""link_organization を、choose_provider と同じ確かめ方にする（2026-12-30 河原さん。台帳 G-133 の B）。DB を使わない。

- 候補の印：その関わりと候補の一覧に結び付け、一度だけ、短い時間だけ有効。印が無いと結べない
- 道具の引数に、原文の機関の名前・選んだ機関の名前・所在地を読める文字で受ける。名前・所在地が機関 ID と合わなければ止める
- 候補の一覧に無い機関、見分けられない機関は結べない。おすすめは返さない
- 印が切れたときのために、候補を引き直す道具（organization_candidates。読むだけ）を足す
"""
import inspect

import pytest

from nest import org_candidates
from nest.gate import org_link
from nest.gate import write as gw
from tests.test_org_link import CODE, FACTS, INV, ORG, ORG2, STAFF
from tests.test_provider_choice import Clock

NAME = "つばさ"
C1 = {"orgId": ORG, "name": "つばさ（架空）", "kind": "DisabilityServiceOffice", "matchedBy": "name",
      "areas": ["架空市"], "address": "架空市架空町 1-1（架空）", "serviceTypes": ["生活介護"]}
C2 = {"orgId": ORG2, "name": "つばさ第二（架空）", "kind": "DisabilityServiceOffice", "matchedBy": "name",
      "areas": ["架空市"], "address": None, "serviceTypes": []}
LOC1, LOC2 = "架空市架空町 1-1（架空）", "架空市（住所の登録なし）"
OTHER = "ORG-01CCCCCCCCCCCCCCCCCCCCCCCC"
DETAIL1 = "種類 DisabilityServiceOffice／サービス 生活介護"


@pytest.fixture
def env(monkeypatch):
    class Env:
        candidates, facts, sent = [C1, C2], dict(FACTS), []
        clock, store = Clock(), org_link.Store()

        def offer(self, name=NAME, inv=INV, code=CODE, staff=STAFF):
            return org_link.offer(None, None, staff, code, inv, name, now=self.clock, store=self.store)

        def confirm(self, token, org=C1, name=NAME, inv=INV, code=CODE, staff=STAFF, **over):
            args = {"org_id": org["orgId"], "shown_name": org["name"],
                    "shown_location": org_candidates.location(org["areas"], org["address"]),
                    "shown_detail": org_candidates.detail(org)}
            args.update(over)
            return org_link.confirm(None, None, staff, code, inv, name, token=token, now=self.clock, store=self.store, **args)

    e = Env()
    monkeypatch.setattr(org_link, "_facts", lambda driver, code, inv: e.facts)
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda driver, name, **kw: {"query": name, "candidates": list(e.candidates), "truncated": False})
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: e.sent.append(req) or {"ok": True, "errors": [], "ids": {}})
    return e


# ---- 候補を出す（読むだけ） ----

def test_offering_returns_every_candidate_with_addresses_and_a_token(env):
    out = env.offer()
    assert out["ok"] and env.sent == []
    assert out["involvementId"] == INV and out["orgName"] == NAME
    assert [(c["number"], c["orgId"], c["location"], c["selectable"]) for c in out["candidates"]] == [
        (1, ORG, LOC1, True), (2, ORG2, LOC2, True)]
    assert out["choiceToken"] and 0 < out["validSeconds"] <= 600
    for c in out["candidates"]:
        assert not {"matchedBy", "recommended"} & set(c)


@pytest.mark.parametrize("facts,word", [
    (dict(FACTS, mine=False), "本人のものでない"), (dict(FACTS, status="Active"), "未確定でない"),
    (dict(FACTS, orgs=1), "すでに機関"), (dict(FACTS, quotes=["別の文"]), "引用に無い")])
def test_offering_stops_for_an_involvement_that_cannot_be_linked(env, facts, word):
    env.facts = facts
    out = env.offer()
    assert not out["ok"] and "choiceToken" not in out
    assert any(word in e for e in out["errors"]), out["errors"]


def test_offering_with_no_candidates_gives_no_token(env):
    env.candidates = []
    out = env.offer()
    assert out["ok"] and out["candidates"] == [] and out["choiceToken"] is None
    assert "機関未確定" in out["note"]


def test_offering_with_twins_only_gives_no_token(env):
    env.candidates = [C1, dict(C1, orgId=OTHER)]
    out = env.offer()
    assert out["choiceToken"] is None and [c["selectable"] for c in out["candidates"]] == [False, False]
    assert "見分けられない" in out["note"]


def test_a_one_letter_name_stops_with_a_reason(env):
    out = env.offer(name="つ")
    assert not out["ok"] and out["errors"]


# ---- 結ぶ ----

def test_the_chosen_org_is_linked_through_the_gate(env):
    token = env.offer()["choiceToken"]
    out = env.confirm(token)
    assert out["ok"], out
    assert out["orgId"] == ORG and out["name"] == C1["name"] and out["location"] == LOC1
    (req,) = env.sent
    assert req["actorStaffId"] == STAFF
    assert req["relationships"][0]["type"] == "HAS_INVOLVEMENT"


def test_without_a_token_nothing_is_linked(env):
    env.offer()
    for token in (None, "", "not-a-token"):
        assert not env.confirm(token)["ok"]
    assert env.sent == []


def test_a_token_works_once_and_a_failed_use_spends_it(env):
    token = env.offer()["choiceToken"]
    assert not env.confirm(token, shown_name="別の名前")["ok"]
    assert not env.confirm(token)["ok"] and env.sent == []
    token = env.offer()["choiceToken"]
    assert env.confirm(token)["ok"]
    env.facts = dict(FACTS)
    assert not env.confirm(token)["ok"] and len(env.sent) == 1


def test_a_token_expires(env):
    out = env.offer()
    env.clock.t += out["validSeconds"] + 1
    rep = env.confirm(out["choiceToken"])
    assert not rep["ok"] and env.sent == [] and any("時間" in e for e in rep["errors"])


@pytest.mark.parametrize("over,word", [
    ({"shown_name": C2["name"]}, "名前"), ({"shown_location": LOC2}, "所在地"), ({"shown_location": ""}, "所在地")])
def test_a_name_or_location_that_does_not_match_the_org_id_stops(env, over, word):
    token = env.offer()["choiceToken"]
    out = env.confirm(token, **over)
    assert not out["ok"] and env.sent == []
    assert any(word in e and "合わない" in e for e in out["errors"]), out["errors"]


def test_an_org_outside_the_candidates_stops(env):
    token = env.offer()["choiceToken"]
    out = env.confirm(token, org=dict(C1, orgId=OTHER))
    assert not out["ok"] and env.sent == [] and any("候補の一覧に無い" in e for e in out["errors"])


def test_a_twin_cannot_be_linked_but_the_other_can(env):
    env.candidates = [C1, dict(C1, orgId=OTHER), C2]
    token = env.offer()["choiceToken"]
    out = env.confirm(token)
    assert not out["ok"] and any("見分けられない" in e for e in out["errors"]) and env.sent == []
    token = env.offer()["choiceToken"]
    assert env.confirm(token, org=C2)["ok"]


def test_a_token_is_tied_to_its_involvement_name_client_and_staff(env):
    other_inv = "INV-01BBBBBBBBBBBBBBBBBBBBBBBB"
    for over in ({"inv": other_inv}, {"name": "つばさ第二"}, {"code": "C-YYYYYY"}, {"staff": "STF-01CCCCCCCCCCCCCCCCCCCCCCCC"}):
        token = env.offer()["choiceToken"]
        assert not env.confirm(token, **over)["ok"], over
    assert env.sent == []


# ---- submit_proposal が返す候補 ----

def test_submit_returns_shown_candidates_with_a_token_for_each_named_involvement(env, monkeypatch):
    from nest.gate import proposal
    from tests.test_org_link import PHONE_ORIGINAL, FakePersonal, _phone_proposal
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: {"ok": True, "errors": [],
                                                                "ids": {n["ref"]: "INV-01AAAAAAAAAAAAAAAAAAAAAAAA" for n in req["nodes"]}})
    out = proposal.submit(FakePersonal(), STAFF, CODE, PHONE_ORIGINAL, _phone_proposal(), resource_driver=object(),
                          now=env.clock, store=env.store)
    assert out["ok"]
    (choice,) = out["orgChoices"]
    assert [c["location"] for c in choice["candidates"]] == [LOC1, LOC2] and choice["choiceToken"]
    assert env.confirm(choice["choiceToken"])["ok"], "返った印で、そのまま結べる"


# ---- 道具 ----

def _mcp():
    from nest import mcp_gate
    return mcp_gate


def test_the_link_tool_takes_readable_names_and_a_token():
    assert list(inspect.signature(_mcp().link_organization).parameters) == [
        "code", "involvement_id", "org_name_in_document", "chosen_org_name", "chosen_org_location", "chosen_org_detail",
        "chosen_org_id", "choice_token"]
    doc = _mcp().link_organization.__doc__
    for word in ("職員が", "全部", "一件でも", "おすすめ", "毎回", "常に許可", "合わなければ", "organization_candidates"):
        assert word in doc, word


def test_the_candidates_tool_only_reads():
    m = _mcp()
    assert list(inspect.signature(m.organization_candidates).parameters) == ["code", "involvement_id", "org_name_in_document"]
    body = inspect.getsource(m._candidates)
    assert body.index("require_personal_allowed") < body.index("org_link.offer")
    assert "submit" not in body and "confirm" not in body
    assert "選ばない" in m.organization_candidates.__doc__ and "おすすめ" in m.organization_candidates.__doc__


def test_the_link_tool_checks_the_guard_and_reads_back_the_names(env, monkeypatch):
    m = _mcp()
    body = inspect.getsource(m._link)
    assert body.index("require_personal_allowed") < body.index("org_link.confirm")
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setattr(m.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setattr(org_link, "STORE", env.store)
    monkeypatch.setattr(m.time, "time", env.clock)
    got = m._candidates(None, None, CODE, INV, NAME)
    assert got["ok"] and "番号" in got["next"] and "おすすめ" in got["next"] and CODE in got["summary"]
    out = m._link(None, None, CODE, INV, NAME, C1["name"], LOC1, DETAIL1, ORG, got["choiceToken"])
    assert out["ok"], out
    for word in (CODE, INV, NAME, C1["name"], LOC1, DETAIL1, "未確定"):
        assert word in out["summary"], word
    bad = m._link(None, None, CODE, INV, NAME, C1["name"], LOC1, DETAIL1, ORG, got["choiceToken"])
    assert not bad["ok"] and "結んでいない" in bad["summary"] and "organization_candidates" in bad["next"]


def test_a_detail_that_does_not_match_the_org_id_stops(env):
    token = env.offer()["choiceToken"]
    out = env.confirm(token, shown_detail="種類 DisabilityServiceOffice")
    assert not out["ok"] and env.sent == []
    assert any("見分ける情報" in e and "合わない" in e for e in out["errors"]), out["errors"]


def test_same_name_and_location_with_different_office_numbers_can_be_linked(env):
    a = dict(C1, address=None, wamnetOfficeNo="4010000001")
    b = dict(a, orgId=OTHER, wamnetOfficeNo="4010000002")
    env.candidates = [a, b]
    out = env.offer()
    assert [c["selectable"] for c in out["candidates"]] == [True, True]
    assert "事業所番号 4010000001" in out["candidates"][0]["detail"]
    assert env.confirm(out["choiceToken"], org=b)["ok"]
