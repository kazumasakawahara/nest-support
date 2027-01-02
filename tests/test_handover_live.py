"""キーパーソンの交代と終わり（2027-01-02 河原さん 10:47。台帳 G-183）。起動した試験用の DB で確かめる。NEST_LIVE_DB=1 のときだけ。
架空の人だけ。窓は偽物（本物の窓は出さない）。

- 先の日付の交代：前日・当日・翌日に、緊急時の照会に出るキーパーソンが 0 人にならない（日付を変えた本人を三人作って見る）
- 一組の未確定の続柄は、人の窓・端末（人を対象にした承認・差し戻し）からは決められない
- 同じ続柄に、未確定の交代の案が既にあれば、二つ目は止まる
- 2 番目の人が 1 番目になる交代、一度終わった人が戻る交代
- 次の人が新しい人：根拠の記録が未確定なら止まる。承認で、人と続柄も有効になる。監査の記録は、案の承認の一件
- 差し戻しでは、どちらも入らない。新しい人は差し戻される
- 終わりだけの案
- 承認の直前に、前の線が窓の時と違う・順位が期間で重なると、何も書かない
- 承認済みの交代の根拠の記録は、まだ取り消せない（取り消しは次の区切り）
- 端末の show は、名前を出さず ID で出す
- 名前のある架空の人 20 人（scripts/load_fictional_people.py の依頼）から、同じ「親」の人を選ぶと、窓に一行が出る
ここで作る依頼の形（scene_request）と補足メモの文は、DB を使わない試験（tests/test_handover_shapes.py）も、ゲートの検査と受付の読み方に通す。
"""
import datetime as dt
import os
import uuid
from zoneinfo import ZoneInfo

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import _count, _one, admin, driver  # noqa: E402,F401  フィクスチャ

TODAY = dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()  # 照会の「今日」と同じ、日本の日付
KIN = "姉から電話があった。"
NAMES = ("冬子", "春香", "秋夫", "ふゆこ", "はるか", "かくう")
MOTHER = ("冬子", "ふゆこ")
SISTER = ("春香", "はるか")


def day(n):
    return TODAY + dt.timedelta(days=n)


def _rid():
    return "req-" + uuid.uuid4().hex


def japanese(d):
    return "%d年%d月%d日" % (d.year, d.month, d.day)


def memo(start, prev="母", nxt="姉", rank=1):
    return "キーパーソンの交代：%sから%sへ（順位 %d、%sから）" % (prev, nxt, rank, japanese(start))


def end_memo(last, prev="母", rank=1):
    return "キーパーソンの終わり：%s（順位 %d、%sまで）" % (prev, rank, japanese(last))


def scene_request(admin, people):  # noqa: F811
    """人が作る依頼：架空の本人一人、有効な記録一件、その記録を根拠に本人に結んだ人たち。
    people は {名札: ((名, かな), [続柄の項目 {kind, rank?, since?, until?}, …])}"""
    text = "架空の話 %s：家族のことを、母が話した" % uuid.uuid4().hex[:8]
    human = lambda ref, label, props: {"ref": ref, "label": label, "origin": "Human", "properties": props}  # noqa: E731
    nodes = [human("c", "Client", {"familyName": "架空"}),
             human("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"})]
    rels = [{"type": "ABOUT", "from": "rec", "to": "c"}, {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": admin}}]
    for ref, ((given, kana), lines) in people.items():
        nodes.append(human(ref, "Person", {"familyName": "架空", "givenName": given, "familyNameKana": "かくう", "givenNameKana": kana}))
        for line in lines:
            rels.append({"type": "RELATED_TO", "from": ref, "to": "c", "properties": dict(
                {"certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active"}, **line)})
    return {"requestId": _rid(), "actorStaffId": admin, "nodes": nodes, "relationships": rels}


def family(sister=({"kind": "Sibling"},), mother=({"kind": "Parent"}, {"kind": "KeyPerson", "rank": 1})):
    """母（順位 1 のキーパーソン）と姉"""
    return {"mother": (MOTHER, list(mother)), "sister": (SISTER, list(sister))}


def _scene(driver, admin, people=None):  # noqa: F811
    from nest.gate import write as gw
    out = gw.submit(scene_request(admin, family() if people is None else people), driver)
    assert out["ok"], out["errors"]
    code = _one(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", id=out["ids"]["c"])[0]["code"]
    return dict(out["ids"], code=code, client=out["ids"]["c"])


def case(line, new=None):
    """交代の案と原文。new は、新しい人の続柄 (種類, 引用)。無ければ、次の人は既にいる人か、終わりだけ"""
    from tests.test_handover_intake import _case
    p, original = _case(memo=line, new=new)
    p.pop("clientId")
    return p, original


def _give(driver, admin, s, line, new=None, person=None):  # noqa: F811
    """受付に交代の案を出す。person は、偽の窓で選ぶ既にいる人。返り値 (返事, 窓に出た文)"""
    from nest.gate import choice, person_choice
    from nest.gate import proposal as gp
    from tests.test_window import chosen_in_the_window, row_of
    p, original = case(line, new)
    if person is None:
        return gp.submit(driver, admin, s["code"], original, p), ""
    store = choice.Store()
    first = person_choice.offer(driver, admin, s["code"], original, p, store=store)
    token = (first.get("personChoice") or {}).get("choiceToken")
    assert token, first
    row = row_of(store, token, lambda c: c["personId"] == person)
    assert row, "選ぶ人が一覧にいない"
    with chosen_in_the_window(row=row) as screen:
        out = person_choice.confirm(driver, admin, s["code"], token, store=store)
    return out, "\n".join(a for argv in screen.calls for a in argv[3:])


def _records(driver, s, status="Pending"):  # noqa: F811
    return [r["id"] for r in _one(driver, "MATCH (r:Record {status: $s})-[:ABOUT]->(:Client {clientId: $c}) RETURN r.recordId AS id ORDER BY id",
                                  s=status, c=s["client"])]


def _approve_records(driver, admin, s):  # noqa: F811
    from nest.gate import approve as ga
    for rec in _records(driver, s):
        done = ga.approve(driver, admin, {"label": "Record", "id": rec}, _rid())
        assert done["ok"], done


def _window(driver, s, chp):  # noqa: F811
    """承認の窓が読むもの（本物の照会）。返り値は、窓に出すものの一式（text・expect など）"""
    from nest.gate import review_window as rw
    found = rw.load(driver, s["code"], "ChangeProposal", chp)
    assert not found.get("errors"), found
    return found


def _approve(driver, admin, s, chp, expect=None):  # noqa: F811
    from nest.gate import approve as ga
    return ga.approve(driver, admin, {"label": "ChangeProposal", "id": chp}, _rid(), expect=_window(driver, s, chp)["expect"] if expect is None else expect)


def _lines(driver, s, person, kind="KeyPerson"):  # noqa: F811
    return _one(driver, "MATCH (p:Person {personId: $p})-[r:RELATED_TO {kind: $k}]->(:Client {clientId: $c}) "
                        "RETURN r.status AS status, r.rank AS rank, toString(r.since) AS since, toString(r.until) AS until, p.status AS person "
                        "ORDER BY rank, since, status", p=person, c=s["client"], k=kind)


def _now(driver, s):  # noqa: F811
    """緊急時の照会（emergency-protocol）に、今日のキーパーソンとして出る有効な人"""
    from tests.test_skill_current_relations_live import _query, _run
    [row] = _run(driver, _query("emergency-protocol", "RELATED_TO", "HAS_INVOLVEMENT"), code=s["code"])
    return [p["personId"] for p in row["people"]
            if p["kind"] == "KeyPerson" and p["status"] == "Active" and p["state"] in ("Continuing", "ContinuingUntil")]


def _no_names(*values):
    for value in values:
        for word in NAMES:
            assert word not in str(value), word


# ---- 先の日付の交代：前日・当日・翌日 ----

@pytest.mark.parametrize("offset, after, words", [
    (1, "mother", "前の人が出る（%s まで）。次の人は %s から出る"),    # 今日は、交代の前日
    (0, "sister", "次の人が出る（前の人は終了し、出ない）"),            # 当日
    (-1, "sister", "次の人が出る（前の人は終了し、出ない）"),           # 翌日
])
def test_someone_is_always_shown_in_the_emergency_on_the_day_before_the_day_and_the_day_after(driver, admin, offset, after, words):  # noqa: F811
    s = _scene(driver, admin)
    start = day(offset)
    out, shown = _give(driver, admin, s, memo(start), person=s["sister"])
    assert out["ok"] and out["handover"] is True, out
    _no_names(out)
    assert "交代の次の人" in shown and "架空 春香（かくう はるか）" in shown
    chp = out["ids"]["change-1"]
    assert _now(driver, s) == [s["mother"]], "入っただけでは、前の人のまま"
    _approve_records(driver, admin, s)
    found = _window(driver, s, chp)
    last = str(start - dt.timedelta(days=1))
    assert "前の人：架空 冬子（かくう ふゆこ）" in found["text"] and "次の人：架空 春香（かくう はるか）" in found["text"]
    assert "前の人の終わりの日：%s（この日までは続く。翌日から終了）" % last in found["text"]
    assert "次の人の始まりの日：%s" % start in found["text"]
    line = words % (last, start) if "%s" in words else words
    assert "承認すると、今日（%s）の緊急時には：%s" % (TODAY, line) in found["text"]
    done = _approve(driver, admin, s, chp, found["expect"])
    assert done["ok"], done
    _no_names(done)
    assert done["handover"]["previousPersonId"] == s["mother"] and done["handover"]["successorPersonId"] == s["sister"]
    assert [(r["status"], r["until"]) for r in _lines(driver, s, s["mother"])] == [("Active", last)], "終えた続柄の状態は変えない"
    assert [(r["status"], r["since"], r["rank"]) for r in _lines(driver, s, s["sister"])] == [("Active", str(start), 1)]
    assert _now(driver, s) == [s[after]], "緊急時に出るキーパーソンが 0 人にならない"
    assert _count(driver, "MATCH (a:AuditLog {action: 'Approve', targetLabel: 'ChangeProposal', targetId: $id}) RETURN count(a) AS n", id=chp) == 1
    assert _count(driver, "MATCH (a:AuditLog {action: 'Inactivate'})-[:AUDIT_FOR]->(:Person {personId: $p}) RETURN count(a) AS n",
                  p=s["mother"]) == 0, "交代で終えた人に、取り消しの記録は書かない"


# ---- 一組で扱う ----

def test_the_pending_line_of_the_set_cannot_be_decided_from_the_person(driver, admin):  # noqa: F811
    from nest.gate import approve as ga
    from nest.gate import review_window as rw
    s = _scene(driver, admin)
    out, _ = _give(driver, admin, s, memo(day(1)), person=s["sister"])
    chp = out["ids"]["change-1"]
    _approve_records(driver, admin, s)
    target = {"label": "Person", "id": s["sister"]}
    for done in (ga.approve(driver, admin, target, _rid(), client_code=s["code"]),
                 ga.reject(driver, admin, target, _rid(), reason="試験（架空）", client_code=s["code"]),
                 ga.approve(driver, admin, target, _rid())):
        assert not done["ok"] and chp in done["errors"][0] and "交代の案" in done["errors"][0], done
        _no_names(done)
    found = rw.load(driver, s["code"], "Person", s["sister"])
    assert chp in found["errors"][0] and "窓は出していない" in found["errors"][0]
    assert [r["status"] for r in _lines(driver, s, s["sister"])] == ["Pending"], "何も変わっていない"
    assert _approve(driver, admin, s, chp)["ok"], "交代の案の窓からは、決められる"


def test_a_second_pending_handover_on_the_same_line_is_stopped(driver, admin):  # noqa: F811
    s = _scene(driver, admin)
    first, _ = _give(driver, admin, s, memo(day(1)), person=s["sister"])
    second, _ = _give(driver, admin, s, memo(day(5)), person=s["sister"])
    assert first["ok"] and not second["ok"], second
    assert any(first["ids"]["change-1"] in e and "未確定の交代・終わりの案が既にある" in e for e in second["errors"]), second["errors"]
    ended, _ = _give(driver, admin, s, end_memo(day(3)))
    assert not ended["ok"] and any(first["ids"]["change-1"] in e for e in ended["errors"]), "終わりだけの案も、同じ続柄なら止まる"
    assert _count(driver, "MATCH (p:ChangeProposal {kind: 'Handover'})-[:ABOUT]->(:Client {clientId: $c}) RETURN count(p) AS n", c=s["client"]) == 1


# ---- 2 番目の人が 1 番目になる・一度終わった人が戻る ----

def test_the_second_becomes_the_first_and_the_second_line_stays(driver, admin):  # noqa: F811
    s = _scene(driver, admin, family(sister=({"kind": "Sibling"}, {"kind": "KeyPerson", "rank": 2})))
    out, shown = _give(driver, admin, s, memo(day(0)), person=s["sister"])
    assert out["ok"], out
    assert "キーパーソン（順位 2）" in shown
    _approve_records(driver, admin, s)
    found = _window(driver, s, out["ids"]["change-1"])
    assert "次の人は、順位 2 のキーパーソンでもある（その続柄は残る）" in found["text"]
    done = _approve(driver, admin, s, out["ids"]["change-1"], found["expect"])
    assert done["ok"] and done["handover"]["otherRanks"] == [2], done
    assert [(r["rank"], r["status"]) for r in _lines(driver, s, s["sister"])] == [(1, "Active"), (2, "Active")]
    assert _now(driver, s) == [s["sister"], s["sister"]], "順位 1 と順位 2 の両方に出る（順位 2 は、職員が終わりの案で終える）"


def test_one_who_ended_comes_back(driver, admin):  # noqa: F811
    was = {"kind": "KeyPerson", "rank": 1, "since": str(day(-400)), "until": str(day(-100))}
    s = _scene(driver, admin, family(sister=({"kind": "Sibling"}, was),
                                     mother=({"kind": "Parent"}, {"kind": "KeyPerson", "rank": 1, "since": str(day(-99))})))
    out, _ = _give(driver, admin, s, memo(day(0)), person=s["sister"])
    assert out["ok"], out
    _approve_records(driver, admin, s)
    done = _approve(driver, admin, s, out["ids"]["change-1"])
    assert done["ok"] and done["handover"]["otherRanks"] == [], done
    assert [(r["status"], r["since"], r["until"]) for r in _lines(driver, s, s["sister"])] == [
        ("Active", str(day(-400)), str(day(-100))), ("Active", str(day(0)), None)]
    assert _now(driver, s) == [s["sister"]]


# ---- 次の人が新しい人 ----

def test_a_new_person_becomes_the_next_and_is_approved_with_the_handover(driver, admin):  # noqa: F811
    from nest.gate import approve as ga
    s = _scene(driver, admin, {"mother": family()["mother"]})
    out, _ = _give(driver, admin, s, memo(day(0)), new=("Sibling", KIN))
    assert out["ok"] and out["counts"]["ChangeProposal"] == 1 and out["counts"]["Person"] == 1, out
    chp = out["ids"]["change-1"]
    (new,) = [r["id"] for r in _one(driver, "MATCH (p:Person {status: 'Pending'})-[:RELATED_TO]->(:Client {clientId: $c}) "
                                            "RETURN DISTINCT p.personId AS id", c=s["client"])]
    stopped = ga.approve(driver, admin, {"label": "ChangeProposal", "id": chp}, _rid())
    assert not stopped["ok"] and "先に" in stopped["errors"][0], "根拠の記録が未確定"
    (memo_record,) = [r["id"] for r in _one(driver, "MATCH (:ChangeProposal {changeProposalId: $id})-[:EVIDENCED_BY]->(r:Record) "
                                                    "RETURN r.recordId AS id", id=chp)]
    assert ga.approve(driver, admin, {"label": "Record", "id": memo_record}, _rid())["ok"]
    stopped = ga.approve(driver, admin, {"label": "ChangeProposal", "id": chp}, _rid())
    assert not stopped["ok"] and "次の人の続柄の根拠の記録が未確定" in stopped["errors"][0] and "先に" in stopped["errors"][0], stopped
    held = ga.approve(driver, admin, {"label": "Person", "id": new}, _rid(), client_code=s["code"])
    assert not held["ok"] and chp in held["errors"][0], "新しい人も、人の窓からは決められない"
    _approve_records(driver, admin, s)
    found = _window(driver, s, chp)
    assert "次の人は新しい人（未確定）。承認すると、人と、この本人への続柄も有効になる" in found["text"]
    done = _approve(driver, admin, s, chp, found["expect"])
    assert done["ok"] and done["handover"]["personActivated"] is True and done["handover"]["successorPersonId"] == new, done
    assert [(r["status"], r["person"]) for r in _lines(driver, s, new)] == [("Active", "Active")]
    assert [r["status"] for r in _lines(driver, s, new, kind="Sibling")] == ["Active"]
    assert _now(driver, s) == [new]
    assert _count(driver, "MATCH (a:AuditLog {action: 'Approve'}) WHERE a.targetId IN [$chp, $p] AND a.targetLabel IN ['ChangeProposal', 'Person', 'RELATED_TO'] "
                          "RETURN count(a) AS n", chp=chp, p=new) == 1, "監査の記録は、案の承認の一件だけ"


# ---- 差し戻し ----

def test_rejecting_puts_neither_in(driver, admin):  # noqa: F811
    from nest.gate import approve as ga
    s = _scene(driver, admin)
    out, _ = _give(driver, admin, s, memo(day(0)), person=s["sister"])
    done = ga.reject(driver, admin, {"label": "ChangeProposal", "id": out["ids"]["change-1"]}, _rid(), reason="日付が違う（架空）")
    assert done["ok"], done
    assert [(r["status"], r["until"]) for r in _lines(driver, s, s["mother"])] == [("Active", None)]
    assert [r["status"] for r in _lines(driver, s, s["sister"])] == ["Inactive"]
    assert [r["status"] for r in _lines(driver, s, s["sister"], kind="Sibling")] == ["Active"], "前からの続柄は変わらない"
    assert _now(driver, s) == [s["mother"]]
    again, _ = _give(driver, admin, s, memo(day(2)), person=s["sister"])
    assert again["ok"], "差し戻した後は、出し直せる"


def test_rejecting_a_handover_to_a_new_person_rejects_the_person_too(driver, admin):  # noqa: F811
    from nest.gate import approve as ga
    s = _scene(driver, admin, {"mother": family()["mother"]})
    out, _ = _give(driver, admin, s, memo(day(0)), new=("Sibling", KIN))
    (new,) = [r["id"] for r in _one(driver, "MATCH (p:Person {status: 'Pending'})-[:RELATED_TO]->(:Client {clientId: $c}) "
                                            "RETURN DISTINCT p.personId AS id", c=s["client"])]
    assert ga.reject(driver, admin, {"label": "ChangeProposal", "id": out["ids"]["change-1"]}, _rid(), reason="別の人（架空）")["ok"]
    assert _one(driver, "MATCH (p:Person {personId: $p}) RETURN p.status AS status", p=new)[0]["status"] == "Inactive"
    assert {r["status"] for r in _lines(driver, s, new)} | {r["status"] for r in _lines(driver, s, new, kind="Sibling")} == {"Inactive"}
    assert _now(driver, s) == [s["mother"]]


# ---- 終わりだけ ----

@pytest.mark.parametrize("offset, left, words", [(0, "mother", "前の人が出る（%s まで）。その後、この順位のキーパーソンはいなくなる"),
                                                 (-1, None, "この順位のキーパーソンは出ない（前の人は終了し、出ない）")])
def test_an_end_alone_writes_only_the_last_day(driver, admin, offset, left, words):  # noqa: F811
    s = _scene(driver, admin)
    last = day(offset)
    out, _ = _give(driver, admin, s, end_memo(last))
    assert out["ok"], out
    _approve_records(driver, admin, s)
    found = _window(driver, s, out["ids"]["change-1"])
    assert "終わりの案（キーパーソン・順位 1）" in found["text"] and "次の人：いない（終わりだけ）" in found["text"]
    assert (words % last if "%s" in words else words) in found["text"]
    done = _approve(driver, admin, s, out["ids"]["change-1"], found["expect"])
    assert done["ok"] and done["handover"]["successorPersonId"] is None, done
    assert [(r["status"], r["until"]) for r in _lines(driver, s, s["mother"])] == [("Active", str(last))]
    assert _now(driver, s) == ([s[left]] if left else [])


# ---- 承認の直前の確かめ ----

def test_nothing_is_written_when_the_line_changed_after_the_window(driver, admin):  # noqa: F811
    s = _scene(driver, admin)
    out, _ = _give(driver, admin, s, memo(day(1)), person=s["sister"])
    chp = out["ids"]["change-1"]
    _approve_records(driver, admin, s)
    seen = _window(driver, s, chp)["expect"]
    # 窓の後に、前の人の続柄が変わった（試験用の DB に直接書く。本物では、別の承認がこれに当たる）
    driver.execute_query("MATCH (:Person {personId: $p})-[r:RELATED_TO {kind: 'KeyPerson'}]->(:Client {clientId: $c}) SET r.since = date($d)",
                         {"p": s["mother"], "c": s["client"], "d": str(day(-30))}, database_="neo4j")
    done = _approve(driver, admin, s, chp, seen)
    assert not done["ok"] and "窓を出した後に変わった" in done["errors"][0], done
    assert [(r["status"], r["until"]) for r in _lines(driver, s, s["mother"])] == [("Active", None)]
    assert [r["status"] for r in _lines(driver, s, s["sister"])] == ["Pending"]
    assert _approve(driver, admin, s, chp)["ok"], "窓を出し直せば、承認できる"


def test_nothing_is_written_when_the_rank_is_taken_in_the_period(driver, admin):  # noqa: F811
    s = _scene(driver, admin, dict(family(), uncle=(("秋夫", "あきお"), [{"kind": "OtherRelative"}])))
    out, _ = _give(driver, admin, s, memo(day(1)), person=s["sister"])
    chp = out["ids"]["change-1"]
    _approve_records(driver, admin, s)
    # 窓の後に、同じ順位で期間の重なる有効な人ができた（試験用の DB に直接書く）
    driver.execute_query("MATCH (p:Person {personId: $p}), (c:Client {clientId: $c}) "
                         "CREATE (p)-[:RELATED_TO {kind: 'KeyPerson', rank: 1, status: 'Active', since: date($d), certainty: 'Hearsay', "
                         "evidenceRecordIds: [$r]}]->(c)", {"p": s["uncle"], "c": s["client"], "d": str(day(1)), "r": s["rec"]}, database_="neo4j")
    from nest.gate import approve as ga
    done = ga.approve(driver, admin, {"label": "ChangeProposal", "id": chp}, _rid())
    assert not done["ok"] and "期間の重なる" in done["errors"][0], done
    assert [(r["status"], r["until"]) for r in _lines(driver, s, s["mother"])] == [("Active", None)]
    assert [r["status"] for r in _lines(driver, s, s["sister"])] == ["Pending"]


# ---- 取り消しは、次の区切り。それまでは止める ----

def test_the_record_under_an_approved_handover_cannot_be_withdrawn_yet(driver, admin):  # noqa: F811
    from nest.gate import approve as ga
    from nest.gate import proposal as gp
    s = _scene(driver, admin)
    out, _ = _give(driver, admin, s, memo(day(0)), person=s["sister"])
    chp = out["ids"]["change-1"]
    _approve_records(driver, admin, s)
    assert _approve(driver, admin, s, chp)["ok"]
    (record,) = [r["id"] for r in _one(driver, "MATCH (:ChangeProposal {changeProposalId: $id})-[:EVIDENCED_BY]->(r:Record) RETURN r.recordId AS id", id=chp)]
    asked = gp.submit(driver, admin, s["code"], "", {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": record}]})
    assert asked["ok"], asked
    done = ga.approve_withdraw(driver, admin, {"label": "ChangeProposal", "id": asked["ids"]["change-1"]}, _rid(), "取り違え（架空の理由）")
    assert not done["ok"] and chp in done["errors"][0] and "まだ取り消せない" in done["errors"][0], done
    assert [r["status"] for r in _lines(driver, s, s["sister"])] == ["Active"] and _now(driver, s) == [s["sister"]]
    direct = gp.submit(driver, admin, s["code"], "", {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": chp}]})
    assert not direct["ok"] and any("失効の案でない" in e for e in direct["errors"]), "交代の案そのものの取り消しも、まだ受けない"


# ---- 端末 ----

def test_the_terminal_shows_a_handover_with_ids(driver, admin, capsys):  # noqa: F811
    from tests.test_review_show_content import _script
    s = _scene(driver, admin)
    out, _ = _give(driver, admin, s, memo(day(1)), person=s["sister"])
    assert _script().main(["show", "--id", out["ids"]["change-1"]], driver=driver) == 0
    shown = capsys.readouterr().out
    assert "  前の人：%s" % s["mother"] in shown and "  次の人：%s" % s["sister"] in shown and "今日（%s）の緊急時には" % TODAY in shown
    _no_names(shown)


# ---- 名前のある架空の人 20 人 ----

def test_twenty_named_people_and_a_parent_chosen_among_two(driver, admin):  # noqa: F811
    import importlib.util
    from pathlib import Path

    from nest.gate import write as gw
    spec = importlib.util.spec_from_file_location("load_fictional_people", Path(__file__).resolve().parents[1] / "scripts/load_fictional_people.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    made = gw.submit(tool.people_request(admin, _rid()), driver)
    assert made["ok"], made["errors"]
    code = _one(driver, "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code", id=made["ids"]["c"])[0]["code"]
    s = dict(made["ids"], code=code, client=made["ids"]["c"])
    assert _now(driver, s) == [s["p01"], s["p03"]], "母が順位 1、姉が順位 2"
    out, shown = _give(driver, admin, s, memo(day(0), nxt="父"), person=s["p02"])
    assert out["ok"], out
    assert "同じ「親」の人が、ほかに 1 人います。名前で確かめてください。" in shown
    assert shown.count("登録 ") >= 20, "20 人が一覧に出る"
    _no_names(out)
    _approve_records(driver, admin, s)
    assert _approve(driver, admin, s, out["ids"]["change-1"])["ok"]
    assert _now(driver, s) == [s["p02"], s["p03"]]
