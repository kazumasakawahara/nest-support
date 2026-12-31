"""事実の show と承認の出力に、根拠の記録の提供元を添える（2026-12-31 河原さん。台帳 G-143）。DB を使わない（偽の DB）。

今までは、提供元（職員が選んだ機関）は、書面の記録（Record）そのものを見たときだけ出た。生活保護（PublicAssistance）などの
事実を見たときは、根拠の引用は出るが、その記録がどの機関の書面かが出なかった。
- 根拠の記録ごとに、提供元（名前・所在地・見分ける情報）を一行、引用のすぐ下に添える
- 提供元の無い記録（自分の記録）には、何も足さない
- 未確定の一覧（list）は今のまま
"""
from nest.gate import approve as ap
from tests.test_review_provider import ADDRESS, ORG, PLACES, Places
from tests.test_review_show_content import BASE, QUOTE, REC, FakeDriver, _script

STAFF = "STF-" + "0" * 26
PAS = "PAS-01AAAAAAAAAAAAAAAAAAAAAAAA"
NODE = dict(BASE, publicAssistanceId=PAS, type="PublicAssistance", startDate="2026-12-01")
LINE = "  根拠 %s の提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）・所在地 %s（%s）／見分ける情報：種類 福祉事務所" % (
    REC, ADDRESS, ORG)


def _driver(providers=(ORG,)):
    d = FakeDriver(node=NODE)
    d.tx.providers = list(providers)
    return d


def test_the_label_is_decidable():
    assert _script().label_of(PAS) == "PublicAssistance"


def test_show_of_a_fact_adds_the_provider_of_its_evidence_under_the_quote(capsys):
    assert _script().main(["show", "--id", PAS], driver=_driver(), resource_driver=Places(PLACES)) == 0
    lines = capsys.readouterr().out.splitlines()
    at = next(i for i, l in enumerate(lines) if l.startswith("  根拠 %s（" % REC))
    assert lines[at + 1] == LINE, lines
    assert not any("原文の提供元の名前" in l for l in lines), "記録そのものの表示の行は出さない"


def test_show_of_a_fact_from_an_own_record_adds_nothing(capsys):
    assert _script().main(["show", "--id", PAS], driver=_driver(providers=()), resource_driver=Places(PLACES)) == 0
    assert "提供元" not in capsys.readouterr().out


def test_show_says_when_the_name_cannot_be_read(capsys):
    assert _script().main(["show", "--id", PAS], driver=_driver(), resource_driver=Places({})) == 0
    assert "  根拠 %s の提供元（職員が選んだ機関）：名前を引けない（%s）" % (REC, ORG) in capsys.readouterr().out


def test_show_without_the_resource_side_still_marks_the_provider(capsys):
    assert _script().main(["show", "--id", PAS], driver=_driver()) == 0
    assert "  根拠 %s の提供元（職員が選んだ機関）：名前を引けない（%s）" % (REC, ORG) in capsys.readouterr().out


def test_show_of_a_document_record_is_as_before(capsys):
    from tests import test_review_provider as t
    assert _script().main(["show", "--id", REC], driver=t._driver(), resource_driver=Places(PLACES)) == 0
    out = capsys.readouterr().out
    assert t.LINE in out and "の提供元（職員が選んだ機関）" not in out, "書面の記録そのものは、今の出し方のまま（二重に出さない）"


def test_deciding_a_fact_prints_the_provider_of_its_evidence(capsys, monkeypatch):
    for cmd in ("approve", "reject"):
        monkeypatch.setattr(ap, cmd, lambda *a, **kw: {"ok": True, "shown": [dict(QUOTE, status="Active")], "selfApproval": False,
                                                       "relations": []})
        argv = [cmd, "--staff", STAFF, "--id", PAS] + (["--reason", "提供元が違う"] if cmd == "reject" else [])
        assert _script().main(argv, driver=_driver(), resource_driver=Places(PLACES)) == 0
        lines = capsys.readouterr().out.splitlines()
        at = next(i for i, l in enumerate(lines) if l.startswith("  根拠 %s（" % REC))
        assert lines[at + 1] == LINE, cmd


def test_review_items_carry_the_providers_of_the_evidence():
    places = {ORG: {"name": "架空の役所（架空）", "location": "架空市しらさぎ区", "detail": "種類 福祉事務所"}}
    assert ap.evidence_providers({REC: [ORG], "REC-own": []}, places) == [
        {"recordId": REC, "organizations": [{"orgId": ORG, "name": "架空の役所（架空）", "location": "架空市しらさぎ区",
                                            "detail": "種類 福祉事務所"}]}]
    assert ap.evidence_providers({}, places) == []
