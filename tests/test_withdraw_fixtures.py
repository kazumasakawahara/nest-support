"""取り消しの通し用の、架空の手本（docs/fixtures/kakuu_withdraw_*）。DB を使わない。2027-01-01 河原さん。台帳 G-170。

- 一つ目の案：別の人の話を取り違えて入れた、という想定の記録二件と禁忌の候補一件。受付の点検を通る
- 二つ目の案：取り消しの案の形（kind と targetId だけ。原文は空）。targetId は、入れた後に分かる ID に書き換えてから出す
- 手本の日付は、今日（2027-01-01）より先にしない。名前を書かない
"""
import json
from pathlib import Path

from nest.gate import intake

ROOT = Path(__file__).resolve().parents[1] / "docs" / "fixtures"
CLIENT, STAFF = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ", "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"


def _load(name):
    data = json.loads((ROOT / name).read_text(encoding="utf-8"))
    assert "架空" in data.pop("_fictional")
    return data


def test_the_first_proposal_passes_the_intake_with_two_records_and_one_ng_action():
    original = (ROOT / "kakuu_withdraw_original.txt").read_text(encoding="utf-8")
    proposal = _load("kakuu_withdraw_first_proposal.json")
    proposal["clientId"] = CLIENT
    rep = intake.check(proposal, original, actor_staff_id=STAFF, request_id="req-withdraw-first")
    assert rep["ok"] and rep["warnings"] == [], rep["errors"]
    labels = sorted(n["label"] for n in rep["request"]["nodes"])
    assert labels == ["NgAction", "Record", "Record"]
    assert "2026年12月20日" in original and "2027" not in original, "手本の日付は、今日より先にしない"
    assert {f["heardOn"] for f in proposal["facts"]} == {"2026-12-20"}
    (ng,) = [n for n in rep["request"]["nodes"] if n["label"] == "NgAction"]
    assert ng["properties"]["riskLevel"] == "LifeThreatening"


def test_the_withdraw_proposal_has_only_the_kind_and_the_target_and_passes_with_an_empty_original():
    proposal = _load("kakuu_withdraw_proposal.json")
    assert proposal == {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": "REC-（入れた後に分かる ID）"}]}
    stopped = intake.check(dict(proposal, clientId=CLIENT), "", actor_staff_id=STAFF, request_id="req-withdraw")
    assert not stopped["ok"] and any("targetId" in e for e in stopped["errors"]), "ID を書き換えないまま出すと、止まる"
    proposal["changes"][0]["targetId"] = "REC-01HZZZZZZZZZZZZZZZZZZZZZZZ"
    rep = intake.check(dict(proposal, clientId=CLIENT), "", actor_staff_id=STAFF, request_id="req-withdraw")
    assert rep["ok"], rep["errors"]
    (node,) = rep["request"]["nodes"]
    assert (node["label"], node["properties"]["kind"], node["properties"]["payload"]) == ("ChangeProposal", "Withdraw", "{}")


def test_the_readme_lists_the_withdraw_files():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for word in ("kakuu_withdraw_original.txt", "kakuu_withdraw_first_proposal.json", "kakuu_withdraw_proposal.json",
                 "2027-01-01-withdraw-mac-steps.md"):
        assert word in readme, word
