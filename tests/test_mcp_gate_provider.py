"""計画 L-ウ：書き込み受付の MCP で書面を受ける（2026-12-30 河原さん。台帳 G-132）。DB を使わない。

- submit_proposal は、書面のときは候補と印を返すだけで、何も書かない
- choose_provider は、職員が会話で選んだ後にだけ呼ぶ。可否の窓に出る引数は、原文の提供元の名前・選んだ機関の名前・所在地・機関 ID
- 職員の ID は引数で受けない。照会口と同じ歯止めを先に通す
"""
import inspect

from nest import org_candidates
from tests import test_mcp_gate as base
from tests.test_provider_choice import C1, C2, CODE, LOC1, NAME, _b3, _proposal


def _mcp():
    from nest import mcp_gate
    return mcp_gate


def _candidates(monkeypatch, found=(C1, C2)):
    monkeypatch.setattr(org_candidates, "for_involvement",
                        lambda driver, name, **kw: {"query": name, "candidates": list(found), "truncated": False})


def test_the_gate_has_the_choose_provider_tool():
    m = _mcp()
    tools = [n for n, f in inspect.getmembers(m, inspect.isfunction) if f.__module__ == m.__name__ and not n.startswith("_")]
    assert sorted(tools) == ["choose_provider", "link_organization", "organization_candidates", "staff_id", "submit_proposal"]


def test_choose_provider_takes_readable_names_and_no_staff_id():
    params = list(inspect.signature(_mcp().choose_provider).parameters)
    assert params == ["code", "provider_name_in_document", "chosen_org_name", "chosen_org_location", "chosen_org_detail",
                      "chosen_org_id", "choice_token"], \
        "可否の窓で読めるよう、名前と所在地を ID より先に置く。原文と案は渡さない（窓が長くなる）"


def test_the_description_says_who_chooses_and_how():
    doc = _mcp().choose_provider.__doc__
    for word in ("職員が", "全部", "一件でも", "おすすめ", "毎回", "常に許可", "合わなければ"):
        assert word in doc, word


def test_both_tools_check_the_guard_first():
    m = _mcp()
    body = inspect.getsource(m._submit)
    assert body.index("require_personal_allowed") < body.index("provider_choice.offer")
    body = inspect.getsource(m._choose)
    assert body.index("require_personal_allowed") < body.index("provider_choice.confirm")


def test_submitting_a_document_returns_candidates_and_writes_nothing(sent, monkeypatch):
    _candidates(monkeypatch)
    out = _mcp()._submit(base.FakeDriver(), CODE, _b3(), _proposal(), resource_driver=object())
    assert not out["ok"] and out["stage"] == "choice" and sent == []
    assert out["pending"] == 0 and out["code"] == CODE
    assert "何も入れていない" in out["summary"]
    assert "choose_provider" in out["next"] and "全部" in out["next"] and "おすすめ" in out["next"]
    assert len(out["providerChoice"]["candidates"]) == 2


def test_no_candidates_tells_to_stop_not_to_remake(sent, monkeypatch):
    _candidates(monkeypatch, found=())
    out = _mcp()._submit(base.FakeDriver(), CODE, _b3(), _proposal(), resource_driver=object())
    assert not out["ok"] and sent == [] and "providerChoice" not in out
    assert "choose_provider" not in out["next"] and "管理者" in out["next"]


def test_choosing_writes_pending_and_reads_back_the_names(sent, monkeypatch):
    _candidates(monkeypatch)
    m = _mcp()
    token = m._submit(base.FakeDriver(), CODE, _b3(), _proposal(), resource_driver=object())["providerChoice"]["choiceToken"]
    out = m._choose(base.FakeDriver(), CODE, NAME, C1["name"], LOC1, "種類 Government", C1["orgId"], token)
    assert out["ok"] and out["pending"] == 2 and len(sent) == 1
    for word in (CODE, NAME, C1["name"], LOC1, "種類 Government", "未確定"):
        assert word in out["summary"], word


def test_a_wrong_name_writes_nothing_and_says_to_start_over(sent, monkeypatch):
    _candidates(monkeypatch)
    m = _mcp()
    token = m._submit(base.FakeDriver(), CODE, _b3(), _proposal(), resource_driver=object())["providerChoice"]["choiceToken"]
    out = m._choose(base.FakeDriver(), CODE, NAME, C2["name"], LOC1, "種類 Government", C1["orgId"], token)
    assert not out["ok"] and sent == [] and out["pending"] == 0
    assert "何も入れていない" in out["summary"] and "submit_proposal" in out["next"]


sent = base.sent


def test_twins_only_tells_to_show_them_and_not_to_decide(sent, monkeypatch):
    twin = dict(C1, orgId="ORG-01HPPPPPPPPPPPPPPPPPPPPPP9")
    _candidates(monkeypatch, found=(C1, twin))
    out = _mcp()._submit(base.FakeDriver(), CODE, _b3(), _proposal(), resource_driver=object())
    assert not out["ok"] and sent == [] and out["providerChoice"]["choiceToken"] is None
    assert "見分けられない" in out["next"] and "choose_provider" not in out["next"]
