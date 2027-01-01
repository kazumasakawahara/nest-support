# 2027-01-01 L-エ：承認・差し戻しを受付の窓で行う（作った）

ブランチ `claude/project-thread-5qoxhx`（main 4074581 ＋ 0be455f・e40395e・2170ead・ff9e4a4 の続き）。台帳 G-163。架空の事例だけ。クラウドでは DB を起こしていない。正典の SCHEMA は変えていない。

## 河原さんの決定（2027-01-01 08:57。ff9e4a4 への答え）

- 一枚 600 字、印は 5 分。「次へ」の時の残りは 60 秒未満で続きの印。どれも Mac の試しで直す
- 「。」の直後の閉じ括弧と【…】の印は前の枚に付ける。合成の字や絵文字の途中で切らない
- 途中で対象が変わっていたら初めから。対象は、窓に出す中身の全部
- 途中・最後の窓で時間切れになったときも、「次へ」を押した所までの続きの印を返す。「やめる」・⌘Q では返さない
- 窓を出す前に、根拠の記録を点検する（未確定なら窓を出さない。すべて差し戻し済みなら承認のボタンの無い窓）
- 印の控えは `choice.Store` と同じ作り
- 契約の形：Bedrock を第一候補にする（まだ確定ではない）

## 作ったもの

- 道具（受付 nest-gate）：`review_item(code, target_id, continue_token)`・`reject_reason(code, reject_token)`。承認か差し戻しか、理由を、引数で受けない
- `nest/gate/review_window.py`（新しい）：窓に出す文（端末の show と同じ元）、分け方、続きの印と差し戻しの印、窓を出す前の点検、承認・差し戻しの呼び出し
- `nest/gate/window.py`：何枚かの窓（`pages`）、三つのボタンの窓
- `nest/gate/approve.py`：根拠の記録の状態（`evidence_state`。窓とゲートが同じ読み方を使う）、出どころのもとになる列
- `nest/semantics.py`：確度と情報源を並べる表示（`marks`）、出どころの四つ（`source_of`）
- `scripts/review_proposals.py`：list に確度・情報源、show・承認の出力を日本語の表示名に、出どころの行。止まり方と引数は変えていない
- スキル：neo4j-support-db・visit-prep・emergency-protocol（根拠に情報源と出どころ）、narrative-extractor（承認・差し戻しの案内）
- `docs/SEMANTICS.md`：「`PROVIDED_BY` の無い `Agency` は記録者の観察」の一行を、四つの出し分けに置き換えた（版は上げない）
- 文書：L-エ の計画の 3 の 2・3 の 3・13、契約の比べの 2 の 4、手順書 4.5 の (d)、ADR-002 の追記、実装計画の L-エ の行、台帳 G-163、HANDOVER

## 試験

- 新しい試験：`tests/test_review_window.py`（DB を使わない。道具は MCPServer を通して呼ぶ）、`tests/test_review_window_live.py`（試験用の DB 36687。クラウドでは流していない）
- 道具の名前の一覧に足した試験：`tests/test_mcp_gate.py`・`test_mcp_gate_provider.py`・`test_window_choice.py`・`test_mcp_reasons.py`（止まる場面も足した）・`test_resource_target.py`
- 表示の形を直した試験：`tests/test_review_relation.py`（続柄の根拠の行を、日本語の表示名の形に）
- `uv run python scripts/check_drift.py`：ずれ 0 件。`uv run pytest -q` の結果は commit の文に書いた

## 確かめていないこと（Mac で見る）

- ボタンが三つの窓、途中の窓（「やめる」「次へ」）が、本物で手前に出るか・時間で閉じるか・Return で進まないか
- DB を使う試験（`tests/test_review_window_live.py` の 10 本と、前からある DB の試験）
- 足した照会の文（`EXISTS { (r)-[:PROVIDED_BY]->(:Organization) }` など）が neo4j 5.26 で通るか（承認の出力、端末の show、スキル 3 本の照会）
- 一枚 600 字・残り 60 秒の読みやすさ
- 管理者が配る形（`managedMcpServers`）での道具ごとの許可

## 次（可否待ち）

- Mac の確かめの結果と、台帳 G-163 の (a)〜(l) の可否
- 合流の後：スキル 4 本を claude.ai に入れ直す（河原さんが Mac で）
- その次は、計画の順のとおり、失効（正典 v0.16 の `ChangeProposal`）
