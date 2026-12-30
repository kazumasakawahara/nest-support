"""計画 L-1 のうち任意後見（効力前）（2026-12-30 河原さん）。DB を使わない。正典は変えない（SCHEMA §4.2、SEMANTICS SEM-GUARD-01）。

(1) 原文に、任意後見の契約をしたことと、まだ効力が無いことがはっきり書かれているときだけ、
    後見の関わり（kind Guardianship、guardianshipType VoluntaryGuardianshipContracted）の案を出せる
(2) 効力の有無が読めないとき、効力が生じていると読めるとき、ほかの後見の類型は、案にせず止める（事実の記録としてだけ残す）
(3) 受任者が原文に無ければ、推測せず未確定（機関にも人にも結ばない）
(4) 事例 C-1（docs/fixtures/kakuu_sakura.md）で確かめる
"""
import re
from pathlib import Path

import pytest

from nest.gate import intake
from nest.gate import validate as gv

REPO = Path(__file__).resolve().parents[1]
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
CONTRACTED = "VoluntaryGuardianshipContracted"


def _c1():
    text = (REPO / "docs" / "fixtures" / "kakuu_sakura.md").read_text(encoding="utf-8")
    return re.search(r"^### C-1 原文[^\n]*\n(?:(?!### )[^\n]*\n)*?```text\n(.*?)^```", text, re.M | re.S).group(1)


C1_QUOTE = "任意後見 の 契約 を 公証役場 で 2026年10月 に した（まだ 効力は ない）。"


def _check(quote, original=None, certainty="Unspecified", **inv):
    body = {"quote": quote, "kind": "Guardianship", "guardianshipType": CONTRACTED}
    body.update(inv)
    body = {k: v for k, v in body.items() if v is not None}
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": quote, "recordKind": "Document", "certainty": certainty, "informantKind": "Family"}],
         "involvements": [body]}
    return intake.check(p, original or "架空のメモ\n" + quote + "\n", actor_staff_id=ACTOR, request_id="req-vg")


def _involvement(req):
    [node] = [n for n in req["nodes"] if n["label"] == "Involvement"]
    return node


def test_case_c1_gives_a_contracted_voluntary_guardianship_without_a_guardian():
    rep = _check(C1_QUOTE, _c1())
    assert rep["ok"], rep["errors"]
    req = rep["request"]
    inv = _involvement(req)
    assert inv["origin"] == "AiExtracted"
    assert inv["properties"] == {"kind": "Guardianship", "guardianshipType": CONTRACTED, "howEnded": "Unknown", "certainty": "Unspecified"}, \
        "確度は根拠の記録のもの（印の無い母のメモは「確度の記載なし」）。契約の日（年月まで）は書かない"
    rels = req["relationships"]
    assert {"type": "CONCERNS", "from": inv["ref"], "to": {"label": "Client", "id": CLIENT}} in rels
    assert {"type": "EVIDENCED_BY", "from": inv["ref"], "to": "fact-1"} in rels
    assert not [r for r in rels if r["type"] == "HAS_INVOLVEMENT"], "受任者が原文に無いので、機関にも人にも結ばない（未確定）"
    assert not [n for n in req["nodes"] if n["label"] in ("Organization", "Person")]
    out = gv.validate(req)
    assert out["ok"], out["errors"]
    assert [n["status"] for n in out["nodes"] if n["label"] == "Involvement"] == ["Pending"]


@pytest.mark.parametrize("quote", [
    "任意後見の契約を公証役場でした。まだ効力はない",
    "任意後見契約を結んだ。効力はまだ生じていない",
    "任意後見契約を締結済み。まだ発効していない",
    "任意後見の契約をしている。任意後見監督人はまだ選任されていない",
    "任意後見契約を公正証書で結んだ（効力は発生していない）",
    "任意後見契約を結んだが、効力が無い段階",
    "任意後見契約を結んだ（効力前）",
])
def test_clear_statements_of_a_contract_not_yet_in_effect_pass(quote):
    rep = _check(quote)
    assert rep["ok"], rep["errors"]
    assert _involvement(rep["request"])["properties"]["guardianshipType"] == CONTRACTED


@pytest.mark.parametrize("quote,why", [
    ("任意後見の契約を公証役場でした", "効力の有無が読めない"),
    ("任意後見の契約をした。効力があるかは分からない", "効力の有無が読めない"),
    ("任意後見の契約をした。まだ効力はないと思う", "効力の有無が読めない"),
    ("任意後見の契約をした。まだ効力はないらしい", "効力の有無が読めない"),
    ("任意後見の契約をした。効力が無いわけではない", "効力の有無が読めない"),
    ("任意後見の契約をした。任意後見監督人が選任された", "効力が生じている"),
    ("任意後見の契約をした。先月、効力が生じた", "効力が生じている"),
    ("任意後見契約は発効している", "効力が生じている"),
    ("任意後見の契約をした。前はまだ効力がなかったが、先月、監督人が選任された", "効力が生じている"),
    ("任意後見の契約をする予定。まだ効力はない", "契約をしたこと"),
    ("任意後見を考えている。まだ効力はない", "契約をしたこと"),
    ("任意後見の契約はまだしていない。効力はない", "契約をしたこと"),
    ("成年後見の申立てをした。まだ効力はない", "任意後見"),
    ("契約を公証役場でした。まだ効力はない", "任意後見"),
])
def test_unclear_or_effective_statements_stop_and_stay_as_a_fact(quote, why):
    rep = _check(quote)
    assert not rep["ok"] and rep["request"] is None, quote
    assert any("関わり 1" in e and why in e and "事実の記録としてだけ残す" in e for e in rep["errors"]), rep["errors"]


@pytest.mark.parametrize("gtype", ["Guardianship", "Curatorship", "Assistance", "VoluntaryGuardianship", None, "任意後見受任者"])
def test_other_types_of_guardianship_are_not_proposed(gtype):
    rep = _check(C1_QUOTE, _c1(), guardianshipType=gtype)
    assert not rep["ok"], gtype
    assert any("関わり 1" in e and CONTRACTED in e and "事実の記録としてだけ残す" in e for e in rep["errors"]), rep["errors"]


def test_the_type_is_written_only_on_a_guardianship():
    rep = _check(C1_QUOTE, _c1(), kind="AgencyContract")
    assert not rep["ok"] and any("guardianshipType" in e and "Guardianship" in e for e in rep["errors"]), rep["errors"]


def test_a_guardian_is_not_guessed():
    # 住所からの推定の候補（orgId）では結ばない
    org = "ORG-01HZZZZZZZZZZZZZZZZZZZZZZZ"
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "facts": [{"quote": C1_QUOTE, "recordKind": "Document", "certainty": "Unspecified", "informantKind": "Family"}],
         "involvements": [{"quote": C1_QUOTE, "kind": "Guardianship", "guardianshipType": CONTRACTED, "orgId": org}]}
    rep = intake.check(p, _c1(), actor_staff_id=ACTOR, request_id="req-vg",
                       estimate={"candidates": [{"orgId": org, "kind": "GuardianshipCenter"}], "basis": "CurrentFallback", "notes": []})
    assert not rep["ok"] and any("推定" in e for e in rep["errors"]), rep["errors"]
    # 引用に無い名前は書けない
    rep = _check(C1_QUOTE, _c1(), orgName="架空後見センター")
    assert not rep["ok"] and any("orgName" in e for e in rep["errors"]), rep["errors"]
    # 契約の日・始まりの日は書けない
    for extra in ("startDate", "note"):
        rep = _check(C1_QUOTE, _c1(), **{extra: "2026-10-01"})
        assert not rep["ok"] and any(extra in e for e in rep["errors"]), rep["errors"]


def test_a_guardian_named_in_the_quote_goes_to_the_candidates_for_the_staff():
    quote = "「架空後見センターひかり」と任意後見の契約を結んだ。効力はまだ生じていない"
    rep = _check(quote, "架空のメモ\n%s。【伝聞】\n" % quote, certainty="Hearsay", orgName="架空後見センターひかり")
    assert rep["ok"], rep["errors"]
    inv = _involvement(rep["request"])
    assert inv["properties"] == {"kind": "Guardianship", "guardianshipType": CONTRACTED, "howEnded": "Unknown", "certainty": "Hearsay"}
    assert not [r for r in rep["request"]["relationships"] if r["type"] == "HAS_INVOLVEMENT"], "機関は職員が候補から選ぶ"
    assert gv.validate(rep["request"])["ok"]


def test_the_voluntary_guardianship_of_a_parent_concerns_the_parent():
    """親が親自身のために結んだ任意後見は、親についての関わり（SEMANTICS SEM-GUARD-01）。"""
    quote = "母は自分の任意後見の契約をした。まだ効力はない"
    p = {"documentKind": "OwnCaseRecord", "clientId": CLIENT,
         "newPeople": [{"ref": "mother", "relation": {"kind": "Parent", "quote": quote}}],
         "facts": [{"quote": quote, "recordKind": "Interview", "certainty": "Hearsay", "informantKind": "Family"}],
         "involvements": [{"quote": quote, "kind": "Guardianship", "guardianshipType": CONTRACTED, "concerns": "mother"}]}
    rep = intake.check(p, "架空のメモ\n%s。【伝聞】\n" % quote, actor_staff_id=ACTOR, request_id="req-vg")
    assert rep["ok"], rep["errors"]
    inv = _involvement(rep["request"])
    assert {"type": "CONCERNS", "from": inv["ref"], "to": "mother"} in rep["request"]["relationships"]
    assert inv["properties"]["certainty"] == "Hearsay"
    assert gv.validate(rep["request"])["ok"]
