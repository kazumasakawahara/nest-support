"""名前のある架空の人 20 人を、練習用の DB に入れる（Mac で、人を選ぶ窓と交代の窓を通す前の準備。2027-01-02 河原さん。台帳 G-183）。

- 作るのは、架空の本人一人、有効な記録一件、その本人に続柄のある人 20 人。名前はどれも架空（姓は「架空」）
- 同じ「親」の人が二人いる（母と父）。母は順位 1 のキーパーソン、姉は順位 2 のキーパーソン
- **架空の印のある DB（練習用）でだけ動く。** 印が無い・実データの印がある DB には、何も書かない（台帳 G-117）
- 流すたびに、新しい本人（新しい仮名）ができる。消す処理は無い
- 出すのは、本人の仮名と件数、窓の通しで貼る補足メモの例だけ。名前・ID は出さない
- 書くのはゲート（nest.gate.write.submit）。人が作った依頼として入るので、有効で入る

使い方:
  uv run python scripts/load_fictional_people.py --staff STF-…
"""
import argparse
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from nest import db_marks, semantics  # noqa: E402
from nest.gate import write as gw  # noqa: E402

# (名, かな, 続柄の種類, キーパーソンの順位)。初めの二人が、同じ「親」
PEOPLE = [
    ("冬子", "ふゆこ", "Parent", 1), ("秋夫", "あきお", "Parent", None), ("春香", "はるか", "Sibling", 2), ("夏男", "なつお", "Sibling", None),
    ("梅子", "うめこ", "Grandparent", None), ("松吉", "まつきち", "Grandparent", None), ("桜", "さくら", "Sibling", None),
    ("楓", "かえで", "OtherRelative", None), ("椿", "つばき", "OtherRelative", None), ("蓮", "れん", "OtherRelative", None),
    ("葵", "あおい", "OtherRelative", None), ("菫", "すみれ", "OtherRelative", None), ("柊", "ひいらぎ", "OtherRelative", None),
    ("桂", "かつら", "Neighbor", None), ("樹", "いつき", "Neighbor", None), ("茜", "あかね", "Neighbor", None),
    ("萩", "はぎ", "Neighbor", None), ("藤", "ふじ", "Neighbor", None), ("蘭", "らん", "Neighbor", None), ("菊", "きく", "Neighbor", None),
]
CODE_OF = "MATCH (c:Client {clientId: $id}) RETURN c.displayCode AS code"


def people_request(staff, request_id):
    """ゲートに渡す依頼（人が作ったもの）。本人・記録・20 人と、その続柄"""
    text = "架空の話 %s：家族と近所の人のことを、母が話した（窓の通しの準備）" % request_id[-8:]
    human = lambda ref, label, props: {"ref": ref, "label": label, "origin": "Human", "properties": props}  # noqa: E731
    nodes = [human("c", "Client", {"familyName": "架空", "givenName": "二十人", "familyNameKana": "かくう", "givenNameKana": "にじゅうにん"}),
             human("rec", "Record", {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay", "informantKind": "Family"})]
    rels = [{"type": "ABOUT", "from": "rec", "to": "c"}, {"type": "AUTHORED_BY", "from": "rec", "to": {"label": "Staff", "id": staff}}]
    for n, (given, kana, kind, rank) in enumerate(PEOPLE, start=1):
        ref = "p%02d" % n
        nodes.append(human(ref, "Person", {"familyName": "架空", "givenName": given, "familyNameKana": "かくう", "givenNameKana": kana}))
        line = {"certainty": "Hearsay", "evidenceRecordIds": ["rec"], "status": "Active"}
        rels.append({"type": "RELATED_TO", "from": ref, "to": "c", "properties": dict(line, kind=kind)})
        if rank is not None:
            rels.append({"type": "RELATED_TO", "from": ref, "to": "c", "properties": dict(line, kind="KeyPerson", rank=rank)})
    return {"requestId": request_id, "actorStaffId": staff, "nodes": nodes, "relationships": rels}


def _code(d, client_id):
    records, _, _ = d.execute_query(CODE_OF, {"id": client_id}, database_="neo4j")
    return records[0]["code"]


def _run(d, a):
    marks = db_marks.read(d)
    if marks["real"]:
        print("入れなかった：実データの印がある DB。架空の人は入れない。何も書いていない")
        return 1
    if not marks["fictional"]:
        print("入れなかった：練習用の DB ではない（架空の印が無い）。何も書いていない")
        return 1
    out = gw.submit(people_request(a.staff, "req-fictional-people-" + uuid.uuid4().hex), d)
    if not out["ok"]:
        print("入れなかった：" + "；".join(out["errors"]))
        return 1
    today = semantics.today()
    print("入れた：架空の本人 1 人（仮名 %s）、記録 1 件、続柄のある人 20 人（同じ「親」が 2 人。キーパーソンは順位 1 と順位 2）"
          % _code(d, out["ids"]["c"]))
    print("窓の通しで、原文に貼る補足メモの例（日付は今日。職員が書く一行）：")
    print("  キーパーソンの交代：母から父へ（順位 1、%d年%d月%d日から）" % (today.year, today.month, today.day))
    return 0


def parse(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--staff", required=True, help="入れる職員の ID（STF-…）")
    return ap.parse_args(argv)


def main(argv=None, driver=None):
    a = parse(argv)
    if driver is not None:
        return _run(driver, a)
    from nest import connections
    with connections.driver("personal") as d:
        return _run(d, a)


if __name__ == "__main__":
    sys.exit(main())
