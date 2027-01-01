"""キーパーソンと交代（一）の直し（2027-01-02 河原さん。台帳 G-177）を、架空の本人で、試験用の DB（127.0.0.1:36687）で確かめる。
NEST_LIVE_DB=1 のときだけ。窓は偽物。どの試験も、書き込みが終わるところまで通す。

- (ア) 終わった人（until が昨日・有効のまま）の記録を取り消しても、今の人が別にいれば、窓に「0 件になる」と出ない
- (イ) 今の人の記録を取り消すと、始まりの日が先の人がいても、窓に「今のキーパーソンは 0 件になる（YYYY-MM-DD から始まる人が n 人）」と出る
- (ウ) 確認の記録だけが外れるとき、今 0 人（終わった人だけ）なら、確認済み（0 件）から未確認に変わる
- 後見も同じ数え方（終わった後見・始まりの日が先の後見）
- 後見の「確認済み」：終わった後見の終わりの日より後の日の確認だけを数える。終わりの日の記入が無ければ、確認済みと言わない

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_handover_one_fixes_live.py
"""
import datetime as dt
import os
import uuid
from zoneinfo import ZoneInfo

import pytest

from tests.test_expire_live import _read, _skill_queries
from tests.test_mcp_gate_live import _q, driver, setup  # noqa: F401  フィクスチャ
from tests.test_withdraw_live import SEEN, WHY, _confirm_row, _review, _submit, _withdraw

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

TODAY = dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()  # 照会の「今日」と同じ、日本の日付
DAY = lambda n: str(TODAY + dt.timedelta(days=n))  # noqa: E731
STATUS = ("emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard")
# 「確認の状況」の領域に後見を持つスキル。visit-prep の領域は禁忌・推奨ケア・キーパーソンの三つで、後見の行を返さない（台帳 G-178）
GUARDED = ("emergency-protocol", "neo4j-support-db", "ecomap-generator", "onboarding-wizard")
H = lambda ref, label, props: {"ref": ref, "label": label, "origin": "Human", "properties": props}  # noqa: E731


def key_person_request(admin, client_id, rank=1, **dates):
    """有効な記録一件と、それだけを根拠にするキーパーソン一人（DB を使わない試験も、この形をゲートの検査に通す）"""
    word = uuid.uuid4().hex[:8]
    client, text = {"label": "Client", "id": client_id}, "架空の話 %s：母によると、この人がキーパーソン" % word
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
            "nodes": [H("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}),
                      H("p", "Person", {})],
            "relationships": [{"type": "ABOUT", "from": "rec", "to": client},
                              {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}},
                              {"type": "RELATED_TO", "from": "p", "to": client, "properties": dict(
                                  {"kind": "KeyPerson", "certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active",
                                   "rank": rank}, **dates)}]}


def guardianship_request(admin, client_id, *involvements):
    """有効な記録一件と、それだけを根拠にする後見の関わり（個人の後見人）。involvements は (終わり方, 日付の項目) の並び"""
    word = uuid.uuid4().hex[:8]
    client, text = {"label": "Client", "id": client_id}, "架空の話 %s：母によると、後見はこのとおり" % word
    nodes = [H("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"}),
             H("guardian", "Person", {})]
    rels = [{"type": "ABOUT", "from": "rec", "to": client}, {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}}]
    for n, (how, dates) in enumerate(involvements):
        ref = "g%d" % n
        nodes.append(H(ref, "Involvement", dict({"kind": "Guardianship", "guardianshipType": "Guardianship", "howEnded": how,
                                                   "certainty": "Hearsay"}, **dates)))
        rels += [{"type": "CONCERNS", "from": ref, "to": client}, {"type": "HAS_INVOLVEMENT", "from": "guardian", "to": ref},
                 {"type": "EVIDENCED_BY", "from": ref, "to": "rec"}]
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin, "nodes": nodes, "relationships": rels}


def bare_record_request(admin, client_id):
    word = uuid.uuid4().hex[:8]
    text = "架空の話 %s：母によると、ほかにキーパーソンはいない" % word
    return {"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
            "nodes": [H("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"})],
            "relationships": [{"type": "ABOUT", "from": "rec", "to": {"label": "Client", "id": client_id}},
                              {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}}]}


def _put(driver, request):  # noqa: F811
    from nest.gate import write as gw
    out = gw.submit(request, driver)
    assert out["ok"], out["errors"]
    return out["ids"]


def _counts(driver, setup):  # noqa: F811
    from nest.gate import approve as ga
    (row,) = _q(driver, ga.W_COUNTS, client=setup["client"])
    later = sorted((r["domain"], r["day"]) for r in _q(driver, ga.W_LATER, client=setup["client"]))
    return row["KeyPerson"], row["Guardianship"], later


def _plan(driver, change):  # noqa: F811
    from nest.gate import approve as ga
    with driver.session(database="neo4j") as s:
        world = s.execute_read(lambda tx: ga.withdraw_world(tx, change))
    return ga.withdraw_plan(world)


def _status_rows(driver, setup, domain):  # noqa: F811
    return {skill: _confirm_row(driver, setup, skill, domain) for skill in (GUARDED if domain == "Guardianship" else STATUS)}


def _data_quality(driver, setup):  # noqa: F811
    (q,) = [q for q in _skill_queries("data-quality-agent") if "gdConfirmed" in q]
    return [r for r in _read(driver, q) if r["code"] == setup["code"]]


# ---- 取り消しの窓の「0 件になる」（キーパーソン。窓を通して、書くところまで） ----

def test_the_window_counts_only_those_of_today_when_a_record_is_withdrawn(driver, setup):  # noqa: F811
    old = _put(driver, key_person_request(setup["admin"], setup["client"], until=DAY(-1)))
    now = _put(driver, key_person_request(setup["admin"], setup["client"]))
    nxt = _put(driver, key_person_request(setup["admin"], setup["client"], since=DAY(30)))
    assert _counts(driver, setup) == (1, 0, [("KeyPerson", DAY(30))]), "今日のものは一人。先の人は、別に読む"

    # (ア) 終わった人の記録を取り消す：今の人が別にいるので、「0 件になる」と出さない
    change, done, text = _withdraw(setup, old["rec"])
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert done["relations"] == [{"label": "Person", "id": old["p"]}]
    assert "続柄" in SEEN[change] and "0 件になる" not in SEEN[change]
    assert _counts(driver, setup) == (1, 0, [("KeyPerson", DAY(30))])

    # (イ) 今の人の記録を取り消す：先の人がいても、今は 0 件になる
    change, done, text = _withdraw(setup, now["rec"])
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert ("  この後、今のキーパーソンは 0 件になる（%s から始まる人が 1 人）。それまで、キーパーソンは「未確認」と出る。" % DAY(30)) in SEEN[change]
    assert "有効なキーパーソンは 0 件になる" not in SEEN[change]
    assert DAY(30) not in text and WHY not in text and nxt["p"] not in text, "日付・理由・先の人は、返事に入れない"
    assert _counts(driver, setup) == (0, 0, [("KeyPerson", DAY(30))])
    for skill, row in _status_rows(driver, setup, "KeyPerson").items():
        assert (row["confirmed"], row["withdrawn"]) == (False, 2), "取り消しの後は、未確認（%s）" % skill
    (q,) = [q for q in _skill_queries("emergency-protocol") if "RELATED_TO" in q and "HAS_INVOLVEMENT" in q]
    (row,) = _read(driver, q, code=setup["code"])
    assert {p.get("personId"): p.get("state") for p in row["people"]} == {nxt["p"]: "NotStarted"}


def test_a_review_that_goes_alone_leaves_zero_of_today_unconfirmed(driver, setup):  # noqa: F811
    """(ウ) 確認の記録だけが外れるとき：今のキーパーソンは 0 人（終わった人だけ）。残りの数は、終わった人を数えない"""
    _put(driver, key_person_request(setup["admin"], setup["client"], until=DAY(-1)))
    bare = _put(driver, bare_record_request(setup["admin"], setup["client"]))
    _review(driver, setup, "KeyPerson", bare["rec"], DAY(0) + "T00:00:01+09:00")  # 終わった後の日の確認
    for skill, row in _status_rows(driver, setup, "KeyPerson").items():
        assert (row["confirmed"], row["ended"]) == (True, 1), "終わった後に確かめたので、確認済み（0 件）（%s）" % skill
    change, done, _ = _withdraw(setup, bare["rec"])
    assert done["ok"] and done["decision"] == "withdrawn", done
    assert "    キーパーソンは、確認済み（0 件）から、未確認に変わる" in SEEN[change] and "0 件になる" not in SEEN[change]
    for skill, row in _status_rows(driver, setup, "KeyPerson").items():
        assert (row["confirmed"], row["ended"]) == (False, 1), "確認の記録が外れたので、未確認（%s）" % skill


# ---- 後見の数え方（ゲートの計画と、ゲートの承認で、書くところまで） ----

def test_guardianship_is_counted_for_today_in_the_withdraw_plan(driver, setup):  # noqa: F811
    from nest.gate import approve as ga
    ended = _put(driver, guardianship_request(setup["admin"], setup["client"], ("Ongoing", {"endDate": DAY(-1)}), ("Lapsed", {})))
    now = _put(driver, guardianship_request(setup["admin"], setup["client"], ("Ongoing", {"endDate": DAY(0)})))
    _put(driver, guardianship_request(setup["admin"], setup["client"], ("Ongoing", {"startDate": DAY(30)})))
    assert _counts(driver, setup) == (0, 1, [("Guardianship", DAY(30))]), "今日が終わりの日の後見は、まだ続いている"

    def withdraw(record):
        _, out = _submit(setup, record)
        assert out["ok"], out
        change = out["ids"]["change-1"]
        plan = _plan(driver, change)
        done = ga.approve_withdraw(driver, setup["admin"], {"label": "ChangeProposal", "id": change}, "req-" + uuid.uuid4().hex,
                                   "別の人の書面だった（架空の理由）", expect={"withdraw": ga.withdraw_mark(plan)})
        assert done["ok"], done["errors"]
        return plan

    plan = withdraw(ended["rec"])
    assert sorted(i["id"] for i in plan["items"] if i["label"] == "Involvement") == sorted([ended["g0"], ended["g1"]])
    assert plan["emptied"] == [] and plan["later"] == {}, "終わった後見の記録を取り消しても、今の後見は減らない"
    assert _counts(driver, setup) == (0, 1, [("Guardianship", DAY(30))])
    plan = withdraw(now["rec"])
    assert plan["emptied"] == ["Guardianship"] and plan["later"] == {"Guardianship": [DAY(30)]}
    assert _counts(driver, setup) == (0, 0, [("Guardianship", DAY(30))])
    assert _q(driver, "MATCH (i:Involvement) WHERE i.involvementId IN $ids RETURN i.status AS s, count(*) AS n",
              ids=[ended["g0"], ended["g1"], now["g0"]]) == [{"s": "Inactive", "n": 3}]


# ---- 後見の「確認済み」の言い方 ----

def test_a_review_before_the_end_does_not_confirm_zero_guardianship(driver, setup):  # noqa: F811
    gone = _put(driver, guardianship_request(setup["admin"], setup["client"], ("Ongoing", {"endDate": DAY(-1)})))

    def seen():
        rows = _status_rows(driver, setup, "Guardianship")
        got = {(r["confirmed"], r["ended"], r["endedUndated"]) for r in rows.values()}
        assert len(got) == 1, rows
        dq = [(r["guardianship"], r["gdEnded"], r["gdUndated"], r["gdConfirmed"]) for r in _data_quality(driver, setup)]
        return got.pop(), dq

    assert seen() == ((False, 1, 0), [(0, 1, 0, False)]), "確認の記録が無い"
    _review(driver, setup, "Guardianship", gone["rec"], DAY(-3) + "T10:00:00+09:00")  # 終わる前の確認
    assert seen() == ((False, 1, 0), [(0, 1, 0, False)]), "確認の後に終わった後見があって、今 0 件"
    _review(driver, setup, "Guardianship", gone["rec"], DAY(-1) + "T23:00:00+09:00")  # 終わりの日と同じ日（その日は、まだ続いていた）
    assert seen() == ((False, 1, 0), [(0, 1, 0, False)]), "同じ日の確認は数えない"
    _review(driver, setup, "Guardianship", gone["rec"], DAY(0) + "T00:00:01+09:00")  # 終わった後の日
    assert seen() == ((True, 1, 0), [(0, 1, 0, True)]), "終わった後に確かめていれば、確認済み（0 件）と言える。禁忌の確認が無いので、一行は返る"
    for skill, row in _status_rows(driver, setup, "KeyPerson").items():
        assert (row["ended"], row.get("endedUndated", 0)) == (0, 0), "後見の数は、キーパーソンの行に混ざらない（%s）" % skill
    # 終わり方が終了で、終わりの日の記入が無い後見：いつ終わったか比べられないので、確認があっても確認済みと言わない
    _put(driver, guardianship_request(setup["admin"], setup["client"], ("Lapsed", {})))
    assert seen() == ((False, 2, 1), [(0, 2, 1, False)])
