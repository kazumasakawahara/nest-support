# 2026-12-31 資源の DB が起きていないときの動きを直した（D-1 の直し）

ブランチ `claude/project-thread-5qoxhx`。台帳 G-139。正典と tsunagu-net は変えていない。

## きっかけ（河原さんが Mac で見つけた）

026ed37 は、Mac で `NEST_FICTIONAL_RESOURCE_DB=1` を付けて、DB を使う試験を含む 2176 passed・省略 0、ずれ 0 件だった。
ただし、向き先が公開（既定）で、資源の DB（38687）が起きていないとき、機関の名前の無い自分の記録まで、書き込み受付の道具 `submit_proposal` が断った。
main（c1c8c4f）は未確定で 3 件入る。026ed37 は約 35 秒待って止まり、0 件だった。「何も設定しなければ今と同じ動き」に反していた。

原因：道具が、案の中身を見る前に、資源の側を開いて印を読んでいた。
見落とした理由：試験が、内側の関数 `_submit` だけを通していて、道具が接続を開く所を通していなかった。

## 決まった動き（河原さん）

| 向き先 | 案 | 資源の側 | 動き |
|---|---|---|---|
| 公開 | 自分の記録。機関の名前なし | 開かない | 待たずに未確定で入る |
| 公開 | 自分の記録。機関の名前あり | つながらない | main と同じく未確定で入れ、候補の所に「候補を引けなかった」と出す |
| 公開 | 他の機関の書面 | つながらない | 何も書かずに止まる。理由を返す |
| 公開 | 資源の側を使う案 | 架空の印がある | 書く前に止まる（今のとおり） |
| 架空 | どの案でも | 印を読めない | 止まる（今のとおり） |

- つながらないことと、印が合わないことは、別の理由として扱う（`resource_target.Unreachable` と `resource_target.Stop`）。
- 向き先が公開のときの案内は「資源の DB が起きていない。管理者が起動する」。「公開に戻すには」は出さない。向き先が架空のときは、今までどおり戻し方を出す。

## 変えたファイル

- `nest/resource_target.py`：つながらない理由（`Unreachable`）と、向き先が公開のときの案内
- `nest/mcp_gate.py`：`submit_proposal` が、案が資源の側を使うかを先に見る（`_uses_resource`）。つながらないと分かった後の代わりの接続（`_Down`）
- `tests/test_submit_resource_down.py`（新規。18 本）：上の表の場面を、偽の接続で一つずつ。公開している道具そのものを通す。資源の側を開かない場面は、開いた回数が 0 であることを見る
- `tests/test_resource_target.py`：D-1 で足した試験の 1 行（公開のときの案内の文）
- `docs/OPERATIONS.md`：試験の手順に `up -d neo4j-resource`、4.5 に資源の DB が起きていないときの動き
- `docs/journal/2026-12-31-d1-fictional-resource-db.md`：試験の手順の `up -d` を `up -d neo4j-resource` に
- `HANDOVER.md`・`docs/gray-decisions.md`（G-139。G-138 の (g)・(i)・可否の欄）

計画の一覧に無いものは変えていない（今回の依頼の範囲は、書き込み受付・資源の側を開く所・その試験・手順書・記録）。

## 試験

- 先に試験を書いた。直す前は 18 本のうち 16 本が落ちた。
- 流した（クラウド）：`uv run pytest -q` 1995 passed、199 skipped、落ち 0。`check_drift.py` ずれ 0 件。
- **流していない**：DB を使う試験の全部。資源の DB を止めた Mac での確かめ（main と同じに 3 件入るか、待たないか）。

## Mac で確かめる手順

```bash
docker ps
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-resource
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test neo4j-resource-fictional
uv run python scripts/check_drift.py
NEST_DB_TARGET=test NEST_LIVE_DB=1 NEST_FICTIONAL_RESOURCE_DB=1 uv run pytest -q
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test neo4j-resource-fictional
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
```

資源の DB を止めたときの比べ方は、河原さんが 026ed37 で行ったものと同じ（個人の側は試験用、資源の DB は停止）。

## 次

E-2 は、この直しがマージされた後に始める。
