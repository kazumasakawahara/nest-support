"""所在地の表示と、機関の種類の表示名（2026-12-31 河原さん。台帳 G-135）。DB を使わない。架空の機関だけ。

- 機関の住所が無いときは、有効なサービスの拠点の住所（Service.siteAddress）を「拠点の住所」として出す
- 拠点の住所が複数あるときは、表記の揺れをそろえて重複を除き、決まった順で全部を並べる
- 住所に市・町・村の字が無いときは、区域の名前を前に付ける
- 拠点の住所も無いときは、区域の名前と「住所の登録なし」
- 種類は日本語の表示名。知らない値は止めずに元の値のまま
- 所在地の表示は一か所（org_candidates.location）で作る
"""
import re
from pathlib import Path

from nest import org_candidates as oc

REPO = Path(__file__).resolve().parents[1]


def test_the_org_address_wins_and_is_shown_as_it_is():
    assert oc.location(["架空市しらさぎ区"], "架空市しらさぎ区一丁目1番1号", ["架空市べつの区9-9"]) == "架空市しらさぎ区一丁目1番1号"


def test_an_address_without_a_municipality_gets_the_area_in_front():
    assert oc.location(["架空市しらさぎ区"], "みどり台1-2-3") == "架空市しらさぎ区みどり台1-2-3"
    assert oc.location(["架空市しらさぎ区"], "しらさぎ区みどり台1-2-3") == "架空市しらさぎ区みどり台1-2-3", "重なる所は二度書かない"
    assert oc.location(["架空市あ区", "架空市い区"], "みどり台1-2-3") == "架空市あ区・架空市い区 みどり台1-2-3"
    assert oc.location([], "みどり台1-2-3") == "みどり台1-2-3", "区域の登録も無ければ、そのまま"


# ---- 2026-12-31（台帳 G-136）：実際の資源の側で表示がおかしかった 10 件の直し ----
def test_a_town_name_in_the_address_is_not_taken_for_the_municipality():
    """「大手町」「浜町」のような町名の字で、市町村名があると判定しない。区域の市町村名が住所に入っているかで決める"""
    assert oc.location(["架空市しらさぎ区"], "大手町1-2-3") == "架空市しらさぎ区大手町1-2-3"
    assert oc.location(["架空市"], None, ["浜町2-1"]) == "拠点の住所 架空市浜町2-1"
    assert oc.location(["架空郡みなと町"], "相生町3-3") == "架空郡みなと町相生町3-3"
    assert oc.location(["架空郡みなと町"], "みなと町相生町3-3") == "みなと町相生町3-3", "区域の町の名前が入っていれば付けない"
    assert oc.location(["架空市しらさぎ区"], "架空市しらさぎ区大手町1-2-3") == "架空市しらさぎ区大手町1-2-3"


def test_a_postal_code_or_prefecture_at_the_head_does_not_double_the_ward():
    """頭の郵便番号と県名を除いてから、区域の名前との重なりを見る"""
    assert oc.location(["架空市しらさぎ区"], "〒800-0000 しらさぎ区みどり台1-2-3") == "〒800-0000 架空市しらさぎ区みどり台1-2-3"
    assert oc.location(["架空市しらさぎ区"], "架空県しらさぎ区みどり台1-2-3") == "架空県架空市しらさぎ区みどり台1-2-3"
    assert oc.location(["架空市しらさぎ区"], None, ["〒800-0000　架空県しらさぎ区みどり台１－２"]) == \
        "拠点の住所 〒800-0000架空県架空市しらさぎ区みどり台1-2"
    assert oc.location(["架空市しらさぎ区"], "800-0000 架空県架空市しらさぎ区みどり台1-2") == "800-0000 架空県架空市しらさぎ区みどり台1-2"
    for shown in (oc.location(["架空市しらさぎ区"], "〒800-0000 しらさぎ区みどり台1-2-3"),
                  oc.location(["架空市しらさぎ区"], "架空県しらさぎ区みどり台1-2-3")):
        assert shown.count("しらさぎ区") == 1


def test_an_address_in_another_ward_is_shown_as_it_is():
    """住所の区と、機関の区域の区が違うときは、区域の名前を前に付けない"""
    assert oc.location(["架空市しらさぎ区"], "あおば区みどり台1-2-3") == "あおば区みどり台1-2-3"
    assert oc.location(["架空市しらさぎ区"], None, ["〒800-0000あおば区みどり台1-2"]) == "拠点の住所 〒800-0000あおば区みどり台1-2"
    assert oc.location(["架空市しらさぎ区", "架空市あおば区"], "あおば区みどり台1-2-3") == "架空市あおば区みどり台1-2-3", "区域のどれかの区なら、その市を付ける"


def test_a_city_name_without_its_last_letter_is_read_as_the_city():
    """「架空しらさぎ区…」のように「市」が抜けた住所は、市の抜けとみて「架空市しらさぎ区…」と出す。二度書かない（台帳 G-137）"""
    assert oc.location(["架空市しらさぎ区"], "架空しらさぎ区みどり台1-2") == "架空市しらさぎ区みどり台1-2"
    assert oc.location(["架空市しらさぎ区"], None, ["〒800-0000架空県架空しらさぎ区みどり台１－２"]) == \
        "拠点の住所 〒800-0000架空県架空市しらさぎ区みどり台1-2"
    assert oc.location(["架空市しらさぎ区", "架空市あおば区"], "架空あおば区1-1") == "架空市あおば区1-1"
    assert oc.location(["架空市しらさぎ区"], "架空あおば区1-1") == "架空あおば区1-1", "区域の区でなければ、そのまま"


def test_ward_doubles_tells_the_doubles_we_made_from_the_ones_in_the_source():
    """実際の資源の側の試験が使う数え方（件数だけ）。(元の住所にもともとある二重, 表示を作るときに出来た二重)"""
    base = {"areas": ["架空市しらさぎ区"], "address": None, "siteAddresses": []}
    assert oc.ward_doubles(dict(base, address="架空市しらさぎ区みどり台1-2")) == (0, 0)
    assert oc.ward_doubles(dict(base, address="架空市しらさぎ区みどり台1-2 しらさぎ区役所内")) == (1, 0), "元からの二重は直さず、作った二重に数えない"
    assert oc.location(["架空市しらさぎ区"], "架空市しらさぎ区みどり台1-2 しらさぎ区役所内") == "架空市しらさぎ区みどり台1-2 しらさぎ区役所内"
    assert oc.ward_doubles(dict(base, siteAddresses=["架空市しらさぎ区1-1", "架空市しらさぎ区2-2"])) == (0, 0), "別の住所に同じ区があるのは数えない"
    assert oc.ward_doubles(dict(base, siteAddresses=["架空市しらさぎ区1-1", "しらさぎ区しらさぎ区2-2"])) == (1, 0)
    assert oc.ward_doubles(dict(base, address="架空しらさぎ区みどり台1-2")) == (0, 0), "市の抜けを補っても二重にしない"
    assert oc.ward_doubles(base) == (0, 0)


def test_ward_doubles_sees_a_double_that_the_display_makes(monkeypatch):
    monkeypatch.setattr(oc, "_with_area", lambda address, areas: "架空市しらさぎ区" + address)
    assert oc.ward_doubles({"areas": ["架空市しらさぎ区"], "address": "しらさぎ区みどり台1-2", "siteAddresses": []}) == (0, 1)


def test_site_addresses_stand_in_when_the_org_has_no_address():
    assert oc.location(["架空市しらさぎ区"], None, ["架空市しらさぎ区みどり台1-2-3"]) == "拠点の住所 架空市しらさぎ区みどり台1-2-3"
    assert oc.location(["架空市しらさぎ区"], "  ", ["みどり台1-2-3"]) == "拠点の住所 架空市しらさぎ区みどり台1-2-3"


def test_site_addresses_are_cleaned_deduplicated_and_sorted():
    sites = ["架空市しらさぎ区みどり台２－３", "架空市しらさぎ区 みどり台2-3", "架空市しらさぎ区みどり台2−3", None, "",
             "架空市あおば区1ー1", "架空市あおば区1-1"]
    assert oc.location(["架空市しらさぎ区"], None, sites) == "拠点の住所 架空市あおば区1-1、架空市しらさぎ区みどり台2-3"
    assert oc.location(["架空市しらさぎ区"], None, list(reversed(sites))) == oc.location(["架空市しらさぎ区"], None, sites), "順は決まっている"
    assert oc.location([], None, ["架空市センター通り1-1"]) == "拠点の住所 架空市センター通り1-1", "数字の間でない長音は変えない"


def test_no_address_at_all_keeps_the_area_and_says_so():
    assert oc.location(["架空市しらさぎ区"], None, []) == "架空市しらさぎ区（住所の登録なし）"
    assert oc.location([], None, None) == "区域の登録なし（住所の登録なし）"
    assert oc.location(["架空市しらさぎ区"]) == "架空市しらさぎ区（住所の登録なし）"


def test_place_reads_the_location_from_a_candidate():
    c = {"areas": ["架空市しらさぎ区"], "address": None, "siteAddresses": ["みどり台1-2-3"]}
    assert oc.place(c) == "拠点の住所 架空市しらさぎ区みどり台1-2-3"
    assert oc.place({"areas": ["架空市しらさぎ区"]}) == "架空市しらさぎ区（住所の登録なし）"


def test_candidates_with_different_site_addresses_can_be_told_apart():
    base = {"name": "つばさ（架空）", "kind": "Government", "areas": ["架空市"], "address": None, "serviceTypes": []}
    a, b = dict(base, orgId="A", siteAddresses=["架空市1-1"]), dict(base, orgId="B", siteAddresses=["架空市2-2"])
    assert [c["selectable"] for c in oc.shown([a, b])] == [True, True]
    assert [c["location"] for c in oc.shown([a, b])] == ["拠点の住所 架空市1-1", "拠点の住所 架空市2-2"]
    assert [c["selectable"] for c in oc.shown([a, dict(b, siteAddresses=["架空市１－１"])])] == [False, False]


# ---- 種類の表示名 ----
def test_kinds_are_shown_in_japanese_and_unknown_values_stay_as_they_are():
    assert oc.kind_name("DisabilityServiceOffice") == "障害福祉サービス事業所"
    assert oc.kind_name("WelfareOffice") == "福祉事務所"
    assert oc.kind_name("SomethingNew") == "SomethingNew", "知らない値は止めずに元の値のまま"
    assert oc.kind_name(None) is None
    assert oc.detail({"kind": "CareServiceOffice", "kaigoOfficeNo": "4070000001"}) == "種類 介護サービス事業所／事業所番号 4070000001（介護）"
    assert oc.detail({"kind": "SomethingNew"}) == "種類 SomethingNew"
    assert all(isinstance(k, str) and re.fullmatch(r"[A-Z][A-Za-z]+", k) and v for k, v in oc.KIND_NAMES.items())
    assert len(set(oc.KIND_NAMES.values())) == len(oc.KIND_NAMES), "表示名は重ならない（重なると見分ける情報が同じになる）"


def test_the_kind_table_and_the_location_are_made_in_one_place():
    hits = [p.relative_to(REPO).as_posix() for d in ("nest", "scripts") for p in sorted((REPO / d).rglob("*.py"))
            if "障害福祉サービス事業所" in p.read_text(encoding="utf-8")]
    assert hits == ["nest/org_candidates.py"]
    literal = re.compile(r"""["'][^"'\n]*(住所の登録なし|拠点の住所)""")  # 文字列として持つのは一か所だけ（説明の文は数えない）
    users = [p.relative_to(REPO).as_posix() for d in ("nest", "scripts") for p in sorted((REPO / d).rglob("*.py"))
             if any(literal.search(line) and not line.lstrip().startswith(("-", "#")) for line in p.read_text(encoding="utf-8").splitlines())]
    assert users == ["nest/org_candidates.py"]
    callers = [p.relative_to(REPO).as_posix() for d in ("nest", "scripts") for p in sorted((REPO / d).rglob("*.py"))
               if re.search(r"org_candidates\.location\(", p.read_text(encoding="utf-8"))]
    assert callers == [], "ほかの所は place（候補の形）を通す。欄を選んで location を呼ばない"


# ---- 照会が拠点の住所を読む ----
class _Tx:
    def __init__(self, rows):
        self.rows, self.seen = rows, []

    def run(self, query, **params):
        self.seen.append(query)
        return self.rows


class _Session:
    def __init__(self, tx):
        self.tx = tx

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_read(self, work):
        return work(self.tx)


class _Driver:
    def __init__(self, rows):
        self.tx = _Tx(rows)

    def session(self, **kw):
        return _Session(self.tx)


def test_for_involvement_reads_the_site_addresses_of_active_services():
    row = {"orgId": "ORG-A", "name": "つばさ（架空）", "kind": "DisabilityServiceOffice", "matchedBy": "name", "areas": ["架空市"],
           "address": None, "services": ["生活介護"], "wamnet": "4010000001", "kaigo": None, "sites": ["架空市みどり台1-1", None]}
    d = _Driver([row, dict(row, orgId="ORG-B", wamnet="4010000002", sites=[])])
    got = oc.for_involvement(d, "つばさ")["candidates"]
    assert got[0]["siteAddresses"] == ["架空市みどり台1-1"] and got[1]["siteAddresses"] == []
    assert [c["location"] for c in oc.shown(got)] == ["拠点の住所 架空市みどり台1-1", "架空市（住所の登録なし）"]
    q = d.tx.seen[0]
    assert "s.siteAddress" in q and "Service {status: 'Active'}" in q, "有効なサービスの拠点だけ"


class _Places:
    def __init__(self, records):
        self.records, self.seen = records, []

    def execute_query(self, query, params):
        self.seen.append(query)
        return self


def test_the_review_screens_use_the_same_location():
    from nest.gate import approve as ap
    r = _Places([{"orgId": "ORG-A", "name": "つばさ（架空）", "kind": "DisabilityServiceOffice", "areas": ["架空市しらさぎ区"], "address": None,
                  "services": ["生活介護"], "wamnet": "4010000001", "kaigo": None, "sites": ["みどり台1-1"]}])
    assert ap._org_places(r, ["ORG-A"]) == {"ORG-A": {
        "name": "つばさ（架空）", "location": "拠点の住所 架空市しらさぎ区みどり台1-1",
        "detail": "種類 障害福祉サービス事業所／サービス 生活介護／事業所番号 4010000001（障害福祉）"}}
    assert "s.siteAddress" in r.seen[0] and "Service {status: 'Active'}" in r.seen[0]
