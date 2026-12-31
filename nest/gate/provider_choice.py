"""他の機関の書面（ProvisionDocument）の提供元を、候補から職員が選ぶ（計画 L-ウ。2026-12-30 河原さん。台帳 G-132）。ゲートの一部。

二段で受ける。選ぶまでは何も書かない。
- 一段目 offer：案を入口の点検に通し、原文の提供元の名前から資源の側の候補を引き（読むだけ）、候補の全部と「候補の印」を返す。
  候補が無ければ止まる。候補が上限を超えて全部を示せないときも止まる。おすすめ・一致の強さは返さない
- 二段目 confirm：職員が会話で選んだ機関を受けて、入口の点検とゲート（write.submit）に通す。通った案は未確定（Pending）で入る
- 候補の印：その書面（原文と案）と候補の一覧に結び付けた、推測できない文字列。一度だけ、短い時間（VALID_SECONDS）だけ有効。
  使えば、通っても止まっても捨てる。書面と候補の控えは、このプロセスのメモリにだけ置く（DB にもファイルにも置かない）。
  受付を起動し直すと消える（一段目からやり直す）
- 所在地は住所（資源の側の Organization.address）。無ければ拠点の住所（Service.siteAddress）、それも無ければ区域の名前と
  「住所の登録なし」（作るのは org_candidates.location の一か所。台帳 G-135）。名前も所在地も同じ候補は、
  見分けられないことを示し、選べない（org_candidates.shown。2026-12-30 河原さん。台帳 G-133）
- 見分ける情報（種類・サービスの種類・事業所番号。org_candidates.detail）を、名前・所在地と並べて出す。見分けられないのは
  三つが全部同じときだけ（台帳 G-134）
- 二段目の引数に、原文の提供元の名前・選んだ機関の名前・所在地・見分ける情報を読める文字で受ける（Claude Desktop の可否の窓に出すため）。
  名前・所在地が機関 ID と合わなければ止める。候補の一覧に無い機関は通さない
- 限界：機関を選んで渡すのは Claude のまま。職員が可否の窓を読まずに許可すると通る。この道具を「常に許可」にしない
  （docs/OPERATIONS.md。機械では点検できない）。試運転で読まずに許可してしまうと分かったら、Mac の小さな窓で選ぶ形に切り替える（台帳 G-132）
"""
import time
import uuid
from collections import Counter

from nest import ids, org_candidates
from nest.gate import intake
from nest.gate import write as gw
from nest.gate.choice import VALID_SECONDS, Store, chosen_errors, same
from nest.gate.proposal import CLIENT_OF, held_quotes

CHOICE_ERROR = "提供元の機関が未確定"  # 入口の点検が、選ぶ前に必ず出す理由の頭
STORE = Store()
_same = same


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


def offer(driver, resource_driver, staff_id, code, original, proposal, now=time.time, store=STORE):
    """一段目。返り値はいつも ok が偽（何も書いていない）。候補があれば stage は choice で、providerChoice
    （providerName・candidates・choiceToken・validSeconds）が付く。"""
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
    if not found["candidates"]:
        return _stop("choice", ["提供元「%s」の候補が無い。何も書いていない（機関を選ばずに書面は入れない）" % name], checked["warnings"])
    if found["truncated"]:
        return _stop("choice", ["提供元「%s」の候補が多く、全部を示せない。何も書いていない（原文の名前をそのまま、長く書く）" % name],
                     checked["warnings"])
    current = now()
    shown = org_candidates.shown(found["candidates"])
    if not any(c["selectable"] for c in shown):  # 候補はあるが、どれも見分けられない。印を出さない
        out = _stop("choice", ["提供元「%s」の候補は、名前も所在地も見分ける情報も同じで見分けられない。何も書いていない" % name], checked["warnings"])
        out["providerChoice"] = {"providerName": name, "candidates": shown, "choiceToken": None, "validSeconds": 0}
        return out
    token = store.issue({"staff": staff_id, "code": code, "original": original, "proposal": proposal, "providerName": name,
                         "candidates": shown}, current)
    out = _stop("choice", ["提供元の機関を職員が選ぶまで、何も書いていない"], checked["warnings"])
    out["providerChoice"] = {"providerName": name, "candidates": shown, "choiceToken": token, "validSeconds": VALID_SECONDS}
    return out


def confirm(driver, staff_id, code, token, provider_name, org_id, org_name, org_location, org_detail, now=time.time, store=STORE):
    """二段目。返り値：通れば {"ok": True, "pending", "counts", "ids", "warnings", "provider"}、止まれば {"ok": False, "stage", "errors"}。
    印は、通っても止まっても、ここで捨てる（一度だけ）。"""
    entry, reason = store.take(token, now())
    if entry is None:
        return _stop("choice", [reason + "。submit_proposal からやり直す"])
    errors = []
    if entry["staff"] != staff_id or entry["code"] != code:
        errors.append("候補の印は、別の本人か別の職員の書面のもの")
    if not same(provider_name, entry["providerName"]):
        errors.append("原文の提供元の名前が、候補を出した書面のもの（%s）と合わない" % entry["providerName"])
    more, chosen = chosen_errors(entry["candidates"], org_id, org_name, org_location, org_detail)
    errors += more
    if errors:
        return _stop("choice", errors)
    twice, more = same_document(driver, entry["proposal"]["clientId"], entry["original"], entry["proposal"])
    if twice:  # 候補を出している間に、同じ書面の同じ引用が入った
        return _stop("duplicate", twice, more)
    checked = intake.check(entry["proposal"], entry["original"], staff_id, "req-provider-" + uuid.uuid4().hex, provider_org_id=org_id)
    if not checked["ok"]:
        return _stop("intake", checked["errors"], checked["warnings"] + more)
    checked["warnings"] = list(checked["warnings"]) + more
    out = gw.submit(checked["request"], driver)
    if not out["ok"]:
        return _stop("gate", out["errors"], checked["warnings"])
    checked["warnings"] = checked["warnings"] + list(out.get("warnings") or [])  # ゲートの注意（台帳 G-145）
    made = [n for n in checked["request"]["nodes"] if n["origin"] == "AiExtracted"]
    return {"ok": True, "pending": len(made), "counts": dict(Counter(n["label"] for n in made)), "ids": out.get("ids", {}),
            "warnings": checked["warnings"],
            "provider": {"providerName": entry["providerName"], "orgId": org_id, "name": chosen["name"], "location": chosen["location"],
                         "detail": chosen["detail"]}}
