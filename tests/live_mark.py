"""試走の DB に架空の印を置く（N-46 詰まり #2。2026-11-08 河原さん）。

- 接続先が試走の DB（個人の側 bolt://127.0.0.1:37687）でなければ、何もせずに RuntimeError
- 架空の印（NestLiveProbe）を一つ置く（MERGE。何度打っても一つ）。ゲートを通さない（人の手の操作。G-51）
- 何も消さない。試験の残りを消すのは tests/live_cleanup.py（印のある DB でだけ動く）
- 実データを入れた DB では打たない。印を置くと Claude の照会が DB を読めるようになる（台帳 G-80）
- 実データの印がある DB と、架空の印がまだ無いのに本人がいる DB には置かない（実在の人かもしれない。台帳 G-117）

    uv run python tests/live_mark.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nest import db_marks  # noqa: E402

TRIAL_URI = "bolt://127.0.0.1:37687"
MARK = "MERGE (m:NestLiveProbe {probe: 'trial'}) SET m._fictional = true"
CLIENTS = "MATCH (c:Client) RETURN count(c) AS n"


def place_mark(driver, uri, database="neo4j"):
    if uri != TRIAL_URI:
        raise RuntimeError("接続先が試走の DB（%s）でない（%s）ので印を置かない" % (TRIAL_URI, uri))
    marks = db_marks.read(driver, database)
    if marks["real"]:
        raise RuntimeError("実データの印がある DB なので、架空の印を置かない")
    if not marks["fictional"]:
        records, _, _ = driver.execute_query(CLIENTS, {}, database_=database)
        if records[0]["n"]:
            raise RuntimeError("架空の印が無いのに本人が %d 人いる。実在の人かもしれないので印を置かない。管理者か開発者に相談する"
                               % records[0]["n"])
    driver.execute_query(MARK, {}, database_=database)


if __name__ == "__main__":
    from nest import connections
    uri = connections.uri("personal")
    try:  # 止めるときは理由の一行だけを出す
        with connections.driver("personal") as d:
            place_mark(d, uri)
    except RuntimeError as e:
        sys.exit("止めた：%s" % e)
    print("架空の印を置いた（%s）" % uri)
