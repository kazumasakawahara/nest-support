"""L-3「支援の輪の確認事項」の道具 support_circle_pdf を、試験用の DB で確かめる（2027-01-02 河原さん。台帳 G-187）。NEST_LIVE_DB=1 のときだけ。

    NEST_DB_TARGET=test NEST_LIVE_DB=1 uv run pytest -q tests/test_support_circle_live.py

道具が DB から読む所だけ：禁忌・確認の状況・今の件数・根拠の記録（この本人の承認済みか）・登録済みの実名。MCPServer を通して道具を呼ぶ。
入れるのは架空のものだけ。Chrome は動かさない（PDF を作る所は、HTML を写すだけの偽物に替える）。同じ期待値は、DB なしの tests/test_support_circle.py でも確かめている。
"""
import asyncio
import json
import os
import re
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("NEST_LIVE_DB") != "1", reason="NEST_LIVE_DB=1 のときだけ")

from tests.test_gate_write_live import _count, admin, driver  # noqa: E402,F401  フィクスチャ
from tests.test_skill_results_live import TODAY, fictional  # noqa: E402,F401  架空の本人（禁忌 2 件・キーパーソン 1 人・後見の確認の記録）
from tests.test_support_circle import text_of  # noqa: E402


def letters():
    """数字を含まない、ほかと重ならない印（電話番号などの形に当たらないように）"""
    return "".join(chr(ord("g") + int(c, 16)) for c in uuid.uuid4().hex[:10])


@pytest.fixture
def out(monkeypatch, tmp_path):
    from nest import support_circle as sc
    folder = tmp_path / "out"
    monkeypatch.setattr(sc, "OUT_DIR", folder)
    monkeypatch.setattr(sc, "to_pdf", lambda html_path, pdf_path: Path(pdf_path).write_bytes(Path(html_path).read_bytes()))
    return folder


def call(args):
    from mcp import Client

    from nest import mcp_personal

    async def go():
        async with Client(mcp_personal.server) as client:
            result = await client.call_tool("support_circle_pdf", args)
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    return asyncio.run(go())


def _all(driver):
    return (_count(driver, "MATCH (n) RETURN count(n) AS n"), _count(driver, "MATCH ()-[r]->() RETURN count(r) AS n"))


def _stopped(out, args, word):
    is_error, said = call(args)
    assert is_error and word in said and "何も作っていない" in said, said
    assert not out.exists() or not list(out.iterdir())
    return said


def test_the_tool_reads_the_database_itself_and_makes_the_paper(driver, fictional, out):
    from nest import semantics
    mark = letters()
    items = {"1-1": {"known": [{"text": "話 %s の人（%s）が支える。" % (mark, fictional["p"]), "recordId": fictional["r0"]}],
                     "view": "見立て %s。" % mark}}
    before = _all(driver)
    is_error, said = call({"display_code": fictional["code"], "items": items})
    assert not is_error, said
    assert _all(driver) == before, "DB に書かない"
    reply = json.loads(said)
    assert (reply["made"], reply["items"], reply["withKnown"], reply["unknown"], reply["withView"], reply["records"]) == (True, 28, 1, 27, 1, 1)
    assert mark not in said and "エビ" not in said and fictional["r0"] not in said, "返事は所在と件数だけ"
    files = list(out.iterdir())
    assert [str(f) for f in files] == [reply["path"]] and files[0].suffix == ".pdf"
    html = files[0].read_text(encoding="utf-8")
    text = text_of(html)
    # 件数は、DB を直接数えたものと比べる
    ng = _count(driver, "MATCH (:Client {clientId: $id})-[:MUST_AVOID]->(n:NgAction {status: 'Active'}) RETURN count(n) AS n", id=fictional["client"])
    kp = _count(driver, "MATCH (:Person)-[r:RELATED_TO {kind: 'KeyPerson', status: 'Active'}]->(:Client {clientId: $id}) RETURN count(r) AS n",
                id=fictional["client"])
    assert (ng, kp) == (2, 1)
    assert "禁忌：今 %d 件（ほかに無いかは未確認）" % ng in text and "有効 %d 件・未確定 0 件・失効 0 件" % ng in text
    assert "エビを食べさせる" in text and "大きな音を立てる" in text
    assert "キーパーソン：今 %d 人（ほかに無いかは未確認）" % kp in text
    assert "後見：確認済み（0 件）（確かめた日 %s／聞いた相手の立場：家族・親族）" % semantics.today().isoformat() in text
    assert "推奨ケア：今 1 件（ほかに無いかは未確認）" in text and "手帳・受給者証：今 1 件（ほかに無いかは未確認）" in text
    assert "親の担ってきた役割：未確認" in text
    body, refs = html[:html.index('id="refs"')], text_of(html[html.index('id="refs"'):])
    assert not re.search(r"[A-Z]{3}-[0-9A-Z]{26}", body), "本文に長い ID を出さない"
    assert "話 %s の人〔人1〕が支える。" % mark in text_of(body)
    assert "〔記録1〕 %s／伝聞／家族・親族／聞いた日 %s" % (fictional["r0"], TODAY) in refs and "〔人1〕 キーパーソン（順位 1）/%s" % fictional["p"] in refs


def test_a_pending_record_cannot_be_material(fictional, out):
    items = {"3-1": {"known": [{"text": "話 %s。" % letters(), "recordId": fictional["ai"]}]}}
    _stopped(out, {"display_code": fictional["code"], "items": items}, "この本人の、承認済みの記録として見つからない")


def _client(driver, admin, **props):
    """架空の本人を一人、ゲートで入れる（tests/test_skill_results_live.py と同じ入れ方）。返り値は本人の ID"""
    from nest.gate import write as gw
    made = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                      "nodes": [{"ref": "c", "label": "Client", "origin": "Human", "properties": dict({"familyName": "架空"}, **props)}],
                      "relationships": []}, driver)
    assert made["ok"], made["errors"]
    return made["ids"]["c"]


def test_a_record_of_another_client_cannot_be_material_and_is_told_in_the_same_words(driver, admin, fictional, out):
    from nest.gate import write as gw
    other = {"label": "Client", "id": _client(driver, admin)}
    text = "ほかの本人の話 %s" % letters()
    made = gw.submit({"requestId": "req-" + uuid.uuid4().hex, "actorStaffId": admin,
                      "nodes": [{"ref": "r", "label": "Record", "origin": "Human",
                                 "properties": {"kind": "Interview", "text": text, "quote": text, "certainty": "Hearsay",
                                                "informantKind": "Family"}}],
                      "relationships": [{"type": "ABOUT", "from": "r", "to": other},
                                        {"type": "AUTHORED_BY", "from": "r", "to": {"label": "Staff", "id": admin}}]}, driver)
    assert made["ok"], made["errors"]
    items = {"3-1": {"known": [{"text": "話 %s。" % letters(), "recordId": made["ids"]["r"]}]}}
    said = _stopped(out, {"display_code": fictional["code"], "items": items}, "この本人の、承認済みの記録として見つからない")
    assert "ほかの本人" not in said


def test_a_sentence_with_a_registered_name_is_stopped(driver, admin, fictional, out):
    name = letters()
    _client(driver, admin, givenName=name)
    for items in ({"2-1": {"known": [{"text": "%sさんが付き添う。" % name, "recordId": fictional["r0"]}]}},
                  {"2-1": {"view": "%sさんに集まっている。" % name}}):
        said = _stopped(out, {"display_code": fictional["code"], "items": items}, "登録済み")
        assert name not in said


def test_a_short_registered_name_stops_only_before_an_honorific_and_the_reason_tells_which_sentence(driver, admin, fictional, out):
    short = chr(0x4E00 + uuid.uuid4().int % 20000)   # 漢字一文字の架空の名
    _client(driver, admin, givenName=short)
    plain = {"5-1": {"known": [{"text": "一件目 %s。" % letters()}, {"text": "%sの話。" % short}]}}
    is_error, said = call({"display_code": fictional["code"], "items": plain})
    assert not is_error, said
    for f in out.iterdir():
        f.unlink()
    polite = {"5-1": {"known": [{"text": "一件目 %s。" % letters()}, {"text": "%sさんの話。" % short}]}}
    said = _stopped(out, {"display_code": fictional["code"], "items": polite}, "項目 5-1 の 2 件目の文")
    assert short not in said


def test_a_code_that_is_not_in_the_database_is_stopped(out):
    _stopped(out, {"display_code": "C-ZZZZZZ"}, "見つからない")
