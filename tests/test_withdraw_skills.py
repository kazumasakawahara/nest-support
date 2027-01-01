"""取り消したものを、読み取りのスキルが数だけで出す（2027-01-01 河原さん。台帳 G-162・G-169・G-170。SEMANTICS SEM-WDR-01）。DB を使わない。

- 取り消したもの（status が Inactive）の中身は出さない。「取り消した禁忌が n 件」と数だけ。数は Inactivate の記録（AuditLog）で数える
- 数の照会は、禁忌の reason を読む照会と分ける（照会口は、AuditLog と 変数.reason が同じ文にあると止める）
- 0 件の言い方：取り消しがあった領域は、取り消しより後の確認（reviewedAt が最後の Inactivate の時刻より後）が無ければ「未確認」。
  同じ時刻・前の確認は数えない。取り消した禁忌が 0 件でも、確認の記録が取り消されて残っていなければ「未確認」
- 取り消した・差し戻した記録は、根拠の一覧にも、食い違いの数にも入れない。「根拠の無い事実」も、有効か未確定の記録だけを根拠と数える
- data-quality-agent：同じ書面の記録が残っている本人、最近取り消した禁忌の危険度ごとの件数（中身は出さない）
- narrative-extractor：取り消しの案の形、理由を尋ねない・受け取らない、同じ書面の残りを職員に伝えて続けるかを尋ねる
DB を使う境目の試験（スキルの照会をそのまま流す）は tests/test_withdraw_live.py。
"""
import re
from pathlib import Path

import pytest

from tests.test_read_skills_canon import _problems, _queries

REPO = Path(__file__).resolve().parents[1]
READERS = ["emergency-protocol", "neo4j-support-db", "visit-prep", "data-quality-agent", "ecomap-generator", "onboarding-wizard",
           "insight-agent", "resilience-checker"]
ZERO = ["emergency-protocol", "neo4j-support-db", "visit-prep", "ecomap-generator", "onboarding-wizard", "resilience-checker"]
LIVE = "status IN ['Active', 'Pending']"
EVIDENCE = re.compile(r"EVIDENCED_BY\]->\(\s*(\w*)\s*:\s*Record\b")
CONTRA = re.compile(r"\(\s*(\w*)\s*:\s*Record\b[^)]*\)-\[\s*\w*\s*:CONTRADICTS\b")
CONTENT = re.compile(r"\b\w+\.(action|instruction|reason|category|name|claim|note|description)\b")


def _skill(name):
    return (REPO / "claude-skills" / name / "SKILL.md").read_text(encoding="utf-8")


def _content(q):
    """取り消したものの中身を読む書き方（操作の記録の種類 a.action = 'Inactivate' は中身でない）"""
    return CONTENT.search(re.sub(r"\b\w+\.action = 'Inactivate'", "", q))


def _flat(query):
    return " ".join(query.split())


def _personal(skill):
    return [(where, _flat(q)) for where, side, q in _queries(skill) if side == "personal"]


def _count_queries(skill):
    return [(where, q) for where, q in _personal(skill) if ":AuditLog)" in q and ".action = 'Inactivate'" in q]


@pytest.mark.parametrize("skill", READERS)
def test_a_withdrawn_or_rejected_record_is_not_evidence_and_not_a_contradiction(skill):
    for where, q in _personal(skill):
        for m in EVIDENCE.finditer(q):
            assert m.group(1), "%s：根拠の記録に名前が無いと、状態を見られない（%s）" % (skill, q[:80])
            assert "%s.%s" % (m.group(1), LIVE) in q, "%s：根拠の記録 %s の状態を見ていない（%s）" % (skill, m.group(1), q[:80])
        for m in CONTRA.finditer(q):
            assert m.group(1) and "%s.%s" % (m.group(1), LIVE) in q, "%s：食い違いの記録の状態を見ていない（%s）" % (skill, q[:80])


@pytest.mark.parametrize("skill", ZERO)
def test_the_withdrawn_are_counted_by_the_inactivate_log_without_their_content(skill):
    found = _count_queries(skill)
    assert found, "%s に、取り消した件数を数える照会がある" % skill
    for where, q in found:
        assert "-[:AUDIT_FOR]->" in q or "<-[:AUDIT_FOR]-" in q
        assert "status = 'Inactive'" in q, "取り消したもの（Inactive）だけを数える"
        assert "AS withdrawn" in q and "AS lastWithdrawnAt" in q and "count(DISTINCT" in q
        assert not re.search(r"\b\w+\.reason\b", q), "数の照会は、reason を読む照会と分ける（照会口が止める）"
        assert not _content(q), "取り消したものの中身を返さない（%s）" % _content(q).group(0)
        assert "quote" not in q and "text" not in q
        assert _problems("personal", q) == [], (skill, _problems("personal", q))


@pytest.mark.parametrize("skill", ZERO + ["data-quality-agent"])
def test_a_review_counts_only_when_it_is_later_than_the_last_withdrawal(skill):
    reviews = [(where, q) for where, q in _personal(skill) if ":Review" in q and "reviewedAt" in q]
    assert reviews, "%s に、確認の記録を読む照会がある" % skill
    for where, q in reviews:
        assert "Inactivate" in q, "%s：確認を読む照会は、取り消しの時刻も読む（前の確認で「確認済み（0 件）」と言わないため）" % skill
        assert re.search(r"\w+ > \w*[wW]ithdrawnAt\b", q), "取り消しより後の確認だけを数える"
        assert not re.search(r">= \w*[wW]ithdrawnAt\b", q), "同じ時刻の確認は数えない"
        assert re.search(r"\b\w+\.status (= 'Active'|IN \['Active', 'Pending'\])", q), "取り消した確認の記録（Inactive）を数えない"
        assert "AS confirmed" in q or "Confirmed" in q, "「確認済み」かどうかは、照会の結果で決める（時刻を目で比べない）"


@pytest.mark.parametrize("skill", ZERO)
def test_the_skill_says_unconfirmed_for_a_domain_with_withdrawals(skill):
    text = _skill(skill)
    for word in ("取り消した", "SEM-WDR-01", "取り消しより後の確認", "未確認（取り消した"):
        assert word in text, (skill, word)
    assert "取り消したものの中身" in text and ("出さない" in text), "中身を出さないと書く"
    assert "取り消しは、まだ作っていない" not in text


def test_the_emergency_skill_shows_the_count_only_where_nothing_active_is_left():
    text = _skill("emergency-protocol")
    for word in ("取り消した禁忌が n 件", "有効なものが 0 件の領域でだけ", "確認の記録が取り消され", "同じ時刻", "confirmed"):
        assert word in text, word
    (query,) = [q for where, q in _personal("emergency-protocol") if "MUST_AVOID" in q and "n.reason" in q]
    assert "AuditLog" not in query, "禁忌の reason を読む照会に、AuditLog を書かない"
    assert "n.status IN ['Active', 'Pending']" in query, "取り消した禁忌（Inactive）は、一覧に出ない"
    shape = text[text.index("## 出力の形"):]
    assert "未確認（取り消した禁忌が n 件）" in shape
    assert shape.index("失効した禁忌") < shape.index("未確認（取り消した禁忌が n 件）") < shape.index("✅ 2. 推奨ケア")


def test_the_data_quality_skill_finds_what_a_withdrawal_left_behind():
    text = _skill("data-quality-agent")
    qs = _personal("data-quality-agent")
    (unevidenced,) = [q for _, q in qs if "EVIDENCED_BY" in q and "NOT EXISTS" in q]
    assert "NOT EXISTS { (n)-[:EVIDENCED_BY]->(er:Record) WHERE er.%s }" % LIVE in unevidenced, "有効か未確定の記録だけを根拠と数える"
    (siblings,) = [q for _, q in qs if "documentHash" in q]
    assert "status: 'Inactive'" in siblings and "Inactivate" in siblings and "o.%s" % LIVE in siblings
    assert "count(DISTINCT o)" in siblings and "displayCode" in siblings and "o.documentHash = r.documentHash" in siblings
    assert "RETURN" in siblings and "documentHash" not in siblings[siblings.index("RETURN"):], "書面の指紋は返さない"
    assert not _content(siblings) and _problems("personal", siblings) == []
    (recent,) = [q for _, q in qs if "$days" in q and "Inactivate" in q]
    assert "riskLevel" in recent and "count(DISTINCT n)" in recent and "duration({days: $days})" in recent
    assert not _content(recent) and "AS code" in recent and _problems("personal", recent) == []
    (no_proposal,) = [q for _, q in qs if "ChangeProposal {kind: 'Expire', status: 'Active'}" in q]
    assert "validTo IS NOT NULL" in no_proposal and "NOT EXISTS" in no_proposal and _problems("personal", no_proposal) == []
    for word in ("同じ書面から入った", "最近取り消した禁忌", "危険度ごと", "中身は出さない", "有効な失効の案が無い", "別人の書面",
                 "取り消しを間違えた", "review_proposals.py show"):
        assert word in text, word


def test_the_general_skill_reads_only_live_records_as_evidence():
    text = _skill("neo4j-support-db")
    (quotes,) = [q for _, q in _personal("neo4j-support-db") if "n.ngActionId = $id OR n.carePreferenceId = $id" in q]
    assert "r.%s" % LIVE in quotes
    for word in ("取り消しの案", "read_quote", "状態だけ", "Withdraw"):
        assert word in text, word


def test_the_proposal_skill_submits_a_withdrawal_alone_and_never_takes_the_reason():
    text = _skill("narrative-extractor")
    for word in ('"kind": "Withdraw"', '"targetId"', "withdraw_reason", "一回に一件", "理由を尋ねない", "受け取らない",
                 "同じ書面から入った", "続けるかを職員に尋ねる", "siblings", "そもそも事実でなかった", "失効の案と取り違えない",
                 "original は空", "未確定は差し戻す", "出し直す", "withdrawToken"):
        assert word in text, word
    assert '"reason"' not in text[text.index("取り消しの案"):text.index("取り消しの案") + 2500], "案の例に、理由の欄を書かない"
