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

## 10. 四つ目の区切りの前半（交代の承認まで。台帳 G-183。計画の 53〜58）を確かめる

0〜1 と同じ命令で流します（`git pull` の後）。クラウドでは 3766 合格・345 省略・ずれ 0 でした。合流はしません。

### 10-1. 自動の確かめ

- 足した DB を使う試験は 17 本（`tests/test_handover_live.py`）。窓は偽物で、本物の窓は出ません
  - 先の日付の交代：前日・当日・翌日に、緊急時の照会に出るキーパーソンが 0 人にならない（本人を三人作る）
  - 一組の未確定の続柄を、人を対象にして承認・差し戻ししようとすると止まる
  - 同じ続柄に、二つ目の未確定の交代・終わりの案は止まる
  - 2 番目の人が 1 番目になる交代、一度終わった人が戻る交代
  - 次の人が新しい人（根拠の記録が未確定なら止まる。承認で人と続柄も有効になる。監査の記録は一件）
  - 差し戻し（既にいる人・新しい人）、終わりだけの案（二通り）
  - 承認の直前に、前の線が変わっていた・順位が期間で重なった：何も書かない
  - 承認済みの交代の根拠の記録は、まだ取り消せない
  - 端末の show、名前のある架空の人 20 人
- **本物の DB で初めて流す照会の文**（落ちたら、試験の名前と例外の一行目を教えてください）
  1. `nest/gate/proposal.py` の `HANDOVER_PREVIOUS`（前の人を順位で読む）
  2. `nest/gate/write.py` の `PREVIOUS_LINES`・`PENDING_HANDOVERS`・`SUCCESSOR_NOW`、`RANK_TAKEN`（`$skip` を足した）
  3. `nest/gate/approve.py` の `HANDOVER`・`HANDOVER_PERSON`・`HANDOVER_LINES`・`HANDOVER_TAKEN`・`HANDOVER_HOLDS`（`payload CONTAINS`）
  4. `nest/gate/approve.py` の `SET_LINE_UNTIL`・`SET_NEXT_LINE`・`SET_NEXT_PERSON`・`SET_NEXT_OTHER_LINES`（書き込み）
- 正典の版は v0.18 のままですが、**`TARGETS` の終点に `Person` を足しました。** 練習用の DB に当て直すものがあるかは、`uv run python scripts/apply_schema.py`（`--write` なし）で見てください。変わる文が 0 なら、当て直しは要りません
- 試験は日本の日付の「今日」を使います。0 時ごろに流すと、境目の試験が落ちることがあります

### 10-2. 人が窓で見る（一つの通しで 2 回）

使うのは練習用の DB（試走。37687）と、名前のある架空の人だけです。

**準備**（窓は出しません。河原さんの側の Claude が流せます）

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-personal neo4j-resource
uv run python scripts/load_fictional_people.py --staff STF-…     # 職員の ID は、いつも使っているもの
```

- 出るもの：本人の仮名（C-……）、「記録 1 件、続柄のある人 20 人」、補足メモの例の一行（日付は今日）
- 架空の印の無い DB・実データの印のある DB では、何も書かずに止まります
- 流すたびに新しい架空の本人ができます。消す処理はありません
- Claude Desktop を開き直します（受付の道具の説明が新しくなるため）。claude.ai のスキルは入れ直しません（合流の後にまとめて）

**窓 1：人を選ぶ窓（20 人。同じ「親」が二人）**

1. Claude Desktop で、次のように頼みます（〈 〉は置き換える）。スキルは古いままなので、案の形をそのまま渡します

   ```text
   C-〈仮名〉 に、次の案を submit_proposal で出してください。original は下の四行です。返事に人を選ぶ印が返ったら、続けて choose_person を呼んでください。

   original:
   架空の補足メモ（例）
   〈今日の日付。2027-01-02 の形〉
   キーパーソンの交代：母から父へ（順位 1、〈今日。2027年1月2日 の形〉から）【確認済み】

   proposal:
   {"documentKind": "OwnCaseRecord",
    "facts": [{"quote": "キーパーソンの交代：母から父へ（順位 1、〈同じ日付〉から）", "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}],
    "changes": [{"kind": "Handover", "quote": "キーパーソンの交代：母から父へ（順位 1、〈同じ日付〉から）"}]}
   ```

2. **窓を読みます。** 見ること：
   - 一覧に 20 人が出て、名前・かな・続柄・登録の日で見分けられるか。長さは読めるか
   - 窓の上に、補足メモの呼び方（父）と「交代の次の人」と分かる文が出ているか
   - 「架空 秋夫（かくう あきお）」（親）を選ぶと、確かめの窓に「同じ「親」の人が、ほかに 1 人います。名前で確かめてください。」が出るか。読めるか
3. 「書き込む」を押します。返事に、名前が出ていないこと、交代の案の ID（CHP-…）が返ることを見ます

**間の準備**（窓を使わないため、端末で）

```bash
uv run python scripts/review_proposals.py list --code C-〈仮名〉          # 補足メモの記録（REC-…）と交代の案（CHP-…）が未確定で出る
uv run python scripts/review_proposals.py approve --staff STF-… --id REC-…   # 補足メモの記録を先に承認する
uv run python scripts/review_proposals.py show --id CHP-…                    # 端末では、前の人・次の人が ID で出る（名前は出ない）
```

**窓 2：交代の窓**

4. Claude に「C-〈仮名〉 の CHP-… を確かめる」と頼みます。**窓を読みます。** 見ること：
   - 頭の行「交代の案（キーパーソン・順位 1）」
   - 前の人（架空 冬子）・次の人（架空 秋夫）が名前で出ているか
   - 「前の人の終わりの日：〈昨日〉（この日までは続く。翌日から終了）」「次の人の始まりの日：〈今日〉」
   - 「承認すると、今日（〈今日〉）の緊急時には：次の人が出る（前の人は終了し、出ない）」
   - 補足メモの一行（根拠の引用）が読めるか
5. 「承認する」を押します。返事に、名前と日付が出ていないことを見ます
6. 緊急時の照会（`emergency-protocol` の照会 1）で、C-〈仮名〉 のキーパーソンが、順位 1 は次の人、順位 2 は前からの人（姉）で、0 人になっていないことを見ます

**試してもよいこと**（窓は出ません）

- 交代の案が未確定の間に、端末で次の人を承認しようとする：`review_proposals.py approve --staff STF-… --id PER-… --code C-〈仮名〉` が止まり、交代の案から決めるよう案内が出る
- 同じ順位にもう一度、交代の案を出す：未確定の案があると止まる

**終わったら**

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
```

窓で見ないこと（自動の試験で確かめます）：新しい人が次の人になる交代、終わりだけの案、先の日付の交代の行、2 番目の人が 1 番目になるときの一行、呼び方と合わないときの一行、差し戻し。

知らせていただきたいこと：全試験の結果（件数）、初めて流す照会の文で落ちたもの、窓 1・窓 2 で見たこと（読みにくい所を含む）、計画の 55（違えた所）と 56（Claude が決めた所 (a)〜(m)）の可否。

## 11. 四つ目の区切りの後半（交代の取り消しと直し。台帳 G-184。計画の 59〜64）を確かめる

交代の取り消し、同じ補足メモの記録での出し直し、人の監査の記録、新しい人の引用の行を足しました。**本物の窓は、ここで一つの通しにまとめます**（10-2 の通しは、この 11-2 に置き換えます）。

### 11-1. 自動の確かめ

```bash
git fetch origin claude/project-thread-5qoxhx && git checkout claude/project-thread-5qoxhx && git pull
docker ps                                   # 前の DB が動いていないこと
uv run python scripts/check_drift.py        # ずれ 0 件
uv run pytest -q                            # DB を使わない試験（クラウドでは 3840 合格・350 省略）
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test
```

- DB を使う試験は `tests/test_handover_live.py` が 22 本になりました（6 本を足し、「まだ取り消せない」の 1 本を外した）。窓は偽物で、本物の窓は出ません
  - 根拠の記録を取り消す／交代の案を取り消す：どちらでも前の人が戻り、次の人のキーパーソンの線が外れ、人と姉の続柄は残る。緊急時の照会が 0 人にならない
  - 母→姉→兄：初めの交代の取り消しは止まり（後の案の ID が出る）、後の案から順に取り消すと通る
  - 前の人の線が既に外れているとき：戻さず、「前の人は戻らない。キーパーソンがいなくなる」が窓と返事に出る
  - 終わりだけの案の取り消し：終わりの日が空に戻る
  - 次の人を選び間違える → 差し戻す → 同じ原文は二重登録で止まり案内が出る → 補足メモの記録を根拠に、正しい人を選んで出し直す → 承認まで
  - 前からの 2 本の期待値を変えた：次の人が新しい人の承認・差し戻しで、監査の記録が案と人の二件（同じ依頼の番号）。窓に、新しい人の続柄の根拠の引用の行
- **本物の DB で初めて流す照会の文**（落ちたら、試験の名前と例外の一行目を教えてください）
  1. `nest/gate/approve.py` の `W_HANDOVERS`（承認済みの交代の案を読む）
  2. `nest/gate/approve.py` の `SET_HANDOVER_PREV_BACK`（`toString(r.until) = $until` で一本を選び、終わりの日を空に戻す）と `SET_HANDOVER_NEXT_OFF`（次の人の線を外す）
  3. `nest/gate/approve.py` の `HANDOVER_NEXT_QUOTES`（新しい人の続柄の根拠の引用）
  4. `nest/gate/proposal.py` の `HELD_RELATION` と `nest/gate/write.py` の `RELATION_RECORD_NOW`（前からある文。交代の案から呼ぶのは初めて）
- 正典の版は v0.18 のままで、構造は変えていません。練習用の DB に当て直すものはありません

### 11-2. 人が窓で見る（一つの通し。窓は三つ）

使うのは練習用の DB（試走。37687）と、名前のある架空の人だけです。準備・窓 1・間の準備・窓 2 は、10-2 と同じです（準備の `load_fictional_people.py` から、窓 2 の手順 5「承認する」と手順 6 の緊急時の照会まで）。続けて、次を行います。

**窓 3：取り消しの窓**

7. Claude に、次のように頼みます（スキルは古いままなので、案の形をそのまま渡します）

   ```text
   C-〈仮名〉 に、次の案を submit_proposal で出してください。original は空です。
   {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": "CHP-〈窓 2 で承認した交代の案〉"}]}
   ```

8. Claude に「C-〈仮名〉 の CHP-〈取り消しの案〉 を確かめる」と頼みます。**窓を読みます。** 見ること：
   - 頭の行「取り消しの案（承認済みの交代の案）」と、「承認すると：この交代の案は、無かったことになる。」
   - 前の人（架空 冬子）の行に「終わりの日（〈昨日〉）を空に戻す（また、順位 1 のキーパーソンになる）」
   - 次の人（架空 秋夫）の行に「キーパーソン（順位 1）の続柄を外す（人と、ほかの続柄は残る）」
   - 「承認すると、今日（〈今日〉）の緊急時には：前の人が出る（次の人は外れ、出ない）」
   - 読みにくい所、行の順が分かりにくい所
9. 「承認する」を押し、理由の窓に「次の人を取り違えた（架空の確かめ）」と打って「取り消す」を押します。返事に、名前・日付・理由が出ていないこと、前の人と次の人が ID で返ることを見ます
10. 緊急時の照会（`emergency-protocol` の照会 1）で、順位 1 が前の人（母）に戻り、順位 2 の人（姉）がそのままで、0 人になっていないことを見ます

**試してもよいこと**（窓が増えます。自動の試験でも確かめています）

- 出し直し：取り消した後、補足メモの記録（REC-…。有効のまま残っています）を根拠に、もう一度交代の案を出す。**同じ日付では、逆向きの交代（父から母へ）では戻せません。** 同じ向き（母から父へ）の出し直しは、通る見立てです（差し戻しの後の出し直しは自動の試験にあります。取り消しの後の出し直しは、試験にありません。止まったら、止まった文を教えてください）

  ```text
  C-〈仮名〉 に、次の案を submit_proposal で出してください。original は空です。返事に人を選ぶ印が返ったら、続けて choose_person を呼んでください。
  {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Handover", "evidenceRecordId": "REC-〈補足メモの記録〉"}]}
  ```

- 同じ原文（四行）でもう一度出す：「二重登録」で止まり、`errors` に、記録の ID と出し直し方の一行が出る
- 端末：`uv run python scripts/review_proposals.py show --id CHP-〈取り消しの案〉` で、前の人・次の人が ID で出る（名前は出ない）

**終わったら**

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
```

窓で見ないこと（自動の試験で確かめます）：新しい人が次の人になる交代と、その引用の行、後の案があって止まる取り消し、前の人が戻らない取り消し、記録の取り消しで交代の案が一緒に外れる窓。

知らせていただきたいこと：全試験の結果（件数）、初めて流す照会の文で落ちたもの、窓 1〜3 で見たこと（読みにくい所を含む）、計画の 61（違えた所）と 62（Claude が決めた所 (a)〜(j) と、足したい所の四行）の可否。

## 12. a605112 への直し三つ（台帳 G-185。計画の 65）を確かめる

```bash
git pull
uv run python scripts/check_drift.py        # ずれ 0 件
uv run pytest -q                            # クラウドでは 3859 合格・351 省略
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test
```

- 前に落ちた 1 本（`test_a_new_person_becomes_the_next_and_is_approved_with_the_handover`）は、期待を直しました
- 足した DB を使う試験は 1 本：`test_withdrawing_an_end_while_another_holds_the_rank_says_two_and_does_not_stop`（母の終わりの案を承認 → 姉を順位 1 に → 終わりの案を取り消す。止まらず、窓に「戻すと、順位 1 のキーパーソンが二人になる」、返事に人数 2）
- **本物の DB で初めて流す照会の文**：`nest/gate/approve.py` の `W_HANDOVER_OTHERS`（同じ順位の、ほかの人の有効な続柄を読む。取り消しの窓を開くたびに流れます）
- 窓の通し（11-2）は変わりません。窓 3 に「戻すと、…二人になる」の行が出るのは、同じ順位にほかの有効な人がいるときだけです（11-2 の通しでは出ません）
