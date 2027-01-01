"""D-1：架空の機関だけの資源の DB（2026-12-31 河原さん。台帳 G-137・G-138）。DB を使わない。

- 資源の側の向き先は、決まった二つ（公開＝127.0.0.1:38687、架空＝127.0.0.1:34687）。既定は公開。ほかの値は止める
- 向き先が架空のときは、個人の側と資源の側の両方に架空の印があるときだけ動く。片方だけなら、資源の側を読む前に止まる
- 向き先が公開のときに、資源の側に架空の印があれば止まる（公開の DB に架空の機関が入っている）
- 個人の側に実データの印があれば、架空の資源の DB とは組み合わせられない
- 資源の側を開く所は、全部、同じ確かめ（nest/resource_target.py）を通る
"""
import re
from pathlib import Path

import pytest

from nest import connections, db_marks, resource_target as rt

REPO = Path(__file__).resolve().parents[1]
PUBLIC, FICTIONAL = "bolt://127.0.0.1:38687", "bolt://127.0.0.1:34687"


class FakeDb:
    """印の照会にだけ答える偽の DB。印の照会のほかが来たら、数える（読む前に止まることを確かめる）"""

    def __init__(self, fictional=False, real=False, resource_mark=False, broken=False):
        self.fictional, self.real, self.resource_mark, self.broken = fictional, real, resource_mark, broken
        self.other, self.closed = 0, False

    def execute_query(self, query, params=None, **kw):
        if self.broken:
            raise OSError("つながらない")
        if query == db_marks.MARKS:
            return [{"fictional": self.fictional, "real": self.real}], None, None
        if query == db_marks.RESOURCE_MARK:
            return [{"marked": self.resource_mark}], None, None
        self.other += 1
        return [], None, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.closed = True
        return False


# ---- 向き先 ----
def test_the_default_target_is_the_public_resource_db(monkeypatch):
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    assert connections.resource_target() == "public" and connections.uri("resource") == PUBLIC
    assert connections.SETTINGS["resource"][1] == PUBLIC, "何も設定しなければ、今と同じ"


def test_the_fictional_target_is_one_fixed_local_port(monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    assert connections.uri("resource") == FICTIONAL
    assert connections.RESOURCE_TARGETS == {"public": PUBLIC, "fictional": FICTIONAL}
    assert all(u.startswith("bolt://127.0.0.1:") for u in connections.RESOURCE_TARGETS.values())


@pytest.mark.parametrize("value", ["", "Fictional", "real", "bolt://example.invalid:7687", "test"])
def test_an_unknown_target_stops(monkeypatch, value):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", value)
    with pytest.raises(RuntimeError, match="NEST_RESOURCE_TARGET"):
        connections.uri("resource")


def test_the_personal_side_does_not_follow_the_resource_target(monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    monkeypatch.delenv("NEST_DB_TARGET", raising=False)
    assert connections.uri("personal") == "bolt://127.0.0.1:37687"


def test_the_fictional_port_is_not_the_one_kept_for_the_real_db():
    """35687・35474 は、実データの DB の番号（台帳 G-117）。架空の資源の DB には使わない"""
    assert "35687" not in FICTIONAL and "34687" in FICTIONAL


# ---- 二つの印の五つの組み合わせ ----
COMBOS = [
    # 向き先, 個人の側（架空の印, 実データの印）, 資源の側の印, 動くか
    ("fictional", (True, False), True, True),
    ("fictional", (False, False), True, False),
    ("fictional", (True, False), False, False),
    ("public", (True, False), False, True),
    ("public", (False, False), False, True),
    ("public", (True, False), True, False),
    ("public", (False, False), True, False),
]


@pytest.mark.parametrize("target,personal,resource_mark,runs", COMBOS)
def test_the_two_marks_decide(target, personal, resource_mark, runs):
    p, r = FakeDb(fictional=personal[0], real=personal[1]), FakeDb(resource_mark=resource_mark)
    if runs:
        assert rt.require(p, r, target=target) is None
    else:
        with pytest.raises(rt.Stop):
            rt.require(p, r, target=target)
    assert p.other == 0 and r.other == 0, "確かめは印を読むだけ。資源の中身も個人の中身も読まない"


def test_the_reasons_say_which_side_is_missing():
    with pytest.raises(rt.Stop, match="個人の側に架空の印"):
        rt.require(FakeDb(), FakeDb(resource_mark=True), target="fictional")
    with pytest.raises(rt.Stop, match="資源の側に架空の印"):
        rt.require(FakeDb(fictional=True), FakeDb(), target="fictional")
    with pytest.raises(rt.Stop, match="公開"):
        rt.require(FakeDb(fictional=True), FakeDb(resource_mark=True), target="public")


def test_a_real_personal_db_never_goes_with_the_fictional_resource_db():
    """実データの DB（台帳 G-117）を作った後も、架空の資源の DB とは組み合わせられない。実データの印はまだどの DB にも無いので、
    今は「個人の側に架空の印が無ければ止まる」で足りる（印が何も無い DB も、実データの印だけの DB も止まる）"""
    for personal in (FakeDb(), FakeDb(real=True), FakeDb(fictional=True, real=True)):
        resource = FakeDb(resource_mark=True)
        with pytest.raises(rt.Stop):
            rt.require(personal, resource, target="fictional")
        assert resource.other == 0


def test_marks_that_cannot_be_read_stop_instead_of_counting_as_absent():
    with pytest.raises(rt.Stop, match="印を読めない"):
        rt.require(FakeDb(fictional=True), FakeDb(broken=True), target="fictional")
    with pytest.raises(rt.Stop, match="印を読めない"):
        rt.require(FakeDb(broken=True), FakeDb(resource_mark=True), target="fictional")
    with pytest.raises(rt.Stop, match="資源の DB が起きていない"):  # 向き先が公開のときの案内（2026-12-31 河原さん。台帳 G-139）
        rt.require(None, FakeDb(broken=True), target="public")


def test_an_unknown_target_stops_in_the_check_too():
    with pytest.raises(rt.Stop):
        rt.require(FakeDb(fictional=True), FakeDb(resource_mark=True), target="somewhere")


# ---- 開く所（driver）：確かめを通ってから渡す ----
@pytest.fixture
def opened(monkeypatch):
    made = {}

    def fake_driver(side):
        made.setdefault(side, []).append(made["make"][side]())
        return made[side][-1]
    monkeypatch.setattr(connections, "driver", fake_driver)
    return made


def test_driver_hands_over_the_resource_db_only_after_the_check(monkeypatch, opened):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    opened["make"] = {"resource": lambda: FakeDb(resource_mark=True), "personal": lambda: FakeDb(fictional=True)}
    with rt.driver(FakeDb(fictional=True)) as r:
        assert r is opened["resource"][0]
    assert r.closed and "personal" not in opened, "渡された個人の側を使う。開き直さない"
    with pytest.raises(rt.Stop):
        with rt.driver(FakeDb()) as r:
            raise AssertionError("ここには来ない")
    assert opened["resource"][1].closed and opened["resource"][1].other == 0


def test_driver_opens_the_personal_side_itself_when_none_is_given(monkeypatch, opened):
    """資源の照会口は個人の側を開いていない。向き先が架空のときは、印を読むためにだけ個人の側を開く"""
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    opened["make"] = {"resource": lambda: FakeDb(resource_mark=True), "personal": lambda: FakeDb()}
    with pytest.raises(rt.Stop, match="個人の側に架空の印"):
        with rt.driver():
            raise AssertionError("ここには来ない")
    assert opened["personal"][0].closed and opened["personal"][0].other == 0


def test_with_the_public_target_the_personal_side_is_not_opened(monkeypatch, opened):
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    opened["make"] = {"resource": lambda: FakeDb(), "personal": lambda: (_ for _ in ()).throw(AssertionError("開かない"))}
    with rt.driver() as r:
        assert r is opened["resource"][0]
    assert "personal" not in opened


def test_a_resource_db_that_is_down_is_reported_with_the_way_back(monkeypatch):
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")

    def down(side):
        raise OSError("つながらない")
    monkeypatch.setattr(connections, "driver", down)
    with pytest.raises(rt.Stop) as e:
        with rt.driver(FakeDb(fictional=True)):
            raise AssertionError("ここには来ない")
    assert "架空の資源の DB" in str(e.value) and "desktop_config.py public" in str(e.value), "公開の DB に黙って切り替えない。戻し方を言う"


def test_describe_names_the_db_being_read(monkeypatch):
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    assert rt.describe() == {"target": "public", "label": "公開情報の資源の DB"}
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    assert rt.describe() == {"target": "fictional", "label": "架空の機関だけの資源の DB（練習用）"}


# ---- 資源の側を開く所は、全部、確かめを通る ----
def _sources():
    return [p for d in ("nest", "scripts", "field-ui", "sos") for p in sorted((REPO / d).rglob("*.py"))]


def test_nothing_opens_the_resource_side_without_the_check():
    direct = [p.relative_to(REPO).as_posix() for p in _sources()
              if re.search(r"""driver\(\s*["']resource["']\s*\)""", p.read_text(encoding="utf-8"))]
    assert direct == [], "資源の側を名指しで開く所は無い"
    opens = [p.relative_to(REPO).as_posix() for p in _sources() if '_open("resource"' in p.read_text(encoding="utf-8")]
    assert opens == ["nest/resource_target.py"], "資源の側を開くのは、確かめの所だけ"
    through = [p.relative_to(REPO).as_posix() for p in _sources() if "resource_target.driver(" in p.read_text(encoding="utf-8")]
    assert through == ["nest/mcp_gate.py", "nest/mcp_resource.py", "scripts/pseudonymize.py", "scripts/review_proposals.py"]
    fixed = [p.relative_to(REPO).as_posix() for p in _sources() if "RESOURCE_TARGETS[" in p.read_text(encoding="utf-8")
             and p.name != "connections.py"]
    assert fixed == ["scripts/load_fictional_resource.py"], "向き先を選ばずに決まった番号へつなぐのは、架空の機関を入れる道具だけ"


def test_every_gate_tool_that_reads_the_resource_side_opens_it_through_the_check():
    text = (REPO / "nest" / "mcp_gate.py").read_text(encoding="utf-8")
    tools = re.findall(r"@server\.tool\(\)\ndef (\w+)\(.*?\n(?=\n\n@server\.tool|\n\nif __name__|\Z)", text, re.S)
    bodies = {name: text[text.index("def %s(" % name):] for name in tools}
    readers = {name for name in tools if "resource_target.driver(" in bodies[name].split("\n\n\n")[0]}
    assert readers == {"submit_proposal", "organization_candidates", "link_organization", "provider_alias",  # 2026-12-31：E-2（台帳 G-154）
                       "review_item", "reject_reason",  # 2027-01-01：L-エ（台帳 G-163。提供元の名前を窓に出すために読む）
                       "withdraw_reason"}  # 2027-01-01：取り消し（台帳 G-170。窓の中身をもう一度読んで、変わっていないかを確かめる）
    assert "架空の機関" not in " ".join(tools) and not [t for t in tools if "fictional" in t], "受付に、架空の機関を入れる道具を足さない"


def test_the_resource_query_tools_go_through_the_check(monkeypatch):
    from nest import mcp_resource
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    resource = FakeDb(resource_mark=False)
    monkeypatch.setattr(connections, "driver", lambda side: resource if side == "resource" else FakeDb(fictional=True))
    with pytest.raises(rt.Stop):
        mcp_resource.read_resource_cypher("MATCH (o:Organization) RETURN count(o) AS n")
    assert resource.other == 0, "止まるときは、資源の側を読まない"
    with pytest.raises(rt.Stop):
        mcp_resource.resource_version()


def test_resource_version_says_which_db_it_reads(monkeypatch):
    from nest import mcp_resource, resource_load
    monkeypatch.setattr(resource_load, "read_record", lambda: {"loaded": True, "schemaVersion": "0.0"})
    monkeypatch.delenv("NEST_RESOURCE_TARGET", raising=False)
    monkeypatch.setattr(connections, "driver", lambda side: (_ for _ in ()).throw(AssertionError("開かない")))
    assert mcp_resource.resource_version() == {"loaded": True, "schemaVersion": "0.0"}, "公開のときは、今までと同じ返事（DB を開かない）"
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    monkeypatch.setattr(connections, "driver", lambda side: FakeDb(fictional=True, resource_mark=True))
    out = mcp_resource.resource_version()
    assert out == {"target": "fictional", "label": "架空の機関だけの資源の DB（練習用）", "loaded": False,
                   "note": "tsunagu-net の一式ではない。架空の機関だけ（docs/fixtures/resource_kakuu.json）"}


def test_the_terminal_tools_stop_with_the_reason(monkeypatch, capsys):
    from tests import doc_commands
    monkeypatch.setenv("NEST_RESOURCE_TARGET", "fictional")
    monkeypatch.setattr(connections, "driver", lambda side: FakeDb(fictional=False, resource_mark=True))
    review = doc_commands.load("review_proposals.py")
    from nest import ids
    assert review.main(["show", "--id", ids.new_id("INV")]) == 1
    out = capsys.readouterr().out
    assert "止めた" in out and "個人の側に架空の印" in out
    pseudo = doc_commands.load("pseudonymize.py")
    assert pseudo.main(["org", "--code", "C-ZZZZZZ"]) == 1
    assert "個人の側に架空の印" in capsys.readouterr().out
