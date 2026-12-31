"""開く前に、短い時間でつながるかを確かめる（2026-12-31 河原さん。台帳 G-140）。DB を使わない。

f7837a6 までは、DB が起きていないとき、止まるまでに約 60 秒かかった（接続のやり直しを待つため）。
受付と照会口の入口は、開く前に、数秒でつながるかを確かめ、つながらなければすぐ止まる。
- 確かめるのは、つながるかだけ。照会の時間には上限を付けない（遅い照会を途中で切らない）
- 端末の道具は変えない（connections.driver と、quick を付けない resource_target.driver は今のとおり）
"""
import inspect
import socket
import time

import pytest

from nest import connections, resource_target as rt

REAL_REACH = connections._reach  # tests/conftest.py が、偽の接続を使う試験のために差し替える前のもの


@pytest.fixture
def listening():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    yield s.getsockname()[1]
    s.close()


def _closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_the_check_passes_when_something_listens(monkeypatch, listening):
    monkeypatch.setattr(connections, "_reach", REAL_REACH)
    monkeypatch.setattr(connections, "uri", lambda side: "bolt://127.0.0.1:%d" % listening)
    assert connections.probe("personal") is None


@pytest.mark.parametrize("side, words", [("personal", "個人の DB が起きていない"), ("resource", "資源の DB が起きていない")])
def test_the_check_stops_within_seconds_when_nothing_listens(monkeypatch, side, words):
    monkeypatch.setattr(connections, "_reach", REAL_REACH)
    monkeypatch.setattr(connections, "uri", lambda s: "bolt://127.0.0.1:%d" % _closed_port())
    started = time.monotonic()
    with pytest.raises(connections.Down, match=words) as e:
        connections.probe(side)
    assert time.monotonic() - started < connections.PROBE_SECONDS + 1
    assert "管理者が起動する" in str(e.value) and e.value.side == side


def test_the_wait_is_a_few_seconds_and_local_only(monkeypatch):
    assert 1 <= connections.PROBE_SECONDS <= 5
    seen = []
    monkeypatch.delenv("NEST_DB_TARGET", raising=False)
    monkeypatch.setattr(connections, "_reach", lambda host, port, timeout: seen.append((host, port, timeout)))
    connections.probe("personal")
    assert seen == [("127.0.0.1", 37687, connections.PROBE_SECONDS)]


def test_the_driver_itself_is_unchanged_and_has_no_time_limit_on_queries():
    body = inspect.getsource(connections.driver)
    assert "timeout" not in body and "probe" not in body, "照会を途中で切らない。端末の道具の開き方は今のとおり"


class Db:
    def __init__(self, fail=None):
        self.fail = fail

    def execute_query(self, query, params=None, **kw):
        if self.fail:
            raise self.fail
        return [{"marked": False}], None, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_without_quick_the_resource_side_opens_as_before(monkeypatch):
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(connections, "_reach", lambda *a: (_ for _ in ()).throw(AssertionError("端末の道具は確かめない")))
    monkeypatch.setattr(connections, "driver", lambda side: Db())
    with rt.driver() as r:
        assert isinstance(r, Db)


def test_with_quick_a_down_resource_side_stops_before_opening(monkeypatch):
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(connections, "_reach", lambda *a: (_ for _ in ()).throw(ConnectionRefusedError()))
    monkeypatch.setattr(connections, "driver", lambda side: pytest.fail("開かない"))
    with pytest.raises(rt.Unreachable, match="資源の DB が起きていない") as e:
        with rt.driver(quick=True):
            pass
    assert not isinstance(e.value, rt.Misconfigured)


def test_a_wrong_password_and_a_down_db_are_told_differently(monkeypatch):
    from neo4j.exceptions import AuthError
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(connections, "driver", lambda side: Db(fail=AuthError("unauthorized")))
    with pytest.raises(rt.Misconfigured) as e:
        with rt.driver(quick=True):
            pass
    assert "資源の DB の設定が合わない" in str(e.value) and "管理者が確かめる" in str(e.value) and "起きていない" not in str(e.value)
    with pytest.raises(rt.Unreachable) as old:  # 端末の道具（quick なし）は、今の文のまま
        with rt.driver():
            pass
    assert not isinstance(old.value, rt.Misconfigured) and "資源の DB が起きていない" in str(old.value)
