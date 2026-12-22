"""練習用の DB と実データの DB を取り違えない歯止め（2026-12-23 河原さん。台帳 G-117）。DB を使わない。

- 練習用の DB（架空の印 NestLiveProbe がある）には、--fictional を付けなければ本人を作らない（Claude の照会が読める DB のため）
- 架空の印が無い DB・実データの印（NestRealDb）がある DB には、--fictional を付けた架空の本人を作らない
- 実データの印がある DB と、架空の印が無いのに本人がいる DB には、架空の印を置かない
- 実データの印がある DB では、架空の印があっても片づけない
"""
import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
TRIAL = "bolt://127.0.0.1:37687"
ADD = ["add", "--staff", STAFF, "--family", "架空", "--given", "花子"]


def _load(folder, name):
    spec = importlib.util.spec_from_file_location(name, REPO / folder / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeDriver:
    """印の問い合わせと本人の数に答え、ほかは空で返す。流れた問い合わせを控える"""

    def __init__(self, fictional=False, real=False, clients=0):
        self.marks, self.clients, self.calls = {"fictional": fictional, "real": real}, clients, []

    def execute_query(self, query, parameters=None, **kw):
        self.calls.append(query)
        if "AS real" in query:
            return [dict(self.marks)], None, None
        if "count(c)" in query:
            return [{"n": self.clients}], None, None
        if "displayCode AS code" in query and "clientId" in query:
            return [{"code": "C-ZZZZZZ"}], None, None
        return [], None, None

    def wrote(self):
        return [q for q in self.calls if any(w in q for w in ("MERGE", "CREATE", "DELETE", "SET "))]


@pytest.fixture
def new_client(monkeypatch):
    m = _load("scripts", "new_client")
    m.sent = []

    def submit(req, driver):
        m.sent.append(req)
        return {"ok": True, "ids": {"c": "CLI-x"}, "errors": []}

    monkeypatch.setattr(m.gw, "submit", submit)
    return m


def test_the_trial_db_refuses_a_client_without_the_fictional_flag(new_client, capsys):
    assert new_client.main(ADD, driver=FakeDriver(fictional=True)) == 1
    out = capsys.readouterr().out
    assert new_client.sent == []
    assert "練習用" in out and "--fictional" in out and "花子" not in out


def test_the_trial_db_takes_a_fictional_client_with_the_flag(new_client, capsys):
    assert new_client.main(ADD + ["--fictional"], driver=FakeDriver(fictional=True)) == 0
    assert len(new_client.sent) == 1 and "C-ZZZZZZ" in capsys.readouterr().out


@pytest.mark.parametrize("real", [False, True])
def test_a_db_without_the_fictional_mark_refuses_a_fictional_client(new_client, real):
    assert new_client.main(ADD + ["--fictional"], driver=FakeDriver(real=real)) == 1
    assert new_client.sent == []


@pytest.mark.parametrize("real", [False, True])
def test_a_db_without_the_fictional_mark_works_as_before(new_client, real):
    assert new_client.main(ADD, driver=FakeDriver(real=real)) == 0
    assert len(new_client.sent) == 1


@pytest.mark.parametrize("extra", [[], ["--fictional"]])
def test_a_db_with_both_marks_refuses_everyone(new_client, extra):
    assert new_client.main(ADD + extra, driver=FakeDriver(fictional=True, real=True)) == 1
    assert new_client.sent == []


def test_the_fictional_mark_is_not_placed_on_a_real_db():
    d = FakeDriver(real=True)
    with pytest.raises(RuntimeError, match="実データ"):
        _load("tests", "live_mark").place_mark(d, TRIAL)
    assert d.wrote() == []


def test_the_fictional_mark_is_not_placed_where_clients_already_are():
    d = FakeDriver(clients=1)
    with pytest.raises(RuntimeError, match="本人"):
        _load("tests", "live_mark").place_mark(d, TRIAL)
    assert d.wrote() == []


def test_the_fictional_mark_can_be_placed_again_on_the_trial_db():
    d = FakeDriver(fictional=True, clients=1160)
    _load("tests", "live_mark").place_mark(d, TRIAL)
    assert len(d.wrote()) == 1


def test_cleanup_never_runs_on_a_real_db():
    d = FakeDriver(fictional=True, real=True)
    with pytest.raises(RuntimeError, match="実データ"):
        _load("tests", "live_cleanup").clear_fictional_db(d)
    assert d.wrote() == []
