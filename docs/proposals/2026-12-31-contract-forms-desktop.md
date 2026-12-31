# 契約の形の二つの候補の比べ：Claude Desktop で受付・照会口・スキル・窓がそのまま使えるか

- 日付：2026-12-31
- 状態：**比べただけ。決めるのは河原さん**（順の案の 10。台帳 G-160）。2026-12-31 20:03 に河原さんが資料で埋めたことを 2 の 2 に足した（台帳 G-161）。2027-01-01 に河原さんが Mac で試した結果を 2 の 3 に足した（台帳 G-162）
- 調べ方：Anthropic の公式の資料（`claude.com/docs`、`support.claude.com`）だけを読んだ。読めなかったこと、資料に書いていなかったことは【未確認】と書く。Mac では何も試していない
- 前の比べ：`docs/proposals/2026-12-23-contract-comparison.md`（台帳 G-118。契約の条件の比べ）。この文書は、その二つの候補で**使う画面と入れ方がどう変わるか**だけを比べる。料金、学習に使われるか、保存の期間は、ここでは調べ直していない

## 1. 二つの候補

| 候補 | ひとことで |
|---|---|
| **Bedrock**（Claude Desktop on 3P） | Claude Desktop を「第三者の推論先を使う形」に設定し、AI の処理を Amazon Bedrock（AWS が提供する、Claude を呼び出すサービス）に送る。Anthropic のアカウントにはサインインしない |
| **Team** | Anthropic の Team プランに入り、ふつうの Claude Desktop にサインインして使う |

用語：MCP＝Claude に道具を足すための決まった接続の方式。受付（nest-gate）と照会口（nest-personal・nest-resource）は、Mac の中で動く MCP の道具（ローカル MCP）。

## 2. 比べ

| 見る点 | Bedrock（3P） | Team | 出典 |
|---|---|---|---|
| 使う画面 | Claude Desktop。「Claude Desktop の体験の全部」と書いてある。Web 版とスマホ版は使えない | Claude Desktop、Web 版、スマホ版 | [1][2] |
| 会話の置き場所 | Mac の中（利用者の端末）。Anthropic の側には置かれない。会話の中身が行くのは、設定した推論先だけ、と書いてある | Anthropic の側 | [1][2] |
| 国内で処理されるか | リージョン（AWS の地域）と、推論プロファイルの頭の文字で決まる。頭が `global.` のものは、どの地域でも処理されうる。一覧（`inferenceModels`）で頭の文字を限れる。**日本だけに限る頭の文字があるかは【未確認】**（AWS の資料はクラウドから読めなかった） | 公式の表は「複数の地域でのデータの所在：いいえ」（Enterprise の列。Team も同じかは【未確認】） | [1][2][3] |
| **受付・照会口（ローカル MCP）** | 使える、と読める。利用者が「設定 > 開発者」からローカル MCP を足せる（管理の設定 `isLocalDevMcpEnabled` が false だと足せない）。**実際に nest-gate が起きて窓が出るかは【未確認】** | 今の河原さんの Mac で動いている形と同じはず。ただし、Team プランで「設定 > 開発者」からのローカル MCP が制限されないかは、公式の資料で確かめられなかった【未確認】（河原さんの今の契約の種類を Claude は知らない） | [4] |
| 配布用の拡張（`.mcpb`） | 既定で切ってある（`isDesktopExtensionEnabled` は false）。利用者は入れられない | 所有者が、公開の拡張を許す・止める、独自の拡張を上げる、ができる | [4][5] |
| **スキル** | 使える。ただし入れ方が違う。「プラグイン」のページで作るか、ファイルを上げる。スキルは**その Mac の中だけ**に置かれ、claude.ai とは同期しない（claude.ai が無いため）。Claude Desktop は自分の控えに無いスキルのフォルダを消す、配るならプラグインに入れる、と書いてある | 使える。claude.ai か Claude Desktop で上げる。組織の設定（利用者がスキルを作れる／プラグインを作れる）が入になっていること。所有者が組織の全員に配ることもできる | [4][6] |
| **窓**（受付が Mac に出す確かめの窓） | 資料に書いていない【未確認】。窓は受付（ローカル MCP）が Mac の機能で出すので、受付が利用者の権限でそのまま動くなら出るはず、というのは Claude の推測 | 今の形（河原さんの Mac で確かめ済み） | — |
| **道具の許可の「自動」** | 「自動」は、管理者が `autoModeEnabled` を true にしたときだけ選べる。選べるとき、新しい作業は、利用者が前に選んだ形か、選んでいなければ「手動」で始まる。「承認を全部とばす」も、管理者が入にしたときだけ | 入力欄に「手動」「自動」の切り替えがある。「自動」では、承認が要る道具も、危ないと判定されない限り聞かずに使う。新しい会話が「自動」で始まることがある。道具ごとに「毎回聞く」を選べるが、Team では組織の設定が先に立ち、選べないことがある。**所有者が「自動」を選べなくできるかは【未確認】** | [2][7][8] |
| **音声** | **音声モードは使えない**、と公式の表にある。音声のファイルを添付して読ませられるかは【未確認】 | 使える（Enterprise の列。Team も同じかは【未確認】） | [2] |
| Mac を操作する道具 | 配布用の拡張は既定で切ってある（上の行）。画面を操作する機能（computer use）が 3P にあるかは、公式の資料で確かめられなかった【未確認】。ブラウザの拡張（Claude in Chrome）は、管理コンソールで管理する組織でだけ動く | 所有者が拡張を止められる。画面を操作する機能を組織で切れるかは【未確認】 | [2][4][5] |
| 最初の設定 | Mac 一台なら、アプリの中の設定の窓（開発者 > Configure Third-Party Inference）で設定できる（試し・小さな導入向け、と書いてある）。AWS のアカウントと認証の設定が要る。台数が増えたら、管理の仕組み（MDM など）か管理コンソール | サインインするだけ | [1][9][10] |
| 新しい機能 | 「Anthropic の製品を直接使える組織なら、Team か Enterprise のふつうの Claude Desktop のほうが入れやすく、新しい機能が早く出る」と書いてある | 同左 | [1] |
| 料金の形 | 使った分だけ（AWS から請求）。席の料金は無い | 席ごと | [2] |

## 2 の 2. 河原さんが公式の資料で埋めたこと（2026-12-31 20:03。台帳 G-161）

上の表の【未確認】のうち、次は河原さんが資料で確かめた。出どころは、claude.com/docs の third-party/claude-desktop の extensions と bedrock、AWS の Bedrock の利用の手引きの変更履歴。Claude がクラウドから同じ資料で確かめられたのは「道具を配る・限る」の行の一部だけで、AWS の資料は読めていない。

| 見る点 | Bedrock（3P）で分かったこと |
|---|---|
| 国内だけの処理 | 推論プロファイルに `jp.`（東京・大阪）がある。Claude Sonnet 5.5 は 2026-12-07 から `jp.anthropic.claude-sonnet-5-5`。Opus 5.5 の一覧にも `jp.` がある。使えるモデルの一覧（`inferenceModels`）を `jp.` だけにすれば、国内に限れる |
| 道具を配る | 管理の設定 `managedMcpServers` で、Mac の中で動く道具（ローカル。stdio＝同じ Mac の中で文字をやり取りする方式）も配れる。利用者は外せない。道具ごとに、許す・毎回聞く・止める（allow・ask・blocked）を固定できる |
| 道具を限る | `isLocalDevMcpEnabled` を false、`isDesktopExtensionEnabled` を false（既定）にすると、使える道具を、管理者が配った物（と、入れたプラグインに含まれる物）に限れる。プラグインの側は `allowedPluginMcpServers`・`userPluginUploadsEnabled` などで狭められる |
| スキルを配る | 組織のプラグインのフォルダ（org-plugins）か、プラグインの配布元から配れる。`installationPreference` を required（必ず入る）にできる |

当たり（Claude の見立て）：Bedrock の形では、受付・照会口・スキルを管理者が配り、利用者がほかの道具を足せない Mac を作れる。「Mac を操作する道具が無いこと」を、人の確かめだけでなく設定でも支えられる。残る【未確認】は、窓が出るか、音声の入口、Team の側の三つ（Team の列、「自動」を選べなくできるか、ローカル MCP の制限）。

**決定（河原さん）：L-エ を作る前に、Bedrock の形で窓が出るかを Mac で試す。** 手順の案は `docs/proposals/2026-12-31-bedrock-trial-steps.md`。

## 2 の 3. Mac で試して分かったこと（2027-01-01 河原さん。台帳 G-162）

河原さんが、Mac の Claude Desktop を 3P の形（Bedrock を選んだときに使う形。つなぎ先は Claude API で試した）にして、架空の事例で確かめた。手順と結果は `docs/proposals/2026-12-31-bedrock-trial-steps.md`。

| 見る点 | 分かったこと |
|---|---|
| **(ア) 窓** | **3P の形で窓は出る（確認済み）。** 受付・照会口が起き、スキルが動き、機関を選ぶ窓が手前に出て、選んだ機関で未確定が入った。⌘Q で窓も消え、何も書かれなかった。上の表の「窓」の行の【未確認】は、この形については埋まった |
| 「自動」 | 切り替えは出ない。道具の許可は、照会口も含めて一回ごとに聞かれた |
| 受付の数 | 3P の形でも二組起きる |
| 会話の置き場所 | 会話の全文と添付した書面が `~/Library/Application Support/Claude-3p/` に残る。公式の資料では暗号化されない。守りは FileVault（Mac のディスク全体の暗号化） |

**(イ) 道具ごとの許可の案（`toolPolicy`。管理者が配る形で固定する）**

| 道具 | 許可 | 理由 |
|---|---|---|
| 照会口（nest-personal・nest-resource の読む道具） | 聞かずに使える（allow） | 緊急時に禁忌を読む妨げをなくす。照会口は読むだけで、実名・原文は返さない |
| 受付（nest-gate の道具） | 毎回聞く（ask） | 書き込みにつながる道具。そのうえで、書くかどうかは Mac の窓で職員が決める |

この案は、管理者が配る形（`managedMcpServers`）で動くかをまだ試していない（Bedrock に決めた後に見る）。

**(ウ) 実データの前に決めること：Mac に残る会話を消す時期**

3P の形では、会話と添付した書面が Mac の中に残る。消す時期の設定（`chatSessionRetentionDays`・`coworkSessionRetentionDays`。何日で消すか）を、実データを入れる前に河原さんが決める。あわせて、FileVault が入になっていること、バックアップ（Time Machine など）に会話のフォルダが入るかどうかを確かめる項目にする。設定の名前は河原さんの報告を写した。Claude は公式の資料で値の決まりまでは読んでいない【未確認】。

## 3. 通しで変わること（Claude の見立て。決めるのは河原さん）

- **Bedrock を選ぶと変わること**：(1) スキルを claude.ai に入れ直す今の手順が使えない。Mac ごとにプラグインとして入れる手順に作り直す (2) 音声の入口（プロジェクトの目的の「添付・音声」）が、音声モードではできない。別の方法（Mac の音声入力、音声ファイルの添付）が使えるかを Mac で試す必要がある (3) 「自動」は管理者が入にしない限り選べないので、許可の画面をとばされる心配は小さくなる (4) 会話が Mac の中に残るので、Mac の側の守り（ディスクの暗号化、バックアップの扱い）が要る
- **Team を選ぶと変わること**：今の河原さんの Mac の形に近く、作り直しは少ない。残る心配は「自動」（新しい会話が「自動」で始まる）と、会話が Anthropic の側に置かれること
- **どちらでも要ること**：選んだ形の Mac で、受付が起きる・窓が出る・照会口が読める・スキルが動く、を架空の事例で確かめる（確認点 L-1 の通し）

## 4. Mac で確かめる項目（選ぶ前に試すなら。架空の事例だけ）

Bedrock の【未確認】は、資料では埋まらない。選ぶ前に試すなら、次の順が小さい。

1. Mac 一台に、アプリの中の設定で Bedrock を向ける（別の利用者アカウントで。今の Claude Desktop の設定と混ぜない）
2. 「設定 > 開発者」で nest-gate・nest-personal・nest-resource を足し、道具の一覧に出るかを見る
3. 架空の事例の書面を一つ出し、機関を選ぶ窓と確かめの窓が出るかを見る
4. スキルをプラグインとして入れ、narrative-extractor が動くかを見る
5. 入力欄に「自動」が出ないことを見る
6. 音声の入口を試す

## 5. 確かめていないこと

- 2 の表は資料の読みだけ。Mac で試したのは 2 の 3 に書いたことだけ（3P の形。つなぎ先は Claude API）。Bedrock とのつなぎ、`jp.` での処理、管理者が配る形、音声の入口、Team の側は試していない
- `www.claude.com` と AWS の資料は、クラウドの通信の許可の外で読めなかった。`support.claude.com` の一部のページは見つからなかった
- 公式の機能の表は Enterprise と 3P の比べで、Team の列が無い。Team については、Enterprise と同じと決めつけず【未確認】とした
- 料金、学習に使われるか、保存の期間、契約の条項は調べ直していない（前の比べのまま）
- 資料は 2026-12-31 に読んだ。版が変わると中身も変わる

## 出典（すべて 2026-12-31 に読んだ）

1. https://claude.com/docs/third-party/claude-desktop/overview
2. https://claude.com/docs/third-party/claude-desktop/feature-matrix
3. https://claude.com/docs/third-party/claude-desktop/bedrock
4. https://claude.com/docs/third-party/claude-desktop/extensions
5. https://support.claude.com/en/articles/10949351
6. https://claude.com/docs/skills/how-to
7. https://claude.com/docs/connectors/interactive
8. https://claude.com/docs/cowork/safety
9. https://claude.com/docs/third-party/claude-desktop/installation
10. https://claude.com/docs/third-party/claude-desktop/in-app-configuration
