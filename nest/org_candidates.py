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
- 2026-12-31（河原さん。台帳 G-135）：機関の住所が無いときは、有効なサービスの拠点の住所を所在地に出す。住所に市・町・村の字が
  無ければ区域の名前を前に付ける。種類は日本語の表示名（KIND_NAMES）。所在地の表示は location の一か所で作る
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
WITH o, matchedBy, areas, collect(DISTINCT s.serviceTypeName) AS services, collect(DISTINCT s.siteAddress) AS sites
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, matchedBy, areas, o.address AS address, services, sites,
       o.wamnetOfficeNo AS wamnet, o.kaigoOfficeNo AS kaigo
ORDER BY name, orgId"""


def for_involvement(driver, name, limit=20, database="neo4j"):
    """関わりの機関の候補。返り値 {"query", "candidates": [{orgId, name, kind, matchedBy, areas, address, serviceTypes,
    wamnetOfficeNo, kaigoOfficeNo, siteAddresses, twins}], "truncated"}。
    twins は、名前・所在地の表示・見分ける情報が全部同じ、ほかの機関の数。上限で切る前の全件で数える（切れた先に同じ機関が
    あっても「選べる」と出さない。2026-12-30 河原さん。台帳 G-134）。"""
    key = _key(name)
    with driver.session(database=database) as s:
        def work(tx):
            return [dict(from_row(r), orgId=r["orgId"], name=r["name"], matchedBy=r["matchedBy"])
                    for r in tx.run(INVOLVEMENT_SEARCH, name=key)]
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


SITE_HEAD = "拠点の住所 "
# 機関の種類（資源の側の Organization.kind）の表示名。対応表はここだけに置く（2026-12-31 河原さん。台帳 G-135）。
# 表に無い値は、止めずに元の値のまま出す（kind_name）。
KIND_NAMES = {
    "ChildGuidanceCenter": "児童相談所", "ChildFamilyCenter": "こども家庭センター", "ElderlyDivision": "高齢福祉の担当課",
    "CareInsuranceDivision": "介護保険の担当課", "GuardianshipCenter": "成年後見センター（中核機関）",
    "CommunityGeneralSupportCenter": "地域包括支援センター", "DisabilityDivision": "障害福祉の担当課",
    "DisabilityServiceSupervision": "障害福祉サービス事業者の指定・指導の担当", "BasicConsultationCenter": "基幹相談支援センター",
    "DisabilityConsultationOffice": "相談支援事業所", "DisabilityServiceOffice": "障害福祉サービス事業所",
    "MentalHealthDesk": "精神保健の窓口", "WelfareOffice": "福祉事務所", "HardshipSupportDesk": "生活困窮者自立相談支援機関",
    "School": "学校", "Nursery": "保育所", "CareManagementOffice": "居宅介護支援事業所", "CareServiceOffice": "介護サービス事業所",
    "TaxOffice": "市税事務所", "SocialWelfareCouncil": "社会福祉協議会", "ChildWelfareFacility": "児童福祉施設",
    "PensionOffice": "年金事務所", "NationalPensionDesk": "国民年金の窓口", "NationalHealthInsuranceDesk": "国民健康保険の窓口",
    "LateElderlyMedicalDesk": "後期高齢者医療の窓口", "MedicalSubsidyDesk": "医療費助成の窓口", "ChildcareDesk": "保育・幼稚園の窓口",
    "SingleParentDesk": "ひとり親の窓口", "HealthCenter": "保健センター", "PublicHealthCenter": "保健所",
    "MunicipalTaxDesk": "市区町村の税務の窓口", "ConsumerAffairsCenter": "消費生活センター", "LegalSupportCenter": "法テラス",
    "BoardOfEducation": "教育委員会", "HousingDesk": "住宅の担当", "DomesticViolenceCenter": "配偶者暴力相談支援センター",
    "RehabilitationCounselingCenter": "更生相談所"}


def kind_name(kind):
    """種類の表示名。表に無い値は元の値のまま。"""
    return KIND_NAMES.get(kind, kind)


def from_row(r):
    """資源の側の照会の一行から、所在地と見分ける情報のもとになる欄を取り出す。候補（for_involvement）も、一覧・show・承認の
    出力（nest.gate.approve._org_places）も、ここを通る（同じ表示にするため）。"""
    return {"kind": r.get("kind"), "areas": sorted(x for x in r.get("areas") or [] if x), "address": r.get("address"),
            "serviceTypes": sorted(x for x in r.get("services") or [] if x),
            "wamnetOfficeNo": r.get("wamnet"), "kaigoOfficeNo": r.get("kaigo"),
            "siteAddresses": sorted(x for x in r.get("sites") or [] if isinstance(x, str) and x.strip())}


def _clean(address):
    """住所の表記の揺れをそろえる：全角・半角（NFKC）、空白、数字をつなぐ横線の種類。"""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", address))
    text = re.sub("[‐‑‒–—―−]", "-", text)
    return re.sub(r"(?<=\d)ー(?=\d)", "-", text)


PREFECTURE = r"(?:東京都|北海道|(?:京都|大阪)府|[^\d\s]{2,3}県)"
ADDRESS_HEAD = re.compile(r"^((?:〒?\s*\d{3}[-‐－ー−]?\d{4}\s*)?(?:%s\s*)?)(.*)$" % PREFECTURE, re.S)
LEADING_WARD = re.compile(r"^[^\d\s]{1,4}区")


def _area_parts(name):
    """区域の名前を（市町村の名前, 区の名前, 郡を除いた町村の名前）に分ける。政令市の区は「○○市△△区」の形。"""
    name = re.sub("^" + PREFECTURE, "", _clean(name))
    m = re.match(r"^(.+?市)(.+区)$", name)
    if m:
        return m.group(1), m.group(2), None
    if name.endswith("区"):
        return None, name, None
    return name, None, name.split("郡", 1)[1] if "郡" in name else None


def _with_area(address, areas):
    """住所に区域の市町村名が入っていないときは、区域の名前を前に付ける（2026-12-31 河原さん。台帳 G-135・G-136）。
    - 判定は、市・町・村の字の有無ではなく、区域の市町村名が住所に入っているかで行う（「大手町」などの町名に引かれない）
    - 頭の郵便番号と県名は、除いてから比べる（表示には残す）
    - 住所が区域の区の名前で始まるときは、市の名前だけを足す（区の名前を二度書かない）
    - 住所が「市の名前から市の字を除いた形＋区域の区」で始まるときは、市の字の抜けとみて、市の名前に直す（二度書かない）
    - 住所の区と、区域の区が違うときは、何も付けず、住所をそのまま出す
    - 限界：住所が区域と違う市で始まる機関には、区域の名前が誤って前に付く（今の資源の側には該当が無い。台帳 G-137）
    - 区域が二つ以上で、どの区とも重ならないときは、区域の名前を「・」でつないで前に置く"""
    names = [_clean(x) for x in sorted(x for x in areas or [] if x)]
    if not names:
        return address
    head, core = ADDRESS_HEAD.match(address).groups()
    parts = [_area_parts(x) for x in names]
    if any((city and city in core) or (bare and bare in core) for city, ward, bare in parts):
        return address
    for city, ward, bare in parts:
        if ward and core.startswith(ward):
            return head + (city or "") + core
    stems = sorted({city[:-1] for city, ward, bare in parts if city and ward and len(city) > 1}, key=len, reverse=True)
    for city, ward, bare in parts:  # 「北九州若松区…」のように「市」が抜けた住所は、市の抜けとみて市の名前に直す（台帳 G-137）
        if city and ward and len(city) > 1 and core.startswith(city[:-1] + ward):
            return head + city + core[len(city) - 1:]
    rest = next((core[len(x):] for x in stems if core.startswith(x)), core)
    if any(ward for city, ward, bare in parts) and (LEADING_WARD.match(core) or LEADING_WARD.match(rest)):
        return address
    if len(names) > 1:
        return "%s %s" % ("・".join(names), address)
    return head + names[0] + core


def _doubled(address):
    return bool(re.search(r"(.{2}区).*\1", address))


def _addresses(c):
    """所在地のもとになる住所（表記の揺れをそろえた後）と、その表示の組。location と同じ順で選ぶ。"""
    address = c.get("address")
    if isinstance(address, str) and address.strip():
        return [(address.strip(), _with_area(address.strip(), c.get("areas")))]
    sources = sorted({_clean(x) for x in c.get("siteAddresses") or [] if isinstance(x, str) and x.strip()})
    return [(x, _with_area(x, c.get("areas"))) for x in sources]


def ward_doubles(c):
    """(元の住所にもともと区の名前の二重があるものの数, 元には無いのに表示で二重になったものの数)。一つの住所ごとに見る。
    公開情報の住所にもともとある二重（「○○区役所内」など）は直さず、そのまま出す。実際の資源の側の試験が、件数だけを見るのに使う
    （2026-12-31 河原さん。台帳 G-137）。"""
    pairs = _addresses(c)
    return (sum(1 for source, shown in pairs if _doubled(source)),
            sum(1 for source, shown in pairs if not _doubled(source) and _doubled(shown)))


def location(areas, address=None, site_addresses=None):
    """所在地を、人が読む一行にする。候補・可否の画面・一覧・show・承認の出力は、全部ここで作る（別々に作らない）。
    1. 機関の住所（資源の側の Organization.address）があれば、その住所
    2. 無ければ、有効なサービスの拠点の住所（Service.siteAddress）。「拠点の住所」と頭に書き、表記の揺れをそろえて重複を除き、
       決まった順（文字の順）で全部を「、」でつなぐ（2026-12-31 河原さん。台帳 G-135）
    3. どちらも無ければ、区域の名前（「・」でつなぐ）に「住所の登録なし」を添える
    1・2 の住所に区域の市町村名が入っていないときは、区域の名前を前に付ける（_with_area）。"""
    pairs = _addresses({"areas": areas, "address": address, "siteAddresses": site_addresses})
    if isinstance(address, str) and address.strip():
        return pairs[0][1]
    if pairs:
        return SITE_HEAD + "、".join(sorted({shown for source, shown in pairs}))
    return "%s（%s）" % ("・".join(sorted(x for x in areas or [] if x)) or NO_AREA, NO_ADDRESS)


def place(c):
    """候補（for_involvement・from_row の形）の所在地の表示。"""
    return location(c.get("areas"), c.get("address"), c.get("siteAddresses"))


def _norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or ""))


def detail(c):
    """機関を見分ける情報を一行にする（2026-12-30 河原さん。台帳 G-134）：種類・サービスの種類・事業所番号。
    実際の資源の側では住所の登録がほとんど無く、名前と所在地だけでは同じ表示の機関が並ぶため。"""
    parts = []
    if c.get("kind"):
        parts.append("種類 %s" % kind_name(c["kind"]))
    services = sorted(x for x in c.get("serviceTypes") or [] if x)
    if services:
        parts.append("サービス %s" % "・".join(services))
    numbers = [("%s（%s）" % (c[k], label)) for k, label in (("wamnetOfficeNo", "障害福祉"), ("kaigoOfficeNo", "介護")) if c.get(k)]
    if numbers:
        parts.append("事業所番号 %s" % "・".join(numbers))
    return "／".join(parts) or NO_DETAIL


def same_key(c):
    """見分けられないかを決める鍵：名前・所在地の表示・見分ける情報。全部同じときだけ「同じ」。"""
    return (_norm(c["name"]), _norm(place(c)), _norm(detail(c)))


def shown(candidates):
    """職員に見せる候補の一覧（番号つき。返ってきた順のまま）。一致の強さやおすすめは付けない。
    名前・所在地・見分ける情報が全部同じ機関がほかにあるとき（一覧の中か、上限で切れた先。twins）は、見分けられないので
    selectable を偽にし、note に理由を書く。"""
    out, seen = [], {}
    for n, c in enumerate(candidates, start=1):
        seen[same_key(c)] = seen.get(same_key(c), 0) + 1
    for n, c in enumerate(candidates, start=1):
        item = {"number": n, "orgId": c["orgId"], "name": c["name"], "kind": c["kind"],
                "location": place(c), "detail": detail(c),
                "serviceTypes": list(c.get("serviceTypes") or []),
                "selectable": seen[same_key(c)] == 1 and not c.get("twins")}
        if not item["selectable"]:
            item["note"] = TWIN_NOTE
        out.append(item)
    return out
