"""既にいる人に続柄を足す形・後から足す形の、決まりの文とスキルの案内（2027-01-02 河原さん。台帳 G-182）。DB を使わない。"""
from pathlib import Path

from nest import mcp_guard
from tests.test_handover_one import _personal, _skill

REPO = Path(__file__).resolve().parents[1]


def _section(path, head):
    text = (REPO / path).read_text(encoding="utf-8")
    i = text.index(head)
    j = text.find("\n#" + "#" * (len(head) - len(head.lstrip("#")) - 1) + " ", i + 1)
    k = text.find("\n" + "#" * (len(head) - len(head.lstrip("#"))) + " ", i + 1)
    ends = [x for x in (j, k) if x > 0]
    return text[i:min(ends)] if ends else text[i:]


def test_the_canon_says_how_a_relation_is_added_to_a_person_already_there():
    s = _section("docs/SEMANTICS.md", "### SEM-REC-06")
    for word in ("既にいる人に続柄を足す", "人を選ぶ窓", "名前・かな・今の続柄は、窓にだけ出す", "先にその人を承認する", "名前の記録なし",
                 "キーパーソン：既にいる人（順位 n）", "補足メモの一行だけの記録", "一回に一件", "台帳 G-182", "終了"):
        assert word in s, word
    assert "既にいる人に、後から続柄を足す道は今は無い" not in s


def test_the_canon_says_what_can_be_added_later_on_a_held_record():
    s = _section("docs/SEMANTICS.md", "### SEM-ADD-01")
    for word in ("続柄と関わりも、既にある記録を根拠に足せる", "後見（任意後見を含む）・任意代理", "機関の名前", "面接記録は足せない", "台帳 G-182"):
        assert word in s, word
    assert "続柄・関わり・面接記録は足せない" not in s


def test_the_extractor_skill_tells_how_to_add_a_relation_to_a_person_already_there():
    s = _section("claude-skills/narrative-extractor/SKILL.md", "## 既にいる人に続柄を足す")
    for word in ("relations", "choose_person", "personChoice", "pendingPeople", "名前・続柄を尋ねない", "キーパーソン：既にいる人（順位 n）",
                 "evidenceRecordId", "一回に一件", "先にその人を承認", "照会 5", "review_item", "窓が出ます"):
        assert word in s, word
    whole = _skill("narrative-extractor")
    assert "`choose_person`" in whole[whole.index("窓を出す道具"):][:400], "窓を出す道具の一覧にも足す"


def test_the_extractor_skill_tells_how_to_add_a_missed_relation_or_involvement():
    s = _section("claude-skills/narrative-extractor/SKILL.md", "## 既にある記録を根拠に、事実だけを足す")
    for word in ("続柄と関わり", "後見（任意後見を含む）・任意代理", "orgName", "面接記録"):
        assert word in s, word


def test_the_read_skill_tells_where_a_pending_relation_of_an_active_person_is_found():
    s = _section("claude-skills/neo4j-support-db/SKILL.md", "### 13. 未確定（承認待ち）の一覧")
    for word in ("人と続柄は、この一覧に出ない", "照会 5", "`status` が `Pending`", "有効な人に後から足した"):
        assert word in s, word
    assert s.split("\n")[4] == "```cypher", "見出しと照会の間に、逆引用符のある文を置かない"


def test_the_quality_skill_counts_pending_relations_of_active_people():
    text = _skill("data-quality-agent")
    assert "| 12 | 有効な人の、未確定の続柄" in text
    head = text.index("### 12. 有効な人の、未確定の続柄")
    assert text[head:].split("\n")[2] == "```cypher", "見出しのすぐ後に照会を置く"
    (q,) = [q for q in _personal("data-quality-agent") if "pendingRelations" in q]
    for part in ("(p:Person {status: 'Active'})-[rt:RELATED_TO {status: 'Pending'}]->(c:Client)", "c.displayCode AS code",
                 "count(rt) AS pendingRelations"):
        assert part in q, part
    assert mcp_guard.check_personal_text(q), "照会口を通る文"


def test_the_operations_and_the_tool_texts_name_the_new_tool():
    from nest import mcp_gate
    assert "続柄・関わり・面接記録は、この形では足せない" not in mcp_gate.submit_proposal.__doc__
    for word in ("続柄と関わりも", "面接記録は、この形では足せない", "後見（任意後見を含む）・任意代理"):
        assert word in mcp_gate.submit_proposal.__doc__, word
    assert "照会 5" in mcp_gate.PERSON_DONE


def test_the_skill_reads_whether_the_quote_says_the_present_relation_of_that_person():
    """文の意味の読み分けは、語の一覧で止めず、スキルの決まりと承認の窓で守る（2027-01-02 河原さん 10:53。台帳 G-183）"""
    s = (REPO / "claude-skills/narrative-extractor/SKILL.md").read_text(encoding="utf-8")
    for word in ("その人自身の今の続柄をはっきり言っている", "元夫", "亡くなった母", "母代わりの人", "姉と名乗る人", "案にせず、職員に尋ねる"):
        assert word in s, word
    from nest.gate import intake
    assert not hasattr(intake, "BEFORE_WORD") and not hasattr(intake, "not_now_words"), "語の一覧を足して止めない"
