"""候補の所在地と、見分けられない候補を、実際の資源の側で確かめる（2026-12-30・31 河原さん。台帳 G-133〜G-135）。
NEST_LIVE_DB=1 のときだけ。資源の側は読むだけ。
機関の名前・住所・番号は出力しない。確かめは件数（整数）を比べる形で書く（一覧を assert に置くと、落ちたときに中身が出る）。
"""
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

SAMPLE = "MATCH (o:Organization {status: 'Active'}) WHERE size(o.name) >= 4 RETURN o.name AS name ORDER BY o.orgId LIMIT 20"
ALL = """MATCH (o:Organization {status: 'Active'})
OPTIONAL MATCH (o)-[:LOCATED_IN]->(a:Area)
WITH o, collect(DISTINCT a.name) AS areas
OPTIONAL MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'})
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, areas, o.address AS address,
       collect(DISTINCT s.serviceTypeName) AS services, collect(DISTINCT s.siteAddress) AS sites,
       o.wamnetOfficeNo AS wamnet, o.kaigoOfficeNo AS kaigo"""
GROUPS_TO_CHECK = 40


@pytest.fixture(scope="module")
def resource():
    from nest import connections
    with connections.driver("resource") as d:
        yield d


def _rows(resource, query):
    records, _, _ = resource.execute_query(query, database_="neo4j")
    return [r.data() for r in records]


@pytest.fixture(scope="module")
def everything(resource):
    from nest import org_candidates as oc
    return [dict(oc.from_row(r), orgId=r["orgId"], name=r["name"]) for r in _rows(resource, ALL)]


def _keys(c):
    """(名前, 名前＋所在地, 名前＋所在地＋見分ける情報)。数えるのは、候補の側と同じ関数（oc.place・oc.detail）"""
    from nest import org_candidates as oc
    name, place = oc._norm(c["name"]), oc._norm(oc.place(c))
    return name, (name, place), (name, place, oc._norm(oc.detail(c)))


def _count(everything, index):
    counts = {}
    for c in everything:
        counts[_keys(c)[index]] = counts.get(_keys(c)[index], 0) + 1
    return counts


def _twins(counts):
    return sum(1 for n in counts.values() if n > 1), sum(n for n in counts.values() if n > 1)


def test_every_candidate_carries_the_place_fields_and_a_readable_location(resource):
    from nest import org_candidates as oc
    checked = bad = 0
    for row in _rows(resource, SAMPLE):
        found = oc.for_involvement(resource, row["name"])
        shown = oc.shown(found["candidates"])
        bad += sum(1 for c in found["candidates"] if "address" not in c or "siteAddresses" not in c)
        bad += sum(1 for c in shown if not c["location"] or not c["detail"])
        checked += len(shown)
    assert bad == 0, "住所の欄・拠点の住所の欄・所在地の表示・見分ける情報のどれかが無い候補が %d 件" % bad
    assert checked > 0, "候補を一件も確かめられなかった"


def test_selectable_follows_name_location_and_detail_on_orgs_that_share_a_name(resource, everything, capsys):
    """今の決まり（台帳 G-134 の G）：選べないのは、名前・所在地・見分ける情報が全部同じ機関がほかにあるときだけ。
    名前が同じ機関の組を実際の資源の側から取り、候補の「選べる・選べない」が、全件で数えた結果と合うことを確かめる。
    名前と所在地が同じでも、見分ける情報が違えば選べることも、ここで数える。"""
    from nest import org_candidates as oc
    by_name, by_place, by_all = _count(everything, 0), _count(everything, 1), _count(everything, 2)
    shared = sorted((k for k, n in by_name.items() if n > 1 and len(k) >= oc.MIN_LENGTH), key=lambda k: (-by_name[k], k))[:GROUPS_TO_CHECK]
    assert len(shared) > 0, "名前が同じ機関が一組も無い。この試験は何も確かめられない"
    names = {}
    for c in everything:
        names.setdefault(_keys(c)[0], c["name"])
    checked = wrong = same_place_other_detail = same_place_other_detail_selectable = missing = 0
    for key in shared:
        found = oc.for_involvement(resource, names[key], limit=1000)
        shown = {c["orgId"]: c for c in oc.shown(found["candidates"])}
        for c in everything:
            if _keys(c)[0] != key:
                continue
            if c["orgId"] not in shown:
                missing += 1
                continue
            checked += 1
            unique = by_all[_keys(c)[2]] == 1
            wrong += shown[c["orgId"]]["selectable"] != unique
            if by_place[_keys(c)[1]] > 1 and unique:
                same_place_other_detail += 1
                same_place_other_detail_selectable += shown[c["orgId"]]["selectable"]
    with capsys.disabled():
        print("\n[選べる・選べない] 名前が同じ %d 組・%d 機関を確かめた。うち、名前と所在地が同じで見分ける情報が違うもの %d 機関（選べる %d）"
              % (len(shared), checked, same_place_other_detail, same_place_other_detail_selectable))
    assert missing == 0, "名前で引いた候補に出てこない機関が %d 件" % missing
    assert checked > 0, "一件も確かめられなかった"
    assert wrong == 0, "選べる・選べないが、全件で数えた結果と合わない候補が %d 件（%d 件中）" % (wrong, checked)
    assert same_place_other_detail_selectable == same_place_other_detail, \
        "名前と所在地が同じで見分ける情報が違うのに、選べない候補が %d 件" % (same_place_other_detail - same_place_other_detail_selectable)


def test_a_name_that_matches_nothing_still_returns_empty(resource):
    from nest import org_candidates as oc
    assert len(oc.for_involvement(resource, "架空の存在しない機関名XYZ")["candidates"]) == 0


def test_count_the_orgs_that_still_cannot_be_told_apart(everything, capsys):
    """見分けられない機関が何件残るか（件数だけ）。所在地は、機関の住所・拠点の住所・区域の順（台帳 G-135）"""
    from nest import org_candidates as oc
    before, after = _twins(_count(everything, 1)), _twins(_count(everything, 2))
    no_address = sum(1 for c in everything if not (c.get("address") or "").strip())
    with_sites = sum(1 for c in everything if not (c.get("address") or "").strip() and oc.place(c).startswith(oc.SITE_HEAD))
    with capsys.disabled():
        print("\n[見分けられない機関] 有効な機関 %d 件。機関の住所が無い %d 件（うち拠点の住所を出すもの %d 件）。"
              "名前と所在地だけ：%d 組・%d 機関。見分ける情報を足した後：%d 組・%d 機関"
              % (len(everything), no_address, with_sites, before[0], before[1], after[0], after[1]))
    assert after[1] <= before[1], "見分ける情報を足して、見分けられない機関が増えた"
    assert after[1] == 0, "見分ける情報を足しても見分けられない機関が %d 組・%d 機関残っている" % after


def test_for_involvement_agrees_with_the_whole_count(resource, everything):
    """候補の側の「同じ機関の数」（切る前の全件で数える）が、全体で数えた結果と合う"""
    from nest import org_candidates as oc
    by_all = _count(everything, 2)
    twins = {c["orgId"] for c in everything if by_all[_keys(c)[2]] > 1}
    checked = wrong = 0
    for row in _rows(resource, SAMPLE):
        for c in oc.for_involvement(resource, row["name"], limit=5)["candidates"]:
            checked += 1
            wrong += (c["twins"] > 0) != (c["orgId"] in twins)
    assert checked > 0, "一件も確かめられなかった"
    assert wrong == 0, "同じ機関の数が全体の数え方と合わない候補が %d 件（%d 件中）" % (wrong, checked)


def test_the_display_does_not_make_a_doubled_ward(everything, capsys):
    """全機関の所在地を組み立て、元の住所に二重が無いのに、表示で区の名前が二重になったものが 0 件であること。
    公開情報の住所にもともとある二重（「○○区役所内」など）は直さない。件数だけを出す（2026-12-31 河原さん。台帳 G-137）"""
    from nest import org_candidates as oc
    counts = [oc.ward_doubles(c) for c in everything]
    source = sum(1 for a, b in counts if a > 0)
    made = sum(1 for a, b in counts if b > 0)
    with capsys.disabled():
        print("\n[所在地] 有効な機関 %d 件。元の住所に区の名前の二重がある機関 %d 件（直さない）。表示を作るときに二重になった機関 %d 件"
              % (len(everything), source, made))
    assert len(everything) > 0, "機関を一件も読めなかった"
    assert made == 0, "表示を作るときに区の名前が二重になった機関が %d 件" % made
