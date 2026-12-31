# 2026-12-31 正典 v0.15：書面の提供元の線に、原文の名前と呼び名を残す

- ブランチ：`claude/project-thread-5qoxhx`（40ec7c0 の上）。台帳 G-155（決定）・G-156（作ったもの）。変更案 `docs/proposals/2026-12-31-l-canon-provider-name.md`（8 に決定、9 に作ったもの）
- 架空の事例だけ。DB は起動していない（クラウドでは起動できない）

言葉：正典＝DB に置けるものの決まり。提供元の線＝書面の記録から、その書面を出した機関への関係（`PROVIDED_BY`）。照会口＝Claude Desktop が DB を読むための、読み取りだけの道具。受付＝書き込みを受ける道具（`nest-gate`）。

## 1. 河原さんの決定（2026-12-31）

変更案の 6 点：1〜5 は可。2 は、`nameInDocument` も `searchedName` も照会口では返さない。3 は、今ある記録はそのまま（練習用の DB の、提供元の線のある記録は、承認済み 102・未確定 3・差し戻し済み 1。すべて情報源は `Agency`、線の項目は無し。未確定の 3 件も今のまま承認・差し戻しができること）。4 は、正典は v0.15、`ChangeProposal` は v0.16。6 は、tsunagu-net の側の形は書かず、SCHEMA §10 には「nest-support だけの項目」とだけ書く。

## 2. 作ったもの

| ファイル | 変えたこと |
|---|---|
| `docs/SCHEMA.md` | v0.15。`PROVIDED_BY` に任意の項目 `nameInDocument`・`searchedName`（関係の表、§4.3、§10、JSON の `relationships` と `immutableByRelationship`、履歴）。機械が読む JSON の version は 0.5 のまま |
| `docs/SEMANTICS.md` | SEM-REC-07（二つの項目の意味、照会口では返さない、表示の順、書面の情報源は `DocumentOnly`） |
| `nest/gate/intake.py` | `check(..., searched_name=None)`。線に項目を入れる。書面の事実の情報源が `DocumentOnly` でなければ止める。自分の記録に呼び名を渡すと止まる |
| `nest/gate/provider_choice.py` | 窓で打たれた呼び名を受付の点検に渡す。呼び名を打つ窓の文を直した |
| `nest/gate/validate.py` | 線の項目の形の点検（`_check_provider_names`）。情報源の決まりは、ここでは見ない |
| `nest/mcp_guard.py` | `PROVIDER_NAMES`。照会の文に名前があれば流す前に止める。返す値（線・道筋・入れ物）から外す。同じ値の文字列を伏せる一覧には入れていない |
| `nest/gate/approve.py` | `RECORD_PROVIDERS` が線の項目も返す。`provider_names`。`provider_content(org_ids, places, names=None)`。項目が無ければ「原文の名前の記録なし」 |
| `scripts/review_proposals.py` | 一覧・`show`（記録と、事実の根拠の記録）に、原文の名前と呼び名を出す |
| `nest/mcp_gate.py` | `choose_provider` の要約と、`provider_alias` の説明 |
| `nest/gate/window.py` | 説明の文だけ（「記録にも入れない」を直した） |
| `claude-skills/narrative-extractor/SKILL.md` | 書面の事実の情報源は `DocumentOnly`。呼び名は記録に残るが Claude からは読めない |
| `docs/OPERATIONS.md`・`docs/external-api.md`・`HANDOVER.md`・`docs/gray-decisions.md`・変更案 | 下の 3 と、決定・作ったものの記録 |

`nest/gate/purge.py` は変えていない（記録を線ごと消す作りのまま）。

## 3. 呼び名が「残らない」と書いていた所（文字で探した。「残らない」「残していない」「残さない」「残りません」「残っていません」「置き場所が無い」）

| 所 | 直し |
|---|---|
| `nest/gate/provider_choice.py` の `_alias_prompt`（窓の文）「記録にも残りません」 | 「承認する人が確かめられるよう、記録に残ります。Claude には渡りません。機関の名前だけを打ち、人の名前や事情は書かないでください。」 |
| `nest/gate/provider_choice.py` の頭の説明「DB にもファイルにも残さない（正典に置き場所が無い…）」 | 線の `searchedName` に入れる、と直した |
| `nest/mcp_gate.py` の `choose_provider` の要約「（呼び名は記録に残していない）」 | 「（呼び名は、原文の名前と並べて記録に残した。承認のときに職員が確かめる）」 |
| `nest/mcp_gate.py` の `provider_alias` の説明 | 書き込んだときは記録に残る、と一行足した |
| `nest/gate/window.py` の頭の説明「理由の文にも記録にも入れない」 | 「この部品は理由の文に入れない（どこに残すかは、呼んだ側が決める）」 |
| `docs/OPERATIONS.md` 4.5「DB にもファイルにも残りません」 | 書き込んだときに記録に残る。打つのは機関の名前だけ。やめたときは残らない |
| `docs/OPERATIONS.md` 4.5「Mac で確かめた結果…呼び名は記録にも残っていません」 | その日（E-2 の版）の結果として残し、v0.15 からは線に入ると書き足した |
| `docs/OPERATIONS.md` 4.5「実データを入れる前に終える条件…今は、どちらも DB に残らない」 | v0.15 で決めて作った。Mac で確かめたら終わり |
| `docs/OPERATIONS.md` 4.5「原文の提供元の名前は DB に持っていないので…（正典に置き場所が無いため）」 | 並べて出る。古い記録は「原文の名前の記録なし」 |
| `docs/external-api.md`「DB にもファイルにも残さない」 | 個人の側の DB の線に残す。照会口は返さない |
| `HANDOVER.md`「呼び名は DB に残らない」 | 線に残る。照会口では返さない |
| `claude-skills/narrative-extractor/SKILL.md`（「残らない」の語は無かったが、「呼び名は Claude を通らない」「打たれた呼び名は返らない」の二か所） | 記録には残るが Claude からは読めない、と足した |
| `tests/test_window_choice.py` 615 行、`tests/test_provider_alias_live.py` 116 行 | 下の 4 |

呼び名のことではないので変えていない所：`scripts/staff_token.py` 4 行、`sos/README.md`、`docs/OPERATIONS.md` の職員のトークン・端末の設定・録音の行、`field-ui/server.py`、`tests/test_field_ui_guards.py`、`docs/SCHEMA.md` の AuditLog の行、`docs/SEMANTICS.md` 33 行、`claude-skills/provider-search/SKILL.md` 18 行（口コミ）。

## 4. 試験

新しい試験（先に書いた。コードの前は 35 失敗・20 合格）：`tests/test_canon_v015_provider_name.py`（55 本）、`tests/test_window_choice.py` に 4 本。

前からある試験で変えたもの（変更案の一覧に無い。どれも、確かめる中身は弱めていない）：

| 試験と行 | 変えたこと | 理由 |
|---|---|---|
| `tests/test_intake.py` 37 | 書面の事実を作る部品 `_fact` の既定の情報源を `Agency` → `DocumentOnly` | 決定 3。書面の `Agency` は受付が止めるようになった。この部品を使う試験（`tests/test_gate_validate.py` の 1 本を含む）の確かめは同じ |
| `tests/test_intake_involvement.py` 106 | 書面の事実の情報源を `DocumentOnly` | 同じ |
| `tests/test_org_candidates.py` 25 | 同じ | 同じ |
| `tests/test_provider_choice.py` 208 | 受付が作る線の形に、項目 `{"nameInDocument": 原文の名前}` を足した | 線に項目が入る。確かめは増えた |
| `tests/test_review_provider.py` 39・96 | 項目の無い線の文を「原文の名前の記録なし」に。`provider_content` の返事に `searchedName` を足した | 決定（古い線の表示）。返事の形 |
| `tests/test_window_choice.py` 615 | 落ちたときに出す文だけ（「記録（Record）の項目には入れない」）。確かめ（記録の項目に呼び名が無い）は同じ | 呼び名は線に入り、記録の項目には入らない |
| `tests/test_provider_alias_live.py` 116〜（DB を使う） | ノードに呼び名が無い確かめは残し、線に原文の名前と呼び名が入ること、照会口で線・道筋・入れ物を返しても出ないこと、名前を書いた照会が止まることを足した | 決定。書き込みが終わった後を数える |
| `tests/test_purge_live.py` 96・171〜176（DB を使う） | 線に項目を付け、廃棄の前は 1 件、後は 0 件 | 廃棄で線ごと消える確かめ |

**可否を求めてから変えたもの（c4b3275 の時点では変えず、試験が 2 本落ちていたので push しなかった。2026-12-31 河原さんの可の後に直した）**：

- `tests/test_canon_v014_relation.py` 47：正典の 1 行目が「v0.1」で始まることを見る形に（`tests/test_canon_v013_contact_kind.py` 42 と同じ形）。v0.14 の履歴の行の確かめはそのまま。v0.15 であることは新しい試験で見る
- `tests/test_document_twice.py` 137〜：要約だけが違っても止まる確かめは残し、情報源の確かめを、新しい試験「先に入っている記録が `Agency` でも、同じ引用の `DocumentOnly` の書面は止まる」（未確定・有効の両方。照会に情報源を渡さない・照会が情報源で絞らないことも見る）に分けた
- `docs/implementation-plan.md`：L-正典 の行の `ChangeProposal` を v0.16 に、(i) のこの部分は済み、条件 (5) の状態

河原さんの決定：上の 3 つは可。知らせずに変えた試験 5 本（上の表の DB を使わない 5 つ）は認める。試験を変えるときの決まりをまとめ直した（台帳 G-157）。情報源の決まりを受付だけで見ることも可。

結果（クラウド。DB なし）：c4b3275 の時点は ずれ 0 件、2421 合格・243 省略・2 失敗。直した後の結果は、下の「最後の結果」。

流していない試験：DB を使う試験の全部（243 省略）。このうち今回変えたのは `tests/test_provider_alias_live.py`（`NEST_FICTIONAL_RESOURCE_DB=1`）と `tests/test_purge_live.py`。DB なしで確かめられる期待値（線の形、照会口の止まり方と外し方、表示の文、廃棄の照会が DETACH DELETE であること）は、DB なしの試験に入れた。

## 5. 確かめていないこと

- 練習用の DB の未確定 3 件（情報源 `Agency`・線の項目なし）が、今のまま `show`・承認・差し戻しできること（承認の道筋は受付の点検を通らない作りで、`show` は「原文の名前の記録なし」と出す。DB なしの試験では確かめた。本物の DB では未確認）
- 照会口：`toString(線)` の形は文字では止めていない（neo4j では型の誤りになると見ているが未確認）。APOC は入れていないので、APOC の関数は使えない
- 呼び名が、DB の記録の類（`query.log` など）に出ないか（v0.15 からは書き込みの引数に入る）
- 本物の窓で、新しい窓の文が切れずに読めるか

## 6. 最後の結果（可の後に直したもの。push の前）

- `uv run python scripts/check_drift.py`：ずれ 0 件
- `uv run pytest -q`：2424 合格・243 省略・失敗 0（c4b3275 から 3 増えた：落ちていた 2 本と、分けた新しい試験 1 本）
- 流していない試験：DB を使う試験の全部（243 省略）。Mac で流す
