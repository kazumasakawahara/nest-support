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
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, matchedBy, areas, o.address AS address, services
ORDER BY name, orgId"""


def for_involvement(driver, name, limit=20, database="neo4j"):
    """関わりの機関の候補。返り値 {"query", "candidates": [{orgId, name, kind, matchedBy, areas, address, serviceTypes}], "truncated"}。"""
    key = _key(name)
    with driver.session(database=database) as s:
        def work(tx):
            out = []
            for r in tx.run(INVOLVEMENT_SEARCH, name=key):
                out.append({"orgId": r["orgId"], "name": r["name"], "kind": r["kind"], "matchedBy": r["matchedBy"],
                            "areas": sorted(x for x in r["areas"] if x), "address": r["address"], "serviceTypes": sorted(x for x in r["services"] if x)})
                if len(out) > limit:
                    break
            return out
        rows = s.execute_read(work)
    return {"query": name, "candidates": rows[:limit], "truncated": len(rows) > limit}


NO_AREA = "区域の登録なし"
NO_ADDRESS = "住所の登録なし"
TWIN_NOTE = "名前も所在地も同じ機関がほかにあり、見分けられない。選べない（管理者が資源の側を確かめる）"


def location(areas, address=None):
    """候補の所在地を、人が読む一行にする（2026-12-30 河原さん。台帳 G-133）。住所（資源の側の Organization.address）が
    あれば住所。無ければ、区域の名前（「・」でつなぐ）に「住所の登録なし」を添える。"""
    if isinstance(address, str) and address.strip():
        return address.strip()
    return "%s（%s）" % ("・".join(sorted(x for x in areas or [] if x)) or NO_AREA, NO_ADDRESS)


def _norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def shown(candidates):
    """職員に見せる候補の一覧（番号つき。返ってきた順のまま）。一致の強さやおすすめは付けない。
    名前も所在地の表示も同じ候補が二つ以上あるときは、見分けられないので selectable を偽にし、note に理由を書く。"""
    out = [{"number": n, "orgId": c["orgId"], "name": c["name"], "kind": c["kind"],
            "location": location(c.get("areas"), c.get("address")), "serviceTypes": list(c.get("serviceTypes") or [])}
           for n, c in enumerate(candidates, start=1)]
    seen = {}
    for c in out:
        seen.setdefault((_norm(c["name"]), _norm(c["location"])), []).append(c)
    for group in seen.values():
        for c in group:
            c["selectable"] = len(group) == 1
            if len(group) > 1:
                c["note"] = TWIN_NOTE
    return out
