"""個人の側の DB に置く印を読む（練習用と実データの取り違えを止める。2026-12-23 河原さん。台帳 G-117）。

- FICTIONAL（NestLiveProbe。台帳 G-51）：架空の事例だけの DB の印。これがあると Claude の照会口と書き込み受付が動く
- REAL（NestRealDb）：実データの DB の印。**まだどの DB にも置いていない。置く道具も無い**（実データの DB を作るときに作る。
  docs/proposals/2026-12-23-switch-to-real-db.md）。先に名前を決め、印を見る側の歯止めだけを入れてある
どちらも正典に無いラベルで、ゲートを通さず人が置く。ここでは読むだけ。
"""
FICTIONAL = "NestLiveProbe"
REAL = "NestRealDb"
MARKS = ("OPTIONAL MATCH (f:%s) WITH count(f) > 0 AS fictional "
         "OPTIONAL MATCH (r:%s) RETURN fictional, count(r) > 0 AS real" % (FICTIONAL, REAL))


def read(driver, database="neo4j"):
    """{"fictional": bool, "real": bool}。読めなければ例外のまま止まる（印が無いとは扱わない）。"""
    records, _, _ = driver.execute_query(MARKS, {}, database_=database, routing_="r")
    return {"fictional": bool(records[0]["fictional"]), "real": bool(records[0]["real"])}
