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

## 6. Mac の検品の結果と直し（2026-12-31 河原さん。7b360b8）

- 結果：DB を使う試験を含め 15 失敗・2440 合格、ずれ 0 件。失敗はすべて試験の側の誤りで、照会口の直しは正しく働いていた
- 誤り 1（`tests/test_mcp_read_live.py` の 14 件）：道具が決めた理由で止まったときも、届く文は「Error executing tool read_personal_cypher: 理由の文」の形になる。試験が、その頭が無いことを求めていた。直し：頭の後に、照会ごとに決めた理由の文が続くことを見る。頭だけの文（知らない誤り）なら落ちる
- 誤り 2（`tests/test_skill_results_live.py` の 1 件）：理由を読むスキルの照会は 3 本で、読む所が合わせて 4。試験が照会の数を 4 としていた。直し：照会 3・読む所 4 の両方を見る
- どちらも、DB が無くても確かめられる期待値だった。**河原さんの決まり**：そういう期待値は、同じ期待値を DB なしの試験でも確かめてから push する。今回は、同じ一覧・同じ期待値を両方の試験が使う形にした（`tests/test_mcp_guard.py` の `WAYS_AROUND`・`stopped_with`、`tests/test_read_skills_canon.py` の `reason_queries`・`REASON_QUERIES`・`REASON_READS`）
- 見えない文字：河原さんが neo4j 5.26.32 で 166 種・11 通りを試し、漏れは 0。今の版では穴ではない。版が変わったときの備えとして、個人の側の照会の文に、書式の文字（Cf）か制御の文字（Cc。タブ・改行・復帰は除く）があれば、流す前に止める（試験を先に書いた。全角の空白と日本語は止めない。今のスキルの照会は止まらない）
- 保存の判断の理由が照会口で読めることを、DB を使う試験に足した（差し戻しの理由と同じ文で。別名・別名なし・ノードまるごとの三つ）。同じ形の DB なしの試験も足した
- 決定：台帳 G-150 (a)〜(i) はすべて可
- 変えたファイル：`nest/mcp_guard.py`、`tests/test_mcp_guard.py`、`tests/test_read_skills_canon.py`、`tests/test_mcp_read_live.py`、`tests/test_skill_results_live.py`、計画（8 に一行）、`HANDOVER.md`、台帳、この journal
- **流していない試験**：DB を使う試験（直した 15 件と、足した 1 件を含む）。Mac で流す
