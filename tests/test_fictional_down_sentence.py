"""向き先が架空のとき、資源の DB につながらない理由の文（2026-12-31 河原さん。台帳 G-141）。DB を使わない。

ff26138 までの文は「…つながらない（資源の側の DB）を開けない（…）」と崩れていた。
「架空の資源の DB に向いているが、起きていないか、つながらない（資源の側。…）」の形にする。
"""
import pytest

from nest import connections, resource_target as rt


@pytest.fixture
def fictional(monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")


def _text(quick):
    with pytest.raises(rt.Unreachable) as e:
        with rt.driver(quick=quick):
            pass
    return str(e.value)


def test_the_quick_check_names_the_side_and_the_kind_of_failure(fictional, monkeypatch):
    monkeypatch.setattr(connections, "_reach", lambda *a: (_ for _ in ()).throw(ConnectionRefusedError()))
    text = _text(quick=True)
    assert text.startswith("架空の資源の DB に向いているが、起きていないか、つながらない（資源の側。ConnectionRefusedError）。")
    assert "を開けない" not in text and "の DB）" not in text and rt.BACK in text


def test_a_failed_open_has_the_same_shape(fictional, monkeypatch):
    monkeypatch.setattr(connections, "driver", lambda side: (_ for _ in ()).throw(OSError("開けない（試験）")))
    text = _text(quick=False)
    assert text.startswith("架空の資源の DB に向いているが、起きていないか、つながらない（資源の側。OSError）。")
    assert "を開けない" not in text and rt.BACK in text
