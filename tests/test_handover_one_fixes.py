"""キーパーソンと交代（一）の直し（2027-01-02 河原さん。台帳 G-177）。DB を使わない。

1. 続柄だけ無効（Inactive）で、終わりの日が今日のものは、まだ「終了」と読まない（InactiveFutureEnd）
2. 取り消しの窓の「この後、有効な○は 0 件になる」：残りの数も、外す数も、今日のものだけで数える
   （始まりの日が空か今日以前、終わりの日が空か今日以降。後見は、終わり方が続いているものだけ）。
   始まりの日が先の人がいるときは「今のキーパーソンは 0 件になる（YYYY-MM-DD から始まる人が n 人）」と出す
3. 後見の「確認済み」の言い方を、キーパーソンと同じ形にする（スキル 5 本と data-quality-agent の照会 2）
4. 正典の「状態」の行の言い回し
"""
import pathlib
import re

import pytest

from nest.gate import approve as ga
from nest.gate import review_window as rw
from tests.test_handover_one import _personal, _skill
from tests.test_read_skills_canon import _problems
from tests.test_review_window_text import PLACES, ev
from tests.test_withdraw_gate import CHP, CLIENT, PER, REC, REC2, REV, TODAY, _fact, _world
from tests.test_withdraw_window import data

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATUS = ("emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard")
# 「確認の状況」の領域に後見（Guardianship）を持つスキル。visit-prep の領域は禁忌・推奨ケア・キーパーソンの三つだけ（2027-01-02 河原さん。台帳 G-178）
GUARDED = ("emergency-protocol", "neo4j-support-db", "ecomap-generator", "onboarding-wizard")
YESTERDAY, TOMORROW, LATER = "2026-12-31", "2027-01-02", "2027-02-01"
PER2 = "PER-" + "7" * 26
INV = "INV-" + "3" * 26
ZERO = {"NgAction": 0, "CarePreference": 0, "KeyPerson": 0, "Guardianship": 0, "Certificate": 0, "CareRole": 0}


def _kp(person=PER, since=None, until=None, evidence=None):
    return {"personId": person, "kind": "KeyPerson", "status": "Active", "rank": 1, "since": since, "until": until,
            "evidence": [{"id": REC, "status": "Active"}] if evidence is None else evidence}


def _gd(iid=INV, howEnded="Ongoing", startDate=None, endDate=None):
    node = {"kind": "Guardianship", "howEnded": howEnded}
    node.update({k: v for k, v in (("startDate", startDate), ("endDate", endDate)) if v})
    return _fact("Involvement", iid, **node)


def _counts(**n):
    return dict(ZERO, **n)


# ---- 2. 外す数も、今日のものだけで数える ----

def test_withdrawing_the_record_of_one_who_ended_does_not_say_zero():
    """(ア) 終わった人（until が昨日。有効のまま）の記録を取り消しても、今の人が別に一人いれば「0 件になる」と出さない"""
    plan = ga.withdraw_plan(_world(relations=[_kp(until=YESTERDAY)], counts=_counts(KeyPerson=1)))
    assert plan["errors"] == [] and plan["relations"] == [{"personId": PER, "kind": "KeyPerson"}], "続柄そのものは外す"
    assert plan["emptied"] == [] and plan["later"] == {}


def test_the_last_day_is_still_today():
    plan = ga.withdraw_plan(_world(relations=[_kp(until=TODAY)], counts=_counts(KeyPerson=1)))
    assert plan["emptied"] == ["KeyPerson"] and plan["later"] == {}


def test_one_who_starts_today_is_of_today_and_one_who_starts_tomorrow_is_not():
    assert ga.withdraw_plan(_world(relations=[_kp(since=TODAY)], counts=_counts(KeyPerson=1)))["emptied"] == ["KeyPerson"]
    plan = ga.withdraw_plan(_world(relations=[_kp(since=TOMORROW)], counts=_counts(KeyPerson=1), later={"KeyPerson": [TOMORROW]}))
    assert plan["emptied"] == [], "先の人の記録を取り消しても、今の人は減らない"


def test_zero_today_is_told_even_when_someone_starts_later():
    """(イ) 今の人の記録を取り消すとき、始まりの日が先の人が一人いても、今は 0 件になる"""
    plan = ga.withdraw_plan(_world(relations=[_kp()], counts=_counts(KeyPerson=1), later={"KeyPerson": [LATER]}))
    assert plan["emptied"] == ["KeyPerson"] and plan["later"] == {"KeyPerson": [LATER]}


def test_a_later_one_that_goes_with_the_record_is_not_named_as_coming():
    plan = ga.withdraw_plan(_world(relations=[_kp(), _kp(PER2, since=LATER)], counts=_counts(KeyPerson=1),
                                   later={"KeyPerson": [LATER, "2027-03-01"]}))
    assert plan["emptied"] == ["KeyPerson"] and plan["later"] == {"KeyPerson": ["2027-03-01"]}, "一緒に外れる先の人は、数えない"


def test_a_world_without_the_later_list_or_the_dates_still_works():
    """欄そのものが無い世界（前の形）でも落ちない。日付の無い続柄は、今日のものと読む"""
    world = _world(relations=[{"personId": PER, "kind": "KeyPerson", "status": "Active", "rank": 1,
                               "evidence": [{"id": REC, "status": "Active"}]}], counts=_counts(KeyPerson=1))
    assert "later" not in world
    plan = ga.withdraw_plan(world)
    assert plan["emptied"] == ["KeyPerson"] and plan["later"] == {}


@pytest.mark.parametrize("gd, emptied", [
    (_gd(), ["Guardianship"]),
    (_gd(endDate=TODAY), ["Guardianship"]),
    (_gd(howEnded="Unknown"), ["Guardianship"]),
    (_gd(endDate=YESTERDAY), []),          # 終わりの日が昨日以前
    (_gd(howEnded="Lapsed"), []),          # 終わり方が終了（終わりの日の記入なし）
    (_gd(howEnded="Transitioned", endDate=TOMORROW), []),
    (_gd(startDate=TOMORROW), []),         # 始まりの日が先
])
def test_guardianship_is_counted_the_same_way(gd, emptied):
    plan = ga.withdraw_plan(_world(dependents=[gd], counts=_counts(Guardianship=1)))
    assert ("Involvement", INV) in [(i["label"], i["id"]) for i in plan["items"]], "関わりそのものは外す"
    assert plan["emptied"] == emptied


def test_a_later_guardianship_is_told_by_its_start_date():
    plan = ga.withdraw_plan(_world(dependents=[_gd()], counts=_counts(Guardianship=1), later={"Guardianship": [LATER]}))
    assert plan["emptied"] == ["Guardianship"] and plan["later"] == {"Guardianship": [LATER]}


def test_a_review_alone_turns_unconfirmed_by_the_same_count():
    """(ウ) 確認の記録だけが外れるとき：残りの数は「今日のもの」（終わった人・先の人は、世界の数に入っていない）"""
    review = {"id": REV, "domain": "KeyPerson", "status": "Active", "reviewedAt": "2026-12-01T00:00:00Z",
              "confirms": [{"id": REC, "status": "Active"}]}
    gone = _world(reviews=[review], counts=_counts(), reviewCounts={"KeyPerson": 1}, later={"KeyPerson": [LATER]})
    assert ga.withdraw_plan(gone)["unconfirmed"] == ["KeyPerson"], "今 0 人（先の人がいても）なら、確認済み（0 件）から未確認に変わる"
    still = _world(reviews=[review], counts=_counts(KeyPerson=1), reviewCounts={"KeyPerson": 1})
    assert ga.withdraw_plan(still)["unconfirmed"] == []
    # 終わった人の続柄と確認の記録が一緒に外れるとき：今の人は減らないので、今 0 人なら未確認に変わる
    both = _world(reviews=[review], relations=[_kp(until=YESTERDAY)], counts=_counts(), reviewCounts={"KeyPerson": 1})
    plan = ga.withdraw_plan(both)
    assert plan["emptied"] == [] and plan["unconfirmed"] == ["KeyPerson"]


# ---- 2. 読む所（照会の文） ----

def _flat(q):
    return re.sub(r"\s+", " ", q)


def test_what_remains_is_counted_for_today_only():
    q = _flat(ga.W_COUNTS)
    assert "WHERE (r.since IS NULL OR r.since <= today) AND (r.until IS NULL OR r.until >= today) } AS KeyPerson" in q
    assert ("WHERE i.howEnded IN ['Ongoing', 'Unknown'] AND (i.startDate IS NULL OR i.startDate <= today) "
            "AND (i.endDate IS NULL OR i.endDate >= today) } AS Guardianship") in q


def test_the_relations_are_read_with_their_dates():
    assert "toString(r.since) AS since, toString(r.until) AS until" in _flat(ga.W_RELATIONS)


def test_those_who_start_later_are_read_by_their_start_date():
    q = _flat(ga.W_LATER)
    assert "r.since > date({timezone: 'Asia/Tokyo'})" in q and "RETURN 'KeyPerson' AS domain, toString(r.since) AS day" in q
    assert "i.startDate > date({timezone: 'Asia/Tokyo'})" in q and "i.howEnded IN ['Ongoing', 'Unknown']" in q
    assert "RETURN 'Guardianship' AS domain, toString(i.startDate) AS day" in q
    assert q.count("status: 'Active'") == 2, "有効なものだけ（未確定は数えない。残りの数と同じ）"


class _Tx:
    def __init__(self):
        self.queries = []

    def run(self, query, **p):
        self.queries.append(query)
        if query == ga.W_CHANGE:
            return [{"kind": "Withdraw", "status": "Pending", "targetLabel": "Record", "targetId": REC, "payload": "{}",
                     "client": CLIENT, "code": "C-7K3M9Q"}]
        if query == ga.W_LATER:
            assert p == {"client": CLIENT}
            return [{"domain": "KeyPerson", "day": "2027-03-01"}, {"domain": "KeyPerson", "day": LATER},
                    {"domain": "Guardianship", "day": LATER}]
        if query == ga.W_COUNTS:
            return [dict(ZERO, KeyPerson=1)]
        if "AS mine" in query:
            return [{"status": "Active", "mine": True, "node": {}, "kind": None, "payload": None, "subjectLabel": None}]
        return []


def test_the_world_carries_those_who_start_later():
    tx = _Tx()
    world = ga.withdraw_world(tx, CHP)
    assert world["later"] == {"KeyPerson": [LATER, "2027-03-01"], "Guardianship": [LATER]}
    assert ga.W_LATER in tx.queries and world["counts"]["KeyPerson"] == 1


# ---- 2. 窓の文 ----

def _window(**over):
    w = _world(**over)
    w["target"]["node"] = {"kind": "Interview"}
    return rw.compose(data(w, [ev(REC)]), PLACES)


def _named(person=PER, **more):
    return dict(_kp(person, **more), familyName="架空", givenName="花子")


def test_the_window_does_not_say_zero_for_one_who_ended():
    text = _window(relations=[_named(until=YESTERDAY)], counts=_counts(KeyPerson=1))
    assert "キーパーソン　架空 花子" in text and "0 件になる" not in text


def test_the_window_names_the_day_the_next_one_starts():
    text = _window(relations=[_named()], counts=_counts(KeyPerson=1), later={"KeyPerson": [LATER]})
    assert text.endswith("  この後、今のキーパーソンは 0 件になる（2027-02-01 から始まる人が 1 人）。それまで、キーパーソンは「未確認」と出る。")
    assert "有効なキーパーソンは 0 件になる" not in text


def test_the_window_counts_those_of_the_same_day_and_tells_the_later_ones_apart():
    text = _window(relations=[_named()], counts=_counts(KeyPerson=1), later={"KeyPerson": [LATER, LATER]})
    assert "（2027-02-01 から始まる人が 2 人）" in text
    text = _window(relations=[_named()], counts=_counts(KeyPerson=1), later={"KeyPerson": ["2027-03-01", LATER, "2027-04-01"]})
    assert "（2027-02-01 から始まる人が 1 人。その後から始まる人が 2 人）" in text


def test_the_window_tells_a_later_guardianship_in_its_own_words():
    text = _window(dependents=[_gd()], counts=_counts(Guardianship=1), later={"Guardianship": [LATER]})
    assert text.endswith("  この後、今の後見は 0 件になる（2027-02-01 から始まる後見が 1 件）。それまで、後見は「未確認」と出る。")


def test_with_no_one_coming_the_words_are_as_before():
    text = _window(relations=[_named()], counts=_counts(KeyPerson=1))
    assert text.endswith("  この後、有効なキーパーソンは 0 件になる。キーパーソンは「未確認」と出る。")


# ---- 1. 続柄だけ無効で、終わりの日が今日 ----

def test_an_inactive_relation_that_ends_today_is_not_read_as_ended():
    """DB を使う試験（tests/test_skill_results_live.py）と同じ期待値：無効で until が今日は InactiveFutureEnd、昨日は Ended"""
    (q,) = [q for q in _personal("resilience-checker") if "kind: 'Parent'" in q]
    flat = _flat(q)
    ended = "WHEN rt.until IS NOT NULL AND rt.until < today THEN 'Ended'"
    voided = "WHEN rt.status = 'Inactive' AND rt.until IS NOT NULL THEN 'InactiveFutureEnd'"
    assert "date({timezone: 'Asia/Tokyo'}) AS today" in flat and ended in flat and voided in flat
    assert flat.index(ended) < flat.index(voided), "昨日以前だけが終了。今日が終わりの日の無効な続柄は、終了と読まない"
    assert "rt.until <= today" not in flat
    src = (ROOT / "tests" / "test_skill_results_live.py").read_text(encoding="utf-8")
    assert 'rel("exparent", "Parent", status="Inactive", until=day(-1))' in src
    assert 'rel("endstoday", "Parent", status="Inactive", until=day(0))' in src
    assert 'household["endstoday"]: "InactiveFutureEnd"' in src


# ---- 3. 後見の「確認済み」 ----

ENDED_GD = ("WHERE domain = 'Guardianship' AND eg.status = 'Active' "
            "AND (NOT eg.howEnded IN ['Ongoing', 'Unknown'] OR eg.endDate < date({timezone: 'Asia/Tokyo'}))")


@pytest.mark.parametrize("skill", GUARDED)
def test_an_ended_guardianship_is_read_like_an_ended_key_person(skill):
    (q,) = [q for q in _personal(skill) if "AS confirmed" in q]
    flat = _flat(q)
    assert "OPTIONAL MATCH (eg:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c) " + ENDED_GD in flat
    assert "sum(CASE WHEN eg IS NOT NULL AND eg.endDate IS NULL THEN 1 ELSE 0 END) AS endedUndated" in flat
    assert "kpEnded, kpEndedOn, count(eg) AS gdEnded, max(eg.endDate) AS gdEndedOn," in flat
    assert "kpEnded + gdEnded AS ended, CASE WHEN domain = 'KeyPerson' THEN kpEndedOn ELSE gdEndedOn END AS lastEndedOn" in flat
    assert "+ count(" not in flat and "ELSE max(" not in flat, "数えた値と、まとめる前の値を、一つの式に混ぜない（neo4j 5 が止める）"
    assert "RETURN domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, ended, lastEndedOn, endedUndated," in flat
    assert "AND endedUndated = 0 AND CASE WHEN lastReviewedAt IS NULL OR lastEndedOn IS NULL THEN true" in flat
    assert "> lastEndedOn END AS confirmed" in flat, "終わりの日より後の日の確認だけを数える（キーパーソンと同じ）"


def _domains(skill):
    (q,) = [q for q in _personal(skill) if "AS confirmed" in q]
    return re.search(r"UNWIND \[(.*?)\] AS domain", q).group(1)


def test_guardianship_is_read_only_where_it_is_a_domain():
    """後見の一段は、領域に後見を持つスキルにだけ置く。領域に無いスキルに置いても働かない（行が返らない）"""
    for skill in STATUS:
        (q,) = [q for q in _personal(skill) if "AS confirmed" in q]
        assert ("'Guardianship'" in _domains(skill)) == (skill in GUARDED), skill
        assert ("eg:Involvement" in q) == (skill in GUARDED), skill
    assert _domains("visit-prep") == "'NgAction', 'CarePreference', 'KeyPerson'", "領域は足さない"


def test_visit_prep_is_as_it_was_before_the_guardianship_step():
    (q,) = [q for q in _personal("visit-prep") if "AS confirmed" in q]
    assert ("WITH domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, count(et) AS ended, max(et.until) AS lastEndedOn "
            "RETURN domain, lastReviewedAt, informantKinds, withdrawn, lastWithdrawnAt, ended, lastEndedOn, "
            "lastReviewedAt IS NOT NULL AND (lastWithdrawnAt IS NULL OR lastReviewedAt > lastWithdrawnAt) "
            "AND CASE WHEN lastReviewedAt IS NULL OR lastEndedOn IS NULL THEN true") in q
    text = _skill("visit-prep")
    for word in ("endedUndated", "終わった後見", "gdEnded", "kpEnded"):
        assert word not in text, word
    assert "未確認（終わった人が n 人）" in text, "キーパーソンの言い方は残す"


@pytest.mark.parametrize("skill", GUARDED)
def test_the_skill_tells_how_to_say_it(skill):
    text = _skill(skill)
    assert "未確認（終わった後見が n 件）" in text and "未確認（終わった後見が n 件。終わりの日の記入なし）" in text
    assert "endedUndated" in text


def test_the_data_quality_skill_uses_the_same_rule_for_guardianship():
    (q,) = [q for q in _personal("data-quality-agent") if "gdConfirmed" in q]
    flat = _flat(q)
    assert ("OPTIONAL MATCH (eg:Involvement {kind: 'Guardianship'})-[:CONCERNS]->(c) WHERE eg.status = 'Active' "
            "AND (NOT eg.howEnded IN ['Ongoing', 'Unknown'] OR eg.endDate < today)") in flat
    assert "count(eg) AS gdEnded, max(eg.endDate) AS gdEndedOn" in flat
    assert "sum(CASE WHEN eg IS NOT NULL AND eg.endDate IS NULL THEN 1 ELSE 0 END) AS gdUndated" in flat
    assert ("AND gdUndated = 0 AND CASE WHEN gdReviewedAt IS NULL OR gdEndedOn IS NULL THEN true "
            "ELSE date({date: datetime({datetime: gdReviewedAt, timezone: 'Asia/Tokyo'})}) > gdEndedOn END AS gdConfirmed") in flat
    assert "guardianship, gdEnded, gdUndated, ngConfirmed, kpConfirmed, gdConfirmed" in flat
    text = _skill("data-quality-agent")
    assert "未確認（終わった後見が n 件。終わりの日の記入なし）" in text


@pytest.mark.parametrize("skill", STATUS + ("data-quality-agent",))
def test_every_query_still_passes_the_read_guard(skill):
    for q in _personal(skill):
        assert _problems("personal", q) == [], q[:80]


def test_the_rule_for_guardianship_is_in_the_semantics():
    text = (ROOT / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
    part = text[text.index("### SEM-HND-01"):]
    part = part[:part.index("\n### ", 10)]
    assert "終わった後見" in part and "終わりの日の記入なし" in part
    assert "始まりの日が先" in part, "取り消しの窓の数え方（今日のものだけ）も、ここに書く"


# ---- 4. 正典の「状態」の行 ----

def test_the_status_line_of_the_canon_says_one_before_only_once():
    line = (ROOT / "docs" / "SCHEMA.md").read_text(encoding="utf-8").splitlines()[2]
    assert line.startswith("- 状態：v0.18") and line.count("一つ前は") == 1
    assert "一つ前は v0.17" in line and "その前は v0.16" in line


# ---- DB を使う試験（tests/test_handover_one_fixes_live.py）が入れる形と、見る期待値を、DB なしでも確かめる ----

def test_what_the_live_tests_put_in_passes_the_gate_check():
    from nest.gate import validate as gv
    from tests import test_handover_one_fixes_live as live
    staff = "STF-" + "1" * 26
    for req in (live.key_person_request(staff, CLIENT), live.key_person_request(staff, CLIENT, until=YESTERDAY),
                live.key_person_request(staff, CLIENT, since=LATER), live.bare_record_request(staff, CLIENT),
                live.guardianship_request(staff, CLIENT, ("Ongoing", {"endDate": YESTERDAY}), ("Lapsed", {})),
                live.guardianship_request(staff, CLIENT, ("Ongoing", {"startDate": LATER}))):
        out = gv.validate(req)
        assert out["ok"], out["errors"]


def test_the_columns_the_live_tests_read_are_returned():
    for skill in STATUS:
        (q,) = [q for q in _personal(skill) if "AS confirmed" in q]
        for col in ("ended", "withdrawn", "lastReviewedAt") + (("endedUndated",) if skill in GUARDED else ()):
            assert re.search(r"RETURN .*\b%s\b" % col, q), (skill, col)
    src = (ROOT / "tests" / "test_handover_one_fixes_live.py").read_text(encoding="utf-8")
    assert 'GUARDED = ("emergency-protocol", "neo4j-support-db", "ecomap-generator", "onboarding-wizard")' in src
    assert 'for skill in (GUARDED if domain == "Guardianship" else STATUS)}' in src, "後見の行は、領域に後見を持つ 4 本だけで読む"
    (q,) = [q for q in _personal("data-quality-agent") if "gdConfirmed" in q]
    for col in ("guardianship", "gdEnded", "gdUndated", "gdConfirmed", "keyPersons", "kpEnded", "kpConfirmed"):
        assert re.search(r"RETURN .*\b%s\b" % col, q), col
    (q,) = [q for q in _personal("emergency-protocol") if "RELATED_TO" in q and "HAS_INVOLVEMENT" in q]
    assert "NotStarted" in q
    src = (ROOT / "tests" / "test_end_day_live.py").read_text(encoding="utf-8")
    assert '(row["KeyPerson"], row["Guardianship"]) == (1, 0)' in src, "明日から始まる人は、残り（今日のもの）に数えない"
