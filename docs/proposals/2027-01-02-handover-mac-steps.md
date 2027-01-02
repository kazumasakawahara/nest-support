# 「キーパーソンと交代（一）」を Mac で確かめる手順（2027-01-02）

正典 v0.18、終わりの日の数え方、窓の行、「確認済み」の言い方（台帳 G-176。計画 `docs/proposals/2027-01-02-handover-plan.md` の 14〜19）を、河原さんの Mac で確かめる手順です。
使うのは架空の事例だけです。**人が本物の窓で見るものは、今回はありません**（窓の文は自動の試験で確かめました。人を選ぶ窓・交代の窓は（二）で見ます）。

## 0. 先にすること

```bash
cd ~/Dev-Work/project/nest-support
git fetch origin claude/project-thread-5qoxhx && git checkout claude/project-thread-5qoxhx && git pull
docker ps        # 前の DB が動いていないこと
```

## 1. 自動の確かめ

```bash
uv run python scripts/check_drift.py                       # ずれ 0 件
uv run pytest -q                                           # DB を使わない試験（クラウドでは 3262 合格・305 省略）
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test          # 試験用の DB を起こす
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q        # DB を使う試験（36687 だけ）
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test
```

- 足した DB を使う試験は `tests/test_end_day_live.py`（5 本。まだ一度も流していない）。文を直した DB を使う試験は `tests/test_add_facts_live.py` の 191・365〜366・382 行（窓の行の文）
- **本物の DB で初めて流す書き方が三つあります。** 落ちたら、試験の名前と、`E` で始まる行を教えてください
  - 確認の時刻を日本の日付にする書き方（スキル 5 本の「確認の状況」の照会と、data-quality-agent の照会 2）：`date({date: datetime({datetime: lastReviewedAt, timezone: 'Asia/Tokyo'})})`
  - 数える文の中の条件（`nest/gate/approve.py` の `W_COUNTS`）：`COUNT { (…)-[r:RELATED_TO {…}]->(c) WHERE r.until IS NULL OR r.until >= today }`
  - 線どうしを比べる書き方（data-quality-agent の照会 7）：`WHERE ot <> rt AND ot.rank = rt.rank …`
- 試験の「今日」は日本の日付です（`tests/test_end_day_live.py`）。日付が変わる前後（0 時ごろ）に流すと、境目の試験が落ちることがあります

## 2. 正典を当て直す

正典の版を上げたので、決まりどおり流します（今回、制約は足していません。変わるものは無い見立てです）。

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d
uv run python scripts/apply_schema.py --write
```

## 3. 練習用の DB を、直したスキルの照会に通す（読むだけ。件数だけ）

練習用の DB には、終わりの日の入ったものが 0 件なので、出る中身は前と変わらないはずです。見るのは、照会が例外なく流れることです。前に使った通し方（本人 500 人をスキルの照会に通す）で、例外 0 を確かめてください。

終わったら止めます。

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
```

## 4. 合流の後

- claude.ai に入れ直すスキルは 9 本：emergency-protocol・neo4j-support-db・visit-prep・ecomap-generator・onboarding-wizard・resilience-checker・data-quality-agent・provider-search・narrative-extractor

## 5. 直し（台帳 G-177。計画の 21〜27）を確かめる

0〜1 と同じ命令で、もう一度流します（`git pull` の後）。クラウドでは 3308 合格・309 省略・ずれ 0 でした。**人が本物の窓で見るものは、今回もありません。**

- 前に落ちた一本（`tests/test_skill_results_live.py` の `test_resilience_parents_show_ended_relations_and_count_rejected_ones`）が通ること
- 足した DB を使う試験は `tests/test_handover_one_fixes_live.py`（4 本。まだ一度も流していない）。直したのは `tests/test_end_day_live.py` の `test_the_withdraw_window_does_not_count_those_who_ended`
- **本物の DB で初めて流す書き方が四つあります。** 落ちたら、試験の名前と、`E` で始まる行を教えてください
  - 終わった後見を選ぶ条件（スキル 5 本と data-quality-agent の照会 2）：`WHERE … AND (NOT eg.howEnded IN ['Ongoing', 'Unknown'] OR eg.endDate < date({timezone: 'Asia/Tokyo'}))`
  - 数えた後で、もう一段で足す書き方（スキル 5 本）：`WITH …, kpEnded, kpEndedOn, count(eg) AS gdEnded, max(eg.endDate) AS gdEndedOn, …` の次に `WITH …, kpEnded + gdEnded AS ended, CASE WHEN domain = 'KeyPerson' THEN kpEndedOn ELSE gdEndedOn END AS lastEndedOn`
  - 始まりの日が先の人と後見を一度に読む照会（`nest/gate/approve.py` の `W_LATER`）：二つの `MATCH … RETURN` を `UNION ALL` でつなぐ
  - 残りの数の条件（`W_COUNTS`）：`WHERE (r.since IS NULL OR r.since <= today) AND (r.until IS NULL OR r.until >= today)`
- 練習用の DB を通すとき（3 と同じ）、「確認の状況」の照会が返す列に `endedUndated` が、data-quality-agent の照会 2 に `gdEnded`・`gdUndated` が増えています。見るのは、例外なく流れることです
- 正典の版は変えていません（v0.18 のまま。`apply_schema.py --write` は、流し直さなくてよい見立てです）

## 6. （二）の一つ目の区切り（台帳 G-179。計画の 29〜34）を確かめる

0〜1 と同じ命令で流します（`git pull` の後）。クラウドでは 3329 合格・311 省略・ずれ 0 でした。**人が本物の窓で見るものは、この区切りにはありません**（人を選ぶ窓と交代の窓は、（二）の終わりに、一つの通しで 2 回にまとめます）。

- 足した DB を使う試験は `tests/test_handover_two_live.py`（3 本。まだ一度も流していない）。期待値を直したのは `tests/test_end_day_live.py` の 86〜87 行
- **本物の DB で初めて流す書き方が四つあります。** 落ちたら、試験の名前と、`E` で始まる行を教えてください
  - 残りの数の、禁忌・推奨ケアの条件（`nest/gate/approve.py` の `W_COUNTS`）：`COUNT { (c)-[:MUST_AVOID]->(n:NgAction {status: 'Active'}) WHERE n.validTo IS NULL OR n.validTo >= today }`
  - 続柄を一本だけ外す条件（`SET_RELATION_INACTIVE`）：`WHERE r.kind = $kind AND $record IN r.evidenceRecordIds AND coalesce(r.rank, -1) = coalesce($rank, -1)`
  - 並び順に足した条件（emergency-protocol・visit-prep・neo4j-support-db）：`ORDER BY CASE rt.kind … END, CASE WHEN rt.since IS NOT NULL AND rt.since > today THEN 1 ELSE 0 END, rt.rank`（neo4j-support-db は `RETURN` の後ろ）
  - 今のキーパーソンの数（data-quality-agent の照会 2）：`sum(CASE WHEN p IS NULL OR rt.since > today THEN 0 ELSE 1 END) AS keyPersons`
- 正典の版は変えていません（v0.18 のまま）
- 合流したら、claude.ai に入れ直すスキルは 4 本：emergency-protocol・visit-prep・neo4j-support-db・data-quality-agent。（二）の残りでもスキルを変えるので、（二）の終わりにまとめて入れ直してもかまいません

## 7. （二）の二つ目の区切り（台帳 G-180。計画の 35〜41）を確かめる

0〜1 と同じ命令で流します（`git pull` の後）。クラウドでは 3435 合格・320 省略・ずれ 0 でした。**人が本物の窓で見るものは、この区切りにもありません**（窓は、四つ目の後に一つの通しで 2 回）。合流もしません。

- 足した DB を使う試験は 8 本（まだ一度も流していない）：`tests/test_handover_two_live.py` の終わりの 1 本（一度終わって戻った人の線二本を、記録の取り消しで両方外す）、`tests/test_person_open_client_live.py` の 3 本（二人の本人に関係のある人を、一人ずつ承認・差し戻しする）、`tests/test_key_person_live.py` の 4 本（補足メモの一行から、新しい人がキーパーソンになる。同じ順位で期間の重なる人がいると止まる）
- **本物の DB で初めて流す書き方が六つあります。** 落ちたら、試験の名前と、`E` で始まる行を教えてください
  - 続柄を、本数を数えて外す（`nest/gate/approve.py` の `SET_RELATION_INACTIVE`）：`… AND coalesce(toString(r.since), '') = $since AND coalesce(toString(r.until), '') = $until WITH collect(r) AS found WHERE size(found) = $n UNWIND found AS r SET r.status = 'Inactive' RETURN count(r) AS n`
  - この本人への未確定の続柄と、ほかの本人への本数（`PERSON_SCOPE`）
  - 本人で絞る条件（`RELATIONS`・`RELATION_EVIDENCE`・`CHANGE_RELATIONS`）：`WHERE $code IS NULL OR c.displayCode = $code`
  - 端末の未確定の一覧（`scripts/review_proposals.py` の `PENDING`）：`n.status = 'Pending' OR (n:Person AND EXISTS { (n)-[:RELATED_TO {status: 'Pending'}]->(:Client) })`
  - 窓が、有効な人を対象として読む照会（`nest/gate/review_window.py` の `PERSON_NODE`）
  - 順位の重なり（`nest/gate/write.py` の `RANK_TAKEN`）：`(r.until IS NULL OR r.until >= date($from)) AND ($until IS NULL OR r.since IS NULL OR r.since <= date($until))`
- 正典の版は変えていません（v0.18 のまま）。`scripts/apply_schema.py --write` は要りません
- スキルは narrative-extractor を変えました（守ること 13）。入れ直しは、四つ目の後の合流のときにまとめて

## 8. 二つ目の区切りの直し（台帳 G-181。計画の 42〜46）を確かめる

0〜1 と同じ命令で流します（`git pull` の後）。クラウドでは 3484 合格・322 省略・ずれ 0 でした。人が本物の窓で見るものはありません。合流もしません。

- 足した DB を使う試験は 2 本（`tests/test_person_open_client_live.py` の終わり）。本物の DB で初めて流す書き方はありません
- 入口の点検を手で試すときの文は、`tests/test_key_person_memo_only.py` に並べました（止まる文と、通る文）。ほかに止まるべき文が通ったら、その文を教えてください
- 正典の版は変えていません（v0.18 のまま）。SEMANTICS に表を一つ足しました（同じ人を指すとみなす語の組）。`scripts/apply_schema.py --write` は要りません

## 9. 三つ目の区切り（台帳 G-182。計画の 47〜52）を確かめる

0〜1 と同じ命令で流します（`git pull` の後）。クラウドでは 3630 合格・328 省略・ずれ 0 でした。人が本物の窓で見るものは、今回はありません（人を選ぶ窓は、四つ目の交代の窓と一緒に見ます）。合流もしません。

- 足した DB を使う試験は 6 本（`tests/test_existing_person_live.py`）。窓は偽物で、本物の窓は出ません
  - 窓で選んだ人に続柄が未確定で入り、承認で有効になる
  - 同じ続柄を二度は足せない
  - 未確定の人は件数だけ、終わった人は「終了」、続柄が無効の人は出ない
  - 既にある記録を根拠にするキーパーソンは、補足メモの一行だけの記録のときだけ
  - 名前のある架空の人 20 人から 20 番目を選べる
  - 新しい人の続柄と関わりを、既にある記録を根拠に足す
- **本物の DB で初めて流す照会の文**（落ちたら、試験の名前と例外の一行目を教えてください）
  1. `nest/gate/person_choice.py` の `PEOPLE`（人の一覧。登録の日を日本時間の日付にする書き方を含む）
  2. `nest/gate/proposal.py` の `HELD_RELATION`（指した記録の状態と確度を読む）
  3. `nest/gate/write.py` の `RELATION_RECORD_NOW`・`SAME_RELATION`・`SAME_INVOLVEMENT`（`EXISTS { … }` を含む）
  4. data-quality-agent の照会 12（有効な人の、未確定の続柄の件数）
- 正典の版は変えていません（v0.18 のまま）。SEMANTICS の文を直しました。`scripts/apply_schema.py --write` は要りません
- 手で試すとき：直し 1・2 の文は `tests/test_key_person_memo_only.py` の終わりに並べました。止まるべき文が通ったら、その文を教えてください
