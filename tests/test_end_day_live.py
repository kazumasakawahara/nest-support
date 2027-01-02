"""2027-01-02 河原さん（台帳 G-176。正典 v0.18。SEMANTICS SEM-HND-01）：終わりの日の数え方と、終えた続柄（有効のまま）の読み方を、
架空の本人で、スキルの照会をそのまま流して確かめる。NEST_LIVE_DB=1 のときだけ。試験用の DB（127.0.0.1:36687）だけ。

- 終わりの日が今日の続柄・関わり・年金と手当は、まだ続いている（終了予定あり）。昨日のものは終了
- 前の人（今日まで）と次の人（明日から）が、どちらも有効で順位 1 でも、順位の重なりに出ない。一日でも重なれば出る
- 取り消しの窓の「残り」の数（approve.W_COUNTS）は、終わった人も、始まりの日が先の人も数えない（今日のものだけ。台帳 G-177）
- 確認の後に終わったキーパーソンがいて今 0 人なら、確認済みと言わない。最後の終わりの日より後の日の確認があれば、確認済み

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_end_day_live.py
"""
import datetime as dt
import os
import uuid
from zoneinfo import ZoneInfo

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import admin, driver  # noqa: E402,F401  フィクスチャ
from tests.test_skill_current_relations_live import ORG, H, _client, _inv, _query, _record, _rel, _run, _states  # noqa: E402

TODAY = dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()  # 照会の「今日」と同じ、日本の日付
DAY = lambda n: str(TODAY + dt.timedelta(days=n))  # noqa: E731
STATUS = ("emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard")


def _put(driver, admin, people, rels, extra=()):
    from nest.gate import write as gw
    client, code = _client(driver, admin)
    nodes = [_record(uuid.uuid4().hex[:8])] + [H(p, "Person", {}) for p in people] + list(extra)
    base = [{"type": "ABOUT", "from": "rec", "to": client}, {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}}]
    out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": nodes,
                     "relationships": base + [r(client) if callable(r) else r for r in rels]}, driver)
    assert out["ok"], out["errors"]
    return dict(out["ids"], client=client["id"], code=code)


@pytest.fixture(scope="module")
def lastday(driver, admin):
    """架空の本人。順位 1 のキーパーソンは、前の人（今日まで）と次の人（明日から）。順位 2 は昨日で終わった人。
    医療の関わりは、今日までのものと昨日までのもの。年金は今日まで"""
    extra = [_inv("medlast", kind="Medical", endDate=DAY(0)), _inv("medgone", kind="Medical", endDate=DAY(-1)),
             H("org", "Organization", {"orgId": ORG}), H("pa", "PublicAssistance", {"type": "DisabilityBasicPension", "endDate": DAY(0)})]
    rels = [lambda c: _rel("a", c, "KeyPerson", rank=1, until=DAY(0)), lambda c: _rel("b", c, "KeyPerson", rank=1, since=DAY(1)),
            lambda c: _rel("z", c, "KeyPerson", rank=2, until=DAY(-1)),
            lambda c: {"type": "CONCERNS", "from": "medlast", "to": c}, lambda c: {"type": "CONCERNS", "from": "medgone", "to": c},
            {"type": "HAS_INVOLVEMENT", "from": "org", "to": "medlast"}, {"type": "HAS_INVOLVEMENT", "from": "org", "to": "medgone"},
            lambda c: {"type": "RECEIVES", "from": c, "to": "pa"}]
    return _put(driver, admin, ("a", "b", "z"), rels, extra)


def _rank_rows(driver, code):
    q = _query("data-quality-agent", "rank IS NULL OR n > 1")
    head = "MATCH (p:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c:Client)\n"
    assert q.count(head) == 1
    return _run(driver, q.replace(head, "MATCH (p:Person)-[rt:RELATED_TO {kind: 'KeyPerson'}]->(c:Client {displayCode: $code})\n"),
                code=code)


def test_the_last_day_still_counts_in_the_emergency_and_the_visit_skills(driver, lastday):
    [row] = _run(driver, _query("emergency-protocol", "RELATED_TO", "HAS_INVOLVEMENT"), code=lastday["code"])
    assert _states(row["people"]) == {lastday["a"]: "ContinuingUntil", lastday["b"]: "NotStarted"}, "昨日で終わった人は出ない"
    assert [(i.get("kind"), i.get("state")) for i in row["involvements"]] == [("Medical", "ContinuingUntil")], "昨日までの医療は出ない"
    [row] = _run(driver, _query("visit-prep", "RELATED_TO", "HAS_CERTIFICATE"), code=lastday["code"], days=90)
    assert _states(row["people"]) == {lastday["a"]: "ContinuingUntil", lastday["b"]: "NotStarted"}
    assert [(i.get("kind"), i.get("state")) for i in row["involvements"]] == [("Medical", "ContinuingUntil")]


def test_the_last_day_still_counts_in_the_onboarding_skill(driver, lastday):
    [row] = _run(driver, _query("onboarding-wizard", "MUST_AVOID"), code=lastday["code"])
    assert (row["keyPersons"]["active"], row["keyPersons"]["pending"], row["keyPersons"]["ended"]) == (2, 0, 1)
    assert [(a["type"], a["active"], a["ended"]) for a in row["assistance"]] == [("DisabilityBasicPension", 1, 0)], "年金も、今日までは続く"
    inv = {i["kind"]: (i["active"], i["ended"]) for i in row["involvements"]}
    assert inv == {"Medical": (1, 1)}


def test_a_handover_on_the_next_day_is_not_a_rank_overlap_but_a_shared_day_is(driver, admin, lastday):
    assert _rank_rows(driver, lastday["code"]) == [], "前の人（今日まで）と次の人（明日から）は、どちらも有効・順位 1 でも重ならない"
    shared = _put(driver, admin, ("a", "b"), [lambda c: _rel("a", c, "KeyPerson", rank=1, until=DAY(1)),
                                               lambda c: _rel("b", c, "KeyPerson", rank=1, since=DAY(1))])
    assert [(r["rank"], r["n"]) for r in _rank_rows(driver, shared["code"])] == [(1, 2)], "同じ日に二人いれば、重なり"
    q = _query("data-quality-agent", "keyPersons", "guardianship")
    head = "MATCH (c:Client) WHERE c.status = 'Active'\n"
    [row] = _run(driver, q.replace(head, "MATCH (c:Client) WHERE c.status = 'Active' AND c.displayCode = $code\n"), code=lastday["code"])
    # 2027-01-02 河原さん（台帳 G-179）：今のキーパーソンの数に、明日から始まる人（b）を数えない（前は 2）。開始前の人は kpLater
    assert (row["keyPersons"], row["kpLater"], row["kpEnded"]) == (1, 1, 1)


def test_the_withdraw_window_does_not_count_those_who_ended(driver, lastday):
    from nest.gate import approve as ap
    with driver.session(database="neo4j") as s:
        (row,) = [r.data() for r in s.run(ap.W_COUNTS, client=lastday["client"])]
    # 2027-01-02 河原さん（台帳 G-177）：残りは「今日のもの」だけ。明日から始まる人（b）も数えない（前は 2）。先の人は W_LATER で別に読む
    assert (row["KeyPerson"], row["Guardianship"]) == (1, 0), "昨日で終わった人（有効のまま）も、明日から始まる人も、残りに数えない"
    with driver.session(database="neo4j") as s:
        later = [r.data() for r in s.run(ap.W_LATER, client=lastday["client"])]
    assert later == [{"domain": "KeyPerson", "day": DAY(1)}]


def _confirm(driver, skill, code):
    (q,) = [q for q in [_query(skill, "AS confirmed")]]
    (row,) = [r for r in _run(driver, q, code=code) if r["domain"] == "KeyPerson"]
    return row["confirmed"], row["ended"]


def test_a_review_before_the_end_does_not_confirm_zero_key_persons(driver, admin):
    from nest.gate import write as gw
    gone = _put(driver, admin, ("a",), [lambda c: _rel("a", c, "KeyPerson", rank=1, until=DAY(-1))])

    def review(when):
        out = gw.record_review(driver, admin, gone["client"], "KeyPerson", when, "Family", [gone["rec"]], "req-" + uuid.uuid4().hex)
        assert out["ok"], out["errors"]

    def data_quality():
        q = _query("data-quality-agent", "keyPersons", "guardianship")
        head = "MATCH (c:Client) WHERE c.status = 'Active'\n"
        return _run(driver, q.replace(head, "MATCH (c:Client) WHERE c.status = 'Active' AND c.displayCode = $code\n"), code=gone["code"])

    [row] = _run(driver, _query("emergency-protocol", "RELATED_TO", "HAS_INVOLVEMENT"), code=gone["code"])
    assert row["people"] == [], "昨日で終わった人は、今のキーパーソンに出ない"
    review(DAY(-3) + "T10:00:00+09:00")  # 終わる前の確認
    for skill in STATUS:
        assert _confirm(driver, skill, gone["code"]) == (False, 1), "確認の後に終わった人がいて、今 0 人（%s）" % skill
    review(DAY(-1) + "T23:00:00+09:00")  # 終わりの日と同じ日の確認（その日は、まだ続いていた）
    for skill in STATUS:
        assert _confirm(driver, skill, gone["code"]) == (False, 1), "同じ日の確認は数えない（%s）" % skill
    assert [(r["keyPersons"], r["kpEnded"], r["kpConfirmed"]) for r in data_quality()] == [(0, 1, False)]
    review(DAY(0) + "T00:00:01+09:00")  # 終わった後の日の確認
    for skill in STATUS:
        assert _confirm(driver, skill, gone["code"]) == (True, 1), "終わった後に確かめていれば、確認済み（0 件）と言える（%s）" % skill
    assert [(r["keyPersons"], r["kpEnded"], r["kpConfirmed"]) for r in data_quality()] == [(0, 1, True)], \
        "禁忌の確認が無い架空の本人なので、一行は返る"
