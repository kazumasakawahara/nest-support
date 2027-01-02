"""取り消しの直し（2027-01-01 河原さん。dbee78a を Mac で確かめた後。台帳 G-171）。DB を使わない。

1. スキルの照会の並び：見出し → 照会 → 説明（逆引用符のある説明を、見出しと照会の間に置かない）。DB を使う試験の読み取りが、
   照会を見つけられること。DB を使う試験（tests/test_withdraw_live.py）が照会を選ぶ条件が、どれも一つに決まること
2. 有効から失効に変わる取り消し：最後の一枚の「確かめているもの」にも【この禁忌は、失効になる】。返事に expired（ラベルと ID）。
   next・スキル・端末にも
3. 禁忌・推奨ケアだけを取り消す窓の「残すもの」に、根拠の記録の件数の一行
4. 承認できないときの窓の文に、英語の値とラベルを出さない（ゲートの理由の文は今のまま）
5. 手本の記録二件は、同じ原文の指紋（documentHash）を持つ。Mac の手順の文
7. link_evidence は、種類が Withdraw の変更の案に結ばない
"""
import re
from pathlib import Path

import pytest

from nest import mcp_gate
from nest.gate import approve as ap
from nest.gate import intake
from nest.gate import review_window as rw
from nest.gate import write as gw
from tests.test_review_window import APPROVE, CODE, call, review, typed, world  # noqa: F401
from tests.test_review_window_text import PLACES, ev, real  # noqa: F401
from tests.test_withdraw_gate import CHP, CLIENT, CPF, EXP, EXP2, NGA, NGA2, REC, REC2, STAFF, _direct, _world
from tests.test_withdraw_window import _exp_world, _ng_world, data

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "claude-skills"
PAST, FUTURE = (EXP, "2026-11-30", "2026-12-01T00:00:00Z"), (EXP2, "2027-06-30", "2026-12-10T00:00:00Z")


def _skill(name):
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


# ---- 1. スキルの照会の並び ----

def test_the_live_test_can_find_all_fifteen_queries_of_the_read_skill():
    from tests.test_skill_results_live import _skill_queries
    found = _skill_queries()
    assert sorted(found) == list(range(1, 16))
    assert "AS confirmed" in found[9] and "UNWIND" in found[9]


@pytest.mark.parametrize("name", ["neo4j-support-db", "emergency-protocol", "visit-prep", "ecomap-generator", "onboarding-wizard",
                                  "resilience-checker"])
def test_the_words_about_the_review_query_come_after_the_query(name):
    text = _skill(name)
    (block,) = [m for m in re.finditer(r"```cypher\n(.*?)```", text, re.S) if "AS confirmed" in m.group(1)]
    before = text[:block.start()].rstrip().split("\n")
    gap = []
    for line in reversed(before):  # 照会の上を、前の照会の終わりか見出しまでさかのぼる
        if line.startswith("```") or line.startswith("#"):
            break
        gap.append(line)
    assert "`" not in "".join(gap), "見出しと照会の間に、逆引用符のある説明を置かない（%s）" % name
    after = text[block.end():]
    assert after.lstrip().startswith("領域ごとに、最後の確認（`lastReviewedAt`）") or name == "resilience-checker", name
    assert "`confirmed` が真の領域だけ" in after


def test_each_query_that_the_live_test_picks_is_exactly_one():
    from tests.test_expire_live import _skill_queries
    for name in ("emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard"):
        assert len([q for q in _skill_queries(name) if "AS confirmed" in q]) == 1, name
    assert len([q for q in _skill_queries("emergency-protocol") if "$situation" in q]) == 1
    quality = _skill_queries("data-quality-agent")
    for pick in (lambda q: "documentHash" in q, lambda q: "$days" in q and "Inactivate" in q, lambda q: "ngConfirmed" in q):
        assert len([q for q in quality if pick(q)]) == 1


# ---- 2. 有効から失効に変わる取り消し ----

def _to_expired():
    """後の失効の案（先の日）を取り消して、前の失効の案の過ぎた日に戻る"""
    return _exp_world("2027-06-30", "2027-06-30", [PAST, FUTURE], target=EXP2)


@pytest.mark.parametrize("before, after, today, expired", [
    ("2027-06-30", "2026-11-30", "2027-01-01", True), ("2027-06-30", "2027-03-31", "2027-01-01", False),
    ("2026-12-20", "2026-11-30", "2027-01-01", False), ("2026-12-20", None, "2027-01-01", False),
    ("2027-06-30", "2026-12-31", "2026-12-31", False), ("2027-06-30", "2026-12-31", "2027-01-01", True)])
def test_the_plan_names_what_turns_from_valid_to_expired(before, after, today, expired):
    rows = [(EXP2, before, "2026-12-10T00:00:00Z")] + ([(EXP, after, "2026-12-01T00:00:00Z")] if after else [])
    w = _direct(EXP2, day=before, valid_to=before, rows=rows)
    w["today"] = today
    plan = ap.withdraw_plan(w)
    assert plan["errors"] == []
    assert plan["expired"] == ([{"label": "NgAction", "id": NGA2}] if expired else [])
    assert not (plan["expired"] and plan["restored"]), "有効に戻るものと、失効に変わるものは、重ならない"


def test_a_plan_with_a_problem_names_nothing_that_turns_expired():
    plan = ap.withdraw_plan(_direct(EXP2, valid_to="2027-12-31"))
    assert plan["errors"] and plan["expired"] == []


def test_the_last_sheet_says_that_the_fact_turns_expired():
    found = data(_to_expired(), [ev(REC)])
    made = rw._found(found, rw.compose(found, PLACES))
    assert made["recap"] == ("確かめているもの：取り消しの案（承認済みの失効の案）　禁忌（生命に関わる）　卵を食べさせる"
                             "　【この禁忌は、失効になる】")
    assert "  【この禁忌は、失効になる】今日から、失効として出る" in made["text"]


def test_a_record_whose_expire_proposal_goes_says_it_on_the_last_sheet_too():
    from tests.test_withdraw_gate import _expire
    subject = {"label": "CarePreference", "id": CPF, "status": "Active", "validTo": "2027-06-30",
               "node": {"category": "落ち着く方法", "instruction": "音楽を聴いてもらう"}}
    w = _world(dependents=[_expire(EXP2, "2027-06-30", subject=subject)])
    w["expires"] = {CPF: [{"id": PAST[0], "day": PAST[1], "at": PAST[2]}, {"id": FUTURE[0], "day": FUTURE[1], "at": FUTURE[2]}]}
    w["target"]["node"] = {"kind": "Interview", "quote": "母から聞いた（架空）。"}
    plan = ap.withdraw_plan(w)
    assert plan["errors"] == [] and plan["expired"] == [{"label": "CarePreference", "id": CPF}], plan
    found = data(w, [ev(REC)])
    assert rw._found(found, rw.compose(found, PLACES))["recap"].endswith("　【この推奨ケアは、失効になる】")


@pytest.fixture
def seen(real, monkeypatch):  # noqa: F811
    w = _to_expired()
    real["raw"] = data(w, [ev(REC)])
    box = {"calls": []}

    def fake_approve(driver, staff, target_, request_id, reason, **kw):
        box["calls"].append((target_, reason))
        plan = ap.withdraw_plan(w)
        return {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
                "withdrawn": {k: plan[k] for k in ("items", "relations", "validTo", "restored", "expired", "kept")}}
    monkeypatch.setattr(ap, "approve_withdraw", fake_approve)
    rw.WITHDRAW_STORE.clear()
    real["box"] = box
    return real


def test_choosing_approve_returns_not_ok_with_the_decision_and_the_token(seen):
    """DB を使う試験の補助（tests/test_withdraw_live.py の _withdraw）が確かめる形と同じ：まだ何も書いていないので ok は偽"""
    seen["world"]["set_screen"](APPROVE)
    is_error, text, out = review(CHP)
    assert not is_error and out["ok"] is False and out["decision"] == "withdraw" and out["withdrawToken"]


def test_the_reply_names_what_turned_expired_apart_from_what_became_valid(seen):
    seen["world"]["set_screen"](APPROVE)
    _, _, first = review(CHP)
    seen["world"]["set_screen"](typed("別の人の書面を取り違えた（架空）"))
    is_error, text, out = call("withdraw_reason", {"code": CODE, "withdraw_token": first["withdrawToken"]})
    assert out["ok"] and out["decision"] == "withdrawn", out
    assert out["expired"] == [{"label": "NgAction", "id": NGA2}] and out["restored"] == []
    assert "（NgAction %s は失効に変わった）" % NGA2 in out["summary"] and "有効に戻った" not in out["summary"]
    assert "expired" in out["next"] and "失効に変わった" in out["next"]
    for word in ("卵", "2027-06-30", "2026-11-30", "取り違え"):
        assert word not in text, word


def test_the_tool_and_the_skill_tell_to_pass_it_on():
    assert "expired" in (mcp_gate.withdraw_reason.__doc__ or "") and "失効に変わった" in (mcp_gate.withdraw_reason.__doc__ or "")
    text = _skill("narrative-extractor")
    (line,) = [l for l in text.split("\n") if "`expired`" in l]
    assert "失効に変わった" in line and "職員に" in line and "ID" in line


def test_the_gate_returns_what_turned_expired(monkeypatch):
    from tests.test_withdraw_gate import WHY, _decide
    out, tx = _decide(_direct(EXP2, day="2027-06-30", valid_to="2027-06-30", rows=(PAST, FUTURE)), monkeypatch=monkeypatch)
    assert out["ok"], out["errors"]
    assert out["withdrawn"]["expired"] == [{"label": "NgAction", "id": NGA2}] and out["withdrawn"]["restored"] == []
    assert WHY not in str(out)


def test_the_terminal_prints_what_turns_and_turned_expired(capsys, monkeypatch):
    from tests.test_review_show_content import BASE, _script
    from tests.test_withdraw_read import _approve, _driver
    script = _script()
    w = _to_expired()
    monkeypatch.setattr(script.ap, "withdraw_world", lambda tx, change_id, row=None: w)
    node = dict(BASE, changeProposalId=CHP, kind="Withdraw", targetLabel="ChangeProposal", targetId=EXP2, payload="{}")
    assert script.main(["show", "--id", CHP], driver=_driver(node=node)) == 0
    out = capsys.readouterr().out
    assert "  失効に変わる：NgAction %s" % NGA2 in out and "  有効に戻る" not in out, out
    plan = ap.withdraw_plan(w)
    done = {"ok": True, "errors": [], "selfApproval": False, "relations": [], "shown": [],
            "withdrawn": {k: plan[k] for k in ("items", "relations", "validTo", "restored", "expired", "kept")}}
    code, _ = _approve(monkeypatch, ["withdraw", "--staff", STAFF, "--id", CHP, "--reason", "別の人の書面を取り違えた（架空）"], done)
    out = capsys.readouterr().out
    assert code == 0 and "失効に変わった：NgAction %s" % NGA2 in out and "有効に戻った" not in out, out


# ---- 3. 禁忌・推奨ケアだけを取り消す窓の「残すもの」 ----

KEPT_LINE = "  根拠の記録：%d 件（有効のまま残る）。記録そのものが取り違えなら、記録のほうを取り消す"


def test_the_window_of_a_fact_alone_says_that_its_records_stay():
    text = rw.compose(data(_ng_world(), [ev(REC), ev(REC2, quote="父も、卵で息が苦しくなると話した。")]), PLACES)
    assert "残すもの\n" + KEPT_LINE % 2 + "\n承認すると：この禁忌は" in text


def test_only_valid_records_are_counted_as_staying():
    text = rw.compose(data(_ng_world(), [ev(REC), ev(REC2, status="Inactive")]), PLACES)
    assert KEPT_LINE % 1 in text
    none = rw.compose(data(_ng_world(), [ev(REC, status="Inactive")]), PLACES)
    assert "根拠の記録：" not in none


def test_a_care_preference_alone_has_the_line_too_and_a_record_or_an_expire_proposal_has_not():
    w = _world("CarePreference")
    w["target"]["node"] = {"category": "落ち着く方法", "instruction": "音楽を聴いてもらう"}
    assert KEPT_LINE % 1 in rw.compose(data(w, [ev(REC)]), PLACES)
    rec = _world()
    rec["target"]["node"] = {"kind": "Interview"}
    assert "根拠の記録：" not in rw.compose(data(rec, [ev(REC)]), PLACES)
    assert "根拠の記録：" not in rw.compose(data(_exp_world(), [ev(REC)]), PLACES)


# ---- 4. 承認できないときの窓の文 ----

def _stopped():
    gone = _ng_world()
    gone["target"]["status"] = "Inactive"
    other = _ng_world()
    other["target"]["mine"] = False
    missing = _ng_world()
    missing["target"] = None
    shape = _ng_world()
    shape["change"]["payload"] = '{"validTo":"2027-01-10"}'
    subject = _exp_world()
    subject["target"]["subject"]["status"] = "Inactive"
    kind = _exp_world()
    kind["target"]["kind"] = "Withdraw"
    pending = _exp_world()
    pending["target"]["status"] = "Pending"
    return [("有効でない", gone, "有効でない（差し戻し済みか、取り消し済み）"), ("別の本人", other, "この本人の禁忌でない"),
            ("対象が無い", missing, "見つからない"), ("形", shape, "取り消しの案の形でない"),
            ("失効の対象が有効でない", subject, "失効の案の対象（禁忌・推奨ケア）が有効でない"),
            ("失効の案でない", kind, "失効の案でも交代の案でもない"), ("未確定の失効の案", pending, "有効でない（未確定）"),
            ("終わりの日が合わない", _exp_world(valid_to="2027-12-31"), "承認済みの失効の案から決まる日と合わない")]


@pytest.mark.parametrize("name, w, word", _stopped(), ids=[s[0] for s in _stopped()])
def test_the_window_of_a_plan_that_cannot_be_approved_has_no_english(name, w, word):
    found = data(w, [ev(REC)])
    made = rw._found(found, rw.compose(found, PLACES))
    text = "\n".join((made["head"], made["recap"], made["text"]))
    (line,) = [l for l in made["text"].split("\n") if l.startswith("承認できない：")]
    assert word in line and made["blocked"] is True and made["text"].endswith("差し戻すか、やめる")
    for bad in ("ChangeProposal", "NgAction", "CarePreference", "Record", "Inactive", "Pending", "Active", "Withdraw", "Expire",
                "payload", NGA, NGA2, EXP, EXP2, CLIENT):
        assert bad not in text, bad
    assert not re.search(r"[A-Za-z]{3,}", line), "承認できない理由の行に、英語の語が無い：%s" % line


def test_the_words_of_the_gate_for_the_same_stop_are_unchanged():
    gone = _ng_world()
    gone["target"]["status"] = "Inactive"
    plan = ap.withdraw_plan(gone)
    assert plan["errors"] == ["ChangeProposal %s の対象 %s は有効でない（Inactive）。取り消せるのは、有効なものだけ。差し戻す" % (CHP, NGA)]
    assert [s["kind"] for s in plan["stops"]] == ["notActive"] and len(plan["stops"]) == len(plan["errors"])


# ---- 5. 手本と Mac の手順 ----

def test_the_two_records_of_the_model_share_the_fingerprint_of_the_original():
    import json
    fixtures = ROOT / "docs" / "fixtures"
    original = (fixtures / "kakuu_withdraw_original.txt").read_text(encoding="utf-8")
    proposal = json.loads((fixtures / "kakuu_withdraw_first_proposal.json").read_text(encoding="utf-8"))
    proposal.pop("_fictional")
    proposal["clientId"] = CLIENT
    rep = intake.check(proposal, original, actor_staff_id=STAFF, request_id="req-withdraw-first")
    assert rep["ok"], rep["errors"]
    hashes = [n["properties"].get("documentHash") for n in rep["request"]["nodes"] if n["label"] == "Record"]
    assert len(hashes) == 2 and len(set(hashes)) == 1 and re.fullmatch(r"[0-9a-f]{64}", hashes[0]), "自分の記録にも、原文の指紋が付く"
    # 一件目を取り消す窓：残り一件が「残すもの」に出る
    w = _world(siblings=[{"id": REC2, "status": "Active"}])
    w["target"]["node"] = {"kind": "Interview"}
    text = rw.compose(data(w, [ev(REC)]), PLACES)
    assert "  同じ書面から入った、ほかの有効・未確定の記録：1 件。" in text


def test_the_mac_steps_say_that_one_record_of_the_same_document_is_shown():
    text = (ROOT / "docs" / "proposals" / "2027-01-01-withdraw-mac-steps.md").read_text(encoding="utf-8")
    assert "書面の指紋が無い" not in text and "**出ない**（この手本は" not in text
    (line,) = [l for l in text.split("\n") if "同じ書面から入った、ほかの有効・未確定の記録" in l]
    assert "1 件" in line and "documentHash" in line


# ---- 7. link_evidence は、取り消しの案に結ばない ----

class _Tx:
    def __init__(self, kind):
        self.kind, self.ran = kind, []

    def run(self, query, **params):
        self.ran.append(query)
        if "s:Staff" in query:
            return [{"status": "Active", "role": "Administrator"}]
        if "p.kind AS kind" in query:
            return [{"kind": self.kind}] if self.kind else []
        if "AS factStatus" in query:  # 2027-01-01（台帳 G-173）：結ぶ前の前提（有効な記録を、同じ本人の、有効か未確定の事実に）
            return [{"factStatus": "Pending" if self.kind else "Active", "recordStatus": "Active", "about": ["CLI-X"], "clients": ["CLI-X"]}]
        if "count(e) AS n" in query:
            return [{"n": 0}]
        if "CREATE (a)-[r:" in query:
            return [{"n": 1}]
        if "count(n) AS n" in query:
            return [{"n": 1}]
        return []


class _Driver:
    def __init__(self, kind):
        self.tx = _Tx(kind)

    def session(self, **kw):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_write(self, fn, *args):
        return fn(self.tx, *args)


def _written(driver):
    return [q for q in driver.tx.ran if "CREATE" in q or "MERGE" in q]


def test_evidence_cannot_be_linked_to_a_withdraw_proposal():
    driver = _Driver("Withdraw")
    out = gw.link_evidence(driver, STAFF, {"label": "ChangeProposal", "id": CHP}, REC, "req-link")
    assert not out["ok"] and _written(driver) == []
    (why,) = out["errors"]
    assert "取り消しの案" in why and "根拠" in why and CHP in why


@pytest.mark.parametrize("fact, kind", [({"label": "ChangeProposal", "id": EXP}, "Expire"), ({"label": "NgAction", "id": NGA}, None)])
def test_evidence_can_still_be_linked_to_an_expire_proposal_and_to_a_fact(fact, kind):
    driver = _Driver(kind)
    out = gw.link_evidence(driver, STAFF, fact, REC, "req-link")
    assert out["ok"], out["errors"]
    assert len(_written(driver)) >= 1

