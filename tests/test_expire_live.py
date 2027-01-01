"""失効（禁忌・推奨ケアの終わりの日 validTo。正典 v0.16）を、起動した個人の側（試験用の DB。36687）で通す。NEST_LIVE_DB=1 のときだけ。
架空のデータだけ。2027-01-01 河原さん。台帳 G-167。計画 `docs/proposals/2027-01-01-expire-plan.md` の 7。

道具は MCPServer を通して呼び、返った文を見る。窓は偽物（本物の窓は出さない）。確かめは件数で行い、書き込みが終わるところまで見る。

- 失効の案を道具から出す → 変更の案（ChangeProposal）が未確定で一件入る。対象は変わらない
- 根拠の記録を承認し、窓で失効の案を承認 → 対象に終わりの日が書かれ、状態は有効のまま。承認の記録（AuditLog）は変更の案の一件だけ
- 窓で差し戻し → 対象はそのまま
- 既にある有効な記録を根拠にする形（evidenceRecordId）。引用が一字違えば止まる
- 同じ対象の二つ目の未確定の案・今の終わりの日と同じ日の案は止まり、先にある案の ID が返る
- 根拠が見立て（推測）だけの、禁忌の失効の案は止まる
- 境目：終わりの日が昨日＝失効、今日＝有効、明日＝有効（日本の日付）。スキルの照会をそのまま照会口に通して確かめる
- 廃棄で、変更の案も消える
"""
import datetime as dt
import os
import re
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.test_gate_write_live import _count
from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_review_window_live import APPROVE, REJECT, _audits, _put, _rec, _status, call, typed, windows

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

REPO = Path(__file__).resolve().parents[1]
TODAY = dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()
KEYS = {"NgAction": "ngActionId", "CarePreference": "carePreferenceId"}


def _ja(day):
    return "%d年%d月%d日" % (day.year, day.month, day.day)


def _approve(driver, setup, label, target_id):  # noqa: F811
    from nest.gate import approve as ap
    out = ap.approve(driver, setup["admin"], {"label": label, "id": target_id}, "req-" + uuid.uuid4().hex)
    assert out["ok"], out["errors"]


def _fact(driver, setup, label="NgAction", certainty="Hearsay"):  # noqa: F811
    """有効な記録を根拠にした、有効な禁忌（推奨ケア）を一つ置く。返り値 (記録の ID, 事実の ID, 記録の引用, 目印)"""
    word = uuid.uuid4().hex[:8]
    quote = "架空 %s：母によると、卵で息が苦しくなる" % word
    props = {"action": "卵を食べさせる（架空 %s）" % word, "riskLevel": "LifeThreatening"} if label == "NgAction" else \
        {"category": "Meal", "instruction": "卵を除いた食事にする（架空 %s）" % word}
    rel = {"type": "MUST_AVOID" if label == "NgAction" else "REQUIRES", "from": "client", "to": "f"}
    ids = _put(driver, setup, [("r", "Record", _rec(quote, certainty=certainty)), ("f", label, props)],
               [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"},
                rel, {"type": "EVIDENCED_BY", "from": "f", "to": "r"}])
    _approve(driver, setup, "Record", ids["r"])
    _approve(driver, setup, label, ids["f"])
    return ids["r"], ids["f"], quote, word


def _valid_to(driver, label, target_id):  # noqa: F811
    rows = _q(driver, "MATCH (n:%s {%s: $id}) RETURN toString(n.validTo) AS v, n.status AS s" % (label, KEYS[label]), id=target_id)
    return rows[0]["v"], rows[0]["s"]


def _changes(driver, target_id):  # noqa: F811
    return _count(driver, "MATCH (ch:ChangeProposal {targetId: $id}) RETURN count(ch) AS n", id=target_id)


def _submit_new(setup, target_id, day, word=None, certainty="Hearsay"):
    """(ア) 今回の原文の話を根拠に、失効の案を道具から出す。終わりの日は、引用に書かれた日付"""
    word = word or uuid.uuid4().hex[:8]
    quote = "架空 %s：母によると、%sまでで卵の制限は終わった" % (word, _ja(day))
    proposal = {"documentKind": "OwnCaseRecord",
                "facts": [{"quote": quote, "recordKind": "Interview", "certainty": certainty, "informantKind": "Family"}],
                "changes": [{"kind": "Expire", "targetId": target_id, "validTo": str(day), "quote": quote}]}
    mark = {"Hearsay": "【伝聞】", "Inference": "【推測】"}[certainty]
    text, out = call("submit_proposal", {"code": setup["code"], "original": "架空の補足メモ\n%s%s\n" % (quote, mark), "proposal": proposal})
    return text, out, quote


def _expire(driver, setup, label, target_id, day):  # noqa: F811
    """失効の案を出し、根拠の記録を承認し、窓で失効の案を承認する。返り値は変更の案の ID"""
    _, out, _ = _submit_new(setup, target_id, day)
    assert out["ok"], out
    change = out["ids"]["change-1"]
    (rec,) = [v for k, v in out["ids"].items() if v.startswith("REC-")]
    _approve(driver, setup, "Record", rec)
    with windows(APPROVE):
        _, done = call("review_item", {"code": setup["code"], "target_id": change})
    assert done["ok"] and done["decision"] == "approved", done
    return change


# ---- 出す → 承認 ----

def test_a_change_goes_in_as_pending_and_the_target_stays_as_it_is(driver, setup):  # noqa: F811
    _, ng, _, word = _fact(driver, setup)
    before = _pending(driver)
    text, out, _ = _submit_new(setup, ng, TODAY)
    assert out["ok"] and out["counts"] == {"ChangeProposal": 1, "Record": 1}, out
    assert out["ids"]["change-1"].startswith("CHP-") and text.count(word) == 0 and "卵" not in text, "返事に中身が無い"
    assert _pending(driver) == before + 2 and _changes(driver, ng) == 1
    assert _valid_to(driver, "NgAction", ng) == (None, "Active"), "入っただけでは、対象は変わらない"
    rows = _q(driver, """MATCH (ch:ChangeProposal {changeProposalId: $id})
                         RETURN ch.status AS st, ch.kind AS kind, ch.targetLabel AS label, ch.payload AS payload,
                                COUNT { (ch)-[:ABOUT]->(:Client {clientId: $c}) } AS about,
                                COUNT { (ch)-[:TARGETS]->(:NgAction {ngActionId: $t}) } AS targets,
                                COUNT { (ch)-[:EVIDENCED_BY]->(:Record) } AS evidence""",
              id=out["ids"]["change-1"], c=setup["client"], t=ng)
    assert rows == [{"st": "Pending", "kind": "Expire", "label": "NgAction", "payload": '{"validTo":"%s"}' % TODAY,
                     "about": 1, "targets": 1, "evidence": 1}]


def test_the_window_waits_for_the_evidence_and_then_writes_the_last_day_with_one_audit(driver, setup):  # noqa: F811
    _, ng, _, word = _fact(driver, setup)
    _, out, quote = _submit_new(setup, ng, TODAY)
    change = out["ids"]["change-1"]
    (rec,) = [v for v in out["ids"].values() if v.startswith("REC-")]
    with windows(APPROVE) as screen:
        _, first = call("review_item", {"code": setup["code"], "target_id": change})
    assert not first["ok"] and first["first"] == [rec] and len(screen.calls) == 0, "根拠の記録が未確定のうちは、窓を出さない"
    _approve(driver, setup, "Record", rec)
    audits = _count(driver, "MATCH (a:AuditLog) RETURN count(a) AS n")
    with windows(APPROVE) as screen:
        text, done = call("review_item", {"code": setup["code"], "target_id": change})
    assert done["ok"] and done["decision"] == "approved" and done["applied"] == [{"label": "NgAction", "id": ng}], done
    shown = "\n".join(c[4] for c in screen.calls)
    for part in (word, quote, str(TODAY), "今の終わりの日", "新しい終わりの日", "終わりの日の出どころ", "根拠の引用に書かれた日付"):
        assert part in shown, part
    assert text.count(word) == 0 and str(TODAY) not in text, "返事に、事実の文と日付が無い"
    assert _valid_to(driver, "NgAction", ng) == (str(TODAY), "Active"), "終わりの日が書かれ、状態は有効のまま"
    assert _status(driver, "ChangeProposal", "changeProposalId", change) == "Active"
    assert _count(driver, "MATCH (a:AuditLog) RETURN count(a) AS n") == audits + 1, "承認の記録は一件だけ"
    assert (_audits(driver, "Approve", change), _audits(driver, "Approve", ng) + _audits(driver, "Update", ng)) == (1, 1), \
        "増えたのは変更の案の Approve。対象の側には、前からある Approve の一件だけ"
    with windows(APPROVE) as screen:
        _, again = call("review_item", {"code": setup["code"], "target_id": change})
    assert not again["ok"] and len(screen.calls) == 0, "承認済みの案は窓を出さない"


def test_a_care_preference_expires_the_same_way(driver, setup):  # noqa: F811
    _, cp, _, _ = _fact(driver, setup, label="CarePreference")
    _expire(driver, setup, "CarePreference", cp, TODAY)
    assert _valid_to(driver, "CarePreference", cp) == (str(TODAY), "Active")


def test_rejecting_in_the_window_leaves_the_target(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    _, out, _ = _submit_new(setup, ng, TODAY)
    change = out["ids"]["change-1"]
    (rec,) = [v for v in out["ids"].values() if v.startswith("REC-")]
    _approve(driver, setup, "Record", rec)
    with windows(REJECT):
        _, asked = call("review_item", {"code": setup["code"], "target_id": change})
    assert asked["decision"] == "reject" and asked["rejectToken"]
    with windows(typed("架空の理由：対象が違った")):
        text, done = call("reject_reason", {"code": setup["code"], "reject_token": asked["rejectToken"]})
    assert done["ok"] and done["decision"] == "rejected" and "対象が違った" not in text
    assert _valid_to(driver, "NgAction", ng) == (None, "Active"), "差し戻せば、対象はそのまま"
    assert _status(driver, "ChangeProposal", "changeProposalId", change) == "Inactive"
    _, out, _ = _submit_new(setup, ng, TODAY)
    assert out["ok"], "差し戻した後は、同じ対象の案を出し直せる"


# ---- 既にある有効な記録を根拠にする ----

def test_a_change_on_a_held_record_needs_its_words_to_the_letter(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    word = uuid.uuid4().hex[:8]
    held = "架空 %s：主治医によると、%sの負荷試験の後は、卵を食べてよい。量は少しずつ増やす" % (word, _ja(TODAY))
    rec = _put(driver, setup, [("r", "Record", _rec(held))],
               [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"}])["r"]
    part = held[held.index("主治医"):held.index("。") + 1]

    def go(quote):
        return call("submit_proposal", {"code": setup["code"], "original": "", "proposal": {
            "documentKind": "OwnCaseRecord",
            "changes": [{"kind": "Expire", "targetId": ng, "validTo": str(TODAY), "quote": quote, "evidenceRecordId": rec}]}})
    before = _pending(driver)
    text, out = go(part)
    assert not out["ok"] and "有効な記録" in "".join(out["errors"]) and _pending(driver) == before, "未確定の記録は、根拠に指せない"
    _approve(driver, setup, "Record", rec)
    before = _pending(driver)
    text, out = go(part.replace("食べてよい", "食べられる"))
    assert not out["ok"] and out["stage"] == "intake" and "一字も違わない" in "".join(out["errors"]) and word not in text
    assert _pending(driver) == before and _changes(driver, ng) == 0
    text, out = go(part)
    assert out["ok"] and out["counts"] == {"ChangeProposal": 1} and word not in text, out
    change = out["ids"]["change-1"]
    with windows(APPROVE) as screen:
        _, done = call("review_item", {"code": setup["code"], "target_id": change})
    assert done["ok"] and done["applied"] == [{"label": "NgAction", "id": ng}], done
    assert held in "\n".join(c[4] for c in screen.calls), "窓には、記録の引用を全部出す"
    assert _valid_to(driver, "NgAction", ng) == (str(TODAY), "Active")


# ---- 止まるもの ----

def test_a_second_pending_change_and_the_same_day_are_stopped_with_the_id_of_the_first(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    _, first, _ = _submit_new(setup, ng, TODAY)
    older = first["ids"]["change-1"]
    before = _pending(driver)
    text, out, _ = _submit_new(setup, ng, TODAY + dt.timedelta(days=1))
    assert not out["ok"] and out["stage"] == "gate" and older in text and _pending(driver) == before, out
    (rec,) = [v for v in first["ids"].values() if v.startswith("REC-")]
    _approve(driver, setup, "Record", rec)
    with windows(APPROVE):
        _, done = call("review_item", {"code": setup["code"], "target_id": older})
    assert done["ok"]
    before = _pending(driver)
    text, out, _ = _submit_new(setup, ng, TODAY)
    assert not out["ok"] and out["stage"] == "gate" and "同じ日" in text and _pending(driver) == before, "今の終わりの日と同じ日の案は止まる"
    assert _changes(driver, ng) == 1


def test_a_view_alone_does_not_expire_an_ng_action_but_warns_for_a_care_preference(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    before = _pending(driver)
    text, out, _ = _submit_new(setup, ng, TODAY, certainty="Inference")
    assert not out["ok"] and "推測だけで禁忌を外さない" in text and _pending(driver) == before and _changes(driver, ng) == 0
    _, cp, _, _ = _fact(driver, setup, label="CarePreference")
    text, out, _ = _submit_new(setup, cp, TODAY, certainty="Inference")
    assert out["ok"] and any("推奨ケアの失効の案" in w for w in out["warnings"]), out


def test_a_last_day_that_is_not_in_the_evidence_is_stopped(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    word = uuid.uuid4().hex[:8]
    quote = "架空 %s：母によると、先月から卵を食べている" % word
    before = _pending(driver)
    text, out = call("submit_proposal", {"code": setup["code"], "original": "架空の面談\n%s【伝聞】\n" % quote, "proposal": {
        "documentKind": "OwnCaseRecord",
        "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
        "changes": [{"kind": "Expire", "targetId": ng, "validTo": str(TODAY), "quote": quote}]}})
    assert not out["ok"] and out["stage"] == "intake" and "補足メモ" in text and word not in text
    assert _pending(driver) == before and _changes(driver, ng) == 0


# ---- 境目（スキルの照会を、そのまま照会口に通す） ----

def _skill_queries(name):
    text = (REPO / "claude-skills" / name / "SKILL.md").read_text(encoding="utf-8")
    return re.findall(r"```cypher\n(.*?)```", text, re.S)


def _read(driver, query, **params):  # noqa: F811
    from nest import mcp_guard
    return mcp_guard.run_read(driver, query, {k: v for k, v in params.items() if "$" + k in query}, personal=True)


@pytest.mark.parametrize("offset, expired", [(-1, True), (0, False), (1, False)])
def test_the_day_itself_is_still_valid_and_the_next_day_is_expired(driver, setup, offset, expired):  # noqa: F811
    day = TODAY + dt.timedelta(days=offset)
    _, ng, _, _ = _fact(driver, setup)
    _, cp, _, _ = _fact(driver, setup, label="CarePreference")
    _expire(driver, setup, "NgAction", ng, day)
    _expire(driver, setup, "CarePreference", cp, day)
    code = setup["code"]
    # neo4j-support-db の照会 2・3
    (q2,) = [q for q in _skill_queries("neo4j-support-db") if "[:MUST_AVOID]->(n:NgAction)" in q]
    (q3,) = [q for q in _skill_queries("neo4j-support-db") if "[:REQUIRES]->(p:CarePreference)" in q]
    for query, target in ((q2, ng), (q3, cp)):
        (row,) = [r for r in _read(driver, query, code=code) if r["id"] == target]
        assert (str(row["validTo"]), row["expired"], row["status"]) == (str(day), expired, "Active")
    # emergency-protocol の照会 1
    (q1,) = [q for q in _skill_queries("emergency-protocol") if "MUST_AVOID" in q]
    (row,) = _read(driver, q1, code=code, situation="")
    assert [(str(n["validTo"]), n["expired"]) for n in row["ngActions"]] == [(str(day), expired)]
    assert [(str(p["validTo"]), p["expired"]) for p in row["carePreferences"]] == [(str(day), expired)]
    # visit-prep の照会 1
    (q,) = [q for q in _skill_queries("visit-prep") if "MUST_AVOID" in q]
    (row,) = _read(driver, q, code=code)
    assert [n["expired"] for n in row["ngActions"]] == [expired] and [p["expired"] for p in row["carePreferences"]] == [expired]
    # ecomap-generator：失効したものは図に出さず、件数だけ
    (q,) = [q for q in _skill_queries("ecomap-generator") if "MUST_AVOID" in q]
    (row,) = _read(driver, q, code=code)
    assert (len(row["ngActions"]), row["expiredNgActions"], len(row["carePreferences"]), row["expiredCarePreferences"]) == \
        ((0, 1, 0, 1) if expired else (1, 0, 1, 0))
    # onboarding-wizard：失効は active に数えない
    (q,) = [q for q in _skill_queries("onboarding-wizard") if "MUST_AVOID" in q]
    (row,) = _read(driver, q, code=code)
    (level,) = [n for n in row["ngActions"] if n["riskLevel"] == "LifeThreatening"]
    assert (level["active"], level["expired"]) == ((0, 1) if expired else (1, 0))
    assert (row["carePreferences"]["active"], row["carePreferences"]["expired"]) == ((0, 1) if expired else (1, 0))
    # data-quality-agent の照会 2・9
    (q,) = [q for q in _skill_queries("data-quality-agent") if "MUST_AVOID" in q and "ChangeProposal" not in q]
    mine = [r for r in _read(driver, q) if r["code"] == code]
    assert [(r["ng"], r["ngExpired"]) for r in mine] == [(0, 1) if expired else (1, 0)], \
        "キーパーソンも後見も無い架空の本人なので、どちらでも一行返る"
    (q,) = [q for q in _skill_queries("data-quality-agent") if "ChangeProposal {status: 'Pending'}" in q]
    (row,) = [r for r in _read(driver, q, days=30) if r["code"] == code]
    assert (row["pendingChanges"], row["ngExpired"], row["ngEndingSoon"], row["cpExpired"], row["cpEndingSoon"]) == \
        ((0, 1, 0, 1, 0) if expired else (0, 0, 1, 0, 1))


def test_an_expired_care_preference_is_not_counted_as_registered_by_the_insight_skill(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    _, cp, _, word = _fact(driver, setup, label="CarePreference")
    action = "卵を除いた食事にする（架空 %s）" % word
    for _ in range(2):
        out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": setup["admin"],
                         "nodes": [{"ref": "l", "label": "SupportLog", "origin": "Human",
                                    "properties": {"date": str(TODAY), "situation": "昼食（架空 %s）" % word, "action": action,
                                                   "effectiveness": "Effective"}}],
                         "relationships": [{"type": "ABOUT", "from": "l", "to": {"label": "Client", "id": setup["client"]}},
                                           {"type": "AUTHORED_BY", "from": "l", "to": {"label": "Staff", "id": setup["admin"]}}]}, driver)
        assert out["ok"], out["errors"]
    (q,) = [q for q in _skill_queries("insight-agent") if "alreadyCarePreference" in q]
    assert [r["alreadyCarePreference"] for r in _read(driver, q, code=setup["code"], minTimes=2)] == [True]
    _expire(driver, setup, "CarePreference", cp, TODAY - dt.timedelta(days=1))
    assert [r["alreadyCarePreference"] for r in _read(driver, q, code=setup["code"], minTimes=2)] == [False]


# ---- 廃棄 ----

def test_purging_the_person_removes_the_change_proposals(driver, setup, tmp_path):  # noqa: F811
    from nest.gate import purge
    from nest.gate import write as gw
    _, ng, _, _ = _fact(driver, setup)
    done = _expire(driver, setup, "NgAction", ng, TODAY)
    _, cp, _, _ = _fact(driver, setup, label="CarePreference")
    _, out, _ = _submit_new(setup, cp, TODAY)
    waiting = out["ids"]["change-1"]
    mine = "MATCH (ch:ChangeProposal) WHERE ch.changeProposalId IN $ids RETURN count(ch) AS n"
    assert _count(driver, mine, ids=[done, waiting]) == 2
    kept = gw.record_retention(driver, setup["admin"], setup["client"], str(TODAY), "Delete", "架空：保存の期間を過ぎた",
                               "req-" + uuid.uuid4().hex)
    assert kept["ok"], kept["errors"]
    out = purge.purge(driver, setup["admin"], setup["code"], write=True, confirm=setup["code"], voice_root=tmp_path)
    assert out["ok"] and out["written"], out["errors"]
    assert _count(driver, mine, ids=[done, waiting]) == 0, "承認済みの案も、未確定の案も消える"
    assert _count(driver, "MATCH (n:NgAction {ngActionId: $id}) RETURN count(n) AS n", id=ng) == 0


# ---- 名前のある架空の人（端末の道具で入れ、窓に名前が出る。計画の 8） ----

def test_the_named_fictional_person_goes_in_by_the_terminal_tool_and_the_window_shows_the_name(driver, setup, tmp_path, capsys):  # noqa: F811
    import json
    import sys
    sys.path.insert(0, str(REPO / "scripts"))
    import submit_proposal
    root = REPO / "docs" / "fixtures"
    proposal = json.loads((root / "kakuu_hanako_proposal.json").read_text(encoding="utf-8"))
    proposal.pop("_fictional")
    # 同じ原文を何度流しても「同じ引用」で止まらないよう、試験ごとに目印を足す（名前と形は手本のまま）
    word = uuid.uuid4().hex[:8]
    original = (root / "kakuu_hanako_original.txt").read_text(encoding="utf-8")
    for f in proposal["facts"]:
        original = original.replace(f["quote"], f["quote"][:-1] + "（架空 %s）。" % word)
        f["quote"] = f["quote"][:-1] + "（架空 %s）。" % word
    proposal["newPeople"][0]["relation"]["quote"] = proposal["facts"][0]["quote"]
    (tmp_path / "p.json").write_text(json.dumps(proposal, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "o.txt").write_text(original, encoding="utf-8")
    before = _pending(driver)
    code = submit_proposal.main(["--staff", setup["admin"], "--code", setup["code"], "--original", str(tmp_path / "o.txt"),
                                 "--proposal", str(tmp_path / "p.json")], driver=driver)
    said = capsys.readouterr().out
    assert code == 0 and "未確定（Pending）で入れた：3 件" in said and "花子" not in said, said
    assert _pending(driver) == before + 3
    rows = _q(driver, """MATCH (p:Person)-[t:RELATED_TO {kind: 'Parent'}]->(:Client {clientId: $c})
                         RETURN p.personId AS id, t.evidenceRecordIds AS evidence""", c=setup["client"])
    assert len(rows) == 1 and len(rows[0]["evidence"]) == 1
    person, (evidence,) = rows[0]["id"], rows[0]["evidence"]
    other = [r["id"] for r in _q(driver, "MATCH (r:Record)-[:TOLD_BY]->(:Person {personId: $p}) RETURN r.recordId AS id", p=person)
             if r["id"] != evidence]
    assert len(other) == 1
    _approve(driver, setup, "Record", evidence)
    with windows(APPROVE) as screen:
        text, done = call("review_item", {"code": setup["code"], "target_id": person})
    assert done["ok"] and done["decision"] == "approved", done
    shown = "\n".join(c[4] for c in screen.calls)
    for part in ("架空 花子", "かくう はなこ", proposal["facts"][0]["quote"], "ほかの記録：1 件"):
        assert part in shown, part
    assert proposal["facts"][1]["quote"] not in shown, "続柄の根拠でない記録は、件数だけ"
    for part in ("花子", "はなこ", word):
        assert part not in text, "返事に、名前も中身も無い"
    assert _status(driver, "Person", "personId", person) == "Active"


# ---- 引用に、違う日付が二つ以上ある（終わりの日の取り違え。2027-01-01 河原さん。台帳 G-168） ----

def test_a_quote_with_two_dates_goes_in_with_a_warning_and_the_window_tells_both_days(driver, setup):  # noqa: F811
    _, ng, _, _ = _fact(driver, setup)
    word = uuid.uuid4().hex[:8]
    seen, until = TODAY - dt.timedelta(days=12), TODAY + dt.timedelta(days=89)
    quote = "架空 %s：%sの受診で、卵の制限は%sまで続けるように言われた" % (word, _ja(seen), _ja(until))
    text, out = call("submit_proposal", {"code": setup["code"], "original": "架空の補足メモ\n%s【伝聞】\n" % quote, "proposal": {
        "documentKind": "OwnCaseRecord",
        "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
        "changes": [{"kind": "Expire", "targetId": ng, "validTo": str(seen), "quote": quote}]}})
    assert out["ok"] and len([w for w in out["warnings"] if "日付が二つ以上" in w]) == 1, out
    for part in (word, str(seen), str(until), _ja(seen), "卵"):
        assert part not in text, "返事の注意に、日付と事実の文が無い"
    change = out["ids"]["change-1"]
    (rec,) = [v for v in out["ids"].values() if v.startswith("REC-")]
    _approve(driver, setup, "Record", rec)
    with windows(REJECT) as screen:
        _, asked = call("review_item", {"code": setup["code"], "target_id": change})
    shown = "\n".join(c[4] for c in screen.calls)
    assert "引用に日付が 2 つ以上ある（%s・%s）。終わった日がどれかを、引用で確かめる" % (seen, until) in shown
    assert asked["decision"] == "reject" and _valid_to(driver, "NgAction", ng) == (None, "Active")
    # (イ)：承認済みの同じ記録を根拠に指しても、同じ注意が出る
    with windows(typed("架空の理由：まだ続いている")):
        _, done = call("reject_reason", {"code": setup["code"], "reject_token": asked["rejectToken"]})
    assert done["ok"]
    text, out = call("submit_proposal", {"code": setup["code"], "original": "", "proposal": {
        "documentKind": "OwnCaseRecord",
        "changes": [{"kind": "Expire", "targetId": ng, "validTo": str(seen), "quote": quote[quote.index("卵の制限"):], "evidenceRecordId": rec}]}})
    assert out["ok"] and len([w for w in out["warnings"] if "日付が二つ以上" in w]) == 1 and str(until) not in text, out
