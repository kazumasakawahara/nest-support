"""個人の側の読み取りの MCP（N-22）。新しい個人の側（127.0.0.1:37687）にだけつなぐ。

歯止めは nest/mcp_guard.py（読み取り以外・LOAD CSV・許可外の手続き・読めない計画を実行前に拒否。行は 500 行まで）。
個人の側では、実名・かな・電話・住所（Residence.address）・生年月日と、記録の原文（text）を返さない。
差し戻しの理由（AuditLog.reason。職員が自由に書く文）も返さない（2026-12-31 河原さん。台帳 G-150）。
引用（quote）は read_quote で求めたときだけ、上限の字数まで返す（台帳 G-42 (1)）。
取り消した・差し戻した記録（状態が Inactive）の引用は、read_quote では返さず、状態だけを返す（2027-01-01 河原さん。台帳 G-170）。
どの道具も、NEXT-02 の歯止めがそろうか、架空の印のある DB のときだけ動く（台帳 G-54 (3)）。
名前を受け取る道具は作らない。名前から仮名を引くのは Claude の外で行う（台帳 G-42 (2)）。
support_circle_pdf は、「支援の輪の確認事項」を本人ごとに PDF にして、手元のフォルダに置く（2027-01-02 河原さん。台帳 G-187）。
読むだけで、DB に書かない。返すのは、ファイルの所在と件数だけ（紙の中身は返さない）。

起動（.mcp.json から）：uv run --quiet python -m nest.mcp_personal
"""
from pathlib import Path

from nest import canon, mcp_entry, mcp_guard

REPO = Path(__file__).resolve().parents[1]
server = mcp_entry.Server("nest-personal")
# 取り消した・差し戻した記録の引用は、DB から持ってこない
QUOTE_QUERY = ("MATCH (r:Record {recordId: $id}) "
               "RETURN CASE WHEN r.status = 'Inactive' THEN null ELSE r.quote END AS q, r.status AS status")
WITHHELD = "取り消した・差し戻した記録の引用は返さない。この記録を根拠に引かない"


@server.tool()
def read_personal_cypher(query: str, params: dict | None = None) -> dict:
    """個人の側に読み取りの Cypher を流す。読み取り以外は拒否する。実名・かな・電話・住所・生年月日は返さない。
    差し戻しの理由（操作の記録の reason）も返さない。禁忌・保存の判断の理由は、ラベルを書いた照会で 変数.reason の形で読む。
    返すのは {"rows": 行の一覧, "truncated": 上限で切れたか, "maxRows": 上限（500）}。"""
    from nest import connections
    connections.probe("personal")
    with connections.driver("personal") as d:
        mcp_guard.require_personal_allowed(d)
        return mcp_guard.run_read_meta(d, query, params, personal=True)


@server.tool()
def read_quote(record_id: str) -> dict:
    """記録（Record）の引用を、上限の字数までで返す。原文全体（text）は返さない。実名と同じ文字列は伏せる。
    記録の状態（status）も返す。取り消した・差し戻した記録（Inactive）の引用は返さず、状態だけを返す（withheld が真）。
    その記録を、根拠として引かない。"""
    from nest import connections
    connections.probe("personal")
    with connections.driver("personal") as d:
        mcp_guard.require_personal_allowed(d)

        def work(tx):
            rows = list(tx.run(QUOTE_QUERY, id=record_id))
            values = frozenset(list(tx.run(mcp_guard.SENSITIVE_VALUES, names=list(mcp_guard.SENSITIVE)))[0]["vs"])
            return rows, values
        with d.session(database="neo4j") as s:
            rows, values = s.execute_read(work)
    if not rows:
        return {"recordId": record_id, "found": False}
    status = rows[0]["status"]
    if status == "Inactive":  # 照会の文が引用を返してきても、ここで出さない
        return {"recordId": record_id, "found": True, "status": status, "withheld": True, "note": WITHHELD}
    out = mcp_guard.cap_quote(rows[0]["q"])
    out["quote"] = mcp_guard.to_plain(out["quote"], True, values)
    return {"recordId": record_id, "found": True, "status": status, **out}


@server.tool()
def support_circle_pdf(display_code: str, items: dict | None = None) -> dict:
    """「支援の輪の確認事項」（v1.1。7 章 28 項目）を、本人（仮名）ごとに PDF にして、手元の決まったフォルダに置く。読むだけで、DB に書かない。
    items は、項目の番号（"1-1"〜"7-5"。2 章は "2-1"〜"2-5"）ごとに {"known": [{"text": 短い文, "recordId": "REC-…"}], "view": 見立ての案}。
    答え（はい・一部・いいえ・当てはまらない）・確度・聞いた日は渡さない（答えは職員が紙に書く。確度などは道具が記録から読む）。
    recordId は、この本人の、承認済みの記録だけ。禁忌・確認の状況・今の件数は、道具が DB から読んで並べる。
    返すのは、ファイルの所在と件数だけ（紙の中身は返さない）。止まったときは、理由だけを返し、何も作らない。"""
    from nest import connections, support_circle as sc
    items = {} if items is None else items
    try:
        errors = sc.check(display_code, items)
        if errors:
            raise sc.Stop(errors)
        connections.probe("personal")
        with connections.driver("personal") as d:
            mcp_guard.require_personal_allowed(d)
            with d.session(database="neo4j") as s:
                world = s.execute_read(lambda tx: sc.read_world(tx, display_code, sc.record_ids(items), sc.person_ids(items)))
        return sc.make(display_code, world, items)
    except sc.Stop as stop:
        raise mcp_entry.Told("止めた。何も作っていない：\n" + "\n".join("- " + e for e in stop.errors)) from None


@server.tool()
def personal_schema() -> dict:
    """個人の側のスキーマ（正典 docs/SCHEMA.md の machine-check JSON）。"""
    c = canon.load(REPO / "docs" / "SCHEMA.md")
    return {"version": c["version"], "nodes": c["personal"]["nodes"], "relationships": c["personal"]["relationships"],
            "enums": c["enums"], "notReturned": list(mcp_guard.SENSITIVE)}


if __name__ == "__main__":
    server.run()
