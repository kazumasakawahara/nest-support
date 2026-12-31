"""計画 L-ウ：他の機関の書面を書き込み受付で受ける（2026-12-30 河原さん。台帳 G-132）。DB を使わない。正典は変えない。

提供元の機関は、候補から職員が選ぶ。選ぶまでは何も書かない。
2026-12-31 に、確かめ方を「可否の画面と候補の印」（案 A）から「受付が Mac に出す窓」（案 B。台帳 G-148）に切り替えた：
1. 候補の中身は Claude に返さない（数と印だけ）。職員は、受付が出す窓（一覧の窓と確かめの窓）で選ぶ。選んだ機関 ID は Claude を通らない
2. おすすめを付けない。候補が一つでも窓を通る。候補が無ければ書かずに止まる
3. 候補の印は、その書面と候補の一覧に結び付け、一度だけ、短い時間だけ有効
窓の動きの試験は tests/test_window.py、受付の道具を MCPServer を通して呼ぶ試験は tests/test_window_choice.py。ここは、偽の窓で選ぶ。
事例 B-3：受けた側の確度は伝聞、提供元の確度は確認済みで、未確定に入る。書面の中の推測や意見は、確認済みにしない
"""
import hashlib
import re
from pathlib import Path

import pytest

from nest import org_candidates
from nest.gate import validate as gv
from nest.gate import window
from nest.gate import write as gw
from tests.test_window import CANCEL_LIST, WRITE, Screen

REPO = Path(__file__).resolve().parents[1]
STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
OTHER_STAFF = "STF-01CCCCCCCCCCCCCCCCCCCCCCCC"
CLIENT = "CLI-01BBBBBBBBBBBBBBBBBBBBBBBB"
CODE = "C-ZZZZZZ"
ORG1 = "ORG-01HPPPPPPPPPPPPPPPPPPPPPP1"
ORG2 = "ORG-01HPPPPPPPPPPPPPPPPPPPPPP2"
ORG9 = "ORG-01HPPPPPPPPPPPPPPPPPPPPPP9"
NAME = "架空市しらさぎ区役所 生活保護担当"
QUOTE = "本人からの申請により、2026 年 12 月 1 日付で生活保護を開始する。"
C1 = {"orgId": ORG1, "name": "架空市しらさぎ区役所 生活保護担当（架空）", "kind": "Government", "matchedBy": "name",
      "areas": ["架空市しらさぎ区"], "address": "架空市しらさぎ区架空町 1-1（架空）", "serviceTypes": []}
LOC1 = "架空市しらさぎ区架空町 1-1（架空）"
C2 = {"orgId": ORG2, "name": "架空市しらさぎ区役所 生活保護担当 第二（架空）", "kind": "Government", "matchedBy": "name",
      "areas": [], "address": None, "serviceTypes": []}
NO_AREA = "区域の登録なし（住所の登録なし）"


def _b3():
    text = (REPO / "docs" / "fixtures" / "kakuu_kenta.md").read_text(encoding="utf-8")
    return re.search(r"^### B-3 原文[^\n]*\n(?:(?!### )[^\n]*\n)*?```text\n(.*?)^```", text, re.M | re.S).group(1)


def _proposal(**over):
    p = {"documentKind": "ProvisionDocument", "providerName": NAME,
         "facts": [{"quote": QUOTE, "recordKind": "Document", "certainty": "Hearsay", "providerCertainty": "Confirmed",
                    "informantKind": "DocumentOnly"}],
         "publicAssistances": [{"quote": QUOTE, "type": "PublicAssistance", "startDate": "2026-12-01"}]}
    p.update(over)
    return p


class _R(dict):
    pass


class FakeDriver:
    def __init__(self, known=True):
        self.known = known

    def execute_query(self, query, params=None, **kw):
        if "displayCode" in query and self.known and (params or {}).get("code") == CODE:
            return [_R(id=CLIENT)], None, None
        return [], None, None


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def env(monkeypatch):
    """候補は資源の側の代わりに決めた一覧、ゲートは渡された依頼を控えるだけ。"""
    from nest.gate import provider_choice as pc

    class Env:
        candidates, truncated, sent, asked = [C1, C2], False, [], []
        clock = Clock()
        store = pc.Store()

        def offer(self, proposal=None, original=None, staff=STAFF, code=CODE, driver=None):
            return pc.offer(driver or FakeDriver(), object(), staff, code, original or _b3(), proposal or _proposal(),
                            now=self.clock, store=self.store)

        def shown(self, ch):
            """窓に出る候補（控え）。印が無いとき（どれも見分けられない）は、同じ作りで作ったもの"""
            token = ch.get("choiceToken")
            return self.store[token]["candidates"] if token else org_candidates.shown(self.candidates)

        def confirm(self, token, staff=STAFF, code=CODE, org=C1, replies=None):
            """職員が窓で org を選び、確かめの窓で書き込むを押す（replies を渡せば、その返事の窓）"""
            rows = (self.store.get(token) or {}).get("candidates", [])
            index = next((n for n, c in enumerate(rows) if c["orgId"] == org["orgId"]), None)
            if replies is None:
                replies = (CANCEL_LIST,) if index is None else ((0, "PICK:%d. 行\n" % (index + 1), ""), WRITE)
            self.screen = Screen(*replies)
            monkeypatch.setattr(window, "_real", self.screen)
            return pc.confirm(FakeDriver(), staff, code, token, now=self.clock, store=self.store)

    e = Env()

    def fake_candidates(driver, name, **kw):
        e.asked.append(name)
        return {"query": name, "candidates": list(e.candidates), "truncated": e.truncated}

    def fake_submit(req, driver, **kw):
        e.sent.append(req)
        return {"ok": True, "errors": [], "ids": {n["ref"]: "X" for n in req["nodes"]}}

    monkeypatch.setattr(org_candidates, "for_involvement", fake_candidates)
    monkeypatch.setattr(gw, "submit", fake_submit)
    monkeypatch.setattr(window, "now", lambda: 0.0)
    return e


# ---- 一段目：候補と印を返す。何も書かない ----

def test_offering_b3_writes_nothing_and_returns_every_candidate_with_a_token(env):
    out = env.offer()
    assert not out["ok"] and out["stage"] == "choice", out
    assert env.sent == [], "選ぶまでは何も書かない"
    ch = out["providerChoice"]
    assert ch["providerName"] == NAME and env.asked == [NAME]
    assert [(c["number"], c["orgId"], c["name"], c["location"]) for c in env.shown(ch)] == [
        (1, ORG1, C1["name"], LOC1), (2, ORG2, C2["name"], NO_AREA)]
    assert "candidates" not in ch and ch["candidateCount"] == 2, "候補の中身は返さない（職員が窓で見る）。数だけ"
    assert isinstance(ch["choiceToken"], str) and len(ch["choiceToken"]) >= 20
    assert 0 < ch["validSeconds"] <= 600, "短い時間だけ有効"


def test_no_candidate_is_marked_as_recommended(env):
    ch = env.offer()["providerChoice"]
    for c in env.shown(ch):
        assert set(c) == {"number", "orgId", "name", "kind", "location", "detail", "serviceTypes", "selectable"}, "おすすめ・一致の強さを返さない"
    assert set(ch) == {"providerName", "candidateCount", "choiceToken", "validSeconds"}


def test_a_single_candidate_still_needs_the_choice(env):
    env.candidates = [C1]
    out = env.offer()
    assert not out["ok"] and out["stage"] == "choice" and env.sent == []
    assert len(env.shown(out["providerChoice"])) == 1 and out["providerChoice"]["choiceToken"]


def test_no_candidates_stops_without_a_token(env):
    env.candidates = []
    out = env.offer()
    assert not out["ok"] and out["stage"] == "choice" and env.sent == []
    assert "providerChoice" not in out
    assert any("候補が無い" in e for e in out["errors"]), out["errors"]


def test_too_many_candidates_stop_because_not_all_can_be_shown(env):
    env.truncated = True
    out = env.offer()
    assert not out["ok"] and "providerChoice" not in out and env.sent == []
    assert any("全部を示せない" in e for e in out["errors"]), out["errors"]


def test_a_proposal_that_fails_the_intake_stops_before_the_candidates(env):
    bad = _proposal()
    bad["facts"][0]["certainty"] = "Confirmed"  # 受けた側を確認済みにしている
    out = env.offer(bad)
    assert not out["ok"] and out["stage"] == "intake" and env.asked == [] and env.sent == []
    assert "providerChoice" not in out


def test_the_proposal_cannot_carry_an_org_id(env):
    out = env.offer(_proposal(providerOrgId=ORG1))
    assert not out["ok"] and out["stage"] == "intake" and "providerChoice" not in out


def test_an_unknown_pseudonym_stops(env):
    out = env.offer(driver=FakeDriver(known=False))
    assert not out["ok"] and out["stage"] == "input" and env.asked == []


def test_own_case_records_do_not_go_through_the_choice(env):
    out = env.offer(_proposal(documentKind="OwnCaseRecord"))
    assert not out["ok"] and out["stage"] == "input"


# ---- 二段目：職員が選んだ機関で書く ----

def test_b3_goes_in_as_pending_with_two_step_certainty(env):
    token = env.offer()["providerChoice"]["choiceToken"]
    out = env.confirm(token)
    assert out["ok"], out
    (req,) = env.sent
    assert req["actorStaffId"] == STAFF
    rep = gv.validate(req)
    assert rep["ok"], rep["errors"]
    (rec,) = [n for n in rep["nodes"] if n["label"] == "Record"]
    assert rec["status"] == "Pending"
    assert rec["properties"]["certainty"] == "Hearsay", "受けた側の確度は伝聞"
    assert rec["properties"]["providerCertainty"] == "Confirmed", "提供元の確度は確認済み"
    assert rec["properties"]["documentHash"] == hashlib.sha256(_b3().encode("utf-8")).hexdigest()
    (pa,) = [n for n in rep["nodes"] if n["label"] == "PublicAssistance"]
    assert pa["status"] == "Pending"
    (org,) = [n for n in req["nodes"] if n["label"] == "Organization"]
    assert org["properties"] == {"orgId": ORG1}
    assert {"type": "PROVIDED_BY", "from": "fact-1", "to": org["ref"],
            "properties": {"nameInDocument": NAME}} in req["relationships"], "線に、原文の名前を残す（正典 v0.15）"
    assert out["pending"] == 2 and out["counts"] == {"Record": 1, "PublicAssistance": 1}
    assert out["provider"] == {"providerName": NAME, "name": C1["name"], "location": LOC1, "detail": "種類 Government"}, \
        "選んだ機関 ID は返さない"


def test_the_second_candidate_can_be_chosen(env):
    token = env.offer()["providerChoice"]["choiceToken"]
    assert env.confirm(token, org=C2)["ok"]
    assert [n["properties"]["orgId"] for n in env.sent[0]["nodes"] if n["label"] == "Organization"] == [ORG2]


def test_a_token_works_only_once(env):
    token = env.offer()["providerChoice"]["choiceToken"]
    assert env.confirm(token)["ok"]
    again = env.confirm(token)
    assert not again["ok"] and len(env.sent) == 1
    assert any("印" in e for e in again["errors"])


def test_a_failed_use_also_spends_the_token(env):
    token = env.offer()["providerChoice"]["choiceToken"]
    assert not env.confirm(token, replies=(CANCEL_LIST,))["ok"]
    assert not env.confirm(token)["ok"], "職員が窓で選ばなかった印は、二度目は使えない"
    assert env.sent == []


def test_a_token_expires_after_a_short_time(env):
    ch = env.offer()["providerChoice"]
    env.clock.t += ch["validSeconds"] + 1
    out = env.confirm(ch["choiceToken"])
    assert not out["ok"] and env.sent == []
    assert any("時間" in e for e in out["errors"]), out["errors"]


def test_an_unknown_token_stops(env):
    env.offer()
    assert not env.confirm("not-a-token")["ok"] and env.sent == []





def test_a_reply_outside_the_list_writes_nothing(env):
    """窓の返事が一覧に無い行なら、書かない（案 A の「候補の一覧に無い機関は通さない」に当たる）"""
    token = env.offer()["providerChoice"]["choiceToken"]
    out = env.confirm(token, replies=((0, "PICK:9. 一覧に無い行\n", ""),))
    assert not out["ok"] and out["stage"] == "window" and out["window"] == "unavailable" and env.sent == []


def test_the_rows_of_the_window_carry_name_location_and_detail(env):
    env.candidates = [dict(C1, address=None, wamnetOfficeNo="4010000001"), dict(C1, address=None, orgId=ORG9, wamnetOfficeNo="4010000002")]
    token = env.offer()["providerChoice"]["choiceToken"]
    assert env.confirm(token, org=env.candidates[1])["ok"]
    first, second = env.screen.calls[0][7:]
    assert "4010000001" in first and "4010000002" in second and C1["name"] in first, "見分ける情報が、窓の行に出る"
    assert "4010000002" in env.screen.calls[1][4] and "4010000001" not in env.screen.calls[1][4], "確かめの窓には、選んだ機関だけ"
    assert [n["properties"]["orgId"] for n in env.sent[0]["nodes"] if n["label"] == "Organization"] == [ORG9]


def test_a_token_is_tied_to_its_client_and_staff(env):
    token = env.offer()["providerChoice"]["choiceToken"]
    assert not env.confirm(token, code="C-YYYYYY")["ok"]
    token = env.offer()["providerChoice"]["choiceToken"]
    assert not env.confirm(token, staff=OTHER_STAFF)["ok"]
    assert env.sent == []


def test_a_token_is_tied_to_its_document(env):
    other = "架空の別の文書\n" + NAME + "からの文書\n本人は 2026 年 11 月 1 日に来所した。【確認済み】\n"
    p2 = _proposal(facts=[{"quote": "本人は 2026 年 11 月 1 日に来所した。", "recordKind": "Document", "certainty": "Hearsay",
                           "providerCertainty": "Confirmed", "informantKind": "DocumentOnly"}])
    del p2["publicAssistances"]
    t1 = env.offer()["providerChoice"]["choiceToken"]
    t2 = env.offer(p2, other)["providerChoice"]["choiceToken"]
    assert t1 != t2
    assert env.confirm(t2)["ok"]
    (req,) = env.sent
    (rec,) = [n for n in req["nodes"] if n["label"] == "Record"]
    assert rec["properties"]["documentHash"] == hashlib.sha256(other.encode("utf-8")).hexdigest(), "印を出した書面だけが書かれる"
    assert rec["properties"]["quote"] == "本人は 2026 年 11 月 1 日に来所した。"


def test_the_store_keeps_nothing_after_use_or_expiry(env):
    ch = env.offer()["providerChoice"]
    env.confirm(ch["choiceToken"])
    assert len(env.store) == 0
    env.offer()
    env.clock.t += 10000
    env.offer()
    assert len(env.store) == 1, "期限の切れた印と、その書面の控えは捨てる"


# ---- 書面の中の推測や意見は、確認済みにしない ----
VIEWS = ("架空の事業所ひだまりからの文書（2026-12-01）\n"
         "本人は週 3 日通所している。【確認済み】\n"
         "一人暮らしは難しいのではないかと思われる。【推測】\n"
         "家族の協力は得にくいという印象である。\n")


def _views(certainty, provider, quote="一人暮らしは難しいのではないかと思われる。"):
    return {"documentKind": "ProvisionDocument", "providerName": "架空の事業所ひだまり",
            "facts": [{"quote": quote, "recordKind": "Document", "certainty": certainty, "providerCertainty": provider,
                       "informantKind": "DocumentOnly"}]}


def test_a_guess_in_the_document_stays_a_guess_on_both_sides(env):
    token = env.offer(_views("Inference", "Inference"), VIEWS)["providerChoice"]["choiceToken"]
    assert env.confirm(token)["ok"]
    (rec,) = [n for n in env.sent[0]["nodes"] if n["label"] == "Record"]
    assert (rec["properties"]["certainty"], rec["properties"]["providerCertainty"]) == ("Inference", "Inference")


@pytest.mark.parametrize("certainty,provider", [("Confirmed", "Confirmed"), ("Hearsay", "Confirmed"), ("Confirmed", "Inference"),
                                                ("Hearsay", "Inference")])
def test_a_guess_cannot_be_raised(env, certainty, provider):
    out = env.offer(_views(certainty, provider), VIEWS)
    assert not out["ok"] and out["stage"] == "intake" and "providerChoice" not in out


def test_an_unmarked_opinion_is_not_confirmed(env):
    quote = "家族の協力は得にくいという印象である。"
    assert env.offer(_views("Unspecified", "Unspecified", quote), VIEWS)["stage"] == "choice"
    for certainty, provider in (("Confirmed", "Confirmed"), ("Hearsay", "Confirmed"), ("Hearsay", "Unspecified")):
        out = env.offer(_views(certainty, provider, quote), VIEWS)
        assert out["stage"] == "intake", (certainty, provider)


@pytest.mark.parametrize("mark", ["Confirmed", "Hearsay", "SelfReport", "Inference", "Unspecified"])
def test_the_receiving_side_is_never_confirmed(mark):
    from nest.gate import intake
    assert intake.receiver_certainty(mark) != "Confirmed"


# ---- 2026-12-30 の直し（河原さん。台帳 G-133）：所在地に住所を出す。見分けられない候補は選べない。1 字の名前 ----

def test_the_location_is_the_address_or_the_area_with_a_note():
    loc = org_candidates.location
    assert loc(["架空市しらさぎ区"], "架空市しらさぎ区架空町 1-1") == "架空市しらさぎ区架空町 1-1"
    assert loc(["架空市しらさぎ区"], None) == "架空市しらさぎ区（住所の登録なし）"
    assert loc(["架空市しらさぎ区"], "  ") == "架空市しらさぎ区（住所の登録なし）"
    assert loc([], None) == "区域の登録なし（住所の登録なし）"


TWIN_A = dict(C1, orgId=ORG1)
TWIN_B = dict(C1, orgId=ORG9)  # 名前も住所も同じ、別の機関


def test_candidates_with_the_same_name_and_location_are_shown_but_cannot_be_chosen(env):
    env.candidates = [TWIN_A, TWIN_B, C2]
    ch = env.offer()["providerChoice"]
    assert [(c["orgId"], c["selectable"]) for c in env.shown(ch)] == [(ORG1, False), (ORG9, False), (ORG2, True)]
    for c in env.shown(ch)[:2]:
        assert "見分けられない" in c["note"]
    assert "note" not in env.shown(ch)[2]
    out = env.confirm(ch["choiceToken"], org=TWIN_A)
    assert not out["ok"] and env.sent == []
    assert any("見分けられない" in e for e in out["errors"]), out["errors"]


def test_the_distinguishable_one_among_twins_can_still_be_chosen(env):
    env.candidates = [TWIN_A, TWIN_B, C2]
    token = env.offer()["providerChoice"]["choiceToken"]
    assert env.confirm(token, org=C2)["ok"]


def test_when_no_candidate_can_be_told_apart_there_is_no_token(env):
    env.candidates = [TWIN_A, TWIN_B]
    out = env.offer()
    assert not out["ok"] and out["stage"] == "choice" and env.sent == []
    assert out["providerChoice"]["choiceToken"] is None
    assert len(env.shown(out["providerChoice"])) == 2, "見分けられないことを職員に示す"
    assert any("見分けられない" in e for e in out["errors"]), out["errors"]


def test_same_name_with_different_addresses_can_be_told_apart(env):
    env.candidates = [C1, dict(C1, orgId=ORG9, address="架空市しらさぎ区架空町 2-2（架空）")]
    ch = env.offer()["providerChoice"]
    assert [c["selectable"] for c in env.shown(ch)] == [True, True]


def test_same_name_and_area_without_addresses_cannot_be_told_apart(env):
    a = dict(C1, address=None)
    env.candidates = [a, dict(a, orgId=ORG9)]
    ch = env.offer()["providerChoice"]
    assert [c["selectable"] for c in env.shown(ch)] == [False, False]
    assert env.shown(ch)[0]["location"] == "架空市しらさぎ区（住所の登録なし）"


def test_a_one_letter_provider_name_stops_with_a_reason(env, monkeypatch):
    def real_rule(driver, name, **kw):
        org_candidates._key(name)  # 実物と同じ：短すぎる名前は ValueError
        raise AssertionError("ここには来ない")
    monkeypatch.setattr(org_candidates, "for_involvement", real_rule)
    original = "区からの文書（2026-12-01）\n本人は 2026 年 11 月 1 日に来所した。【確認済み】\n"
    p = _proposal(providerName="区", facts=[{"quote": "本人は 2026 年 11 月 1 日に来所した。", "recordKind": "Document",
                                            "certainty": "Hearsay", "providerCertainty": "Confirmed", "informantKind": "DocumentOnly"}])
    del p["publicAssistances"]
    out = env.offer(p, original)
    assert not out["ok"] and "providerChoice" not in out and env.sent == []
    assert any("短すぎる" in e for e in out["errors"]), out["errors"]


# ---- 2026-12-30 の直し 2（河原さん。台帳 G-134）：見分ける情報（種類・サービスの種類・事業所番号） ----

def test_the_detail_puts_kind_services_and_office_numbers_in_one_line():
    d = org_candidates.detail
    assert d({"kind": "Government", "serviceTypes": []}) == "種類 Government"
    assert d({"kind": "DisabilityServiceOffice", "serviceTypes": ["生活介護", "就労継続支援B型"], "wamnetOfficeNo": "4010000001"}) == \
        "種類 障害福祉サービス事業所／サービス 就労継続支援B型・生活介護／事業所番号 4010000001（障害福祉）"
    assert d({"kind": "CareServiceOffice", "serviceTypes": [], "wamnetOfficeNo": "4010000001", "kaigoOfficeNo": "4070000002"}) == \
        "種類 介護サービス事業所／事業所番号 4010000001（障害福祉）・4070000002（介護）"
    assert d({"kind": None, "serviceTypes": []}) == "見分ける情報の登録なし"


SAME = dict(C1, address=None)  # 名前も所在地の表示も同じ二つ


@pytest.mark.parametrize("a,b,ok", [
    ({"serviceTypes": ["生活介護"]}, {"serviceTypes": ["就労継続支援B型"]}, True),       # サービスの種類で分かれる
    ({"wamnetOfficeNo": "4010000001"}, {"wamnetOfficeNo": "4010000002"}, True),          # 事業所番号で分かれる
    ({"kind": "Government"}, {"kind": "WelfareOffice"}, True),                           # 種類で分かれる
    ({"serviceTypes": ["生活介護"]}, {"serviceTypes": ["生活介護"]}, False),             # 全部同じ
])
def test_only_candidates_same_in_name_location_and_detail_cannot_be_told_apart(env, a, b, ok):
    env.candidates = [dict(SAME, **a), dict(SAME, orgId=ORG9, **b)]
    out = env.offer()
    assert [c["selectable"] for c in env.shown(out["providerChoice"])] == [ok, ok]
    assert bool(out["providerChoice"]["choiceToken"]) is ok


def test_a_twin_beyond_the_cut_makes_the_shown_one_unselectable(env):
    env.candidates = [dict(C1, twins=1), C2]  # for_involvement が、切る前の全件で数えた「同じ機関の数」
    ch = env.offer()["providerChoice"]
    assert [c["selectable"] for c in env.shown(ch)] == [False, True]
    assert "見分けられない" in env.shown(ch)[0]["note"]
    assert not env.confirm(ch["choiceToken"])["ok"] and env.sent == []


def test_a_second_tool_that_starts_at_the_same_moment_keeps_its_token(env, monkeypatch):
    """二つの道具がほぼ同時に始まると、後の方は「窓が開いていない」と見た後で、窓の鍵を取れずに止まる。
    そのときも印は残り、期限は延びず、何も書かれず、同じ印でもう一度呼べる（2026-12-31 河原さん）"""
    token = env.offer()["providerChoice"]["choiceToken"]
    expires = env.store[token]["expires"]
    monkeypatch.setattr(window, "is_open", lambda: False)  # 見たときは、まだ開いていなかった
    assert window._OPEN.acquire(blocking=False)  # その直後に、先の道具が窓を出した
    try:
        out = env.confirm(token)
    finally:
        window._OPEN.release()
    assert not out["ok"] and out["stage"] == "window" and out["window"] == "busy" and env.sent == []
    assert env.screen.calls == [], "窓は出していない"
    assert token in env.store and env.store[token]["expires"] == expires, "印は残る。期限は延ばさない"
    again = env.confirm(token)
    assert again["ok"] and len(env.sent) == 1, "同じ印で、もう一度呼べる"
    assert token not in env.store
