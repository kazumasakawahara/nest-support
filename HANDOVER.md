# HANDOVER — 2026-12-23 feat/purge-pseudonym-originals（feat/local-pseudonymize から分けた。main は PR #29 まで取り込み済み：1d200cc）

> 2026-12-22〜23 の作業は「読み取りのスキルの照会が、該当する人や項目を黙って落とす不備」の修正（PR #21）、同じ観点での `resilience-checker` の修正（PR #23。マージ済み）、残る 7 本の修正と「今日」を日本の日付にそろえる修正（PR #24。マージ済み）、会話での確かめと、そこで見つかった 4 つの直し（PR #25。マージ済み）、claude.ai の側の版での確かめと、禁忌の書き方の決まり（台帳 G-115。PR #26。マージ済み）。**「黙って落とす不備」の修正は、これで一区切り。**その後、はじめての方向けの一冊 `docs/MANUAL.md` を作り、入口の文書を今の作りに合わせた（台帳 G-116。PR #27。マージ済み）。続けて、練習用と実データの DB を取り違えない歯止めと、緊急時の案内の直しを入れた（台帳 G-117。PR #28。マージ済み）。さらに、契約の形を比べ、語りを手元で仮名にする段の試作を始めた（台帳 G-118。ブランチ `feat/local-pseudonymize`。commit まで）。同じブランチで、仮名の文から入った関わりに、職員が手元のターミナルで機関を結ぶ道具を足した（台帳 G-119。DB を使う試験は 12-23 09:20 に全部流し、落ち 0）。続けて、原文・下書き・仮名の文を消す道具と、`doctor.sh` の点検を作った（台帳 G-121。ブランチ `feat/purge-pseudonym-originals`。commit まで。河原さんが (c)(j) を直し、ほかを承認した。DB を使う試験は 12-23 09:50 に全部流し、落ち 0）。`feat/local-pseudonymize` は PR #29 で main にマージ済み（河原さんの報告。`origin/main` は 1d200cc）。段階 L の作業は 2026-11-12 から進めておらず、下の段階 L に関する記述は 11-12 時点のまま残した。
> 前の HANDOVER（2026-11-10 stage-l、2026-11-12）は git 履歴にある。2026-08-03 の HANDOVER（ce627d9）に書かれた
> `~/.config/nest/neo4j.env`・ポート 7687・`nest-support-neo4j` は**前の構成**で、使わない。

## 再開コマンド（pytest・check_drift・doctor は 2026-12-23 07:19 のあと、G-117 の変更を入れた中身でもう一度確かめた）

```bash
cd ~/Dev-Work/project/nest-support && git switch feat/purge-pseudonym-originals   # まだ push していない。main（1d200cc。PR #29 のマージ）より 4 commit 先、マージの commit 1 つ分だけ後ろ（中身は同じ。rebase はしていない）
uv run pytest -q                       # 1606 passed, 177 skipped（DB を使う試験は skip。2026-12-23 09:54。check_drift ずれ 0 件・doctor 0 failed も同じ時刻）。G-118・G-119・G-121 の試験を含む。main（fe6e6a4）は 1466 passed, 172 skipped
uv run python scripts/check_drift.py   # ずれ 0 件
./scripts/doctor.sh                    # 35 passed, 2 warned, 0 failed（DB が止まっているとき。[11] は二つとも「まだ無い」。この Mac に ~/nest-private/・~/nest-intake/ は無いので、[11] の権限・除外・30 日過ぎの判定は試験の中の仮の置き場所でだけ確かめた）
```

DB を起こす・DB を使う試験（試験は**試験用の DB だけ**で流す。台帳 G-103）：

```bash
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d               # 試走（37474/37687）・資源（38474/38687）
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d neo4j-test    # 試験用（36474/36687。profile "test"）
NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q   # 全部を流したのは 2026-12-23 07:45 JST ごろが最後（G-117 の変更を含む）：1638 passed（落ち 0・skip 0）。資源（38687）と試験用（36687）だけを起こして流した。その後、G-119 の変更を入れて 09:20 に全部流した（1729 passed・落ち 0）。G-121 の変更（(c)(j) の直しを含む）を入れて 09:50 に全部流した：**1780 passed（落ち 0・skip 0）**。資源と試験用だけを起こし、終わって二つとも止めた。その後に変えたのは、手順書・台帳・HANDOVER と、DB を使わない試験 1 つ（`tests/test_pseudonym_purge_day.py`）だけ
docker compose --env-file ~/.config/nest/neo4j-redesign.env stop neo4j-test     # down だけでは試験用の DB は止まらない
docker compose --env-file ~/.config/nest/neo4j-redesign.env down                # --remove-orphans は使わない
```

- 接続してよいのは 37687（試走）・38687（資源）・36687（試験用）だけ。試験用の DB は試験の始まりに毎回空にする（試験用の印 `NestTestDbProbe` が無ければ止まる。印は 2026-11-12 に河原さんが置いた）
- `NEST_LIVE_DB=1` で試走の DB に向いていると、試験は始まりで止まる（それが正しい）。`NEST_DB_TARGET` は試験の一行の頭にだけ付ける（端末に設定したままにすると端末の道具も試験用に向く）
- `neo4j-redesign.env` の中身は読まない・表示しない。試験用の DB のパスワードは個人の側と同じ `NEST_PERSONAL_PASSWORD`
- 起動の前に `docker ps` で前の DB が動いていないこと、起動の後に 127.0.0.1 だけで待ち受けていることを確かめる。doctor は試験用の DB が起きていると INFO を一行出す
- **2026-12-23 09:50 の時点で、nest の DB は三つとも止まっている**（`docker ps` に出ない）。試走の DB（37687）は、会話での確かめのために 12-23 に 2 回起こした（05:56〜06:10、06:28〜07:00。読んだだけで、中身は変えていない）

新しい Mac でゼロから入れる手順は `docs/SETUP_GUIDE.md` の「0. 新しい Mac でゼロから」。はじめての方は `docs/MANUAL.md`（新しい Mac で上から通しては確かめていない）。

## 前提（実行前に現況で確かめること）

| 想定 | 確かめ方 | 最終確認日 |
|---|---|---|
| main は origin/main と同じか（12-23 09:45 に fetch した `origin/main` は 1d200cc＝PR #29 のマージ。手元の main は fe6e6a4 のままで、pull していない）。以下は 12-23 朝の記述：main は origin/main と同じ（bb80706。PR #26 のマージ）。段階 L（e353f7e）と PR #21〜#26 を含む。その後の変更（`docs/MANUAL.md` と入口の文書の直し・台帳 G-116・この HANDOVER）が main に入っているかは、`git log origin/main -1` と `gh pr list` で確かめる。**マージは河原さん** | `git status -sb`、`git log origin/main -1`、`gh pr list` | 2026-12-23 |
| **作業ブランチの push は Claude、PR とマージは河原さん。**（2026-12-30。台帳 G-123）main に commit しない（hook が止める）。12-22 は、河原さんの指示を受けて Claude が手元の main への取り込み・push・PR の作成を行い、GitHub でのマージは河原さんが行った。12-23 も、河原さんの指示を受けて Claude が作業ブランチの push と PR #24 の作成を行い、マージは河原さんが行った。同じ日の PR #25 と、禁忌の書き方の決まり（台帳 G-115）の PR も同じ。その場の指示によるもので、決まりを変えたわけではない | — | 2026-12-23 |
| `~/.claude/skills` の読み取りのスキルはこのリポジトリへのリンク。**開いているブランチの内容がそのまま使われる**（main なら、PR #25 までの直しが入った版） | `ls -l ~/.claude/skills` | 2026-12-22 |
| claude.ai の側は 9 本：`provider-search` v4、`emergency-protocol` v7、`resilience-checker` v2、`insight-agent` v4、ほかの 5 本（`neo4j-support-db`・`data-quality-agent`・`visit-prep`・`onboarding-wizard`・`ecomap-generator`）は v3。PR #28 までの直しが入っている（main の SKILL.md と同じ内容）。リポジトリを直しても自動では変わらない。claude.ai に無いのは `narrative-extractor` だけ | claude.ai のプラグインの画面で「ファイル」を見る | 2026-12-23（claude.ai の側の Claude が反映し、画面で本文を照合。河原さんの報告） |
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
  - [x] **`resilience-checker` の同じ観点の修正**（2026-12-22。commit 0613b84。PR #23 でマージ済み。台帳 G-105・G-106。架空の世帯（役割 11）で修正の前後を比べた）：
    - 照会 1：終わった親の続柄を落とさず、区分を付けて返す。役割の件数（登録済み・未確定・無効）を返す
    - 照会 2：役割を起点にし、担い手の登録が無い役割・担い手が終わった役割を落とさない。担い手・代わりの人・代わりの関わりに区分を付け、判定（`Covered`・`NeedsCheck`・`NotCovered`）を照会の中で返す
    - 照会 3（確認の状況）は役割の件数にかかわらず必ず流す。カバー率に「登録済みの役割 … 件のうち」と添える
    - `manifesto/protocols/parent_down.md`・`manifesto/workflows/resilience_report.md` を照会の分け方に合わせた
    - 試験は 5 本足した（毎回流れるもの 1、DB を使うもの 4）。修正の前の版（main の照会）で DB を使う 4 本が落ちるのを見た。修正の後は `tests/test_skill_results_live.py` が 31 passed、DB を使わない試験は 1423 passed
    - **DB を使う試験の全部**を、修正の後に流した（2026-12-22 22:14。資源の DB と試験用の DB だけを起こした。向き先は `NEST_DB_TARGET=test`）：1584 passed、落ち 0。資源の DB を使う試験（`resilience-checker` の機関の名前の照会を含む）もこの中で通った。流していない試験は無い
  - [x] 残る 3 本（`onboarding-wizard`・`ecomap-generator`・`provider-search`）を同じ観点で点検した（2026-12-22。河原さんが結果を了承）
  - [x] **残る 3 本と、直し済みの 4 本に残っていた同じ絞り方を直した（2026-12-22〜23。作業ブランチ `fix/remaining-skills-silent-omissions`。commit 340c877。PR #24 でマージ済み。台帳 G-108〜G-111）**
    - 範囲を広げた（河原さんの指示）：`emergency-protocol`・`visit-prep`・`neo4j-support-db`・`data-quality-agent` の、続柄の `until IS NULL`、`visit-prep` の `howEnded = 'Ongoing'`、終了日（`endDate`）を見ていなかった所
    - 共通：今の続柄・今の関わりに、終了予定（`ContinuingUntil`）・開始前（`NotStarted`）・終わり方が未確認（`UnknownEnd`）を落とさず区分（`state`）で返す。終わったもの（終わり方が終了、または終了日が今日以前）は今のものに出さない。今回直した照会の「今日」は `Asia/Tokyo` の日付
    - `provider-search`：照会 4 は関わりを起点に全部を区分つきで返す（個人が始点・機関未確定も。終わったものは後）。候補の照会は一つにまとめ、所在（`LOCATED_IN`）を主に、受け持ち（`SERVES`）も合わせて `foundBy` を付ける。市の番号なら下の区もたどる。サービスは全角・半角と空白をそろえた部分一致。`total` を返す。0 件のときはその区域のサービス名の一覧。サービス名が未記入の関わりは `serviceNotRecorded`
    - 資源の DB を読むだけで数えた（2026-12-22）：サービスを出す事業所 4,235 のうち `SERVES` を持つものは 0（全部が `LOCATED_IN` を持つ）。`LOCATED_IN` の先は区 3,449・市 910。直す前の照会 5 と照会 2（`SERVES`）は、事業所の多い 5 つの組み合わせ（所在で数えると 79〜113）で、どれも 0 件だった。サービス名は 54 種類
    - `ecomap-generator`：禁忌は危険度の順で全部返し、「DB にあるものを図から省かない」と決まりに足した。終わった続柄・関わりは件数だけ。個人が担う関わり（個人の後見人など）・機関未確定を描く。0 件の枝は空のリスト
    - `onboarding-wizard`：項目ごとに確定と未確定を分ける。禁忌は危険度ごと、手帳・公的扶助は種類ごと、関わりは種類（後見は類型）ごと。主治医を足した。確認の領域が無い項目の 0 件は「未確認（この項目は確認の記録を残せない）」
    - `data-quality-agent`：2 か所とも直した。終了予定のあるキーパーソンを落とすと、順位の重なりを見逃し、キーパーソンがいる本人を「未確認」に出す。終わった後見を数えると、今の後見が無い本人が「後見は未確認」から外れる。点検は問題を見つけるためのものなので、どちらも点検の目的に反する
    - `ecomap-generator` の親の役割の担い手（12-23。台帳 G-110）：`resilience-checker` 照会 2 と同じ区分（`state`・`note`）と `performerState` を返す。今の担い手として描くのは続いている人だけ。続柄が終わった担い手は「担い手の続柄が終了（要確認）」、開始前の人は「開始前」と図の下に書く
    - 試験は 9 本足した（DB を使うもの 8：`tests/test_skill_current_relations_live.py`、毎回流れるもの 1：`tests/test_read_skills_canon.py`）。修正の前の版で落ちるのを見た（12-22 の 8 本は main の SKILL.md で。照会の形が変わって取り出すところで止まったものがある。12-23 の担い手の 1 本は、直す前の照会が 3 人とも区分なしで返して落ちた）
    - 資源の DB で読んで確かめた（台帳 G-111）：直した候補の照会は、区 1 つ・「居宅介護支援」で 113 件（直す前は 0 件）。12-23：下に区を持つ市（1 つ）に直接 `LOCATED_IN` している事業所は 0 件（「市内（区は不明）」の区分は足していない）。`Service` の `Pending` は 0 件。存在しない区域の番号では `areaFound` が偽・`total` が 0 の 1 行が返る
  - [x] **「今日」を日本の日付にそろえた（2026-12-23。commit b61845d。PR #24 でマージ済み。台帳 G-107）**
    - DB の時刻は UTC（12-23 05:28 JST に試験用の DB で確かめた。`date()` は 12-22、日本の日付は 12-23）
    - 引数の無い `date()` の 11 か所（`insight-agent` 5・`data-quality-agent` 2・`neo4j-support-db` 2・`visit-prep` 2）を `date({timezone: 'Asia/Tokyo'})` に直した。読み取りのスキル 9 本の照会に、引数の無い `date()` は残っていない
    - 試験：毎回流れる試験を 1 本足した（引数の無い `date()`・`datetime()`・`localdatetime()` があれば落ちる。直す前の版で落ちるのを見た）。更新期限の照会の試験を新しい形に合わせた
    - 時間帯のずれは再現できた：直す前は 05:29 JST に `insight-agent` の一覧の試験が 1 本落ち（1592 passed・1 failed）、直した後は 05:35 JST に、その試験を変えずに全部通った（1594 passed）
  - [x] **直したスキルを、Claude との会話で使って確かめた（2026-12-23。河原さん。試走の DB と資源の DB）**。4 問とも決まりどおり：
    - `emergency-protocol`：禁忌 3 件が全部出る（未確定も、状況の言葉に当たらないものも）
    - `provider-search`：関わりのサービス名が未記入なら、代わりの候補を探さず、そう断る。区域とサービスで探すと「37 件のうち 37 件」と全部出る
    - `resilience-checker`：担い手がきょうだいの役割を、今の担い手つきで出す
    - **会話で確かめていないもの**：終了予定（`ContinuingUntil`）・終了（`Ended`）・開始前の区分の表示。試走の DB には、終了予定・終了の登録がある本人が見当たらなかった（河原さんの報告）。照会の結果は、試験用の DB の架空のデータで確かめてある
  - [x] **会話での確かめで見つかった 4 つの直し（2026-12-23。PR #25 でマージ済み。台帳 G-112〜G-114）**
    - `provider-search` の所在地：サービスを出す事業所は、所在地を拠点の側（`Service.siteAddress`）に持つ。照会 2・3 は拠点ごと（`sites`：拠点の名前・所在地・サービス・定員）に返す。所在地が 2 つ以上の事業所も全部返す。電話が空なら「電話はこの DB に無い。WAM NET などの公表情報で調べる」と書く
    - `provider-search` の情報の時点：確かめた日が空なら「取り込み元から取得した日」（`ImportRun.retrievedAt` の最も新しいもの）を出す。確かめた日とは書き分ける
    - `emergency-protocol` 照会 1：状況の言葉に「パニック」があれば、危険度が `Panic` の禁忌にも印を付ける
    - `resilience-checker` の書き方：今の担い手に親がいない役割は「親以外が担っている。親が倒れても続けられる見込み」。親が担っている役割の件数をカバー率とは別に書く（0 件なら「親が担っている役割の登録なし（聞き取りがまだの可能性）」）。親かどうか分からない担い手（続柄の登録なし・親の続柄が終了）だけの役割は「担い手が親かどうか確かめられていない（要確認）」と書き、「親以外」と書かない。照会は変えていない
    - 資源の DB を読むだけで数えた（台帳 G-114）：サービスを出す事業所 4,235 は機関の欄の所在地・電話・確かめた日がすべて空。拠点 5,203 は所在地がすべて埋まっている。所在地が 2 つ以上の事業所は 228。取得日は事業所が 2026-10-26、窓口が 2026-11-04
    - ほかの読み取りスキルの資源の側の照会（機関の名前の照会 5 本）は、すべての機関で埋まっている 4 つの欄だけを読むので、直していない
    - 試験は 5 本足した（資源の DB を読むもの 2：`tests/test_provider_search_resource_live.py`、試験用の DB を使うもの 1、毎回流れるもの 2）。直す前の版で 5 本とも落ちるのを見た。直した後：DB を使う試験の全部 1599 passed（06:15 JST。資源と試験用だけを起こし、終わって止めた）、DB を使わない試験 1427 passed・172 skipped、`check_drift` ずれ 0 件
    - 直した照会を資源の DB で読んで確かめた：区 1 つ・「就労継続支援B型」で 37 件・拠点 39（所在地は 39 とも入っている。拠点が 2 つ以上の事業所 2）。取得日は 2026-10-26。窓口の機関は、機関の欄の所在地・確かめた日が返る
  - [x] **claude.ai の側の版を、Claude Desktop の新しい会話で確かめた（2026-12-23。河原さんの報告。3 問とも決まりどおり）**
    - `provider-search`：拠点の所在地と、取り込み元から取得した日が全件に出る。電話がこの DB に無いことを断る
    - `emergency-protocol`：パニックを招く禁忌に印が付く
    - `resilience-checker`：「親以外が担っている」と、親が担っている役割の登録なしが出る
    - Claude Code の側でも、直した `provider-search` で区 1 つ・「就労継続支援B型」を探した：37 件のうち 37 件・拠点 39 が、所在地つきで返った（12-23 06:25 ごろ。資源の DB を読んだだけ）
  - [x] **`emergency-protocol`：禁忌は DB の文（`action`）のまま書く（2026-12-23。台帳 G-115）**。「安全の決まり」に 1 行足した。見出しが「絶対にしないこと」なので、「〜しない」と言い換えない。照会は変えていない。毎回流れる試験を 1 本足した（足す前に落ちるのを見た）
  - [ ] **会話で確かめていないもの**：終了予定（`ContinuingUntil`）・終了（`Ended`）・開始前（`NotStarted`）の区分の表示。その登録がある架空の本人が、試走の DB に要る。照会の結果は、試験用の DB の架空のデータで確かめてある
  - [ ] `scripts/submit_proposal.py` と手順書の予備の小段を外すか（G-94。河原さんの指示待ち）
  - [ ] 段階 L・M の案（K-5）を計画に移していない

## グレーな判断

- 2026-12-22 の修正で Claude が決めたこと（PR #21 の説明に書いた。2026-12-22、マージの後に河原さんが了承。台帳 G-104）：
  - 並び順：禁忌は「危険度 → 状況に当てはまるもの」、推奨ケアは「状況に当てはまるもの → 優先度」
  - 未確定の支援記録だけがある本人は `NeverRecorded` に入れ、`pendingLogs` の件数で見分ける
  - 結果の区分の名前（`NotRecorded`・`NeverRecorded`・`NoRecentLog`）は照会の中だけのもので、正典の列挙値には足していない
- 上の修正は台帳 G-104 に載せた（河原さんの了承済み）
- `resilience-checker` の修正で Claude が決めた 13 点は台帳 G-106（河原さんの了承済み）。ほかのスキルの `date()` は 12-23 に日本の日付にそろえた（台帳 G-107。対応済み）
- 12-22 の 7 本の修正で Claude が決めた 9 点（2026-12-23 河原さんが了承。台帳 G-109）：
  1. `neo4j-support-db` の照会 6（関わり）にも区分（`state`）を足し、終わったものを後に並べた（指示は続柄の `until IS NULL` だけ）
  2. `data-quality-agent` の後見の数え方も、終わった後見を数えないように直した
  3. `provider-search` の候補は、今の事業所（`$orgIds`）を除く。区の番号を渡したときは、その区だけ（隣の区はたどらない）。部分一致で当たっただけのものは `exactService` が偽
  4. 今の資源の DB では、受け持ち（`SERVES`）を持つ機関はサービス（`PROVIDES`）を持たない。サービス名で絞ると `foundBy` は所在だけになる
  5. `ecomap-generator` の「終わった続柄」は、`until` が今日以前か、続柄が無効のもの。人も続柄も無効で `until` が無いもの（却下とみられる）は数えない（`resilience-checker` と同じ分け方）
  6. `onboarding-wizard` の照会 2 は、記録・支援記録の未確定の数だけに縮めた（項目ごとの未確定は照会 1）。開始前の続柄は「聞いた」に数える
  7. `visit-prep` の更新期限の `date()` は 12-22 には変えなかった（12-23 に G-107 で直した）
  8. 資源の側に無い `orgId` は、照会ではなく書き方の決まりで扱う（「名前は資源の側に無い（orgId …）」）
  9. 直していないもの：`provider-search` の本人の区域は「職員に聞く」のまま（個人の側の `Residence.areaCode` を読む照会は足していない）。`emergency-protocol` は終わった続柄・関わりの件数を出さない
- `ecomap-generator` の担い手の区分（台帳 G-110）で Claude が決めたこと（2026-12-23 河原さんが了承）：登録された担い手を全部返し、描かなかった人は役割ごとに図の下に書く。`endedPerformers` は返すのをやめた。無効の担い手は AI 由来の人を却下して作った架空のデータで確かめた
- 「今日」の修正（台帳 G-107）で Claude が決めたこと：「今日は日本の日付」の 1 行は、各スキルの「照会」の見出しの下に置いた
- 2 つの commit に分けるとき、1 つ目（340c877）は「今日」の直しだけを戻した版から作った。その版で流したのは `tests/test_read_skills_canon.py` だけ（23 passed）。DB を使う試験の全部を流したのは 2 つ目（b61845d）の中身
- 会話での確かめで見つかった直し（台帳 G-112）の実装で Claude が決めた 9 点は台帳 G-113（2026-12-23 河原さんが了承。(7) は書き分けを足したうえで）。主なもの：照会 2 の `services` を拠点ごとの `sites` の中に移した（返る項目の名前が変わる）。読み取りのスキルの試験が資源の側で許す名前に `ImportRun`・`IMPORTED_BY`・`retrievedAt` を足した（nest の正典には足していない）。「パニック」の印はこの一語だけで見る。`resilience-checker` の試験は決まりの文言があることだけを見る
- はじめての方向けの一冊（`docs/MANUAL.md`）で Claude が決めた 6 点は台帳 G-116（2026-12-23 河原さんが承認）
- 練習用と実データの取り違えの歯止め・緊急時の案内の直しで Claude が決めた 4 点は台帳 G-117（2026-12-23 河原さんが承認）
- 契約の候補と手元での仮名化で Claude が決めた 5 点は台帳 G-118（2026-12-23 河原さんが承認。(3) の「病院の名は残す」は、実データを始める前に見直す）
- 手元で機関を結ぶ道具（`scripts/pseudonymize.py` の `org`）で Claude が決めた 9 点は台帳 G-119（2026-12-23 河原さんが承認）。DB を使わない試験 30 本（`tests/test_org_link_local.py`）は通った。commit の前に別の Claude（Opus）に差分を点検させ、重要 2 件（引用に施設が二つあるときの取り違え、本人以外の人の関わりが一覧から落ちる）ほかを直した。直していない指摘：DB が止まっているときに traceback が出る（`review_proposals.py` と同じ）、空白なしで英字が続く置き換え（「施設ALINEで」）は拾わない、DB を使う試験に本人以外の人の関わりが無い。DB を使う試験は、河原さんの許可を得て 2026-12-23 09:20 に全部流した（資源と試験用の DB だけを起こした）：1729 passed・落ち 0。新しい 2 本（`tests/test_org_link_local_live.py`）も通った。終わって二つとも止めた（nest の DB は三つとも止まっている）。練習用の DB（37687）では確かめていない
- 原文・下書き・仮名の文を消す道具（台帳 G-121）で Claude が決めた 11 点のうち、(a)(b)(d)(e)(f)(g)(h)(i)(k) は 2026-12-23 に河原さんが承認した。(c)（未確定の見方）と (j)（`doctor.sh` の 30 日過ぎの点検）は河原さんが直し、そのとおり作った。(c) の実装で Claude が足したこと：続柄そのもの（`RELATED_TO.status`）が未確定のときも残す。話し手・関わりの相手は、人でも本人でも未確定なら残す。続柄は、根拠の記録の ID を持つ関係を全部見る（本人で絞らない）。(j) の実装で Claude が決めたこと：原文・下書きの件数と仮名の文の件数を分けて出す。どちらも試験を先に書き、直す前に落ちるのを見た（DB を使わない試験 6 本、DB を使う試験 2 本：記録は承認済みで禁忌だけが未確定・人だけが未確定）。DB を使う試験で確かめていないもの：関わりの相手（`CONCERNS` の先の人）だけが未確定の場合（その関わり自体が未確定で入るので、`EVIDENCED_BY` の側で残る）
- **音声を消す道具（`scripts/purge_voice.py`）は変えない**（2026-12-23 河原さん。台帳 G-122）。文字起こしを止めていて録音が残らず、ADR-002 で外すと決まっているため。今は記録（`Record`）が承認済みかだけで見る。**再び使うことになったら、G-121 (c) と同じ見方（記録に結ばれたもの・話し手・関わりの相手・続柄の人にも未確定が無いこと）にそろえる**
- `scripts/purge_pseudonym.py` を流す日は、週に一度・金曜日のバックアップの日（音声と同じ。DB を止める前。`docs/OPERATIONS.md` の 7 の枠。台帳 G-122）。枠の行をそのまま流す試験は `tests/test_pseudonym_purge_day.py`（足す前に 3 本とも落ちるのを見た）
- 台帳の次の番号は G-123
- 試験用のコンテナ `nest-redesign-test` は、無くなった Docker のネットワークを参照していて起動できず、同じ設定で作り直した（`up -d --no-deps --force-recreate neo4j-test`）。データの置き場所は同じ
- G-102 の実装で Claude が決めたこと（報告済み・承認の言葉はまだ無い）：情報提供の書面（`ProvisionDocument`）の案に続柄があっても入口で止めない（書き込み受付が書面を受けないので今は害が無い）。人の承認は、続柄の根拠の記録がすべて差し戻し済みでも止まる（ほかの根拠と同じ扱い）
- G-103 の実装で Claude が決めたこと（報告済み）：試験用の DB のパスワードを個人の側と共有。`NEST_DB_TARGET` を端末に設定したままだと端末の道具も試験用に向く（決まった二つから選ぶ作りなので防いでいない）
- 一覧の引用の冒頭は 24 字で切る（Claude の決め。河原さんは「短く」とだけ指示）

## 未決論点

0. **機関を結んだ後の、事業所の名の扱いは決まった**（台帳 G-120。2026-12-23 河原さん）：架空の事例の DB では今のまま。実データの DB では、照会口が `orgId` を実名・住所と同じ扱いで一律に返さない（関わりごとに隠し分けない）。今は照会口を変えず、実データの DB を分けて作るときに一緒に作る。**そのとき、事業所の名が出なくなるスキルは 6 本**（`emergency-protocol`（医療・後見の機関）、`visit-prep`、`neo4j-support-db`、`ecomap-generator`、`resilience-checker`（代わりの関わりの機関）、`provider-search`（本人の今の関わり、今の事業所を候補から除くこと、以前の関わりの印））。**職員が手元で機関の名前を見る方法が要る**（今は無い）。詳しくは `docs/proposals/2026-12-23-switch-to-real-db.md` §5-3
0. **病院の名を残すかどうか**（台帳 G-118 (3)）：実データを始める前に見直す（2026-12-23 河原さん）
1. **L-2 で決める論点**（`docs/proposals/2026-11-08-stage-L-M.md`）：1 差し戻した禁忌の出し直し、2 危険度が分からないときの値、3（作った）、4 終わった関わり、5 照会 13 は上限 500 で新しいものが返らない（本人で絞るのを基本にするか）、6 自己承認は止めずに記録だけでよいか
2. 続柄の残り（提案 2026-11-12 §7）：既にいる人に後から続柄を足す道（職員が作る形を推す）、C-N5AE5P の結ばれていない 3 人、機関の職員は続柄で見分けられず二重に作られる
3. 支援の方針の水準の見立てを置く場所（L-3 の前に決める）、情報提供の書面の見立て
4. 前の DB（7687）に書く前提のスキル 2 本の扱い（「書くのはゲートだけ」という今の決まりと合わない）：
   - `wamnet-provider-sync`：Mac からは外してある（G-69）が、**claude.ai に残っている**。`~/.agents/skills` に切れたリンクも残っている
   - `support-db-write-gate`：`~/.claude/skills` と claude.ai の両方にある（このリポジトリの外）。退避するなら、参照している `neo4j-cypher-5x`・`session-closing-check`・`skill-sync` を先に直す
5. G-80（実データを Claude に渡す契約の形）、令和 8 年法律第 45 号の施行、SOS のポート（8010）、ダッシュボードの項目

## 既知の罠・注意

- **照会の `WHERE` は黙って落とす。** 空欄（null）との比較・期間の条件・言葉の一致で絞ると、落ちた人や項目があることが結果に出ない。安全に関わる照会では絞らず、区分や印を付けて全部返す。新しい照会を書くときも同じ
- **DB の時刻は UTC。** 照会の「今日」は `date({timezone: 'Asia/Tokyo'})` で取る。引数の無い `date()`・`datetime()`・`localdatetime()` を読み取りのスキルの照会に書くと試験で落ちる。試験の側の「今日」は端末の日付（日本時間）なので、0 時から 9 時の間は DB の `date()` と 1 日ずれる
- **サービスを出す事業所の所在地は、資源の側の拠点（`Service.siteAddress`）にある。** 機関の欄（`address`・`phone`・`checkedOn`）は窓口の機関にしか入っていない。電話は事業所には入っていない。資源の側の照会を書くときは、機関の欄だけを見ない
- 資源の DB を読む試験（`tests/test_provider_search_resource_live.py`）は、資源の写しの中身に左右される（区域と事業所は照会で選ぶ）。写しを入れ替えて落ちたら、まず数え直す
- **緊急時に Claude から禁忌を出せるのは、個人の側の DB（37687）が起きているときだけ。** 普段は止めているので、手元の緊急連絡カードが先（SOS の画面には禁忌も連絡先も出ない。台帳 G-117）
- **開かないフォルダ**：`neo4j_data/`・`neo4j_backup/`・`neo4j_livelihood_*`・`.quarantine/`。`.env`・`~/.config/nest/` の中身は読まない
- **DB を使う試験は試験用の DB で**。受付の検証やゲートを変えたら、その報告で DB を使う試験を流す許可を求める（5420ca1 で既存の試験の準備が止まり、流さずに先へ進んで見つかるのが遅れた。journal に記録）
- `docker compose down` だけでは試験用の DB は止まらない（profile "test"）。`stop neo4j-test` も打つ
- **スキルの試験が照会を点検する決まり**（`tests/test_read_skills_canon.py`）：照会の中で、コロンか縦棒のすぐ後に大文字で始まる語を書くと、ラベル・リレーションと読まれて落ちる（マップの値に `CASE` を直接書かない。先に `WITH` で値にする）。正典に無い名前を `変数.名前` の形で読むと落ちる（マップの項目を点で読まない）。包みは `x['名前']` の形の読みを止める
- 照会口（読み取りの包み）は 500 行で切る。試走の DB は本人が 1160 人いるので、全体を並べる照会は途中で切れる
- AI 由来のノードと職員が作る続柄を一つの依頼に混ぜると止まる（別の依頼に分ける。G-102）
- review_proposals の試験の偽の DB（`tests/test_review_show_content.py` の FakeTx）は問い合わせの文字で振り分ける。問い合わせに `EVIDENCED_BY]->(e:Record)` などの同じ文字を足すと振り分けが狂う
- 確度の印は、そのすぐ前で終わる引用だけに掛かる（SEM-ENUM-02。前の文は `Unspecified`。入口は止まらない）
- 開発と試験は架空の事例だけ。実在の機関名・ID を試験・journal・手順書に書かない。直訳の比喩を文書に使わない
- **`nest/` のコードに `nest-private`・`table.json` と書くと試験で落ちる**（`tests/test_org_link_local.py`。Claude が使う包みと同じパッケージに、原文の置き場所を知るコードを入れない）。手元のファイルを扱う道具は `scripts/` に置く
- 試験は本物の `~/nest-private/`・`~/nest-intake/` を見ない（`tests/conftest.py` が `scripts.pseudonym_files` の置き場所を一時の場所に差し替える）。`purge_client.py` を `--write` で呼ぶ試験を足すときも、この差し替えを外さない
- rtk の hook が Bash の出力を切り詰める。日本語を含む編集は Python のスクリプトで。HEAD などは `git rev-parse` で取る
- sos の既定のポート 8000 は open-notebook が使っている（`PORT=8010`）

## 次タスク（優先度順）

- **A（次の最初）：G-121・G-122 の残り**：push・PR は河原さんの指示を待つ（ブランチ `feat/purge-pseudonym-originals`。commit まで済み）
- B：実データの DB を分けて作るとき（`docs/proposals/2026-12-23-switch-to-real-db.md` §3）に、照会口が `orgId` を返さない作りと、§5-3 の二つ（スキル 6 本の直し、職員が手元で機関の名前を見る方法）を一緒に作る（台帳 G-120）
- A：河原さんの指示を待つ。「黙って落とす不備」の修正は一区切り。次は、段階 L の再開か、下の「終了予定・終了・開始前の表示の確かめ」か
- B：`docs/MANUAL.md` を、新しい Mac（または新しい利用者）で上から通して確かめる。初めて使う人に読んでもらう
- A：契約の前に確かめること（`docs/proposals/2026-12-23-contract-comparison.md` §6）：Anthropic に障害・病歴を送ってよいか、復元しない約束、Bedrock の契約の相手と付属文書。架空の事例で Claude Desktop を Bedrock につないで試す
- A：手元での仮名化の続き（`docs/PSEUDONYM_INTAKE.md`「まだ無いもの」）。どれを先に進めるかは河原さんに聞く（同じ名の別の人の見分け、Word・PDF・手書きの読み取り、長い記録での測り直し）
- B：実データの DB への切り替え：進め方は決まった（甲＝事業者向けの契約の形を先に決め、Claude を入口にして始める。2026-12-23 河原さん。`docs/proposals/2026-12-23-switch-to-real-db.md`）。DB を分ける作り（同 §3）は、契約の見通しが立ってから。それまで実データは入れない
- B：終了予定・終了・開始前の区分の表示を、会話で確かめる（試走の DB にその登録のある本人が要る。架空の本人を職員がゲートで入れるか、別の方法にするかは河原さんが決める）
- B：資源の写しを入れ替えたら、下に区を持つ市に直接置かれた事業所の数を数え直す（台帳 G-111。今は 0 件）
- B：段階 L の再開。河原さんの指示を待つ。試走の DB の残りの片づけを決めるなら、手順（手で入れた本人の仮名の一覧の確かめ → `backup.py dump` → 試しの実行の件数 → 河原さんが消す）を道具にする
- B：L-2 の論点 1〜6 を決める材料をそろえる。`submit_proposal.py` を外すか（G-94）
- B：片づけ。ブランチ（GitHub の `fix/skills-silent-omissions`、Mac の `fix/renewal-date-not-recorded`・`fix/emergency-show-all-ngactions`・`fix/insight-show-clients-without-logs`・`docs/handover-2026-11-12`・`docs/handover-2026-12-22`・`docs/handover-2026-12-23`（commit なし。使わないことにした）・`fix/resilience-checker-silent-omissions`・`fix/remaining-skills-silent-omissions`（PR #24 でマージ済み）・`fix/provider-search-site-address`（PR #25 でマージ済み）・`fix/emergency-ngaction-wording`（禁忌の書き方の決まり）。GitHub の側に残っているかは未確認。`docs/handover-2026-12-22` と `fix/resilience-checker-silent-omissions` は `git branch --merged main` に出る（12-22 に確かめた）。ほかは出ない。中身が main に入っているかは未確認なので、消す前に確かめる）
- C：段階 L・M の案（K-5）を計画に移す。L-1 の残り（失効・交代・修正・食い違い。`ChangeProposal` は正典 v0.15）
- D：河原さんの側の未決（G-80、療育手帳の通知の照合）。tsunagu-net への提案（G-40）の渡し方
