"""計画 L-ウ：未確定の一覧と承認の表示に、書面の提供元を出す（2026-12-30 河原さんの条件 4。台帳 G-132）。DB を使わない（偽の DB）。

- 他の機関の書面の記録（PROVIDED_BY あり）には、職員が選んだ機関の名前と所在地を出す（資源の側から引く。読むだけ）
- 原文の提供元の名前は、正典に置き場所が無いので DB に持っていない。「原文で確かめる」と出す（正典の変更の案は L-正典 (i)）
- 違っていれば、その記録を差し戻せる（今の reject のまま）
"""
from tests.test_review_show_content import BASE, CODE, REC, FakeDriver, _script

STAFF = "STF-" + "0" * 26
ORG = "ORG-01AAAAAAAAAAAAAAAAAAAAAAAA"
NODE = dict(BASE, recordId=REC, kind="Document", certainty="Hearsay", providerCertainty="Confirmed", informantKind="DocumentOnly",
            quote="本人からの申請により、生活保護を開始する。")
QUOTE = {"recordId": REC, "quote": NODE["quote"], "certainty": "Hearsay", "informantKind": "DocumentOnly", "status": "Pending"}


class Places:
    """資源の側の代わり。機関の名前と所在地の区域を返す"""

    def __init__(self, places):
        self.places = places

    def execute_query(self, query, params=None, **kw):
        class Out:
            records = [{"orgId": o, "name": v[0], "areas": v[1], "address": v[2] if len(v) > 2 else None, "kind": "WelfareOffice",
                        "services": [], "wamnet": None, "kaigo": None}
                       for o, v in self.places.items() if o in (params or {}).get("ids", [])]
        return Out()


def _driver(providers=(ORG,), rows=()):
    d = FakeDriver(node=NODE, rows=rows)
    d.tx.providers = list(providers)
    return d


ADDRESS = "架空市しらさぎ区架空町 1-1（架空）"
PLACES = {ORG: ("架空市しらさぎ区役所 生活保護担当（架空）", ["架空市しらさぎ区"], ADDRESS)}
LINE = "提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）・所在地 %s（%s）" % (ADDRESS, ORG)
NOT_HELD = "原文の提供元の名前：DB に持っていない。原文で確かめる"


def test_show_puts_the_chosen_provider_before_the_quote(capsys):
    assert _script().main(["show", "--id", REC], driver=_driver(), resource_driver=Places(PLACES)) == 0
    out = capsys.readouterr().out
    assert LINE in out and NOT_HELD in out
    assert out.index(NOT_HELD) < out.index(LINE) < out.index("根拠 %s" % REC), "原文の名前と選んだ機関を並べ、引用の前に出す"
    assert "違っていれば差し戻す" in out


def test_show_says_when_the_name_cannot_be_read(capsys):
    assert _script().main(["show", "--id", REC], driver=_driver(), resource_driver=Places({})) == 0
    assert "提供元（職員が選んだ機関）：名前を引けない（%s）" % ORG in capsys.readouterr().out


def test_show_of_an_own_record_has_no_provider_line(capsys):
    assert _script().main(["show", "--id", REC], driver=_driver(providers=()), resource_driver=Places(PLACES)) == 0
    out = capsys.readouterr().out
    assert "提供元（職員が選んだ機関）" not in out and "原文の提供元の名前" not in out


def test_list_adds_the_chosen_provider_to_a_document_record(capsys):
    rows = [{"label": "Record", "origin": "AiExtracted", "at": "2026-12-30", "codes": [CODE], "node": {"recordId": REC, "quote": NODE["quote"]},
             "relations": [], "providerOrgs": [ORG]},
            {"label": "Record", "origin": "AiExtracted", "at": "2026-12-30", "codes": [CODE],
             "node": {"recordId": "REC-01BBBBBBBBBBBBBBBBBBBBBBBB", "quote": "自分の記録"}, "relations": [], "providerOrgs": []}]
    assert _script().main(["list"], driver=_driver(rows=rows), resource_driver=Places(PLACES)) == 0
    lines = capsys.readouterr().out.splitlines()
    (doc,) = [l for l in lines if l.startswith(REC)]
    assert "提供元 架空市しらさぎ区役所 生活保護担当（架空）・所在地 %s" % ADDRESS in doc
    (own,) = [l for l in lines if l.startswith("REC-01BBBB")]
    assert "提供元" not in own


def test_list_without_the_resource_side_still_marks_the_document(capsys):
    rows = [{"label": "Record", "origin": "AiExtracted", "at": "2026-12-30", "codes": [CODE], "node": {"recordId": REC, "quote": NODE["quote"]},
             "relations": [], "providerOrgs": [ORG]}]
    assert _script().main(["list"], driver=_driver(rows=rows)) == 0
    (doc,) = [l for l in capsys.readouterr().out.splitlines() if l.startswith(REC)]
    assert "提供元 名前を引けない（%s）" % ORG in doc


def test_deciding_a_document_record_prints_the_provider(capsys, monkeypatch):
    from nest.gate import approve as ap
    for cmd in ("approve", "reject"):
        monkeypatch.setattr(ap, cmd, lambda *a, **kw: {"ok": True, "shown": [QUOTE], "selfApproval": False, "relations": []})
        argv = [cmd, "--staff", STAFF, "--id", REC] + (["--reason", "提供元が違う"] if cmd == "reject" else [])
        assert _script().main(argv, driver=_driver(), resource_driver=Places(PLACES)) == 0
        out = capsys.readouterr().out
        assert LINE in out and out.index(LINE) < out.index("根拠 %s" % REC), cmd


def test_review_items_carry_the_provider_of_a_document_record():
    from nest.gate import approve as ap
    assert ap.provider_content([ORG], {ORG: {"name": "架空の役所（架空）", "location": "架空市しらさぎ区"}}) == {
        "organizations": [{"orgId": ORG, "name": "架空の役所（架空）", "location": "架空市しらさぎ区", "detail": None}],
        "nameInDocument": None, "nameInDocumentNote": "DB に持っていない。原文で確かめる"}
    assert ap.provider_content([ORG], {})["organizations"] == [{"orgId": ORG, "name": None, "location": None, "detail": None}]


def test_org_places_read_the_name_and_the_areas():
    from nest.gate import approve as ap
    assert ap._org_places(Places(PLACES), [ORG]) == {
        ORG: {"name": "架空市しらさぎ区役所 生活保護担当（架空）", "location": ADDRESS, "detail": "種類 WelfareOffice"}}, "住所があれば住所を出す"
    assert ap._org_places(Places({ORG: ("架空の役所（架空）", ["架空市しらさぎ区"])}), [ORG])[ORG]["location"] == "架空市しらさぎ区（住所の登録なし）"
    assert ap._org_places(Places({ORG: ("架空の役所（架空）", [])}), [ORG])[ORG]["location"] == "区域の登録なし（住所の登録なし）"
    assert ap._org_places(None, [ORG]) == {}


# ---- 2026-12-30（台帳 G-134）：見分ける情報を、名前・所在地と並べて出す ----
DETAIL = "見分ける情報：種類 WelfareOffice"


def test_show_and_decide_print_the_detail_of_the_provider(capsys, monkeypatch):
    from nest.gate import approve as ap
    assert _script().main(["show", "--id", REC], driver=_driver(), resource_driver=Places(PLACES)) == 0
    out = capsys.readouterr().out
    assert DETAIL in out and out.index(LINE) < out.index(DETAIL) < out.index("根拠 %s" % REC)
    monkeypatch.setattr(ap, "approve", lambda *a, **kw: {"ok": True, "shown": [QUOTE], "selfApproval": False, "relations": []})
    assert _script().main(["approve", "--staff", STAFF, "--id", REC], driver=_driver(), resource_driver=Places(PLACES)) == 0
    assert DETAIL in capsys.readouterr().out


def test_list_adds_the_detail_of_the_provider(capsys):
    rows = [{"label": "Record", "origin": "AiExtracted", "at": "2026-12-30", "codes": [CODE], "node": {"recordId": REC, "quote": NODE["quote"]},
             "relations": [], "providerOrgs": [ORG]}]
    assert _script().main(["list"], driver=_driver(rows=rows), resource_driver=Places(PLACES)) == 0
    (doc,) = [l for l in capsys.readouterr().out.splitlines() if l.startswith(REC)]
    assert "所在地 %s・種類 WelfareOffice" % ADDRESS in doc


def test_the_involvement_show_and_decide_print_the_location_and_detail_of_the_org(capsys, monkeypatch):
    from nest.gate import approve as ap
    from tests.test_review_show_content import INV
    node = dict(BASE, involvementId=INV, kind="ServiceProvision", howEnded="Unknown", certainty="Inference")
    line = "機関の所在地：%s／見分ける情報：種類 WelfareOffice" % ADDRESS
    assert _script().main(["show", "--id", INV], driver=FakeDriver(node=node, orgs=[ORG]), resource_driver=Places(PLACES)) == 0
    out = capsys.readouterr().out
    assert line in out and out.index("機関：") < out.index(line)
    monkeypatch.setattr(ap, "approve", lambda *a, **kw: {"ok": True, "shown": [QUOTE], "selfApproval": False, "relations": []})
    assert _script().main(["approve", "--staff", STAFF, "--id", INV], driver=FakeDriver(node=node, orgs=[ORG]),
                          resource_driver=Places(PLACES)) == 0
    assert line in capsys.readouterr().out


def test_review_items_carry_the_location_and_detail_of_an_involvement_org():
    from nest.gate import approve as ap
    got = ap.involvement_content({"kind": "ServiceProvision"}, [ORG], {ORG: "架空の役所（架空）"},
                                 {ORG: {"name": "架空の役所（架空）", "location": ADDRESS, "detail": "種類 WelfareOffice"}})
    assert got["organizations"] == [{"orgId": ORG, "name": "架空の役所（架空）", "location": ADDRESS, "detail": "種類 WelfareOffice"}]
