# 失効を Mac で確かめる手順（2027-01-01）

失効（禁忌・推奨ケアに終わりの日を書く案。正典 v0.16。台帳 G-167）を、河原さんの Mac で確かめる手順です。計画は `docs/proposals/2027-01-01-expire-plan.md` の 7・8。
使うのは架空の事例だけです。人が本物の窓で見るのは 2 回です。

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

- 失効の DB を使う試験は `tests/test_expire_live.py`（14 本。クラウドでは流せていない）。落ちたら、試験の名前と理由の行を知らせてください
- 特に見たい所：承認の照会の文（`nest/gate/approve.py` の `CHANGE_TARGET`）と、スキルの照会の文は、本物の DB でまだ流していません

**練習用の DB（37687）の禁忌・推奨ケアを、直したスキルの照会に全部通す**（読むだけ。件数だけが出ます）：

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d
uv run python - <<'PY'
from nest import connections, mcp_guard
from tests.test_expire_skills import READERS, _fact_queries
P = {"days": 30, "minTimes": 2, "situation": ""}
with connections.driver("personal") as d:
    codes = [r["code"] for r in mcp_guard.run_read(d, "MATCH (c:Client) WHERE c.status = 'Active' RETURN c.displayCode AS code", {}, personal=True)]
    ran = 0
    for skill in READERS:
        for _, q, _ in _fact_queries(skill):
            for code in (codes if "$code" in q else [None]):
                mcp_guard.run_read(d, q, {k: v for k, v in dict(P, code=code).items() if "$" + k in q}, personal=True)
                ran += 1
    ends = mcp_guard.run_read(d, "MATCH (n) WHERE (n:NgAction OR n:CarePreference) AND n.validTo IS NOT NULL RETURN count(n) AS n", {}, personal=True)
    print("本人 %d 人、照会 %d 回、例外 0。終わりの日が入っている禁忌・推奨ケア：%d 件" % (len(codes), ran, ends[0]["n"]))
PY
```

例外が出たら、出た行（照会の文の初めと理由）を知らせてください。

## 2. 人が窓で見る 1：失効の案を承認し、緊急時の表示を見る

先に、このブランチの `claude-skills/` の `narrative-extractor`・`emergency-protocol`・`neo4j-support-db` を claude.ai に入れ直します（合流の後に、残りの 5 本と一緒にもう一度入れ直します）。Claude Desktop を起動し直します。

1. Claude に「C-……（架空の本人）の禁忌」と頼み、有効な禁忌を一つ選びます（ID は `NGA-…`）
2. Claude に、次の補足メモを貼って頼みます（日付は、今日より前の日にします。例は 2026-12-20）：

   ```text
   補足メモ（架空。2027年1月1日　記録者：河原）
   母によると、卵の制限は2026年12月20日までで終わった。【伝聞】
   ```

   「C-…… の禁忌 NGA-… を、この補足メモを根拠に失効にする案を出して」
3. Claude が、仮名・対象の事実の文・終わりの日を復唱することを見ます。「はい」と答えます
4. 返事に、記録（`REC-…`）と失効の案（`CHP-…`）の ID が出ます。返事に、事実の文・引用・日付が無いことを見ます
5. 「C-…… の REC-… を確かめる」→ 窓で承認します
6. 「C-…… の CHP-… を確かめる」→ **窓を読みます**。見ること：
   - 仮名、「変更の案（失効）」、対象の禁忌の事実の文と危険度
   - 「今の終わりの日：なし」「新しい終わりの日：2026-12-20」
   - 「終わりの日の出どころ：根拠の引用に書かれた日付」
   - 根拠の記録の引用の全部と、確度／情報源（「伝聞／家族・親族」）
   - 「承認すると：2026-12-20 まで有効、翌日から失効」
   - 読みにくい所（言葉・順・行の長さ）があれば控えます
7. 「承認する」を押します。返事に「終わりの日を書いた」とあり、日付と事実の文が無いことを見ます
8. 「C-…… が倒れた。緊急」と頼みます。見ること：有効な禁忌が先に今までどおり出て、その後に「失効した禁忌」として、事実の文と「（失効：2026-12-20 まで）」だけが短く出る
9. 端末でも見ます：`uv run python scripts/review_proposals.py show --id CHP-…`

## 3. 人が窓で見る 2：名前のある架空の人の窓と、窓の途中の ⌘Q

架空の名前「架空 花子（かくう はなこ）」の人を、端末で入れます（Claude には名前を渡しません）。

```bash
uv run python - <<'PY'      # 架空の印の行（_fictional）を外した写しを /tmp に作る
import json, pathlib
d = json.loads(pathlib.Path("docs/fixtures/kakuu_hanako_proposal.json").read_text(encoding="utf-8")); d.pop("_fictional")
pathlib.Path("/tmp/kakuu_hanako_proposal.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
PY
uv run python scripts/submit_proposal.py --staff STF-… --code C-…… --original docs/fixtures/kakuu_hanako_original.txt --proposal /tmp/kakuu_hanako_proposal.json
uv run python scripts/review_proposals.py list        # 人（PER-…）一件と、記録（REC-…）二件が未確定で出る
```

1. Claude に「C-…… の REC-…（一件目。服薬の見守りの話）を確かめる」→ 窓で承認します
2. Claude に「C-…… の PER-… を確かめる」→ **窓を読みます**。見ること：
   - 名前「架空 花子」と、かな「かくう はなこ」が出る
   - 続柄（親）と、その根拠の引用（服薬の見守りの話）だけが出る
   - 「この人が話した、ほかの記録：1 件」と出て、二件目（雨の日の話）の中身は出ない
3. 「承認する」を押します。**Claude の返事に、名前もかなも無い**ことを見ます
4. 窓の途中の ⌘Q：Claude に「C-…… の REC-…（二件目）を確かめる」と頼み、窓が出ている間に、Claude Desktop を ⌘Q で終了します。見ること：窓が閉じる。端末の `review_proposals.py list` に二件目が未確定のまま残っている（何も書かれていない）
5. 名前が記録の類に残っていないことを、文字で探します（0 行のはずです）：

   ```bash
   grep -rl "花子\|はなこ" ~/Library/Logs/Claude/ 2>/dev/null | wc -l
   ```

6. 片づけ：`rm /tmp/kakuu_hanako_proposal.json`。入れた架空の人と記録は、練習用の DB に残してかまいません（架空の印のある DB です）

## 4. 終わり

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
docker ps
```

知らせていただきたいこと：全試験の結果（件数）、1 の照会の一行、窓 1・窓 2 で見たこと（読みにくい所を含む）、5 の行数。
