"""止まった理由が Claude Desktop に届くこと（2026-12-31 河原さん。台帳 G-140）。DB を使わない。

mcp の部品は、ToolError 以外の例外を「Error executing tool <名前>」だけに置き換える。f7837a6 までは、資源の側の止まり方
（resource_target.Stop・Unreachable）、職員 ID の設定の誤り、向き先と設定の誤りが、この置き換えで消えていた。
ここは、関数を直接呼ばず、MCPServer を通して道具を呼び（mcp の Client を同じプロセスでつなぐ）、返った文を見る。

- 決まった止まり方だけ、理由が届く。知らない例外の文は、今のとおり外に出さない
- 届く文に、パスワード・設定の値が入らない
- 受付（nest-gate）・個人の照会口・資源の照会口の全部の道具で、止まる場面を一つずつ
"""
import asyncio

import pytest
from mcp import Client
from neo4j.exceptions import AuthError, ServiceUnavailable

from nest import connections, db_marks, egress, mcp_gate, mcp_personal, mcp_resource, resource_target as rt

STAFF = "STF-01AAAAAAAAAAAAAAAAAAAAAAAA"
CODE = "C-ZZZZZZ"
INV = "INV-01AAAAAAAAAAAAAAAAAAAAAAAA"
ORG = "ORG-01AAAAAAAAAAAAAAAAAAAAAAAA"
SECRET = "hunter2-himitsu"
CRASH = "Error executing tool %s"
DOCUMENT = {"documentKind": "ProvisionDocument", "providerName": "つばさ"}
LINK = {"code": CODE, "involvement_id": INV, "choice_token": "印"}  # 2026-12-31：案 B。選んだ機関は渡さない（台帳 G-148）
CHOOSE = {"code": CODE, "choice_token": "印"}


def call(server, name, args=None):
    """MCPServer を通して道具を呼ぶ。返すのは（止まったか, Claude Desktop に届く文）"""
    async def go():
        async with Client(server) as client:
            result = await client.call_tool(name, args or {})
            return result.is_error, "\n".join(c.text for c in result.content if getattr(c, "text", None))
    return asyncio.run(go())


class Db:
    """偽の接続。fail があれば、どの照会でもそれを出す"""

    def __init__(self, fail=None, marked=False, fictional=True):
        self.fail, self.marked, self.fictional = fail, marked, fictional

    def execute_query(self, query, params=None, **kw):
        if self.fail:
            raise self.fail
        if query == db_marks.MARKS:
            return [{"fictional": self.fictional, "real": False}], None, None
        if query == db_marks.RESOURCE_MARK or "NestLiveProbe" in query:
            return [{"marked": self.marked if query == db_marks.RESOURCE_MARK else self.fictional}], None, None
        return [], None, None

    def session(self, **kw):
        if self.fail:
            raise self.fail
        raise AssertionError("ここまで来ない")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def world(monkeypatch, tmp_path):
    state = {"personal": Db(), "resource": Db(), "down": set(), "opened": {"personal": 0, "resource": 0}}

    def fake_driver(side):
        state["opened"][side] += 1
        return state[side]

    def fake_reach(host, port, timeout):
        side = "personal" if port == 37687 else "resource"
        if side in state["down"]:
            raise ConnectionRefusedError("つながらない（試験）")
    monkeypatch.setattr(connections, "driver", fake_driver)
    monkeypatch.setattr(connections, "_reach", fake_reach)
    monkeypatch.setenv("NEST_GATE_STAFF_ID", STAFF)
    monkeypatch.setenv("NEST_PERSONAL_PASSWORD", SECRET)
    monkeypatch.setenv("NEST_RESOURCE_PASSWORD", SECRET)
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.delenv("NEST_DB_TARGET", raising=False)
    monkeypatch.setattr(mcp_gate, "CONFIG", tmp_path / "no-such-nest-gate.env")
    monkeypatch.setattr(egress, "authorize", lambda row: (_ for _ in ()).throw(egress.EgressDenied("記録が無い（試験）")))
    return state


def stopped(server, name, args, *words):
    error, text = call(server, name, args)
    assert error, "止まる"
    assert text != CRASH % name, "理由が消えている"
    assert text.startswith(CRASH % name + ": "), text
    for w in words:
        assert w in text, text
    assert SECRET not in text
    return text


# ---- 受付（nest-gate）の道具 ----

def test_submit_proposal_tells_that_the_resource_db_is_down(world):
    world["down"] = {"resource"}
    text = stopped(mcp_gate.server, "submit_proposal", {"code": CODE, "original": "架空", "proposal": DOCUMENT},
                   "資源の DB が起きていない", "管理者が起動する")
    assert "公開に戻すには" not in text and world["opened"]["resource"] == 0, "つながらなければ、開かずにすぐ止まる"


def test_organization_candidates_tells_that_the_resource_db_is_down(world):
    world["down"] = {"resource"}
    stopped(mcp_gate.server, "organization_candidates", {"code": CODE, "involvement_id": INV, "org_name_in_document": "つばさ"},
            "資源の DB が起きていない", "管理者が起動する")


def test_link_organization_tells_that_the_marks_do_not_match(world):
    world["resource"] = Db(marked=True)  # 向き先は公開なのに、資源の側に架空の印
    stopped(mcp_gate.server, "link_organization", LINK, "架空の印", "管理者が資源の DB を確かめる")


def test_choose_provider_tells_that_the_staff_id_is_not_set(world, monkeypatch):
    monkeypatch.delenv("NEST_GATE_STAFF_ID")
    stopped(mcp_gate.server, "choose_provider", CHOOSE, "NEST_GATE_STAFF_ID が設定されていない", "管理者が設定する")


def test_a_malformed_staff_id_is_told_without_its_value(world, monkeypatch):
    monkeypatch.setenv("NEST_GATE_STAFF_ID", "STF-" + SECRET)
    stopped(mcp_gate.server, "choose_provider", CHOOSE, "職員の ID（STF-…）でなければならない")


# ---- choose_person（既にいる人を選ぶ。2027-01-02 河原さん。台帳 G-182）：止まる場面。引数の形は choose_provider と同じ ----

def test_choose_person_tells_that_the_staff_id_is_not_set(world, monkeypatch):
    monkeypatch.delenv("NEST_GATE_STAFF_ID")
    stopped(mcp_gate.server, "choose_person", CHOOSE, "NEST_GATE_STAFF_ID が設定されていない", "管理者が設定する")


def test_choose_person_tells_that_the_db_is_not_marked_fictional(world):
    world["personal"] = Db(fictional=False)
    error, text = call(mcp_gate.server, "choose_person", CHOOSE)
    assert error and text != CRASH % "choose_person" and text.startswith(CRASH % "choose_person" + ": "), text


# ---- provider_alias（E-2。2026-12-31 河原さん。台帳 G-154）：止まる場面。どれも、文字を打つ窓を出す前に止まる ----

ALIAS = {"code": CODE, "alias_token": "x" * 32}


def test_provider_alias_tells_that_the_fictional_resource_db_is_down_with_the_way_back(world, monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    world["down"] = {"resource"}
    stopped(mcp_gate.server, "provider_alias", ALIAS, "架空の資源の DB", "起きていない", "公開に戻すには")
    assert world["opened"]["resource"] == 0, "つながらなければ、開かずにすぐ止まる"


def test_provider_alias_tells_that_the_resource_db_is_down(world):
    world["down"] = {"resource"}
    text = stopped(mcp_gate.server, "provider_alias", ALIAS, "資源の DB が起きていない", "管理者が起動する")
    assert "公開に戻すには" not in text and world["opened"]["resource"] == 0


def test_provider_alias_tells_that_the_marks_do_not_match(world):
    world["resource"] = Db(marked=True)  # 向き先は公開なのに、資源の側に架空の印
    stopped(mcp_gate.server, "provider_alias", ALIAS, "架空の印", "管理者が資源の DB を確かめる")


def test_provider_alias_tells_that_the_staff_id_is_not_set(world, monkeypatch):
    monkeypatch.delenv("NEST_GATE_STAFF_ID")
    stopped(mcp_gate.server, "provider_alias", ALIAS, "NEST_GATE_STAFF_ID が設定されていない", "管理者が設定する")


# ---- review_item・reject_reason（L-エ。2027-01-01 河原さん。台帳 G-163）：止まる場面。どれも、窓を出す前に止まる ----

REVIEW = {"code": CODE, "target_id": "REC-01AAAAAAAAAAAAAAAAAAAAAAAA"}
REJECT = {"code": CODE, "reject_token": "x" * 32}
WITHDRAW = {"code": CODE, "withdraw_token": "x" * 32}  # 2027-01-01：取り消し（台帳 G-170）


@pytest.mark.parametrize("name, args", [("review_item", REVIEW), ("reject_reason", REJECT), ("withdraw_reason", WITHDRAW)])
def test_the_review_tools_tell_that_the_staff_id_is_not_set(world, monkeypatch, name, args):
    monkeypatch.delenv("NEST_GATE_STAFF_ID")
    stopped(mcp_gate.server, name, args, "NEST_GATE_STAFF_ID が設定されていない", "管理者が設定する")


@pytest.mark.parametrize("name, args", [("review_item", REVIEW), ("reject_reason", REJECT), ("withdraw_reason", WITHDRAW)])
def test_the_review_tools_do_not_need_the_resource_db_before_the_window(world, name, args):
    """資源の DB が起きていなくても、承認・差し戻しの入口では止まらない（提供元の名前は、窓の中身を作る所で引く）"""
    world["down"] = {"resource"}
    error, text = call(mcp_gate.server, name, args)
    assert "資源の DB が起きていない" not in text and world["opened"]["resource"] == 0 and SECRET not in text


@pytest.mark.parametrize("name, args", [
    ("submit_proposal", {"code": CODE, "original": "架空", "proposal": {"documentKind": "OwnCaseRecord"}}),
    ("organization_candidates", {"code": CODE, "involvement_id": INV, "org_name_in_document": "つばさ"}),
    ("link_organization", LINK), ("choose_provider", CHOOSE), ("provider_alias", ALIAS), ("choose_person", CHOOSE),
    ("review_item", REVIEW), ("reject_reason", REJECT), ("withdraw_reason", WITHDRAW)])
def test_every_gate_tool_tells_that_the_personal_db_is_down_without_opening_it(world, name, args):
    world["down"] = {"personal"}
    stopped(mcp_gate.server, name, args, "個人の DB が起きていない", "管理者が起動する")
    assert world["opened"] == {"personal": 0, "resource": 0}


def test_an_own_record_with_an_org_name_goes_in_without_waiting_when_the_resource_db_is_down(world, monkeypatch):
    from nest.gate import write as gw
    world["down"] = {"resource"}
    world["personal"] = Personal()
    monkeypatch.setattr(gw, "submit", lambda req, driver, **kw: {"ok": True, "errors": [], "ids": {n["ref"]: "X" for n in req["nodes"]}})
    quote = "通っている「つばさ」の生活支援員から電話で聞き取った。"
    proposal = {"documentKind": "OwnCaseRecord",
                "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Unspecified", "informantKind": "Agency"}],
                "involvements": [{"quote": quote, "kind": "ServiceProvision", "orgName": "つばさ"}]}
    error, text = call(mcp_gate.server, "submit_proposal",
                       {"code": CODE, "original": "架空の面接記録（例）\n" + quote + "\n", "proposal": proposal})
    assert not error and world["opened"]["resource"] == 0, "資源の側を開かない（33 秒待たない）"
    assert "候補を引けなかった" in text and "未確定" in text


class Personal(Db):
    def execute_query(self, query, params=None, **kw):
        if "displayCode" in query and query != db_marks.MARKS and "NestLiveProbe" not in query:
            return [{"id": "CLI-01BBBBBBBBBBBBBBBBBBBBBBBB"}], None, None
        return super().execute_query(query, params, **kw)


# ---- 個人の照会口 ----

def test_read_personal_cypher_tells_that_the_personal_db_is_down(world):
    world["down"] = {"personal"}
    stopped(mcp_personal.server, "read_personal_cypher", {"query": "RETURN 1"}, "個人の DB が起きていない", "管理者が起動する")
    assert world["opened"]["personal"] == 0


def test_read_quote_tells_a_wrong_target_without_its_value(world, monkeypatch):
    monkeypatch.setenv("NEST_DB_TARGET", SECRET)
    stopped(mcp_personal.server, "read_quote", {"record_id": "REC-x"}, "NEST_DB_TARGET は trial か test のどちらか")


def test_read_quote_tells_a_missing_password_by_the_name_of_the_setting_only(world, monkeypatch):
    def no_password(side):
        raise connections.SettingError("NEST_PERSONAL_PASSWORD が設定されていない（設定のファイル）")
    monkeypatch.setattr(connections, "driver", no_password)
    stopped(mcp_personal.server, "read_quote", {"record_id": "REC-x"}, "NEST_PERSONAL_PASSWORD が設定されていない")


def test_the_personal_tools_tell_a_wrong_password_as_a_setting_error(world):
    world["personal"] = Db(fail=AuthError("unauthorized %s" % SECRET))
    text = stopped(mcp_personal.server, "read_personal_cypher", {"query": "RETURN 1"}, "DB の設定が合わない", "管理者が確かめる")
    assert "unauthorized" not in text, "DB の返した文は出さない"


def test_personal_schema_opens_nothing_and_answers(world):
    world["down"] = {"personal", "resource"}
    error, text = call(mcp_personal.server, "personal_schema")
    assert not error and world["opened"] == {"personal": 0, "resource": 0}


def test_the_guard_reason_still_reaches(world):
    world["personal"] = Db(fictional=False)
    stopped(mcp_personal.server, "read_personal_cypher", {"query": "RETURN 1"}, "NEXT-02", "架空の印")


# ---- 資源の照会口 ----

def test_read_resource_cypher_tells_that_the_resource_db_is_down(world):
    world["down"] = {"resource"}
    text = stopped(mcp_resource.server, "read_resource_cypher", {"query": "RETURN 1"}, "資源の DB が起きていない", "管理者が起動する")
    assert "公開に戻すには" not in text and world["opened"]["resource"] == 0


def test_read_resource_cypher_tells_a_wrong_password_as_a_setting_error(world):
    world["resource"] = Db(fail=AuthError("unauthorized %s" % SECRET))
    text = stopped(mcp_resource.server, "read_resource_cypher", {"query": "RETURN 1"}, "資源の DB の設定が合わない", "管理者が確かめる")
    assert "起きていない" not in text and "unauthorized" not in text


def test_read_resource_cypher_tells_a_missing_password_as_a_setting_error(world, monkeypatch):
    def no_password(side):
        raise connections.SettingError("NEST_RESOURCE_PASSWORD が設定されていない（設定のファイル）")
    monkeypatch.setattr(connections, "driver", no_password)
    stopped(mcp_resource.server, "read_resource_cypher", {"query": "RETURN 1"}, "資源の DB の設定が合わない", "管理者が確かめる")


def test_resource_version_tells_a_wrong_target_without_its_value(world, monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", SECRET)
    stopped(mcp_resource.server, "resource_version", {}, "NEST_RESOURCE_TARGET は public か fictional のどちらか")


def test_resource_version_tells_that_the_fictional_db_is_down_with_the_way_back(world, monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    world["down"] = {"resource"}
    stopped(mcp_resource.server, "resource_version", {}, "架空の資源の DB", "起きていない", "公開に戻すには")


# ---- 知らない例外は、今のとおり外に出さない ----

@pytest.mark.parametrize("failure", [ValueError("中身 %s" % SECRET), RuntimeError("設定 %s" % SECRET), KeyError(SECRET)])
def test_an_unknown_exception_is_not_told(world, failure):
    world["personal"] = Db(fail=failure)
    error, text = call(mcp_personal.server, "read_personal_cypher", {"query": "RETURN 1"})
    assert error and text == CRASH % "read_personal_cypher"


def test_a_db_that_drops_after_the_check_is_told_by_a_fixed_sentence(world):
    world["personal"] = Db(fail=ServiceUnavailable("bolt://127.0.0.1:37687 %s" % SECRET))
    text = stopped(mcp_personal.server, "read_personal_cypher", {"query": "RETURN 1"}, "DB につながらない", "管理者")
    assert "bolt://" not in text


def test_an_unknown_exception_in_the_resource_side_is_not_told(world):
    world["resource"] = Db(marked=False)
    world["resource"].session = lambda **kw: (_ for _ in ()).throw(ValueError("中身 %s" % SECRET))
    error, text = call(mcp_resource.server, "read_resource_cypher", {"query": "RETURN 1"})
    assert error and SECRET not in text


# ---- 支援の輪の確認事項の道具（2027-01-02 河原さん。台帳 G-187） ----

def test_support_circle_pdf_tells_that_the_db_is_down(world):
    world["down"].add("personal")
    stopped(mcp_personal.server, "support_circle_pdf", {"display_code": CODE}, "DB が起きていない", "管理者")
    assert world["opened"]["personal"] == 0


def test_support_circle_pdf_tells_a_wrong_shape_without_opening_the_db(world):
    stopped(mcp_personal.server, "support_circle_pdf", {"display_code": "架空 太郎"}, "何も作っていない", "仮名")
    assert world["opened"]["personal"] == 0


def test_support_circle_pdf_does_not_tell_an_unknown_exception(world):
    world["personal"] = Db(fail=ValueError("中身 %s" % SECRET))
    error, text = call(mcp_personal.server, "support_circle_pdf", {"display_code": CODE})
    assert error and text == CRASH % "support_circle_pdf"


# ---- 全部の道具に場面がある・入口がそろっている ----

SCENES = {"nest-gate": {"submit_proposal", "organization_candidates", "link_organization", "choose_provider", "provider_alias",
                        "review_item", "reject_reason", "withdraw_reason", "choose_person"},
          "nest-personal": {"read_personal_cypher", "read_quote", "personal_schema", "support_circle_pdf"},
          "nest-resource": {"read_resource_cypher", "resource_version"}}


@pytest.mark.parametrize("server", [mcp_gate.server, mcp_personal.server, mcp_resource.server], ids=lambda s: s.name)
def test_every_tool_of_the_three_servers_has_a_scene_here_and_uses_the_shared_entry(server):
    from nest import mcp_entry

    async def names():
        async with Client(server) as client:
            return {t.name for t in (await client.list_tools()).tools}
    assert asyncio.run(names()) == SCENES[server.name], "道具を足したら、止まる場面をここに足す"
    assert isinstance(server, mcp_entry.Server), "受付と照会口は、同じ入口を使う"


def test_the_terminal_tools_keep_the_same_kinds_of_errors():
    assert issubclass(connections.SettingError, RuntimeError) and issubclass(mcp_gate.StaffSetting, RuntimeError)
    assert issubclass(rt.Misconfigured, rt.Unreachable), "設定の誤りも、つながらないことの一つ（自分の記録は main と同じに入る）"
