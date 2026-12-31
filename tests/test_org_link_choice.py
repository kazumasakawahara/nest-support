"""link_organization を、choose_provider と同じ確かめ方にする（2026-12-30 河原さん。台帳 G-133 の B）。DB を使わない。

- 候補の印：その関わりと候補の一覧に結び付け、一度だけ、短い時間だけ有効。印が無いと結べない
- 2026-12-31：選ぶのは、受付が Mac に出す窓で職員が行う（案 B。台帳 G-148）。候補の中身は返さない（数と印だけ）。
  道具は、選んだ機関を引数で受けない。見分けられない機関は窓で選んでも結べない。おすすめは無い
- 印が切れたときのために、候補を引き直す道具（organization_candidates。読むだけ）がある
窓の動きの試験は tests/test_window.py、MCPServer を通す試験は tests/test_window_choice.py。ここは、偽の窓で選ぶ。
"""
import inspect

import pytest

from nest import org_candidates
from nest.gate import org_link, window
from nest.gate import write as gw
from tests.test_org_link import CODE, FACTS, INV, ORG, ORG2, STAFF
from tests.test_provider_choice import Clock
from tests.test_window import CANCEL_LIST, WRITE, Screen

NAME = "つばさ"
C1 = {"orgId": ORG, "name": "つばさ（架空）", "kind": "DisabilityServiceOffice", "matchedBy": "name",
      "areas": ["架空市"], "address": "架空市架空町 1-1（架空）", "serviceTypes": ["生活介護"]}
C2 = {"orgId": ORG2, "name": "つばさ第二（架空）", "kind": "DisabilityServiceOffice", "matchedBy": "name",
      "areas": ["架空市"], "address": None, "serviceTypes": []}
LOC1, LOC2 = "架空市架空町 1-1（架空）", "架空市（住所の登録なし）"
OTHER = "ORG-01CCCCCCCCCCCCCCCCCCCCCCCC"
DETAIL1 = "種類 障害福祉サービス事業所／サービス 生活介護"


@pytest.fixture
def env(monkeypatch):
    class Env:
        candidates, facts, sent = [C1, C2], dict(FACTS), []
        clock, store = Clock(), org_link.Store()

        def offer(self, name=NAME, inv=INV, code=CODE, staff=STAFF):
            return org_link.offer(None, None, staff, code, inv, name, now=self.clock, store=self.store)

        def shown(self, out):
            """窓に出る候補（控え）。印が無いときは、同じ作りで作ったもの"""
            token = out.get("choiceToken")
            return self.store[token]["candidates"] if token else org_candidates.shown(self.candidates)

        def confirm(self, token, org=C1, inv=INV, code=CODE, staff=STAFF, replies=None):
            """職員が窓で org を選び、確かめの窓で結ぶを押す（replies を渡せば、その返事の窓）"""
            rows = (self.store.get(token) or {}).get("candidates", []) if isinstance(token, str) else []
            index = next((n for n, c in enumerate(rows) if c["orgId"] == org["orgId"]), None)
            if replies is None:
                replies = (CANCEL_LIST,) if index is None else ((0, "PICK:%d. 行\n" % (index + 1), ""), WRITE)
            self.screen = Screen(*replies)
            monkeypatch.setattr(window, "_real", self.screen)
            return org_link.confirm(None, None, staff, code, inv, token, now=self.clock, store=self.store)

    e = Env()
    monkeypatch.setattr(org_link, "_facts", lambda driver, code, inv: e.facts)
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda driver, name, **kw: {"query": name, "candidates": list(e.candidates), "truncated": False})
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: e.sent.append(req) or {"ok": True, "errors": [], "ids": {}})
    monkeypatch.setattr(window, "now", lambda: 0.0)
    return e


# ---- 候補を出す（読むだけ） ----

def test_offering_returns_every_candidate_with_addresses_and_a_token(env):
    out = env.offer()
    assert out["ok"] and env.sent == []
    assert out["involvementId"] == INV and out["orgName"] == NAME
    assert [(c["number"], c["orgId"], c["location"], c["selectable"]) for c in env.shown(out)] == [
        (1, ORG, LOC1, True), (2, ORG2, LOC2, True)]
    assert "candidates" not in out and out["candidateCount"] == 2, "候補の中身は返さない（職員が窓で見る）。数だけ"
    assert out["choiceToken"] and 0 < out["validSeconds"] <= 600
    for c in env.shown(out):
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
    assert out["ok"] and out["candidateCount"] == 0 and out["choiceToken"] is None
    assert "機関未確定" in out["note"]


def test_offering_with_twins_only_gives_no_token(env):
    env.candidates = [C1, dict(C1, orgId=OTHER)]
    out = env.offer()
    assert out["choiceToken"] is None and [c["selectable"] for c in env.shown(out)] == [False, False]
    assert "見分けられない" in out["note"]


def test_a_one_letter_name_stops_with_a_reason(env):
    out = env.offer(name="つ")
    assert not out["ok"] and out["errors"]


# ---- 結ぶ ----

def test_the_chosen_org_is_linked_through_the_gate(env):
    token = env.offer()["choiceToken"]
    out = env.confirm(token)
    assert out["ok"], out
    assert "orgId" not in out and out["name"] == C1["name"] and out["location"] == LOC1, "選んだ機関 ID は返さない"
    assert [n["properties"]["orgId"] for n in env.sent[0]["nodes"] if n["label"] == "Organization"] == [ORG]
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
    assert not env.confirm(token, replies=(CANCEL_LIST,))["ok"]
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




def test_a_twin_cannot_be_linked_but_the_other_can(env):
    env.candidates = [C1, dict(C1, orgId=OTHER), C2]
    token = env.offer()["choiceToken"]
    out = env.confirm(token)
    assert not out["ok"] and any("見分けられない" in e for e in out["errors"]) and env.sent == []
    token = env.offer()["choiceToken"]
    assert env.confirm(token, org=C2)["ok"]


def test_a_token_is_tied_to_its_involvement_name_client_and_staff(env):
    other_inv = "INV-01BBBBBBBBBBBBBBBBBBBBBBBB"
    for over in ({"inv": other_inv}, {"code": "C-YYYYYY"}, {"staff": "STF-01CCCCCCCCCCCCCCCCCCCCCCCC"}):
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
    assert [c["location"] for c in env.shown(choice)] == [LOC1, LOC2] and choice["choiceToken"]
    assert env.confirm(choice["choiceToken"])["ok"], "返った印で、そのまま結べる"


# ---- 道具 ----

def _mcp():
    from nest import mcp_gate
    return mcp_gate


def test_the_link_tool_takes_only_a_token_and_opens_a_window():
    """2026-12-31：案 B。選んだ機関を引数で受けない（台帳 G-148）"""
    assert list(inspect.signature(_mcp().link_organization).parameters) == ["code", "involvement_id", "choice_token"]
    doc = _mcp().link_organization.__doc__
    for word in ("職員", "窓", "選んだ機関を受け取らない", "organization_candidates", "未確定の一覧で確かめる"):
        assert word in doc, word


def test_the_candidates_tool_only_reads():
    m = _mcp()
    assert list(inspect.signature(m.organization_candidates).parameters) == ["code", "involvement_id", "org_name_in_document"]
    body = inspect.getsource(m._candidates)
    assert body.index("require_personal_allowed") < body.index("org_link.offer")
    assert "submit" not in body and "confirm" not in body
    assert "候補の中身は返らない" in m.organization_candidates.__doc__ and "窓" in m.organization_candidates.__doc__


def test_the_link_tool_checks_the_guard_and_reads_back_the_names(env, monkeypatch):
    m = _mcp()
    body = inspect.getsource(m._link)
    assert body.index("require_personal_allowed") < body.index("org_link.confirm")
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setattr(m.mcp_guard, "require_personal_allowed", lambda d: None)
    monkeypatch.setattr(org_link, "STORE", env.store)
    monkeypatch.setattr(m.time, "time", env.clock)
    got = m._candidates(None, None, CODE, INV, NAME)
    assert got["ok"] and "窓" in got["next"] and "自分で選ばない" in got["next"] and CODE in got["summary"]
    assert "candidates" not in got and got["candidateCount"] == 2
    monkeypatch.setattr(window, "_real", Screen((0, "PICK:1. 行\n", ""), WRITE))
    out = m._link(None, None, CODE, INV, got["choiceToken"])
    assert out["ok"], out
    for word in (CODE, INV, NAME, C1["name"], LOC1, DETAIL1, "未確定"):
        assert word in out["summary"], word
    bad = m._link(None, None, CODE, INV, got["choiceToken"])
    assert not bad["ok"] and "結んでいない" in bad["summary"] and "organization_candidates" in bad["next"]



def test_same_name_and_location_with_different_office_numbers_can_be_linked(env):
    a = dict(C1, address=None, wamnetOfficeNo="4010000001")
    b = dict(a, orgId=OTHER, wamnetOfficeNo="4010000002")
    env.candidates = [a, b]
    out = env.offer()
    assert [c["selectable"] for c in env.shown(out)] == [True, True]
    assert "事業所番号 4010000001" in env.shown(out)[0]["detail"]
    assert env.confirm(out["choiceToken"], org=b)["ok"]


def test_a_second_tool_that_starts_at_the_same_moment_keeps_its_token(env, monkeypatch):
    """二つの道具がほぼ同時に始まると、後の方は「窓が開いていない」と見た後で、窓の鍵を取れずに止まる。
    そのときも印は残り、期限は延びず、何も書かれず、同じ印でもう一度呼べる（2026-12-31 河原さん）"""
    token = env.offer()["choiceToken"]
    expires = env.store[token]["expires"]
    monkeypatch.setattr(window, "is_open", lambda: False)  # 見たときは、まだ開いていなかった
    assert window._OPEN.acquire(blocking=False)  # その直後に、先の道具が窓を出した
    try:
        out = env.confirm(token)
    finally:
        window._OPEN.release()
    assert not out["ok"] and out["window"] == "busy" and env.sent == []
    assert env.screen.calls == [], "窓は出していない"
    assert token in env.store and env.store[token]["expires"] == expires, "印は残る。期限は延ばさない"
    again = env.confirm(token)
    assert again["ok"] and len(env.sent) == 1, "同じ印で、もう一度呼べる"
    assert token not in env.store
