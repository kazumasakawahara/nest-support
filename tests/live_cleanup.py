"""試験の DB を片づける（合流前の直し 1。2026-11-06 河原さん。台帳 G-86・G-87）。

- 架空の印（NestLiveProbe）のある DB でだけ動く。印が無ければ何も消さずに RuntimeError
- 実データの印（NestRealDb）がある DB では、架空の印があっても何も消さない（台帳 G-117）
- 印のノード以外をすべて DETACH DELETE する。ゲートを通さない（印を置くのと同じく、試験の DB での人の手の操作）
- DB つきの試験を流す前に、手で一度流す（試験の途中では流さない。ほかの試験の職員や本人まで消えるため）：

    uv run python tests/live_cleanup.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nest import db_marks  # noqa: E402

WIPE = "MATCH (n) WHERE NOT n:NestLiveProbe DETACH DELETE n RETURN count(*) AS n"


def clear_fictional_db(driver, database="neo4j"):
    marks = db_marks.read(driver, database)
    if marks["real"]:
        raise RuntimeError("実データの印がある DB なので片づけない")
    if not marks["fictional"]:
        raise RuntimeError("架空の印（NestLiveProbe）が無い DB なので片づけない")
    records, _, _ = driver.execute_query(WIPE, {}, database_=database)
    return records[0]["n"] if records else 0


if __name__ == "__main__":
    from nest import connections
    try:  # 止めるときは理由の一行だけを出す
        with connections.driver("personal") as d:
            print("消した：%d 件（架空の印のノードは残した）" % clear_fictional_db(d))
    except RuntimeError as e:
        sys.exit("止めた：%s" % e)
