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

- 足した DB を使う試験は `tests/test_add_facts_live.py`（17 本。うち 12 本は a552407 を Mac で流して 11 本が通り、1 本は試験の側を直した。足した 5 本はまだ一度も流していない）。落ちたら、試験の名前と理由の行を知らせてください
- 前からある DB を使う試験のうち、準備を直したもの：`tests/test_gate_write_live.py` の `test_linking_an_existing_ng_action_is_a_separate_human_step`（河原さんの可。2027-01-01 19:44）。新しい記録を本人に結ぶ直し（台帳 G-174）で、`tests/test_gate_approve_live.py`（3 か所）・`tests/test_gate_write_live.py`（2 か所）・`tests/test_mcp_read_live.py`（1 か所）の準備に `ABOUT` を足した
- **本物の DB でまだ流していない文**（特に見たい所）：
  - ゲートの、同じ内容を探す照会と、前に取り消した・差し戻した同じ内容を読む照会（`nest/gate/write.py` の `SAME_FACTS`・`FACT_TWINS`）
  - 根拠を後から結ぶ前の照会（同じファイルの `LINK_NOW`）
  - 受付の、根拠の記録を読む照会（`nest/gate/proposal.py` の `HELD_EVIDENCE`）
  - `data-quality-agent` の照会 11（二本。a552407 で Mac で流し済み）
  - **根拠の記録がどう終わったかを読む所**（`nest/gate/approve.py` の `QUOTES`・`EVIDENCE`・`RELATIONS`・`RELATION_EVIDENCE` に足した `ended` の列。取り消し・差し戻しの記録の種類だけを読む。理由は読まない）。ここが通らないと、承認の窓と端末の show が全部落ちるので、最初に見てください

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

## 2. 人が窓で見る（窓（1 回））：危険度が下がる案

ふつうに禁忌を足す窓は、自動の試験で確かめます。人が見るのは、**危険度が下がる案の窓**です（重い禁忌がある所へ、同じ禁忌が軽い危険度で出たとき、窓の文が読めるか。2027-01-01 河原さん。台帳 G-174）。
スキルはここでは入れ直しません（合流の後に、まとめて入れ直します）。案は Claude が受付の道具に直接出します。

**準備**（窓は出しません）

1. 取り消しの確かめ（`docs/proposals/2027-01-01-withdraw-mac-steps.md` の 2）で使った架空の本人には、二件目の記録（「大きな音がすると耳をふさいで動けなくなる」）が有効のまま残っています。その記録の ID（`REC-…`）を控えます。残っていなければ、`docs/fixtures/kakuu_withdraw_original.txt` と `kakuu_withdraw_first_proposal.json` を入れ直して、記録を承認します
2. Claude に「C-…… の記録 REC-… を根拠に、`docs/fixtures/kakuu_add_fact_proposal.json` の形で禁忌を足して。原文は空で」と頼みます（`evidenceRecordId` を控えた ID に書き換え、`_fictional` の行を外したもの。危険度は「パニックを招く」）。返った禁忌の ID（`NGA-…`）を控えます
3. その禁忌を、端末で承認します（窓を使わないため）：

   ```bash
   uv run python scripts/review_proposals.py show --id NGA-…
   uv run python scripts/review_proposals.py approve --staff STF-… --id NGA-…
   ```

**危険度が下がる案**

4. Claude に、同じ案を、危険度だけ「不快・ストレス」（`"riskLevel": "Discomfort"`）に変えて出すよう頼みます。見ること（返事）：止まらずに入り、注意に「危険度が下がる」「今の危険度が正しければ、この案を差し戻す」とある。**「古いほうを取り消す」とは書かれていない**
5. Claude に「C-…… の NGA-…（新しいほう）を確かめる」と頼みます。**窓を読みます。** 見ること：
   - 「危険度が下がる：パニックを招く → 不快・ストレス（同じ記録を根拠に、同じ禁忌が有効：NGA-…）」の行が読める
   - その下に「今の危険度が正しければ、この案を差し戻す」とある。「古いほうを取り消す」の行は**無い**
   - ボタンが「やめる」「差し戻す」「承認する」の三つ
6. 「差し戻す」を押し、理由の窓に「今の危険度が正しい（架空の確かめ）」と打ちます。緊急時の照会（`emergency-protocol` の照会 1）に、「パニックを招く」の禁忌が有効のまま出ていることを見ます
7. 端末の日時が日本時間で出ることを見ます：

   ```bash
   uv run python scripts/review_proposals.py list                 # 「2027-01-01 19:20（日本時間）」の形
   uv run python scripts/review_proposals.py list --rejected
   ```

8. 片づけ：入れた架空の禁忌は、練習用の DB に残してかまいません

窓で見ないこと（自動の試験で確かめます）：ふつうに禁忌を足す窓、危険度が上がる案の窓と古いほうの取り消し、古いほうが未確定のときの「差し戻す」の案内、一つの案の中の二重、取り消した記録の「取り消し済み」の表示、前に取り消した同じ内容の行。

## 3. 終わり

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
```

知らせていただきたいこと：全試験の結果（件数）、2 の窓で見たこと（読みにくい所を含む）。
