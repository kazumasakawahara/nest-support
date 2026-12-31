"""資源の側を開く所（2026-12-31 河原さん。D-1。台帳 G-137・G-138）。資源の側の DB を開くのは、ここだけ。

資源の側の向き先は二つ（nest/connections.py）：公開情報の資源の DB（既定）と、架空の機関だけの資源の DB（架空の 3 事例の通し用）。
開くたびに、二つの DB の架空の印を読み、合わなければ、資源の側を読む前に止まる。

| 向き先 | 個人の側の架空の印 | 資源の側の架空の印 | 結果 |
| 架空 | あり（実データの印は無い） | あり | 動く |
| 架空 | 無い、または実データの印がある | — | 止まる |
| 架空 | あり | 無い | 止まる |
| 公開 | 見ない | 無い | 動く（今までと同じ） |
| 公開 | 見ない | あり | 止まる（公開の DB に架空の機関が入っている） |

- 印を読めないとき（DB が起きていない）は、「印が無い」とは扱わず、止まる。公開の DB に黙って切り替えない
- つながらないこと（Unreachable）と、印が合わないこと（Stop）は、別の理由（2026-12-31 河原さん。台帳 G-139）。
  向き先が公開のときは「資源の DB が起きていない。管理者が起動する」と出し、「公開に戻すには」は出さない
- 実データの DB（台帳 G-117）と架空の資源の DB は組み合わせられない。実データの印はまだどの DB にも無いので、
  今は「個人の側に架空の印が無ければ止まる」で足りる
- 架空の機関を入れるのは、人が端末で流す道具（scripts/load_fictional_resource.py）だけ。ここにも、受付にも、照会口にも、入れる道は無い
"""
from contextlib import contextmanager

from nest import connections, db_marks

LABELS = {"public": "公開情報の資源の DB", "fictional": "架空の機関だけの資源の DB（練習用）"}
BACK = ("公開に戻すには、端末の道具は NEST_RESOURCE_TARGET を付けずに流し、Claude Desktop は "
        "uv run python scripts/desktop_config.py public を打って起動し直す")


class Stop(RuntimeError):
    """資源の側を読まずに止まる理由。"""


class Unreachable(Stop):
    """つながらない（DB が起きていない）ので止まる。印が合わないこととは別の理由。cause は元の例外。"""

    def __init__(self, message, cause):
        super().__init__(message)
        self.cause = cause


DOWN = "資源の DB が起きていない（%s）。管理者が起動する"


def describe():
    target = connections.resource_target()
    return {"target": target, "label": LABELS[target]}


def _marks(read, driver, side, target):
    try:
        return read(driver)
    except Exception as e:
        if target == "public":
            raise Unreachable(DOWN % type(e).__name__, e) from None
        raise Unreachable("%sの印を読めない（%s）。印が無いとは扱わず、止まる。%s" % (side, type(e).__name__, BACK), e) from None


def require(personal_driver, resource_driver, target=None):
    """二つの DB の印が、向き先と合うかを確かめる。合わなければ Stop。資源の中身も個人の中身も読まない。"""
    target = connections.resource_target() if target is None else target
    if target not in LABELS:
        raise Stop("資源の側の向き先 %r は使えない（public か fictional）" % (target,))
    marked = _marks(db_marks.read_resource, resource_driver, "資源の側", target)
    if target == "public":
        if marked:
            raise Stop("向き先は公開なのに、資源の側に架空の印（%s）がある。公開の資源の DB に架空の機関が入っているので読まない。"
                       "管理者が資源の DB を確かめる" % db_marks.FICTIONAL_RESOURCE)
        return None
    marks = _marks(db_marks.read, personal_driver, "個人の側", target)
    if marks["real"] or not marks["fictional"]:
        raise Stop("向き先は架空の資源の DB なのに、個人の側に架空の印（%s）が無い（または実データの印がある）。"
                   "架空の資源の DB は、練習用の個人の DB とだけ使う。%s" % (db_marks.FICTIONAL, BACK))
    if not marked:
        raise Stop("向き先は架空の資源の DB なのに、資源の側に架空の印（%s）が無い。架空の機関を入れる道具"
                   "（scripts/load_fictional_resource.py）を流していないか、別の DB につながっている。%s"
                   % (db_marks.FICTIONAL_RESOURCE, BACK))
    return None


def _open(side, target):
    try:
        return connections.driver(side)
    except Exception as e:
        if target != "fictional":
            raise Unreachable(DOWN % type(e).__name__, e) from None
        raise Unreachable("架空の資源の DB に向いているが、起きていないか、つながらない（%sの DB）を開けない（%s）。%s" % (
            "個人の側" if side == "personal" else "資源の側", type(e).__name__, BACK), e) from None


@contextmanager
def driver(personal_driver=None):
    """資源の側の接続。印を確かめてから渡す。personal_driver が無く、向き先が架空のときは、印を読むためにだけ個人の側を開く。"""
    target = connections.resource_target()
    with _open("resource", target) as r:
        if target == "fictional" and personal_driver is None:
            with _open("personal", target) as p:
                require(p, r, target)
        else:
            require(personal_driver, r, target)
        yield r
