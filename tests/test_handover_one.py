"""キーパーソンと交代（一）：正典 v0.18、終わりの日の数え方、窓の行、「確認済み」の言い方
（2027-01-02 河原さん。台帳 G-175・G-176。計画 docs/proposals/2027-01-02-handover-plan.md の 14）。DB を使わない。

- 正典 v0.18：changeKind に Handover。中身（payload）は kind・rank・until・successorPersonId の四つ。終えた続柄の状態は変えない。
  当てる処理は（二）で作るので、受付とゲートは、交代の案をまだ止める
- 終わりの日の数え方：続柄の until・関わりの endDate・役割の担い手の until・年金と手当の endDate も、
  禁忌の validTo と同じに「その日までは続き、翌日から終了」
- 終えた続柄は有効（Active）のままなので、状態だけで数えない（取り消しの窓の「残り」の数、スキルの照会）
- 順位の重なりは、期間が重なるかで見る（先の日付の交代では、前の人と次の人がどちらも有効・順位 1）
- 確認の後に終わったキーパーソンがいて、今 0 人なら「確認済み（0 件）」と言わない
- 危険度の違う同じ禁忌が二件あるとき、窓の「取り消す・差し戻す」の行に、対象の ID と危険度を書く
- approve.evidence_state の返り値は、いつも三つ
DB を使う境目の試験は tests/test_end_day_live.py。
"""
import inspect
import re
from pathlib import Path

import pytest

from nest import canon, semantics
from nest.gate import approve as ap
from nest.gate import review_window as rw
from nest.gate import validate as gv
from tests.test_add_facts import REC, _TwinTx, _window
from tests.test_expire_gate import _change, _req
from tests.test_read_skills_canon import _problems, _queries

REPO = Path(__file__).resolve().parents[1]
SCHEMA = (REPO / "docs" / "SCHEMA.md").read_text(encoding="utf-8")
SEMANTICS = (REPO / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
DATED = ["emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard", "resilience-checker",
         "data-quality-agent", "provider-search"]
STATUS = ["emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard"]  # キーパーソンの確認の状況を読む
A, B, NEW = "NGA-01AAAAAAAAAAAAAAAAAAAAAAAA", "NGA-01BBBBBBBBBBBBBBBBBBBBBBBB", "NGA-01EEEEEEEEEEEEEEEEEEEEEEEE"


def _skill(name):
    return (REPO / "claude-skills" / name / "SKILL.md").read_text(encoding="utf-8")


def _personal(skill):
    return [" ".join(q.split()) for _, side, q in _queries(skill) if side == "personal"]


# ---- 正典 v0.18 ----

def test_the_canon_is_v018_and_has_handover_with_four_payload_keys():
    assert SCHEMA.splitlines()[0] == "# nest-support スキーマ正典 — v0.18"
    assert canon.load(REPO / "docs" / "SCHEMA.md")["enums"]["changeKind"] == ["Expire", "Withdraw", "Handover"]
    assert semantics.enum_names()["changeKind"] == {"Expire": "失効", "Withdraw": "取り消し", "Handover": "交代"}
    (line,) = [l for l in SCHEMA.splitlines() if l.startswith("- 交代の案（`Handover`。v0.18")]
    for word in ("`kind`", "`rank`", "`until`", "`successorPersonId`", "四つ", "0 本・2 本以上", "G-176"):
        assert word in line, word
    assert "- v0.18（2027-01-02）" in SCHEMA, "履歴に一行"


def test_an_ended_relation_keeps_its_status_in_the_canon():
    assert "終わった関係・関わりに `until`・`endDate` と `Inactive` を書き" not in SCHEMA
    assert "終わった関係に `until` を書き（状態は変えない" in SCHEMA
    assert "`Inactivate` は、取り消しだけが使う" in SCHEMA, "監査の記録の種類は分けない（交代では書かない）"


def test_the_gate_stops_a_handover_that_points_at_a_fact_or_has_an_expire_payload():
    """交代の案は受けるようになった（台帳 G-183）。禁忌を指す・失効の payload を書いた交代の案は、形が違うので止まる"""
    rep = gv.validate(_req([_change(kind="Handover")]))
    assert not rep["ok"]
    assert any("交代の案の targetLabel は Person" in e for e in rep["errors"]), rep["errors"]
    assert any("交代の案の payload" in e for e in rep["errors"]), rep["errors"]


# ---- 終わりの日の数え方 ----

@pytest.mark.parametrize("skill", DATED)
def test_a_skill_counts_the_last_day_as_still_going(skill):
    text = _skill(skill)
    assert not re.search(r"\.(until|endDate) (>|<=) (today|date\()", text), "「今日以前なら終了」の数え方が残っている"
    assert re.search(r"\.(until|endDate) (>=|<) (today|date\()", text), "終わりの日までは続く（>= today）、翌日から終了（< today）"
    assert "今日以前" not in text, "説明の文も「昨日以前」にそろえる"


def test_public_assistance_is_counted_the_same_way():
    text = _skill("onboarding-wizard")
    assert text.count("pa.endDate >= today") == 2 and text.count("pa.endDate < today") == 1


def test_the_rule_is_written_once_in_the_semantics():
    (start,) = [i for i, l in enumerate(SEMANTICS.splitlines()) if l.startswith("### SEM-EXP-01")]
    body = "\n".join(SEMANTICS.splitlines()[start:start + 40])
    for word in ("数え方をそろえた", "その日までは続き、翌日から終了", "年金と手当", "役割の担い手", "住まい", "G-176"):
        assert word in body, word
    assert "今回はどちらも変えない" not in body


# ---- 状態だけで数えない ----

def test_the_withdraw_window_counts_only_those_who_have_not_ended():
    q = " ".join(ap.W_COUNTS.split())
    assert "kind: 'KeyPerson', status: 'Active'}]->(c) }" not in q and "kind: 'Guardianship', status: 'Active'})-[:CONCERNS]->(c) }" not in q
    for word in ("r.until IS NULL OR r.until >= today", "i.endDate IS NULL OR i.endDate >= today", "i.howEnded IN ['Ongoing', 'Unknown']",
                 "date({timezone: 'Asia/Tokyo'}) AS today"):
        assert word in q, word


def test_no_query_in_the_gate_counts_key_persons_by_status_alone():
    for path in sorted((REPO / "nest").rglob("*.py")) + sorted((REPO / "scripts").glob("*.py")):
        src = path.read_text(encoding="utf-8")
        for m in re.finditer(r"COUNT \{[^}]*RELATED_TO \{[^}]*\}[^}]*\}", src):
            assert "until" in src[m.start():m.end() + 200], "%s：続柄を状態だけで数えている（%s）" % (path.name, m.group(0)[:60])


def test_the_rank_check_looks_at_whether_the_periods_overlap():
    (q,) = [q for q in _personal("data-quality-agent") if "rank IS NULL OR n > 1" in q]
    for word in ("rt.until >= date({timezone: 'Asia/Tokyo'})", "ot.since <= rt.until", "rt.since <= ot.until", "ot.rank = rt.rank"):
        assert word in q, word
    assert "count(*) AS n" not in q and "clashes > 0" in q, "有効な線の数だけで重なりと言わない（先の日付の交代は、前の人と次の人がどちらも有効）"
    assert _problems("personal", q) == []
    assert "期間が重なる" in _skill("data-quality-agent")


# ---- 確認の後に終わった人がいて、今 0 人 ----

@pytest.mark.parametrize("skill", STATUS)
def test_a_review_before_the_last_end_does_not_make_zero_confirmed(skill):
    (q,) = [q for q in _personal(skill) if "UNWIND" in q and "'KeyPerson'" in q and "AS confirmed" in q]
    for word in ("et.kind = 'KeyPerson'", "et.status = 'Active'", "et.until < date({timezone: 'Asia/Tokyo'})", "AS ended", "AS lastEndedOn",
                 # 領域に後見を持つ 4 本は、後見の数と足すので、途中の名前が違う（visit-prep は前の形のまま。台帳 G-178）
                 "count(et) AS ended" if skill == "visit-prep" else "count(et) AS kpEnded",
                 "max(et.until) AS lastEndedOn" if skill == "visit-prep" else "max(et.until) AS kpEndedOn", "> lastEndedOn", "timezone: 'Asia/Tokyo'})})"):
        assert word in q, (skill, word)
    assert ">= lastEndedOn" not in q, "終わりの日と同じ日の確認は数えない（その日は、まだ続いていた）"
    assert re.search(r"RETURN [^;]*\bended\b[^;]*\blastEndedOn\b", q), "終わった人の数と、最後の終わりの日を返す"
    assert _problems("personal", q) == [], (skill, _problems("personal", q))
    text = _skill(skill)
    assert "未確認（終わった人が n 人）" in text and "`ended`" in text


def test_the_data_quality_skill_uses_the_same_rule_for_key_persons():
    (q,) = [q for q in _personal("data-quality-agent") if "keyPersons" in q and "guardianship" in q]
    for word in ("er.status = 'Active' AND er.until < today", "count(er) AS kpEnded", "max(er.until) AS kpEndedOn", "> kpEndedOn",
                 "kpEnded"):
        assert word in q, word
    assert _problems("personal", q) == []
    assert re.search(r"RETURN [^;]*\bkpEnded\b", q)


# ---- 窓の行：対象の ID と危険度 ----

def _risk(old_id, status, old, new):
    order = ["Discomfort", "Panic", "LifeThreatening"]
    return {"kind": "risk", "id": old_id, "status": status, "riskLevel": old, "newRiskLevel": new,
            "lower": order.index(new) < order.index(old)}


def test_with_a_lighter_and_a_heavier_one_the_window_names_which_to_keep_and_which_to_withdraw():
    text = _window([_risk(A, "Active", "LifeThreatening", "Panic"), _risk(B, "Active", "Discomfort", "Panic")])
    assert "  今の危険度（生命に関わる：%s）が正しければ、この案を差し戻す" % A in text
    assert "  承認した後に、軽いほう（不快・ストレス：%s）を取り消す（先に取り消すと、その間、緊急時に出ない）" % B in text
    assert "古いほうを" not in text, "どちらのことか分からない言い方を残さない"
    assert text.count("この案を差し戻す") == 1 and text.count("を取り消す（") == 1


def test_a_pending_lighter_one_is_named_with_its_id_and_risk_level():
    text = _window([_risk(B, "Pending", "Discomfort", "LifeThreatening")])
    assert "  承認した後に、軽いほう（不快・ストレス：%s）を差し戻す（未確定のものは、取り消しでなく差し戻しで扱う）" % B in text
    assert "を取り消す（" not in text


def test_two_lighter_ones_get_a_line_each():
    text = _window([_risk(A, "Active", "Discomfort", "LifeThreatening"), _risk(B, "Active", "Panic", "LifeThreatening")])
    assert "軽いほう（不快・ストレス：%s）を取り消す" % A in text and "軽いほう（パニックを招く：%s）を取り消す" % B in text
    assert "LifeThreatening" not in text and "Discomfort" not in text


def test_the_next_step_tells_to_ask_only_about_the_lighter_ones():
    from nest import mcp_gate
    text = mcp_gate.REVIEW_NEXT["approved"]
    assert "older の一件ずつ" in text and "ID" in text


# ---- evidence_state の返り値は、いつも三つ ----

@pytest.mark.parametrize("rows, kind", [
    ([{"id": REC, "status": "Pending"}], "pending"), ([{"id": REC, "status": "Inactive", "ended": ["Reject"]}], "rejected"),
    ([{"id": REC, "status": "Active"}], None), ([], None)])
def test_the_evidence_state_always_has_three_values(rows, kind):
    state = ap.evidence_state(_TwinTx(rows), "NgAction", "ngActionId", NEW)
    assert len(state) == 3 and state[0] == kind
    if kind == "pending":
        assert state == ("pending", [REC], None)


def test_the_readers_of_the_evidence_state_do_not_allow_two_values_any_more():
    assert "len(state)" not in inspect.getsource(ap._evidence_errors)
    assert "len(state)" not in inspect.getsource(rw._with_note)
