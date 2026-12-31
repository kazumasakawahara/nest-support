"""N-11〜N-16：書き込みの案を受ける入口（nest/gate/intake.py）。DB を使わない。AI を使わない点検。

tsunagu-net の tests/test_intake.py の例（両方向・架空）を写し、nest-support の形（本人一人。世帯を持たない）に合わせた（N-11）。
検出すべき入力と通すべき入力の両方を確かめる：
- 原文に無い引用（N-12）・数字を足した本文（N-13）・確度の格上げと格下げ（N-14）・型に無い項目（N-15）は、直さずに止める
- 情報提供の書面は確度を二段で持つ（提供元がどう知ったか＝原文の印、受けた側から見て＝他の機関からの情報）
- 人は既にある ID か、案の中の新しい人（Pending）だけ。名前で既にいる人に結び付けない（N-16）
- 原本の指紋は道具が原文から作る（案には書かせない）
- 提供元の機関：案には原文の名前（providerName）だけを書き、機関 ID は職員が候補から選んで provider_org_id で渡す（N-24。
  手本の tsunagu-net は案に providerOrgId を書く形。ここは手本と分かれる。台帳 G-56）
"""
import copy
import hashlib
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "intake"
ORIGINAL = (FIXTURES / "provision_document.md").read_text(encoding="utf-8")
OWN = (FIXTURES / "own_record.md").read_text(encoding="utf-8")

CLIENT = "CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ"
PROVIDER = "ORG-01HPPPPPPPPPPPPPPPPPPPPPPP"
PROVIDER_NAME = "デイサービス事業所"
PER = "PER-01H11111111111111111111111"
ACTOR = "STF-01HZZZZZZZZZZZZZZZZZZZZZZZ"
BRUISE = "ハナの右上腕に、指の形に見えるあざ（2か所）を送迎時に確認し、写真を記録"


def _intake():
    from nest.gate import intake
    return intake


def _fact(quote, certainty="Hearsay", provider="Confirmed", **over):
    f = {"quote": quote, "recordKind": "Document", "certainty": certainty, "providerCertainty": provider,
         "informantKind": "DocumentOnly"}  # 書面の事実の情報源（正典 v0.15。SEM-REC-07）
    f.update(over)
    return f


def _proposal(facts=None, **over):
    p = {"documentKind": "ProvisionDocument", "providerName": PROVIDER_NAME, "clientId": CLIENT, "receivedOn": "2026-09-15",
         "facts": facts if facts is not None else [_fact(BRUISE)]}
    p.update(over)
    return p


def _check(proposal, original=ORIGINAL, provider_org_id="default"):
    """提供元の機関は、職員が候補から選んで別に渡す（N-24）。既定は、書面なら PROVIDER を選んだことにする。"""
    if provider_org_id == "default":
        provider_org_id = PROVIDER if proposal.get("documentKind") == "ProvisionDocument" else None
    return _intake().check(proposal, original, actor_staff_id=ACTOR, request_id="req-intake", provider_org_id=provider_org_id)


def _records(rep):
    return [n for n in rep["request"]["nodes"] if n["label"] == "Record"]


# ---- 入口の形（N-12） ----

def test_quote_not_in_original_stops():
    rep = _check(_proposal([_fact("ハナの左腕にあざがある")]))
    assert not rep["ok"] and any("原文に無い" in e for e in rep["errors"])
    assert rep["request"] is None


def test_quote_must_be_present():
    rep = _check(_proposal([_fact("")]))
    assert not rep["ok"] and any("引用" in e for e in rep["errors"])


def test_quote_ignores_only_whitespace_differences():
    rep = _check(_proposal([_fact("ハナの右上腕に、 指の形に見えるあざ（2か所）を\n送迎時に確認し、写真を記録")]))
    assert not any("原文に無い" in e for e in rep["errors"])


def test_document_kind_and_provider_rules():
    assert not _check(_proposal(), provider_org_id=None)["ok"]              # 書面なのに提供元を職員が選んでいない（N-24）
    assert not _check(_proposal(providerName=None))["ok"]                   # 書面なのに原文の提供元の名前が無い
    assert not _check(_proposal(documentKind="Memo"))["ok"]
    assert not _check(_proposal(documentKind="OwnCaseRecord"))["ok"]        # 自分の記録に提供元を書かない
    assert not _check(_proposal(clientId="本人A"))["ok"]                    # 本人は ID で指す
    assert not _check(_proposal(), provider_org_id="CLI-01HZZZZZZZZZZZZZZZZZZZZZZZ")["ok"]


def test_facts_must_be_present():
    rep = _check(_proposal([]))
    assert not rep["ok"] and any("facts" in e for e in rep["errors"])


def test_document_hash_is_made_from_the_original():
    rep = _check(_proposal())
    assert rep["ok"], rep["errors"]
    (rec,) = _records(rep)
    assert rec["properties"]["documentHash"] == hashlib.sha256(ORIGINAL.encode("utf-8")).hexdigest()


def test_does_not_mutate_input():
    p = _proposal()
    before = copy.deepcopy(p)
    _check(p)
    assert p == before


# ---- 数字（N-13） ----

def test_paraphrase_is_allowed_only_without_new_numbers():
    ok = _check(_proposal([_fact(BRUISE, text="右上腕に指の形のあざが2か所")]))
    assert ok["ok"], ok["errors"]
    assert any("言い換え" in w for w in ok["warnings"])
    bad = _check(_proposal([_fact(BRUISE, text="右上腕に指の形のあざが3か所")]))
    assert not bad["ok"] and any("3" in e for e in bad["errors"])


def test_full_width_digits_count_as_the_same_number():
    ok = _check(_proposal([_fact(BRUISE, text="右上腕にあざが２か所")]))
    assert ok["ok"], ok["errors"]


# ---- 確度（N-14） ----

def test_good_provision_document_has_two_level_certainty():
    rep = _check(_proposal())
    assert rep["ok"], rep["errors"]
    (rec,) = _records(rep)
    p = rec["properties"]
    assert p["certainty"] == "Hearsay" and p["providerCertainty"] == "Confirmed"
    assert p["text"] == p["quote"] == BRUISE
    assert p["receivedOn"] == "2026-09-15"
    types = {(r["type"], r["to"]["id"] if isinstance(r["to"], dict) else r["to"]) for r in rep["request"]["relationships"]}
    assert ("ABOUT", CLIENT) in types and ("PROVIDED_BY", "provider") in types and ("AUTHORED_BY", ACTOR) in types


def test_weaker_provider_marks_carry_through():
    rep = _check(_proposal([
        _fact("7月に、誠がハナを大声で怒鳴っているのを送迎の運転手が玄関先で聞いた", "Hearsay", "Hearsay"),
        _fact("近所の人の話では、誠は日中パチンコ店にいることが多い", "Hearsay", "Hearsay"),
        _fact("保育所の送り迎えと夕食の用意も翔太がしている様子", "Inference", "Inference"),
        _fact("デイの利用は週2回の契約だが、8月以降は月2〜3回に減っている", "Unspecified", "Unspecified")]))
    assert rep["ok"], rep["errors"]


def test_own_case_record_uses_one_level():
    rep = _check({"documentKind": "OwnCaseRecord", "clientId": CLIENT,
                  "facts": [{"quote": "児童扶養手当の申請を、離婚後まだしていない", "recordKind": "Interview",
                             "certainty": "Confirmed", "informantKind": "Self"}]}, OWN)
    assert rep["ok"], rep["errors"]
    (rec,) = _records(rep)
    assert "providerCertainty" not in rec["properties"] and rec["properties"]["certainty"] == "Confirmed"
    assert not any(r["type"] == "PROVIDED_BY" for r in rep["request"]["relationships"])


def test_certainty_upgrade_and_downgrade_stop():
    up = _check(_proposal([_fact("近所の人の話では、誠は日中パチンコ店にいることが多い", "Hearsay", "Confirmed")]))
    assert not up["ok"] and any("原文の印" in e for e in up["errors"])
    down = _check(_proposal([_fact(BRUISE, "Hearsay", "Hearsay")]))
    assert not down["ok"]                                                  # 格下げも直さず止める
    unmarked = _check(_proposal([_fact("デイの利用は週2回の契約だが、8月以降は月2〜3回に減っている", "Hearsay", "Hearsay")]))
    assert not unmarked["ok"]                                              # 印が無ければ Unspecified


def test_provided_information_cannot_be_confirmed_by_the_receiver():
    rep = _check(_proposal([_fact(BRUISE, "Confirmed", "Confirmed")]))
    assert not rep["ok"] and any("他の機関からの情報" in e for e in rep["errors"])


def test_unknown_mark_stops():
    rep = _check(_proposal([_fact("ハナ", "Hearsay", "Confirmed")]), "- ハナ【たぶん】\n")
    assert not rep["ok"] and any("印を読めない" in e for e in rep["errors"])


# ---- 型に無い項目（N-15） ----

def test_unknown_keys_stop_without_fixing():
    bad = _proposal()
    bad["facts"][0]["confidence"] = "high"
    rep = _check(bad)
    assert not rep["ok"] and any("confidence" in e for e in rep["errors"])
    assert not _check(_proposal(score=3))["ok"]
    assert not _check(_proposal(documentHash="0" * 64))["ok"]             # 指紋は案に書かせない


def test_snake_case_key_stops():
    bad = _proposal()
    bad["facts"][0]["informant_kind"] = bad["facts"][0].pop("informantKind")
    rep = _check(bad)
    assert not rep["ok"] and any("informant_kind" in e for e in rep["errors"])


# ---- 未確定と人（N-16） ----

def test_records_are_pending_ai_extracted():
    rep = _check(_proposal())
    assert rep["ok"], rep["errors"]
    assert all(n["origin"] == "AiExtracted" for n in _records(rep))


def test_new_person_is_a_pending_candidate_not_matched_by_name():
    rep = _check(_proposal([_fact("ハナに尋ねると「転んだ」と言うが、転倒の具体的な状況は話せない", toldBy="p-hana")],
                           newPeople=[{"ref": "p-hana", "givenName": "ハナ"}]))
    assert rep["ok"], rep["errors"]
    (person,) = [n for n in rep["request"]["nodes"] if n["label"] == "Person"]
    assert person["origin"] == "AiExtracted" and person["properties"] == {"givenName": "ハナ"}
    assert any(r["type"] == "TOLD_BY" and r["to"] == "p-hana" for r in rep["request"]["relationships"])


# N-46 詰まり #10（2026-11-09 河原さん）：根拠の記録にも本人にも結ばれていない新しい人（Person）を、点検もゲートも
# 止めなかった。承認の画面では「本人 ―、根拠の引用 無い」になる。11-09 は注意だけにしたが、確認点 L-0 の決めごと 10
# （2026-11-10 河原さん）で入口で止める形に変えた。
def test_new_person_tied_to_nothing_is_stopped():
    rep = _check(_proposal([_fact(BRUISE)], newPeople=[{"ref": "p-lost", "givenName": "ハナ"}]))
    assert not rep["ok"] and rep["request"] is None
    (e,) = [e for e in rep["errors"] if "p-lost" in e]
    assert "toldBy" in e and "concerns" in e and "外す" in e


def test_new_person_used_as_told_by_or_concerns_gets_no_warning():
    quote = "ハナに尋ねると「転んだ」と言うが、転倒の具体的な状況は話せない"
    told = _check(_proposal([_fact(quote, toldBy="p-hana")], newPeople=[{"ref": "p-hana", "givenName": "ハナ"}]))
    assert told["ok"] and not [w for w in told["warnings"] if "p-hana" in w]
    inv = _check(_proposal([_fact(BRUISE)], newPeople=[{"ref": "p-hana", "givenName": "ハナ"}],
                           involvements=[{"quote": BRUISE, "kind": "Consultation", "concerns": "p-hana"}]))
    assert not [w for w in inv["warnings"] if "p-hana" in w], inv


def test_told_by_must_be_existing_id_or_new_person_ref():
    quote = "ハナに尋ねると「転んだ」と言うが、転倒の具体的な状況は話せない"
    assert not _check(_proposal([_fact(quote, toldBy="ハナ")]))["ok"]      # 名前で結び付けない
    assert not _check(_proposal([_fact(quote, toldBy="p-x")]))["ok"]       # 案に無い名札
    assert _check(_proposal([_fact(quote, toldBy=PER)]))["ok"]
    assert _check(_proposal([_fact(quote, toldBy="client")]))["ok"]        # 本人が話した


# ---- 句点を落とした引用（N-46 #7 の続き。2026-11-09 河原さん） ----
# 原文の印は文の直後（句点「。」の後）に置く。引用が句点を含まなくても、句点を一つ越えて印を読む

@pytest.mark.parametrize("quote", ["保育器に二週間いたと母は言います", "保育器に二週間いたと母は言います。"])
def test_mark_after_the_full_stop_is_read_with_or_without_it(quote):
    original = "はるとは春に生まれました。保育器に二週間いたと母は言います。【伝聞】言葉が遅い。【本人の話】\n"
    assert _intake().mark_of(quote, original) == "Hearsay"


def test_full_stop_is_skipped_only_once_and_only_a_full_stop():
    i = _intake()
    assert i.mark_of("言葉が遅い", "言葉が遅い。。【伝聞】\n") == "Unspecified"
    assert i.mark_of("言葉が遅", "言葉が遅い。【伝聞】\n") == "Unspecified"
    assert i.mark_of("はるとは春に生まれました", "はるとは春に生まれました。保育器にいた。【伝聞】\n") == "Unspecified"


# 段階 L の確かめ（2026-11-11 河原さん）の詰まり 3：名札 'supportWorker' が止まり、理由が何が悪いかを言い切っていなかった。
# 途中の大文字は許す（名札は依頼の中の目印で、照会の文には入らない）。点検が付ける名札（fact-1 など）とぶつかるものは止める。
HANA_QUOTE = "ハナに尋ねると「転んだ」と言うが、転倒の具体的な状況は話せない"


@pytest.mark.parametrize("ref", ["supportWorker", "mother", "sister-2", "p-hana"])
def test_new_person_ref_allows_camel_case(ref):
    rep = _check(_proposal([_fact(HANA_QUOTE, toldBy=ref)], newPeople=[{"ref": ref}]))
    assert rep["ok"], rep["errors"]


@pytest.mark.parametrize("ref", ["SupportWorker", "2nd", "support_worker", "母", ""])
def test_a_bad_ref_says_the_allowed_letters_and_an_example(ref):
    rep = _check(_proposal([_fact(HANA_QUOTE, toldBy=ref)], newPeople=[{"ref": ref}]))
    (e,) = [e for e in rep["errors"] if "newPeople の ref" in e]
    assert "英小文字で始め" in e and "英字・数字・ハイフン" in e and "supportWorker" in e


@pytest.mark.parametrize("ref", ["client", "provider", "support-log", "fact-1", "ngAction-2", "involvement-1",
                                 "carePreference-1", "estimated-org-1"])
def test_a_ref_the_check_uses_itself_is_stopped(ref):
    rep = _check(_proposal([_fact(HANA_QUOTE)], newPeople=[{"ref": ref}]))
    (e,) = [e for e in rep["errors"] if "newPeople の ref" in e]
    assert "点検が使う名札" in e


def test_a_duplicated_ref_says_so():
    rep = _check(_proposal([_fact(HANA_QUOTE, toldBy="mother")], newPeople=[{"ref": "mother"}, {"ref": "mother"}]))
    assert any("newPeople の ref" in e and "重複" in e for e in rep["errors"])
