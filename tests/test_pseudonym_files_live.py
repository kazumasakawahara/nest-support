"""手元での仮名化のファイルを消す道具が、試験用の DB（127.0.0.1:36687）から「その documentHash の記録の件数と、未確定が残る件数」を
引けること（2026-12-23 河原さん。台帳 G-121）。NEST_LIVE_DB=1 のときだけ。

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_pseudonym_files_live.py

架空の本人に、架空の仮名の文を原文にした記録をゲートで作る。
- 承認済みだけ・未確定だけ・承認済みと未確定の両方・記録なし：消えるのは「未確定が一件も無い」ものだけ。消しても documentHash は DB に残る
- (c)：記録は承認済みで、その記録を根拠にした禁忌だけが未確定の間は消えない。禁忌を承認すると消える
- (c)：記録は承認済みで、話し手・続柄の人が未確定の間は消えない。人を承認すると消える
"""
import hashlib
import json
import os
import uuid
from datetime import datetime

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import _one, admin, client, driver  # noqa: E402,F401  フィクスチャ


def _h(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _places(tmp_path, texts):
    """一時の置き場所に、架空の一件を texts の数だけ置く。返り値は（原文の置き場所, 仮名の文の置き場所, 仮名, 名前 → フォルダ, 今）。"""
    from nest import ids
    code = "C-" + ids.DISPLAY_ALPHABET[:6]
    private, out_dir = tmp_path / "nest-private" / "pseudonym", tmp_path / "nest-intake"
    (private / code).mkdir(parents=True)
    out_dir.mkdir()
    (private / code / "table.json").write_text("{}\n", encoding="utf-8")
    now = datetime.now()
    jobs = {}
    for n, (k, t) in enumerate(texts.items()):
        name = now.strftime("%Y%m%d-%H%M%S-") + "%06d" % n
        jobs[k] = private / code / name
        jobs[k].mkdir()
        (jobs[k] / "draft.md").write_text(t, encoding="utf-8")
        (jobs[k] / "record.json").write_text(json.dumps({"documentHash": _h(t)}), encoding="utf-8")
        (out_dir / ("%s-%s.md" % (code, name))).write_text(t, encoding="utf-8")
    return private, out_dir, code, jobs, now


def _purge(d, private, out_dir, now):
    from scripts import pseudonym_files as pf
    out = pf.purge(private, out_dir, lambda hashes: pf.record_states(d, hashes), write=True, now=now)
    assert out["errors"] == [] and out["expired"] == []
    return out


def _approve(d, admin, label, node_id):  # noqa: F811
    from nest.gate import approve as ga
    out = ga.approve(d, admin, {"label": label, "id": node_id}, "req-" + uuid.uuid4().hex)
    assert out["ok"], out["errors"]


def test_purge_removes_only_texts_whose_records_have_nothing_pending(driver, admin, tmp_path):  # noqa: F811
    from scripts import pseudonym_files as pf
    from nest.gate import write as gw
    tag = uuid.uuid4().hex
    texts = {k: "（架空）仮名の文 %s %s" % (k, tag) for k in ("active", "pending", "both", "none")}

    def record(origin, text, quote):
        out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                         "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}},
                                   {"ref": "r", "label": "Record", "origin": origin, "properties": {
                                       "kind": "Observation", "text": text, "quote": quote, "certainty": "Unspecified",
                                       "informantKind": "DocumentOnly", "documentHash": _h(text)}}],
                         "relationships": [{"type": "ABOUT", "from": "r", "to": "c"},
                                           {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": admin}}]}, driver)
        assert out["ok"], out["errors"]
        return out["ids"]["r"]
    rid = record("Human", texts["active"], texts["active"])
    record("AiExtracted", texts["pending"], texts["pending"])
    record("Human", texts["both"], texts["both"][:12])
    record("AiExtracted", texts["both"], texts["both"][12:])
    assert pf.record_states(driver, {_h(t) for t in texts.values()}) == {
        _h(texts["active"]): (1, 0), _h(texts["pending"]): (1, 1), _h(texts["both"]): (2, 1)}

    private, out_dir, code, jobs, now = _places(tmp_path, texts)
    out = _purge(driver, private, out_dir, now)
    assert out["settled"] == ["%s/%s" % (code, jobs["active"].name)]
    assert not jobs["active"].exists() and all(jobs[k].exists() for k in ("pending", "both", "none"))
    assert len(list(out_dir.iterdir())) == 3 and (private / code / "table.json").exists()
    kept = _one(driver, "MATCH (r:Record {recordId: $id}) RETURN r.documentHash AS h", id=rid)
    assert kept == [{"h": _h(texts["active"])}]  # 手元のファイルを消しても documentHash は残る


def test_an_approved_record_with_a_pending_prohibition_keeps_the_original(driver, admin, client, tmp_path):  # noqa: F811
    """台帳 G-121 (c)：記録を先に承認し、禁忌の承認がこれからという間に、原文が消えない。"""
    from scripts import pseudonym_files as pf
    from nest.gate import intake
    from nest.gate import write as gw
    mark = uuid.uuid4().hex
    quote = "架空の話 %s 後ろから急に声をかけるとパニックになる" % mark
    original = "架空の面談記録（仮名の文）\n- %s【伝聞】\n" % quote
    proposal = {"documentKind": "OwnCaseRecord", "clientId": client,
                "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
                "ngActions": [{"quote": quote, "action": "架空の禁忌 %s" % mark, "riskLevel": "Panic"}]}
    got = intake.check(proposal, original, admin, "req-" + uuid.uuid4().hex)
    assert got["ok"], got["errors"]
    assert gw.submit(got["request"], driver)["ok"]
    row = _one(driver, "MATCH (n:NgAction {action: $a})-[:EVIDENCED_BY]->(r:Record) "
                       "RETURN n.ngActionId AS ng, r.recordId AS rec, r.documentHash AS h", a="架空の禁忌 %s" % mark)
    assert len(row) == 1 and row[0]["h"] == _h(original)
    private, out_dir, code, jobs, now = _places(tmp_path, {"x": original})

    assert pf.record_states(driver, {_h(original)}) == {_h(original): (1, 1)}       # 記録も禁忌も未確定
    _approve(driver, admin, "Record", row[0]["rec"])
    states = _one(driver, "MATCH (n:NgAction {ngActionId: $ng})-[:EVIDENCED_BY]->(r:Record) RETURN n.status AS ng, r.status AS rec", ng=row[0]["ng"])
    assert states == [{"ng": "Pending", "rec": "Active"}]
    assert pf.record_states(driver, {_h(original)}) == {_h(original): (1, 1)}       # 記録は承認済み、禁忌だけが未確定
    out = _purge(driver, private, out_dir, now)
    assert out["settled"] == [] and (jobs["x"] / "draft.md").exists() and len(list(out_dir.iterdir())) == 1

    _approve(driver, admin, "NgAction", row[0]["ng"])
    assert pf.record_states(driver, {_h(original)}) == {_h(original): (1, 0)}
    out = _purge(driver, private, out_dir, now)
    assert out["settled"] == ["%s/%s" % (code, jobs["x"].name)] and not jobs["x"].exists() and list(out_dir.iterdir()) == []


def test_an_approved_record_with_a_pending_person_keeps_the_original(driver, admin, client, tmp_path):  # noqa: F811
    """台帳 G-121 (c)：記録の話し手（TOLD_BY）・記録を根拠にした続柄（RELATED_TO）の人が未確定の間は消えない。"""
    from scripts import pseudonym_files as pf
    from nest.gate import intake
    from nest.gate import write as gw
    quote = "母が電話で話した %s。" % uuid.uuid4().hex[:8]
    original = "架空の面接記録（仮名の文）\n2026-12-23 電話\n%s【伝聞】\n" % quote
    proposal = {"documentKind": "OwnCaseRecord", "clientId": client,
                "newPeople": [{"ref": "mother", "relation": {"kind": "Parent", "quote": quote}}],
                "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family", "toldBy": "mother"}]}
    rep = intake.check(proposal, original, admin, "req-" + uuid.uuid4().hex)
    assert rep["ok"], rep["errors"]
    out = gw.submit(rep["request"], driver)
    assert out["ok"], out["errors"]
    person, record = out["ids"]["mother"], out["ids"]["fact-1"]
    private, out_dir, code, jobs, now = _places(tmp_path, {"x": original})

    _approve(driver, admin, "Record", record)
    row = _one(driver, "MATCH (r:Record {recordId: $r})-[:TOLD_BY]->(p:Person {personId: $p})-[rel:RELATED_TO]->(:Client) "
                       "RETURN r.status AS rec, p.status AS person, rel.status AS rel, $r IN rel.evidenceRecordIds AS ev", r=record, p=person)
    assert row == [{"rec": "Active", "person": "Pending", "rel": "Pending", "ev": True}]
    assert pf.record_states(driver, {_h(original)}) == {_h(original): (1, 1)}
    assert _purge(driver, private, out_dir, now)["settled"] == [] and (jobs["x"] / "draft.md").exists()

    _approve(driver, admin, "Person", person)
    assert pf.record_states(driver, {_h(original)}) == {_h(original): (1, 0)}
    assert _purge(driver, private, out_dir, now)["settled"] == ["%s/%s" % (code, jobs["x"].name)] and not jobs["x"].exists()
