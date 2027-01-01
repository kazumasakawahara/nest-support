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

**正典の版を上げた後なので、練習用の DB に制約を当て直します**（変更の案 `ChangeProposal` の ID の一意の制約が、練習用の DB に入っていませんでした。台帳 G-168）：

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

- 失効の DB を使う試験は `tests/test_expire_live.py`（15 本。クラウドでは流せていない）。落ちたら、試験の名前と理由の行を知らせてください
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

スキルはここでは入れ直しません（合流の後に、8 本まとめて入れ直します）。そのため、失効の案は Claude が受付の道具に直接出し、緊急時の表示は照会の結果で確かめます。

1. Claude に「C-……（架空の本人）の禁忌」と頼み、有効な禁忌を一つ選びます（ID は `NGA-…`）
2. Claude に、次をそのまま貼って頼みます（`NGA-…` と仮名は書き換えます。日付は、今日より前の日にします。例は 2026-12-20）：

   ```text
   nest-gate の submit_proposal を、次のとおりに呼んでください。スキルは使わず、案は書き換えないでください。
   code：C-……
   original：
   補足メモ（架空。2027年1月1日　記録者：河原）
   母によると、卵の制限は2026年12月20日までで終わった。【伝聞】
   proposal：
   {"documentKind": "OwnCaseRecord",
    "facts": [{"quote": "母によると、卵の制限は2026年12月20日までで終わった。", "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
    "changes": [{"kind": "Expire", "targetId": "NGA-…", "validTo": "2026-12-20", "quote": "母によると、卵の制限は2026年12月20日までで終わった。"}]}
   ```

3. 返事に、記録（`REC-…`）と失効の案（`CHP-…`）の ID が出ます。返事に、事実の文・引用・日付が無いことを見ます
4. 「nest-gate の review_item で、C-…… の REC-… を確かめる」→ 窓で承認します
5. 「nest-gate の review_item で、C-…… の CHP-… を確かめる」→ **窓を読みます**。見ること：
   - 仮名、「失効の案」、対象の禁忌の事実の文と危険度
   - 「今の終わりの日：無い（有効）」「新しい終わりの日：2026-12-20」
   - 「終わりの日の出どころ：根拠の引用に書かれた日付」
   - 根拠の記録の引用の全部と、確度／情報源（「伝聞／家族・親族」）
   - 「承認すると：今日（……）から、失効として出る」
   - 読みにくい所（言葉・順・行の長さ）があれば控えます
6. 「承認する」を押します。返事に「終わりの日を書いた」とあり、日付と事実の文が無いことを見ます
7. 緊急時の表示は、照会の結果で確かめます（読むだけ。`emergency-protocol` の照会 1 を、そのまま照会口に通します）：

   ```bash
   uv run python - <<'PY'
   import re, pathlib
   from nest import connections, mcp_guard
   CODE = "C-……"      # 仮名に書き換える
   text = pathlib.Path("claude-skills/emergency-protocol/SKILL.md").read_text(encoding="utf-8")
   fence = chr(96) * 3
   (q,) = [q for q in re.findall(fence + r"cypher\n(.*?)" + fence, text, re.S) if "MUST_AVOID" in q]
   with connections.driver("personal") as d:
       (row,) = mcp_guard.run_read(d, q, {k: v for k, v in {"code": CODE, "situation": ""}.items() if "$" + k in q}, personal=True)
   for n in row["ngActions"]:
       print("失効" if n["expired"] else "有効", n["riskLevel"], n["validTo"])
   PY
   ```

   見ること：有効な禁忌が先に今までの順で並び、その後に、承認した禁忌が「失効 …… 2026-12-20」と出る
8. 端末でも見ます：`uv run python scripts/review_proposals.py show --id CHP-…`
9. **引用に日付が二つあるとき**（取り違えの歯止め。台帳 G-168）：別の有効な禁忌（`NGA-…`）で、2 と同じ形の案を、原文と引用を次の文に替え、`validTo` を `2026-12-20` にして出します。

   ```text
   2026年12月20日の受診で、卵の制限は2027年3月31日まで続けるように言われた。【伝聞】
   ```

   見ること：返事の注意に「根拠の引用に、違う日付が二つ以上ある」と出て、日付と事実の文は無い。記録を承認した後、失効の案の窓の「終わりの日の出どころ」の下に「引用に日付が 2 つ以上ある（2026-12-20・2027-03-31）。終わった日がどれかを、引用で確かめる」と出る。**この案は「差し戻す」を押します**（制限は続いているため）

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
