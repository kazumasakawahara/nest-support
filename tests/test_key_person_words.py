"""新しい人をキーパーソンにする案と、人の承認の範囲の、決まりの文（2027-01-02 河原さん。台帳 G-180）。正典・スキル・道具の説明。DB を使わない。"""
import asyncio
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[1]
SEMANTICS = (REPO / "docs" / "SEMANTICS.md").read_text(encoding="utf-8")
SKILL = (REPO / "claude-skills" / "narrative-extractor" / "SKILL.md").read_text(encoding="utf-8")


def _section(head):
    i = SEMANTICS.index(head)
    return SEMANTICS[i:SEMANTICS.index("\n### ", i + 1)]


def test_the_canon_says_when_a_key_person_can_be_written():
    s = _section("### SEM-REC-06")
    (line,) = [l for l in s.splitlines() if l.startswith("- **キーパーソン（`KeyPerson`）を案に書ける場合")]
    for words in ("台帳 G-180", "原文の事実", "キーパーソン：〈呼び方〉（順位 n）", "希望", "推測", "他の機関の書面", "順位",
                  "引用に書かれて", "職員に尋ねる", "Claude が番号を決めない", "期間の重なる", "ゲートが止める", "未確定で入"):
        assert words in line, words
    assert "`KeyPerson` は職員が決める" not in s and "`KeyPerson`・`Helper`・`OtherSupporter` は判断" not in s
    assert "`Helper`・`OtherSupporter` は判断や役割の評価を含むので案に書けず、入口の点検が止める" in s


def test_the_canon_says_a_new_person_may_have_two_relations():
    s = _section("### SEM-REC-06")
    (line,) = [l for l in s.splitlines() if l.startswith("- **続柄は二つまで")]
    for words in ("`relation`", "一覧", "親族などの続柄を一つ", "`KeyPerson` を一つ", "補足メモの呼び方", "続柄の語", "合わなければ止める"):
        assert words in line, words


def test_the_canon_says_the_approval_of_a_person_is_for_the_open_client():
    s = _section("### SEM-REC-06")
    (line,) = [l for l in s.splitlines() if l.startswith("- **人の承認・差し戻しは、開いている本人への続柄だけ")]
    for words in ("ほかの本人への未確定の続柄", "未確定のまま", "件数だけ", "人の状態は変えず", "根拠の記録", "指定が無いとき", "二人以上", "止め"):
        assert words in line, words
    (line,) = [l for l in s.splitlines() if l.startswith("- **有効な人の未確定の続柄")]
    for words in ("その人を対象に", "承認の記録（監査）は続柄の分だけ", "人の承認の記録は足さない", "続柄（人は承認済み）"):
        assert words in line, words


def test_the_handover_rule_no_longer_says_a_key_person_cannot_be_written():
    s = _section("### SEM-HND-01")
    assert "キーパーソンを案に書けないこと（SEM-REC-06）も、それまで変わらない" not in s
    assert "新しい人をキーパーソンにする案は受け付ける（SEM-REC-06。台帳 G-180）" in s
    assert "交代の案（`Handover`）は、まだ受け付けない" in s


def test_the_skill_says_how_to_write_a_key_person():
    (rule,) = [l for l in SKILL.splitlines() if l.startswith("13. **続柄**")]
    for words in ("SEM-REC-06", "`KeyPerson`", "`Helper`", "`OtherSupporter`", "キーパーソン：〈呼び方〉（順位 n）", '"rank"',
                  "順位が書かれていなければ、職員に尋ね", "自分で番号を決めない", "希望", "推測", "他の機関の書面", "一覧", "既にいる人", "まだ出せない"):
        assert words in rule, words
    assert "`KeyPerson`・`Helper`・`OtherSupporter` は書かない" not in rule


def _tools():
    from mcp import Client
    from nest import mcp_gate

    async def go():
        async with Client(mcp_gate.server) as client:
            return {t.name: t.description for t in (await client.list_tools()).tools}
    return asyncio.run(go())


def test_the_tools_say_what_a_relation_only_approval_returns():
    words = _tools()
    for name in ("review_item", "reject_reason"):
        for word in ("decided", "relations", "人の状態は変えていない", "remaining", "件数だけ"):
            assert word in words[name], (name, word)
    for word in ("KeyPerson", "rank", "キーパーソン：〈呼び方〉（順位 n）", "期間の重なる"):
        assert word in words["submit_proposal"], word
