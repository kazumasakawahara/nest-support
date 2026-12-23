"""手元での仮名化のファイルを消す道具が、試験用の DB（127.0.0.1:36687）から「その documentHash の記録の件数と、未確定の件数」を
引けること（2026-12-23 河原さん）。NEST_LIVE_DB=1 のときだけ。

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_pseudonym_files_live.py

架空の本人に、架空の仮名の文を原文にした記録をゲートで作る：承認済みだけ・未確定だけ・承認済みと未確定の両方。
一時の置き場所に、その三つと記録の無い一つを置き、消す道具が「未確定が一件も無い」ものだけを消すこと、
消した後も Record の documentHash が DB に残ることを確かめる。
"""
import hashlib
import json
import os
import uuid
from datetime import datetime

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")


def _q(d, query, **params):
    records, _, _ = d.execute_query(query, params, database_="neo4j")
    return [r.data() for r in records]


def _h(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_purge_removes_only_texts_whose_records_have_nothing_pending(tmp_path):
    from nest import connections, ids
    from scripts import pseudonym_files as pf
    from nest.gate import write as gw
    tag = uuid.uuid4().hex
    texts = {k: "（架空）仮名の文 %s %s" % (k, tag) for k in ("active", "pending", "both", "none")}
    code = "C-" + ids.DISPLAY_ALPHABET[:6]
    with connections.driver("personal") as d:
        admin = _q(d, "MATCH (s:Staff {role: 'Administrator', status: 'Active'}) RETURN s.staffId AS id ORDER BY id LIMIT 1")
        if not admin:
            pytest.skip("Administrator がいない（ほかの DB つきの試験を先に流す）")
        admin = admin[0]["id"]

        def record(origin, text, quote):
            out = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                             "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": {"familyName": "架空"}},
                                       {"ref": "r", "label": "Record", "origin": origin, "properties": {
                                           "kind": "Observation", "text": text, "quote": quote, "certainty": "Unspecified",
                                           "informantKind": "DocumentOnly", "documentHash": _h(text)}}],
                             "relationships": [{"type": "ABOUT", "from": "r", "to": "c"},
                                               {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": admin}}]}, d)
            assert out["ok"], out["errors"]
            return out["ids"]["r"]
        rid = record("Human", texts["active"], texts["active"])
        record("AiExtracted", texts["pending"], texts["pending"])
        record("Human", texts["both"], texts["both"][:12])
        record("AiExtracted", texts["both"], texts["both"][12:])

        assert pf.record_states(d, {_h(t) for t in texts.values()}) == {
            _h(texts["active"]): (1, 0), _h(texts["pending"]): (1, 1), _h(texts["both"]): (2, 1)}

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
        out = pf.purge(private, out_dir, lambda hashes: pf.record_states(d, hashes), write=True, now=now)
        assert out["errors"] == [] and out["settled"] == ["%s/%s" % (code, jobs["active"].name)] and out["expired"] == []
        assert not jobs["active"].exists() and all(jobs[k].exists() for k in ("pending", "both", "none"))
        assert len(list(out_dir.iterdir())) == 3 and (private / code / "table.json").exists()
        kept = _q(d, "MATCH (r:Record {recordId: $id}) RETURN r.documentHash AS h", id=rid)
        assert kept == [{"h": _h(texts["active"])}]  # 手元のファイルを消しても documentHash は残る
