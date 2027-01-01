"""承認済みの記録を根拠に、事実だけを足す（台帳 G-173）を、起動した個人の側（試験用の DB。36687）で通す。NEST_LIVE_DB=1 のときだけ。
架空のデータだけ。2027-01-01 河原さん。計画 `docs/proposals/2027-01-01-add-facts-plan.md`。

道具は MCPServer を通して呼び、返った文を見る。窓は偽物（本物の窓は出さない）。確かめは件数で行い、書き込みと承認が終わるところまで見る。

- 承認済みの書面の記録に、書き漏らした禁忌を後から足せる：未確定で入る → 窓で承認 → 緊急時の照会に出る。提供元の線は一本のまま。
  窓に、記録の引用・出どころ・提供元の機関の名前が出る
- 自分の記録でも同じ。同じ原文の出し直しは止まる（二重登録）が、記録の ID を根拠にすれば足せる。推奨ケア・診断・手帳でも入る
- 足した禁忌は、根拠の記録を取り消すと一緒に外れる
- 禁忌だけを取り消した後、同じ記録を根拠に出し直せる（注意つき。窓に、前に取り消した日と理由）。承認すると緊急時に戻る
- 危険度の違う禁忌を足して承認し、古いほうを取り消すまで、緊急時の照会から禁忌が一度も消えない
- 未確定で入った禁忌は、承認の前から、緊急時の照会に「未確定」の状態つきで出る
- 二重の登録（未確定・有効・失効）、引用が一字違う、記録が未確定、ほかの本人の記録は止まり、件数が変わらない
- 混ぜた案（新しい記録からの事実と、既にある記録からの事実）が一度に入る。途中で止まる案は、何も入らない
- 人の指定で根拠を後から足す（link_evidence）は、有効な記録を、同じ本人の、有効か未確定の事実にだけ
"""
import contextlib
import json
import os
import uuid

import pytest

from tests.test_expire_live import TODAY, _approve, _expire, _ja
from tests.test_gate_write_live import _count
from tests.test_mcp_gate_live import _pending, _q, driver, setup  # noqa: F401
from tests.test_review_window_live import APPROVE, CANCEL, ORG, _put, _rec, _status, call, typed, windows
from tests.test_withdraw_live import SEEN, WHY, _emergency, _withdraw

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

PROVIDER = "架空のつばさ作業所（架空）"


def _held(driver, setup, document=False, certainty="Hearsay", approve=True):  # noqa: F811
    """有効な記録を一件置く（事実は作らない）。返り値 (記録の ID, 禁忌の根拠にする部分, 目印)"""
    word = uuid.uuid4().hex[:8]
    part = "そばを食べると息が苦しくなる（架空 %s）" % word
    quote = "母によると、%s。大きな音が苦手で、耳をふさぐ（架空 %s）。診断は自閉スペクトラム症（架空 %s）。" % (part, word, word)
    nodes = [("r", "Record", _rec(quote, certainty=certainty))]
    rels = [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"}]
    if document:
        nodes = [("r", "Record", _rec(quote, kind="Document", informantKind="DocumentOnly", providerCertainty="Confirmed")),
                 ("org", "Organization", {"orgId": ORG})]
        rels.append({"type": "PROVIDED_BY", "from": "r", "to": "org", "properties": {"nameInDocument": PROVIDER}})
    ids = _put(driver, setup, nodes, rels)
    if approve:
        _approve(driver, setup, "Record", ids["r"])
    return ids["r"], part, word


def _ng(rec, part, word, risk="LifeThreatening"):
    return {"evidenceRecordId": rec, "quote": part, "action": "そばを食べさせる（架空 %s）" % word, "riskLevel": risk}


def _add(setup, **fields):  # noqa: F811
    """既にある記録を根拠にする事実だけの案を、道具から出す（原文は空。facts の欄は無い）。返り値 (返った文, 返事)"""
    return call("submit_proposal", {"code": setup["code"], "original": "", "proposal": dict({"documentKind": "OwnCaseRecord"}, **fields)})


def _added(setup, rec, part, word, risk="LifeThreatening"):  # noqa: F811
    """禁忌を一件足す。返り値 (禁忌の ID, 返事, 返った文)"""
    text, out = _add(setup, ngActions=[_ng(rec, part, word, risk)])
    assert out["ok"] and out["pending"] == 1 and out["counts"] == {"NgAction": 1}, out
    return out["ids"]["ngAction-1"], out, text


def _window_approve(setup, target):  # noqa: F811
    """窓で承認する。返り値 (返事, 窓に出た文, 返った文)"""
    with windows(APPROVE) as screen:
        text, done = call("review_item", {"code": setup["code"], "target_id": target})
    assert done["ok"] and done["decision"] == "approved", done
    return done, "\n".join(c[4] for c in screen.calls), text


def _shown_in_emergency(driver, setup, word):  # noqa: F811
    """緊急時の照会に出る、この目印の禁忌（失効でないもの）の「危険度/状態」の一覧。未確定のものも、状態つきで出る"""
    row = _emergency(driver, setup)
    return sorted("%s/%s" % (n["riskLevel"], n["status"]) for n in row["ngActions"] if word in n["action"] and not n["expired"])


def _facts(driver, setup):  # noqa: F811
    return _count(driver, """MATCH (c:Client {clientId: $c})
                             RETURN COUNT { (c)-[:MUST_AVOID|REQUIRES|HAS_CONDITION|HAS_CERTIFICATE]->() } AS n""", c=setup["client"])


def test_a_missed_ng_action_is_added_to_an_approved_document_record(driver, setup, monkeypatch):  # noqa: F811
    from nest import resource_target
    from nest.gate import approve as ap
    monkeypatch.setattr(resource_target, "driver", lambda *a, **k: contextlib.nullcontext(None))
    monkeypatch.setattr(ap, "_org_places", lambda resource, ids: {
        o: {"name": PROVIDER, "location": "架空市みなと区", "detail": "種類 事業所"} for o in ids})
    rec, part, word = _held(driver, setup, document=True)
    records = _count(driver, "MATCH (r:Record)-[:ABOUT]->(:Client {clientId: $c}) RETURN count(r) AS n", c=setup["client"])
    before = _pending(driver)
    assert _shown_in_emergency(driver, setup, word) == []
    ng, out, text = _added(setup, rec, part, word)
    assert text.count(word) == 0 and "そば" not in text, "返事に中身が無い"
    rows = _q(driver, """MATCH (n:NgAction {ngActionId: $id})
                         RETURN n.status AS st, n.origin AS origin,
                                COUNT { (:Client {clientId: $c})-[:MUST_AVOID]->(n) } AS mine,
                                COUNT { (n)-[:EVIDENCED_BY]->(:Record {recordId: $r}) } AS evidence,
                                COUNT { (n)-[:EVIDENCED_BY]->() } AS lines""", id=ng, c=setup["client"], r=rec)
    assert rows == [{"st": "Pending", "origin": "AiExtracted", "mine": 1, "evidence": 1, "lines": 1}]
    assert _count(driver, "MATCH (r:Record)-[:ABOUT]->(:Client {clientId: $c}) RETURN count(r) AS n", c=setup["client"]) == records, \
        "新しい記録は作らない"
    assert _count(driver, "MATCH (:Record {recordId: $r})-[p:PROVIDED_BY]->() RETURN count(p) AS n", r=rec) == 1, "提供元の線は一本のまま"
    assert _pending(driver) == before + 1
    assert _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Pending"], "承認の前は、未確定として出る"
    done, shown, text2 = _window_approve(setup, ng)
    assert shown.count(part) >= 1 and shown.count("出どころ：他の機関の書面") == 1
    # 提供元の名前は、選んだ機関の行と、書面に書かれた名前の行に、一度ずつ出る（2027-01-01 河原さん。Mac で落ちた所。台帳 G-174）
    assert shown.count("  提供元（職員が選んだ機関）：%s・" % PROVIDER) == 1 and shown.count("  書面に書かれた名前：%s" % PROVIDER) == 1
    assert shown.count(PROVIDER) == 2
    assert shown.count(ORG) == 0 and text2.count(word) == 0 and text2.count(PROVIDER) == 0
    assert "older" not in done
    assert _status(driver, "NgAction", "ngActionId", ng) == "Active" and _pending(driver) == before
    assert _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Active"]


def test_the_same_original_is_stopped_but_a_fact_can_be_added_on_the_record_of_an_own_record(driver, setup):  # noqa: F811
    word = uuid.uuid4().hex[:8]
    quote = "母によると、そばを食べると息が苦しくなる（架空 %s）" % word
    original = "架空の面談記録\n- %s【伝聞】\n" % quote
    fact = {"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}
    text, out = call("submit_proposal", {"code": setup["code"], "original": original,
                                         "proposal": {"documentKind": "OwnCaseRecord", "facts": [fact]}})
    assert out["ok"], out
    rec = out["ids"]["fact-1"]
    _approve(driver, setup, "Record", rec)
    ng = {"quote": quote, "action": "そばを食べさせる（架空 %s）" % word, "riskLevel": "LifeThreatening"}
    before = _pending(driver)
    text, again = call("submit_proposal", {"code": setup["code"], "original": original,
                                           "proposal": {"documentKind": "OwnCaseRecord", "facts": [fact], "ngActions": [ng]}})
    assert again["ok"] is False and "二重登録" in "".join(again["errors"]) and _pending(driver) == before, again
    text, out = _add(setup, ngActions=[dict(ng, evidenceRecordId=rec)],
                     carePreferences=[{"evidenceRecordId": rec, "quote": quote, "category": "食事",
                                       "instruction": "そばを出さない（架空 %s）" % word}],
                     conditions=[{"evidenceRecordId": rec, "quote": quote, "name": "そばのアレルギーの疑い（架空 %s）" % word}],
                     certificates=[{"evidenceRecordId": rec, "quote": quote, "type": "Other"}])
    assert out["ok"] and out["counts"] == {"NgAction": 1, "CarePreference": 1, "Condition": 1, "Certificate": 1}, out
    assert _pending(driver) == before + 4
    assert _count(driver, "MATCH (f)-[:EVIDENCED_BY]->(:Record {recordId: $r}) WHERE f.status = 'Pending' RETURN count(f) AS n", r=rec) == 4
    done, shown, _ = _window_approve(setup, out["ids"]["ngAction-1"])
    assert shown.count(quote) >= 1 and _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Active"]


def test_an_added_ng_action_goes_with_its_record_when_the_record_is_withdrawn(driver, setup):  # noqa: F811
    rec, part, word = _held(driver, setup)
    ng, _, _ = _added(setup, rec, part, word)
    _window_approve(setup, ng)
    assert _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Active"]
    _, done, _ = _withdraw(setup, rec)
    assert done["ok"] and {"label": "NgAction", "id": ng} in done["withdrawn"], done
    assert (_status(driver, "Record", "recordId", rec), _status(driver, "NgAction", "ngActionId", ng)) == ("Inactive", "Inactive")
    assert _shown_in_emergency(driver, setup, word) == []


def test_an_ng_action_withdrawn_by_mistake_is_put_back_on_the_same_record(driver, setup):  # noqa: F811
    rec, part, word = _held(driver, setup)
    first, _, _ = _added(setup, rec, part, word)
    _window_approve(setup, first)
    _, done, _ = _withdraw(setup, first)
    assert done["ok"] and _status(driver, "Record", "recordId", rec) == "Active", "禁忌だけを取り消す。根拠の記録は有効のまま"
    assert _shown_in_emergency(driver, setup, word) == []
    gone = _count(driver, "MATCH (a:AuditLog {action: 'Inactivate', targetLabel: 'NgAction', targetId: $id}) RETURN count(a) AS n", id=first)
    second, out, text = _added(setup, rec, part, word)
    (note,) = [w for w in out["warnings"] if first in w]
    assert "前に取り消した" in note and WHY not in text and text.count(word) == 0, "注意に、理由も中身も無い"
    assert _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Pending"]
    done, shown, text2 = _window_approve(setup, second)
    assert shown.count("同じ記録を根拠に、同じ内容の禁忌が前に取り消された：%s" % first) == 1 and shown.count(WHY) == 1
    assert text2.count(WHY) == 0, "理由は、窓にだけ出る"
    assert _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Active"], "承認すると、有効として緊急時に戻る"
    assert _count(driver, "MATCH (a:AuditLog {action: 'Inactivate', targetLabel: 'NgAction', targetId: $id}) RETURN count(a) AS n",
                  id=first) == gone == 1, "取り消した数は 1 のまま"


def test_the_ng_action_never_leaves_the_emergency_list_while_its_risk_level_is_corrected(driver, setup):  # noqa: F811
    """危険度を誤って入れた禁忌を直す：正しいものを足して承認 → 古いほうを取り消す。その間、緊急時の照会から一度も消えない"""
    rec, part, word = _held(driver, setup)
    old, _, _ = _added(setup, rec, part, word, risk="Discomfort")
    _window_approve(setup, old)
    seen = [_shown_in_emergency(driver, setup, word)]
    new, out, text = _added(setup, rec, part, word, risk="LifeThreatening")
    (note,) = [w for w in out["warnings"] if old in w]
    assert "危険度の違う" in note and "Discomfort" not in text and text.count(word) == 0
    seen.append(_shown_in_emergency(driver, setup, word))
    done, shown, _ = _window_approve(setup, new)
    assert shown.count("同じ記録を根拠に、危険度の違う同じ禁忌が有効：%s（今の危険度：不快・ストレス）" % old) == 1
    assert shown.count("  承認した後に、軽いほう（不快・ストレス：%s）を取り消す（" % old) == 1  # 対象の ID と危険度（台帳 G-176）
    assert done["older"] == [{"label": "NgAction", "id": old, "status": "Active", "riskChange": "Higher"}], done
    seen.append(_shown_in_emergency(driver, setup, word))
    _, gone, _ = _withdraw(setup, old)
    assert gone["ok"] and gone["withdrawn"] == [{"label": "NgAction", "id": old}], gone
    seen.append(_shown_in_emergency(driver, setup, word))
    assert seen == [["Discomfort/Active"], ["Discomfort/Active", "LifeThreatening/Pending"],
                    ["Discomfort/Active", "LifeThreatening/Active"], ["LifeThreatening/Active"]]
    assert all(seen), "どの時点でも、禁忌が出ている"
    assert (_status(driver, "Record", "recordId", rec), _status(driver, "NgAction", "ngActionId", new)) == ("Active", "Active")


def test_a_twin_is_stopped_while_it_is_pending_active_or_expired(driver, setup):  # noqa: F811
    rec, part, word = _held(driver, setup)
    first, _, _ = _added(setup, rec, part, word)
    before, facts = _pending(driver), _facts(driver, setup)
    for state in ("未確定", "有効", "失効"):
        if state == "有効":
            _window_approve(setup, first)
            before = _pending(driver)
        if state == "失効":
            import datetime as dt
            _expire(driver, setup, "NgAction", first, TODAY - dt.timedelta(days=1))
            before = _pending(driver)
        text, out = _add(setup, ngActions=[_ng(rec, part, word)])
        assert out["ok"] is False and out["stage"] == "gate", (state, out)
        assert first in text and state in text and text.count(word) == 0, (state, text)
        assert (_pending(driver), _facts(driver, setup)) == (before, facts), state


def test_a_wrong_quote_a_pending_record_and_a_record_of_another_person_are_stopped(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    rec, part, word = _held(driver, setup)
    pending, part2, word2 = _held(driver, setup, approve=False)
    view, part3, word3 = _held(driver, setup, certainty="Inference")
    other = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": setup["admin"],
                       "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}},
                                 {"ref": "r", "label": "Record", "origin": "Human", "properties": _rec("架空 %s：ほかの本人の記録" % word)}],
                       "relationships": [{"type": "ABOUT", "from": "r", "to": "c"},
                                         {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": setup["admin"]}}]}, driver)
    assert other["ok"], other["errors"]
    before, facts = _pending(driver), _facts(driver, setup)
    cases = [(_ng(rec, part + "！", word), "引用の中に無い"), (_ng(rec, part.replace("そばを", "そば を"), word), "引用の中に無い"),
             (_ng(pending, part2, word2), "有効な記録でない"), (_ng(other["ids"]["r"], "架空 %s：ほかの本人の記録" % word, word), "有効な記録でない"),
             (_ng(view, part3, word3), "禁忌は作らない")]
    for item, why in cases:
        text, out = _add(setup, ngActions=[item])
        assert out["ok"] is False and why in text, (why, out)
        assert text.count(word) == 0 and (_pending(driver), _facts(driver, setup)) == (before, facts), why


def test_a_mixed_proposal_goes_in_at_once_or_not_at_all(driver, setup):  # noqa: F811
    rec, part, word = _held(driver, setup)
    quote = "母から、牛乳でおなかをこわすと聞いた（架空 %s）" % word
    original = "架空の面談記録\n- %s【伝聞】\n" % quote
    p = {"documentKind": "OwnCaseRecord",
         "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
         "ngActions": [{"quote": quote, "action": "牛乳を飲ませる（架空 %s）" % word, "riskLevel": "Discomfort"}, _ng(rec, part, word)]}
    before = _pending(driver)
    bad = dict(p, ngActions=[p["ngActions"][0], _ng(rec, part + "！", word)])
    text, out = call("submit_proposal", {"code": setup["code"], "original": original, "proposal": bad})
    assert out["ok"] is False and _pending(driver) == before, "途中で止まる案は、何も入らない"
    text, out = call("submit_proposal", {"code": setup["code"], "original": original, "proposal": p})
    assert out["ok"] and out["counts"] == {"Record": 1, "NgAction": 2} and _pending(driver) == before + 3, out
    ends = _q(driver, """MATCH (n:NgAction)-[:EVIDENCED_BY]->(r:Record) WHERE n.ngActionId IN $ids
                         RETURN r.recordId AS r ORDER BY r""", ids=[out["ids"]["ngAction-1"], out["ids"]["ngAction-2"]])
    assert sorted(e["r"] for e in ends) == sorted([rec, out["ids"]["fact-1"]])


def test_the_end_of_a_month_in_the_part_is_written_as_the_last_day(driver, setup):  # noqa: F811
    word = uuid.uuid4().hex[:8]
    quote = "架空 %s：受給者証は %d 年 %d 月末まで。" % (word, TODAY.year, TODAY.month)
    ids = _put(driver, setup, [("r", "Record", _rec(quote))],
               [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"}])
    _approve(driver, setup, "Record", ids["r"])
    text, out = _add(setup, certificates=[{"evidenceRecordId": ids["r"], "quote": "受給者証は %d 年 %d 月末まで" % (TODAY.year, TODAY.month),
                                           "type": "DisabilityServiceRecipientCertificate",
                                           "nextRenewalDate": "%04d-%02d" % (TODAY.year, TODAY.month)}])
    assert out["ok"], out
    import calendar
    last = "%04d-%02d-%02d" % (TODAY.year, TODAY.month, calendar.monthrange(TODAY.year, TODAY.month)[1])
    assert _q(driver, "MATCH (n:Certificate {certificateId: $id}) RETURN toString(n.nextRenewalDate) AS d",
              id=out["ids"]["certificate-1"]) == [{"d": last}]
    assert _ja(TODAY)  # 日付の書き方の補助（ほかの試験と同じもの）


def test_link_evidence_takes_only_an_active_record_of_the_same_person_and_a_live_fact(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    rec, part, word = _held(driver, setup)
    ng, _, _ = _added(setup, rec, part, word)
    later, _, _ = _held(driver, setup)
    pending, _, _ = _held(driver, setup, approve=False)

    def link(fact, record):
        return gw.link_evidence(driver, setup["admin"], {"label": "NgAction", "id": fact}, record, "req-" + uuid.uuid4().hex)

    def lines(fact):
        return _count(driver, "MATCH (:NgAction {ngActionId: $id})-[e:EVIDENCED_BY]->() RETURN count(e) AS n", id=fact)
    stopped = link(ng, pending)
    assert stopped["ok"] is False and "有効でない" in "".join(stopped["errors"]) and lines(ng) == 1
    assert link(ng, later)["ok"] and lines(ng) == 2, "未確定の事実には結べる"
    _window_approve(setup, ng)
    _, done, _ = _withdraw(setup, ng)
    assert done["ok"]
    third, _, _ = _held(driver, setup)
    gone = link(ng, third)
    assert gone["ok"] is False and "有効でも未確定でもない" in "".join(gone["errors"]) and lines(ng) == 2
    assert SEEN and json.dumps(done, ensure_ascii=False).count(WHY) == 0 and typed("x")


def test_the_data_quality_skill_counts_a_record_without_a_person_and_the_fact_on_it(driver, setup):  # noqa: F811
    """本人に結ばれていない記録と、それだけを根拠にする事実を、スキルの照会が数える（中身は返らない）"""
    from tests.test_expire_live import _read, _skill_queries
    (records,) = [q for q in _skill_queries("data-quality-agent") if "recordsWithoutPerson" in q]
    (facts,) = [q for q in _skill_queries("data-quality-agent") if "factsOnRecordsWithoutPerson" in q]

    def seen():
        rec = {r["status"]: r["recordsWithoutPerson"] for r in _read(driver, records)}
        ng = {r["status"]: r["factsOnRecordsWithoutPerson"] for r in _read(driver, facts) if r["label"] == "NgAction"}
        return rec.get("Pending", 0), ng.get("Pending", 0)
    before = seen()
    word = "架空の目印" + uuid.uuid4().hex[:8]
    # 本人に結ばれていない記録は、ゲートが止める（台帳 G-174）。試験用の DB に直接書いて準備する
    rid, nid = "REC-TEST" + uuid.uuid4().hex[:22].upper(), "NGA-TEST" + uuid.uuid4().hex[:22].upper()
    driver.execute_query(
        "CREATE (r:Record {recordId: $r, status: 'Pending', origin: 'AiExtracted', kind: 'Interview', text: $t, quote: $t, "
        "certainty: 'Hearsay', informantKind: 'Family'}) "
        "CREATE (n:NgAction {ngActionId: $n, status: 'Pending', origin: 'AiExtracted', action: $w, riskLevel: 'Discomfort'}) "
        "CREATE (n)-[:EVIDENCED_BY]->(r) WITH n MATCH (c:Client {clientId: $c}) CREATE (c)-[:MUST_AVOID]->(n)",
        {"r": rid, "n": nid, "t": word + "は苦手と聞いた", "w": word, "c": setup["client"]}, database_="neo4j")
    assert seen() == (before[0] + 1, before[1] + 1)
    # 本人に結ばれた記録を根拠にする事実は、数えない
    rec, part, mark = _held(driver, setup)
    _added(setup, rec, part, mark)
    assert seen() == (before[0] + 1, before[1] + 1)
    assert word not in json.dumps(_read(driver, records) + _read(driver, facts), ensure_ascii=False)


def test_link_evidence_does_not_take_what_was_rejected(driver, setup):  # noqa: F811
    """差し戻した記録・差し戻した事実には結ばない（2027-01-01 河原さん。止まる確かめ）"""
    from nest.gate import approve as ap
    from nest.gate import write as gw
    rec, part, word = _held(driver, setup)
    ng, _, _ = _added(setup, rec, part, word)
    back, _, _ = _held(driver, setup, approve=False)
    assert ap.reject(driver, setup["admin"], {"label": "Record", "id": back}, "req-" + uuid.uuid4().hex, reason="架空の理由で差し戻す")["ok"]

    def link(fact, record):
        return gw.link_evidence(driver, setup["admin"], {"label": "NgAction", "id": fact}, record, "req-" + uuid.uuid4().hex)

    def lines(fact):
        return _count(driver, "MATCH (:NgAction {ngActionId: $id})-[e:EVIDENCED_BY]->() RETURN count(e) AS n", id=fact)
    stopped = link(ng, back)
    assert stopped["ok"] is False and "有効でない" in "".join(stopped["errors"]) and lines(ng) == 1
    assert ap.reject(driver, setup["admin"], {"label": "NgAction", "id": ng}, "req-" + uuid.uuid4().hex, reason="架空の理由で差し戻す")["ok"]
    later, _, _ = _held(driver, setup)
    gone = link(ng, later)
    assert gone["ok"] is False and "有効でも未確定でもない" in "".join(gone["errors"]) and lines(ng) == 1
    assert "架空の理由" not in json.dumps([stopped, gone], ensure_ascii=False)


# ---- a552407 への直し（2027-01-01 河原さん。台帳 G-174） ----

def test_a_lighter_ng_action_is_shown_as_going_down_and_nobody_is_told_to_withdraw_the_heavier_one(driver, setup):  # noqa: F811
    """有効な「生命に関わる」がある所へ、同じ禁忌を「不快・ストレス」で出す。窓も返事も、重いほうを取り消すと勧めない"""
    rec, part, word = _held(driver, setup)
    heavy, _, _ = _added(setup, rec, part, word, risk="LifeThreatening")
    _window_approve(setup, heavy)
    light, out, text = _added(setup, rec, part, word, risk="Discomfort")
    (note,) = [w for w in out["warnings"] if heavy in w]
    assert "危険度が下がる" in note and "この案を差し戻す" in note and "取り消す" not in note and text.count(word) == 0
    assert _shown_in_emergency(driver, setup, word) == ["Discomfort/Pending", "LifeThreatening/Active"]
    done, shown, text2 = _window_approve(setup, light)
    assert shown.count("  危険度が下がる：生命に関わる → 不快・ストレス（同じ記録を根拠に、同じ禁忌が有効：%s）" % heavy) == 1
    assert shown.count("  今の危険度（生命に関わる：%s）が正しければ、この案を差し戻す" % heavy) == 1  # 対象の ID と危険度（台帳 G-176）
    assert "）を取り消す（" not in shown and "）を差し戻す（" not in shown
    assert done["older"] == [{"label": "NgAction", "id": heavy, "status": "Active", "riskChange": "Lower"}], done
    assert "Claude から取り消しを勧めない" in done["next"] and text2.count(word) == 0
    assert _shown_in_emergency(driver, setup, word) == ["Discomfort/Active", "LifeThreatening/Active"], "重いほうは残っている"


def test_a_pending_older_ng_action_is_rejected_and_not_withdrawn(driver, setup):  # noqa: F811
    """古いほうが未確定のとき：取り消しの案は止まる。窓と返事は「差し戻す」と案内する"""
    from nest.gate import approve as ap
    rec, part, word = _held(driver, setup)
    old, _, _ = _added(setup, rec, part, word, risk="Discomfort")  # 承認しない（未確定のまま）
    new, out, _ = _added(setup, rec, part, word, risk="LifeThreatening")
    (note,) = [w for w in out["warnings"] if old in w]
    assert "古いほうを差し戻す" in note and "取り消" not in note
    done, shown, _ = _window_approve(setup, new)
    assert shown.count("同じ記録を根拠に、危険度の違う同じ禁忌が未確定：%s（今の危険度：不快・ストレス）" % old) == 1
    assert shown.count("  承認した後に、軽いほう（不快・ストレス：%s）を差し戻す（" % old) == 1 and "）を取り消す（" not in shown  # 台帳 G-176
    assert done["older"] == [{"label": "NgAction", "id": old, "status": "Pending", "riskChange": "Higher"}], done
    text, stopped = call("submit_proposal", {"code": setup["code"], "original": "",
                                             "proposal": {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": old}]}})
    assert stopped["ok"] is False, "未確定のものは、取り消しの案が止まる"
    assert ap.reject(driver, setup["admin"], {"label": "NgAction", "id": old}, "req-" + uuid.uuid4().hex, reason="架空の理由で差し戻す")["ok"]
    assert _shown_in_emergency(driver, setup, word) == ["LifeThreatening/Active"]


def test_a_double_inside_one_proposal_is_stopped_and_nothing_goes_in(driver, setup):  # noqa: F811
    rec, part, word = _held(driver, setup)
    before, facts = _pending(driver), _facts(driver, setup)
    for pair, why in (([_ng(rec, part, word), _ng(rec, part, word)], "同じ内容の禁忌が二つ"),
                      ([_ng(rec, part, word), _ng(rec, part, word, risk="Discomfort")], "危険度だけが違う")):
        text, out = _add(setup, ngActions=pair)
        assert out["ok"] is False and "一つの案の中" in text and why in text, out
        assert text.count(word) == 0 and (_pending(driver), _facts(driver, setup)) == (before, facts)


def test_a_new_record_without_a_person_is_stopped_and_nothing_goes_in(driver, setup):  # noqa: F811
    from nest.gate import write as gw
    before = _count(driver, "MATCH (r:Record) RETURN count(r) AS n")
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": setup["admin"],
                     "nodes": [{"ref": "r", "label": "Record", "origin": "AiExtracted", "properties": _rec("架空：本人に結ばない記録")}],
                     "relationships": [{"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": setup["admin"]}}]}, driver)
    assert out["ok"] is False and any("ABOUT で結ぶ" in e for e in out["errors"]), out
    assert _count(driver, "MATCH (r:Record) RETURN count(r) AS n") == before


def test_the_window_calls_a_withdrawn_record_withdrawn_and_a_rejected_one_rejected(driver, setup):  # noqa: F811
    """取り消した記録を根拠にする未確定の禁忌：承認できない（前のまま）。窓は「取り消し済み」と出す"""
    from nest.gate import approve as ap
    rec, part, word = _held(driver, setup)
    ng, _, _ = _added(setup, rec, part, word)
    _, gone, _ = _withdraw(setup, rec)
    assert gone["ok"], gone
    with windows(CANCEL) as screen:
        text, out = call("review_item", {"code": setup["code"], "target_id": ng})
    shown = "\n".join(c[4] for c in screen.calls)
    assert "根拠の記録 %s（取り消し済み）" % rec in shown and "根拠の記録がすべて取り消し済み（%s）" % rec in shown
    assert "差し戻し済み" not in shown and out["ok"] is False
    stopped = ap.approve(driver, setup["admin"], {"label": "NgAction", "id": ng}, "req-" + uuid.uuid4().hex)
    assert stopped["ok"] is False and "すべて取り消し済み" in "".join(stopped["errors"])
    assert _status(driver, "NgAction", "ngActionId", ng) == "Pending"
    # 差し戻した記録は「差し戻し済み」
    word2 = uuid.uuid4().hex[:8]
    ids = _put(driver, setup, [("r", "Record", _rec("架空 %s：母によると、大きな音が苦手" % word2)),
                               ("ng", "NgAction", {"action": "架空の禁忌 %s" % word2, "riskLevel": "Panic"})],
               [{"type": "ABOUT", "from": "r", "to": "client"}, {"type": "AUTHORED_BY", "from": "r", "to": "staff"},
                {"type": "MUST_AVOID", "from": "client", "to": "ng"}, {"type": "EVIDENCED_BY", "from": "ng", "to": "r"}])
    back = ids["r"]
    assert ap.reject(driver, setup["admin"], {"label": "Record", "id": back}, "req-" + uuid.uuid4().hex, reason="架空の理由で差し戻す")["ok"]
    with windows(CANCEL) as screen:
        call("review_item", {"code": setup["code"], "target_id": ids["ng"]})
    shown = "\n".join(c[4] for c in screen.calls)
    assert "根拠の記録 %s（差し戻し済み）" % back in shown and "根拠の記録がすべて差し戻し済み（%s）" % back in shown
    assert "取り消し済み" not in shown
