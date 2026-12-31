# 差し戻しの理由の文を Claude Desktop に返さない・設定の控えの権限

- 日付：2026-12-31。ブランチ `claude/project-thread-5qoxhx`（最新の main 0f55f47 から。push 済み・PR は河原さんが作る）。台帳 G-146
- 範囲：河原さんの依頼（0397c2a の Mac の結果を HANDOVER に記録。理由の文を返さない。控えを 600 に。「自動」だけが原因とは限らないことの記録）。正典は変えていない。個人の照会口（`nest/mcp_guard.py`）も変えていない

## 1. Mac の結果と決定（河原さん）

- 0397c2a：DB を使う試験を含む 2287 passed・省略 0、ずれ 0 件。PR #42 で main に合流。
- G-145 の (a)(b)(c)(e)(f) は承認。(f) は、失効の道を作るときに DB を使う試験を足す。(d)（差し戻した理由を Claude Desktop への返事にも出す）は承認しない。
- 記録：B-3 の 2 回目の会話の右下は「手動」だったとみられる（河原さんの記憶。未確認）。可否の画面が出なかった原因は、「自動」だけとは限らない。計画の 1 と ADR-002 の追記の案、台帳、HANDOVER の「既知の罠」に書いた。

## 2. 直したこと

### 理由の文を返さない

- ゲートの注意（`nest/gate/write.py`）：「差し戻した記録 REC-…（差し戻した日 …、理由の記入あり／なし）と同じ内容。未確定で入れた。理由は承認する人が端末で見る」。理由の文は入れない。二重登録の照会は、理由の有る無しだけを読む。
- 理由の文は、承認する人が端末で見る。新しい記録の `show` と、承認・差し戻しの出力（`scripts/review_proposals.py`）に、「前に差し戻した同じ内容の記録：REC-…（差し戻した日 …）理由：…」と出る。
- 理由の文を読む照会（`rejected_twins`）はゲートに置き、端末の道具だけが呼ぶ。受付（`nest/mcp_gate.py`・`nest/gate/proposal.py`・`nest/gate/provider_choice.py`）と照会口（`nest/mcp_personal.py`）から呼ばないことを、試験で固定した。

### 設定の控えの権限（`scripts/desktop_config.py`）

- 控え（`claude_desktop_config.json.bak`）を、持ち主だけが読める権限（600）で作る。前からある 644 の控えを上書きするときも 600 にする。
- 設定のファイルそのものも、道具が書くときに 600 にする（新しく作るときも）。
- 報告に貼った試しの道具（`nest_wait_test.py`。リポジトリの外）も、控えを 600 で作る形に直し、全文を報告に貼り直した。

## 3. ほかの道から理由の文が Claude に渡らないか（調べた結果と案）

| 道 | 結果 |
|---|---|
| 受付の道具の返事（`submit_proposal`・`choose_provider` ほか） | 直した後は、理由の文を返す所は無い |
| 照会口のほかの道具（`read_quote`・`personal_schema`） | 理由の文を返さない |
| スキルの照会（`claude-skills/`） | 操作の記録（AuditLog）の理由を読む照会は無い（禁忌の理由 `NgAction.reason` を読む照会はある。別の項目） |
| **個人の照会口 `read_personal_cypher`** | **読める。** 照会口が止めるのは、記録の原文（`text`）と引用（`quote`）、実名・かな・電話・住所・生年月日だけ。`MATCH (a:AuditLog) RETURN a.reason` も、`RETURN a`（ノードごと）も通る（DB なしで、照会の点検を通ることを確かめた） |

### 案（可否待ち。作っていない）

**差し戻しの理由（`AuditLog.reason`）を、照会口では記録の原文と同じ扱いにする。**

1. 返すノードが操作の記録（AuditLog）のとき、`reason` の項目を外す。
2. 返す値のうち、DB にある差し戻しの理由とそっくり同じ文字列を伏せる（実名などの値を伏せる今の仕組みと同じ。`RETURN a.reason AS x` のように名前を変えても伏せられる）。
3. 禁忌の理由（`NgAction.reason`）と、保存の判断の理由（`RetentionDecision.reason`）は、今のまま（項目の名前が同じなので、照会の文で `.reason` を止める形にはしない。スキルが禁忌の理由を読んでいる）。

- 限界：文字列を切り出す・つなぐ照会（`substring` など）で形を変えると、そっくり同じでなくなり、伏せられない。実名の値を伏せる今の仕組みと同じ限界。
- 変えるファイル：`nest/mcp_guard.py`、試験（MCPServer を通して `read_personal_cypher` を呼ぶ試験を含める）。正典は変わらない。
- 却下する案：照会の文に `AuditLog` と `.reason` があれば止める（ラベルを書かない照会で通ってしまう）。項目の名前を変える（正典の変更になり、tsunagu-net と名前がずれる）。

## 4. 試験

- 先に書いた・書き直した：`tests/test_resubmit_after_reject.py`（23 本。直す前に 12 本が落ちるのを見た）。受付を通す試験は、偽の注意でなく、本物のゲートが作った注意で見る形に直した（理由の文が返事のどこにも無いこと）。MCPServer を通す試験を含む。
- 新しい試験 `tests/test_desktop_config_backup_mode.py`（3 本。直す前に 3 本とも落ちるのを見た）。
- DB を使う試験 `tests/test_resubmit_after_reject_live.py` の期待値を直した（注意に理由の文が出ないこと。理由の文が、新しい記録から読めること）。**クラウドでは流していない。**

## 5. クラウドでの結果（2026-12-31）

- `uv run pytest -q`：2089 passed・208 skipped・落ち 0（省略は DB を使う試験）。`uv run python scripts/check_drift.py`：ずれ 0 件。
- 流していない試験：DB を使う試験すべて。Claude Desktop での確かめ。Mac での控えの権限の確かめ。
