"""関わりを、職員が候補から選んだ資源の側の機関に結ぶ（2026-11-11 河原さん。L-1 の残り）。ゲートの一部。

- 選ぶのは案を出した人。Claude は候補を番号つきで見せて尋ねるだけで、自分で選ばない
- 関わりは未確定（Pending）のまま機関に結ぶ。確定は関わりの承認（review_proposals）
- 止める：関わりが無い／その本人のものでない／未確定でない／すでに機関が結ばれている／名前が根拠の記録の引用に無い／
  機関 ID がその名前の候補（nest.org_candidates.for_involvement）に無い
- 書くのはゲート（write.submit）だけ。機関の写し（Organization {orgId}）と HAS_INVOLVEMENT を作り、AuditLog が残る。
  機関の写しがすでにあれば作り直さない（write の決まり）。資源の側には書かない
- 手元で仮名にした文（台帳 G-118・G-119）では、引用にあるのは置き換え（施設A）で、候補を引くのは対応表の元の名前。
  link の lookup_name で二つを分けられるのは、手元の道具（scripts/pseudonymize.py の org）だけ。MCP の道具からは渡せない。
  止めた理由の文には org_name（引用の側の名前）だけを書き、lookup_name は書かない
- 2026-12-30（河原さん。台帳 G-133 の B）：書き込み受付の道具は、提供元（provider_choice）と同じ確かめ方にする。
  offer が候補の全部（所在地は住所。見分けられない候補は選べない）と候補の印を返し、confirm が、印・名前・所在地・機関 ID の
  一致を確かめてから link を呼ぶ。印はその関わりと候補の一覧に結び付け、一度だけ、短い時間だけ有効。
  手元の道具（scripts/pseudonymize.py の org）は、人が端末で選ぶので、今までどおり link を直に呼ぶ
"""
import re
import time
import uuid

from nest import ids, org_candidates
from nest.gate import write as gw
from nest.gate import choice, window
from nest.gate.choice import VALID_SECONDS, Store

STORE = Store()
NO_CANDIDATE = "候補が無い。関わりは機関未確定のまま"
TWINS_ONLY = "候補は、名前も所在地も見分ける情報も同じで見分けられない。選べない。関わりは機関未確定のまま（管理者が資源の側を確かめる）"

FACTS = """MATCH (i:Involvement {involvementId: $id})
OPTIONAL MATCH (i)-[:CONCERNS]->(c:Client {displayCode: $code})
OPTIONAL MATCH (i)-[:EVIDENCED_BY]->(r:Record)
OPTIONAL MATCH (r)-[:ABOUT]->(rc:Client {displayCode: $code})
OPTIONAL MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(i)
RETURN i.status AS status, i.kind AS kind, i.serviceTypeName AS service, count(DISTINCT c) + count(DISTINCT rc) > 0 AS mine,
       [q IN collect(DISTINCT r.quote) WHERE q IS NOT NULL] AS quotes, count(DISTINCT o) AS orgs"""
UNLINKED = """MATCH (i:Involvement {status: 'Pending'})
WHERE NOT EXISTS { (:Organization)-[:HAS_INVOLVEMENT]->(i) }
  AND (EXISTS { (i)-[:CONCERNS]->(:Client {displayCode: $code}) }
       OR EXISTS { (i)-[:EVIDENCED_BY]->(:Record)-[:ABOUT]->(:Client {displayCode: $code}) })
OPTIONAL MATCH (i)-[:EVIDENCED_BY]->(r:Record)
RETURN i.involvementId AS id, i.kind AS kind, i.serviceTypeName AS service,
       [q IN collect(DISTINCT r.quote) WHERE q IS NOT NULL] AS quotes
ORDER BY id"""
CODE = re.compile(r"^C-[%s]{6}$" % ids.DISPLAY_ALPHABET)


def _norm(text):
    return re.sub(r"\s+", "", text or "")


def _facts(driver, code, involvement_id):
    records, _, _ = driver.execute_query(FACTS, {"id": involvement_id, "code": code}, database_="neo4j")
    return dict(records[0]) if records else None


def unlinked(driver, code):
    """その本人の、未確定で機関の無い関わり（手元の道具の一覧）。[{"id", "kind", "service", "quotes"}]。
    「その本人の」は FACTS と同じ：関わりが本人に向くか、根拠の記録が本人のもの（母などの関わりを落とさない）。"""
    records, _, _ = driver.execute_query(UNLINKED, {"code": code}, database_="neo4j")
    return [dict(r) for r in records]


def input_errors(code, involvement_id, org_name, org_id):
    errors = []
    if not isinstance(code, str) or not CODE.match(code):
        errors.append("仮名 %r は本人の仮名（C-と 6 字）の形でない" % (code,))
    if not ids.is_valid_id(involvement_id, "INV"):
        errors.append("関わりの ID %r は INV-… の形でない" % (involvement_id,))
    if not isinstance(org_name, str) or len(_norm(org_name)) < org_candidates.MIN_LENGTH:
        errors.append("原文の名前 %r は %d 字以上の文字列" % (org_name, org_candidates.MIN_LENGTH))
    if not ids.is_valid_org_id(org_id):
        errors.append("機関 ID %r は資源の側の機関 ID（ORG-…）の形でない" % (org_id,))
    return errors


def involvement_errors(facts, code, involvement_id):
    """その関わりに機関を結んでよいか（名前と候補を見る前の分）。止める理由の一覧を返す。"""
    if facts is None or facts.get("status") is None:
        return ["関わり %s が無い" % involvement_id]
    errors = []
    if not facts["mine"]:
        errors.append("関わり %s は %s の本人のものでない" % (involvement_id, code))
    if facts["status"] != "Pending":
        errors.append("関わり %s は未確定でない（%s）。機関を結ぶのは承認の前だけ" % (involvement_id, facts["status"]))
    if facts["orgs"]:
        errors.append("関わり %s にはすでに機関が結ばれている（付け替えはしない）" % involvement_id)
    return errors


def link_errors(facts, code, involvement_id, org_name, org_id, candidates):
    """DB から読んだ事実と候補で、結んでよいかを決める。止める理由の一覧を返す（空なら結んでよい）。"""
    errors = involvement_errors(facts, code, involvement_id)
    if facts is None or facts.get("status") is None:
        return errors
    if not any(_norm(org_name) in _norm(q) for q in facts["quotes"]):
        errors.append("名前 %r が関わり %s の根拠の記録の引用に無い（引用に書かれた名前だけで引く）" % (org_name, involvement_id))
    if org_id not in {c["orgId"] for c in candidates["candidates"]}:
        errors.append("機関 ID %s は %r の候補に無い（候補の中から職員が選んだ ID だけを結ぶ）" % (org_id, org_name))
    return errors


def link_request(staff_id, involvement_id, org_id, request_id):
    return {"requestId": request_id, "actorStaffId": staff_id,
            "nodes": [{"ref": "org", "label": "Organization", "origin": "Human", "properties": {"orgId": org_id}}],
            "relationships": [{"type": "HAS_INVOLVEMENT", "from": "org", "to": {"label": "Involvement", "id": involvement_id},
                               "properties": {}}]}


def link(driver, resource_driver, staff_id, code, involvement_id, org_name, org_id, lookup_name=None, time_limit=None, late=None):
    """org_name は引用にある名前。lookup_name（手元の道具だけが渡す）があれば、候補はその名前で引く。
    time_limit（書き込みの時間の上限）と late（書く直前に呼び、真なら書かない）は、窓で選ぶ受付だけが渡す。渡さなければ今までと同じ。
    返り値：結べば {"ok": True, "involvementId", "orgId", "name", "kind", "areas", "serviceTypes"}、止まれば {"ok": False, "errors"}。"""
    errors = input_errors(code, involvement_id, org_name, org_id)
    if errors:
        return {"ok": False, "errors": errors}
    facts = _facts(driver, code, involvement_id)
    candidates = org_candidates.for_involvement(resource_driver, lookup_name or org_name)
    errors = link_errors(facts, code, involvement_id, org_name, org_id, candidates)
    if errors:
        return {"ok": False, "errors": errors}
    if late is not None and late():  # 書く直前。職員が選んでいても書かない
        return {"ok": False, "errors": choice.stop("timeout")["errors"], "window": "timeout"}
    limit = {} if time_limit is None else {"time_limit": time_limit}
    out = gw.submit(link_request(staff_id, involvement_id, org_id, "req-link-org-" + uuid.uuid4().hex), driver, **limit)
    if not out["ok"]:
        stopped = {"ok": False, "errors": out["errors"]}
        return dict(stopped, unknown=True) if out.get("unknown") else stopped
    chosen = next(c for c in candidates["candidates"] if c["orgId"] == org_id)
    return {"ok": True, "involvementId": involvement_id, "orgId": org_id, "name": chosen["name"], "kind": chosen["kind"],
            "areas": chosen["areas"], "address": chosen.get("address"), "siteAddresses": chosen.get("siteAddresses"),
            "serviceTypes": chosen["serviceTypes"]}


def issue(staff_id, code, involvement_id, org_name, found, now=time.time, store=STORE):
    """候補（for_involvement の返り値）を、職員に見せる形にし、選べる候補があれば候補の印を出す。"""
    shown = org_candidates.shown(found["candidates"])
    item = {"involvementId": involvement_id, "orgName": org_name, "candidateCount": len(shown), "truncated": found["truncated"],
            "choiceToken": None, "validSeconds": 0}  # 候補の中身は返さない（職員が窓で見る）
    if not shown:
        item["note"] = NO_CANDIDATE
    elif not any(c["selectable"] for c in shown):
        item["note"] = TWINS_ONLY
    elif involvement_id:
        item["choiceToken"] = store.issue({"staff": staff_id, "code": code, "involvementId": involvement_id, "orgName": org_name,
                                           "candidates": shown, "truncated": found["truncated"]}, now())
        item["validSeconds"] = VALID_SECONDS
    return item


def offer(driver, resource_driver, staff_id, code, involvement_id, org_name, now=time.time, store=STORE):
    """未確定で機関の無い関わりの候補を引き直す（読むだけ）。返り値：{"ok": True, involvementId, orgName, candidateCount,
    choiceToken, validSeconds} か {"ok": False, "errors"}。候補の中身は返さない。"""
    errors = input_errors(code, involvement_id, org_name, "ORG-" + "0" * 26)
    if not errors:
        facts = _facts(driver, code, involvement_id)
        errors = involvement_errors(facts, code, involvement_id)
        if not errors and not any(_norm(org_name) in _norm(q) for q in facts["quotes"]):
            errors.append("名前 %r が関わり %s の根拠の記録の引用に無い（引用に書かれた名前だけで引く）" % (org_name, involvement_id))
    if errors:
        return {"ok": False, "errors": errors}
    try:
        found = org_candidates.for_involvement(resource_driver, org_name)
    except ValueError as e:
        return {"ok": False, "errors": ["名前 %r では候補を引けない：%s" % (org_name, e)]}
    return dict(issue(staff_id, code, involvement_id, org_name, found, now, store), ok=True)


WRITE_BUTTON = "この機関に結ぶ"


def _prompt(code, involvement_id, name, truncated):
    return ("本人 %s の関わり（%s）の機関「%s」は、どの機関ですか。%s\n一つ選んで「%s」を押してください。"
            "分からないとき・候補に無いときは「%s」を押してください。"
            % (code, involvement_id, name, choice.TRUNCATED if truncated else "", window.NEXT, window.NONE))


def _confirm_text(code, involvement_id, name, candidate):
    return ("本人：%s\n関わり：%s\n機関（原文の名前）：%s\n\n選んだ機関：%s\n所在地：%s\n見分ける情報：%s\n\n"
            "この機関を、関わりの機関として結びます（関わりは未確定のまま）。違っていれば「%s」を押してください。"
            % (code, involvement_id, name, candidate["name"], candidate["location"], candidate["detail"], window.CANCEL))


def confirm(driver, resource_driver, staff_id, code, involvement_id, token, now=time.time, store=STORE):
    """受付が Mac に窓を出し、職員がそこで選んだ機関を結ぶ（案 B。2026-12-31 河原さん。台帳 G-148）。選んだ機関 ID は Claude を通らない。
    印はここで捨てる（一度だけ）。別の窓が開いていて止まったとき（busy）だけは、必ず印が残る。止まれば {"ok": False, "errors"}。窓で止まったときは window に止まり方。
    書かれたかどうかが分からないときは unknown が真。"""
    deadline = window.now() + window.WINDOW_SECONDS
    if window.is_open():
        return {"ok": False, "errors": choice.stop("busy")["errors"], "window": "busy"}
    entry, reason = store.take(token, now())
    if entry is None:
        return {"ok": False, "errors": [reason + "。organization_candidates で候補を引き直す"]}
    if entry["staff"] != staff_id or entry["code"] != code or entry["involvementId"] != involvement_id:
        return {"ok": False, "errors": ["候補の印は、別の関わり・別の本人・別の職員のもの"]}
    name = entry["orgName"]
    chosen, stopped = choice.pick(_prompt(code, involvement_id, name, entry.get("truncated")), entry["candidates"],
                                  lambda c: _confirm_text(code, involvement_id, name, c), WRITE_BUTTON, deadline)
    if stopped:
        if stopped["kind"] == "busy":  # ほぼ同時に始まった別の道具が、先に窓を出した。印を戻す（期限は延ばさない）
            store[token] = entry
        return {"ok": False, "errors": stopped["errors"], "window": stopped["kind"]}
    out = link(driver, resource_driver, staff_id, code, involvement_id, name, chosen["orgId"],
               time_limit=window.WRITE_SECONDS, late=lambda: window.now() >= deadline)
    if not out["ok"]:
        return out
    return {"ok": True, "involvementId": involvement_id, "orgName": name, "name": out["name"], "location": chosen["location"],
            "detail": chosen["detail"]}
