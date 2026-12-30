"""架空の機関を、架空の機関だけの資源の DB（127.0.0.1:34687）に入れる（D-1。2026-12-31 河原さん。台帳 G-137・G-138）。

人が端末で流す。Claude は流さない。書き込み受付にも照会口にも、この処理を呼ぶ道具は無い。
既定は、入れる中身を出すだけ（--write で入れる）。

使い方（Mac）:
  uv run python scripts/load_fictional_resource.py            入れる中身を見る（つながない）
  uv run python scripts/load_fictional_resource.py --write    入れる

- つなぐ先は 127.0.0.1:34687 だけ。向き先の設定（NEST_RESOURCE_TARGET）には従わない。公開情報の資源の DB（38687）には入れない
- 一覧（docs/fixtures/resource_kakuu.json）に無い機関が DB に入っていれば、書く前に止まる
- 何度流しても同じ中身になる（MERGE と SET だけ）。消す処理は無い。やり直すときは、DB のフォルダごと作り直す（手順書）
- 入れた後に、架空の印（NestFictionalResource）を置く。印は nest/resource_target.py が確かめる
- 入れる形は、今の照会（nest/org_candidates.py・nest/gate/approve.py・provider-search）が読むラベル・関係・項目だけ
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from nest import connections, db_marks  # noqa: E402

FIXTURE = REPO / "docs" / "fixtures" / "resource_kakuu.json"
URI = connections.RESOURCE_TARGETS["fictional"]
STRANGERS = "MATCH (o:Organization) WHERE NOT o.orgId IN $ids RETURN count(o) AS strangers"
MARK = "MERGE (m:%s {name: 'fictional-resource'})" % db_marks.FICTIONAL_RESOURCE
AREA = "MERGE (a:Area {areaCode: $areaCode}) SET a.name = $name"
PART_OF = "MATCH (a:Area {areaCode: $areaCode}), (p:Area {areaCode: $partOf}) MERGE (a)-[:PART_OF]->(p)"
ORG = ("MERGE (o:Organization {orgId: $orgId}) "
       "SET o.name = $name, o.kind = $kind, o.status = 'Active', o.address = $address, "
       "o.wamnetOfficeNo = $wamnetOfficeNo, o.kaigoOfficeNo = $kaigoOfficeNo "
       "WITH o MATCH (a:Area {name: $area}) MERGE (o)-[:LOCATED_IN]->(a)")
SERVICE = ("MATCH (o:Organization {orgId: $orgId}) MERGE (o)-[:PROVIDES]->(s:Service {serviceTypeName: $serviceTypeName}) "
           "SET s.status = 'Active', s.siteAddress = $siteAddress")


class Refused(RuntimeError):
    """入れない理由。"""


def read_fixture(path=FIXTURE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def open_driver():
    from neo4j import GraphDatabase
    return GraphDatabase.driver(URI, auth=("neo4j", connections.password("resource")),
                                notifications_disabled_classifications=["UNRECOGNIZED"])


def load(driver, uri, data, database="neo4j"):
    """架空の機関を入れ、印を置く。返り値は入れた数。止まるときは Refused（何も書いていない）。"""
    if uri != URI:
        raise Refused("つなぐ先が架空の資源の DB（%s。127.0.0.1:34687）でない（%s）。入れない" % (URI, uri))
    ids = sorted(o["orgId"] for o in data["organizations"])
    with driver.session(database=database) as s:
        strangers = s.execute_read(lambda tx: list(tx.run(STRANGERS, ids=ids))[0]["strangers"])
        if strangers:
            raise Refused("一覧に無い機関が %d 件入っている。架空の機関だけの DB ではないので、何も書かない" % strangers)

        def work(tx):
            for a in data["areas"]:
                tx.run(AREA, areaCode=a["areaCode"], name=a["name"])
            for a in data["areas"]:
                if a.get("partOf"):
                    tx.run(PART_OF, areaCode=a["areaCode"], partOf=a["partOf"])
            for o in data["organizations"]:
                tx.run(ORG, orgId=o["orgId"], name=o["name"], kind=o["kind"], address=o.get("address"),
                       wamnetOfficeNo=o.get("wamnetOfficeNo"), kaigoOfficeNo=o.get("kaigoOfficeNo"), area=o["area"])
                for sv in o["services"]:
                    tx.run(SERVICE, orgId=o["orgId"], serviceTypeName=sv["serviceTypeName"], siteAddress=sv.get("siteAddress"))
            tx.run(MARK)
        s.execute_write(work)
    return {"organizations": len(data["organizations"]), "areas": len(data["areas"]),
            "services": sum(len(o["services"]) for o in data["organizations"]), "mark": db_marks.FICTIONAL_RESOURCE}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="入れる（付けなければ、入れる中身を出すだけ）")
    a = ap.parse_args(argv)
    data = read_fixture()
    print("架空の機関だけの資源の DB（%s）に入れる中身（%s）" % (URI, FIXTURE.relative_to(REPO)))
    for o in data["organizations"]:
        services = "・".join(sv["serviceTypeName"] for sv in o["services"]) or "サービス無し"
        print("  %s\t%s\t%s\t%s" % (o["name"], o["kind"], o["area"], services))
    if not a.write:
        print("入れていない（機関 %d 件。--write で入れる。つなぐ先は 127.0.0.1:34687 だけ）" % len(data["organizations"]))
        return 0
    try:
        with open_driver() as d:
            out = load(d, URI, data)
    except Refused as e:
        print("止めた：%s" % e)
        return 1
    except Exception as e:
        print("止めた：架空の資源の DB につながらない（%s）。起動しているかを確かめる" % type(e).__name__)
        return 1
    print("入れた：機関 %(organizations)d 件、区域 %(areas)d 件、サービス %(services)d 件。架空の印（%(mark)s）を置いた" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
