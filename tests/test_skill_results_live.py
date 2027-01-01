"""止まる点 E-2（2026-11-06 河原さん）：架空の本人（displayCode あり）を一人ゲートで入れ、neo4j-support-db の照会 15 本を
読み取りの包み（mcp_guard.run_read）に通して、結果の中身が期待どおりかを確かめる。NEST_LIVE_DB=1 のときだけ。

    NEST_LIVE_DB=1 uv run pytest -q tests/test_skill_results_live.py

入れるのは架空のものだけ。資源の側には触れない。ほかの読み取りのスキルの照会も、この本人の仮名で包みを通す。
"""
import datetime as dt
import os
import re
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import admin, driver  # noqa: E402,F401  フィクスチャ
from tests.test_read_skills_canon import LIVE_PARAMS, SKILLS, _queries  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
ORG = "ORG-01HZZZZZZZZZZZZZZZZZZZZZZZ"
TODAY = dt.date.today()


def _skill_queries():
    text = (REPO / "claude-skills" / "neo4j-support-db" / "SKILL.md").read_text(encoding="utf-8")
    found = {}
    for m in re.finditer(r"### (\d+)\.[^\n]*\n(?:[^`]*?)```cypher\n(.*?)```", text, re.S):
        found[int(m.group(1))] = m.group(2)
    return found


Q = _skill_queries()


def _rec(text, **more):
    return dict({"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}, **more)


@pytest.fixture(scope="module")
def fictional(driver, admin):
    """架空の本人と、15 本の照会がそれぞれ何かを返すだけの記録。返り値は ID と仮名"""
    from nest.gate import write as gw
    mark = uuid.uuid4().hex[:8]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}],
                     "relationships": []}, driver)
    assert out["ok"], out["errors"]
    client = {"label": "Client", "id": out["ids"]["c"]}
    staff = {"label": "Staff", "id": admin}
    h = lambda ref, label, props: {"ref": ref, "label": label, "origin": "Human", "properties": props}  # noqa: E731
    nodes = [
        h("r0", "Record", _rec("架空の話 %s：母によると、エビを食べると息が苦しくなる" % mark, heardOn=str(TODAY))),
        h("r1", "Record", _rec("架空の話 %s：父によると、エビは平気だった" % mark)),
        h("cd", "Condition", {"name": "架空の特性 %s" % mark}),
        h("ng", "NgAction", {"action": "エビを食べさせる", "riskLevel": "LifeThreatening", "reason": "息が苦しくなる"}),
        h("ng2", "NgAction", {"action": "大きな音を立てる", "riskLevel": "Panic"}),
        h("cp", "CarePreference", {"category": "食事", "instruction": "献立を先に見せる", "priority": "High"}),
        h("w", "Wish", {"content": "架空の願い：海を見に行きたい"}),
        h("hi", "LifeHistory", {"episode": "架空の出来事：引っ越し", "era": "学齢期"}),
        h("ct", "Certificate", {"type": "IntellectualDisabilityHandbook", "grade": "B",
                                "nextRenewalDate": str(TODAY + dt.timedelta(days=30))}),
        h("pa", "PublicAssistance", {"type": "DisabilityBasicPension"}),
        h("s1", "SupportLog", {"date": str(TODAY - dt.timedelta(days=1)), "situation": "食事", "action": "献立を先に見せた",
                               "effectiveness": "Effective"}),
        h("s2", "SupportLog", {"date": str(TODAY - dt.timedelta(days=2)), "situation": "食事", "action": "献立を先に見せた",
                               "effectiveness": "Effective"}),
        h("p", "Person", {}),
        h("i", "Involvement", {"kind": "ServiceProvision", "howEnded": "Ongoing", "certainty": "Hearsay",
                               "serviceTypeName": "生活介護"}),
        h("org", "Organization", {"orgId": ORG}),
    ]
    rels = [{"type": "ABOUT", "from": r, "to": client} for r in ("r0", "r1", "s1", "s2")]
    rels += [{"type": "AUTHORED_BY", "from": r, "to": staff} for r in ("r0", "r1", "s1", "s2")]
    rels += [{"type": "TOLD_BY", "from": "r0", "to": "p"},
             {"type": "HAS_CONDITION", "from": client, "to": "cd"},
             {"type": "MUST_AVOID", "from": client, "to": "ng"}, {"type": "MUST_AVOID", "from": client, "to": "ng2"},
             {"type": "IN_CONTEXT", "from": "ng", "to": "cd"},
             {"type": "EVIDENCED_BY", "from": "ng", "to": "r0"}, {"type": "EVIDENCED_BY", "from": "ng2", "to": "r0"},
             {"type": "REQUIRES", "from": client, "to": "cp"}, {"type": "RESPONDS_TO", "from": "cp", "to": "cd"},
             {"type": "EVIDENCED_BY", "from": "cp", "to": "r0"},
             {"type": "HAS_WISH", "from": client, "to": "w"}, {"type": "HAS_HISTORY", "from": client, "to": "hi"},
             {"type": "HAS_CERTIFICATE", "from": client, "to": "ct"}, {"type": "RECEIVES", "from": client, "to": "pa"},
             {"type": "CONCERNS", "from": "i", "to": client}, {"type": "HAS_INVOLVEMENT", "from": "org", "to": "i"},
             {"type": "CONTRADICTS", "from": "r1", "to": "ng", "properties": {"claim": "エビは平気だったという話がある"}}]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": nodes, "relationships": rels},
                    driver)
    assert out["ok"], out["errors"]
    ids = dict(out["ids"], client=client["id"])
    # キーパーソン（根拠の記録の ID が要るので二つ目の依頼）・承認待ちの AI 由来の記録・確認の記録。
    # 2026-11-12 河原さん（案 B）：AI 由来の記録と職員が作る続柄は別の依頼に分ける（混ぜると止まる。正典 v0.14 §7。台帳 G-102）
    out2 = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": [],
                      "relationships": [{"type": "RELATED_TO", "from": {"label": "Person", "id": ids["p"]}, "to": client,
                                         "properties": {"kind": "KeyPerson", "certainty": "Hearsay", "rank": 1,
                                                        "evidenceRecordIds": [ids["r0"]], "status": "Active"}}]},
                     driver)
    assert out2["ok"], out2["errors"]
    out3 = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                      "nodes": [{"ref": "ai", "label": "Record", "origin": "AiExtracted",
                                 "properties": _rec("架空の話 %s：未確定の話" % mark)}],
                      "relationships": [{"type": "ABOUT", "from": "ai", "to": client},
                                        {"type": "AUTHORED_BY", "from": "ai", "to": staff}]},
                     driver)
    assert out3["ok"], out3["errors"]
    ids["ai"] = out3["ids"]["ai"]
    rv = gw.record_review(driver, admin, client["id"], "Guardianship", dt.datetime.now(dt.timezone.utc).isoformat(),
                          "Family", [ids["r0"]], "req-" + uuid.uuid4().hex)
    assert rv["ok"], rv["errors"]
    from nest import mcp_guard
    rows = mcp_guard.run_read(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code",
                              {"id": client["id"]}, personal=True)
    ids["code"] = rows[0]["code"]
    return ids


def _run(driver, n, **params):
    from nest import mcp_guard
    q = Q[n]
    return mcp_guard.run_read(driver, q, {k: v for k, v in params.items() if "$" + k in q}, personal=True)


def test_there_are_fifteen_queries():
    assert sorted(Q) == list(range(1, 16))


def test_q01_list_has_the_code(driver, fictional):
    # 2026-11-12 河原さん：q13 と同じ直し方。照会 1 は仮名の順で、包みの上限（500 行）を超えると試験の本人が返らないことがある。
    # 照会 1 の条件と返す形はそのままに、試験が入れた本人で絞る（スキルは変えない）
    from nest import mcp_guard
    head = "WHERE c.status IN ['Active', 'Pending']\n"
    assert Q[1].count(head) == 1
    q = Q[1].replace(head, "WHERE c.status IN ['Active', 'Pending'] AND c.displayCode = $code\n")
    assert {"code": fictional["code"], "status": "Active"} in mcp_guard.run_read(driver, q, {"code": fictional["code"]}, personal=True)


def test_q02_ngactions_lifethreatening_first_with_evidence_and_contradiction(driver, fictional):
    rows = _run(driver, 2, code=fictional["code"])
    assert [r["riskLevel"] for r in rows] == ["LifeThreatening", "Panic"]
    top = rows[0]
    assert top["action"] == "エビを食べさせる" and top["status"] == "Active"
    assert [e["recordId"] for e in top["evidence"]] == [fictional["r0"]] and top["evidence"][0]["certainty"] == "Hearsay"
    assert top["openContradictions"] == 1 and len(top["conditions"]) == 1
    assert rows[1]["openContradictions"] == 0


def test_q03_carepreference_with_condition(driver, fictional):
    [row] = _run(driver, 3, code=fictional["code"])
    assert row["instruction"] == "献立を先に見せる" and row["priority"] == "High"
    assert len(row["conditions"]) == 1 and row["evidence"][0]["recordId"] == fictional["r0"]


def test_q04_conditions_wishes_history(driver, fictional):
    [row] = _run(driver, 4, code=fictional["code"])
    assert [w["content"] for w in row["wishes"]] == ["架空の願い：海を見に行きたい"]
    assert [h["era"] for h in row["history"]] == ["学齢期"] and row["conditions"][0]["status"] == "Active"


def test_q05_keyperson_rank_and_evidence(driver, fictional):
    [row] = _run(driver, 5, code=fictional["code"])
    assert row["personId"] == fictional["p"] and row["kind"] == "KeyPerson" and row["rank"] == 1
    assert row["evidenceRecordIds"] == [fictional["r0"]]


def test_q06_involvement_with_org(driver, fictional):
    [row] = _run(driver, 6, code=fictional["code"])
    assert row["kind"] == "ServiceProvision" and row["orgId"] == ORG and row["service"] == "生活介護"


def test_q07_certificate_and_assistance(driver, fictional):
    [row] = _run(driver, 7, code=fictional["code"])
    assert [c["type"] for c in row["certificates"]] == ["IntellectualDisabilityHandbook"]
    assert [a["type"] for a in row["assistance"]] == ["DisabilityBasicPension"]


def test_q08_renewal_within_days(driver, fictional):
    rows = _run(driver, 8, days=60)
    assert any(r["code"] == fictional["code"] for r in rows)
    assert not any(r["code"] == fictional["code"] for r in _run(driver, 8, days=10))


def test_q09_review_domain(driver, fictional):
    rows = _run(driver, 9, code=fictional["code"])
    # 2027-01-01（台帳 G-170）：照会 9 は、どの領域も一行ずつ返す（取り消した数と、確認済みと言えるかを一緒に）
    assert len(rows) == 6 and [r["domain"] for r in rows if r["lastReviewedAt"] is not None] == ["Guardianship"]
    (row,) = [r for r in rows if r["domain"] == "Guardianship"]
    assert row["informantKinds"] == ["Family"] and row["confirmed"] is True and row["withdrawn"] == 0
    assert [r for r in rows if r["domain"] != "Guardianship" and (r["confirmed"] or r["withdrawn"])] == []


def test_q10_supportlogs_newest_first(driver, fictional):
    rows = _run(driver, 10, code=fictional["code"], limit=5)
    assert [r["id"] for r in rows] == [fictional["s1"], fictional["s2"]]


def test_q11_effective_pattern(driver, fictional):
    assert _run(driver, 11, code=fictional["code"]) == [
        {"situation": "食事", "action": "献立を先に見せた", "times": 2, "lastDate": str(TODAY - dt.timedelta(days=1))}]


def test_q12_evidence_and_told_by(driver, fictional):
    [row] = _run(driver, 12, code=fictional["code"], id=fictional["ng"])
    assert row["recordId"] == fictional["r0"] and row["toldBy"] == fictional["p"] and row["kind"] == "Interview"


def test_q13_pending_ai_record_listed(driver, fictional):
    # 2026-11-12 河原さん：DB 全体の件数に左右されない確かめ方にする。照会 13 は古い順で、包みの上限（500 行）を超えると
    # 新しいものが返らない。照会 13 の条件と返す形はそのままに、試験が入れた本人で絞る（スキルは変えない）
    from nest import mcp_guard
    head = "MATCH (n {status: 'Pending', origin: 'AiExtracted'})\n"
    assert Q[13].count(head) == 1
    q = Q[13].replace(head, head + "MATCH (n)-[:ABOUT]->(:Client {displayCode: $code})\n")
    rows = mcp_guard.run_read(driver, q, {"code": fictional["code"]}, personal=True)
    assert {"label": "Record", "id": fictional["ai"]} in [{"label": r["label"], "id": r["id"]} for r in rows]


def test_q14_open_contradiction(driver, fictional):
    [row] = _run(driver, 14, code=fictional["code"])
    assert row["label"] == "NgAction" and row["recordId"] == fictional["r1"] and row["claim"]


def test_q15_audit_log(driver, fictional):
    rows = _run(driver, 15, code=fictional["code"], limit=100)
    assert rows and all(r["staffId"] for r in rows)
    # 操作の記録は対象のノードに結ばれる。本人そのものだけでなく、本人につながる禁忌・記録などの操作も出る
    assert {"Create", "RaiseContradiction", "LinkEvidence"} <= {r["action"] for r in rows}
    assert {"Client", "NgAction", "Record"} <= {r["targetLabel"] for r in rows}


def test_emergency_query_returns_every_ngaction_whatever_the_situation(driver, fictional):
    # 2026-12-22 河原さん：状況の言葉がパニックの禁忌だけに当てはまっても、生命に関わる禁忌を落とさず先頭に出す
    from nest import mcp_guard
    [q] = [q for _, side, q in _queries("emergency-protocol") if side == "personal" and "$situation" in q]
    for situation, marked in (("", []), ("音", ["Panic"]), ("エビ", ["LifeThreatening"]), ("当てはまらない言葉", [])):
        [row] = mcp_guard.run_read(driver, q, {"code": fictional["code"], "situation": situation}, personal=True)
        assert [n["riskLevel"] for n in row["ngActions"]] == ["LifeThreatening", "Panic"], situation
        assert [n["riskLevel"] for n in row["ngActions"] if n["matchesSituation"]] == marked, situation
        assert [p["instruction"] for p in row["carePreferences"]] == ["献立を先に見せる"], situation


def test_emergency_query_marks_panic_ngactions_when_the_situation_says_panic(driver, fictional):
    # 2026-12-23 河原さん：状況の言葉に「パニック」があれば、危険度がパニックの禁忌にも印を付ける。全部出すことと並び順は変えない
    from nest import mcp_guard
    [q] = [q for _, side, q in _queries("emergency-protocol") if side == "personal" and "$situation" in q]
    for situation in ("パニック", "パニックです", "外出先でパニックになった"):
        [row] = mcp_guard.run_read(driver, q, {"code": fictional["code"], "situation": situation}, personal=True)
        assert [n["riskLevel"] for n in row["ngActions"]] == ["LifeThreatening", "Panic"], situation
        assert [n["riskLevel"] for n in row["ngActions"] if n["matchesSituation"]] == ["Panic"], situation


def test_insight_overview_returns_clients_without_recent_logs(driver, admin, fictional):
    # 2026-12-22 河原さん：期間内に記録の無い本人と、記録が一度も無い本人を落とさない。読み取りの上限（500 行）に左右されないよう本人で絞る
    from nest import mcp_guard
    from nest.gate import write as gw
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}],
                     "relationships": []}, driver)
    assert out["ok"], out["errors"]
    [found] = mcp_guard.run_read(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code",
                                 {"id": out["ids"]["c"]}, personal=True)
    [q] = [q for _, side, q in _queries("insight-agent") if side == "personal" and "lastLog" in q]
    head = "MATCH (c:Client)\nWHERE c.status IN ['Active', 'Pending']\n"
    assert q.count(head) == 1
    q = q.replace(head, "MATCH (c:Client)\nWHERE c.status IN ['Active', 'Pending'] AND c.displayCode = $code\n")
    yesterday = str(TODAY - dt.timedelta(days=1))
    for code, days, want in ((fictional["code"], 60, ("Recorded", 2, yesterday)), (fictional["code"], 0, ("NoRecentLog", 0, yesterday)),
                             (found["code"], 60, ("NeverRecorded", 0, None))):
        [row] = mcp_guard.run_read(driver, q, {"code": code, "days": days}, personal=True)
        assert (row["state"], row["logs"], row["lastLog"]) == want


@pytest.fixture(scope="module")
def household(driver, admin):
    """resilience-checker 用の架空の世帯。役割 11 に、担い手と代わりの組み合わせを一つずつ置く。返り値は ID と仮名"""
    from nest import mcp_guard
    from nest.gate import approve as ga
    from nest.gate import write as gw
    mark = uuid.uuid4().hex[:8]
    day = lambda n: str(TODAY + dt.timedelta(days=n))  # noqa: E731
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}}],
                     "relationships": []}, driver)
    assert out["ok"], out["errors"]
    client = {"label": "Client", "id": out["ids"]["c"]}
    h = lambda ref, label, props: {"ref": ref, "label": label, "origin": "Human", "properties": props}  # noqa: E731
    roles = {"meal": "食事の用意", "medicine": "服薬", "money": "金銭の管理", "ride": "送迎", "bath": "入浴",
             "watch": "見守り", "calm": "パニックのときの対応", "daily": "身の回り", "laundry": "洗濯", "shopping": "買い物",
             "clinic": "通院の付き添い"}
    people = ("mother", "father", "exparent", "nodate", "sibling", "exhelper", "untied", "aunt", "stepparent", "future", "voided",
              "endstoday")
    nodes = [h("rec", "Record", _rec("架空の話 %s：母によると、家のことは母がしている" % mark))]
    nodes += [h(p, "Person", {}) for p in people]
    nodes += [h(ref, "CareRole", {"name": name, "priority": "High" if ref == "meal" else "Medium"}) for ref, name in roles.items()]
    nodes += [h("lapsed", "Involvement", {"kind": "ServiceProvision", "howEnded": "Lapsed", "certainty": "Hearsay"}),
              h("unknown", "Involvement", {"kind": "ServiceProvision", "howEnded": "Unknown", "certainty": "Hearsay"}),
              h("soon", "Involvement", {"kind": "ServiceProvision", "howEnded": "Ongoing", "certainty": "Hearsay",
                                        "startDate": day(1)}),
              h("org", "Organization", {"orgId": ORG})]
    staff = {"label": "Staff", "id": admin}
    rel = lambda who, kind, **more: {"type": "RELATED_TO", "from": who, "to": client, "properties": dict(  # noqa: E731
        {"kind": kind, "certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active"}, **more)}
    rels = [{"type": "ABOUT", "from": "rec", "to": client}, {"type": "AUTHORED_BY", "from": "rec", "to": staff},
            {"type": "TOLD_BY", "from": "rec", "to": "untied"},
            rel("mother", "Parent"), rel("father", "Parent", until=day(1)),
            rel("exparent", "Parent", status="Inactive", until=day(-1)), rel("nodate", "Parent", status="Inactive"),
            rel("endstoday", "Parent", status="Inactive", until=day(0)),  # 終わりの日が今日：その日までは続く（SEM-HND-01）
            rel("sibling", "Sibling"), rel("sibling", "KeyPerson", rank=1),
            rel("exhelper", "Helper", status="Inactive", until=day(-1)),
            rel("aunt", "OtherRelative", status="Inactive", until=day(-1)),
            rel("stepparent", "Parent", status="Inactive", until=day(-1)), rel("stepparent", "KeyPerson", rank=2),
            rel("future", "Helper", since=day(1)), rel("voided", "Parent", status="Inactive", until=day(1))]
    rels += [{"type": "ROLE_FOR", "from": ref, "to": client} for ref in roles]
    rels += [{"type": "CONCERNS", "from": i, "to": client} for i in ("lapsed", "unknown", "soon")]
    rels += [{"type": "HAS_INVOLVEMENT", "from": "org", "to": i} for i in ("lapsed", "unknown", "soon")]
    performs = {"meal": {}, "medicine": {}, "money": {}, "ride": {"until": day(-1)}, "watch": {"until": day(1)}, "calm": {},
                "daily": {}}  # 入浴（bath）は担い手の登録なし
    rels += [{"type": "PERFORMS", "from": "mother", "to": ref, "properties": props} for ref, props in performs.items()]
    # 続柄がすべて終わった人（aunt）、親の続柄だけ終わった人（stepparent）、続柄の登録が無い人（untied）、開始前の人（future）
    rels += [{"type": "PERFORMS", "from": who, "to": ref, "properties": props} for who, ref, props in (
        ("aunt", "laundry", {}), ("stepparent", "shopping", {}), ("untied", "clinic", {}), ("future", "clinic", {"since": day(1)}))]
    backups = [("meal", "sibling"), ("meal", "mother"), ("medicine", "father"), ("money", "mother"), ("ride", "lapsed"),
               ("ride", "exhelper"), ("watch", "unknown"), ("calm", "untied"), ("laundry", "stepparent"), ("shopping", "future"),
               ("clinic", "soon")]  # 身の回り（daily）は代わりの登録なし
    rels += [{"type": "CAN_BE_PERFORMED_BY", "from": ref, "to": who} for ref, who in backups]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": nodes, "relationships": rels},
                    driver)
    assert out["ok"], out["errors"]
    ids = dict(out["ids"], client=client["id"])
    # AI 由来の人（親の続柄つき）を入浴の代わりに結び、却下する：人も続柄も Inactive になる（正典 v0.14 §7）
    out2 = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                      "nodes": [{"ref": "ai", "label": "Person", "origin": "AiExtracted", "properties": {}}],
                      "relationships": [{"type": "RELATED_TO", "from": "ai", "to": client,
                                         "properties": {"kind": "Parent", "certainty": "Hearsay", "evidenceRecordIds": [ids["rec"]]}},
                                        {"type": "CAN_BE_PERFORMED_BY", "from": {"label": "CareRole", "id": ids["bath"]}, "to": "ai"}]},
                     driver)
    assert out2["ok"], out2["errors"]
    ids["rejected"] = out2["ids"]["ai"]
    gone = ga.reject(driver, admin, {"label": "Person", "id": ids["rejected"]}, "req-" + uuid.uuid4().hex)
    assert gone["ok"], gone["errors"]
    rows = mcp_guard.run_read(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", {"id": client["id"]},
                              personal=True)
    ids["code"] = rows[0]["code"]
    return ids


ROLES = ("meal", "medicine", "money", "ride", "bath", "watch", "calm", "daily", "laundry", "shopping", "clinic")


def _resilience(driver, household, needle):
    from nest import mcp_guard
    [q] = [q for _, side, q in _queries("resilience-checker") if side == "personal" and needle in q]
    return mcp_guard.run_read(driver, q, {"code": household["code"]}, personal=True)


def test_resilience_parents_show_ended_relations_and_count_rejected_ones(driver, household):
    # 2026-12-22 河原さん：終わった親の関係を落とさない。until が昨日以前は終了、今日以降は続いている（終了予定あり。
    # 2027-01-02 に数え方をそろえた。SEM-HND-01。無効で until が今日のものは InactiveFutureEnd）、
    # 続柄だけ無効で日付が無ければ終了（日付の記入なし）。人も続柄も無効で日付が無いもの（却下とみられる）は件数だけ
    [row] = _resilience(driver, household, "kind: 'Parent'")
    states = {p.get("personId"): p.get("state") for p in row.get("parents") or []}
    assert states == {household["mother"]: "Continuing", household["father"]: "ContinuingUntil",
                      household["exparent"]: "Ended", household["nodate"]: "EndedNoDate",
                      household["stepparent"]: "Ended", household["voided"]: "InactiveFutureEnd",
                      household["endstoday"]: "InactiveFutureEnd"}
    assert row.get("rejectedParents") == 1
    assert (row.get("roles"), row.get("pendingRoles"), row.get("inactiveRoles")) == (11, 0, 0)


def test_resilience_roles_keep_those_without_a_current_performer(driver, household):
    # 2026-12-22 河原さん：担い手の登録が無い役割と、担い手が終わった役割を落とさず、区分を付けて返す
    rows = {r.get("id"): r for r in _resilience(driver, household, "CAN_BE_PERFORMED_BY")}
    assert set(rows) == {household[k] for k in ROLES}
    state = {k: rows[household[k]].get("performerState") for k in ("meal", "ride", "bath", "watch")}
    assert state == {"meal": "Performed", "ride": "NoCurrentPerformer", "bath": "NotRecorded", "watch": "Performed"}
    assert [p.get("state") for p in rows[household["watch"]].get("performers") or []] == ["ContinuingUntil"]
    assert [p.get("state") for p in rows[household["ride"]].get("performers") or []] == ["Ended"]
    assert rows[household["bath"]].get("performers") == []
    assert all(r.get("status") == "Active" for r in rows.values())
    assert next(iter(rows)) == household["meal"]  # 優先度の高い順


def test_resilience_performers_are_checked_against_their_relation(driver, household):
    # 2026-12-22 河原さん：担い手（PERFORMS）が続いていても、本人との続柄がすべて終了・無効なら今の担い手に数えない。
    # 親の続柄だけ終わった人・続柄の登録が無い人は担い手に数え、添え書きを返す。since が明日以降の人は開始前
    rows = {r.get("id"): r for r in _resilience(driver, household, "CAN_BE_PERFORMED_BY")}
    seen = lambda k: sorted((p.get("personId"), p.get("state"), p.get("note")) for p in rows[household[k]].get("performers") or [])  # noqa: E731
    assert {k: rows[household[k]].get("performerState") for k in ("laundry", "shopping", "clinic")} == {
        "laundry": "PerformerRelationEnded", "shopping": "Performed", "clinic": "Performed"}
    assert seen("laundry") == [(household["aunt"], "RelationEnded", None)]
    assert seen("shopping") == [(household["stepparent"], "Continuing", "ParentRelationEnded")]
    assert seen("clinic") == sorted([(household["untied"], "Continuing", "NoRelation"), (household["future"], "NotStarted", None)])
    assert seen("meal") == [(household["mother"], "Continuing", None)]
    [aunt] = rows[household["laundry"]]["performers"]
    assert [(x.get("kind"), x.get("status"), x.get("until")) for x in aunt.get("relations") or []] == [
        ("OtherRelative", "Inactive", str(TODAY - dt.timedelta(days=1)))]


def test_resilience_verdict_is_decided_in_the_query(driver, household):
    # 2026-12-22 河原さん：判定は照会の中で決める。有効な代わりがあれば Covered、要確認の代わりだけなら NeedsCheck、
    # ほかは NotCovered。今の担い手と同じ人は代わりから除き、同じ人の続柄が複数あっても一人と数える
    rows = {r.get("id"): r for r in _resilience(driver, household, "CAN_BE_PERFORMED_BY")}
    got = {k: (rows[household[k]].get("verdict"), rows[household[k]].get("endedSubstitutes"),
               rows[household[k]].get("invalidSubstitutes"), rows[household[k]].get("sameAsPerformer"))
           for k in ROLES}
    assert got == {"meal": ("Covered", 0, 0, 1), "medicine": ("NeedsCheck", 0, 0, 0), "money": ("NotCovered", 0, 0, 1),
                   "ride": ("NotCovered", 2, 0, 0), "bath": ("NotCovered", 0, 1, 0), "watch": ("NeedsCheck", 0, 0, 0),
                   "calm": ("NeedsCheck", 0, 0, 0), "daily": ("NotCovered", 0, 0, 0), "laundry": ("NeedsCheck", 0, 0, 0),
                   "shopping": ("NeedsCheck", 0, 0, 0), "clinic": ("NeedsCheck", 0, 0, 0)}
    people = lambda k: {p.get("personId"): p.get("state") for p in rows[household[k]].get("people") or []}  # noqa: E731
    assert people("meal") == {household["sibling"]: "Valid", household["mother"]: "SameAsPerformer"}
    assert len(rows[household["meal"]]["people"]) == 2  # きょうだいでキーパーソンの人は一人
    assert people("medicine") == {household["father"]: "Parent"}
    assert people("ride") == {household["exhelper"]: "RelationEnded"}
    assert people("bath") == {household["rejected"]: "Invalid"}
    assert people("calm") == {household["untied"]: "NoRelation"}
    assert people("laundry") == {household["stepparent"]: "ParentRelationEnded"}  # 親の続柄が終わった人は有効にしない
    assert people("shopping") == {household["future"]: "NotStarted"}  # 続柄の since が明日以降
    tomorrow = str(TODAY + dt.timedelta(days=1))
    assert [(i.get("state"), i.get("startDate")) for i in rows[household["clinic"]].get("involvements") or []] == [
        ("NotStarted", tomorrow)]
    assert [p.get("plannedEnds") for p in rows[household["medicine"]]["people"]] == [[tomorrow]]  # 終了予定あり
    assert [p.get("plannedEnds") for p in rows[household["laundry"]]["people"]] == [[]]
    assert [(i.get("state"), i.get("orgIds")) for i in rows[household["ride"]].get("involvements") or []] == [("Ended", [ORG])]
    assert [i.get("state") for i in rows[household["watch"]].get("involvements") or []] == ["UnknownEnd"]
    assert rows[household["daily"]].get("people") == [] and rows[household["daily"]].get("involvements") == []


@pytest.mark.parametrize("skill", SKILLS)
def test_other_skill_queries_run_with_the_fictional_code(driver, fictional, skill):
    from nest import mcp_guard
    params = dict(LIVE_PARAMS, code=fictional["code"], id=fictional["ng"], orgIds=[ORG])
    for where, side, q in _queries(skill):
        if side != "personal":
            continue
        mcp_guard.run_read(driver, q, {k: v for k, v in params.items() if "$" + k in q}, personal=True)


def test_the_ng_action_reason_still_comes_back_under_the_same_column_names(driver, fictional):
    """照会口の直し（2026-12-31。台帳 G-150）の後も、禁忌の理由を読む照会（3 本。読む所は合わせて 4）が、同じ列の名前で、
    同じ件数を返す。包みを通した結果と、通さずに流した結果を比べる（件数と列の名前だけ。中身は出さない）。
    照会の数と読む所の数は、DB を使わない試験（tests/test_read_skills_canon.py）と同じ一覧・同じ期待値"""
    from nest import mcp_guard
    from tests.test_read_skills_canon import REASON_QUERIES, REASON_READS, reason_queries
    params = dict(LIVE_PARAMS, code=fictional["code"])
    found = reason_queries()
    assert len(found) == REASON_QUERIES and sum(n for _, _, _, n in found) == REASON_READS
    for skill, where, q, _ in found:
        p = {k: v for k, v in params.items() if "$" + k in q}
        guarded = mcp_guard.run_read(driver, q, p, personal=True)
        records, _, keys = driver.execute_query(q, p, routing_="r", database_="neo4j")
        assert len(guarded) == len(records), (skill, where)
        assert all(list(row) == list(keys) for row in guarded), (skill, where)


def test_q02_gives_the_reason_of_the_ng_action(driver, fictional):
    """照会 2（禁忌）は、直しの後も、理由を reason の列で返す（理由のある禁忌 1 件・無い禁忌 1 件）"""
    assert "n.reason AS reason" in Q[2]
    rows = _run(driver, 2, code=fictional["code"])
    assert sum(1 for r in rows if r["reason"] == "息が苦しくなる") == 1
    assert sum(1 for r in rows if r["reason"] is None) == 1
