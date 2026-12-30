"""機関の候補（N-24。ADR-001 D3）。原文の名前から、資源の側の機関の候補を出す。読むだけ。選ぶのは人。

- 名前は Unicode の NFKC にそろえ、空白（全角の空白を含む）を除いてから、機関の名前と別名（OrgName）に含まれるかで引く
- 点数づけ・並べ替えの重みづけをしない。名前の順に並べ、上限を超えたら切ったことを示す（truncated）
- 返すのは候補だけ。chosen はいつも None（候補から職員が選び、intake.check の provider_org_id で渡す）
- 一致が無ければ空。似た名前を推測で足さない
- for_involvement：関わりの機関の候補（2026-11-11 河原さん）。名前の引き方は by_name と同じで、候補ごとに所在地の市区
  （Area.name）とサービスの種類（Service.serviceTypeName の一覧）を添える。案のサービスの種類と照らして候補を減らさない。
  by_name の返す形は変えない
- 2026-12-30（河原さん。台帳 G-133）：for_involvement の候補に住所（Organization.address）を添える。名前も区域も同じ機関が
  多いので、所在地の表示（location）は住所にする。名前も所在地の表示も同じ候補は、見分けられないので選べない（shown）
- 2026-12-30（河原さん。台帳 G-134）：実際の資源の側では住所の登録がほとんど無かった。候補に「見分ける情報」（detail：種類・
  サービスの種類・事業所番号）を足す。見分けられないのは、名前・所在地・見分ける情報が全部同じときだけ。上限で切る前の全件で決める
"""
import re
import unicodedata

CANDIDATE_KEYS = {"orgId", "name", "kind", "matchedBy"}
MIN_LENGTH = 2
SEARCH = """MATCH (o:Organization {status: 'Active'})
WITH o, replace(replace(normalize(o.name, NFKC), ' ', ''), '　', '') AS own
OPTIONAL MATCH (o)-[:HAS_NAME]->(x:OrgName)
WITH o, own, collect(replace(replace(normalize(x.name, NFKC), ' ', ''), '　', '')) AS aliases
WHERE own CONTAINS $name OR any(a IN aliases WHERE a CONTAINS $name)
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind,
       CASE WHEN own CONTAINS $name THEN 'name' ELSE 'alias' END AS matchedBy
ORDER BY name, orgId"""


def _key(name):
    if not isinstance(name, str):
        raise ValueError("名前は文字列")
    key = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))
    if len(key) < MIN_LENGTH:
        raise ValueError("名前が短すぎる（%d 字以上）" % MIN_LENGTH)
    return key


def by_name(driver, name, limit=20, database="neo4j"):
    key = _key(name)
    rows = []
    with driver.session(database=database) as s:
        def work(tx):
            out = []
            for record in tx.run(SEARCH, name=key):
                out.append({k: record[k] for k in CANDIDATE_KEYS})
                if len(out) > limit:
                    break
            return out
        rows = s.execute_read(work)
    return {"query": name, "candidates": rows[:limit], "truncated": len(rows) > limit, "chosen": None}


INVOLVEMENT_SEARCH = SEARCH.split("RETURN")[0] + """WITH o, CASE WHEN own CONTAINS $name THEN 'name' ELSE 'alias' END AS matchedBy
OPTIONAL MATCH (o)-[:LOCATED_IN]->(a:Area)
WITH o, matchedBy, collect(DISTINCT a.name) AS areas
OPTIONAL MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'})
WITH o, matchedBy, areas, collect(DISTINCT s.serviceTypeName) AS services
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, matchedBy, areas, o.address AS address, services,
       o.wamnetOfficeNo AS wamnet, o.kaigoOfficeNo AS kaigo
ORDER BY name, orgId"""


def for_involvement(driver, name, limit=20, database="neo4j"):
    """関わりの機関の候補。返り値 {"query", "candidates": [{orgId, name, kind, matchedBy, areas, address, serviceTypes,
    wamnetOfficeNo, kaigoOfficeNo, twins}], "truncated"}。
    twins は、名前・所在地の表示・見分ける情報が全部同じ、ほかの機関の数。上限で切る前の全件で数える（切れた先に同じ機関が
    あっても「選べる」と出さない。2026-12-30 河原さん。台帳 G-134）。"""
    key = _key(name)
    with driver.session(database=database) as s:
        def work(tx):
            return [{"orgId": r["orgId"], "name": r["name"], "kind": r["kind"], "matchedBy": r["matchedBy"],
                     "areas": sorted(x for x in r["areas"] if x), "address": r.get("address"),
                     "serviceTypes": sorted(x for x in r["services"] if x),
                     "wamnetOfficeNo": r.get("wamnet"), "kaigoOfficeNo": r.get("kaigo")} for r in tx.run(INVOLVEMENT_SEARCH, name=key)]
        rows = s.execute_read(work)
    counts = {}
    for c in rows:
        counts[same_key(c)] = counts.get(same_key(c), 0) + 1
    for c in rows:
        c["twins"] = counts[same_key(c)] - 1
    return {"query": name, "candidates": rows[:limit], "truncated": len(rows) > limit}


NO_AREA = "区域の登録なし"
NO_ADDRESS = "住所の登録なし"
NO_DETAIL = "見分ける情報の登録なし"
TWIN_NOTE = "名前も所在地も見分ける情報も同じ機関がほかにあり、見分けられない。選べない（管理者が資源の側を確かめる）"


def location(areas, address=None):
    """候補の所在地を、人が読む一行にする（2026-12-30 河原さん。台帳 G-133）。住所（資源の側の Organization.address）が
    あれば住所。無ければ、区域の名前（「・」でつなぐ）に「住所の登録なし」を添える。"""
    if isinstance(address, str) and address.strip():
        return address.strip()
    return "%s（%s）" % ("・".join(sorted(x for x in areas or [] if x)) or NO_AREA, NO_ADDRESS)


def _norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def detail(c):
    """機関を見分ける情報を一行にする（2026-12-30 河原さん。台帳 G-134）：種類・サービスの種類・事業所番号。
    実際の資源の側では住所の登録がほとんど無く、名前と所在地だけでは同じ表示の機関が並ぶため。"""
    parts = []
    if c.get("kind"):
        parts.append("種類 %s" % c["kind"])
    services = sorted(x for x in c.get("serviceTypes") or [] if x)
    if services:
        parts.append("サービス %s" % "・".join(services))
    numbers = [("%s（%s）" % (c[k], label)) for k, label in (("wamnetOfficeNo", "障害福祉"), ("kaigoOfficeNo", "介護")) if c.get(k)]
    if numbers:
        parts.append("事業所番号 %s" % "・".join(numbers))
    return "／".join(parts) or NO_DETAIL


def same_key(c):
    """見分けられないかを決める鍵：名前・所在地の表示・見分ける情報。全部同じときだけ「同じ」。"""
    return (_norm(c["name"]), _norm(location(c.get("areas"), c.get("address"))), _norm(detail(c)))


def shown(candidates):
    """職員に見せる候補の一覧（番号つき。返ってきた順のまま）。一致の強さやおすすめは付けない。
    名前・所在地・見分ける情報が全部同じ機関がほかにあるとき（一覧の中か、上限で切れた先。twins）は、見分けられないので
    selectable を偽にし、note に理由を書く。"""
    out, seen = [], {}
    for n, c in enumerate(candidates, start=1):
        seen[same_key(c)] = seen.get(same_key(c), 0) + 1
    for n, c in enumerate(candidates, start=1):
        item = {"number": n, "orgId": c["orgId"], "name": c["name"], "kind": c["kind"],
                "location": location(c.get("areas"), c.get("address")), "detail": detail(c),
                "serviceTypes": list(c.get("serviceTypes") or []),
                "selectable": seen[same_key(c)] == 1 and not c.get("twins")}
        if not item["selectable"]:
            item["note"] = TWIN_NOTE
        out.append(item)
    return out
