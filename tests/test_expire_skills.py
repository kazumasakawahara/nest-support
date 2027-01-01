"""失効した禁忌・推奨ケアを、読み取りのスキルが分けて出す（2027-01-01 河原さん。台帳 G-167。計画の 4・5）。DB を使わない。

- 読み方：validTo が空＝有効。validTo の日までは有効（当日を含む）。翌日から失効。「今日」は日本の日付（今のスキルの書き方
  date({timezone: 'Asia/Tokyo'}) にそろえる）。失効しても status は有効（Active）のまま
- 禁忌・推奨ケアを読む照会は、どれも validTo を読み、失効を「今日が validTo より後」で決める（当日は有効）
- 緊急時は、有効な禁忌の後に、失効したものを短く（事実の文と終わりの日だけ）出す。黙って落とさない
- 有効なものが 0 件で失効だけあるとき、「確認済み（0 件）」とだけ言わない
DB を使う境目の試験（スキルの照会をそのまま流す）は tests/test_expire_live.py。
"""
import re
from pathlib import Path

import pytest

from tests.test_read_skills_canon import _problems, _queries

REPO = Path(__file__).resolve().parents[1]
READERS = ["emergency-protocol", "neo4j-support-db", "visit-prep", "data-quality-agent", "ecomap-generator", "onboarding-wizard",
           "insight-agent"]
EXPIRED = re.compile(r"(\w+)\.validTo IS NOT NULL AND \1\.validTo < today")
FACT = re.compile(r"\(\s*(\w+)\s*:\s*(NgAction|CarePreference)\b[^)]*\)")
# 列挙値の外れを数えるだけの照会（失効に関わらない）
ENUM_CHECK = "AS field"


def _skill(name):
    return (REPO / "claude-skills" / name / "SKILL.md").read_text(encoding="utf-8")


def _fact_queries(skill):
    """禁忌・推奨ケアを本人から引く照会（場所, 照会, 変数の一覧）"""
    out = []
    for where, side, query in _queries(skill):
        names = sorted({m.group(1) for m in FACT.finditer(query)})
        if side == "personal" and names and ("MUST_AVOID" in query or "REQUIRES" in query):
            out.append((where, query, names))
    return out


@pytest.mark.parametrize("skill", READERS)
def test_every_query_that_reads_ng_actions_or_care_preferences_reads_the_last_day(skill):
    found = _fact_queries(skill)
    assert found, "%s に、禁忌・推奨ケアを引く照会がある" % skill
    for where, query, names in found:
        flat = " ".join(query.split())
        assert "date({timezone: 'Asia/Tokyo'}) AS today" in flat, (skill, flat[:80])
        assert not re.search(r"\bdate\(\s*\)", flat), "引数の無い date() は使わない（DB の時刻は日本時間とは限らない）"
        judged = {m.group(1) for m in EXPIRED.finditer(flat)}
        assert set(names) <= judged, "%s：%s の失効を「今日が validTo より後」で決めていない（%s）" % (skill, sorted(set(names) - judged), flat[:80])
        assert "validTo <= today" not in flat and "validTo >= today" not in flat and "validTo > today" not in flat, \
            "当日は有効。失効は「validTo < today」の一つの書き方にそろえる"
        assert _problems("personal", query) == [], (skill, _problems("personal", query))


@pytest.mark.parametrize("skill", READERS)
def test_an_expired_fact_is_not_filtered_out_by_its_status(skill):
    """失効しても status は有効（Active）のまま。失効を Inactive と取り違えて落とさない"""
    for where, query, names in _fact_queries(skill):
        flat = " ".join(query.split())
        assert "validTo IS NULL" not in flat or "expired" in flat.lower(), "失効したものを、条件で黙って落とさない（%s）" % skill


def test_the_emergency_skill_shows_the_valid_first_and_the_expired_short():
    text = _skill("emergency-protocol")
    (query,) = [q for _, q, _ in _fact_queries("emergency-protocol")]
    flat = " ".join(query.split())
    assert "validTo: n.validTo" in flat and "expired: " in flat and "validTo: p.validTo" in flat
    order = flat[flat.index("ORDER BY"):flat.index("ORDER BY") + 40]
    assert order.startswith("ORDER BY ngExpired,"), "有効な禁忌を先に、今までの順で。その後に失効したもの（%s）" % order
    for word in ("失効した禁忌", "事実の文と終わりの日だけ", "黙って落とさない", "当日までは有効", "有効 0 件・失効",
                 "確認済み（0 件）」とだけ言わない", "（失効：2027-01-10 まで）"):
        assert word in text, word
    shape = text[text.index("## 出力の形"):]
    assert shape.index("【生命に関わる】") < shape.index("失効した禁忌") < shape.index("✅ 2. 推奨ケア"), "禁忌の段の中で、有効の後に失効"
    assert "失効した推奨ケア" in shape


@pytest.mark.parametrize("skill, words", [
    ("neo4j-support-db", ("失効", "validTo", "まで有効", "当日までは有効")),
    ("visit-prep", ("失効", "訪問の日", "まで有効")),
    ("data-quality-agent", ("未確定の失効の案", "ChangeProposal", "終わりの日が近い", "失効した禁忌", "後の確認")),
    ("ecomap-generator", ("失効したものは図に出さない", "件数だけ")),
    ("onboarding-wizard", ("失効", "今の様子を聞く", "登録済み")),
    ("insight-agent", ("alreadyCarePreference", "失効した推奨ケア", "登録済みと数えない")),
    ("narrative-extractor", ("changes", "Expire", "targetId", "validTo", "evidenceRecordId", "復唱", "終わりの日を自分で決めない",
                             "補足メモ", "CHP-", "取り消し", "前は事実だった",
                             # 2027-01-01 河原さん（台帳 G-168）：終わりの日の取り違え
                             "引用に日付が二つ以上あるときは、どれが終わりの日かを職員に確かめる",
                             "受診した日・聞いた日を、終わりの日と取り違えない"))])
def test_each_skill_says_how_it_treats_the_expired(skill, words):
    text = _skill(skill)
    for word in words:
        assert word in text, (skill, word)


def test_the_data_quality_skill_reads_pending_change_proposals_with_canon_names():
    found = [q for _, side, q in _queries("data-quality-agent") if "ChangeProposal" in q]
    assert found, "未確定の失効の案を数える照会がある"
    for query in found:
        assert _problems("personal", query) == [], _problems("personal", query)


def test_the_insight_skill_counts_only_valid_care_preferences_as_registered():
    (query,) = [q for _, q, _ in _fact_queries("insight-agent")]
    flat = " ".join(query.split())
    assert "alreadyCarePreference" in flat and "p.status = 'Active'" in flat
    assert re.search(r"NOT \(p\.validTo IS NOT NULL AND p\.validTo < today\)", flat), flat


def test_the_semantics_and_the_operations_tell_the_same_reading():
    sem = (REPO / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
    ops = (REPO / "docs" / "OPERATIONS.md").read_text(encoding="utf-8")
    assert "### SEM-EXP-01" in sem and "失効" in ops and "CHP-" in ops and "終わりの日" in ops


def test_the_operations_say_to_apply_the_schema_after_the_canon_goes_up():
    """練習用の DB に ChangeProposal の一意の制約が入っていなかった（2027-01-01 河原さん。台帳 G-168）"""
    ops = (REPO / "docs" / "OPERATIONS.md").read_text(encoding="utf-8")
    steps = (REPO / "docs" / "proposals" / "2027-01-01-expire-mac-steps.md").read_text(encoding="utf-8")
    for text in (ops, steps):
        assert "正典の版を上げた後" in text and "scripts/apply_schema.py --write" in text
    assert "claude.ai に入れ直します" not in steps.split("## 2.")[1].split("## 3.")[0], "スキルの入れ直しは、合流の後に 8 本まとめて"
