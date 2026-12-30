"""他の機関の書面（ProvisionDocument）の提供元を、候補から職員が選ぶ（計画 L-ウ。2026-12-30 河原さん。台帳 G-132）。ゲートの一部。

二段で受ける。選ぶまでは何も書かない。
- 一段目 offer：案を入口の点検に通し、原文の提供元の名前から資源の側の候補を引き（読むだけ）、候補の全部と「候補の印」を返す。
  候補が無ければ止まる。候補が上限を超えて全部を示せないときも止まる。おすすめ・一致の強さは返さない
- 二段目 confirm：職員が会話で選んだ機関を受けて、入口の点検とゲート（write.submit）に通す。通った案は未確定（Pending）で入る
- 候補の印：その書面（原文と案）と候補の一覧に結び付けた、推測できない文字列。一度だけ、短い時間（VALID_SECONDS）だけ有効。
  使えば、通っても止まっても捨てる。書面と候補の控えは、このプロセスのメモリにだけ置く（DB にもファイルにも置かない）。
  受付を起動し直すと消える（一段目からやり直す）
- 所在地は住所（資源の側の Organization.address）。無ければ区域の名前と「住所の登録なし」。名前も所在地も同じ候補は、
  見分けられないことを示し、選べない（org_candidates.shown。2026-12-30 河原さん。台帳 G-133）
- 二段目の引数に、原文の提供元の名前・選んだ機関の名前・所在地を読める文字で受ける（Claude Desktop の可否の窓に出すため）。
  名前・所在地が機関 ID と合わなければ止める。候補の一覧に無い機関は通さない
- 限界：機関を選んで渡すのは Claude のまま。職員が可否の窓を読まずに許可すると通る。この道具を「常に許可」にしない
  （docs/OPERATIONS.md。機械では点検できない）。試運転で読まずに許可してしまうと分かったら、Mac の小さな窓で選ぶ形に切り替える（台帳 G-132）
"""
import re
import secrets
import time
import unicodedata
import uuid
from collections import Counter

from nest import ids, org_candidates
from nest.gate import intake
from nest.gate import write as gw
from nest.gate.proposal import CLIENT_OF

VALID_SECONDS = 300
CHOICE_ERROR = "提供元の機関が未確定"  # 入口の点検が、選ぶ前に必ず出す理由の頭


class Store(dict):
    """候補の印 → 書面と候補の控え。メモリの中だけ。"""

    def sweep(self, now):
        for token in [t for t, e in self.items() if e["expires"] < now]:
            del self[token]


STORE = Store()


def _stop(stage, errors, warnings=()):
    return {"ok": False, "stage": stage, "errors": list(errors), "warnings": list(warnings)}


def _same(a, b):
    def norm(x):
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", x)) if isinstance(x, str) else None
    return norm(a) is not None and norm(a) == norm(b)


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
    store.sweep(current)
    shown = org_candidates.shown(found["candidates"])
    if not any(c["selectable"] for c in shown):  # 候補はあるが、どれも見分けられない。印を出さない
        out = _stop("choice", ["提供元「%s」の候補は、名前も所在地も同じで見分けられない。何も書いていない" % name], checked["warnings"])
        out["providerChoice"] = {"providerName": name, "candidates": shown, "choiceToken": None, "validSeconds": 0}
        return out
    token = secrets.token_urlsafe(24)
    store[token] = {"staff": staff_id, "code": code, "original": original, "proposal": proposal, "providerName": name,
                    "candidates": shown, "expires": current + VALID_SECONDS}
    out = _stop("choice", ["提供元の機関を職員が選ぶまで、何も書いていない"], checked["warnings"])
    out["providerChoice"] = {"providerName": name, "candidates": shown, "choiceToken": token, "validSeconds": VALID_SECONDS}
    return out


def confirm(driver, staff_id, code, token, provider_name, org_id, org_name, org_location, now=time.time, store=STORE):
    """二段目。返り値：通れば {"ok": True, "pending", "counts", "ids", "warnings", "provider"}、止まれば {"ok": False, "stage", "errors"}。
    印は、通っても止まっても、ここで捨てる（一度だけ）。"""
    current = now()
    entry = store.pop(token, None) if isinstance(token, str) else None
    store.sweep(current)
    if entry is None:
        return _stop("choice", ["候補の印が無いか、使用済み（印は一度だけ使える）。submit_proposal からやり直す"])
    if entry["expires"] < current:
        return _stop("choice", ["候補の印の有効な時間（%d 秒）を過ぎた。submit_proposal からやり直す" % VALID_SECONDS])
    errors = []
    if entry["staff"] != staff_id or entry["code"] != code:
        errors.append("候補の印は、別の本人か別の職員の書面のもの")
    if not _same(provider_name, entry["providerName"]):
        errors.append("原文の提供元の名前が、候補を出した書面のもの（%s）と合わない" % entry["providerName"])
    chosen = next((c for c in entry["candidates"] if c["orgId"] == org_id), None)
    if chosen is None:
        errors.append("機関 ID %r は候補の一覧に無い（候補の中から職員が選んだ機関だけを通す）" % (org_id,))
    elif not chosen["selectable"]:
        errors.append("機関 ID %s は、名前も所在地も同じ機関がほかにあり、見分けられない。選べない" % org_id)
    else:
        if not _same(org_name, chosen["name"]):
            errors.append("選んだ機関の名前が、機関 ID %s の名前（%s）と合わない" % (org_id, chosen["name"]))
        if not _same(org_location, chosen["location"]):
            errors.append("選んだ機関の所在地が、機関 ID %s の所在地（%s）と合わない" % (org_id, chosen["location"]))
    if errors:
        return _stop("choice", errors)
    checked = intake.check(entry["proposal"], entry["original"], staff_id, "req-provider-" + uuid.uuid4().hex, provider_org_id=org_id)
    if not checked["ok"]:
        return _stop("intake", checked["errors"], checked["warnings"])
    out = gw.submit(checked["request"], driver)
    if not out["ok"]:
        return _stop("gate", out["errors"], checked["warnings"])
    made = [n for n in checked["request"]["nodes"] if n["origin"] == "AiExtracted"]
    return {"ok": True, "pending": len(made), "counts": dict(Counter(n["label"] for n in made)), "ids": out.get("ids", {}),
            "warnings": checked["warnings"],
            "provider": {"providerName": entry["providerName"], "orgId": org_id, "name": chosen["name"], "location": chosen["location"]}}
