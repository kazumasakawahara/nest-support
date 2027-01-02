"""交代の決まりの文・スキルの案内・運用の文書（2027-01-02 河原さん 10:47。台帳 G-183）。DB を使わない。"""
from pathlib import Path

from nest.gate import intake
from tests.test_existing_person_words import _section

REPO = Path(__file__).resolve().parents[1]
SKILL = (REPO / "claude-skills/narrative-extractor/SKILL.md").read_text(encoding="utf-8")
FORMS = ("キーパーソンの交代：〈前の人〉から〈次の人〉へ（順位 n、YYYY年M月D日から）", "キーパーソンの終わり：〈前の人〉（順位 n、YYYY年M月D日まで）")


def test_the_forms_in_the_texts_are_the_forms_the_desk_reads():
    assert (intake.HANDOVER_FORM, intake.END_FORM) == FORMS


def test_the_canon_says_how_a_handover_is_given_and_approved():
    s = _section("docs/SEMANTICS.md", "### SEM-HND-01")
    assert "まだ受け付けない" not in s and "次の段で作り" not in s
    for words in FORMS + ("台帳 G-183", "補足メモの決まった一行だけ", "終わりの日は、受付がその前の日と計算する", "年・月・日がそろっていなければ止める",
                          "続柄の語ちょうど一つか「既にいる人」", "順位で決まる一本", "0 本・2 本以上なら止める", "人を選ぶ窓で職員が選ぶ",
                          "前の人と次の人が同じ人なら止める", "順位 2", "一組", "人の窓・端末からは、承認も差し戻しもできない",
                          "同じトランザクション", "違えば何も書かない", "先にその記録を承認する", "差し戻しでは、どちらも入らない",
                          "人は未確定のまま残す", "今日の緊急時には", "名前が出るのは、窓だけ"):
        assert words in s, words


def test_the_canon_says_how_a_handover_is_withdrawn_and_given_again():
    """2027-01-02 河原さん 11:35（台帳 G-184）。取り消しを作ったので、「まだ取り消せない」の文は無い"""
    s = _section("docs/SEMANTICS.md", "### SEM-HND-01")
    assert "まだ取り消せない" not in s and "次に作る" not in s
    for words in ("台帳 G-184", "前の人の終わりの日を空に戻し", "次の人のキーパーソンの続柄を外す", "次の人（人そのもの）と、姉などのほかの続柄は残す",
                  "新しいものから順に取り消す", "前の人は戻らない。キーパーソンがいなくなる", "同じ日付では、逆向きの交代で戻せない",
                  "`evidenceRecordId`", "先にその記録を承認するか、差し戻す", "人（`Person`）の `Approve`", "続柄の分は足さない", "続柄の根拠の引用"):
        assert words in s, words
    w = _section("docs/SEMANTICS.md", "### SEM-WDR-01")
    assert "承認済みの失効の案・交代の案" in w
    schema = (REPO / "docs/SCHEMA.md").read_text(encoding="utf-8")
    assert "`ChangeProposal`（承認済みの失効の案・交代の案）" in schema and "有効になった人（`Person`）の `Approve` 一件" in schema


def test_the_schema_no_longer_says_the_gate_stops_a_handover():
    text = (REPO / "docs/SCHEMA.md").read_text(encoding="utf-8")
    (row,) = [l for l in text.splitlines() if l.startswith("- `changeKind`（変更の案の種類")]
    assert "当てる処理ができるまで、ゲートは交代の案を止める" not in row and "台帳 G-183" in row


def test_the_skill_says_how_to_write_a_handover():
    s = _section("claude-skills/narrative-extractor/SKILL.md", "## 交代の案")
    for words in FORMS + ('"kind": "Handover"', '"successor"', "SEM-HND-01", "人の ID・日付・順位は書かない", "自分で補足メモを足さない・書き直さない",
                          "年・月・日がそろっていなければ、職員に尋ね", "原文の一行がそれだけ", "`newPeople`", "`KeyPerson` は書かない",
                          "choose_person", "一本に決まらない", "一回に一つ", "`review_item`", "今日の緊急時には", "人の窓", "otherRanks",
                          "終わりの案を出すかを職員に尋ねる", "言い当てない", "復唱"):
        assert words in s, words
    assert "まだ取り消せない" not in s and "まだ無い" not in s   # 取り消しを作った（台帳 G-184）
    for words in ("取り消しの案", "新しいものから順に", "previousRestored", "前の人は戻らない。キーパーソンがいなくなる", "同じ日付では",
                  '"evidenceRecordId"', "二重登録", "先にその記録を承認するか、差し戻す", "quote と facts は書かない"):
        assert words in s, words


def test_the_rule_on_relations_points_to_the_two_ways_and_is_not_stale():
    (rule,) = [l for l in SKILL.splitlines() if l.startswith("13. **続柄**")]
    assert "まだ出せない" not in rule
    assert "既にいる人（PER-…）をキーパーソンにするときは `relations`" in rule and "交代・終わりは、交代の案" in rule
    assert '交代の案は {"kind": "Handover", "quote", "successor"?} を一件だけ' in _section("claude-skills/narrative-extractor/SKILL.md", "## 案の形")


def test_the_operations_say_how_the_staff_does_a_handover():
    s = _section("docs/OPERATIONS.md", "### (h) キーパーソンの交代")
    for words in FORMS + ("補足メモ", "review_item", "前の人", "次の人", "今日の緊急時には", "差し戻", "人を選ぶ窓", "端末"):
        assert words in s, words
    assert "まだ取り消せません" not in s and "次に作ります" not in s   # 取り消しを作った（台帳 G-184）
    for words in ("取り消しの案", "前の人が戻り", "新しいものから順に", "同じ日付では", "出し直", "キーパーソンがいなくなる"):
        assert words in s, words
