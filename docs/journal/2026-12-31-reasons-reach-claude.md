# 2026-12-31 止まった理由を Claude Desktop に届ける・数秒で止まる

ブランチ `claude/project-thread-5qoxhx`（最新の main 3f5703b から）。台帳 G-140。正典と tsunagu-net は変えていない。

## きっかけ（河原さんが Mac で見つけた）

f7837a6 は、Mac で DB を使う試験を含む 2194 passed・省略 0、ずれ 0 件。PR #39 で main に合流した。
ただし、MCPServer を通して `submit_proposal` を呼び、資源の DB を止めて確かめると、二つの問題があった。

1. 止まった理由が外に届かない。mcp の部品（MCP は、Claude Desktop と道具をつなぐ決まり）は、ToolError（道具が「予定していた失敗」として出す例外）以外を「Error executing tool <名前>」だけに置き換える。
2. 止まるまでに約 60 秒かかる。

## 直したこと

| 何を | どう直したか |
|---|---|
| 理由が届かない | 受付と照会口の三つとも、共通の入口 `nest/mcp_entry.py` の `Server` を使う。道具を登録するときに、決まった止まり方だけを ToolError に変える |
| 約 60 秒かかる | 開く前に、3 秒でつながるかだけを確かめる（`connections.probe`）。つながらなければ、開かずに止まる。照会の時間には上限を付けていない |
| 「起きていない」と設定の誤りが同じ文 | 設定の誤り（パスワードの違い・未設定）は「資源の DB の設定が合わない。管理者が確かめる」（`resource_target.Misconfigured`） |

理由が届くもの：資源の側の止まり方（`resource_target.Stop`・`Unreachable`・`Misconfigured`）、短い確かめでつながらなかったこと（`connections.Down`）、向き先と設定の誤り（`connections.SettingError`）、職員 ID の設定の誤り（`mcp_gate.StaffSetting`）、DB の認証の誤りと途中で切れた接続（決まった文だけ）。
ほかの例外は、今のとおり「Error executing tool <名前>」だけが出る。

届く文に入らないもの（試験で確かめた）：パスワード、向き先の設定の値、職員 ID の値、DB の返した文、接続先の文字列。入るのは、設定の名前、設定のファイルの場所、例外の種類の名前。

端末の道具は変えていない。短い確かめと新しい文は、入口を通ったときだけ働く（`resource_target.QUICK`）。

## 変えたファイル（はじめに示した一覧のとおり）

- 新規：`nest/mcp_entry.py`、`tests/test_mcp_reasons.py`（30 本）、`tests/test_quick_connect.py`（8 本）、この journal
- コード：`nest/connections.py`、`nest/resource_target.py`、`nest/mcp_gate.py`、`nest/mcp_personal.py`、`nest/mcp_resource.py`
- 前からある試験：`tests/conftest.py` だけ（偽の接続を使う試験が、本物の番号へ確かめに行かない設定）
- 文書：`docs/OPERATIONS.md`、`HANDOVER.md`、`docs/gray-decisions.md`

一覧からの変更：はじめの一覧では、資源の側の短い確かめを端末の道具にも当てる形を書いた。河原さんの「端末の道具の動きは変えない」に合わせ、入口だけにした。

## 試験

- 先に試験を書いた。直す前は集められずに落ちた（新しい部品が無いため）。直す前の動きは、同じプロセスの Client で「Error executing tool submit_proposal」だけが返ることを見た。
- `tests/test_mcp_reasons.py` は、mcp の Client を同じプロセスで MCPServer につなぎ、道具を呼んで、返った文を見る。三つの口の全部の道具（9 つ）に場面がある。道具を足して場面を足さないと落ちる。
- 流した（クラウド）：`uv run pytest -q` 2033 passed、199 skipped、落ち 0。`check_drift.py` ずれ 0 件。
- **流していない**：DB を使う試験の全部。Mac の Claude Desktop で、理由が画面に出ることと、数秒で止まることの確かめ。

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

資源の DB を止めた比べは、f7837a6 のときと同じやり方（MCPServer を通して `submit_proposal` を呼ぶ）。見る点：返る文に「資源の DB が起きていない。管理者が起動する」が入ること、数秒で返ること、パスワードを違えたときに「資源の DB の設定が合わない。管理者が確かめる」と返ること。

## 河原さんに尋ねる点

端末の道具のうち資源の側を読むもの（`review_proposals.py`・`pseudonymize.py`）も、早く止めて新しい文を出すか。今は変えていない。

## 次

E-2 は、この直しがマージされた後に始める。
