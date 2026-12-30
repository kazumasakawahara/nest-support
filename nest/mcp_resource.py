"""資源の側の読み取りの MCP（N-22）。新しい資源の側（127.0.0.1:38687。tsunagu-net の書き出しの写し）にだけつなぐ。
2026-12-31（D-1。台帳 G-137）：向き先が架空（NEST_RESOURCE_TARGET=fictional）のときは、架空の機関だけの資源の DB
（127.0.0.1:34687）を読む。どちらでも、開く前に二つの DB の架空の印を確かめる（nest/resource_target.py）。

歯止めは nest/mcp_guard.py。資源の側は公開情報なので伏せ字はしない。nest-support は資源の側に書かない（読み込みは N-23 の道具だけ）。

起動（.mcp.json から）：uv run --quiet python -m nest.mcp_resource
"""
from mcp.server import MCPServer

from nest import mcp_guard

server = MCPServer("nest-resource")


@server.tool()
def read_resource_cypher(query: str, params: dict | None = None) -> dict:
    """資源の側（公開情報）に読み取りの Cypher を流す。読み取り以外は拒否する。
    返すのは {"rows": 行の一覧, "truncated": 上限で切れたか, "maxRows": 上限（500）}。"""
    from nest import resource_target
    with resource_target.driver() as d:
        return mcp_guard.run_read_meta(d, query, params, personal=False)


@server.tool()
def resource_version() -> dict:
    """資源の側に読み込んだ一式の版と指紋（N-23 の記録）。照会の結果に添えて示す。読み込んでいなければ loaded: false。
    向き先が架空（練習用）のときは、一式の記録ではなく、架空の機関だけの DB を読んでいることを返す（target: fictional）。"""
    from nest import resource_load, resource_target
    now = resource_target.describe()
    if now["target"] == "public":
        return resource_load.read_record() or {"loaded": False}  # 今までと同じ（DB は開かない）
    with resource_target.driver():
        pass  # 印が合わなければ、ここで止まる
    return dict(now, loaded=False, note="tsunagu-net の一式ではない。架空の機関だけ（docs/fixtures/resource_kakuu.json）")


if __name__ == "__main__":
    server.run()
