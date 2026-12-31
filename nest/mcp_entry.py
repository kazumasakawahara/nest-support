"""受付と照会口の共通の入口（2026-12-31 河原さん。台帳 G-140）。

mcp の部品は、ToolError 以外の例外を「Error executing tool <名前>」だけに置き換える（知らない例外の文を外に出さないため）。
そのままでは、分かっている止まり方の理由も Claude Desktop に届かない。ここで、決まった止まり方だけを ToolError に変える。

理由が届くもの（文は nest の中で作ったもの。DB の返した文・設定の値・パスワードは入らない）：
- 資源の側の止まり方（resource_target.Stop・Unreachable・Misconfigured）
- 短い確かめで、つながらなかった（connections.Down）
- 向き先・設定の誤り（connections.SettingError。値を含まない文 public を出す）
- 入口が「出してよい」と決めた止まり方（Told。職員 ID の設定の誤りなど）
- DB の認証の誤り・途中で切れた接続（決まった文だけ。DB の返した文は出さない）
ほかの例外は、今のとおり変えない（外には「Error executing tool <名前>」だけが出る）。
端末の道具はここを通らない。
"""
import functools

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

WRONG = "DB の設定が合わない（パスワードなど。%s）。管理者が確かめる"
LOST = "DB につながらない（%s）。管理者が DB の起動を確かめる"


class Told(RuntimeError):
    """理由を外に出してよい止まり方。文に、設定の値や個人の情報を入れない。"""


def reason(e):
    """外に出してよい理由の文。出してはいけない例外なら None。"""
    from neo4j.exceptions import AuthError, ServiceUnavailable

    from nest import connections, resource_target
    if isinstance(e, connections.SettingError):
        return e.public
    if isinstance(e, (resource_target.Stop, connections.Down, Told)):
        return str(e)
    if isinstance(e, AuthError):
        return WRONG % type(e).__name__
    if isinstance(e, ServiceUnavailable):
        return LOST % type(e).__name__
    return None


def told(fn):
    @functools.wraps(fn)
    def inner(*args, **kw):
        from nest import resource_target
        token = resource_target.QUICK.set(True)  # 資源の側は、開く前に数秒でつながるかを確かめる
        try:
            return fn(*args, **kw)
        except ToolError:
            raise
        except Exception as e:
            text = reason(e)
            if text is None:
                raise
            raise ToolError(text) from None
        finally:
            resource_target.QUICK.reset(token)
    return inner


class Server(MCPServer):
    """道具を登録するときに、決まった止まり方を理由つきにする。`@server.tool()` が返す関数は元のまま（試験と端末から直接呼べる）。"""

    def add_tool(self, fn, *args, **kw):
        return super().add_tool(told(fn), *args, **kw)
