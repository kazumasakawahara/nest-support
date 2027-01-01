"""2026-12-22 河原さん：読み取りのスキルが「今の続柄・今の関わり」を出すとき、終了予定・開始前・終わり方が未確認のものを
落とさず区分を付け、終わったもの（終わり方、または終了日が今日以前）を今のものとして出さないことを、架空の本人で確かめる。
NEST_LIVE_DB=1 のときだけ。試験用の DB（127.0.0.1:36687）だけ。資源の側には触れない。

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_skill_current_relations_live.py
"""
import datetime as dt
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import admin, driver  # noqa: E402,F401  フィクスチャ
from tests.test_read_skills_canon import _queries  # noqa: E402

ORG = "ORG-01HZZZZZZZZZZZZZZZZZZZZZZZ"
ORG2 = "ORG-01HZZZZZZZZZZZZZZZZZZZZZZY"
TODAY = dt.date.today()
DAY = lambda n: str(TODAY + dt.timedelta(days=n))  # noqa: E731
H = lambda ref, label, props: {"ref": ref, "label": label, "origin": "Human", "properties": props}  # noqa: E731


def _client(driver, admin):
    from nest import mcp_guard
    from nest.gate import write as gw
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                     "nodes": [H("c", "Client", {"familyName": "架空"})], "relationships": []}, driver)
    assert out["ok"], out["errors"]
    [row] = mcp_guard.run_read(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", {"id": out["ids"]["c"]},
                               personal=True)
    return {"label": "Client", "id": out["ids"]["c"]}, row["code"]


def _rel(who, client, kind, **more):
    return {"type": "RELATED_TO", "from": who, "to": client, "properties": dict(
        {"kind": kind, "certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active"}, **more)}


def _inv(ref, kind="ServiceProvision", how="Ongoing", **more):
    return H(ref, "Involvement", dict({"kind": kind, "howEnded": how, "certainty": "Hearsay"}, **more))


def _record(mark):
    return H("rec", "Record", {"kind": "Interview", "text": "架空の話 %s：母によると、関わりはこのとおり" % mark,
                               "quote": "架空の話 %s：母によると、関わりはこのとおり" % mark, "certainty": "Hearsay",
                               "informantKind": "Family"})


@pytest.fixture(scope="module")
def network(driver, admin):
    """架空の本人。続柄と関わりに、続いている・終了予定・開始前・終わり方が未確認・終わった、を一つずつ置く"""
    from nest.gate import write as gw
    mark = uuid.uuid4().hex[:8]
    client, code = _client(driver, admin)
    staff = {"label": "Staff", "id": admin}
    people = ("key", "keyplanned", "doctor", "exsibling", "guardian", "mother")
    nodes = [_record(mark)] + [H(p, "Person", {}) for p in people]
    nodes += [
        _inv("ongoing", serviceTypeName="生活介護"),
        _inv("planned", serviceTypeName="居宅介護", endDate=DAY(1)),
        _inv("unknown", kind="Medical", how="Unknown"),
        _inv("future", startDate=DAY(1)),                       # サービス名は未記入
        _inv("lapsed", how="Lapsed", serviceTypeName="短期入所"),  # 終了日の記入が無いまま終わった
        _inv("dated", serviceTypeName="行動援護", endDate=DAY(-1)),  # 終わり方は Ongoing のまま、終了日が昨日
        _inv("declined", how="DeclinedByPerson", serviceTypeName="生活介護"),
        _inv("medended", kind="Medical", endDate=DAY(-1)),
        _inv("noholder", kind="Consultation"),                   # 機関未確定
        _inv("guard", kind="Guardianship", guardianshipType="Guardianship"),  # 個人の後見人
        H("org", "Organization", {"orgId": ORG}), H("org2", "Organization", {"orgId": ORG2}),
        H("ng1", "NgAction", {"action": "架空：エビを食べさせる", "riskLevel": "LifeThreatening"}),
        H("ng3", "NgAction", {"action": "架空：急に予定を変える", "riskLevel": "Discomfort"}),
        H("ct", "Certificate", {"type": "IntellectualDisabilityHandbook", "grade": "B"}),
        H("pa", "PublicAssistance", {"type": "DisabilityBasicPension", "endDate": DAY(-1)}),
        H("role", "CareRole", {"name": "食事の用意"}), H("role2", "CareRole", {"name": "通院の付き添い"}),
    ]
    involvements = ("ongoing", "planned", "unknown", "future", "lapsed", "dated", "declined", "medended", "noholder", "guard")
    rels = [{"type": "ABOUT", "from": "rec", "to": client}, {"type": "AUTHORED_BY", "from": "rec", "to": staff},
            _rel("key", client, "KeyPerson", rank=1), _rel("keyplanned", client, "KeyPerson", rank=2, until=DAY(1)),
            _rel("doctor", client, "PrimaryDoctor", since=DAY(1)),
            _rel("exsibling", client, "Sibling", status="Inactive", until=DAY(-1)),
            _rel("mother", client, "Parent"),
            {"type": "MUST_AVOID", "from": client, "to": "ng1"}, {"type": "MUST_AVOID", "from": client, "to": "ng3"},
            {"type": "EVIDENCED_BY", "from": "ng1", "to": "rec"}, {"type": "EVIDENCED_BY", "from": "ng3", "to": "rec"},
            {"type": "HAS_CERTIFICATE", "from": client, "to": "ct"}, {"type": "RECEIVES", "from": client, "to": "pa"},
            {"type": "ROLE_FOR", "from": "role", "to": client},
            {"type": "PERFORMS", "from": "mother", "to": "role", "properties": {"until": DAY(1)}},
            # 担い手：開始前（since が明日）、本人との続柄がすべて終わった人（PERFORMS の終了日は未記入）
            {"type": "PERFORMS", "from": "key", "to": "role", "properties": {"since": DAY(1)}},
            {"type": "ROLE_FOR", "from": "role2", "to": client},
            {"type": "PERFORMS", "from": "exsibling", "to": "role2"}]
    rels += [{"type": "CONCERNS", "from": i, "to": client} for i in involvements]
    rels += [{"type": "HAS_INVOLVEMENT", "from": "org", "to": i}
             for i in ("ongoing", "planned", "unknown", "future", "lapsed", "dated", "medended")]
    rels += [{"type": "HAS_INVOLVEMENT", "from": "org2", "to": "declined"},
             {"type": "HAS_INVOLVEMENT", "from": "guardian", "to": "guard"}]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": nodes, "relationships": rels},
                    driver)
    assert out["ok"], out["errors"]
    ids = dict(out["ids"], client=client["id"], code=code)
    # 未確定の禁忌（AI 由来。同じ依頼の記録を根拠にする）
    quote = "架空の話 %s：父によると、大きな音でパニックになる" % mark
    out2 = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                      "nodes": [{"ref": "ai", "label": "Record", "origin": "AiExtracted",
                                 "properties": {"kind": "Interview", "text": quote, "quote": quote, "certainty": "Hearsay",
                                                "informantKind": "Family"}},
                                {"ref": "ng2", "label": "NgAction", "origin": "AiExtracted",
                                 "properties": {"action": "架空：大きな音を立てる", "riskLevel": "Panic"}}],
                      "relationships": [{"type": "ABOUT", "from": "ai", "to": client}, {"type": "AUTHORED_BY", "from": "ai", "to": staff},
                                        {"type": "MUST_AVOID", "from": client, "to": "ng2"},
                                        {"type": "EVIDENCED_BY", "from": "ng2", "to": "ai"}]}, driver)
    assert out2["ok"], out2["errors"]
    # 無効の担い手：AI 由来の人（続柄つき）を担い手に結び、却下する。人も続柄も Inactive になる（正典 v0.14 §7）
    from nest.gate import approve as ga
    out3 = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                      "nodes": [{"ref": "ai", "label": "Person", "origin": "AiExtracted", "properties": {}}],
                      "relationships": [{"type": "RELATED_TO", "from": "ai", "to": client,
                                         "properties": {"kind": "Sibling", "certainty": "Hearsay", "evidenceRecordIds": [ids["rec"]]}},
                                        {"type": "PERFORMS", "from": "ai", "to": {"label": "CareRole", "id": ids["role"]}}]},
                     driver)
    assert out3["ok"], out3["errors"]
    ids["gone"] = out3["ids"]["ai"]
    gone = ga.reject(driver, admin, {"label": "Person", "id": ids["gone"]}, "req-" + uuid.uuid4().hex)
    assert gone["ok"], gone["errors"]
    return ids


@pytest.fixture(scope="module")
def edge(driver, admin):
    """架空の本人。キーパーソンは順位 1 が二人（一人は終了予定）、後見は終わったものだけ。禁忌・確認の記録は無い"""
    from nest.gate import write as gw
    client, code = _client(driver, admin)
    nodes = [_record(uuid.uuid4().hex[:8]), H("a", "Person", {}), H("b", "Person", {}),
             _inv("oldguard", kind="Guardianship", how="Lapsed", guardianshipType="Guardianship"), H("org", "Organization", {"orgId": ORG})]
    rels = [{"type": "ABOUT", "from": "rec", "to": client}, {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}},
            _rel("a", client, "KeyPerson", rank=1), _rel("b", client, "KeyPerson", rank=1, until=DAY(1)),
            {"type": "CONCERNS", "from": "oldguard", "to": client}, {"type": "HAS_INVOLVEMENT", "from": "org", "to": "oldguard"}]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": nodes, "relationships": rels},
                    driver)
    assert out["ok"], out["errors"]
    return dict(out["ids"], code=code)


def _query(skill, *needles):
    [q] = [q for _, side, q in _queries(skill) if side == "personal" and all(n in q for n in needles)]
    return q


def _run(driver, q, **params):
    from nest import mcp_guard
    return mcp_guard.run_read(driver, q, {k: v for k, v in params.items() if "$" + k in q}, personal=True)


def _states(items, key="personId"):
    return {i.get(key): i.get("state") for i in items or []}


def test_emergency_keeps_people_with_a_planned_end_and_drops_involvements_ended_by_date(driver, network):
    [row] = _run(driver, _query("emergency-protocol", "RELATED_TO", "HAS_INVOLVEMENT"), code=network["code"])
    assert _states(row["people"]) == {network["key"]: "Continuing", network["keyplanned"]: "ContinuingUntil",
                                      network["doctor"]: "NotStarted", network["mother"]: "Continuing"}
    assert [p.get("personId") for p in row["people"]][:2] == [network["key"], network["keyplanned"]]  # キーパーソンが先、順位の順
    got = {(i.get("kind"), i.get("state"), i.get("personId")) for i in row["involvements"]}
    assert got == {("Medical", "UnknownEnd", None), ("Guardianship", "Continuing", network["guardian"])}  # 終了日が昨日の医療は出ない


def test_visit_prep_marks_unknown_end_and_planned_end(driver, network):
    [row] = _run(driver, _query("visit-prep", "RELATED_TO", "HAS_CERTIFICATE"), code=network["code"], days=90)
    assert _states(row["people"]) == {network["key"]: "Continuing", network["keyplanned"]: "ContinuingUntil",
                                      network["doctor"]: "NotStarted", network["mother"]: "Continuing"}
    got = sorted(((i.get("kind"), i.get("service"), i.get("state")) for i in row["involvements"]), key=str)
    assert got == sorted([("ServiceProvision", "生活介護", "Continuing"), ("ServiceProvision", "居宅介護", "ContinuingUntil"),
                          ("Medical", None, "UnknownEnd"), ("ServiceProvision", None, "NotStarted"),
                          ("Consultation", None, "Continuing"), ("Guardianship", None, "Continuing")], key=str)
    assert [r.get("state") for r in row["renewals"]] == ["NotRecorded"]


def test_support_db_lists_people_with_a_planned_end(driver, network):
    rows = _run(driver, _query("neo4j-support-db", "RELATED_TO", "evidenceRecordIds"), code=network["code"])
    assert _states(rows) == {network["key"]: "Continuing", network["keyplanned"]: "ContinuingUntil",
                             network["doctor"]: "NotStarted", network["mother"]: "Continuing"}


def test_quality_check_counts_current_keypersons_and_guardianship(driver, edge):
    # 終了予定のあるキーパーソンは今のキーパーソンに数え、終わった後見は今の後見に数えない。読み取りの上限に左右されないよう本人で絞る
    q = _query("data-quality-agent", "keyPersons", "guardianship")
    head = "MATCH (c:Client) WHERE c.status = 'Active'\n"
    assert q.count(head) == 1
    [row] = _run(driver, q.replace(head, "MATCH (c:Client) WHERE c.status = 'Active' AND c.displayCode = $code\n"), code=edge["code"])
    assert (row["ng"], row["keyPersons"], row["guardianship"]) == (0, 2, 0)
    q = _query("data-quality-agent", "rank IS NULL OR n > 1")
    head = "MATCH (p:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c:Client)\n"
    assert q.count(head) == 1
    rows = _run(driver, q.replace(head, "MATCH (p:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c:Client {displayCode: $code})\n"),
                code=edge["code"])
    assert [(r["rank"], r["n"]) for r in rows] == [(1, 2)]  # 順位 1 の重なり（一人は終了予定）


def test_provider_search_lists_every_involvement_with_a_state(driver, network):
    rows = _run(driver, _query("provider-search", "HAS_INVOLVEMENT"), code=network["code"])
    got = {r.get("id"): (r.get("state"), r.get("holder")) for r in rows}
    assert got == {network["ongoing"]: ("Continuing", "Organization"), network["planned"]: ("ContinuingUntil", "Organization"),
                   network["unknown"]: ("UnknownEnd", "Organization"), network["future"]: ("NotStarted", "Organization"),
                   network["lapsed"]: ("Ended", "Organization"), network["dated"]: ("Ended", "Organization"),
                   network["declined"]: ("Ended", "Organization"), network["medended"]: ("Ended", "Organization"),
                   network["noholder"]: ("Continuing", "Unknown"), network["guard"]: ("Continuing", "Person")}
    states = [r["state"] for r in rows]
    assert states.index("Ended") == 6 and set(states[6:]) == {"Ended"}  # 終わったものは後に出す
    by = {r["id"]: r for r in rows}
    assert by[network["future"]]["serviceNotRecorded"] is True and by[network["ongoing"]]["serviceNotRecorded"] is False
    assert by[network["declined"]]["orgIds"] == [ORG2] and by[network["declined"]]["howEnded"] == "DeclinedByPerson"
    assert by[network["guard"]]["personIds"] == [network["guardian"]]
    [none] = _run(driver, _query("provider-search", "HAS_INVOLVEMENT"), code="C-ZZZZZZ") or [None]
    assert none is None  # 仮名が見つからないときは 0 行


def test_ecomap_returns_every_ngaction_and_counts_what_has_ended(driver, network):
    [row] = _run(driver, _query("ecomap-generator", "MUST_AVOID"), code=network["code"])
    assert row.get("code") == network["code"]
    assert [(n["riskLevel"], n["status"]) for n in row["ngActions"]] == [
        ("LifeThreatening", "Active"), ("Panic", "Pending"), ("Discomfort", "Active")]
    assert row["carePreferences"] == [] and row["conditions"] == []  # 0 件の枝に空の要素を返さない
    assert _states(row["people"]) == {network["key"]: "Continuing", network["keyplanned"]: "ContinuingUntil",
                                      network["doctor"]: "NotStarted", network["mother"]: "Continuing"}
    assert row.get("endedRelations") == 1
    got = sorted((i["kind"], i["state"], tuple(i["orgIds"]), tuple(i["personIds"])) for i in row["involvements"])
    assert got == sorted([("ServiceProvision", "Continuing", (ORG,), ()), ("ServiceProvision", "ContinuingUntil", (ORG,), ()),
                          ("Medical", "UnknownEnd", (ORG,), ()), ("ServiceProvision", "NotStarted", (ORG,), ()),
                          ("Consultation", "Continuing", (), ()), ("Guardianship", "Continuing", (), (network["guardian"],))])
    assert row.get("endedInvolvements") == 4


def test_ecomap_marks_performers_who_are_not_current(driver, network):
    # 続柄がすべて終わった担い手・無効の人・開始前の人を「今の担い手」として返さない（resilience-checker 照会 2 と同じ区分）
    [row] = _run(driver, _query("ecomap-generator", "MUST_AVOID"), code=network["code"])
    roles = {r["name"]: r for r in row["careRoles"]}
    meal, visit = roles["食事の用意"], roles["通院の付き添い"]
    assert {p["personId"]: (p.get("state"), p.get("note")) for p in meal["performers"]} == {
        network["mother"]: ("ContinuingUntil", None), network["key"]: ("NotStarted", None), network["gone"]: ("Invalid", None)}
    assert [(p["since"], p["until"]) for p in meal["performers"] if p["personId"] in (network["mother"], network["key"])
            ] in ([(None, DAY(1)), (DAY(1), None)], [(DAY(1), None), (None, DAY(1))])
    assert meal.get("performerState") == "Performed"
    assert {p["personId"]: (p.get("state"), p.get("note")) for p in visit["performers"]} == {
        network["exsibling"]: ("RelationEnded", None)}
    assert visit.get("performerState") == "PerformerRelationEnded"


def test_onboarding_counts_by_kind_and_separates_pending(driver, network):
    [row] = _run(driver, _query("onboarding-wizard", "MUST_AVOID"), code=network["code"])
    assert {n["riskLevel"]: (n["active"], n["pending"]) for n in row["ngActions"]} == {
        "LifeThreatening": (1, 0), "Panic": (0, 1), "Discomfort": (1, 0)}
    assert (row["keyPersons"]["active"], row["keyPersons"]["pending"]) == (2, 0)
    assert (row["primaryDoctors"]["active"], row["primaryDoctors"]["pending"]) == (1, 0)
    assert [(c["type"], c["active"], c["pending"]) for c in row["certificates"]] == [("IntellectualDisabilityHandbook", 1, 0)]
    assert [(a["type"], a["active"], a["ended"]) for a in row["assistance"]] == [("DisabilityBasicPension", 0, 1)]
    inv = {(i["kind"], i["guardianshipType"]): (i["active"], i["pending"], i["ended"]) for i in row["involvements"]}
    assert inv == {("ServiceProvision", None): (3, 0, 3), ("Medical", None): (1, 0, 1), ("Consultation", None): (1, 0, 0),
                   ("Guardianship", "Guardianship"): (1, 0, 0)}
    assert (row["careRoles"]["active"], row["history"]["active"], row["wishes"]["active"]) == (2, 0, 0)
    # 2027-01-01（台帳 G-170）：確認の状況は、取り消した数と一緒に、二つ目の照会で読む（一つ目の照会の reviews は無くした）
    reviews = _run(driver, _query("onboarding-wizard", "AS confirmed"), code=network["code"])
    assert [r["domain"] for r in reviews if r["lastReviewedAt"] is not None or r["confirmed"] or r["withdrawn"]] == []
