# 2026-12-31 照会口の直し：差し戻しの理由を返さない。今の main にあった穴をふさぐ

台帳 G-150。ブランチ `claude/project-thread-5qoxhx`（main＝PR #44 の合流の後から。push 済み・PR は河原さんが作る）。計画と作ったものは `docs/proposals/2026-12-31-read-reason-plan.md` の 7・8。

## 1. 経緯

- 計画（e4c6f14）に、河原さんが可否を出した。その前に、Mac の試験用の DB（36687、neo4j 5.26.32）で、書き換えの動きを先に確かめた（架空の値だけ。書いたものは取り消した）
- 書き換えは見込みどおり動いた。同じ試しの中で、今の main の歯止めをすり抜ける書き方が三つ見つかった（項目の名前を字の番号で書く形、`.*` を後ろに置く形、関数の名前を囲む形）。記録の原文・引用・差し戻しの理由が返った
- 決定と、足すこと (1)〜(6) は、計画の 7 と台帳 G-150

## 2. 作ったもの

`nest/mcp_guard.py`（個人の側だけ。照会口と、画面の読み取りの両方が通る）。中身は計画の 8。

変えたファイル：

| ファイル | 中身 |
|---|---|
| `nest/mcp_guard.py` | 歯止め（計画の 8） |
| `nest/mcp_personal.py` | 道具の説明と冒頭の説明に一行ずつ |
| `tests/test_mcp_guard.py` | DB を使わない試験 |
| `tests/test_read_skills_canon.py` | 今あるスキルの照会が一つも止まらず、列の名前に出る書き方が元に戻ること |
| `tests/test_mcp_read_live.py`・`tests/test_skill_results_live.py` | DB を使う試験（流していない） |
| `claude-skills/neo4j-support-db/SKILL.md` | 差し戻しの理由は照会口では読めないことと、禁忌の理由の読み方 |
| `docs/OPERATIONS.md`・`docs/external-api.md`（v0.13） | 照会口が返さないものに足した |
| `docs/proposals/2026-12-31-read-reason-plan.md` | 7（決定と Mac の結果）・8（作ったもの） |
| `HANDOVER.md`・`docs/gray-decisions.md`・`docs/implementation-plan.md`・この journal | 記録 |

一覧（計画の 4）に無いファイルは変えていない。正典・受付・端末の道具は変えていない。

## 3. 試験

- 先に書いたもの：`tests/test_mcp_guard.py` の (1)〜(6)・書き換え・止まり方・列の名前・返すノード。落ちるのを見てから作った
- **先に書けなかったもの**：MCPServer を通して道具を呼ぶ DB なしの試験（同じファイルの終わり）と、スキルの照会の試験は、作りの後に書いた
- **流していない試験**：DB を使う試験。足したのは `tests/test_mcp_read_live.py`（差し戻した禁忌と記録を架空の本人に作り、MCPServer を通して読む。件数と列の名前だけを比べる）と `tests/test_skill_results_live.py` の 2 本。クラウドでは DB を起動できない
- DB を使う試験の準備が、ゲートの決まりに合っているかは、流すまで分からない（職員の分・AI 由来の禁忌と根拠・AI 由来の記録を、依頼を分けて入れ、禁忌と記録を一つずつ差し戻す）

## 4. 限界

計画の 8「計画と違う所・限界」のとおり。文字列の中かどうかは照会口が自分で読み分けているので、DB の読み方と食い違う書き方が残っていないかは、試した形の外は分からない。

## 5. 次

- 河原さんが Mac で流す：`NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q`（試験用の DB だけ）
- 台帳 G-150 (a)〜(i) の可否
- 受付が二組動く件のア（調べ方を先に見せる）。照会口の直しが合流した後
