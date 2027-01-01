"""L-エ：承認の窓に出す文（2027-01-01 河原さん。台帳 G-164。計画 `docs/proposals/2026-12-31-l-e-plan.md` の 4）。DB を使わない。本物の窓は出さない。

656fbee を河原さんが Mac で確かめた後の直し：
- 窓の文は、端末の show の写しにしない。計画の 4 の形で別に組み立てる（読む元は共通）。順は、本人の仮名 → 種類と危険度など →
  事実の文 → 引用 → 確度／情報源 → 出どころと提供元 → 日付 → 同じ記録を根拠にするほかの未確定の件数
- 英語の値（Pending・Record・Hearsay など）、「由来 AiExtracted」、「（reject）」、機関の番号（ORG-…）は出さない。対象の ID は一度だけ
- 人（Person）の窓には名前を出す（窓にだけ。返事・理由・注意・next・例外の文には入れない）。人の窓には続柄とその根拠の記録だけを出し、
  その人が話したほかの記録は件数だけ
- 資源の DB を読めない・機関を一つでも引けないときは、関わり・提供元の線がある記録・根拠の記録に提供元の線がある事実のどれも、窓を出さない
- 何枚かに分けたとき、どの枚にも本人の仮名と対象の ID を出す。最後の一枚には、事実の文も出す（繰り返しの行は「つなぐと一致」の外）
- 一枚の上限に、字数のほかに行数も入れる
- 確度と情報源の区切りは「／」（「伝聞／家族・親族」）
"""
import contextlib
import re
from pathlib import Path

import pytest

from nest import canon, semantics
from nest.gate import approve as ap
from nest.gate import review_window as rw
from tests.test_review_window import (APPROVE, CANCEL, CODE, NEXT, NGA, REC, call, no_secret, review, untouched,  # noqa: F401
                                      world)

REPO = Path(__file__).resolve().parents[1]
REC2 = "REC-01DDDDDDDDDDDDDDDDDDDDDDDD"
PER = "PER-01EEEEEEEEEEEEEEEEEEEEEEEE"
INV = "INV-01CCCCCCCCCCCCCCCCCCCCCCCC"
CPF = "CPF-01FFFFFFFFFFFFFFFFFFFFFFFF"
SLG = "SLG-01GGGGGGGGGGGGGGGGGGGGGGGG"
CER = "CER-01HHHHHHHHHHHHHHHHHHHHHHHH"
PAS = "PAS-01JJJJJJJJJJJJJJJJJJJJJJJJ"
ORG = "ORG-01HYYYYYYYYYYYYYYYYYYYYYYY"
ORG2 = "ORG-01HZZZZZZZZZZZZZZZZZZZZZZZ"
PLACES = {ORG: {"name": "架空市しらさぎ区役所 生活保護担当（架空）", "location": "架空市しらさぎ区", "detail": "種類 福祉事務所"},
          ORG2: {"name": "架空のつばさ作業所（架空）", "location": "架空市みなと区", "detail": "種類 事業所／サービス 生活介護"}}


def ev(record_id=REC, **over):
    """根拠の記録の一件（読む元の形）"""
    return dict({"recordId": record_id, "quote": "母によると、卵で息が苦しくなる。", "certainty": "Hearsay", "informantKind": "Family",
                 "status": "Active", "kind": "Interview", "provided": False, "told": True, "heardOn": "2026-12-15",
                 "aboutDate": None, "receivedOn": None, "providers": [], "nameInDocument": None, "searchedName": None}, **over)


def doc_ev(record_id=REC, **over):
    return ev(record_id, **dict({"quote": "2026 年 12 月 1 日から生活保護を開始する。", "certainty": "Hearsay", "informantKind": "DocumentOnly",
                                 "kind": "Document", "provided": True, "told": False, "heardOn": None, "receivedOn": "2026-12-03",
                                 "providers": [ORG], "nameInDocument": "しらさぎ区役所 保護課"}, **over))


def raw(label, target_id, node, **over):
    return dict({"code": CODE, "label": label, "id": target_id, "node": node, "evidence": [], "record": None, "relations": [],
                 "toldOther": 0, "orgs": [], "twins": [], "others": 0, "state": (None, [], None)}, **over)


RECORD = raw("Record", REC, {"kind": "Interview", "text": "母は、朝は機嫌がよいと話した。", "quote": "母は、朝は機嫌がよいと話した。",
                             "certainty": "Hearsay", "informantKind": "Family", "heardOn": "2026-12-15", "sourceHash": "a" * 64,
                             "status": "Pending", "origin": "AiExtracted"},
             record=ev(quote="母は、朝は機嫌がよいと話した。"), others=2)
RECORD_TEXT = """記録（聞き取り）
  引用：「母は、朝は機嫌がよいと話した。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2026-12-15
この記録を根拠にする未確定：2 件"""

DOCUMENT = raw("Record", REC, {"kind": "Document", "text": "生活保護を受けている。", "quote": "2026 年 12 月 1 日から生活保護を開始する。",
                               "certainty": "Hearsay", "informantKind": "DocumentOnly", "providerCertainty": "Confirmed",
                               "receivedOn": "2026-12-03", "aboutDate": "2026-12-01", "documentHash": "b" * 64, "status": "Pending",
                               "origin": "AiExtracted"},
               record=doc_ev(searchedName="生活保護担当"), others=1,
               twins=[{"id": REC2, "at": "2026-12-20", "reason": "機関の取り違え（架空）"}, {"id": REC2, "at": "2026-12-21", "reason": None}])
DOCUMENT_TEXT = """記録（文書の要旨）
  要約：生活保護を受けている。
  引用：「2026 年 12 月 1 日から生活保護を開始する。」
  確度／情報源：伝聞／記録を見ただけ
  出どころ：他の機関の書面
  提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）・所在地 架空市しらさぎ区／見分ける情報：種類 福祉事務所
  書面に書かれた名前：しらさぎ区役所 保護課
  職員が打った呼び名：生活保護担当
  提供元の確度：確認済み
  原文の提供元と、選んだ機関が違っていれば差し戻す
  出来事の日：2026-12-01
  書面を受けた日：2026-12-03
  前に差し戻した同じ内容の記録：%s（差し戻した日 2026-12-20）理由：機関の取り違え（架空）
  前に差し戻した同じ内容の記録：%s（差し戻した日 2026-12-21）理由：―（書いていない）
この記録を根拠にする未確定：1 件""" % (REC2, REC2)

NG = raw("NgAction", NGA, {"action": "卵を食べさせる", "riskLevel": "LifeThreatening", "reason": "息が苦しくなる", "validFrom": "2026-12-01",
                           "status": "Pending", "origin": "AiExtracted"},
         evidence=[ev(), doc_ev(REC2, status="Inactive", nameInDocument=None)], others=3)
NG_TEXT = """禁忌（生命に関わる）
  卵を食べさせる
  理由：息が苦しくなる
  有効の始まり：2026-12-01
根拠の記録 %s
  引用：「母によると、卵で息が苦しくなる。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2026-12-15
根拠の記録 %s（差し戻し済みか、取り消し済み）
  引用：「2026 年 12 月 1 日から生活保護を開始する。」
  確度／情報源：伝聞／記録を見ただけ
  出どころ：他の機関の書面
  提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）・所在地 架空市しらさぎ区／見分ける情報：種類 福祉事務所
  書面に書かれた名前：原文の名前の記録なし
  書面を受けた日：2026-12-03
同じ記録を根拠にする、ほかの未確定：3 件""" % (REC, REC2)

CARE = raw("CarePreference", CPF, {"category": "食事", "instruction": "小さく切って出す", "priority": "High", "status": "Pending",
                                   "origin": "AiExtracted"},
           evidence=[ev(quote="職員が昼食で見た。", certainty="Confirmed", informantKind="Agency", kind="Observation", told=False)])
CARE_TEXT = """推奨ケア（食事）
  小さく切って出す
  優先度：高
根拠の記録 %s
  引用：「職員が昼食で見た。」
  確度／情報源：確認済み／機関
  出どころ：記録者の観察
  聞いた日：2026-12-15
同じ記録を根拠にする、ほかの未確定：0 件""" % REC

PERSON = raw("Person", PER, {"familyName": "架空", "givenName": "花子", "familyNameKana": "かくう", "givenNameKana": "はなこ",
                             "phone": "090-0000-0000", "note": "週末に来る", "status": "Pending", "origin": "AiExtracted"},
             relations=[{"kind": "Parent", "status": "Pending", "certainty": "Hearsay", "code": CODE,
                         "evidence": [ev(quote="母が電話で話した。")]}], toldOther=3)
PERSON_TEXT = """人
  名前：架空 花子（かくう はなこ）
  注記：週末に来る
続柄：本人 %s の親（確度 伝聞）
続柄の根拠の記録 %s
  引用：「母が電話で話した。」
  確度／情報源：伝聞／家族・親族
  聞いた日：2026-12-15
この人が話した、ほかの記録：3 件（ここには出さない。それぞれ別に確かめる）""" % (CODE, REC)

INVOLVEMENT = raw("Involvement", INV, {"kind": "ServiceProvision", "howEnded": "Ongoing", "certainty": "Hearsay",
                                       "serviceTypeName": "生活介護", "inferenceBasis": "CurrentResidenceArea", "status": "Pending",
                                       "origin": "AiExtracted"},
                  orgs=[ORG2], evidence=[ev(quote="週一回、つばさ作業所に通っている。", told=False, informantKind="Agency")])
INVOLVEMENT_TEXT = """関わり（サービスの提供）
  終わり方：続いている
  確度：伝聞
  サービスの種類：生活介護
  推定の根拠：今の住所の区から推定
  機関：架空のつばさ作業所（架空）・所在地 架空市みなと区／見分ける情報：種類 事業所／サービス 生活介護
根拠の記録 %s
  引用：「週一回、つばさ作業所に通っている。」
  確度／情報源：伝聞／機関
  出どころ：機関の情報（出どころの記録なし）
  聞いた日：2026-12-15
同じ記録を根拠にする、ほかの未確定：0 件""" % REC

SUPPORT = raw("SupportLog", SLG, {"date": "2026-11-01", "situation": "自宅。母と本人", "action": "母と本人に会い、話を聞いた",
                                  "effectiveness": "Neutral", "contactKind": "Visit", "status": "Pending", "origin": "AiExtracted"},
              evidence=[ev(quote="自宅を訪問。母と本人に会う。", certainty="Unspecified", informantKind="Agency", kind="Observation",
                           told=False, heardOn=None, aboutDate="2026-11-01")])
SUPPORT_TEXT = """支援の記録（訪問）
  面接・支援の日：2026-11-01
  状況：自宅。母と本人
  対応：母と本人に会い、話を聞いた
  効果：どちらとも言えない
根拠の記録 %s
  引用：「自宅を訪問。母と本人に会う。」
  確度／情報源：確度の記載なし／機関
  出どころ：記録者の観察
  出来事の日：2026-11-01
同じ記録を根拠にする、ほかの未確定：0 件""" % REC

CERTIFICATE = raw("Certificate", CER, {"type": "IntellectualDisabilityHandbook", "grade": "B1", "nextRenewalDate": "2027-03-31",
                                       "status": "Pending", "origin": "AiExtracted"}, evidence=[ev(certainty="Confirmed")])
CERTIFICATE_TEXT = """手帳・受給者証（療育手帳）
  等級：B1
  次の更新の日：2027-03-31
根拠の記録 %s
  引用：「母によると、卵で息が苦しくなる。」
  確度／情報源：確認済み／家族・親族
  聞いた日：2026-12-15
同じ記録を根拠にする、ほかの未確定：0 件""" % REC

ASSISTANCE = raw("PublicAssistance", PAS, {"type": "PublicAssistance", "startDate": "2026-12-01", "status": "Pending",
                                           "origin": "AiExtracted"}, evidence=[doc_ev()], others=1)
ASSISTANCE_TEXT = """年金・手当・生活保護（生活保護）
  始まり：2026-12-01
根拠の記録 %s
  引用：「2026 年 12 月 1 日から生活保護を開始する。」
  確度／情報源：伝聞／記録を見ただけ
  出どころ：他の機関の書面
  提供元（職員が選んだ機関）：架空市しらさぎ区役所 生活保護担当（架空）・所在地 架空市しらさぎ区／見分ける情報：種類 福祉事務所
  書面に書かれた名前：しらさぎ区役所 保護課
  書面を受けた日：2026-12-03
同じ記録を根拠にする、ほかの未確定：1 件""" % REC

KINDS = [("記録", RECORD, RECORD_TEXT), ("書面の記録", DOCUMENT, DOCUMENT_TEXT), ("禁忌", NG, NG_TEXT), ("推奨ケア", CARE, CARE_TEXT),
         ("人", PERSON, PERSON_TEXT), ("関わり", INVOLVEMENT, INVOLVEMENT_TEXT), ("支援の記録", SUPPORT, SUPPORT_TEXT),
         ("手帳", CERTIFICATE, CERTIFICATE_TEXT), ("生活保護", ASSISTANCE, ASSISTANCE_TEXT)]


# ---- 文の形：種類ごとに、手本の文と丸ごと比べる ----

@pytest.mark.parametrize("name, data, model", KINDS, ids=[k[0] for k in KINDS])
def test_the_words_of_the_window_are_the_model_to_the_letter(name, data, model):
    assert rw.compose(data, PLACES) == model


def test_the_head_and_the_foot_carry_the_code_and_the_id_once():
    found = rw._found(NG, rw.compose(NG, PLACES))
    assert found["head"] == "%s の未確定を確かめる（1 件）" % CODE and found["foot"] == "（対象の ID：%s）" % NGA
    (page,) = rw.sheets(found)
    assert page == "%s\n\n%s\n\n%s" % (found["head"], NG_TEXT, found["foot"])
    assert page.count(NGA) == 1 and page.count(CODE) == 1, "対象の ID は一度だけ"


def test_a_fact_without_evidence_and_an_involvement_without_an_organization_say_so():
    assert "根拠の記録：無い" in rw.compose(dict(NG, evidence=[]), PLACES)
    assert "  機関：機関未確定\n" in rw.compose(dict(INVOLVEMENT, orgs=[]), PLACES)
    none = rw.compose(dict(PERSON, node={"status": "Pending"}, relations=[], toldOther=0), PLACES)
    assert none == "人\n  名前：登録なし\n続柄：無い\nこの人が話した、ほかの記録：0 件（ここには出さない。それぞれ別に確かめる）"


def test_evidence_that_was_all_rejected_is_told_at_the_end_of_the_words():
    data = dict(NG, evidence=[ev(status="Inactive")], state=("rejected", [REC], None))
    found = rw._found(data, rw.compose(data, PLACES))
    assert found["text"].endswith("根拠の記録がすべて差し戻し済みか、取り消し済み（%s）。この対象は承認できない。差し戻すか、やめる" % REC)  # 2027-01-01（台帳 G-174）：どう終わったか分からない記録の呼び名
    assert found["evidence"] == ("rejected", [REC], None)  # 返り値は、いつも三つ（台帳 G-176）


# ---- 英語の値・ラベル・機関の番号を出さない ----

C = canon.load(REPO / "docs" / "SCHEMA.md")
ENGLISH = sorted({v for values in semantics.enum_names().values() for v in values} | set(C["personal"]["nodes"])
                 | {"reject", "approve", "show", "由来", "sourceHash", "documentHash", "ORG-"})


@pytest.mark.parametrize("name, data, model", KINDS, ids=[k[0] for k in KINDS])
def test_no_english_value_and_no_label_and_no_organization_number_is_in_the_window(name, data, model):
    found = rw._found(data, rw.compose(data, PLACES))
    for page in rw.sheets(found):
        for word in ENGLISH:
            assert not re.search(r"(?<![A-Za-z])%s(?![a-z])" % re.escape(word), page), "窓の文に %s がある" % word
        assert "090-0000-0000" not in page and "a" * 64 not in page and "b" * 64 not in page


def test_every_enum_value_is_shown_by_its_name_in_the_window():
    names = semantics.enum_names()
    for binding, enum in C["enumBindings"].items():
        label, _, key = binding.partition(".")
        if label not in ap.DECIDABLE or key in ("status", "origin"):
            continue
        for value, shown in names[enum].items():
            data = raw(label, "XXX-01", {key: value, "status": "Pending", "origin": "AiExtracted"})
            if label == "Record":
                data["record"] = ev(**{key: value} if key in ("certainty", "informantKind", "kind") else {})
            text = rw.compose(data, PLACES)
            assert shown in text, (binding, value)
            assert not re.search(r"(?<![A-Za-z])%s(?![a-z])" % re.escape(value), text), (binding, value)


def test_certainty_and_informant_are_not_shown_twice_in_the_window_of_a_record():
    for data in (RECORD, DOCUMENT):
        text = rw.compose(data, PLACES)
        assert text.count("確度／情報源") == 1 and text.count("情報源：") == 1 and "\n  確度：" not in text
        assert "記録の種類" not in text, "種類は頭の行に一度だけ"


# ---- 確度と情報源の区切りは「／」（SEMANTICS・スキル・端末・窓でそろえる） ----

def test_the_separator_of_certainty_and_informant_is_a_slash_everywhere():
    assert semantics.marks("Hearsay", "Family") == "伝聞／家族・親族"
    assert semantics.marks("Confirmed", "DocumentOnly") == "確認済み／記録を見ただけ"
    term = rw._terminal()
    assert term._marks({"label": "NgAction", "node": {}, "evidenceMarks": [["Hearsay", "Family"]]}) == "確度／情報源 伝聞／家族・親族"
    texts = [REPO / "docs" / "SEMANTICS.md"] + [REPO / "claude-skills" / s / "SKILL.md"
                                                for s in ("neo4j-support-db", "visit-prep", "emergency-protocol")]
    for path in texts:
        text = path.read_text(encoding="utf-8")
        assert "伝聞／家族・親族" in text, path
        assert "伝聞・家族・親族" not in text, path
    script = (REPO / "scripts" / "review_proposals.py").read_text(encoding="utf-8")
    assert "確度・情報源" not in script and "確度／情報源" in script


# ---- 何枚かに分けたとき ----

def _long(data, lines=80):
    more = [ev("REC-01%s" % ("%026d" % n)[-24:], quote="母はこう話した（架空の長い聞き取り %03d）。" % n) for n in range(lines)]
    return dict(data, evidence=more)


def test_a_page_has_at_most_twenty_lines_and_six_hundred_letters():
    assert (rw.PAGE_CHARS, rw.PAGE_LINES) == (600, 20)
    text = "\n".join("短い行 %02d" % n for n in range(45))
    pages = rw.split(text)
    assert "".join(pages) == text and [p.count("\n") + (0 if p.endswith("\n") else 1) for p in pages] == [20, 20, 5]
    assert len(rw.split("\n".join("行" for _ in range(20)))) == 1, "ちょうど 20 行は一枚"
    assert len(rw.split("\n".join("行" for _ in range(21)))) == 2
    wide = "\n".join("あ" * 100 for _ in range(12))
    assert all(len(p) <= 600 for p in rw.split(wide)) and "".join(rw.split(wide)) == wide, "字数の上限も効く"


@pytest.mark.parametrize("data", [_long(NG), dict(RECORD, node=dict(RECORD["node"], quote="あ。" * 900), record=ev(quote="あ。" * 900)),
                                  dict(PERSON, relations=[dict(PERSON["relations"][0], evidence=_long(NG)["evidence"])])],
                         ids=["禁忌", "記録", "人"])
def test_every_page_carries_the_code_and_the_id_and_the_last_page_tells_what_is_decided(data):
    body = rw.compose(data, PLACES)
    found = rw._found(data, body)
    pieces = rw.split(body)
    pages = rw.sheets(found)
    assert len(pages) == len(pieces) >= 2 and "".join(pieces) == body, "繰り返しの行を除いてつなぐと、元の文と一字も違わない"
    for n, (page, piece) in enumerate(zip(pages, pieces)):
        assert page.startswith(found["head"] + "\n\n") and page.endswith("\n\n" + found["foot"])
        assert CODE in found["head"] and data["id"] in found["foot"], "どの枚にも本人の仮名と対象の ID"
        inner = page[len(found["head"]) + 2:len(page) - len(found["foot"]) - 2]
        if n < len(pages) - 1:
            assert inner == piece, "途中の枚には、繰り返しの行を足さない"
        else:
            assert inner == found["recap"] + "\n\n" + piece, "最後の一枚（承認のボタンがある枚）には、事実の文も出す"
    assert found["recap"].startswith("確かめているもの：")


def test_the_last_page_repeats_the_fact_or_the_name_and_relation_or_the_start_of_the_quote():
    assert rw.recap(NG) == "確かめているもの：禁忌（生命に関わる）　卵を食べさせる"
    assert rw.recap(PERSON) == "確かめているもの：人　架空 花子（かくう はなこ）／本人 %s の親" % CODE
    assert rw.recap(RECORD) == "確かめているもの：記録（聞き取り）　「母は、朝は機嫌がよいと話した。」"
    long_quote = dict(RECORD, node=dict(RECORD["node"], quote="あ" * 300))
    assert rw.recap(long_quote) == "確かめているもの：記録（聞き取り）　「%s…」" % ("あ" * rw.RECAP_CHARS)
    assert rw.recap(CERTIFICATE) == "確かめているもの：手帳・受給者証（療育手帳）"
    assert rw.recap(dict(NG, node=dict(NG["node"], action="い" * 300))).endswith("い" * rw.RECAP_CHARS + "…")


def test_one_page_does_not_repeat_the_fact():
    found = rw._found(NG, rw.compose(NG, PLACES))
    assert found["recap"] not in rw.sheets(found)[0]


# ---- 道具を MCPServer を通して：人の名前、資源の側、枚ごとの行 ----

REAL_LOAD = rw.load
NAMES = ("架空 花子", "花子", "かくう", "はなこ", "週末に来る", "母が電話で話した", "しらさぎ", "卵", "保護課")


@pytest.fixture
def real(world, monkeypatch):  # noqa: F811
    """中身を読む所（rw._read）と資源の側だけを偽物にし、窓の文の組み立て（load・compose・sheets）は本物を通す"""
    from nest import resource_target
    state = {"raw": NG, "places": dict(PLACES), "resource": "ok", "opened": 0}

    @contextlib.contextmanager
    def fake_resource(*a, **k):
        state["opened"] += 1
        if state["resource"] == "down":
            raise resource_target.Unreachable(resource_target.DOWN % "試験", None)
        if state["resource"] == "broken":
            raise OSError("つながりが切れた " + NAMES[0])
        yield object()

    def fake_places(resource_driver, org_ids):
        if state["resource"] == "query":
            raise RuntimeError("照会が誤りで終わった " + NAMES[0])
        return {o: state["places"][o] for o in org_ids if o in state["places"]}
    monkeypatch.setattr(rw, "load", REAL_LOAD)
    monkeypatch.setattr(rw, "_read", lambda driver, code, label, target_id: (
        state["raw"] if state["raw"].get("errors") or (state["raw"]["code"], state["raw"]["id"]) == (code, target_id)
        else {"errors": ["%s %s は、本人 %s の未確定に無い。何も書いていない" % (label, target_id, code)]}))
    monkeypatch.setattr(resource_target, "driver", fake_resource)
    monkeypatch.setattr(ap, "_org_places", fake_places)
    state["world"] = world
    return state


def clean(text):
    for word in NAMES:
        assert word not in text, "窓に出す中身が返事にある：%s" % word


def test_the_name_of_a_person_is_in_the_window_and_nowhere_in_the_reply(real):
    real["raw"] = PERSON
    screen = real["world"]["set_screen"](APPROVE)
    is_error, text, out = review(PER)
    assert not is_error and out["ok"] and out["decision"] == "approved", out
    (argv,) = screen.calls
    assert "名前：架空 花子（かくう はなこ）" in argv[4] and "続柄：本人 %s の親" % CODE in argv[4]
    assert "ここでは出さない。ほかに出す項目は無い" not in argv[4] and "090-0000-0000" not in argv[4], "電話は出さない"
    clean(text)
    assert real["world"]["approved"] == [(real["world"]["approved"][0][0], {"label": "Person", "id": PER})]


@pytest.mark.parametrize("reply, kind", [(CANCEL, "declined"), ((0, "REJECT\n", ""), None)])
def test_the_name_is_not_in_the_reply_when_stopping_or_rejecting(real, reply, kind):
    real["raw"] = PERSON
    real["world"]["set_screen"](reply)
    is_error, text, out = review(PER)
    assert out.get("window") == kind
    clean(text)
    if out.get("rejectToken"):
        real["world"]["set_screen"]((0, "TEXT:名前の字が違う（架空 花子）\n", ""))
        is_error, text, done = call("reject_reason", {"code": CODE, "reject_token": out["rejectToken"]})
        assert done["ok"]
        clean(text)


def test_the_name_is_not_in_the_error_when_the_reading_breaks(real, monkeypatch):
    monkeypatch.setattr(rw, "_read", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("壊れた 架空 花子 かくう")))
    is_error, text, out = review(PER)
    assert is_error
    clean(text)


def test_a_person_window_never_shows_the_records_the_person_told_outside_the_relation(real):
    real["raw"] = dict(PERSON, toldOther=12)
    screen = real["world"]["set_screen"](APPROVE)
    review(PER)
    (argv,) = screen.calls
    assert argv[4].count("引用：") == 1 and "この人が話した、ほかの記録：12 件" in argv[4], "続柄の根拠の記録だけを出す。ほかは件数だけ"


class _Tx:
    """rw._read が流す照会を控える偽物。人の窓のために、その人が話した記録の引用を読みに行かないことを見る"""

    def __init__(self, seen, rows):
        self.seen, self.rows = seen, rows

    def run(self, query, **params):
        self.seen.append(query)
        for marker, rows in self.rows:
            if marker in query:
                return [_Row(r) for r in rows]
        return []


class _Row(dict):
    def data(self):
        return dict(self)


class _Db:
    def __init__(self, rows):
        self.seen, self.rows = [], rows

    def session(self, **kw):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute_read(self, fn, *args):
        return fn(_Tx(self.seen, self.rows), *args)


def test_reading_a_person_does_not_fetch_the_quotes_of_the_records_the_person_told():
    term = rw._terminal()
    told_quote = "この人が話した、続柄の根拠でない記録の引用（架空）"
    db = _Db([(term.PENDING[:40], [{"label": "Person", "node": {"personId": PER, "familyName": "架空", "status": "Pending"},
                                    "codes": [CODE]}]),
              ("RELATED_TO]->(c:Client)", [{"kind": "Parent", "status": "Pending", "certainty": "Hearsay", "code": CODE,
                                            "evidence": [ev(quote="母が電話で話した。")]}]),
              ("TOLD_BY]->(n)", [{"recordId": REC2, "quote": told_quote, "certainty": "Hearsay", "informantKind": "Family",
                                  "status": "Pending", "kind": "Interview", "provided": False, "told": True}]),
              (rw.TOLD_OTHER[:40], [{"n": 4}])])
    found = rw._read(db, CODE, "Person", PER)
    assert found.get("errors") is None and found["toldOther"] == 4 and found["node"]["familyName"] == "架空"
    assert not [q for q in db.seen if "TOLD_BY]->(n)" in q], "人が話した記録の引用は読まない"
    text = rw.compose(found, PLACES)
    assert told_quote not in text and "母が電話で話した。" in text and "ほかの記録：4 件" in text


def test_reading_a_record_brings_its_provider_the_rejected_twins_and_the_count_of_what_rests_on_it():
    """読む所（個人の側）を、照会の答えの形から組み立てる所まで通す（DB なし。DB を使う試験と同じ期待値）"""
    import datetime
    term = rw._terminal()
    node = {"recordId": REC, "kind": "Document", "text": "生活保護を受けている。", "quote": "2026 年 12 月 1 日から生活保護を開始する。",
            "certainty": "Hearsay", "informantKind": "DocumentOnly", "status": "Pending", "origin": "AiExtracted",
            "receivedOn": datetime.date(2026, 12, 3), "providerCertainty": "Confirmed", "sourceHash": "a" * 64}
    db = _Db([(term.PENDING[:40], [{"label": "Record", "node": node, "codes": [CODE]}]),
              ("sourceHash: n.sourceHash", [{"id": REC2, "at": datetime.datetime(2026, 12, 20, 3, 0, tzinfo=datetime.timezone.utc),
                                             "reason": "機関の取り違え（架空）"}]),
              ("PROVIDED_BY]->(o:Organization)", [{"orgId": ORG, "nameInDocument": "しらさぎ区役所 保護課", "searchedName": None}]),
              ("WHERE t.status = 'Pending'\nRETURN labels(t)", [{"label": "PublicAssistance", "id": PAS}, {"label": "NgAction", "id": NGA}]),
              ("TOLD_BY]->(n)", [{"recordId": REC, "quote": node["quote"], "certainty": "Hearsay", "informantKind": "DocumentOnly",
                                  "status": "Pending", "kind": "Document", "provided": True, "told": False}])])
    found = rw._read(db, CODE, "Record", REC)
    assert found.get("errors") is None and found["others"] == 2 and found["record"]["providers"] == [ORG]
    assert [(x["id"], x["reason"]) for x in found["twins"]] == [(REC2, "機関の取り違え（架空）")] and found["twins"][0]["at"].startswith("2026-12-2")
    text = rw.compose(found, PLACES)
    assert "書面を受けた日：2026-12-03" in text and "書面に書かれた名前：しらさぎ区役所 保護課" in text and "出どころ：他の機関の書面" in text
    assert "前に差し戻した同じ内容の記録：%s（差し戻した日 2026-12-2" % REC2 in text and "この記録を根拠にする未確定：2 件" in text
    assert ORG not in text and "a" * 64 not in text and "Pending" not in text and "AiExtracted" not in text


def test_reading_a_fact_counts_the_other_pending_items_on_the_same_record():
    term = rw._terminal()
    db = _Db([(term.PENDING[:40], [{"label": "NgAction", "node": {"ngActionId": NGA, "action": "卵を食べさせる", "riskLevel": "Panic",
                                                                   "status": "Pending"}, "codes": [CODE]}]),
              ("<-[:EVIDENCED_BY]-(t)", [{"n": 3}]),
              ("TOLD_BY]->(n)", [{"recordId": REC, "quote": "母によると、卵で息が苦しくなる。", "certainty": "Hearsay",
                                  "informantKind": "Family", "status": "Active", "kind": "Interview", "provided": False, "told": False,
                                  "heardOn": "2026-12-15"}])])
    found = rw._read(db, CODE, "NgAction", NGA)
    assert found.get("errors") is None and found["others"] == 3 and found["orgs"] == []
    text = rw.compose(found, PLACES)
    assert text.startswith("禁忌（パニックを招く）\n  卵を食べさせる\n根拠の記録 %s\n" % REC) and text.endswith("同じ記録を根拠にする、ほかの未確定：3 件")


# ---- 資源の側を読めない・一部の機関だけ引けないとき、窓を出さない ----

STOPPED_KINDS = [("関わり", INVOLVEMENT, INV), ("書面の記録", DOCUMENT, REC), ("書面を根拠にする事実", ASSISTANCE, PAS),
                 ("書面が根拠の一つの禁忌", NG, NGA),
                 ("書面が続柄の根拠の人", dict(PERSON, relations=[dict(PERSON["relations"][0], evidence=[doc_ev()])]), PER)]


@pytest.mark.parametrize("how, word", [("down", "資源の DB が起きていない"), ("broken", "資源の DB を読めなかった"),
                                      ("query", "資源の DB を読めなかった"), ("missing", "機関の名前を引けない")])
@pytest.mark.parametrize("name, data, target", STOPPED_KINDS, ids=[k[0] for k in STOPPED_KINDS])
def test_no_window_opens_when_an_organization_cannot_be_read(real, name, data, target, how, word):
    real["raw"] = data
    real["resource"] = how
    if how == "missing":
        real["places"] = {}
    screen = real["world"]["set_screen"](APPROVE)
    is_error, text, out = review(target)
    assert not is_error and not out["ok"] and screen.calls == [], "窓を出さない"
    assert word in "".join(out["errors"]) and "窓は出していない" in "".join(out["errors"]) and "何も書いていない" in "".join(out["errors"])
    assert "名前を引けない（" not in text
    clean(text)
    untouched(real["world"])


def test_one_organization_of_two_that_cannot_be_read_stops_the_window(real):
    real["raw"] = dict(ASSISTANCE, evidence=[doc_ev(), doc_ev(REC2, providers=[ORG2])])
    real["places"] = {ORG: PLACES[ORG]}
    screen = real["world"]["set_screen"](APPROVE)
    is_error, text, out = review(PAS)
    assert not out["ok"] and screen.calls == [] and "機関の名前を引けない" in "".join(out["errors"])
    untouched(real["world"])


def test_an_item_without_any_organization_does_not_open_the_resource_side(real):
    real["raw"] = dict(NG, evidence=[ev()])
    real["resource"] = "down"
    screen = real["world"]["set_screen"](APPROVE)
    is_error, text, out = review(NGA)
    assert out["ok"] and len(screen.calls) == 1 and real["opened"] == 0, "機関の出ない中身は、資源の DB が起きていなくても確かめられる"


def test_the_pages_through_the_tool_carry_the_code_and_the_id_and_the_last_the_fact(real):
    real["raw"] = _long(NG)
    body = rw.compose(real["raw"], PLACES)
    total = len(rw.split(body))
    screen = real["world"]["set_screen"](*([NEXT] * (total - 1) + [APPROVE]))
    is_error, text, out = review(NGA)
    assert out["ok"] and out["pages"] == total >= 2
    shown = [argv[4] for argv in screen.calls]
    assert shown == rw.sheets(rw._found(real["raw"], body))
    for page in shown:
        assert page.startswith("%s の未確定を確かめる（1 件）" % CODE) and page.endswith("（対象の ID：%s）" % NGA)
    assert "確かめているもの：禁忌（生命に関わる）　卵を食べさせる" in shown[-1]
    assert not [p for p in shown[:-1] if "確かめているもの：" in p]
    clean(text)
