# 実装計画 — v0.1（ADR-001 の作り直し）

- 状態：案（2026-11-05）。1 タスク＝1 行。試験を先に書き、緑になったらコミットする
- 「止まる点」では作業を止め、河原さんに成果物を見せて承認を得る
- 試験はすべて架空の事例で行う。実案件のデータは使わない。tsunagu-net から写すのも架空の例だけ
- Neo4j を起動するのは結合試験のタスクだけ。作業の終わりに止める。tsunagu-net のポート（17474・17687・27474・27687）は使わない
- 前の DB の跡（`neo4j_data/`・`neo4j_backup/`・`neo4j_logs/`・`neo4j_livelihood_*`・コンテナ `nest-support-neo4j`）は、河原さんが確かめるまで開かない・起動しない・消さない。新しい DB は別のフォルダに作る
- 根拠：`docs/adr/ADR-001-redesign-and-shared-contract.md`（承認 2026-11-05）、`docs/adr/ADR-002-claude-as-entrance.md`（承認 2026-11-08。段階 K・L・M）、約束 v1.1（2026-11-05 改め）
- 新しく書くコードは `nest/`（新しいパッケージ）に置く。今の `lib/` は、置き換えが済んだ部分から外す。**`lib/genai.py`（Gemini の入口・文字起こし・OCR）も、`lib/` を `nest/` へ移すときに一緒に移す**（`nest/egress.py` には入れない。送ってよいかを決める側と送る側を分ける。台帳 G-30）
- **google-genai は 1.66.0 に固定する**（`pyproject.toml` と `uv.lock`）。版を上げるときは、送り先を変える環境変数（1.66.0 では `GOOGLE_GENAI_USE_VERTEXAI`・`GOOGLE_GEMINI_BASE_URL`・`GOOGLE_VERTEX_BASE_URL`）が増えていないか、部品の中身（`_api_client.py`・`_base_url.py`）を読み直してから上げる。版の試験（`tests/test_gemini_gate.py`）も同じときに直す（2026-11-05 河原さん。台帳 G-28）

## 段階 A　送らない・埋め込まない（DB なしで動くもの）

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-18a | compose の `restart:` を `"no"` にする（N-18 から繰り上げ。2026-11-05 河原さん）。直すまで `docker compose up` を打たない | compose の `restart:` の行がすべて `"no"`（`tests/test_compose_restart.py`） | ✅ 2026-11-05 |
| N-00 | `docs/external-api.md` を書く（送り先ごとに何を送るか。既定は「送らない」。使う人が契約を確かめた記録の欄。ADR D11） | — | ✅ 2026-11-05（v0.2 で河原さん承認） |
| N-01 | Python の骨格（`nest/`）と、フィクスチャの架空の注記の検査 | 注記の無いフィクスチャで失敗し、ある物で通る | ✅ 2026-11-05（`nest/fixtures_check.py`、`tests/test_fixtures_fictional.py` 13 件。全体 188 passed） |
| N-02 | 送信の歯止め（`nest/egress.py`）：送り先の一覧（文書の NEXT 行のホスト）をコードに持ち、一覧外・やめた行へは送らない。Gemini・LINE は、機能ごとの明示の設定（`~/.config/nest/external-api-features.json`）と契約の確認の記録（`~/.config/nest/external-api-record.json`）の両方がそろわなければ送らない。記録の条件は external-api §5 の 6 つ（行ごと・5 項目がすべて埋まる・要配慮は明示の true だけ・次に確かめる日・無い／読めない／600 より広いは不許可・置き場所はコードに固定で環境変数で変えない）。LINE の送信（`sos/api_server.py`）をこの歯止めに通す。Gemini は N-03 | 6 条件のそれぞれで不許可になる例と、そろって許可になる例。鍵だけある状態で送らない。一覧外のホスト・やめた行で失敗する。一覧と文書の行がずれたら失敗する。HOME を変えても置き場所が変わらない | ✅ 2026-11-05（`nest/egress.py`、`tests/test_egress.py` 60 件・`tests/test_egress_line.py` 3 件。全体 251 passed） |
| N-03 | Gemini を既定で止める：文字起こし（`transcribe_audio`・field-ui の音声）・OCR（`file_readers`・`ocr_with_gemini`）を N-02 の歯止めに通す | 鍵があっても、設定と記録が無ければ外部への呼び出しが 0 回（偽の送信先で数える） | ✅ 2026-11-05（`lib/embedding.py` の `get_genai_client(row)` が呼ぶたびに許可を確かめる。埋め込みは NEXT-06、`multi_importer` の構造化は NEXT-07 で常に不許可。送り先を固定。`tests/test_gemini_gate.py` 10 件。全体 267 passed。台帳 G-28・G-29） |
| N-04 | 埋め込みを外す（ADR D10）：登録時の埋め込み、`backfill_embeddings.py`、ベクトル索引の作成、意味検索、似た本人の検索。関係する既存の試験を改める | コードの中に埋め込みの呼び出しとベクトル索引の作成が残っていない検査 | ✅ 2026-11-05（`lib/embedding.py`・`scripts/backfill_embeddings.py`・`scripts/check_weight_consistency.py` を外した。Gemini の入口・文字起こし・OCR は `lib/genai.py`、面談記録の登録は `lib/meeting_record.py`（埋め込みなし）へ移した。`tests/test_no_embedding.py` 3 件・`tests/test_gemini_gate.py` 13 件。google-genai を 1.66.0 に固定。全体 267 passed。台帳 G-30〜G-33） |
| N-05 | `multi_importer.py` の Gemini による構造化を外す（ADR D11-1） | 構造化の経路が外部を呼ばない検査。`structurize_with_gemini` の記録の文言「GEMINI_API_KEY が未設定です」の消し忘れが無いことを確かめる（台帳 G-29）。外した後は `tests/test_no_embedding.py` の許す行から NEXT-07 を除く |  ✅ 2026-11-05（`structurize_with_gemini` と、構造化の結果を DB に書く経路を外した。`multi_importer` は文字を取り出して出力するだけ。field-ui の音声は文字起こしを返すだけで、構造化も登録もしない。文言「GEMINI_API_KEY が未設定です」は鍵を読む `lib/genai.py` だけに残ることを試験で確かめる。`tests/test_no_structurize.py` 4 件。全体 270 passed。台帳 G-34） |
| N-05a | 前の DB の処分を決める：`neo4j_data/`・`neo4j_backup/`（埋め込みの値を含みうる。要配慮個人情報から派生した値として扱う。台帳 G-33）と `neo4j_logs/`・`neo4j_livelihood_*`・`.quarantine/`。消すか、新しい DB に移すときに落とすか。新しい DB への切り替え（段階 D）の前に、河原さんが中身を確かめてから決める。**~/Dev-Work の下で前の DB（7688）を指す 7 か所（台帳 G-36）も一緒に扱う**。**N-09 で `~/nest-support-hold/2026-11-05-n09-bak/` に移した `docs/*.bak-*` の 19 件の処分も、ここで一緒に決める**（台帳 G-45。2026-11-05 河原さん） **前の DB のパスワードは `sos/.env.example` の履歴（GitHub にも上がっている）と `~/.config/nest/neo4j.env` にある（台帳 G-70）。処分するときは `~/.config/nest/neo4j.env` も一緒に消す。処分せず起動する場合は、起動の直後にパスワードを変える。** | — | F-1 で決めた（2026-11-06 河原さん。台帳 G-74）：**中身は新しい DB へ移さない。要る記録は、原本（紙・資料）から入口の点検とゲートを通して入れ直す**。消すのは河原さん（Claude は消さない）。`neo4j_data/`・`neo4j_backup/`・`neo4j_logs/`・コンテナ `nest-support-neo4j` は、河原さんが「実データの原本が別にある」と確かめてから消す。確かめるまでは今のまま（700・Time Machine 対象外・起動しない）。`neo4j_livelihood_*`・`.quarantine/` も同じ。`~/.config/nest/neo4j-personal.env` は一緒に消す。`~/.config/nest/neo4j.env` は残す（neo4j-agno-agent の設定。向こうを起動する前にパスワードを替える）。**消す手順（河原さんが打つ）**：(1) `docker ps -a --filter name=nest-support-neo4j` で止まっていることを確かめる (2) `docker rm nest-support-neo4j`（取り付けは bind なのでボリュームは無い。`docker volume ls` に nest-support の前の DB の名前が無いことを確かめる） (3) `rm -rf neo4j_data neo4j_backup neo4j_logs neo4j_livelihood_data neo4j_livelihood_logs neo4j_livelihood_plugins neo4j_plugins .quarantine`（リポジトリの直下で。`neo4j_plugins/` も消す：新しい compose は APOC を入れない。N-18。2026-11-06 河原さん） (4) `rm ~/.config/nest/neo4j-personal.env` (5) 確かめ：`docker ps -a` に `nest-support-neo4j` が無い、`ls -d neo4j_* .quarantine` が何も出さない、`./scripts/doctor.sh` が FAIL 0。`~/nest-support-hold/` の写しのうち `COMPLETE_MANUAL.md`・`COMPLETE_MANUAL.html`・`家族聴き取りマニュアル.docx` は、河原さんが実名の無いことを確かめたうえで `docs/archive/` にコミットする（Mac が git add する。docx は読まない）。残りの 17 件と .bak は、その後に河原さんが消す（止まる点 F-3。2026-11-06 河原さん）。**✅ 済み（2026-11-06。河原さんが打った）**：`docker ps -a` に `nest-support-neo4j` が無い。`neo4j_*`・`.quarantine/` が無い。`~/.config/nest/neo4j-personal.env` を消した。doctor 29 passed・2 warned・0 failed（WARN は external-api の記録と設定が無いこと。台帳 G-80）。写し 3 件は `docs/archive/` にコミットした（c5813e6）。**残っているもの**：コンテナ `support-db-neo4j`（Exited。nest-support の前の DB ではない）、`~/.config/nest/neo4j.env`（neo4j-agno-agent の設定。残す）、`~/nest-support-hold/2026-11-05-uncommitted/` の残り 17 件と `.DS_Store`（河原さんが消す）。N-09 の `.bak` の置き場所 `~/nest-support-hold/2026-11-05-n09-bak/` は、2026-11-06 に見たとき無かった |
| N-05b | 段階 A の締め（台帳 G-35 の手当て）：`.mcp.json` から Neo4j の MCP（`neo4j`・`neo4j-shared`）を外す（NEXT-11 の前倒し。N-22 の包みができたら入れ直す）。Claude Desktop の設定にある同じ項目の場所を河原さんに伝える。APOC は公式の文書だけで確かめ、「URL を読みに行ける」と仮定して扱う。~/Dev-Work の下で 7688・7687・`bolt://`・`neo4j://` を読み取りだけで探し、台帳に載せる | `.mcp.json` に Neo4j の MCP が無い（`tests/test_mcp_config.py`） | ✅ 2026-11-05（全体 271 passed。台帳 G-35・G-36） |

## 段階 B　正典（nest-support の中に持つ）

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-06 | 正典の案 `docs/SCHEMA.md`：ラベル・関係・値、確度（5 値・二段）、聞いた記録と禁忌の結び方（D5）、`orgId`、ID の形、承認（D9）、CarePreference などに D5 の形を広げるか | — | ✅ 2026-11-05（v0.1 案 → 止まる点 2 の河原さんの判断 → v0.2。ADR D3 を改めた。台帳 G-37〜G-41） |
| **止まる点 2** | 正典の案（型）を河原さんに見せる。ラベル・関係の名前、D5 を広げる範囲 | | |
| N-07 | 正典の JSON と、それを読む部品（`nest/canon.py`） | 壊れた JSON・欠けたキーで失敗する |  ✅ 2026-11-05（正典 v0.2 §11 に JSON を置いた。ブロックの数・壊れた JSON・欠けたキー・無いラベルへの関係・接頭辞の欠け・重なり・`ORG`・無い列挙値への対応で失敗する。本物の正典で、ラベル 16、約束の列挙値、`Record` の項目が tsunagu-net とそろうこと、埋め込みの項目が無いことを確かめる。`tests/test_canon.py` 30 件。全体 301 passed） |
| N-08 | 乖離の検査（`scripts/check_drift.py`）：正典の表と JSON、のちにゲートの許す一覧と突き合わせる | 表と JSON がずれた入力で失敗する |  ✅ 2026-11-05（正典の表と JSON：§3 の接頭辞、§4.2 のノードと項目（✅＝必須）、§4.3 の始点・終点と項目、§4.5 の列挙値（順も）。節・表が見つからないとき、JSON が読めないときも失敗。読めるように §4.3 の `EVIDENCED_BY`・`CONTRADICTS` の始点・終点をラベルの並びで書き、「（…ノード）」は任意のラベルとした。本物の正典でずれ 0 件。ゲートの許す一覧との突き合わせはゲート（N-15）ができてから足す。`tests/test_check_drift.py` 15 件。全体 321 passed） |
| N-09 | shared-schema の写しを外す：`docs/SCHEMA_CONVENTION.md`・`docs/SEMANTIC_MODEL.md` とその `.bak`、`check_semantic_drift.py` の agno・shared-schema の参照（付録の表） | 外した後に、リポジトリの中に shared-schema・`/api/narrative` への参照が残っていない検査（記録の文書は除く） |  ✅ 2026-11-05（git から 4 件を外した。`docs/*.bak-*` 19 件は git の外なので保管の場所へ移した。参照の行は台帳 G-45。検査は、コードと設定に `shared-schema`・`/api/narrative`・`check_semantic_drift` が無いこと。文書・スキルの説明文は N-27・N-29。`tests/test_old_canon_removed.py` 3 件。全体 325 passed。**段階 B を閉じた**（2026-11-05 河原さん）） |

## 段階 C　ゲート（約束 4）

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-10 | ID の発番と検査（ULID）。個人の側の ID が `ORG-` の形にならない。`orgId` の形の検査 | `ORG-` の形の誤りを拒否する。個人の側の ID に `ORG-` を使うと失敗する |  ✅ 2026-11-05（`nest/ids.py`。接頭辞の表は正典の JSON と同じであることを試験で確かめる。`ORG-` は形だけ確かめ、個人の側では発番しない。団体コードの検査数字（`Residence.areaCode` 用）。`tests/test_ids.py` 40 件。全体 365 passed） |
| N-11 | tsunagu-net の `tests/test_intake.py` の例（両方向・架空）を写す | 写した直後は赤 |  ✅ 2026-11-05（`tests/test_intake.py` に 20 件。架空の原文は `tests/fixtures/intake/`。写した直後は 20 件とも赤。N-12〜N-16 のどれで緑にするかを `xfail(strict=True)` で印した。台帳 G-46） |
| N-12 | 引用の点検：事実ごとに原文の引用を持ち、原文に無ければ止める | N-11 の該当の例 |  ✅ 2026-11-05（`nest/gate/intake.py`：案の形（書面か自分の記録か・提供元・本人の ID・facts）と引用の点検（空白・改行の違いだけ無視）。原本の指紋は原文から作る。試験 13 件が緑、残り 7 件は N-13〜N-16。台帳 G-46 の (5)） |
| N-13 | 数字の点検：引用に無い数字（日付・回数・金額・年齢・体重など）を足していれば止める | N-11 の該当の例 |  ✅ 2026-11-05（本文に引用に無い数字があれば止める。全角の数字は半角と同じに数える。数字を足さない言い換えは警告して通す。試験 14 件が緑） |
| N-14 | 確度の点検：原文の印の読み方、重なったら弱いほう、印が無ければ記載なし、二段の確度。AI が上げても下げても止める | N-11 の該当の例 |  ✅ 2026-11-05（原文の印【…】の読み方（重なったら弱いほう、印が無ければ Unspecified、知らない印で止める）、書面の二段の確度（受けた側は提供元より強くしない）、自分の記録の一段。上げても下げても止める。試験 17 件が緑。ゲートの側の二段の決まりは N-15 で検証にも入れる） |
| N-15 | 型の点検：型に無い項目・値は直さずに止めて理由を返す。直すのは大文字・小文字と確度の日本語名だけ | snake_case・旧い関係名・riskLevel の別名（「高」など）で止まる |  ✅ 2026-11-05（`nest/gate/validate.py`：正典の JSON で、ラベル・関係・項目・必須・列挙値・型・始点と終点・既にあるノードの ID・二段の確度・後見の類型を検証。直すのは大文字・小文字と確度の日本語名だけで、直したことを返す。snake_case・旧い関係名・riskLevel の別名・埋め込みの項目・ゲートが付ける項目で止まる。入口でも型に無い項目で止まる。`tests/test_gate_validate.py` 48 件。全体 432 passed。台帳 G-47） |
| N-16 | AI 由来は未確定。人は名前で同定しない（参照は ID か候補） | 名前だけで既にある人を指す案で止まる |  ✅ 2026-11-05（入口：話した人は PER の ID・新しい人の名札・本人だけ。名札の形と重複。検証：既にあるノードは {label, id} だけで指し、名前を添えたら止める。AI 由来は Pending、ほかは Active を返す（書き込みは N-20）。N-11 で写した 20 件はすべて緑になり、xfail の印を外し終えた。全体 438 passed） |
| N-17 | Guardian Layer（`lib/schema_validator.py`）の自動補正を外し、書き込みの経路をゲートに切り替える。`test_schema_validator.py` を改める | 自動補正が起きないこと | ✅ 2026-11-05（N-20 を待たずに閉じた。2026-11-05 河原さん）。`register_to_database` は何も直さず書かずに断りを返す。`lib/schema_validator.py` は外した。field-ui の支援記録は 503 を返し、画面に「使わない」の注記。insight-engine の昇格にも同じ注記。N-20 まで書けない。台帳 G-49 |

## 段階 D　DB と書き込み・承認

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-18 | compose を改める：127.0.0.1 だけで待ち受け、新しいデータのフォルダ。資源の Neo4j をもう一つ立てる（D2-2。2026-11-05 承認）。**APOC は既定で入れない**（入れるかは N-05a か N-22 で決める。台帳 G-35 の 3）。`restart: "no"` は N-18a で済み | 起動の後に両方へ接続でき、互いのデータが見えない。前のデータのフォルダを使っていない |  compose を書いた 2026-11-05（起動していない。中身の検査 `tests/test_compose_new.py` 8 件。`docker compose config` で書式を確かめた。台帳 G-48）。✅ 2026-11-05 起動した（河原さんの手順 1〜3。前の `nest-support-neo4j`・`support-db-neo4j` は止まったまま、待ち受けは 127.0.0.1 の 4 つだけ）。接続の試験 `tests/test_db_new_live.py` 9 件（`NEST_LIVE_DB=1` のときだけ動く）。台帳 G-51 |
| **止まる点 3** | ポート番号（tsunagu-net の 17474・17687・27474・27687 と別）を河原さんに見せる。読み込み方は D2-2 で承認済み | | |
| N-19 | スキーマの適用：正典の JSON から一意制約・インデックスを作る | ベクトル索引が 0 件。制約の一覧が JSON と一致 | ✅ 2026-11-05 `nest/schema_apply.py`・`scripts/apply_schema.py`（既定は文を出すだけ）・`nest/connections.py`。個人の側にだけ当てた（制約 19・RANGE 4）。試験 `tests/test_schema_apply.py` 9 件、DB の試験 `tests/test_db_new_live.py` に 1 件 |
| N-20 | ゲートの書き込み：未確定で書き、AuditLog を残す。禁忌と聞いた記録（D5）、食い違いの保留。既にある禁忌に結ぶのは人の指定だけ | 自動でまとめない。結ぶ指定が無ければ新しい禁忌（未確定） | ✅ 2026-11-05 `nest/gate/write.py`（`submit`・`link_evidence`）・`nest/gate/bootstrap.py`。試験 `tests/test_gate_write.py` 16 件、DB の試験 `tests/test_gate_write_live.py` 9 件。台帳 G-52 |
| N-21 | 承認の操作（D9）：書き込みとは別の操作、引用を並べて見せる、AI 由来の一括の承認を拒否、AuditLog | 一括の承認で失敗する。承認の AuditLog が残る | ✅ 2026-11-05 `nest/gate/approve.py`（`approve`・`reject`・`approve_many`・`review_items`）。試験 `tests/test_gate_approve.py` 13 件、DB の試験 `tests/test_gate_approve_live.py` 5 件。台帳 G-53 |
| N-22 | 読み取りだけの MCP の包み（個人の側と資源の側の両方）。**改善の論点（2026-11-06 河原さん。台帳 G-64）：項目名の検査を語の単位にする（今は部分一致。`ADDRESSES` が `address` に当たった）。今は緩めない。****できたら `.mcp.json` に新しい項目として入れ直し、`tests/test_mcp_config.py` を改める**（N-05b で外した。台帳 G-35 の 2）。`apoc.*` の手続きは許可の一覧に入れない。手本は tsunagu-net の枝 `claude/tender-dijkstra-xo3wwc` のコミット `d8e6e2d` の `tsunagu/mcp_resource.py`（main に未収録。main に入ったら参照先を書き換える）。手本から持ち込むもの：(1) EXPLAIN の種類が r でなければ拒否 (2) 種類が r でも計画に LOAD CSV があれば拒否 (3) 手続きの呼び出しは許可の一覧（`db.labels`・`db.relationshipTypes`・`db.propertyKeys`）だけ (4) 計画が読めないときは閉じる側に倒す (5) 返す行数の上限 500 と読み取りのトランザクション。強めるところ（2026-11-05 河原さん）：歯止めは EXPLAIN の判定の側に置き、`routing_="r"` は保険とする。行数は全部を受け取ってから切らず、結果を流しながら 500 行で止める（Cypher に LIMIT を差し込まない）。EXPLAIN・PROFILE つきと空も拒否。個人の側は、同じ形に、実名・かな・電話・住所・生年月日の伏せ字を足したもの（2026-11-05 河原さん）。`.mcp.json` から `neo4j-shared` を外す。注記：手本の (5) は `routing_="r"`（読み取りの経路）で、tsunagu-net G-14 のとおりアクセス制御にはならない。行数は全部を受け取ってから切っている | 書き込み・スキーマの変更・LOAD CSV・許可外の手続き・読めない計画・EXPLAIN つき・空を、実行前に拒否する（手本と同じ例）。行数が 500 を超えない。個人の側の既定の結果に実名・かな・電話・住所・生年月日が無い **`Residence.address` も返さない**（`areaCode` と `since`・`until` は返してよい。正典 v0.5。台帳 G-43・G-44）。**決める論点：台帳 G-42**（引用の伏せ字、呼び名から仮名への入口）。決めたら `docs/external-api.md` の NEXT-02 の行も直す | ✅ 2026-11-05 `nest/mcp_guard.py`・`nest/mcp_personal.py`・`nest/mcp_resource.py`、`.mcp.json` に二つ（`nest-personal`・`nest-resource`）。依存に `mcp==2.3.0`（tsunagu-net と同じ版。Socket の点数 98〜100）。試験 `tests/test_mcp_guard.py` 54 件・`tests/test_mcp_config.py` 2 件、DB の試験 `tests/test_mcp_read_live.py` 37 件。G-42 は決めていない（引用の中の名前は伏せていない）。台帳 G-54。**済みの条件に足した（2026-11-06 河原さん。台帳 G-54 (3)・G-42）**：個人の側の包みは、NEXT-02 の設定と記録がそろうか、架空の印（`NestLiveProbe`）のある DB のときだけ動く。原文全体（`text`）を返さない、引用は `read_quote` でだけ 200 字まで、名前を受け取る道具が無い。✅ 2026-11-06 `tests/test_mcp_personal_gate.py` |
| N-23 | 資源 DB の読み込み（D2）：版と指紋（`MANIFEST.json`）の記録。資源の側への書き込みはこの道具だけ | 指紋が合わない書き出しを拒否する | ✅ 2026-11-05 `nest/resource_load.py`・`scripts/load_resource.py`（既定は手順を出すだけ）。資源の側の MCP に `resource_version`。`~/Dist/tsunagu-net-trial-20261104` の書き出し（2026-11-04-2011、SHA-256 `eeee7511…`、一式の正典 v0.29）を読み込んだ。機関 4,358。試験 `tests/test_resource_load.py` 16 件、DB の試験 `tests/test_resource_load_live.py` 3 件。台帳 G-55。**写しの更新の手順（2026-11-06 河原さん。台帳 G-50）**：(1) tsunagu-net の新しい配布の一式（`MANIFEST.json` と資源 DB の書き出し）を `~/Dist/` に置く (2) `uv run python scripts/load_resource.py --bundle <一式のフォルダ>` で指紋と手順を確かめる（既定は流さない） (3) `--write` を付けて流す。資源の側（`nest-redesign-resource`、38687）だけを止めて置き換え、また起動する。個人の側には触れない (4) 資源の側の MCP の `resource_version` で、読み込んだ版と指紋を確かめる。指紋が合わない書き出しは読み込まない。tsunagu-net の動いている資源 DB（17687）からは取らない |
| N-24 | 機関の候補（D3）：原文の名前から候補を出し、人が `orgId` を選ぶ。選ぶまでは機関未確定 | 名前の一致だけで `orgId` を入れる案で止まる | ✅ 2026-11-05 `nest/org_candidates.py`（`by_name`）。取り込みの案は原文の名前（`providerName`）だけを書き、職員が選んだ機関 ID を `provider_org_id` で渡す。試験 `tests/test_org_candidates.py` 14 件・`tests/test_intake.py` を改めた、DB の試験 `tests/test_org_candidates_live.py` 4 件。台帳 G-56 |
| N-24a | **担当機関の推定**（2026-11-05 河原さん）：語りの「区役所の窓口で」のように機関の名前が無い言及を、本人の住所の区で資源 DB の候補に絞り、Claude が確度 `Inference` で `Involvement` の案を作れるようにする。埋め込みは使わない（文の近さでは区を選べない。選ぶ根拠は住所）。手順：(1) ゲートが本人の住所を 6 桁の団体コード（区）に変える。住所そのものは外に出さない (2) 資源 DB で「その区を担当する機関のうち、種類が障害・高齢・生活困窮などの相談窓口のもの」を `SERVES` と `Area` で引く。担当の根拠の種類（`servesBasis`）を候補に添え、格上げしない（tsunagu-net BRS-23） (3) Claude には候補の一覧（`orgId` と名前。公開情報）だけを渡す。区コードも住所も渡さない。Claude は語りの文脈で候補から選び、確度 `Inference` で案を作る。絞れなければ機関未確定のまま候補を添える (4) 推定は `Pending`。職員が承認して初めて確定する（N-21）。規則（`docs/SEMANTICS.md` に書く）：過去の言及は当時の住所の区で推定する。当時の住所が記録に無ければ今の住所で推定し、その旨を案に書く／窓口の粒度で絞れないときは区役所の単位で止め、窓口は未確定にする。間違った窓口を確定させない。手本：tsunagu-net の枝 `claude/tender-dijkstra-xo3wwc` のコミット `d8e6e2d` の担当地区・担当区域（`SERVES`・`servesBasis`、SEMANTICS BRS-22・23）。読むだけ。本人の住所は `Residence`（正典 v0.4。台帳 G-43）。住所から団体コードを出すのはゲートの登録のとき（手元の総務省の市区町村コードの表と市区町村名の文字列の一致。外に送らない。一致しなければ空にして機関未確定）。表を同梱し、出どころと版を SEMANTICS か README に書く | 候補の一覧に区コード・住所が入らない。担当区域の外の機関が候補に出ない。窓口で絞れないとき窓口を確定しない。過去の言及で当時の住所が無いとき、今の住所で推定した旨が案に入る。推定の案が `Pending` で、確度が `Inference` | ✅ 2026-11-05 `nest/area_code.py`（住所→団体コード。表 `nest/data/area-codes-kitakyushu-2026-10-25.json` は tsunagu-net から写した。指紋を読むたびに確かめる）、ゲートが `Residence.areaCode` を住所から出す（依頼の値が食い違えば止める）、`nest/org_estimate.py`（`residence_for`・`by_area`・`estimate`・`for_claude`）、`intake.check` の `involvements` と `estimate`。規則と表の出どころは `docs/SEMANTICS.md`（SEM-AREA-01〜04。この行で新しく作った）。試験 `tests/test_org_estimate.py`・`tests/test_intake_involvement.py`・`tests/test_gate_write.py` に 5 件、DB の試験 `tests/test_org_estimate_live.py` 5 件。`tests/test_mcp_read_live.py` の架空の住所を表に合う形に直した（`areaCode: 999999` はゲートが止めるようになったため）。台帳 G-57 |
| **止まる点 4** | 架空の語りで、取り込み→点検→未確定→承認→照会を通して見せる | | |

## 段階 E　スキルと文書

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-24b | 任意後見・任意代理を tsunagu-net の BRS-49 に合わせる（2026-11-06 河原さん。台帳 G-62） | 5 つの後見の類型・`AgencyContract`・`Transitioned` が正典にあり、`Transitioned` は受任者の段階と任意代理だけ通る（架空の依頼で両向き） | ✅ 2026-11-06 正典 v0.8、SEMANTICS SEM-GUARD-01・02、`nest/gate/validate.py`、試験 `tests/test_voluntary_guardianship.py` 16 件 |
| N-20a | **確認の記録（Review）をゲートの操作で作る**（2026-11-06 河原さん。止まる点 E-1）：`Review` を作り、`CONFIRMS` で対象の記録に結ぶ。職員の ID・確かめた日・`reviewDomain` を必須にする。人が確かめた記録なので AI 由来にしない。入口の案には入れない | 必須の欠け・AI 由来・案からの作成で止まり、そろえば `Active` で書かれる（DB なしと DB つき） | ✅ 2026-11-06 `write.review_request`・`write.record_review`、validate の `_check_review`。試験 `tests/test_gate_review.py`（DB つきは `test_gate_write_live.py` に。E-2 で流す） |
| N-25 | narrative-extractor の書き直し：書き込みの案（JSON）を出すだけ。Cypher の書き込みと、名前の統合の指示を消す | 案の例がゲートを通る（架空） | ✅ 2026-11-06 SKILL.md を書き直し、架空の例が入口の点検とゲートを通る（全部 Pending）。試験 `tests/test_narrative_extractor_skill.py`。禁忌・推奨ケアの案の道は無い（G-63） |
| N-26 | EXTRACTION_PROMPT の書き直し：原文に無い値で埋める指示を消す | — | ✅ 2026-11-06 埋める指示と前の正典の形を消し、案の形は narrative-extractor の SKILL.md に一本化した。試験 `tests/test_extraction_prompt_doc.py`（計画では試験なしだったが足した） |
| N-27 | 読み取りのスキル（neo4j-support-db・visit-prep・emergency-protocol・data-quality-agent・resilience-checker・onboarding-wizard・ecomap-generator・insight-agent）の照会を新しい正典に合わせる。スキルごとに 1 行に分ける。列挙値の日本語の表示名は `docs/SEMANTICS.md`（N-24a で担当機関の推定の節だけを持って作った。列挙値の節をここで足す。正典 v0.2 §1）から引く。**`SEMANTICS.md` を作ったら、コードの中の日本語名（`nest/gate/validate.py` の `CERTAINTY_JA` など）もそこから読む形に変える**（台帳 G-47。2026-11-05 河原さん） | 照会のテンプレートを正典の JSON と突き合わせる検査 | ✅ 2026-11-06（列挙値の表示名とコードの読み方の部分）`docs/SEMANTICS.md` SEM-ENUM-01・02、`nest/semantics.py`。validate の `CERTAINTY_JA`・intake の `WEAKEST_FIRST` をそこから読む。試験 `tests/test_semantics_enums.py`。スキルは下の 8 行 |
| N-27a | `neo4j-support-db` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 読むだけ・仮名で照会・照会 15 本。`reference/use-cases.md` は外した |
| N-27b | `visit-prep` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 照会 4 本＋資源の側 1 本。電話番号は出せないので連絡網で確かめると書いた |
| N-27c | `emergency-protocol` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 照会 3 本＋資源の側 1 本。氏名・住所・年齢・電話は出せないことを出力の頭に書く |
| N-27d | `data-quality-agent` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 点検 8 種。埋め込みを使う重みの一貫性の点検は外した |
| N-27e | `resilience-checker` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 照会 3 本＋資源の側 1 本。登録の Cypher と事業所の候補探しは外した |
| N-27f | `onboarding-wizard` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 登録の Cypher を外し、聞き取りの案内と登録の状況の照会 2 本にした。本人の作成は Claude の外。確認（Review）を作る手順が無いことを書いた |
| N-27g | `ecomap-generator` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 照会 2 本＋資源の側 1 本。Claude が Mermaid の図にする。D3 の HTML・感情のグラフ・Python の部品（前の DB につながる）と、その試験 2 本は外した |
| N-27h | `insight-agent` の照会を新しい正典に合わせる | 照会のテンプレートを正典の JSON と突き合わせる検査（`tests/test_read_skills_canon.py`） | ✅ 2026-11-06 照会 5 本。感情の推移と、前の分析の部品の呼び出しは外した。閾値は決めず数字を出す |
| N-27i | `provider-search` を資源の側の読み取りの包み（`nest/mcp_resource.py`）を通す形に直す（2026-11-06 河原さん。河原さんは N-27b と書いたが、N-27b は visit-prep に使っていたので i にした） | 照会のテンプレートを資源の側の形と突き合わせる検査 | ✅ 2026-11-06 provider-search を資源の側の読み取りに。口コミ・書き込みを外した。試験 test_read_skills_canon.py（9 本）。台帳 G-65 |
| **止まる点 E-1** | N-27 の後（2026-11-06 河原さん）。スキル 8 本それぞれの「何を消し、何を足したか」を 1 行ずつ報告し、河原さんが全部見る。DB の試験を一度流し（N-18 の条件。終わったら down）、G-63 の候補が Pending で書かれることを確かめる | | |
| N-28 | SOS の中身（D11-3）：LINE には SOS・誰のことか・位置・確かめる先だけ | 送る文に電話と禁忌が無い | ✅ 2026-11-06 LINE の文は SOS・仮名・時刻・位置・確かめる先だけ。DB を読まない。試験 tests/test_sos_message.py（5 件）。external-api v0.7。台帳 G-66 |
| **止まる点 E-2** | N-28 の後。LINE の SOS で送る文の形（架空の例）と external-api の NEXT-05 の直しを見ていただく | | |
| N-29 | 文書を直す：PRIVACY_GUIDELINES（条番号は e-Gov で照合）・CLAUDE.md・README・QUICK_START・SETUP_GUIDE・manifesto の共有層と 7687 の記述（付録の表）。**面談の音声ファイルの置き場所と保存の期間**を運用の文書に書く（DB には持たない。正典 v0.2 §4.2） | — |  ✅ 2026-11-06 行に名前のある文書を今の構成に合わせて書き直した。SETUP_GUIDE.html を外した。音声ファイルの節（保存の期間は【未決】）。条は e-Gov で照合。試験 tests/test_docs_new_setup.py。台帳 G-68 |
| N-30 | `doctor.sh` を新しい構成に合わせる | doctor.sh が新しい構成で全項目を通る |  ✅ 2026-11-06 doctor.sh を新しい構成の点検に（前の DB・待ち受け・設定の権限・.mcp.json・スキルのリンク・正典のずれ）。試験 tests/test_doctor.py（偽の HOME と docker）。台帳 G-69 |
| **止まる点 E-3** | 段階 E の終わり | | |
| N-31（任意） | エコマップの動く図：DB につながず、Claude が出した Mermaid か JSON を読むだけの描画の部品（2026-11-06 河原さん。要るときだけ） | 描画の部品が DB・ネットワークにつながらない | |
| N-32 | 本人のデータの廃棄の手順（2026-11-06 河原さん）。tsunagu-net の保存の判断（`RetentionDecision`。tsunagu-net `docs/SCHEMA.md` v0.29〜0.30、`docs/proposals/2026-11-05-purge-draft.md`、`scripts/retention_due.py`、`tests/test_gate_purge.py`）を手本に読む。廃棄は未確定（Pending）を経ず、人の操作だけで行い、操作の記録（AuditLog）に残す。正典に足すラベル・項目は河原さんの承認を得てから | 架空のデータで：廃棄が AI の案からは通らない・人の操作だけで消える・AuditLog が残る・ほかの本人に触れない | 段階 F の止まる点で決める |
| N-33 | 個人の側の DB のバックアップの手順（2026-11-06 河原さん。河原さんは N-31 と書いたが、N-31 はエコマップの動く図に使っていたので 33 にした）。置き場所は Mac の中、権限 700、Time Machine の対象外。外のサービスには置かない（`docs/external-api.md` に行を足さない） | 架空のデータで、取る・戻すの両方。置き場所の権限が 700、Time Machine の除外が付いている | 段階 F の止まる点で決める |

## 段階 F　決めごとと、前の構成の置き換え（2026-11-06 河原さん承認）

- 順：N-34 → 止まる点 F-1 → N-32・N-33 → N-35 → N-36・N-37 → 止まる点 F-2 → N-38 → 止まる点 F-3。N-31（任意）は段階の外のまま
- F-1 で河原さんが決めること：音声の保存の期間、バックアップの置き場所と周期、廃棄の手順、前の DB の処分（N-05a）と中身を新しい DB へ移すか、正典に足すラベル。N-34 では、それぞれ案を一つに絞って理由を添える
- 前の DB は起動しない。tsunagu-net は変えない（読むだけ）

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-34 | F-1 の材料をそろえる：(1) 音声の保存の期間・バックアップの置き場所と周期・廃棄の手順（tsunagu-net の保存の判断 `RetentionDecision` を読む）・正典に足すラベルの案を、それぞれ一つに絞り理由を添える。(2) N-05a の材料：前の DB（コンテナ・`neo4j_data/`）・`neo4j_backup/`・生活困窮者支援の跡（`neo4j_livelihood_*`）・`.quarantine/`・`~/nest-support-hold/` の .bak・`~/.config/nest/neo4j.env` の一覧と、それぞれ「消す／移す／残す」の案。**中身は開かない**（名前・種類・大きさ・日付だけ）。前の DB の中身を新しい DB へ移すかの案も出す | — | ✅ 2026-11-06 `docs/proposals/2026-11-06-f1-decisions.md`（案を一つずつ、理由と却下した案つき。前の DB の跡は名前・大きさ・日付だけを見た。台帳 G-73） |
| **止まる点 F-1** | N-34 の案を河原さんが決める（音声の保存の期間、バックアップ、廃棄、N-05a、移すか、正典のラベル）。移すと決めたら、ゲートを通る形の行を別に足す | | ✅ 2026-11-06 河原さん：6 項目とも案のとおり、条件つき（台帳 G-74）。前の DB の中身は移さない |
| N-32a | 正典 v0.11：`RetentionDecision`・`DECIDES_ON`（→ Client）・`retentionDecision`（Keep・Delete）・`auditAction` の `Purge`・`AuditLog` の `retentionId`・`purgedCounts`・`keptPersons`。名前は tsunagu-net とそろえる（F-1 承認） | 正典の表と JSON がそろう（check_drift）。§10 にそろえた名前の行 | ✅ 2026-11-06 正典 v0.11（接頭辞 `RTD`、§3・§4・§10・§11・変更履歴）。SEMANTICS に表示名 3 つ。`nest/ids.py` に `RTD`。試験 `tests/test_canon_v011_retention.py`（5 件）。ずれ 0 件 |
| N-32 | 本人のデータの廃棄の手順（F-1 の決定どおり。`docs/proposals/2026-11-06-f1-decisions.md` の 3） | 上の N-32 の行のとおり。加えて：**保存の判断（`RetentionDecision`、値が `Delete`）が本人に結ばれていなければ、試しの実行でも動かない**。**試しの実行で、その本人の記録のうち他の機関から受け取ったもの（`PROVIDED_BY` あり）の件数を出す**（消してよいかは人が見る）。仮名の打ち返し・Administrator だけ・Purge の監査ログ 1 件・ほかの本人にもつながる人は残る | ✅ 2026-11-06 保存の判断はゲート（`write.record_retention`。Human だけ・Administrator だけ・本人一人に DECIDES_ON）。消す道具 `nest/gate/purge.py` と `scripts/purge_client.py`（decide・purge）。試験 `tests/test_purge.py`（11 件）・`tests/test_purge_live.py`（7 件、DB つき 939 passed）。PRIVACY §5 に手順 |
| N-33 | 個人の側の DB のバックアップの手順（F-1 の決定どおり。`~/nest-backup/`、DB を止めてから、4 世代）。`scripts/backup.sh` を置き換える | 上の N-33 の行のとおり。加えて：**戻す試験は架空のデータで、戻した後に正典のずれが 0 件**。**doctor.sh が、`~/nest-backup/` の権限 700・Time Machine の対象外・FileVault が有効（`fdesetup status`）を点検する**（バックアップは要配慮個人情報の写し。外のサービスに置かない） | ✅ 2026-11-06 `nest/backup.py`・`scripts/backup.py`（dump・list・restore）。`scripts/backup.sh` を外した。doctor.sh に [7] FileVault・[8] 置き場所。試験 `tests/test_backup.py`（11 件）・`tests/test_doctor.py`（+5 件）・`tests/test_backup_live.py`（取る→使い捨てのコンテナに戻す→ずれ 0 件。DB つき 957 passed）。試験の途中で、Neo4j が匿名の利用の情報を送っていたのを見つけて止めた（台帳 G-75） |
| N-35 | 認証の部品 `lib/auth.py` を `nest/` に移す | sos・field-ui の認証の試験がそのまま通る | ✅ 2026-11-06。`nest/auth.py` に移し（中身は変えない）、sos・field-ui は `nest.auth` から読む。`tests/test_auth.py` に移した先の試験を足し、`tests/test_service_imports.py` は `nest.` からの読み込みも確かめる |
| N-36 | sos を作り直す：本人の入口は仮名（`displayCode`）だけで受け、名前を返さない。読むのは読み取りの包み | 503 の試験を「仮名だけ・名前を返さない」形に直す。**LINE の送信が NEXT-05 の歯止め（`nest.egress`）を通ること**（今は `egress.ensure("NEXT-05", …)` で通っている。置き換えの後も通ることを試験で固定する） | ✅ 2026-11-06。入口は仮名だけで受け、仮名と「いるか」だけを返す（名前を返さない）。読むのは `lookup_client` で、読み取りの包み（`require_personal_allowed`・`run_read`）を通す。sos は DB に直につながない。アプリは `?name=` を受けず、仮名だけを出す。試験：`tests/test_sos_response.py`（503 の試験を置き換え）・`tests/test_auth.py`・DB つき `tests/test_sos_live.py`。NEXT-05 は `tests/test_egress_line.py` のまま通る。台帳 G-76 |
| N-37 | field-ui を作り直す：読むのは読み取りの包み、登録は書き込みの案をゲートで通す。録音の画面は外部送信の一覧の NEXT-03 の行に合わせる。**音声の置き場所を nest のデータの下に固定し、文字起こしの記録が承認されたら消す・遅くとも 30 日で消す。消しても `Record.documentHash` は消さない**（F-1） | 新しい DB を直に書かない。**doctor.sh が音声の置き場所の権限 700・Time Machine の対象外を点検する**。消す道具が承認済みと 30 日過ぎを消し、`documentHash` を残す。**録音の文字起こしが NEXT-03 の歯止めを通ること**（今は `lib/genai.py` が `egress.authorize("NEXT-03")` で通っている。置き換えの後も通ることを試験で固定する） |✅ 2026-11-06。職員ごとのトークン（`nest/auth.py`・`scripts/staff_token.py`）、読むのは `read_personal`（包み）、支援記録は `submit_to_gate`（origin Human）、ダッシュボードは閉じる（503）。音声は文字起こしの sha256 の名前で `nest_voice_data/`（700・Time Machine の対象外・doctor.sh [9]）、消す道具 `scripts/purge_voice.py`（承認済みと 30 日過ぎ。documentHash は残す）。NEXT-03 は `tests/test_no_structurize.py` で固定。DB つき `tests/test_field_ui_live.py`・`tests/test_voice_live.py`。台帳 G-77 |
| **止まる点 F-2** | sos と field-ui の画面と、送る中身を見ていただく | | |
| N-38 | 前の構成の残りを外す：`lib/` の残り・`setup.sh`・`setup.ps1`・`installer/`・`scripts/rotate_password.py`・`scripts/multi_importer.py`。`lib/genai.py` は `nest/` へ移す（台帳 G-30） | `tests/test_old_db_code_isolated.py` を「無いこと」を確かめる形に変える。**新しい Mac でゼロから動かす手順が `docs/SETUP_GUIDE.md` にあり、`scripts/doctor.sh` がその手順の結果を点検できる**（docker compose と、人が作る `~/.config/nest/` の設定のファイル。権限 600）。配布物（インストーラー）は作らない。要るなら段階 G の論点 | ✅ 2026-11-06：`lib/genai.py` を `nest/genai.py` へ移し、残りの `lib/`・`installer/`・`setup.sh`・`setup.ps1`・`scripts/rotate_password.py`・`scripts/multi_importer.py` を消した。`tests/test_old_db_code_isolated.py` は無いことを確かめる。`docs/SETUP_GUIDE.md` に「0. 新しい Mac でゼロから」（`tests/test_docs_new_setup.py` が順を確かめる）、最初の管理者の入口 `scripts/bootstrap_admin.py`、doctor.sh [3] に `~/.config/nest/` のほかの設定のファイル（あれば 600）。台帳 G-78 |
| **止まる点 F-3** | 段階 F の終わり | | ✅ 2026-11-06 河原さん：段階 F を閉じる。N-38・G-78（条件 2 つ）・G-77 の直し（順を変える）・HANDOVER を承認 |

## 段階 G　実データを入れる前の入口（2026-11-06 河原さん）

- 順：DB つきの試験を一度流す（N-38 の後に流していないため。N-18 の条件どおり、終わったら down）→ N-39 → 止まる点 G-1
- 前の DB は起動しない。tsunagu-net は変えない（読むだけ）

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-39 | 本人を Claude の外で作る入口 `scripts/new_client.py`。職員が手元で打ち、ゲートを通して本人（Client）と住まい（Residence、RESIDES_AT）を作り、仮名（displayCode）を発番して画面に出す。実名・かな・生年月日・住所は DB に入れてよい（包みが返さないだけ）。Claude には何も渡さない。同じ道具で、名前から仮名を引く（台帳 G-42 (2) の「Claude の外の入口」） | 架空のデータで：作る（仮名が出る・ゲートの監査ログが付く）・引く（名前から仮名）・二重登録を止める | ✅ 2026-11-06 `scripts/new_client.py`（add・find）。試験 `tests/test_new_client.py`（DB なし 6 件）・`tests/test_new_client_live.py`（DB つき 6 件）。その前の DB つきの試験 958 passed。台帳 G-79 |
| **止まる点 G-1** | 実データを入れる前の最後の確認：契約の確認の記録・機能の設定・NEXT-02 の歯止め・doctor の FAIL 0 | | ✅ 2026-11-06 河原さん：写し 3 件をコミットしてよい。契約の確認の記録はまだ作らない（台帳 G-80）。N-05a は河原さんが打った |
| （2026-12-31 に足した条件） | 実データを入れる前に終える条件を、三つ並べる（2026-12-31 河原さん。台帳 G-143・G-146・G-148）：(1) **契約の形**（確認の記録。台帳 G-80） (2) **Mac を操作する道具（Claude Desktop の「Control your Mac」など）の無い Mac か、その道具の無い別の利用者アカウントで使う**（Claude が、受付の出す窓を押せるため。管理者が人の目で確かめる。**理由をもう一つ足した（2026-12-31 河原さん。台帳 G-152）：この道具が失敗すると、渡した命令の文が `~/Library/Logs/Claude/main.log` に残ることがある**） (3) **照会口の、差し戻しの理由の直しを終える**（段階 L の L-照会口の行。計画は `docs/proposals/2026-12-31-read-reason-plan.md`）。**今の main にあった穴（項目の名前を字の番号で書くと、記録の原文・引用・差し戻しの理由が返る。2026-12-31 河原さんが Mac で確認。台帳 G-150）をふさぐことも、この条件に含める**。**✅ 終わった（2026-12-31。PR #45 で main に合流。Mac で DB を使う試験を含め 2552 合格・失敗 0、ずれ 0 件。台帳 G-151）** (4) **実データの前に決めること：受付が二組動く件**（2026-12-31 河原さん。台帳 G-149）。Claude Desktop は一度の起動で受付（nest-gate）を二組動かしていた。窓の鍵と候補の印は処理ごとなので、「窓は一度に一つ」は二組の間では働かず、印を出した組と別の組が呼ばれると「印が無い」と返ることもありうる（どちらも起きていない）。直し方の案（処理をまたぐ鍵など）は journal `2026-12-31-plan-b-mac-check-and-read-reason-plan.md` の 2。順は、調べる → 窓の鍵を処理をまたぐ鍵に＋返事を足す（2026-12-31 河原さん）。**調べ方は `docs/proposals/2026-12-31-two-gates-investigation.md`（台帳 G-151）**。**✅ 決まった。この条件から外す（2026-12-31 河原さん。台帳 G-152）**：Mac で調べた結果、二組は本当だが、窓 7 回とも同じ組に届き、「印が無い」は出なかった。印が無いときの返事に、二組だと起こりうることとやり直し方を足した。処理をまたぐ窓の鍵と呼び出しの記録は作らない（窓が同時に二つ出た、または「印が無い」が出たら、改めて考える）。**残る確かめ：次に窓を使う通しで、Claude Desktop を起動し直した後の一回が、一つの組にだけ届くかを見る**  (5) **原文の提供元の名前と、引き直しに使った呼び名を残す場所を決める（計画 L-正典 (i)）**（2026-12-31 河原さん。台帳 G-154）。E-2 で、職員が受付の窓に打った別の呼び名で提供元の候補を引き直せるようにしたが、原文の名前も呼び名も DB に残らないので、後から「どの名前で探して、この機関を選んだか」を確かめられない。架空の事例の間は、このままで使う | (1)〜(3) と (5) がそろっている（(4) は外した） | |

## 段階 H　運用の始め方（2026-11-06 河原さん）

- 順：N-40 → N-41 → N-42 → 止まる点 H-1
- 文書の行は、doctor との対応表があることなどを試験で確かめる。試験を先に書き、赤を確かめてから緑にする
- 前の DB は起動しない。tsunagu-net は変えない

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-40 | 運用の手順書 `docs/OPERATIONS.md`。相談支援の職員が上から順に読んで動かせる一本の手順：管理者の作成（bootstrap_admin）、職員のトークンの発行（staff_token）、本人の登録（new_client）、支援記録の入力（field-ui）、音声の扱い（録音から文字起こし、purge_voice）、バックアップの周期と戻し方（backup）、本人の廃棄（purge_client）、doctor の流し方と WARN・FAIL の読み方。各段に doctor のどの項目で点検できるかを横に書く。点検できない段は、doctor に項目を足すか「人が確かめる」と書く | 手順書に各段があり、段ごとに doctor の項目か「人が確かめる」が書いてある。書いた doctor の項目が doctor.sh に実在する。書いたコマンドの道具が実在する | ✅ 2026-11-06 `docs/OPERATIONS.md`（9 段と「段と点検の対応」）。試験 `tests/test_docs_operations.py`（13 件）。doctor に項目は足していない。台帳 G-81 |
| N-41 | 契約の確認の記録と機能の設定の作り方 `docs/EXTERNAL_API_SETUP.md`：記録の 5 項目の書式（JSON の鍵と例）、置き場所と権限（`~/.config/nest/`、600）、NEXT の行ごとに分けること、次に確かめる日、機能の設定の書式、doctor での確かめ方、作った後に `egress.authorize` で通ることを確かめる方法。記録の中身（契約の内容）は河原さんが書くので入れない。先頭に「記録を作る前に確かめること」の節を置き、台帳 G-80 の内容を書く | 先頭の節に G-80 の内容がある。手順書の例の JSON を一時の置き場所に置くと `egress.authorize` が通り、鍵が一つ欠けると止まる  | ✅ 2026-11-06 `docs/EXTERNAL_API_SETUP.md`。試験 `tests/test_docs_external_api_setup.py`（8 件）。例は NEXT-03 で、文字の項目は〈…〉、日付は YYYY-MM-DD のままでは通らない。台帳 G-82 |
| N-42 | SEMANTICS の条番号の照合：手帳・受給者証（`certificateType`）と年金・手当（`publicAssistanceType`）の根拠の法令と条番号を e-Gov で照合し【未照合】を外す。照合できなかったものは【未照合】のまま理由を書く | 二つの表に【未照合】が理由なしで残っていない  | ✅ 2026-11-06 SEMANTICS SEM-ENUM-03（11 件。10 件を照合、療育手帳は【未照合】のまま理由を書いた）。試験 `tests/test_semantics_basis.py`（3 件）。台帳 G-83 |
| **止まる点 H-1** | 河原さんが N-40・N-41 の手順書を読む。`redesign/adr-001` を main に合流させるかを河原さんが決める（Mac は合流しない） |  | ✅ 2026-11-06 河原さん：N-40〜N-42・G-84 を承認。画面には NEXT-02 の歯止めを当てない（台帳 G-85）。`docs/FIRST_5_OPERATIONS.md` は `docs/OPERATIONS.md` の「0. 最初の 5 つの操作」に取り込んで外した。main に合流する（河原さんが GitHub で PR を作る。Mac は合流しない）。以後は新しい枝で段階 I（N-43〜N-45、止まる点 I-1）。redesign/adr-001 には足さない |

## 段階 I　手元の道具をそろえる（2026-11-06 河原さん。枝 stage-i）

- main への合流（merge commit e62f214。redesign/adr-001 は残す）の後、新しい枝 `stage-i` で行う。redesign/adr-001 には足さない
- 順：N-43 → N-44 → N-45 → 止まる点 I-1
- 試験を先に書いて赤を確かめてから緑にする。**手順書（`docs/OPERATIONS.md`）に書いたコマンドを、そのまま流す試験にする**（G-84 の「試験がコマンドのフラグまで確かめていない」を補う）
- 前の DB は起動しない。tsunagu-net は変えない

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| N-43 | 職員の登録の道具 `scripts/new_staff.py`：管理者が打ち、職員（Staff）をゲートで作る。出た職員 ID で `scripts/staff_token.py add` に続けられる形にする | 手順書のコマンドをそのまま流して職員ができる（監査ログが管理者に結ばれる）。管理者でない職員では止まる。役割の値の外は止まる || ✅ 2026-11-06：`scripts/new_staff.py`。手順書の 2 の下に「二人目からの職員を登録する」。試験 `tests/test_new_staff.py`・`tests/test_new_staff_live.py`（手順書のコマンドをそのまま流す。部品 `tests/doc_commands.py`）。台帳 G-88 |
| N-44 | 書き込みの案の点検と承認の道具 `scripts/review_proposals.py`：未確定（Pending）の一覧（古い順）、根拠の引用つきの表示、一つずつの承認と差し戻し、AuditLog への記録。承認は正典 §7 のとおり一つずつ。自己承認は `selfApproval` を付ける | 手順書のコマンドをそのまま流して：一覧が古い順、表示に引用、承認で Active・差し戻しで Inactive、AuditLog（Approve／Reject）、自分で登録したものの承認で selfApproval || ✅ 2026-11-06：`scripts/review_proposals.py`（list・show・approve・reject）。手順書の 5 の下に「書き込みの案を点検して承認する」。試験 `tests/test_review_proposals.py`・`tests/test_review_proposals_live.py`。台帳 G-89 |
| N-45 | 音声を消す日を「バックアップの日と同じ日（週に一度）」と決め、`docs/OPERATIONS.md` のバックアップの段に `purge_voice` を足す。DB を起動してから流し、終わったら止める手順にする | バックアップの段に purge_voice が、DB を起こす・止める手順の間にある || ✅ 2026-11-06：手順書の 7 の最初の枠を「起こす → purge_voice（数える・消す）→ 止める → バックアップ」に。6 は日を書き、コマンドは 7 だけに置いた。試験 `tests/test_voice_purge_day.py`（7 の枠の purge_voice の行をそのまま流す）。台帳 G-90 |
| **止まる点 I-1** | 道具 2 本を架空のデータで動かした結果（打ったコマンドと出力）を河原さんが見る | | ✅ 2026-11-06 河原さん：N-43〜N-45 と道具 2 本の動きを承認。G-88〜G-90 承認（音声を消すのは金曜日。書き込みが無ければその週の最後に書き込んだ日）。差し戻しの理由は今は作らず提案だけ（G-91）。河原さんが PR（stage-i → main、merge commit）で合流する |

## 付録　neo4j-agno-agent の共有層（7687）・shared-schema に頼っている箇所（2026-11-05 時点）

記録の文書（HANDOVER・MIGRATION_LOG・SUMMARY・ADR・台帳）と、git 管理外の跡（`neo4j_livelihood_logs/`・`.quarantine/`）は直す対象にしない。

| 箇所 | 頼っている中身 | 直すタスク |
|---|---|---|
| `.mcp.json`・`configs/claude_desktop_config.json`・`.claude/settings.local.json` | MCP `neo4j-shared`（`~/.config/nest/neo4j.env` で 7687 へ） | N-22 |
| `claude-skills/provider-search/SKILL.md` | 共有層 7687・`neo4j-shared`・shared-schema の写しの注記 | nest-support の DB からは使わない。スキルは消さない（ADR D2-4）。注記だけ N-29 |
| `claude-skills/wamnet-provider-sync/scripts/sync_providers.py`・`generate_report.py` | 既定の接続先が `bolt://localhost:7687` | 同上（スキルは消さない） |
| `scripts/check_semantic_drift.py` | shared-schema のマスター、agno の `/api/narrative/schema` | N-09（N-08 に置き換える） |
| `docs/SCHEMA_CONVENTION.md`・`docs/SEMANTIC_MODEL.md`・`docs/*.bak-*`・`docs/semantic-model-instruction.md` | shared-schema の写し（同期の対象） | N-09 |
| `claude-skills/` の neo4j-support-db・visit-prep・emergency-protocol・data-quality-agent・insight-agent | 「正は shared-schema の SEMANTIC_MODEL」の注記、「port 7687」の記述 | N-27 |
| `lib/schema_validator.py` | `VALID_NODE_LABELS_7687` などの名前（中身は個人層） | N-17（ファイルごと外した。台帳 G-49） |
| `lib/embedding.py` | agno 由来のベクトル索引名の分岐 | ✅ N-04 でファイルごと外した |
| `lib/db_operations.py`・`scripts/migrate_*.py`・`claude-skills/ecomap-generator/scripts/generate_mermaid.py` | 「`neo4j.env`（共有層 7687）より個人層を優先する」読み込みの順 | N-29（`migrate_*` は外す候補） |
| `sos/.env.example` | `NEO4J_URI=bolt://localhost:7687` | N-28 |
| `scripts/rotate_password.py`・`scripts/backup.sh`・`scripts/doctor.sh` | 共有層 7687 の説明と除外 | N-30 |
| `.env.example`・`README.md`・`docs/QUICK_START.md`・`docs/SETUP_GUIDE.md`・`docs/SETUP_GUIDE.html`・`docs/PRIVACY_GUIDELINES.md`・`CLAUDE.md`・`manifesto/MANIFESTO.md`・`manifesto/protocols/emergency.md`・`onboarding.md`・`docker-compose.yml` の注記 | 共有層・7687・neo4j-agno-agent の記述 | N-29 |
| `tests/test_db_module_consolidation.py` | neo4j-agno-agent のファイルの場所への言及 | N-17 |
| `~/Dev-Work/shared-schema/sync-schema.sh`（リポジトリの外） | `--write-prod` で nest-support の `docs/` に書き込む | 変えない（ADR 未決論点 3） |

## 段階 J　運用の試走（2026-11-06 河原さん。枝 stage-j）

- 段階 I の合流（main の merge commit。stage-i は残す）の後、新しい枝 `stage-j` で行う
- 順：G-91 の実装 → N-46 → 止まる点 J-1。N-46 は河原さんの試走の報告を待ってから動く（待っている間は何も進めない）
- 直しは手順書（`docs/OPERATIONS.md`）かコードのどちらか。どちらも試験を先に書いて赤を確かめてから緑にする
- 前の DB は起動しない。tsunagu-net は変えない
- 残る未決（河原さんの側）：G-80（Claude に実データを渡す契約の形）、療育手帳の通知の照合

| # | タスク | 先に書く試験 | 済みの判定 |
|---|---|---|---|
| G-91 | 差し戻しの理由：AuditLog に `reason`（正典 v0.12）、`review_proposals.py reject --reason`、`show` と `list --rejected` で見える。tsunagu-net への提案は G-40 の行に | 理由が一行で残る・理由が無ければ項目を置かない・空や改行は止まる・承認は理由を受け取らない。手順書のコマンドをそのまま流して show と list --rejected に理由が出る | ✅ 2026-11-06（台帳 G-92） |
| N-46 | 運用の試走：河原さんが `docs/OPERATIONS.md` を上から順に、架空のデータで実際に打つ。詰まった箇所（どの段の、どのコマンドで、何が出たか）を河原さんが知らせ、Mac が直す（Mac は横で見ない） | 知らせごとに、その詰まりを再現する試験（手順書のコマンドをそのまま流す形か、道具の試験） | ✅ 2026-11-10 段 0〜10 を通した（11-08〜11-10）。詰まり 16 件（B 6・C 8・D 2。A・E は 0）、#5 のほかは直した（#5 は L-0 の提案に）。試験 85 本を足した（DB を使わない試験 926 → 1009）。新しい道具：live_mark・submit_proposal・desktop_config・backup の count と prune。DB つきの試験は 11-10 15:03 に 1151 passed・1 failed、#16 で直して当該 1 本が通った。記録 `docs/journal/2026-11-08-n46-trial.md` |
| **止まる点 J-1** | 詰まりが無くなった状態。ここで「実データの登録を、Claude に渡さない範囲で始められる」と宣言する | | ✅ 2026-12-30 河原さんが承認し、段階 L を再開した（台帳 G-124 (7)）。実データは、契約の形が決まるまで入れない（台帳 G-80・G-117。この承認で変わらない。台帳 G-125 (a)） |


> 段階 K・L・M は、2026-12-30 に `docs/proposals/2026-11-08-stage-L-M.md`（計画 K-5 の案）から移した（河原さんの指示。台帳 G-124）。番号は案のまま K-・L-・M- とした。移すときに足したのは、段階 L の順と行 L-ア〜L-エ・L-正典、2026-12-30 の決定、済みの判定。もとの案は記録として残す。

## 段階 K　決めごとと文書（2026-11-07 河原さん。docs/ だけ・コードに触れない）

- 4 つを別々のスレッドで同時に進めた。スレッド同士は相談しない。枝は `claude/stage-k-<短い名前>`。PR は開かず push まで
- 済みの判定は、2026-12-30 に計画へ移すときに、journal と承認の記録から埋めた（台帳 G-125 (e)）

| # | タスク | 先に書く試験（できたと言える条件） | 済みの判定 |
|---|---|---|---|
| K-1 | ADR-002（Claude を入口にする）の草案 `docs/adr/ADR-002-claude-as-entrance.md`：ADR-001 と同じ形（決定・理由・却下した案・影響・未決論点）。Claude Desktop を入口にし、残すアプリは書き込み受付（ゲート MCP）と読み取り専用の照会口だけ。承認を MCP に置く（D6 の見直し）。失効・交代・修正・食い違いの案を足す。契約の形は未決論点。架空の事例 3 件を受け入れ試験として引用 | 試験は無い（文書）。条件：ADR-001 と同じ 5 つの節がある。却下した案に field-ui・職員トークン・道 C が理由つきで入っている。未決論点に契約の形がある。fixtures_kakuu_3cases.md の 3 件が受け入れ試験として引用されている | ✅ 2026-11-08 河原さんが承認（確認点 K-1）。`docs/adr/ADR-002-claude-as-entrance.md`。記録 `docs/journal/2026-11-08-adr-002.md` |
| K-2 | AI 利用についての説明と同意の文書 `docs/AI_USE_EXPLANATION_AND_CONSENT.md`（本人・家族への説明用と、専門職が確かめる一覧の二部構成）。あわせて `docs/proposals/2026-11-08-privacy-pseudonym.md`（PRIVACY_GUIDELINES への追記案。本体は変えない） | 試験は無い（文書）。条件：条番号が書かれていない（条番号の欄は【未照合・Mac で照合】）。実名・住所・電話・生年月日を渡さないと書いてある。PRIVACY_GUIDELINES 本体に差分が無い | ✅ 2026-11-07 河原さんが承認。条番号は【未照合・Mac で照合】のまま。記録 `docs/journal/2026-11-08-ai-consent.md` |
| K-3 | tsunagu-net 向けの提案文 `docs/proposals/2026-11-08-tsunagu-adr-009.md`（tsunagu-net の ADR-009 案。tsunagu-net は変えない。台帳 G-40 と同じ形）。対象が弁護士・社会福祉士で、共有の根拠（SharingBasis）がケース会議の前提になる点を踏まえた nest-support との違いの一節を含む | 試験は無い（文書）。条件：tsunagu-net のリポジトリに差分が無い。違いの一節がある。K-1 の草案を読んで書いた旨が冒頭にある | ✅ 2026-11-07 河原さんが可。tsunagu-net への持ち込みは河原さんが行う。記録 `docs/journal/2026-11-08-tsunagu-adr-009.md` |
| K-4 | tsunagu-net の SharingBasis の未照合の解消 | 条件：未照合が 0 件 | ✅ 2026-11-07 対象が既に 0 件だった（SharingBasis は main で 21 件：照合済み 20・未照合 0・本人同意 1。2026-11-07 に確認）。「未照合 11」は 10-28 の journal の古い数字。作業は不要 |
| K-5 | 実装計画に段階 L・M を足す案 `docs/proposals/2026-11-08-stage-L-M.md` | 条件：implementation-plan 本体に差分が無い。既存の表と同じ 4 列。L-1〜L-4・確認点 L-1・M-1〜M-4 がある | ✅ 2026-12-30 河原さんの指示で、この計画に移した（台帳 G-124 (7)） |

## 段階 L　書き込み受付と出力（Claude Desktop だけで、添付 → 案 → 承認 → PDF まで）

- 前提：ADR-002 の承認（2026-11-08）と、確認点 J-1 の承認（2026-12-30）
- **順（2026-12-30 河原さん。台帳 G-124。照合の文書 `docs/proposals/2026-12-30-adr-002-acceptance-check.md` の 2）**：確認点 L-0（済み）→ L-ア（済み）→ L-イ → L-1 の任意後見（効力前）→ L-ウ → L-正典 → **確認点 L-正典** → L-エ（＝L-2）→ L-1 の失効 → 交代 → 修正 → 食い違いと根拠を足す道具 → L-3 → L-4 → 確認点 L-1。正典の版上げが要らないものを先にする（L-正典 と確認点 L-正典 を L-エ の前に移した。2026-12-30 河原さん。台帳 G-127 (6)）
- 「確認点」は、既存の段の「止まる点」と同じ意味（作業を止め、河原さんに成果物を見せて可否を求める）
- **2026-12-30 の決定（台帳 G-124）で、この段の全部に掛かるもの**：(1) 案に `KeyPerson` を出すのは、原文に連絡先の指定や交代がはっきり書かれているときだけ。希望や推測では書かない (3) 年月までしか無い日付に日を補わない。職員に聞けなければ、その欄は書かず引用に残す。失効は日が決まるまで案にしない (5) 電話番号を含む引用は入口の点検で止める。登録した名前・住所・生年月日は引用の中でも伏せる。電話番号は案に入れず、管理者が端末で入れる。登録していない名前は伏せられない（限界として文書に書く）
- 試験を先に書き、赤を確かめてから緑にする。手順書に書いたコマンド・文言は、そのまま流す試験にする（段階 I の方式）
- **新規以外（失効・交代・修正・食い違い）も必ず未確定（Pending）を通す。** 直接書き換える道は作らない
- Claude は DB に書かない。書くのは書き込み受付（ゲート MCP）だけで、承認は人の身元（Staff）に結ぶ。自己承認は印を付ける（`selfApproval`）
- 段階 J が済むまで `nest/`・`field-ui/`・`scripts/`・`tests/` に触れないという制約は、確認点 J-1 の承認（2026-12-30）で外れた
- 正典（SCHEMA・SEMANTICS）を変えるときは、変更案を ADR の形（決定・理由・却下した案・影響）で書き、河原さんの承認を待つ。承認の前に変えない（2026-12-30 河原さん。行 L-正典）

| # | タスク | 先に書く試験（できたと言える条件） | 済みの判定 |
|---|---|---|---|
| 確認点 L-0 | 面接記録の形・見立ての書き方・入口の点検を、L-1 の前に河原さんが決める（提案 `docs/proposals/2026-11-10-L0-entrance-decisions.md`） | 条件：13 項目に可否がある | ✅ 2026-11-10 河原さん（台帳 G-95）。正典 v0.13 |
| L-ア | 架空の事例 3 件（Library の `fixtures_kakuu_3cases.md` v1.1）を `docs/fixtures/` に 1 事例 1 ファイルで置く。確度の印を文の直後に直し（決まりは `fixture_kakuu_haruto.md`）、【推定】を【推測】に直す。期待値の表を直す：他の機関の書面（B-3）の確度（台帳 G-124 (2)）、`Review` の行（Claude は案に出さない）、キーパーソンの行（台帳 G-124 (1)。A-1 の母・C-1 の母は、原文に連絡先の指定がはっきり書かれているかを見直す）、年月までの日付（台帳 G-124 (3)）。B-2 の印は河原さんの決定を待つ（照合の文書「決定の後に確かめたこと」） | 3 ファイルの先頭に「架空」の印がある（`tests/test_fixtures_fictional.py` と同じ決まり）。原文の節のどの印も、入口の点検の `mark_of` で期待値の確度と同じ値に読める。知らない印が無い | ✅ 2026-12-30（`docs/fixtures/kakuu_mio.md`・`kakuu_kenta.md`・`kakuu_sakura.md` と `README.md`。試験 `tests/test_fixtures_three_cases.py`。B-2・A-2 は台帳 G-126 で【伝聞】。残った論点は各ファイルの「まだ決まっていないこと」と `docs/journal/2026-12-30-L-a-fixtures.md`） |
| L-イ | 新規の案に、手帳・受給者証（`Certificate`）、診断（`Condition`）、本人の希望（`Wish`）、親の役割（`CareRole`）、年金・手当（`PublicAssistance`）、生活歴（`LifeHistory`）の欄を足す。どれも同じ案の事実の引用を根拠に指し、未確定で入る。関わりの終了予定日（`endDate`）も書けるようにする。正典の項目は足さない（足す必要が出たら L-正典 に回す） | 欄ごとに：根拠の引用が案に無ければ止まる。引用に無い数字を足すと止まる。年月までの日付は止まり、理由に「日を職員に聞く」と出る。確度を書くと止まる。通ったものは未確定。A-1 の原文で、期待値の 14 件のうち欄が無かった 8 件が案に書ける | ✅ 2026-12-30（`nest/gate/intake.py`。試験 `tests/test_intake_new_fields.py`。年のある「○月末」の換算は点検が行う＝台帳 G-127 (4)。スキル `narrative-extractor` の案の形も直した。同日の直し＝台帳 G-128：「日」の無い数字を日と読まない、和暦の換算、承認・差し戻しの DB を使う試験 `tests/test_new_fields_approve_live.py`。a8f1fdd は Mac で DB を使う試験を含めて確認済み。後の直しの DB を使う試験は流していない。`docs/journal/2026-12-30-L-i-new-fields.md`） |
| L-ウ | 他の機関の書面（`ProvisionDocument`）を書き込み受付が受ける。提供元の機関は、候補から職員が選ぶ（名前の一致だけで結ばない。N-24）。確度は二段（提供元の印と、受けた側の確度）のまま | B-3 の原文で：受けた側の確度が「伝聞」、提供元の確度が「確認済み」で未確定に入る。提供元を選ぶまでは何も書かない。書面の関わりに機関の名前を書いた案・書面の見立ては、決めるまで止まる（今のまま） | ✅ 2026-12-30（`nest/gate/provider_choice.py`、書き込み受付の `submit_proposal` → `choose_provider`。試験 `tests/test_provider_choice.py`・`test_mcp_gate_provider.py`・`test_review_provider.py`。確かめ方は「可否の画面と候補の印」＝台帳 G-132。限界：選んで渡すのは Claude のまま。同日の直し＝台帳 G-133：所在地に住所、見分けられない候補は選べない、1 字の名前は理由を返して止める、`link_organization` も同じ確かめ方（`docs/journal/2026-12-30-L-u-address-and-names.md`）。fe860fb・79bbf07 は Mac で DB を使う試験を含めて確認済み。二度目の直し＝台帳 G-134：見分ける情報（種類・サービスの種類・事業所番号）、判定は全件で。8e990da は Mac で 2097 passed・2 failed（試験の期待値が古かった。直した）。三度目の直し＝台帳 G-135：拠点の住所・種類の表示名。D-1（架空の機関だけの資源の DB。127.0.0.1:34687。台帳 G-137・G-138）を 2026-12-31 に作った。架空の 3 事例の機関は、これで候補に出る。その後の DB を使う試験は流していない。**条件 4 の半分が残っている**：原文の提供元の名前は正典に置き場所が無く、一覧と承認の表示に出せない（L-正典 (i)）。DB を使う試験 `tests/test_provider_choice_live.py` は流していない。Claude Desktop での確かめはしていない。`docs/journal/2026-12-30-L-u-provider-choice.md`）。**2026-12-31：確かめ方を、受付が Mac に出す窓に切り替えた（案 B。台帳 G-148。`nest/gate/window.py`。計画 `docs/proposals/2026-12-31-plan-b-window-choice.md`）。** 道具は選んだ機関を受け取らず、候補の中身を Claude に返さない。窓は合わせて 110 秒、書き込みは 10 秒まで。本物の窓の確かめ（Mac）と DB を使う試験は、まだ） |
| L-正典 | 正典の変更案を ADR の形（決定・理由・却下した案・影響）で書く。中身：(a) `ChangeProposal` を一つのラベルにする（v0.15。関係 `TARGETS`、列挙 `changeKind`）。操作の記録の種類に `Expire` は足さない (b) 案に書ける続柄に `KeyPerson` を足す範囲（SEMANTICS SEM-REC-06。台帳 G-124 (1)）と、既にいる人に続柄を足す案（キーパーソンの指定は、職員の補足メモを引用した案で行う。専用の道具は作らない。台帳 G-127 (3)） (c) 失効した禁忌・推奨ケアの読み方（`validTo` が今日以前なら失効、先の日ならその日まで有効） (d) 確度の印の付け方を SEMANTICS に書く：他の機関から得た内容は、口頭・書面・職員による要約のどれでも伝聞。職員が現物で直接確かめた事実は確認済み（2026-12-30 河原さん。台帳 G-126） (e) SEM-REC-04 の「`PROVIDED_BY` の無い `Agency` は記録者の観察と表示する」の直し：他の機関から口頭で聞いた記録（主治医への電話など）が「記録者の観察」と出ないように、記録の種類（`recordKind`）と話した人（`TOLD_BY`）で分ける案（`docs/journal/2026-12-30-L-a-fixtures.md`）。確度と情報源を並べて出す書き方（例：伝聞・機関から）も同じ所に書く (f) 2026-12-30 の決定を SEMANTICS に書く（台帳 G-127）：証明書と、他人の判断が書かれた書面の区別、印の無い家族の文書は「確度の記載なし」のまま情報源を並べる、職員の補足メモ、年のある「○月末」の換算 (g) 職員が推奨ケア・親の役割の優先度を入れる方法を、修正の案（`ChangeProposal`）に含める（台帳 G-129 (3)） (h) 原文に書かれた、機関の名前の無い関わり（任意後見の効力前で受任者が書かれていないもの）の確度は根拠の記録の確度を写す、と SEMANTICS に書く。受任者が人のときに、その人に結ぶ案の形（台帳 G-129 (b)(d)）。任意後見（効力前）の読み方の決まり（止めるもの、通った案に出す注意。台帳 G-130）と、令和 8 年法律第 45 号の施行で要る見直し（効力が生じるのが任意後見開始の審判の日に変わるので、「監督人はまだ選任されていない」を効力前の根拠にする決まりを直す） (i) 書面の提供元の、原文に書かれた名前の置き場所（案：関係 `PROVIDED_BY` に任意の項目 `nameInDocument`）。未確定の一覧と承認の表示で、原文の名前と職員が選んだ機関を並べて出すため（台帳 G-132。河原さんの条件 4）。**修正の案の中身に「有効な記録を根拠に、事実だけを足す」を入れる**（2026-12-31 河原さん。台帳 G-145）：引用はもう入っているが、そこから作るべき事実（禁忌など）を案に入れ忘れた場合、記録を承認した後では足せない（同じ書面の同じ引用で止まるため。書面の受付）。安全に関わるので、失効・交代・修正を作るときに必ず入れる | 試験は無い（文書）。条件：ADR の 4 つの節がある。正典・コードに差分が無い | |
| **確認点 L-正典** | 河原さんが変更案の可否を決める。可なら、試験を先に書いて正典を版上げする（`check_drift.py` でずれ 0 件） | 条件：可否がある。承認の前に正典が変わっていない | |
| L-エ | 承認・差し戻しを書き込み受付に入れる。**中身は下の L-2 の行。** L-1 の失効・交代・修正より先に行う（Claude Desktop だけで通すための条件）。**このときに、端末の道具（`review_proposals.py`・`pseudonymize.py`）が資源の DB の停止で早く止まるか・新しい文を出すかを見直す**（今は変えていない。2026-12-31 河原さん。台帳 G-141）。**承認・差し戻しは、初めから受付が出す窓（文とボタンの窓）で作る**（`nest/gate/window.py` の部品を使う。Return キーだけで承認にならない。窓は書き込みと合わせて 120 秒より内側。2026-12-31 河原さん。台帳 G-145・G-147・G-148） | L-2 の行のとおり | |
| L-照会口 | **実データを入れる前に終える条件**（契約の形、Mac を操作する道具の無い環境と並ぶ。2026-12-31 河原さん。台帳 G-146・G-148）。個人の照会口（`read_personal_cypher`）が、差し戻しの理由（`AuditLog.reason`。職員が自由に書く文）を返さないようにする。二段で止める：(1) 照会の文に `.reason` があるときは、`NgAction` か `RetentionDecision` のラベルが書かれ、`AuditLog` が書かれていないときだけ流す。それ以外は流す前に止める（ラベルの無い照会も止める） (2) 返す値のうち、差し戻しの理由とそっくり同じ文字列を伏せ、返す `AuditLog` から `reason` を外す。案 B の後に作る。弱い所（禁忌の理由がたまたま同じ文だと伏せられる）の避け方は決まった。**河原さんの決定（2026-12-31）：(ア)。** 差し戻しの記録から来た値だけを外す。禁忌（`NgAction`）の理由は、差し戻しの理由と同じ文でも必ず読めることを試験で確かめる。作るのは案 B の合流の後で、先に計画を見せて可否を求める。（計画 `docs/proposals/2026-12-31-plan-b-window-choice.md` の 4） | 試験を先に書く。差し戻しの理由が、照会口のどの道からも返らない。今あるスキルの照会（15 本ほか）が止まらない。禁忌の理由（`NgAction.reason`）は今までどおり読める | ✅ 2026-12-31 作った（`nest/mcp_guard.py`。台帳 G-150）。河原さんが Mac で見つけた今の main の穴（項目の名前を字の番号で書く形・`.*` を後ろに置く形・関数の名前を囲む形）も、同じ直しでふさいだ。DB を使わない試験は通った。Mac の検品の後に、試験の誤り 2 か所を直し、見えない文字を止める備えと、保存の判断の理由の試験を足した。**PR #45 で main に合流。Mac で DB を使う試験を含め 2552 合格・失敗 0（2026-12-31。台帳 G-151）** |
| L-1 | 未確定の案を出す機能（5 種）：新規、失効（`validTo` を書く）、交代（KeyPerson の `until`／`since`。正典 §4.3）、修正、食い違い（`CONTRADICTS` を張る）。**済んだのは新規の一部**（記録・禁忌・推奨ケア・面接記録・関わり・新しい人と続柄。書き込み受付の MCP `nest-gate`。台帳 G-96〜G-102）。**任意後見の効力前は 2026-12-30 に済み**（`VoluntaryGuardianshipContracted`。正典は変えていない。試験 `tests/test_intake_voluntary_guardianship.py`。台帳 G-129。e4bc808 は Mac で DB を使う試験を含めて確認済み。同日に判定の抜けを直した＝台帳 G-130。直しの後の DB を使う試験は流していない）。**残り**：失効・交代・修正（確認点 L-正典 の後）、食い違いの案と、既にある事実に根拠の記録を足す道具（確度の積み上げ）。**失効を作るときは、読み取りのスキルも同時に直す**：失効した禁忌・推奨ケアを黙って落とさず、「失効（日付）」として有効なものと分けて出す。失効日が先の日なら、その日までは有効として出す（`emergency-protocol` を含む。2026-12-30 河原さん。台帳 G-124 (4)）。書き込み受付（ゲート MCP）が受け、検査を通ったものだけ Pending で入れる。**修正の案の中身に「有効な記録を根拠に、事実だけを足す」を入れる**（2026-12-31 河原さん。台帳 G-145）：引用はもう入っているが、そこから作るべき事実（禁忌など）を案に入れ忘れた場合、記録を承認した後では足せない（同じ書面の同じ引用で止まるため。書面の受付）。安全に関わるので、失効・交代・修正を作るときに必ず入れる | 架空の事例で：5 種とも Pending で入り、Active にならない。失効は対象の `validTo` が承認まで変わらない。交代は前の `until` と新しい `since` が承認で同時に入る。失効の後、緊急時の表示に、失効した禁忌が「失効（日付）」として有効なものと別に出る（消えない）。失効日が明日以降なら有効の側に出る。日が決まらない失効は案にならない。食い違いは両端が存在しなければ止まる。根拠（`EVIDENCED_BY`）の無い禁忌・推奨ケアは止まる。他の本人のノードには触れない。**Claude は Review を案に出さない（Review は職員が作る）**：案に Review が含まれていると止まり、Review は案の種類に無い | 一部 ✅ 2026-11-10〜12（新規の一部。記録 `docs/journal/2026-11-11-stage-L-trial-fixes.md`）。残りは上のとおり |
| L-2 | 承認・差し戻しの MCP 化：`review_proposals.py` の振る舞い（一覧は古い順、根拠の引用つき表示、一件ずつの承認と差し戻し、自己承認の印、差し戻しの理由、AuditLog）を MCP の機能として持つ。承認は Staff に結ぶ。まとめて承認はできない。承認は、直前に同じ対象の引用を出した印が無いと動かない（ADR-002 D2）。差し戻しは理由が無いと動かない（ADR-002 D4。今の端末の道具は任意）。食い違いの裁定（`resolve_contradiction`）もここ。**引用を返すところ（`show_pending`・照会口の `read_quote`・端末の `show`）は、登録した名前・電話・住所・生年月日を引用の文の中でも伏せる。登録していない名前は伏せられないことを、手順書に限界として書く（台帳 G-124 (5)）。電話番号を含む引用は入口の点検で止める。****`show_pending` は `PROVIDED_BY` の無い `Agency` の記録を「記録者の観察」と表示する（確認点 L-0 の決めごと 7 の条件）** | 架空の事例で：一件ずつしか承認できない（複数 ID を渡すと止まる）。引用を出した印が無い承認は止まる。理由の無い差し戻しは止まる。登録した名前を含む引用が、伏せ字で返る。電話番号を含む引用の案は入口で止まり、何も書かれない。承認で Active、差し戻しで Inactive と理由が残る。AuditLog（Approve／Reject）が承認者の Staff に結ばれる。自分で出した案の承認に `selfApproval` が付く。Staff でない呼び出しは止まる。読み取り専用の照会口からは承認できない。ADR-001 D6 を見直した旨が ADR-002 に書いてある | |
| L-3 | 支援の輪の確認事項スキル：`oya-inai-keikaku-soudan` の `docs/支援の輪の確認事項.md`（v1.0・7 章 27 項目）を基に、読むだけ・PDF で出す。DB に書かない。確認していない項目は「未確認」、確認して無いものは「確認済み（0 件）」と区別する（誰がいつ確認したかを添える）。**出力は `PROVIDED_BY` の無い `Agency` の記録を「記録者の観察」と表示する（確認点 L-0 の決めごと 7 の条件）**。**支援の方針の水準の見立て（例：後見人の候補は兄ではなく姉とみる、この人を鍵になる人とみる）は、DB に置かず、出力の中に「記録者の見立て」として書くだけにする（2026-12-30 河原さん。台帳 G-124 (6)）。失効した禁忌は「失効（日付）」として分けて出す（台帳 G-124 (4)）** | 架空の事例で：27 項目すべてが出力に現れる。0 件を「なし」と言い切らない（確認の記録があるときだけ「確認済み」）。実名・電話・住所・生年月日が PDF に出ない。DB に書き込みが起きない（書き込みの件数が前後で同じ）。記録者の見立ては出力にだけ現れ、DB に入らない。元資料の章・項目の数（7 章 27 項目）を確かめた記録がある（上の 3） | |
| L-4 | 定型の頼み方：各スキルの冒頭に四つ（案の出し方・承認の頼み方・照会の頼み方・PDF の頼み方）を置く。専門職が一語目から迷わない形にする | 架空の事例で、四つの頼み方をそのまま Claude Desktop に言って、意図したスキルが動く（`doctor.sh` の点検と、スキルの冒頭に四つがあることの試験） | |
| **確認点 L-1** | 河原さんが、架空の事例 3 件（Library の fixtures_kakuu_3cases.md）で、添付 → 案 → 承認 → PDF まで一通りを Claude Desktop だけで通す。出力は PDF の所在・件数・試験結果だけを報告し、DB の中身は貼らない | 条件：3 件とも最後まで通る。詰まった箇所の一覧がある。ADR-002 の受け入れ試験（K-1）がすべて緑 | |

### L-2 で決める論点（2026-11-11 の確かめから。記録は `docs/journal/2026-11-11-stage-L-trial-fixes.md`。2026-12-30 の時点で 1・2・4・5・6 は未決）

1. 差し戻した禁忌と同じ内容を新しい根拠で出し直すと、別の 1 件として入り、承認後は同じ内容が Active と Inactive で二つになる。根拠も分かれる。承認のときに前の根拠を新しい方に結び直す手段（または出し直しを L-1 の「修正」として扱う形）をどうするか
2. 危険度（`riskLevel`）が分からないときの値が無い（3 値から選ぶしかない。試走では安全側で LifeThreatening）。値を足すなら正典の変更で、河原さんの承認が要る
3. （2026-11-11 河原さんの決めごとで作った。journal の「L-1 の残り」）関わりにサービスの種類を書く欄が案の形に無い。正典の `Involvement.serviceTypeName` はあるが、入口の点検が受けない。機関を候補から選ぶ操作では埋まらない（書き込み受付は推定の候補を渡さず、候補は区域の窓口だけで事業所は出ない）。案の形に足すか、事業所を選ぶ操作と合わせるかを決める
4. （2026-11-12 河原さん）語りから、すでに終わった関わりを作る形。今は名前のある関わりに `Ongoing` だけを書け、終わった値は止める（台帳 G-98）。終わりの日が年月日まで無いとき、終わっているのに承認で有効（`Active`）になることを、承認の流れと合わせて決める（案 B：`endDate` は年月日まであるときだけ・承認で `Active`、SCHEMA §4.3 の一文を交代・終わりの場面に限る。案 C：承認で `Inactive`）
5. （2026-11-12 河原さん）照会 13（未確定の一覧）は古い順に並べ、照会口の返す上限（500 行）を超えると、新しいものが返らない。本人で絞って見るのを基本にするか（今のスキルは本人で絞らない）を決める
6. （2026-11-12 河原さん）自分で出したものを自分で承認することは、止めずに記録だけ残す（AuditLog と APPROVED の selfApproval）今の作りでよいか

## 段階 M　導入と引継ぎ（専門職一人＋管理者）

- 前提：確認点 L-1 の承認。順：M-1 → M-2 → M-3 → M-4。M-2 には、前の人の `Staff` を無効にする道具が要る（今は無い。照合の文書の「引継ぎ」の行）
- 属人化してよいのは入口だけ。データと引継ぎは属人化させない（ADR-002）。引継ぎの手順は、次の一人が管理者の手順書だけで立ち上げられることで確かめる
- 実データは、契約の確認の記録がそろうまで Claude に渡さない（`docs/external-api.md`）。M-3 は一時 DB でラベルと件数だけを見る

| # | タスク | 先に書く試験（できたと言える条件） | 済みの判定 |
|---|---|---|---|
| M-1 | 起動・停止・バックアップを一つのコマンドにする（例：`scripts/nest.sh start`／`stop`／`backup`）。起動の前に前の DB が動いていないことを確かめ、起動の後に 127.0.0.1 だけで待ち受けていることを確かめる。`--remove-orphans` は使わない。停止はバックアップの後 | 偽の docker で：start は前の DB が動いていると止まる。stop が必ず down を呼ぶ。backup は起動していなければ起こして、取って、止める。`doctor.sh` の点検項目と矛盾しない。手順書に書いたコマンドをそのまま流す試験 | |
| M-2 | `docs/OPERATIONS.md` を「専門職一人＋管理者」向けに書き直し、**引継ぎの章**を足す。職員トークン・画面の段（廃止するもの）を外す。引継ぎの章：管理者の交代、専門職の交代（次の一人に渡す手順）、承認者の身元の付け替え、バックアップの所在と戻し方、契約の確認の記録の所在 | 手順書に各段があり、段ごとに doctor の項目または「人が確かめる」が書かれている。廃止した道具（field-ui・職員トークン）への言及が残っていない。引継ぎの章の手順を架空の次の一人で通せる（確認点で河原さんが確かめる）。専門用語に一行の説明がある | |
| M-3 | 旧ダンプの件数確認：一時 DB を起こし、旧ダンプを戻して、ラベルと件数だけを見る。新 nest-support に引き継ぐものを判定する（引き継ぐ・捨てる・河原さんに聞く）。中身は読まない・貼らない | 一時 DB で：ラベルごとの件数の表だけが出る。実名・住所などの中身が出力に無い。終わったら一時 DB を止めて消し、`docker ps` に残らないことを確かめる。判定の表が台帳に載る。旧 DB（`neo4j_data/` など）は河原さんの承認なしに起動しない。**実データを含みうるので、クラウドでは行わず Mac のスレッド（Remote Control）で行う** | |
| M-4 | 契約の形（個人向け／事業者向け）が決まったら、それに合わせて移行する：`docs/external-api.md` の記録・`docs/EXTERNAL_API_SETUP.md`・`docs/AI_USE_EXPLANATION_AND_CONSENT.md` を新しい形に直す | 契約の形は ADR-002 の未決論点。決まるまで着手しない（条件が整うまで行を保留）。決まった後：契約の確認の記録が新しい形で `egress.authorize` を通る。説明と同意の文書の「確かめること」が契約の形と合っている | |
| **確認点 M-1** | 河原さんが、管理者の手順書だけで、次の一人（架空）を立ち上げる引継ぎを通す。旧ダンプの判定表を見る | 条件：引継ぎが手順書だけで通る。M-3 の判定表を河原さんが承認する。M-4 が保留のままなら、実データの登録を始めない | |
