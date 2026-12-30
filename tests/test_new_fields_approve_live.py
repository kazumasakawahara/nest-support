"""計画 L-イ：新しい欄（手帳・診断・希望・親の役割・年金・生活歴）の承認と差し戻しを、試験用の DB で確かめる。NEST_LIVE_DB=1 のときだけ。

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_new_fields_approve_live.py

入れるのは架空のものだけ。2026-12-30 に書いた。クラウドでは流していない（流すのは河原さんの Mac）。
"""
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import _count, _one, admin, client, driver  # noqa: E402,F401  フィクスチャ

FIELDS = {"certificate-1": "Certificate", "condition-1": "Condition", "wish-1": "Wish", "careRole-1": "CareRole",
          "publicAssistance-1": "PublicAssistance", "lifeHistory-1": "LifeHistory"}


def _rid():
    return "req-" + uuid.uuid4().hex


def _status(driver, target):
    from nest.gate import write as gw
    return _one(driver, "MATCH (n:%s {%s: $id}) RETURN n.status AS s" % (target["label"], gw.key_of(target["label"])), id=target["id"])


def _submitted(driver, admin, client):
    """新しい欄を 1 件ずつ持つ案を、入口の点検とゲートに通す。返り値 (欄の対象 {名札: {label, id}}, 根拠の記録の対象, 引用)。"""
    from nest.gate import intake
    from nest.gate import write as gw
    mark = uuid.uuid4().hex
    quote = "架空の話 %s 受給者証を見た。有効期間は 2027 年 3 月末まで" % mark
    proposal = {"documentKind": "OwnCaseRecord", "clientId": client,
                "facts": [{"quote": quote, "recordKind": "Observation", "certainty": "Confirmed", "informantKind": "Agency"}],
                "certificates": [{"quote": quote, "type": "DisabilityServiceRecipientCertificate", "nextRenewalDate": "2027-03"}],
                "conditions": [{"quote": quote, "name": "架空の診断 %s" % mark}],
                "wishes": [{"quote": quote, "content": "架空の希望 %s" % mark}],
                "careRoles": [{"quote": quote, "name": "架空の役割 %s" % mark}],
                "publicAssistances": [{"quote": quote, "type": "Other"}],
                "lifeHistories": [{"quote": quote, "episode": "架空の出来事 %s" % mark}]}
    got = intake.check(proposal, "架空の面談記録\n%s。【確認済み】\n" % quote, admin, _rid())
    assert got["ok"], got["errors"]
    out = gw.submit(got["request"], driver)
    assert out["ok"], out["errors"]
    targets = {ref: {"label": label, "id": out["ids"][ref]} for ref, label in FIELDS.items()}
    return targets, {"label": "Record", "id": out["ids"]["fact-1"]}, quote


def test_new_fields_show_up_for_review_with_their_quote(driver, admin, client):
    from nest.gate import approve as ga
    targets, record, quote = _submitted(driver, admin, client)
    items = {i["id"]: i for i in ga.review_items(driver, client)}
    for ref, target in targets.items():
        assert target["id"] in items, "%s が承認の一覧に出ない" % ref
        assert items[target["id"]]["label"] == target["label"]
        assert quote in [q["quote"] for q in items[target["id"]]["quotes"]], "%s の引用が一覧に出ない" % ref


def test_a_new_field_waits_until_its_evidence_is_approved(driver, admin, client):
    from nest.gate import approve as ga
    targets, record, _ = _submitted(driver, admin, client)
    for ref, target in targets.items():
        early = ga.approve(driver, admin, target, _rid())
        assert early["ok"] is False and any(record["id"] in e and "先に" in e for e in early["errors"]), (ref, early)
        assert _status(driver, target) == [{"s": "Pending"}]
        assert _count(driver, "MATCH (a:AuditLog {requestId: $q}) RETURN count(a) AS n", q=early["requestId"]) == 0


def test_each_new_field_is_approved_one_by_one(driver, admin, client):
    from nest.gate import approve as ga
    from nest.gate import write as gw
    targets, record, _ = _submitted(driver, admin, client)
    assert ga.approve(driver, admin, record, _rid())["ok"]
    for ref, target in targets.items():
        out = ga.approve(driver, admin, target, _rid())
        assert out["ok"], (ref, out["errors"])
        assert _status(driver, target) == [{"s": "Active"}]
        assert _count(driver, "MATCH (a:AuditLog {action: 'Approve', targetId: $id}) RETURN count(a) AS n", id=target["id"]) == 1
        assert _count(driver, "MATCH (:Staff {staffId: $s})-[r:APPROVED]->(n:%s {%s: $id}) RETURN count(r) AS n"
                      % (target["label"], gw.key_of(target["label"])), s=admin, id=target["id"]) == 1
        again = ga.approve(driver, admin, target, _rid())
        assert again["ok"] is False, "%s を二度承認できた" % ref
    # 換算した日付は承認の後も変わらない
    assert _one(driver, "MATCH (n:Certificate {certificateId: $id}) RETURN toString(n.nextRenewalDate) AS d",
                id=targets["certificate-1"]["id"]) == [{"d": "2027-03-31"}]


def test_new_fields_cannot_be_approved_in_bulk(driver, admin, client):
    from nest.gate import approve as ga
    targets, record, _ = _submitted(driver, admin, client)
    assert ga.approve(driver, admin, record, _rid())["ok"]
    out = ga.approve_many(driver, admin, list(targets.values()), _rid())
    assert out["ok"] is False
    for target in targets.values():
        assert _status(driver, target) == [{"s": "Pending"}]


def test_each_new_field_is_rejected_with_a_reason_and_stays(driver, admin, client):
    from nest.gate import approve as ga
    targets, record, quote = _submitted(driver, admin, client)
    for ref, target in targets.items():
        out = ga.reject(driver, admin, target, _rid(), reason="引用と中身が合わない（架空）")
        assert out["ok"], (ref, out["errors"])
        assert _status(driver, target) == [{"s": "Inactive"}], "%s は消さずに無効にする" % ref
        assert _one(driver, "MATCH (a:AuditLog {action: 'Reject', targetId: $id}) RETURN a.reason AS reason", id=target["id"]) \
            == [{"reason": "引用と中身が合わない（架空）"}]
        assert ga.approve(driver, admin, target, _rid())["ok"] is False, "%s は差し戻しの後に承認できない" % ref
    # 差し戻しても、根拠の記録と引用は残る
    assert _one(driver, "MATCH (r:Record {recordId: $id}) RETURN r.status AS s, r.quote AS q", id=record["id"]) \
        == [{"s": "Pending", "q": quote}]


def test_a_contracted_voluntary_guardianship_is_written_pending_without_a_guardian_and_approved(driver, admin, client):
    """計画 L-1 のうち任意後見（効力前）（2026-12-30。台帳 G-129）。クラウドでは流していない。"""
    from nest.gate import approve as ga
    from nest.gate import intake
    from nest.gate import write as gw
    quote = "架空の話 %s 任意後見の契約を公証役場でした（まだ効力はない）" % uuid.uuid4().hex
    proposal = {"documentKind": "OwnCaseRecord", "clientId": client,
                "facts": [{"quote": quote, "recordKind": "Document", "certainty": "Unspecified", "informantKind": "Family"}],
                "involvements": [{"quote": quote, "kind": "Guardianship", "guardianshipType": "VoluntaryGuardianshipContracted"}]}
    got = intake.check(proposal, "架空のメモ\n%s\n" % quote, admin, _rid())
    assert got["ok"], got["errors"]
    out = gw.submit(got["request"], driver)
    assert out["ok"], out["errors"]
    inv = {"label": "Involvement", "id": out["ids"]["involvement-1"]}
    row = _one(driver, """MATCH (i:Involvement {involvementId: $id})-[:CONCERNS]->(:Client {clientId: $c})
                          RETURN i.status AS status, i.kind AS kind, i.guardianshipType AS type, i.certainty AS certainty,
                                 i.howEnded AS ended, COUNT { ()-[:HAS_INVOLVEMENT]->(i) } AS holders""", id=inv["id"], c=client)
    assert row == [{"status": "Pending", "kind": "Guardianship", "type": "VoluntaryGuardianshipContracted",
                    "certainty": "Unspecified", "ended": "Unknown", "holders": 0}]
    items = {i["id"]: i for i in ga.review_items(driver, client)}
    assert quote in [q["quote"] for q in items[inv["id"]]["quotes"]]
    assert ga.approve(driver, admin, {"label": "Record", "id": out["ids"]["fact-1"]}, _rid())["ok"]
    assert ga.approve(driver, admin, inv, _rid())["ok"]
    assert _status(driver, inv) == [{"s": "Active"}]
