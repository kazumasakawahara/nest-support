# 「事実だけを足す」を Mac で確かめる手順（2027-01-01）

承認済みの記録を根拠に、書き漏らした事実（禁忌など）を後から足す形（SEMANTICS SEM-ADD-01。台帳 G-173）を、河原さんの Mac で確かめる手順です。計画は `docs/proposals/2027-01-01-add-facts-plan.md`（決定と直しは 14 から）。
使うのは架空の事例だけです。**人が本物の窓で見るのは 1 回です。** 正典の版は上げていないので、`apply_schema.py` は要りません。

## 0. 先にすること

```bash
cd ~/Dev-Work/project/nest-support
git fetch origin claude/project-thread-5qoxhx && git checkout claude/project-thread-5qoxhx && git pull
docker ps        # 前の DB が動いていないこと
```

## 1. 自動の確かめ

```bash
uv run python scripts/check_drift.py                       # ずれ 0 件
uv run pytest -q                                           # DB を使わない試験
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test          # 試験用の DB を起こす
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q        # DB を使う試験（36687 だけ）
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test
```

- 足した DB を使う試験は `tests/test_add_facts_live.py`（12 本。クラウドでは一度も流せていない）。落ちたら、試験の名前と理由の行を知らせてください
- 前からある DB を使う試験のうち、準備を直したもの：`tests/test_gate_write_live.py` の `test_linking_an_existing_ng_action_is_a_separate_human_step`（河原さんの可。2027-01-01 19:44）
- **本物の DB でまだ流していない文**（特に見たい所）：
  - ゲートの、同じ内容を探す照会と、前に取り消した・差し戻した同じ内容を読む照会（`nest/gate/write.py` の `SAME_FACTS`・`FACT_TWINS`）
  - 根拠を後から結ぶ前の照会（同じファイルの `LINK_NOW`）
  - 受付の、根拠の記録を読む照会（`nest/gate/proposal.py` の `HELD_EVIDENCE`）
  - `data-quality-agent` の照会 11（二本）

**練習用の DB（37687）で、照会 11 を流す**（読むだけ。件数だけが出ます。河原さんが数えた「本人に結ばれていない記録 84 件（有効 14・未確定 70）」と合うかを見ます）：

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d
uv run python - <<'PY'
from nest import connections, mcp_guard
from tests.test_expire_live import _skill_queries
with connections.driver("personal") as d:
    for q in _skill_queries("data-quality-agent"):
        if "WithoutPerson" in q:
            print(mcp_guard.run_read(d, q, {}, personal=True))
PY
```

## 2. 人が窓で見る（窓（1 回））：承認済みの記録に、禁忌を足す

スキルはここでは入れ直しません（合流の後に、まとめて入れ直します）。案は Claude が受付の道具に直接出します。

1. 取り消しの確かめ（`docs/proposals/2027-01-01-withdraw-mac-steps.md` の 2）で使った架空の本人には、二件目の記録（「大きな音がすると耳をふさいで動けなくなる」）が有効のまま残っています。その記録の ID（`REC-…`）を控えます。残っていなければ、`docs/fixtures/kakuu_withdraw_original.txt` と `kakuu_withdraw_first_proposal.json` を入れ直して、記録を承認します
   - 提供元の行も見たいときは、代わりに、承認済みの書面の記録（他の機関からの書面）を一件選び、その引用の中の文字で禁忌を足すよう Claude に頼みます
2. Claude に「C-…… の記録 REC-… を根拠に、`docs/fixtures/kakuu_add_fact_proposal.json` の形で禁忌を足して。原文は空で」と頼みます（`evidenceRecordId` を控えた ID に書き換え、`_fictional` の行を外したもの）
3. 見ること（返事）：禁忌の ID（`NGA-…`）が一件返る。事実の文・引用が返事に無い。機関を選ぶ窓は出ない
4. Claude に緊急時の照会（`emergency-protocol` の照会 1）を頼み、「大きな音を立てる」が**未確定**として出ることを見ます
5. Claude に「C-…… の NGA-… を確かめる」と頼みます。**窓を読みます。** 見ること：
   - 事実の文（大きな音を立てる／パニックを招く）、根拠の記録の引用（全部）、確度と情報源（伝聞／家族・親族）、出どころ
   - ボタンが「やめる」「差し戻す」「承認する」の三つ
6. 「承認する」を押します。緊急時の照会に、有効な禁忌として出ることを見ます
7. 同じ案をもう一度出すよう Claude に頼み、**止まること**（「同じ記録を根拠に、同じ内容の禁忌が既に…」と ID）を見ます
8. 端末の日時が日本時間で出ることを見ます：

   ```bash
   uv run python scripts/review_proposals.py list                 # 「2027-01-01 19:20（日本時間）」の形
   uv run python scripts/review_proposals.py list --withdrawn
   ```

9. 片づけ：入れた架空の禁忌は、練習用の DB に残してかまいません

窓で見ないこと（自動の試験で確かめます）：危険度の違う禁忌を足して古いほうを取り消す流れ、前に取り消した同じ内容の行。時間があれば、7 の後に、危険度だけを `LifeThreatening` に変えた同じ案を出し、注意つきで通ること、窓に「危険度の違う同じ禁忌が有効：今の危険度」の行が出ることを見られます（窓は 2 回になります）。

## 3. 終わり

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
```

知らせていただきたいこと：全試験の結果（件数）、1 の照会 11 の件数、2 の窓で見たこと（読みにくい所を含む）。
