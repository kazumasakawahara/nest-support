"""窓を出す道具の、止まったときの文（2027-01-01 河原さん。台帳 G-165）。DB を使わない。道具は MCPServer を通して呼ぶ。

- 時間切れの文に、窓が Claude の画面の後ろに隠れていることがある、と書く（本物の窓で、隠れたまま時間切れになった）
- 続きの印・差し戻しの印を断るときは、それぞれの印の名前で言う（「候補の印」と言わない）
- 対象が分からないときの summary は、主語の抜けた文にしない
- 窓を案内しているスキルと手引きにも、隠れた窓のことを書く
"""
from pathlib import Path

import pytest

from nest.gate import choice, provider_choice, window
from nest.gate import review_window as rw
from tests.test_review_window import CODE, OPEN, call, review, untouched, world  # noqa: F401

REPO = Path(__file__).resolve().parents[1]
HIDDEN = "窓が見えなかったときは、Claude の画面の後ろに隠れていることがある。Claude の画面をよけて探す"


def test_every_timeout_of_a_window_tool_says_the_window_may_be_behind_claude():
    assert window.HIDDEN == HIDDEN
    texts = [choice.STOPS["timeout"], provider_choice.ALIAS_WINDOW["timeout"], rw.STOPS["timeout"]]
    for text in texts:
        assert text.startswith("時間切れ（窓は %d 秒で閉じる）。" % window.WINDOW_SECONDS) and HIDDEN in text and "何も書いていない" in text
    for kind in ("declined", "busy", "closed"):
        assert HIDDEN not in choice.STOPS[kind], "時間切れのときだけ"


def test_the_timeout_of_the_review_window_reaches_claude_with_the_hint(world):  # noqa: F811
    world["set_screen"](OPEN)
    clock = iter([0.0, 0.0, 0.0] + [200.0] * 50)
    window.now = lambda: next(clock)
    try:
        is_error, text, out = review()
    finally:
        window.now = lambda: world["t"]
    assert not out["ok"] and out["window"] == "timeout" and HIDDEN in "".join(out["errors"])
    untouched(world)


def test_a_timeout_after_some_pages_also_carries_the_hint(world, monkeypatch):  # noqa: F811
    from tests.test_review_window import LONG, NEXT
    world["text"] = LONG
    world["set_screen"](NEXT, OPEN)
    original = world["screen"].__call__

    def slow(argv):
        proc = original(argv)
        if len(world["screen"].calls) == 2:
            world["t"] = 500.0  # 二枚目が出ている間に時間が過ぎる
        return proc
    monkeypatch.setattr(window, "_real", slow)
    monkeypatch.setattr(window, "RESERVE_SECONDS", 0)
    is_error, text, out = review()
    errors = "".join(out["errors"])
    assert out["window"] == "timeout" and out["seen"] == 1 and HIDDEN in errors and "枚まで見た" in errors
    untouched(world)


def test_a_refused_continue_token_is_called_a_continue_token(world):  # noqa: F811
    _, text, out = review(token="no-such-token")
    errors = "".join(out["errors"])
    assert not out["ok"] and world["screen"].calls == []
    assert "続きの印が無いか、使用済み（印は一度だけ使える）" in errors and choice.TWO_GATES in errors and "候補の印" not in text


def test_a_refused_reject_token_is_called_a_reject_token_and_the_summary_has_a_subject(world):  # noqa: F811
    _, text, out = call("reject_reason", {"code": CODE, "reject_token": "no-such-token"})
    errors = "".join(out["errors"])
    assert not out["ok"] and world["screen"].calls == []
    assert "差し戻しの印が無いか、使用済み（印は一度だけ使える）" in errors and choice.TWO_GATES in errors and "候補の印" not in text
    assert out["summary"] == "%s：対象が分からない（差し戻しの印を読めなかった）。何も変えていない" % CODE
    assert "対象 は" not in text
    untouched(world)


def test_the_names_of_the_tokens_in_time_and_in_the_other_stores_stay():
    store = choice.Store()
    assert store.take("x", 0.0)[1] == choice.MISSING + "。" + choice.TWO_GATES and choice.MISSING.startswith("候補の印が無いか")
    late = rw.STORE.issue({"code": CODE}, 0.0)
    assert rw.STORE.take(late, 10_000.0)[1] == "続きの印の有効な時間（%d 秒）を過ぎた" % choice.VALID_SECONDS
    late = rw.REJECT_STORE.issue({"code": CODE}, 0.0)
    assert rw.REJECT_STORE.take(late, 10_000.0)[1] == "差し戻しの印の有効な時間（%d 秒）を過ぎた" % choice.VALID_SECONDS


@pytest.mark.parametrize("path", ["claude-skills/narrative-extractor/SKILL.md", "docs/OPERATIONS.md"])
def test_the_skill_and_the_guide_tell_where_to_look_for_a_hidden_window(path):
    text = (REPO / path).read_text(encoding="utf-8")
    assert "Claude の画面の後ろに隠れ" in text and "Claude の画面をよけて探" in text, path
