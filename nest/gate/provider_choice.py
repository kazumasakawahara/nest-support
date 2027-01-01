"""他の機関の書面（ProvisionDocument）の提供元を、候補から職員が選ぶ（計画 L-ウ。2026-12-30 河原さん。台帳 G-132）。ゲートの一部。

二段で受ける。選ぶまでは何も書かない。
- 一段目 offer：案を入口の点検に通し、原文の提供元の名前から資源の側の候補を引き（読むだけ）、候補の数と「候補の印」を返す。
  候補が無ければ止まる。候補が上限を超えて全部を示せないときも止まる。おすすめ・一致の強さは返さない
- 二段目 confirm：窓で職員が選んだ機関を、入口の点検とゲート（write.submit）に通す。通った案は未確定（Pending）で入る
- 候補の印：その書面（原文と案）と候補の一覧に結び付けた、推測できない文字列。一度だけ、短い時間（VALID_SECONDS）だけ有効。
  使えば、通っても止まっても捨てる。書面と候補の控えは、このプロセスのメモリにだけ置く（DB にもファイルにも置かない）。
  受付を起動し直すと消える（一段目からやり直す）
- 所在地は住所（資源の側の Organization.address）。無ければ拠点の住所（Service.siteAddress）、それも無ければ区域の名前と
  「住所の登録なし」（作るのは org_candidates.location の一か所。台帳 G-135）。名前も所在地も同じ候補は、
  見分けられないことを示し、選べない（org_candidates.shown。2026-12-30 河原さん。台帳 G-133）
- 見分ける情報（種類・サービスの種類・事業所番号。org_candidates.detail）を、名前・所在地と並べて出す。見分けられないのは
  三つが全部同じときだけ（台帳 G-134）
- 選ぶのは、受付が Mac に出す窓で、職員が行う（案 B。2026-12-31 河原さん。台帳 G-142・G-148）。一段目は候補の数と印だけを返し、
  候補の中身は Claude に返さない。二段目は印だけを受け、窓（一覧の窓と確かめの窓）を出す。選んだ機関 ID は Claude を通らない
- 窓は、二つを合わせて window.WINDOW_SECONDS で閉じる。「選ばない」「やめる」・時間切れ・窓を出せないときは、何も書かない。
  書く直前にも、始めからの時間を見る。過ぎていれば、選んでいても書かない。書き込みは window.WRITE_SECONDS まで。
  その間に終わらず、書かれたかどうかが分からなければ、「分からない。未確定の一覧で確かめる」と返す
- 前の形（案 A：Claude が候補を見せ、選んだ機関を渡す。Claude Desktop の可否の画面で確かめる）は、右下が「自動」だと可否の画面が
  出ないと分かったので、やめた（台帳 G-142・G-147）
- 別の呼び名で引き直す（E-2 の案 2。2026-12-31 河原さん。台帳 G-154）：原文の名前で候補が無いとき・多すぎて全部を示せないときは、
  一段目が「引き直しの印」（providerAlias の aliasToken）も返す。alias が、文字を打つ窓を出し、職員が打った呼び名で候補を引き直して、
  候補の数と候補の印だけを返す。呼び名は Claude を通らない（道具の引数に無く、返事・理由・注意のどこにも入れない）。
  呼び名は、候補の印の控え（このプロセスのメモリ）に置き、職員が機関を選んで書き込むときに、提供元の線（PROVIDED_BY）の
  searchedName に入れる（正典 v0.15。SEM-REC-07。台帳 G-155・G-156）。原文の名前は nameInDocument に入る。承認する人が、
  どの名前で探して選んだかを確かめるため。照会口では返さない。二段目の窓には、原文の名前と呼び名の両方を出す。
  呼び名が空・短すぎる・長すぎる・見えない文字がある・原文の名前と同じ（空白と全角半角をそろえて比べる）ときは、引かずに止まり、
  どれで止まったかだけを返す
"""
import time
import unicodedata
import uuid
from collections import Counter

from nest import ids, org_candidates
from nest.gate import choice, intake, window
from nest.gate import write as gw
from nest.gate.choice import VALID_SECONDS, Store
from nest.gate.proposal import CLIENT_OF, held_quotes

CHOICE_ERROR = "提供元の機関が未確定"  # 入口の点検が、選ぶ前に必ず出す理由の頭
STORE = Store()
ALIAS_STORE = Store("引き直しの印")  # 引き直しの印 → 控え。候補の印（STORE）とは別に置く（互いの代わりに使えない）


def _stop(stage, errors, warnings=()):
    return {"ok": False, "stage": stage, "errors": list(errors), "warnings": list(warnings)}


STATUS_NAMES = {"Pending": "未確定", "Active": "承認済み"}
REJECT_FIRST = "未確定の記録は、職員が差し戻してから出し直すか、新しい引用だけで案を作り直す"
CANNOT_REJECT = "承認済みの記録は差し戻せない。新しい引用だけで案を作り直す"


def same_document(driver, client_id, original, proposal):
    """同じ書面の二度目を見る（2026-12-31 河原さん。台帳 G-143・G-144）。返り値：(止める理由の一覧, 注意の一覧)。
    止めるのは、同じ書面（原本の指紋が同じ）で、同じ引用の記録が未確定か有効で入っているときだけ。引用がすべて新しければ通し、注意を出す。"""
    quotes = [f.get("quote") for f in proposal.get("facts") or [] if isinstance(f, dict)]
    found = held_quotes(driver, client_id, original, quotes)
    warnings = ["別の書面（原文が少し違う）から、同じ引用「%s」の記録がすでに入っている。空白や改行だけが違う同じ書面でないかを、職員が確かめる" % q
                for q in found["elsewhere"]]
    if not found["taken"]:
        if found["held"]:
            warnings.append("同じ書面から、すでに %d 件の記録が入っている（未確定・有効）。今回の引用はどれも新しいので通す。"
                            "同じ事実を二度入れていないかを、職員が一覧で確かめる" % found["held"])
        return [], warnings
    errors = ["同じ書面の、同じ引用の記録がすでに入っている。何も書いていない"]
    errors += ["すでに入っている引用（%s）：「%s」" % ("・".join(STATUS_NAMES[s] for s in statuses), quote)
               for quote, statuses in found["taken"]]
    statuses = {s for _, each in found["taken"] for s in each}
    errors += [text for status, text in (("Active", CANNOT_REJECT), ("Pending", REJECT_FIRST)) if status in statuses]
    return errors, warnings


def offer(driver, resource_driver, staff_id, code, original, proposal, now=time.time, store=STORE, alias_store=ALIAS_STORE):
    """一段目。返り値はいつも ok が偽（何も書いていない）。候補があれば stage は choice で、providerChoice
    （providerName・candidateCount・choiceToken・validSeconds）が付く。候補が無いか多すぎるときは、providerChoice は付かず、
    providerAlias（providerName・aliasToken・validSeconds）が付く。"""
    if not isinstance(proposal, dict) or proposal.get("documentKind") != "ProvisionDocument":
        return _stop("input", ["提供元を選ぶ手順は、他の機関の書面（ProvisionDocument）だけ"])
    records, _, _ = driver.execute_query(CLIENT_OF, {"code": code}, database_="neo4j")
    if not records:
        return _stop("input", ["仮名 %s の本人がいない" % code])
    client_id = records[0]["id"]
    written = proposal.get("clientId")
    if ids.is_valid_id(written, "CLI") and written != client_id:
        return _stop("input", ["案の clientId が仮名 %s の本人と違う" % code])
    proposal = dict(proposal, clientId=client_id)
    checked = intake.check(proposal, original, staff_id, "req-provider-offer-" + uuid.uuid4().hex)
    errors = [e for e in checked["errors"] if not e.startswith(CHOICE_ERROR)]
    if errors:  # 選ぶ前に、ほかの理由で止まる案は候補を引かない
        return _stop("intake", errors, checked["warnings"])
    twice, more = same_document(driver, client_id, original, proposal)
    checked["warnings"] = list(checked["warnings"]) + more
    if twice:  # 候補を引く前に止まる（2026-12-31 河原さん。台帳 G-143・G-144）
        return _stop("duplicate", twice, checked["warnings"])
    name = proposal["providerName"]
    try:
        found = org_candidates.for_involvement(resource_driver, name)
    except ValueError as e:  # 名前が短すぎるなど、候補を引けない名前（2026-12-30 河原さん）
        return _stop("intake", ["提供元の名前「%s」では候補を引けない：%s。原文に書かれた名前をそのまま書く" % (name, e)], checked["warnings"])
    current = now()
    if not found["candidates"] or found["truncated"]:
        # 窓が出ずに止まる二つの場面。職員が窓に別の呼び名を打って引き直せるよう、引き直しの印を返す（E-2。台帳 G-154）
        why = "many" if found["candidates"] else "none"
        out = _stop("choice", ["提供元「%s」の候補が無い。何も書いていない（機関を選ばずに書面は入れない）" % name] if why == "none" else
                    ["提供元「%s」の候補が多く、全部を示せない。何も書いていない（原文の名前をそのまま、長く書く）" % name], checked["warnings"])
        token = alias_store.issue({"staff": staff_id, "code": code, "original": original, "proposal": proposal, "providerName": name,
                                   "why": why}, current)
        out["providerAlias"] = {"providerName": name, "aliasToken": token, "validSeconds": VALID_SECONDS}
        return out
    shown = org_candidates.shown(found["candidates"])
    if not any(c["selectable"] for c in shown):  # 候補はあるが、どれも見分けられない。印を出さない
        out = _stop("choice", ["提供元「%s」の候補は、名前も所在地も見分ける情報も同じで見分けられない。何も書いていない" % name], checked["warnings"])
        out["providerChoice"] = {"providerName": name, "candidateCount": len(shown), "choiceToken": None, "validSeconds": 0}
        return out
    token = store.issue({"staff": staff_id, "code": code, "original": original, "proposal": proposal, "providerName": name,
                         "candidates": shown}, current)
    out = _stop("choice", ["提供元の機関を職員が窓で選ぶまで、何も書いていない"], checked["warnings"])
    out["providerChoice"] = {"providerName": name, "candidateCount": len(shown), "choiceToken": token, "validSeconds": VALID_SECONDS}
    return out


WRITE_BUTTON = "この機関で書き込む"


SEARCH_BUTTON = "この呼び名で探す"
ALIAS_MAX = 60
ALIAS_WHY = {"none": "では、候補が見つかりませんでした", "many": "では、候補が多すぎて全部を示せません"}
ALIAS_STOPS = {
    "empty": "職員が窓に何も打たなかった。候補を引いていない",
    "short": "職員が窓に打った呼び名が短すぎる（%d 字以上）。候補を引いていない" % org_candidates.MIN_LENGTH,
    "long": "職員が窓に打った呼び名が長すぎる（%d 字まで）。候補を引いていない" % ALIAS_MAX,
    "chars": "職員が窓に打った呼び名に、改行や見えない文字がある。候補を引いていない",
    "same": "職員が窓に打った呼び名が、原文の提供元の名前と同じ（空白と全角半角をそろえて比べた）。候補を引いていない",
    "unusable": "職員が窓に打った呼び名では、候補を引けない。候補を引いていない",
}
ALIAS_WINDOW = {
    "declined": "職員が窓で呼び名を打たなかった（「%s」）。候補を引いていない。何も書いていない" % window.CANCEL,
    "timeout": "時間切れ（窓は %d 秒で閉じる）。候補を引いていない。何も書いていない。%s" % (window.WINDOW_SECONDS, window.HIDDEN),
}


def _same(text):
    """比べるための形。全角半角をそろえ（NFKC）、空白を除き、大文字小文字をそろえる。"""
    return "".join(unicodedata.normalize("NFKC", text).split()).casefold()


def alias_problem(text, name):
    """職員が打った呼び名が使えない理由の種類（ALIAS_STOPS の鍵）。使えれば None。打たれた字は返さない。"""
    if not text.strip():
        return "empty"
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") for ch in text):
        return "chars"
    key = _same(text)
    if len(key) < org_candidates.MIN_LENGTH:
        return "short"
    if len(key) > ALIAS_MAX or len(text.strip()) > ALIAS_MAX:  # 残す文字（前後の空白を除いたもの）も数える。ゲートの searchedName と同じ数え方
        return "long"
    if key == _same(name):
        return "same"
    return None


def _alias_prompt(code, name, why):
    return ("本人 %s の書面の提供元「%s」%s。\n\nこの機関の別の呼び名（登録されていそうな名前）を打って「%s」を押してください。"
            "分からないときは「%s」を押してください。\n\n打った呼び名は、承認する人が確かめられるよう、記録に残ります。Claude には渡りません。"
            "機関の名前だけを打ち、人の名前や事情は書かないでください。"
            % (code, name, ALIAS_WHY[why], SEARCH_BUTTON, window.CANCEL))


def alias(driver, resource_driver, staff_id, code, token, now=time.time, store=STORE, alias_store=ALIAS_STORE):
    """別の呼び名で候補を引き直す。受付が Mac に文字を打つ窓を出し、職員がそこに呼び名を打つ。返り値はいつも ok が偽（何も書いていない）。
    候補があれば stage は choice で、providerChoice（providerName・candidateCount・choiceToken・validSeconds・byAlias）が付く。
    呼び名が使えないときは stage が alias で、alias に止まった種類（empty・short・long・chars・same・unusable）。打たれた字は、どこにも返さない。
    引き直しの印は、ここで捨てる（一度だけ）。別の窓が開いていて止まったとき（busy）だけは、必ず印が残る。"""
    deadline = window.now() + window.WINDOW_SECONDS
    if window.is_open():
        return dict(_stop("window", choice.stop("busy")["errors"]), window="busy")
    entry, reason = alias_store.take(token, now())
    if entry is None:
        return _stop("choice", [reason + "。submit_proposal からやり直す"])
    if entry["staff"] != staff_id or entry["code"] != code:
        return _stop("choice", ["引き直しの印は、別の本人か別の職員の書面のもの"])
    name = entry["providerName"]
    twice, more = same_document(driver, entry["proposal"]["clientId"], entry["original"], entry["proposal"])
    if twice:  # 印を出した後に、同じ書面の同じ引用が入った。窓を出さない
        return _stop("duplicate", twice, more)
    typed = window.ask_text(choice.TITLE, _alias_prompt(code, name, entry["why"]), SEARCH_BUTTON, deadline)
    if typed["kind"] != "typed":
        if typed["kind"] == "busy":  # ほぼ同時に始まった別の道具が、先に窓を出した。印を戻す（期限は延ばさない）
            alias_store[token] = entry
        errors = [ALIAS_WINDOW[typed["kind"]]] if typed["kind"] in ALIAS_WINDOW else choice.stop(typed["kind"], typed.get("reason"))["errors"]
        return dict(_stop("window", errors), window=typed["kind"])
    text = typed["text"]
    problem = alias_problem(text, name)
    if problem:
        return dict(_stop("alias", [ALIAS_STOPS[problem]], more), alias=problem)
    text = text.strip()
    try:
        found = org_candidates.for_involvement(resource_driver, text)
    except ValueError:  # 理由の文に、打たれた字が入りうるので、文は出さない
        return dict(_stop("alias", [ALIAS_STOPS["unusable"]], more), alias="unusable")
    if not found["candidates"]:
        return _stop("choice", ["職員が窓に打った呼び名でも、提供元「%s」の候補が無い。何も書いていない（機関を選ばずに書面は入れない）" % name], more)
    if found["truncated"]:
        return _stop("choice", ["職員が窓に打った呼び名では、提供元「%s」の候補が多く、全部を示せない。何も書いていない" % name], more)
    shown = org_candidates.shown(found["candidates"])
    if not any(c["selectable"] for c in shown):
        out = _stop("choice", ["職員が窓に打った呼び名で引いた、提供元「%s」の候補は、名前も所在地も見分ける情報も同じで見分けられない。"
                               "何も書いていない" % name], more)
        out["providerChoice"] = {"providerName": name, "candidateCount": len(shown), "choiceToken": None, "validSeconds": 0, "byAlias": True}
        return out
    new = store.issue({"staff": staff_id, "code": code, "original": entry["original"], "proposal": entry["proposal"], "providerName": name,
                       "candidates": shown, "alias": text}, now())
    out = _stop("choice", ["提供元の機関を職員が窓で選ぶまで、何も書いていない"], more)
    out["providerChoice"] = {"providerName": name, "candidateCount": len(shown), "choiceToken": new, "validSeconds": VALID_SECONDS,
                             "byAlias": True}
    return out


def _prompt(code, name, alias=None):
    searched = "\n原文の名前では候補を示せなかったので、職員が打った呼び名「%s」で探した候補です。" % alias if alias else ""
    return ("本人 %s の書面の提供元「%s」は、どの機関ですか。%s\n一つ選んで「%s」を押してください。分からないとき・候補に無いときは「%s」を押してください。"
            % (code, name, searched, window.NEXT, window.NONE))


def _confirm_text(code, name, candidate, alias=None):
    searched = "\n職員が打った呼び名（この名前で候補を探した）：%s" % alias if alias else ""
    return ("本人：%s\n書面の提供元（原文の名前）：%s%s\n\n選んだ機関：%s\n所在地：%s\n見分ける情報：%s\n\n"
            "この機関を提供元として、書面の案を未確定で書き込みます。違っていれば「%s」を押してください。"
            % (code, name, searched, candidate["name"], candidate["location"], candidate["detail"], window.CANCEL))


def confirm(driver, staff_id, code, token, now=time.time, store=STORE):
    """二段目。受付が Mac に窓を出し、職員がそこで選ぶ。返り値：通れば {"ok": True, "pending", "counts", "ids", "warnings", "provider"}、
    止まれば {"ok": False, "stage", "errors"}。stage が window のときは window に止まり方（declined・timeout など）。
    書かれたかどうかが分からないときは unknown が真。印は、通っても止まっても、ここで捨てる（一度だけ）。別の窓が開いていて止まったとき（busy）だけは、必ず印が残る。"""
    deadline = window.now() + window.WINDOW_SECONDS  # 始めからの時間。窓も、書く直前の確かめも、これで見る
    if window.is_open():
        return dict(_stop("window", choice.stop("busy")["errors"]), window="busy")
    entry, reason = store.take(token, now())
    if entry is None:
        return _stop("choice", [reason + "。submit_proposal からやり直す"])
    if entry["staff"] != staff_id or entry["code"] != code:
        return _stop("choice", ["候補の印は、別の本人か別の職員の書面のもの"])
    name, typed = entry["providerName"], entry.get("alias")  # typed は、職員が窓に打った呼び名（E-2）。窓にだけ出す
    twice, more = same_document(driver, entry["proposal"]["clientId"], entry["original"], entry["proposal"])
    if twice:  # 候補を出した後に、同じ書面の同じ引用が入った。窓を出さない
        return _stop("duplicate", twice, more)
    chosen, stopped = choice.pick(_prompt(code, name, typed), entry["candidates"], lambda c: _confirm_text(code, name, c, typed),
                                  WRITE_BUTTON, deadline)
    if stopped:
        if stopped["kind"] == "busy":  # ほぼ同時に始まった別の道具が、先に窓を出した。印を戻す（期限は延ばさない）
            store[token] = entry
        return dict(_stop("window", stopped["errors"]), window=stopped["kind"])
    twice, more = same_document(driver, entry["proposal"]["clientId"], entry["original"], entry["proposal"])
    if twice:  # 窓を出している間に、同じ書面の同じ引用が入った
        return _stop("duplicate", twice, more)
    checked = intake.check(entry["proposal"], entry["original"], staff_id, "req-provider-" + uuid.uuid4().hex,
                           provider_org_id=chosen["orgId"], **({"searched_name": typed} if typed else {}))
    if not checked["ok"]:
        return _stop("intake", checked["errors"], checked["warnings"] + more)
    checked["warnings"] = list(checked["warnings"]) + more
    if window.now() >= deadline:  # 書く直前。職員が選んでいても書かない
        return dict(_stop("window", choice.stop("timeout")["errors"], checked["warnings"]), window="timeout")
    out = gw.submit(checked["request"], driver, time_limit=window.WRITE_SECONDS)
    if not out["ok"]:
        stopped = _stop("gate", out["errors"], checked["warnings"])
        return dict(stopped, unknown=True) if out.get("unknown") else stopped
    checked["warnings"] = checked["warnings"] + list(out.get("warnings") or [])  # ゲートの注意（台帳 G-145）
    made = [n for n in checked["request"]["nodes"] if n["origin"] == "AiExtracted"]
    return {"ok": True, "pending": len(made), "counts": dict(Counter(n["label"] for n in made)), "ids": out.get("ids", {}),
            "warnings": checked["warnings"],
            "provider": dict({"providerName": name, "name": chosen["name"], "location": chosen["location"], "detail": chosen["detail"]},
                             **({"byAlias": True} if typed else {}))}
