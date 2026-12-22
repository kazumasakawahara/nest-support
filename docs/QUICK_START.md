# クイックスタート

- 版：2026-11-06（計画 N-29。ADR-001 の作り直しの構成に合わせて書き直した。Mac で確かめた手順。Windows は確かめていない）
- はじめての方は `docs/MANUAL.md`（導入ガイドと取扱説明書）。詳しい手順は `docs/SETUP_GUIDE.md`
- 2026-12-23：DB を使う試験の向き先（試験用の DB だけ。台帳 G-103）、最初の管理者、Claude Desktop のつなぎ方を今の手順に合わせた

## 要るもの

| ツール | 用途 |
|---|---|
| Docker Desktop | Neo4j を二つ動かす（個人の側・資源の側） |
| uv | Python の環境と試験 |
| Claude Desktop か Claude Code | スキルと読み取りの MCP |

## 手順

枠の中の `#` から後ろは説明なので、打たないでください。

```bash
# 1. 取ってきて、環境を作る
git clone https://github.com/kazumasakawahara/nest-support.git
cd nest-support
uv sync

# 2. 接続の設定のファイルを作る（リポジトリの外。中身は自分で書き、人に見せない）
mkdir -p ~/.config/nest
#    ~/.config/nest/neo4j-redesign.env に NEST_PERSONAL_PASSWORD と NEST_RESOURCE_PASSWORD を書き、
chmod 600 ~/.config/nest/neo4j-redesign.env

# 3. DB を起動する（127.0.0.1 だけで待ち受ける）
docker compose --env-file ~/.config/nest/neo4j-redesign.env up -d

# 4. 正典の制約を個人の側に作る（既定は流す文を出すだけ）
uv run python scripts/apply_schema.py --write

# 5. 資源の側に tsunagu-net の配布の一式を読み込む（MANIFEST.json の指紋を確かめる）
uv run python scripts/load_resource.py --bundle <配布の一式のフォルダ> --write

# 6. 最初の管理者を作る（職員 ID が出る。一度だけ）
uv run python scripts/bootstrap_admin.py --name "事務局"

# 7. 点検と試験
./scripts/doctor.sh                   # 環境の点検（スキルのリンクを張ってから。下の「Claude からつなぐ」）
uv run pytest -q                      # DB を使わない試験

# 8. 使い終わったら止める
docker compose --env-file ~/.config/nest/neo4j-redesign.env down
```

DB を使う試験は、試験用の DB だけで流します（手順は `docs/OPERATIONS.md` の 10）。

## Claude からつなぐ

- Claude Code：リポジトリの `.mcp.json` に `nest-personal`・`nest-resource` がある。リポジトリで Claude Code を開けば使える
- Claude Desktop：`uv run python scripts/desktop_config.py add` で照会口と書き込み受付を足し、`uv run python scripts/gate_staff.py set --staff STF-…` で案を出す職員を決める（`docs/OPERATIONS.md` の 4.5）
- スキル：`claude-skills/` の中のスキルを `~/.claude/skills/` にリンクする（コマンドは `docs/SETUP_GUIDE.md` の 7）
- 個人の側の MCP は、外に送る前の確認（`docs/external-api.md` NEXT-02 の設定と記録）がそろうか、架空の印のある DB のときだけ動く

## 最初に話しかける例（架空）

```
C-ZZZZZZ さんの禁忌を見せて
```

```
次の面談の記録（架空）から、書き込みの案を作って。DB には書かないで。
```
