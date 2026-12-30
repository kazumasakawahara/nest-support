# 2026-12-31　D-1：架空の機関だけの資源の DB を作った

ブランチ `claude/project-thread-5qoxhx`（最新の main から。push 済み・PR は河原さんが作る）。台帳 G-138。計画は `docs/journal/2026-12-31-location-fixes-and-d1-plan.md`。

## ねらい

架空の 3 事例（`docs/fixtures/kakuu_*.md`）に出てくる機関を、公開情報の資源の DB に混ぜずに、候補に出す。

## 作ったもの

| ファイル | 中身 |
|---|---|
| `docker-compose.yml` | サービス `neo4j-resource-fictional` を足した（127.0.0.1:34474・34687。profile `fictional`）。前からあるサービスは変えていない |
| `nest/connections.py` | 資源の側の向き先。環境変数 `NEST_RESOURCE_TARGET`（`public`＝38687 が既定、`fictional`＝34687）。ほかの値は止まる |
| `nest/db_marks.py` | 資源の側の架空の印 `NestFictionalResource` と、読む照会 |
| `nest/resource_target.py`（新しい） | 資源の側を開く所。二つの DB の印を確かめてから渡す |
| `nest/mcp_gate.py`・`nest/mcp_resource.py` | 資源の側を、上の所を通して開く |
| `scripts/review_proposals.py`・`scripts/pseudonymize.py` | 同じ |
| `scripts/load_fictional_resource.py`（新しい） | 架空の機関を入れ、印を置く。34687 にだけつなぐ |
| `docs/fixtures/resource_kakuu.json`（新しい） | 架空の機関 4 つと、架空の区域 4 つ |
| `scripts/desktop_config.py` | `fictional`・`public` を足した。`check` が今の向き先を出す |
| `scripts/doctor.sh` | 架空の資源の DB の待ち受けと、向き先が架空のままのときの注意 |
| `docs/OPERATIONS.md`・`CLAUDE.md`・`HANDOVER.md`・`docs/gray-decisions.md`・`docs/implementation-plan.md` | 手順と記録 |
| 新しい試験 | `tests/test_resource_target.py`・`tests/test_fictional_resource.py`・`tests/test_desktop_resource_target.py`・`tests/test_fictional_resource_live.py` |
| 前からある試験（期待値だけ） | `tests/test_compose_new.py`・`tests/test_mcp_guard.py`・`tests/test_mcp_truncation.py`・`tests/test_review_decide_org.py` |

- 計画の一覧にあった `.gitignore` は変えていない。今の決まり（`nest_neo4j_*/`）で、新しいフォルダも外れる。
- 正典と tsunagu-net は変えていない。架空の機関は、今の nest-support の照会が読むラベル・関係・項目だけで入れる。tsunagu-net から新しく写したものは無い。

## 二つの印の確かめ

| 向き先 | 個人の側の架空の印 | 資源の側の架空の印 | 結果 |
|---|---|---|---|
| 架空 | あり | あり | 動く |
| 架空 | 無い（または実データの印あり） | — | 止まる |
| 架空 | あり | 無い | 止まる |
| 公開（既定） | 見ない | 無い | 動く（今までと同じ） |
| 公開（既定） | 見ない | あり | 止まる |

印を読めないとき（DB が起きていない）は、「印が無い」とは扱わずに止まる。公開の DB には黙って切り替わらない。

## 入れる架空の機関

| 機関 | 種類 | 区域 | サービス |
|---|---|---|---|
| 架空相談室あおば | 相談支援事業所 | 架空市あおば区 | 計画相談支援 |
| 架空市しらさぎ区役所 生活保護担当 | 福祉事務所 | 架空市しらさぎ区 | なし |
| 架空市しらさぎ区役所 生活保護担当 分室 | 福祉事務所 | 架空市しらさぎ区 | なし |
| 架空デザイン工房 | 障害福祉サービス事業所 | 架空市ほたる区 | 就労継続支援Ｂ型 |

## 試験

- 先に試験を書いた。新しい試験は、作る前は全部落ちた（集められないものを含む）。
- 流した：`uv run pytest -q` 1977 passed、199 skipped、落ち 0。`check_drift.py` ずれ 0 件。
- **流していない**：DB を使う試験の全部。今回足した `tests/test_fictional_resource_live.py`（8 本）も、クラウドでは流せない。compose の起動、架空の機関を入れる道具の `--write`、Claude Desktop での通しも行っていない。

## Mac で試験を流す手順（起動・試験・停止の順）

```bash
docker ps
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-resource
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test neo4j-resource-fictional
docker ps
uv run python scripts/check_drift.py
NEST_DB_TARGET=test NEST_LIVE_DB=1 NEST_FICTIONAL_RESOURCE_DB=1 uv run pytest -q
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test neo4j-resource-fictional
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
```

- 2 行目は、はじめ `up -d`（サービスの名前なし）と書いていた。試走の DB（37687）も起きるので、`up -d neo4j-resource` に直した（2026-12-31 河原さん）。
- はじめの `docker ps` で、前の DB が動いていないことを確かめる。起動の後の `docker ps` で、全部が 127.0.0.1 だけで待ち受けていることを確かめる。
- `NEST_FICTIONAL_RESOURCE_DB=1` を付けなければ、今までと同じ流し方で、新しい 8 本は省略と出る。
- 試験は、架空の機関を架空の資源の DB に入れる（消さない）。公開情報の資源の DB は読むだけ。

## 通しのときに河原さんが端末で流す手順

通しの前

```bash
docker ps
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-resource-fictional
docker ps
uv run python scripts/load_fictional_resource.py
uv run python scripts/load_fictional_resource.py --write
uv run python scripts/desktop_config.py fictional
uv run python scripts/desktop_config.py check
```

その後、Claude Desktop を ⌘Q で終了して起動し直す。端末の道具は、その一回だけ頭に `NEST_RESOURCE_TARGET=fictional` を付ける。

通しの後

```bash
uv run python scripts/desktop_config.py public
uv run python scripts/desktop_config.py check
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-resource-fictional
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
./scripts/doctor.sh
```

その後、Claude Desktop を起動し直す。

## 次

E-2（職員の補足メモの中の呼び名で候補を引き直す）は、D-1 がマージされた後に始める。
