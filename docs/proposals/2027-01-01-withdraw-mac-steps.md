# 取り消しを Mac で確かめる手順（2027-01-01）

取り消し（そもそも事実でなかった禁忌・推奨ケア・記録と、誤って承認した失効の案を外す。正典 v0.17。台帳 G-170）を、河原さんの Mac で確かめる手順です。計画は `docs/proposals/2027-01-01-withdraw-plan.md`。
使うのは架空の事例だけです。**人が本物の窓で見るのは、案一件の通しの 1 回です**（理由の窓で一度やめ、もう一度で承認する）。

## 0. 先にすること

```bash
cd ~/Dev-Work/project/nest-support
git fetch origin claude/project-thread-5qoxhx && git checkout claude/project-thread-5qoxhx && git pull
docker ps        # 前の DB が動いていないこと
```

## 1. 自動の確かめ

**正典の版を上げた後なので、練習用の DB に正典を当て直します**（v0.17 は新しいラベルも制約も足していませんが、版を上げた後は必ず流す決まりです。台帳 G-168）：

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d
uv run python scripts/apply_schema.py            # 流す文を見る
uv run python scripts/apply_schema.py --write    # 個人の側（37687）に当てる。何度流しても同じ
```

```bash
uv run python scripts/check_drift.py                       # ずれ 0 件
uv run pytest -q                                           # DB を使わない試験
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test          # 試験用の DB を起こす
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q        # DB を使う試験（36687 だけ）
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test
```

- 取り消しの DB を使う試験は `tests/test_withdraw_live.py`（15 本。クラウドでは流せていない）。落ちたら、試験の名前と理由の行を知らせてください
- **dbee78a を Mac で流した結果（河原さん。2027-01-01）**：3289 合格・10 件失敗・ずれ 0。失敗は試験の側の二種類で、次の commit で直した（補助の関数が、窓で「承認する」を選んだ返事の `ok` を真と見ていた／スキルの照会 9 の見出しと照会の間に説明を足したので、試験が照会を見つけられなかった）。練習用の DB の 500 人をスキルの照会に 6005 回通して例外 0
- **次の commit で足した DB を使う試験（5 本。まだ一度も流していない）**：記録と一緒に、続柄・推奨ケア・確認の記録・承認済みの失効の案が外れて、失効の対象が有効に戻る／二回の失効を両方の順で取り消す（後の案を先に取り消すと、過ぎた日に戻って失効に変わる）／同じ書面の記録が 26 件のときの残りの件数／取り消しの案に根拠の記録を結べない
- **本物の DB でまだ流していない文**（特に見たい所）：
  - 一緒に外れるものを読む照会（`nest/gate/approve.py` の `W_CHANGE`〜`W_REVIEW_COUNTS`、`SET_INACTIVE`・`SET_RELATION_INACTIVE`・`SET_VALID_TO_AGAIN`）
  - 端末の `list --withdrawn` の照会（`scripts/review_proposals.py` の `WITHDRAWN`・`WITHDRAWN_FOR`）
  - スキルの「確認の状況と、取り消した数」の照会（6 本に同じ形）と、`data-quality-agent` の照会 2・10
- 前からある DB を使う試験のうち、形を直したもの：`tests/test_skill_results_live.py` の照会 9、`tests/test_skill_current_relations_live.py` の onboarding-wizard

**練習用の DB（37687）の本人を、直したスキルの照会に全部通す**（読むだけ。件数だけが出ます）：

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d
uv run python - <<'PY'
from nest import connections, mcp_guard
from tests.test_withdraw_skills import READERS, _personal
P = {"days": 30, "minTimes": 2, "situation": "", "limit": 5, "id": "NGA-01HZZZZZZZZZZZZZZZZZZZZZZZ"}
with connections.driver("personal") as d:
    codes = [r["code"] for r in mcp_guard.run_read(d, "MATCH (c:Client) WHERE c.status = 'Active' RETURN c.displayCode AS code", {}, personal=True)]
    ran = stopped = 0
    for skill in READERS:
        for _, q in _personal(skill):
            if not any(w in q for w in ("Inactivate", "EVIDENCED_BY", "CONTRADICTS")):
                continue
            for code in (codes if "$code" in q else [None]):
                try:
                    mcp_guard.run_read(d, q, {k: v for k, v in dict(P, code=code).items() if "$" + k in q}, personal=True)
                    ran += 1
                except Exception as e:
                    stopped += 1
                    print(skill, type(e).__name__, str(e)[:120], "｜", q[:60])
                    break
    gone = mcp_guard.run_read(d, "MATCH (n {status: 'Inactive'}) RETURN count(n) AS n", {}, personal=True)
    print("本人 %d 人、照会 %d 回、例外 %d。状態が無効（Inactive）のもの：%d 件" % (len(codes), ran, stopped, gone[0]["n"]))
PY
```

例外が出たら、出た行（スキルの名前・理由・照会の文の初め）を知らせてください。

## 2. 人が窓で見る（1 回）：記録を取り消す

スキルはここでは入れ直しません（合流の後に、8 本まとめて入れ直します）。そのため、案は Claude が受付の道具に直接出し、表示は照会の結果で確かめます。

**準備**（架空の本人に、取り違えた想定の記録と禁忌を入れる）

1. 架空の本人（仮名 C-……）を一人選びます。`docs/fixtures/kakuu_withdraw_original.txt` を Claude に渡し、`docs/fixtures/kakuu_withdraw_first_proposal.json` の中身（`_fictional` の行を外したもの）を `submit_proposal` に出すよう頼みます
2. 返った ID のうち、記録（`REC-…`。二件）と禁忌（`NGA-…`）を控えます。記録二件を窓で承認し、続けて禁忌を承認します（今までと同じ窓）
3. Claude に緊急時の照会（`emergency-protocol` の照会 1）を頼み、「そばを食べさせる」が禁忌に出ることを見ます

**取り消し**

4. Claude に「C-…… の記録 REC-…（一件目。そばの話）は、別の人の話を取り違えて入れたので、取り消しの案を出して」と頼みます。Claude が `submit_proposal` に出す案は `docs/fixtures/kakuu_withdraw_proposal.json` の形です（種類と ID だけ。原文は空）。返事に `CHP-…` が返ります。**この時点では何も変わりません**
5. Claude に「C-…… の CHP-… を確かめる」と頼みます。**窓を読みます。**見ること：
   - 「取り消す記録」に、引用（そばの話）が出る
   - 「一緒に取り消すもの」に、禁忌「そばを食べさせる」（生命に関わる）が出る
   - 「残すもの」に「同じ書面から入った、ほかの有効・未確定の記録：1 件」の行が出る（受付は、自分の記録にも原文の指紋 `documentHash` を付ける。手本の記録は二件なので、残りは 1 件）。出ない・件数が違うときは知らせてください
   - 「取り消すと」の行が読める（有効な禁忌が 0 件になる本人なら「この後、有効な禁忌は 0 件になる。禁忌は「未確認」と出る。」）
   - ボタンが「やめる」「差し戻す」「承認する」の三つで、Return キーでは「やめる」になる
6. 「承認する」を押します。**Claude の返事に「まだ何も変わっていない」と「理由を打つ窓が出る」とあること**を見ます
7. 理由を打つ窓が出ます。**一度目は「やめる」を押します。**Claude の返事に、何も変えていないとあること、Claude が理由を尋ねてこないことを見ます
8. もう一度 Claude に「C-…… の CHP-… を確かめる」と頼み、窓で「承認する」→ 理由の窓に「別の人の話を取り違えた（架空の確かめ）」と打って「取り消す」を押します
9. 見ること：
   - Claude の返事に、取り消したもの（記録と禁忌の ID）が出て、**理由の文・引用・事実の文が無い**
   - Claude に緊急時の照会を頼むと、「そばを食べさせる」が**出ない**。照会 3 の `NgAction` の行が `withdrawn: 1`・`confirmed: false`
   - Claude に `read_quote` で取り消した記録（`REC-…`）を読ませると、引用が返らず、状態（`Inactive`）だけが返る
   - 二件目の記録（大きな音の話）は有効のまま残っている。Claude の返事に、同じ書面から入ったほかの記録として、その ID が 1 件（有効）出て、Claude が「残りも取り消しますか」と尋ねる
10. 端末で、理由と中身が読めることを見ます（管理者だけが読めます）：

    ```bash
    uv run python scripts/review_proposals.py list --withdrawn          # 取り消したものと、理由
    uv run python scripts/review_proposals.py show --id NGA-…           # 取り消した禁忌の中身（出し直しのため）
    ```

11. 理由が記録の類に残っていないことを、文字で探します（0 行のはずです）：

    ```bash
    grep -rl "取り違えた（架空の確かめ）" ~/Library/Logs/Claude/ 2>/dev/null | wc -l
    ```

12. 片づけ：入れた架空の記録は、練習用の DB に残してかまいません（架空の印のある DB です）

## 3. 終わり

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
```

知らせていただきたいこと：全試験の結果（件数）、1 の照会の一行、2 の窓で見たこと（読みにくい所を含む）、11 の行数。
