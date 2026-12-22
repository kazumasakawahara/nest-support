# HANDOVER — 2026-12-22 fix/resilience-checker-silent-omissions（push 済み。PR #23 は未マージ。main は PR #22 まで取り込み済み：merge commit 8632cc9）

> 2026-12-22 の作業は「読み取りのスキルの照会が、該当する人や項目を黙って落とす不備」の修正（PR #21）と、同じ観点での `resilience-checker` の修正（ブランチ `fix/resilience-checker-silent-omissions`。PR #23。未マージ）。段階 L の作業は 2026-11-12 から進めておらず、下の段階 L に関する記述は 11-12 時点のまま残した。
> 前の HANDOVER（2026-11-10 stage-l、2026-11-12）は git 履歴にある。2026-08-03 の HANDOVER（ce627d9）に書かれた
> `~/.config/nest/neo4j.env`・ポート 7687・`nest-support-neo4j` は**前の構成**で、使わない。

## 再開コマンド（pytest と check_drift は 2026-12-22 22:09 に作業ブランチで確かめた。doctor は 21:30 の main での結果。`git pull` と、試走・資源の DB の `up -d`・`down` は流していない）

```bash
cd ~/Dev-Work/project/nest-support && git switch fix/resilience-checker-silent-omissions   # PR #23（未マージ）。main に入った後は git switch main && git pull（main に commit しない）
uv run pytest -q                       # 1423 passed, 161 skipped（DB を使う試験は skip）
uv run python scripts/check_drift.py   # ずれ 0 件
./scripts/doctor.sh                    # 33 passed, 2 warned, 0 failed（DB が止まっているとき）
```

DB を起こす・DB を使う試験（試験は**試験用の DB だけ**で流す。台帳 G-103）：

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d               # 試走（37474/37687）・資源（38474/38687）
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test    # 試験用（36474/36687。profile "test"）
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q   # 全部を流したのは 2026-12-22 22:14 が最後：1584 passed（落ち 0・skip 0）。作業ブランチで、資源（38687）と試験用（36687）だけを起こして流した
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test     # down だけでは試験用の DB は止まらない
docker compose --env-file ~/.config/nest/neo4j-redesign.env down                # --remove-orphans は使わない
```

- 接続してよいのは 37687（試走）・38687（資源）・36687（試験用）だけ。試験用の DB は試験の始まりに毎回空にする（試験用の印 `NestTestDbProbe` が無ければ止まる。印は 2026-11-12 に河原さんが置いた）
- `NEST_LIVE_DB=1` で試走の DB に向いていると、試験は始まりで止まる（それが正しい）。`NEST_DB_TARGET` は試験の一行の頭にだけ付ける（端末に設定したままにすると端末の道具も試験用に向く）
- `neo4j-redesign.env` の中身は読まない・表示しない。試験用の DB のパスワードは個人の側と同じ `NEST_PERSONAL_PASSWORD`
- 起動の前に `docker ps` で前の DB が動いていないこと、起動の後に 127.0.0.1 だけで待ち受けていることを確かめる。doctor は試験用の DB が起きていると INFO を一行出す
- **2026-12-22 22:14 の時点で、nest の DB は三つとも止まっている**（`docker ps` に出ない）。12-22 に起こしたのは試験用の DB と資源の DB だけ（試走の DB は起こしていない）

新しい Mac でゼロから入れる手順は `docs/SETUP_GUIDE.md` の「0. 新しい Mac でゼロから」。

## 前提（実行前に現況で確かめること）

| 想定 | 確かめ方 | 最終確認日 |
|---|---|---|
| main は origin/main と同じ（8632cc9。PR #22 のマージ）。段階 L（e353f7e）と PR #21・#22 を含む。作業ブランチ `fix/resilience-checker-silent-omissions` は main から切り、origin に push 済み。**PR #23 は未マージ**（`resilience-checker` の修正 0613b84 と、台帳・この HANDOVER の commit） | `git status -sb`、`git log origin/main -1`、`git log main..HEAD --oneline`、`gh pr view 23` | 2026-12-22 |
| **push・PR・マージは河原さん。** Claude は commit まで。main に commit しない（hook が止める）。12-22 は、河原さんの指示を受けて Claude が手元の main への取り込み・push・PR の作成を行い、GitHub でのマージは河原さんが行った。その場の指示によるもので、決まりを変えたわけではない | — | 2026-12-22 |
| `~/.claude/skills` の読み取りのスキルはこのリポジトリへのリンク。**開いているブランチの内容がそのまま使われる**（作業ブランチを開いている間は直した `resilience-checker`、main を開くと直す前の版） | `ls -l ~/.claude/skills` | 2026-12-22 |
| claude.ai の側の 8 本（`neo4j-support-db`・`data-quality-agent`・`visit-prep`・`emergency-protocol`・`onboarding-wizard`・`provider-search`・`ecomap-generator`・`insight-agent`）は、このリポジトリの版に置き換えた。リポジトリを直しても自動では変わらない。`narrative-extractor` と `resilience-checker` は claude.ai に無い | claude.ai のプラグインの画面で「ファイル」を見る | 2026-12-22 |
| 職員：管理者「事務局」STF-01M6XBX18S58S4CD90W71YTH6C、職員「相談支援専門員A」STF-01M6XC4Y216FH8S736MS5S2CNV。**書き込み受付の職員（`gate_staff`）は相談支援専門員A のまま**（河原さんの指示） | `uv run python scripts/gate_staff.py check`、`uv run python scripts/staff_token.py list` | 2026-11-12（河原さんの報告） |
| 試走の DB（37687）の中身は**消さない**（live_mark・live_cleanup を打たない）。河原さんが手で入れた本人は C-N5AE5P（はると）・C-TM2KZZ（続柄の確かめ）。ほかに試験が足した架空の本人が多数（本人は計 1160 人、未確定 819 件。11-12 の数え）。試験と手入れは、作った職員・依頼の ID では見分けられない（手で入れた仮名の一覧を除くしかない） | DB を起こして `review_proposals.py list --code C-……`、`backup.py count` | 2026-11-12 |
| 試走の DB の残りの片づけは**別に決める**（提案は 2026-11-12 の会話。手順：一覧の確かめ → dump → 試しの実行 → 河原さんが消す。どの本人にもつながらない 88 件は purge では届かない） | — | 2026-11-12 |
| 試験用の DB（36687）には `NestTestDbProbe`・`NestLiveProbe` の二つの印がある | `NEST_DB_TARGET=test` で `MATCH (m:NestTestDbProbe) RETURN count(m)` | 2026-11-12 |
| narrative-extractor の SKILL：`~/.claude/skills/narrative-extractor` はリポジトリへのリンク。続柄（守ること 13）は Desktop に届いて確かめ済み。**印の掛かり方の一文（227efeb）が Desktop に届いたかは未確認** | Desktop で SKILL の守ること 3 を見る | 未確認 |
| バックアップの世代は `~/nest-backup/20261110-121315` の 1 つ | `uv run python scripts/backup.py list` | 2026-12-22 |
| 資源の側の写しは `~/Dist/tsunagu-net-trial-20261104` から読み込んだもの | `MANIFEST.json`（台帳 G-55） | 2026-11-05 |
| tsunagu-net（`~/Dev-Work/tsunagu-net`）と共通の約束 v1.1 は**変えない**。tsunagu-net のポートは 17xxx・27xxx・47474・47687・48687。**tsunagu-net は 11-24（63f5899）まで進んでいる。その間の変更がこちらに関わるかは未確認** | `git -C ~/Dev-Work/tsunagu-net log -1` | 2026-12-22（最終 commit だけ確かめた） |
| 令和 8 年法律第 45 号の施行日を定める政令は、まだ出ていない | e-Gov | 2026-11-05 |

## 現在地

- 目標：ADR-001・ADR-002 の作り直し。段階 L（入口・書き込み受付・narrative-extractor）を試走しながら直している。計画は `docs/implementation-plan.md`、段階 L・M の案は `docs/proposals/2026-11-08-stage-L-M.md`
- 進捗：
  - [x] 段階 A〜J、確認点 L-0（前の HANDOVER のとおり）
  - [x] 段階 L の最初（正典 v0.13、入口と受付の規則、書き込み受付の MCP `nest-gate`、narrative-extractor の書き直し）
  - [x] 2026-11-11〜12 の Claude Desktop での試走と直し（記録 `docs/journal/2026-11-11-stage-L-trial-fixes.md`）：show の項目名・list --code・機関の名前・関わりの確度（G-97）・終わり方（G-98）・接触の一文（G-99）・見立ての記録の種類（G-100・G-101）
  - [x] **正典 v0.14：新しい人の続柄**（G-102。SCHEMA §7・§4.3、SEMANTICS SEM-REC-06 と語の一覧）。Desktop で C-TM2KZZ に通して確かめた。`ChangeProposal` は v0.15 に送った
  - [x] **試験用の DB**（G-103。36687。DB を使う試験は試験用だけ。バックアップの試験も試験用のコンテナを止める）
  - [x] review_proposals の表示：list の人の行に続柄・仮名は一度、各行に根拠の引用の冒頭（24 字）、関わりの承認・差し戻しの結果に機関・サービスの種類・終わり方（Desktop と本物の DB で確かめた）
  - [x] 出す人と承認する人を分けた承認を確かめた（自己承認の記録が出る）
  - [x] **読み取りの照会が黙って落とす不備の修正**（2026-12-22。PR #21。架空のデータで修正の前後を比べた）：
    - `emergency-protocol` 照会 1：状況の言葉で絞っていたので、生命に関わる禁忌が落ちることがあった。必ず全部出し、当てはまるものに印を付ける（`matchesSituation`）
    - `neo4j-support-db` 照会 8・`data-quality-agent` 照会 1・`visit-prep` 照会 3：更新期限が未記入の手帳・受給者証が落ちていた。`NotRecorded` と分けて出す
    - `insight-agent` 照会 5：期間内に支援記録の無い本人が落ちていた。本人を起点にし、`NeverRecorded`・`NoRecentLog` を先に出す
    - 試験は 5 件足した（毎回流れるもの 3、DB を使うもの 2）。DB を使う試験は、期限の修正の後に資源の側の DB を使うものとバックアップを除いて流し、1501 passed・1 failed（落ちたのは、止まっている 38687 に接続できないため）。緊急対応と見渡しの修正の後は `tests/test_skill_results_live.py` を中心に流し、落ち 0
  - [x] **`resilience-checker` の同じ観点の修正**（2026-12-22。commit 0613b84。PR #23。台帳 G-105・G-106。架空の世帯（役割 11）で修正の前後を比べた）：
    - 照会 1：終わった親の続柄を落とさず、区分を付けて返す。役割の件数（登録済み・未確定・無効）を返す
    - 照会 2：役割を起点にし、担い手の登録が無い役割・担い手が終わった役割を落とさない。担い手・代わりの人・代わりの関わりに区分を付け、判定（`Covered`・`NeedsCheck`・`NotCovered`）を照会の中で返す
    - 照会 3（確認の状況）は役割の件数にかかわらず必ず流す。カバー率に「登録済みの役割 … 件のうち」と添える
    - `manifesto/protocols/parent_down.md`・`manifesto/workflows/resilience_report.md` を照会の分け方に合わせた
    - 試験は 5 本足した（毎回流れるもの 1、DB を使うもの 4）。修正の前の版（main の照会）で DB を使う 4 本が落ちるのを見た。修正の後は `tests/test_skill_results_live.py` が 31 passed、DB を使わない試験は 1423 passed
    - **DB を使う試験の全部**を、修正の後に流した（2026-12-22 22:14。資源の DB と試験用の DB だけを起こした。向き先は `NEST_DB_TARGET=test`）：1584 passed、落ち 0。資源の DB を使う試験（`resilience-checker` の機関の名前の照会を含む）もこの中で通った。流していない試験は無い
  - [ ] 同じ観点の点検が済んでいないスキル：`onboarding-wizard`・`ecomap-generator`・`provider-search`
  - [ ] 直した 6 本（PR #21 の 5 本と `resilience-checker`）を、Claude との会話で使って確かめる（確かめたのは照会の結果まで。印や区分が決まりどおりに表示されるかは未確認）
  - [ ] `scripts/submit_proposal.py` と手順書の予備の小段を外すか（G-94。河原さんの指示待ち）
  - [ ] 段階 L・M の案（K-5）を計画に移していない

## グレーな判断

- 2026-12-22 の修正で Claude が決めたこと（PR #21 の説明に書いた。2026-12-22、マージの後に河原さんが了承。台帳 G-104）：
  - 並び順：禁忌は「危険度 → 状況に当てはまるもの」、推奨ケアは「状況に当てはまるもの → 優先度」
  - 未確定の支援記録だけがある本人は `NeverRecorded` に入れ、`pendingLogs` の件数で見分ける
  - 結果の区分の名前（`NotRecorded`・`NeverRecorded`・`NoRecentLog`）は照会の中だけのもので、正典の列挙値には足していない
- 上の修正は台帳 G-104 に載せた（河原さんの了承済み）
- `resilience-checker` の修正で Claude が決めた 13 点は台帳 G-106（河原さんの了承済み）。「今日」を `Asia/Tokyo` の日付で決めるのは `resilience-checker` だけで、ほかのスキルの `date()` は DB の時刻のまま（台帳 G-107。未対応。DB の時刻の設定は未確認）
- 台帳の次の番号は G-108
- 試験用のコンテナ `nest-redesign-test` は、無くなった Docker のネットワークを参照していて起動できず、同じ設定で作り直した（`up -d --no-deps --force-recreate neo4j-test`）。データの置き場所は同じ
- G-102 の実装で Claude が決めたこと（報告済み・承認の言葉はまだ無い）：情報提供の書面（`ProvisionDocument`）の案に続柄があっても入口で止めない（書き込み受付が書面を受けないので今は害が無い）。人の承認は、続柄の根拠の記録がすべて差し戻し済みでも止まる（ほかの根拠と同じ扱い）
- G-103 の実装で Claude が決めたこと（報告済み）：試験用の DB のパスワードを個人の側と共有。`NEST_DB_TARGET` を端末に設定したままだと端末の道具も試験用に向く（決まった二つから選ぶ作りなので防いでいない）
- 一覧の引用の冒頭は 24 字で切る（Claude の決め。河原さんは「短く」とだけ指示）

## 未決論点

1. **L-2 で決める論点**（`docs/proposals/2026-11-08-stage-L-M.md`）：1 差し戻した禁忌の出し直し、2 危険度が分からないときの値、3（作った）、4 終わった関わり、5 照会 13 は上限 500 で新しいものが返らない（本人で絞るのを基本にするか）、6 自己承認は止めずに記録だけでよいか
2. 続柄の残り（提案 2026-11-12 §7）：既にいる人に後から続柄を足す道（職員が作る形を推す）、C-N5AE5P の結ばれていない 3 人、機関の職員は続柄で見分けられず二重に作られる
3. 支援の方針の水準の見立てを置く場所（L-3 の前に決める）、情報提供の書面の見立て
4. 前の DB（7687）に書く前提のスキル 2 本の扱い（「書くのはゲートだけ」という今の決まりと合わない）：
   - `wamnet-provider-sync`：Mac からは外してある（G-69）が、**claude.ai に残っている**。`~/.agents/skills` に切れたリンクも残っている
   - `support-db-write-gate`：`~/.claude/skills` と claude.ai の両方にある（このリポジトリの外）。退避するなら、参照している `neo4j-cypher-5x`・`session-closing-check`・`skill-sync` を先に直す
5. G-80（実データを Claude に渡す契約の形）、令和 8 年法律第 45 号の施行、SOS のポート（8010）、ダッシュボードの項目

## 既知の罠・注意

- **照会の `WHERE` は黙って落とす。** 空欄（null）との比較・期間の条件・言葉の一致で絞ると、落ちた人や項目があることが結果に出ない。安全に関わる照会では絞らず、区分や印を付けて全部返す。新しい照会を書くときも同じ
- **緊急時に Claude から禁忌を出せるのは、個人の側の DB（37687）が起きているときだけ。** 普段は止めているので、手元の緊急連絡カードと SOS の画面が先
- **開かないフォルダ**：`neo4j_data/`・`neo4j_backup/`・`neo4j_livelihood_*`・`.quarantine/`。`.env`・`~/.config/nest/` の中身は読まない
- **DB を使う試験は試験用の DB で**。受付の検証やゲートを変えたら、その報告で DB を使う試験を流す許可を求める（5420ca1 で既存の試験の準備が止まり、流さずに先へ進んで見つかるのが遅れた。journal に記録）
- `docker compose down` だけでは試験用の DB は止まらない（profile "test"）。`stop neo4j-test` も打つ
- **スキルの試験が照会を点検する決まり**（`tests/test_read_skills_canon.py`）：照会の中で、コロンか縦棒のすぐ後に大文字で始まる語を書くと、ラベル・リレーションと読まれて落ちる（マップの値に `CASE` を直接書かない。先に `WITH` で値にする）。正典に無い名前を `変数.名前` の形で読むと落ちる（マップの項目を点で読まない）。包みは `x['名前']` の形の読みを止める
- 照会口（読み取りの包み）は 500 行で切る。試走の DB は本人が 1160 人いるので、全体を並べる照会は途中で切れる
- AI 由来のノードと職員が作る続柄を一つの依頼に混ぜると止まる（別の依頼に分ける。G-102）
- review_proposals の試験の偽の DB（`tests/test_review_show_content.py` の FakeTx）は問い合わせの文字で振り分ける。問い合わせに `EVIDENCED_BY]->(e:Record)` などの同じ文字を足すと振り分けが狂う
- 確度の印は、そのすぐ前で終わる引用だけに掛かる（SEM-ENUM-02。前の文は `Unspecified`。入口は止まらない）
- 開発と試験は架空の事例だけ。実在の機関名・ID を試験・journal・手順書に書かない。直訳の比喩を文書に使わない
- rtk の hook が Bash の出力を切り詰める。日本語を含む編集は Python のスクリプトで。HEAD などは `git rev-parse` で取る
- sos の既定のポート 8000 は open-notebook が使っている（`PORT=8010`）

## 次タスク（優先度順）

- A：PR #23（作業ブランチ `fix/resilience-checker-silent-omissions`）のマージ（河原さん）。push と PR の作成は、12-22 に河原さんの指示を受けて Claude が行った。DB を使う試験は全部流してある（1584 passed）
- A：残る 3 本（`onboarding-wizard`・`ecomap-generator`・`provider-search`）を「黙って落とす項目が無いか」の観点で点検する。直したら claude.ai にも反映する
- A：`resilience-checker` を claude.ai に載せるかを決める（今は claude.ai に無い）。直した 6 本を会話で使って、区分の表示を確かめる
- B：ほかのスキルの `date()` を日本の日付にそろえるか（台帳 G-107。先に DB の時刻の設定を確かめる）
- B：段階 L の再開。河原さんの指示を待つ。試走の DB の残りの片づけを決めるなら、手順（手で入れた本人の仮名の一覧の確かめ → `backup.py dump` → 試しの実行の件数 → 河原さんが消す）を道具にする
- B：L-2 の論点 1〜6 を決める材料をそろえる。`submit_proposal.py` を外すか（G-94）
- B：片づけ。ブランチ（GitHub の `fix/skills-silent-omissions`、Mac の `fix/renewal-date-not-recorded`・`fix/emergency-show-all-ngactions`・`fix/insight-show-clients-without-logs`・`docs/handover-2026-11-12`・`docs/handover-2026-12-22`。`docs/handover-2026-12-22` は `git branch --merged main` に出る（12-22 に確かめた）。ほかは出ない。中身が main に入っているかは未確認なので、消す前に確かめる）
- C：段階 L・M の案（K-5）を計画に移す。L-1 の残り（失効・交代・修正・食い違い。`ChangeProposal` は正典 v0.15）
- D：河原さんの側の未決（G-80、療育手帳の通知の照合）。tsunagu-net への提案（G-40）の渡し方
