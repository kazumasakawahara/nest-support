"""N-27a〜h：読み取りのスキル 8 本の照会を、正典 docs/SCHEMA.md の JSON（§11）と突き合わせる。DB を使わない。

照会の置き場所：SKILL.md の ```cypher（個人の側。道具 read_personal_cypher）と ```cypher-resource（資源の側。read_resource_cypher）、
スキルの中の *.cypher と scripts/*.py の三重引用符の文字列（MATCH を含むもの）。
- 書き込みの句（CREATE・MERGE・SET・DELETE・REMOVE・FOREACH・LOAD CSV・CALL）が無い。書くのはゲートだけ
- ラベル・リレーション・プロパティが正典にある（個人の側）。資源の側は nest が読む 3 つのラベルだけ
- 包みが止めるもの（実名・かな・電話・住所・生年月日の項目、text・quote、properties()・keys()・{.*}、注釈）を書かない
- 前の構成（ポート 7687・7688・7474・7475、mcp__neo4j、execute_query、neo4j-shared、埋め込み、lib/）を書かない
"""
import re
import subprocess
from pathlib import Path

import pytest

from nest import canon, mcp_guard

REPO = Path(__file__).resolve().parents[1]
C = canon.load(REPO / "docs" / "SCHEMA.md")
P = C["personal"]
SKILLS = ["neo4j-support-db", "visit-prep", "emergency-protocol", "data-quality-agent", "resilience-checker",
          "onboarding-wizard", "ecomap-generator", "insight-agent", "provider-search", "support-circle-check"]
LABELS = set(P["nodes"])
RELS = set(P["relationships"])
PROPS = set(P["commonRequired"]) | {k for n in P["nodes"].values() for k in n["required"] + n["optional"]} | \
    {k for r in P["relationships"].values() for k in r["required"] + r["optional"]}
# 資源の側のうち nest が読むもの（tsunagu-net の正典 §5。2026-11-06 に照らした。読むだけ）
RESOURCE_LABELS = {"Organization", "OrgName", "Area", "Service", "ImportRun"}
RESOURCE_RELS = {"HAS_NAME", "PART_OF", "SERVES", "PROVIDES", "LOCATED_IN", "IMPORTED_BY"}
RESOURCE_PROPS = {"orgId", "name", "kind", "status", "corporateName", "address", "phone", "wamnetOfficeNo", "kaigoOfficeNo",
                  "sourceUrl", "checkedOn", "inactiveOn", "locatedAreaCode", "alsoKinds", "authorityLevel",
                  "orgNameId", "validFrom", "validTo", "determinedBy",
                  "serviceId", "sourceSystem", "officeNo", "serviceTypeCode", "serviceTypeName", "capacity",
                  "designationDate", "siteName", "siteAddress", "designatedBy",
                  "areaCode", "level", "basis", "partOfArea",
                  "retrievedAt"}
WRITE = re.compile(r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|FOREACH|CALL)\b|LOAD\s+CSV", re.I)
STRING = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
OLD_PORT = re.compile(r"(?<!\d)(7687|7688|7474|7475)(?!\d)")
OLD = ("mcp__neo4j", "execute_query", "neo4j-shared", "embedding", "semantic_search", "lib/",
       "ServiceProvider", "Supporter", "KeyPerson)", ":KeyPerson", "Hospital", "Guardian)", ":Guardian", "AuditLog {")


def _tracked(skill):
    out = subprocess.run(["git", "ls-files", "claude-skills/" + skill], cwd=REPO, capture_output=True, text=True, check=True)
    return out.stdout.split()


def _queries(skill):
    """[(場所, 側, 照会)]。"""
    out = []
    skill_md = (REPO / "claude-skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    for m in re.finditer(r"```(cypher(?:-resource)?)\n(.*?)```", skill_md, re.S | re.I):
        out.append(("SKILL.md", "resource" if m.group(1).lower().endswith("resource") else "personal", m.group(2)))
    for path in _tracked(skill):
        if path.endswith(".cypher"):
            out.append((path, "personal", (REPO / path).read_text(encoding="utf-8")))
        elif path.endswith(".py"):
            for m in re.finditer(r'"""(.*?)"""', (REPO / path).read_text(encoding="utf-8"), re.S):
                if re.search(r"\bMATCH\b", m.group(1)):
                    out.append((path, "personal", m.group(1)))
    return out


def _problems(side, query):
    bare = STRING.sub("''", query)
    found = []
    if WRITE.search(bare):
        found.append("書き込みの句 %s" % WRITE.search(bare).group(0))
    labels = set(re.findall(r"[:|]\s*`?([A-Z][a-z][A-Za-z]*)`?", bare))
    rels = set(re.findall(r"[:|]\s*`?([A-Z][A-Z_]+)\b`?", bare))
    if side == "resource":
        found += ["資源の側に無いラベル %s" % x for x in sorted(labels - RESOURCE_LABELS)]
        found += ["資源の側に無いリレーション %s" % x for x in sorted(rels - RESOURCE_RELS)]
        rprops = set(re.findall(r"\b[a-z_]\w*\.`?([A-Za-z_]\w*)`?(?!\s*\()", bare))
        for body in re.findall(r"[(\[]\s*\w*\s*:[\w|`]+\s*\{([^}]*)\}", bare):
            rprops |= set(re.findall(r"(\w+)\s*:", body))
        found += ["資源の側に無いプロパティ %s" % x for x in sorted(rprops - RESOURCE_PROPS)]
        return found
    found += ["正典に無いラベル %s" % x for x in sorted(labels - LABELS)]
    found += ["正典に無いリレーション %s" % x for x in sorted(rels - RELS)]
    props = set(re.findall(r"\b[a-z_]\w*\.`?([A-Za-z_]\w*)`?(?!\s*\()", bare))
    for body in re.findall(r"\(\s*\w*\s*:[\w|`]+\s*\{([^}]*)\}", bare) + re.findall(r"\[\s*\w*\s*:[\w|`]+\s*\{([^}]*)\}", bare):
        props |= set(re.findall(r"(\w+)\s*:", body))
    found += ["正典に無いプロパティ %s" % x for x in sorted(props - PROPS)]
    for name in mcp_guard.SENSITIVE + mcp_guard.RECORD_TEXT:
        if re.search(r"\b%s\b" % name, bare):
            found.append("包みが止める項目 %s" % name)
    for pat in (r"properties\s*\(", r"keys\s*\(", r"\{\s*\.\*\s*\}", r"//", r"/\*"):
        if re.search(pat, bare):
            found.append("包みが止める書き方 %s" % pat)
    try:  # 包みの実行の前の点検（DB を使わない部分）をそのまま当てる
        mcp_guard.check_personal_text(query)
    except mcp_guard.NotReadOnly as e:
        found.append("包みが拒否する：%s" % e)
    return found


@pytest.mark.parametrize("skill", SKILLS)
def test_queries_match_the_canon_and_only_read(skill):
    queries = _queries(skill)
    assert queries, "照会が一つも無い"
    bad = [(where, side, p) for where, side, q in queries for p in _problems(side, q)]
    assert not bad, bad


REASON_QUERIES, REASON_READS = 4, 5  # 理由を読む照会は 4 本。読む所は合わせて 5（emergency-protocol の一つの照会が二か所で読む。
# support-circle-check は neo4j-support-db の照会 2 と同じ文を写している。2027-01-02。台帳 G-186）


def reason_queries():
    """[(スキル, 場所, 照会, 読む所の数)]。個人の側の照会のうち、.reason を読むもの。DB を使う試験も同じ一覧を使う"""
    out = []
    for skill in SKILLS:
        for where, side, query in _queries(skill):
            n = len(re.findall(r"\.reason\b", STRING.sub("''", query))) if side == "personal" else 0
            if n:
                out.append((skill, where, query, n))
    return out


def test_no_skill_query_is_stopped_by_the_reason_guard_and_column_names_stay():
    """照会口の直し（2026-12-31。台帳 G-150）：今あるスキルの照会は一つも止まらない（見えない文字の点検も含む）。
    reason を読む所だけが書き換わり、列の名前に出る書き方は、返す前に元に戻る"""
    reading = {(skill, where, query): n for skill, where, query, n in reason_queries()}
    for skill in SKILLS:
        for where, side, query in _queries(skill):
            if side != "personal":
                continue
            sent = mcp_guard.check_personal_text(query)  # 止まれば、ここで落ちる
            n = reading.get((skill, where, query), 0)
            assert mcp_guard.written_name(sent) == query, (skill, where)
            assert sent.count("THEN") - query.count("THEN") == n, (skill, where)
            assert (sent == query) == (n == 0), (skill, where)
            if n:
                assert ":NgAction" in query and "AuditLog" not in query, (skill, where)
    assert len(reading) == REASON_QUERIES and sum(reading.values()) == REASON_READS


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_uses_the_new_read_tools_and_no_old_setup(skill):
    text = (REPO / "claude-skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "read_personal_cypher" in text and "displayCode" in text
    for path in _tracked(skill):
        if path.endswith((".md", ".py", ".cypher", ".html")):
            body = (REPO / path).read_text(encoding="utf-8", errors="replace")
            hits = [w for w in OLD if w in body] + OLD_PORT.findall(body)
            assert not hits, (path, hits)
            if path.endswith(".py"):
                assert not re.search(r"^\s*(import|from)\s+neo4j\b", body, re.M), path


def test_renewal_queries_keep_certificates_without_a_date():
    """更新期限で絞る照会は、期限が未記入の手帳・受給者証を落とさず、NotRecorded と分けて返す（2026-12-22 河原さん）。"""
    found = [(skill, q) for skill in SKILLS for _, side, q in _queries(skill)
             if side == "personal" and re.search(r"nextRenewalDate\s*<=", q)]
    assert {skill for skill, _ in found} == {"neo4j-support-db", "data-quality-agent", "visit-prep"}
    for skill, q in found:
        flat = " ".join(q.split())
        assert "(ct.nextRenewalDate IS NULL OR ct.nextRenewalDate <= today + duration({days: $days}))" in flat, skill
        assert "date({timezone: 'Asia/Tokyo'}) AS today" in flat, skill
        assert "WHEN ct.nextRenewalDate IS NULL THEN 'NotRecorded'" in flat, skill
        assert "nextRenewalDate IS NOT NULL" not in flat, skill


def test_read_skill_queries_do_not_take_today_from_the_db_clock():
    """読み取りのスキルの照会は、「今日」「今」を DB の時刻（UTC）から取らない。引数の無い date()・datetime()・localdatetime() は
    日本時間の 0 時から 9 時の間、1 日前を返す（2026-12-23 河原さん。台帳 G-107）。"""
    found = [(skill, where, m.group(0)) for skill in SKILLS for where, _, q in _queries(skill)
             for m in re.finditer(r"\b(?:date|datetime|localdatetime)\(\s*\)", STRING.sub("''", q), re.I)]
    assert not found, found


def test_provider_search_reads_the_site_address_and_the_import_date():
    """サービスを出す事業所は所在地を拠点の側（Service.siteAddress）に持ち、機関の欄（address・phone・checkedOn）は空。
    事業所を返す照会は、拠点ごとの所在地と、取り込み元から取得した日を返す（2026-12-23 河原さん）。"""
    resource = [" ".join(q.split()) for _, side, q in _queries("provider-search") if side == "resource"]
    for needle in ("foundBy", "corporateName"):
        [q] = [q for q in resource if needle in q]
        for word in ("siteName: siteName", "siteAddress: siteAddress", "AS sites", "[:IMPORTED_BY]->(run:ImportRun)",
                     "max(run.retrievedAt)", "o.address", "o.phone", "o.checkedOn"):
            assert word in q, (needle, word)
    text = (REPO / "claude-skills" / "provider-search" / "SKILL.md").read_text(encoding="utf-8")
    assert "電話はこの DB に無い" in text and "取り込み元から取得した日" in text


def test_resilience_report_says_who_performs_when_it_is_not_a_parent():
    """報告の決まり：今の担い手に親がいない役割と、親が担っている役割の件数を書き分ける（2026-12-23 河原さん）。"""
    text = (REPO / "claude-skills" / "resilience-checker" / "SKILL.md").read_text(encoding="utf-8")
    for phrase in ("親以外が担っている。親が倒れても続けられる見込み", "親が担っている役割の登録なし（聞き取りがまだの可能性）",
                   "「親は何も担っていない」と書かない",
                   # 親かどうか分からない人（続柄の登録なし・親の続柄が終了）だけのときは「親以外」と書かない
                   "担い手が親かどうか確かめられていない（要確認）", "`note` が空の人", "続柄は未確定", "親かどうか未確認の役割"):
        assert phrase in text, phrase
    [step] = [line for line in text.split("\n") if "担い手が親かどうか確かめられていない（要確認）" in line and "`NoRelation`" in line]
    assert "`ParentRelationEnded`" in step and "見込みは書かない" in step
    resource = [" ".join(q.split()) for _, side, q in _queries("resilience-checker")]
    assert len(resource) == 4  # 照会は変えていない（個人の側 3・資源の側 1）


def test_emergency_protocol_writes_ngactions_in_the_words_of_the_db():
    """禁忌は DB の文のまま書く。見出しが「絶対にしないこと」なので、言い換えると否定が二重になる（2026-12-23 河原さん）。"""
    text = (REPO / "claude-skills" / "emergency-protocol" / "SKILL.md").read_text(encoding="utf-8")
    rules = text[text.index("## 安全の決まり"):text.index("## 照会")]
    [rule] = [line for line in rules.split("\n") if "禁忌は DB の文（`action`）のまま書く" in line]
    for phrase in ("絶対にしないこと", "「〜しない」と言い換えない", "否定が二重になり"):
        assert phrase in rule, phrase


def test_insight_overview_starts_from_every_client():
    """全員の見渡しは本人を起点にし、期間は件数を数えるときだけに使う。期間内に記録の無い本人を落とさない（2026-12-22 河原さん）。"""
    [q] = [q for _, side, q in _queries("insight-agent") if side == "personal" and "lastLog" in q]
    flat = " ".join(q.split())
    assert flat.startswith("MATCH (c:Client) WHERE c.status IN ['Active', 'Pending'] OPTIONAL MATCH (s:SupportLog)-[:ABOUT]->(c)")
    wheres = re.findall(r"\bWHERE\b(.*?)(?=\b(?:OPTIONAL|MATCH|WITH|RETURN|ORDER)\b)", flat)
    assert not [w for w in wheres if "$days" in w or "s.date" in w]
    assert "'NeverRecorded'" in flat and "'NoRecentLog'" in flat


def test_resilience_role_query_starts_from_the_roles():
    """役割の照会は役割を起点にし、担い手（PERFORMS）と代わりは OPTIONAL で足す。担い手の無い役割・終わった役割を落とさず、
    判定は照会の中で返す。確認の記録は役割の件数にかかわらず流す（2026-12-22 河原さん）。"""
    queries = [" ".join(q.split()) for _, side, q in _queries("resilience-checker") if side == "personal"]
    assert not [q for q in queries if "pf.until IS NULL" in q]
    for q in queries:
        for m in re.finditer(r"PERFORMS", q):
            assert q[:m.start()].rsplit("MATCH", 1)[0].rstrip().endswith("OPTIONAL"), q
    [roles] = [q for q in queries if "CAN_BE_PERFORMED_BY" in q]
    assert roles.startswith("MATCH (r:CareRole)-[:ROLE_FOR]->(c:Client {displayCode: $code}) WHERE r.status IN ['Active', 'Pending']")
    for word in ("'Covered'", "'NeedsCheck'", "'NotCovered'", "'NotRecorded'", "'NoCurrentPerformer'", "'SameAsPerformer'",
                 "'PerformerRelationEnded'", "'ParentRelationEnded'", "'NotStarted'"):
        assert word in roles, word
    [parents] = [q for q in queries if "kind: 'Parent'" in q]
    assert "'InactiveFutureEnd'" in parents
    text = (REPO / "claude-skills" / "resilience-checker" / "SKILL.md").read_text(encoding="utf-8")
    assert "役割が 0 件のとき）" not in text and "登録済みの役割" in text and "今の担い手の登録なし" in text


def test_current_people_and_involvements_are_not_filtered_by_a_missing_end_date():
    """今の続柄・今の関わりを出す照会は、終了日の記入が無いことで絞らない（終了予定を落とす）。終わり方が未確認の関わりも落とさない。
    代わりの候補は所在（LOCATED_IN）でも探し、全体の件数を返す（2026-12-22 河原さん）。"""
    skills = ("emergency-protocol", "visit-prep", "neo4j-support-db", "data-quality-agent", "provider-search", "ecomap-generator",
              "onboarding-wizard")
    for skill in skills:
        for _, side, q in _queries(skill):
            flat = " ".join(q.split())
            wheres = re.findall(r"\bWHERE\b(.*?)(?=\b(?:OPTIONAL|MATCH|WITH|RETURN|ORDER)\b|$)", flat)  # 絞り込みの句だけを見る
            for w in wheres:
                assert not re.search(r"\b(rt|pf)\.until IS NULL(?! OR)", w), (skill, w)
                assert not re.search(r"\bi\.endDate IS NULL(?! OR)", w), (skill, w)
                assert "howEnded = 'Ongoing'" not in w, (skill, w)
            if side == "personal" and re.search(r"\b(until|endDate) (>|<=) ", flat):
                assert "date({timezone: 'Asia/Tokyo'})" in flat, (skill, flat[:80])
    resource = [" ".join(q.split()) for _, side, q in _queries("provider-search") if side == "resource"]
    [candidates] = [q for q in resource if "$serviceType" in q]
    assert "LOCATED_IN" in candidates and "SERVES" in candidates and "foundBy" in candidates and "$orgIds" in candidates
    assert "s.serviceTypeName = $serviceType" not in candidates
    assert not [q for q in resource if re.search(r"LIMIT \$limit", q)]  # 切るときは全体の件数（total）を返す
    assert len([q for q in resource if "size(found) AS total" in q]) == 2
    [mine] = [" ".join(q.split()) for _, side, q in _queries("provider-search") if side == "personal"]
    assert mine.startswith("MATCH (c:Client {displayCode: $code})") and "OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)" in mine


def test_the_checker_catches_old_queries():
    assert _problems("personal", "MATCH (c:Client {name: $name})-[:PROHIBITED]->(n:NgAction) RETURN n.action")
    assert _problems("personal", "MATCH (c:Client) SET c.status = 'Active'")
    assert _problems("personal", "MATCH (r:Record) RETURN r.quote")
    assert _problems("personal", "MATCH (c:Client)-[:HAS_KEY_PERSON]->(k:KeyPerson) RETURN k")
    assert not _problems("personal", "MATCH (c:Client {displayCode: $code})-[:MUST_AVOID]->(n:NgAction) "
                                     "WHERE n.status IN ['Active', 'Pending'] RETURN n.action, n.riskLevel")
    assert not _problems("resource", "MATCH (o:Organization {orgId: $id}) RETURN o.name")
    assert _problems("personal", "MATCH (p:CarePreference)-[:ADDRESSES]->(cd:Condition) RETURN cd.name")  # 台帳 G-64
    assert OLD_PORT.findall("bolt://localhost:7687") and not OLD_PORT.findall("127.0.0.1:37687")


# ---- 止まる点 E-1：起動した架空の DB で、どの照会も包み（mcp_guard.run_read）を通って動く。NEST_LIVE_DB=1 のときだけ ----
LIVE_PARAMS = {"code": "C-ZZZZZZ", "days": 90, "limit": 5, "id": "NGA-01HZZZZZZZZZZZZZZZZZZZZZZZ", "orgIds": [],
               "situation": "", "minTimes": 2, "name": "架空", "areaCode": "00000", "serviceType": ""}


@pytest.mark.skipif(__import__("os").environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")
@pytest.mark.parametrize("skill", SKILLS)
def test_every_query_runs_through_the_read_wrapper(skill):
    from nest import connections
    for side in ("personal", "resource"):
        queries = [(w, q) for w, s, q in _queries(skill) if s == side]
        if not queries:
            continue
        with connections.driver(side) as d:
            for where, q in queries:
                params = {k: v for k, v in LIVE_PARAMS.items() if "$" + k in q}
                try:
                    mcp_guard.run_read(d, q, params, personal=(side == "personal"))
                except Exception as e:  # どの照会で止まったかを出す
                    raise AssertionError("%s %s: %s\n%s" % (skill, where, e, q[:200])) from e
