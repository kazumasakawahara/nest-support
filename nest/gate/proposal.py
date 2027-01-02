"""書き込みの案（narrative-extractor が作った JSON）を、仮名で指した本人について入口の点検とゲートに通す。

書き込み受付の MCP（nest/mcp_gate.py）と、管理者の予備の道具（scripts/submit_proposal.py）が同じこれを呼ぶ（N-46 #7・台帳 G-94 の中身を移した）。
- 本人は仮名（code）で指す。個人の側から clientId を引いて案に入れる（案の clientId が空か「CLI-…」のままなら入れ、別の本人の ID なら止める）
- 入口の点検（intake.check）→ ゲート（write.submit）の順。どこかで止まれば理由を返し、何も書かない
- 通った案は AI 由来なので、未確定（Pending）で入る
- 原文は引用の照合と原本の指紋（documentHash）にだけ使う。原文そのものは DB に入れない
- ここは自分の記録（OwnCaseRecord）だけを受ける。情報提供の書面（ProvisionDocument）は、提供元を職員が選ぶ手順
  （nest/gate/provider_choice.py。書き込み受付の submit_proposal → choose_provider）で受ける。ここでは止める
- 失効の案（changes。正典 v0.16。台帳 G-167）が既にある記録を根拠にするときは、その記録の引用・日付と照らす（held_evidence_errors）。
  原文の無い案（既にある記録を根拠にする失効の案だけ）も受ける
- 事実を書く八つの欄（禁忌・推奨ケアなど）が既にある記録を根拠にするとき（evidenceRecordId。台帳 G-173）も、その記録の引用と照らす
  （held_fact_errors）。足すのは事実と根拠の線だけで、新しい記録は作らない。提供元の線には触れない
- 通ったら、orgName のある関わりごとに機関の候補（nest.org_candidates.for_involvement。資源の側を読むだけ）を orgChoices で返す。
  候補が 0 件でも、候補を引けなくても、書いたことは変わらない（関わりは機関未確定のまま入っている。2026-11-11 河原さん）
"""
import re
import uuid
from collections import Counter

from nest import ids, org_candidates
import time

from nest.gate import intake, org_link
from nest.gate import write as gw

CLIENT_OF = "MATCH (c:Client {displayCode: $code}) RETURN c.clientId AS id"


def _stop(stage, errors, warnings=()):
    return {"ok": False, "stage": stage, "errors": list(errors), "warnings": list(warnings)}


# 同じ本人に、同じ原本の指紋で入っている記録の数。差し戻した記録（Inactive）は数えない（2026-12-31 河原さん。台帳 G-143）
SAME_DOCUMENT = """MATCH (:Client {clientId: $clientId})<-[:ABOUT]-(r:Record {documentHash: $hash})
WHERE r.status IN ['Pending', 'Active'] RETURN count(r) AS n"""


def same_document_count(driver, client_id, original):
    """同じ原文から、未確定か有効で入っている記録の数（読むだけ）。"""
    records, _, _ = driver.execute_query(SAME_DOCUMENT, {"clientId": client_id, "hash": intake.document_hash(original)},
                                         database_="neo4j")
    return int(records[0]["n"]) if records else 0



# 同じ本人に入っている、書面から作った記録の引用（未確定・有効）。差し戻した記録は比べない。読むだけ
HELD_QUOTES = """MATCH (:Client {clientId: $clientId})<-[:ABOUT]-(r:Record)
WHERE r.documentHash IS NOT NULL AND r.status IN ['Pending', 'Active']
RETURN r.documentHash = $hash AS same, r.quote AS quote, r.status AS status"""


def _plain(quote):
    """引用を比べる形にする：空白と改行（全角の空白も）を除く。保存する引用は変えない。"""
    return "".join(quote.split()) if isinstance(quote, str) else ""


def _same_quote(a, b):
    return bool(a and b) and (a in b or b in a)


def held_quotes(driver, client_id, original, quotes):
    """案の引用を、同じ本人にすでに入っている記録の引用と比べる（2026-12-31 河原さん。台帳 G-144）。
    返り値：held（同じ書面から入っている記録の数）、taken（同じ書面に、同じ引用の記録がある案の引用と、その状態の組）、
    elsewhere（指紋の違う書面に、同じ引用の記録がある案の引用）。引用は空白と改行を除いて比べ、一方がもう一方を含めば同じとみる。"""
    records, _, _ = driver.execute_query(HELD_QUOTES, {"clientId": client_id, "hash": intake.document_hash(original)},
                                         database_="neo4j")
    rows = [(bool(r["same"]), _plain(r["quote"]), r["status"]) for r in records]
    out = {"held": sum(1 for same, _, _ in rows if same), "taken": [], "elsewhere": []}
    for quote in dict.fromkeys(q for q in quotes if isinstance(q, str)):
        plain = _plain(quote)
        statuses = sorted({status for same, held, status in rows if same and _same_quote(plain, held)})
        if statuses:
            out["taken"].append((quote, statuses))
        elif any(not same and _same_quote(plain, held) for same, held, _ in rows):
            out["elsewhere"].append(quote)
    return out


# 失効の案が根拠にする、既にある記録（正典 v0.16。台帳 G-167）。読むだけ
HELD_EVIDENCE = """MATCH (r:Record {recordId: $id})
OPTIONAL MATCH (r)-[:ABOUT]->(c:Client {clientId: $clientId})
RETURN r.status AS status, c IS NOT NULL AS mine, r.quote AS quote, toString(r.heardOn) AS heardOn, toString(r.aboutDate) AS aboutDate"""


def held_evidence_errors(driver, client_id, changes, warnings=None):
    """既にある記録を根拠にする失効の案を、その記録と照らす。理由の文に、引用・記録の文を入れない（ID と日付だけ）。
    - 記録は、この本人の有効な記録であること
    - 案の引用は、記録に残っている引用（Record.quote）の中にある文字と一字も違わないこと（全文の一致ではない。空白も変えない）
    - 終わりの日は、記録の引用に「日」まで書かれた日付か、記録の聞いた日・出来事の日と同じ日であること
    warnings を渡すと、記録の引用に違う日付が二つ以上あるときの注意を足す（止めない）。"""
    errors = []
    for c in changes or []:
        where, rid = "changes %d" % c["n"], c["evidenceRecordId"]
        records, _, _ = driver.execute_query(HELD_EVIDENCE, {"id": rid, "clientId": client_id}, database_="neo4j")
        row = records[0] if records else None
        if not row or row["status"] != "Active" or not row["mine"]:
            errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・未確定・差し戻し済み・ほかの本人の記録）。"
                          "有効な記録を根拠にするか、新しい記録を根拠に出し直す" % (where, rid))
        elif not isinstance(row["quote"], str) or c["quote"] not in row["quote"]:
            errors.append("%s: 引用が、記録 %s に残っている引用の中に無い（一字も違わないこと。空白や句読点も変えない）。"
                          "記録に残っていない所を根拠にするときは、原文を添えて新しい記録として出す" % (where, rid))
        elif intake.date_source(c["validTo"], row["quote"], row["heardOn"], row["aboutDate"]) is None:
            errors.append("%s: %s" % (where, intake.DATE_GUIDE % c["validTo"]))
        elif warnings is not None and len(intake.quote_days(row["quote"])) > 1:
            # 終わりの日は記録の引用の全体から探すので、注意も全体で見る。注意に、日付と記録の文を入れない（台帳 G-168）
            warnings.append("%s: %s" % (where, intake.TWO_DATES))
    return errors


def held_fact_errors(driver, client_id, items):
    """既にある記録を根拠にする事実（台帳 G-173）を、その記録と照らす。理由の文に、引用・記録の文を入れない（ID と欄の名前だけ）。
    - 記録は、この本人の有効な記録であること
    - 案の引用は、記録に残っている引用（Record.quote）の中にある文字と一字も違わないこと（全文の一致ではない。空白も変えない）
    - 日付は、記録の引用でも一行の中に書かれていること（行をまたぐ年月日は、別の事柄のことがあるので読まない）
    推測だけの禁忌と二重の登録は、ゲートが同じトランザクションの中で見る（write._check_held_facts）。"""
    errors = []
    for h in items or []:
        where, rid = h["where"], h["evidenceRecordId"]
        records, _, _ = driver.execute_query(HELD_EVIDENCE, {"id": rid, "clientId": client_id}, database_="neo4j")
        row = records[0] if records else None
        if not row or row["status"] != "Active" or not row["mine"]:
            errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・未確定・差し戻し済み・取り消し済み・ほかの本人の記録）。"
                          "有効な記録を根拠にするか、原文を添えて新しい記録として出す" % (where, rid))
        elif not isinstance(row["quote"], str) or h["quote"] not in row["quote"]:
            errors.append("%s: 引用が、記録 %s に残っている引用の中に無い（一字も違わないこと。空白や句読点も変えない）。"
                          "記録の引用が長くて後ろを読めないときは、職員にその所の文字を原文から貼ってもらう。"
                          "記録に残っていない所を根拠にするときは、原文を添えて新しい記録として出す" % (where, rid))
        else:
            for name, value in h["dates"].items():
                _, why, _ = intake.date_from_quote(value, h["quote"], row["quote"])
                if why:
                    errors.append("%s: %s %s" % (where, name, why.replace("原文では", "記録 %s の引用では" % rid)))
    return errors


# 既にいる人に足す続柄が根拠にする、既にある記録（2027-01-02 河原さん。台帳 G-182）。読むだけ
HELD_RELATION = """MATCH (r:Record {recordId: $id})
OPTIONAL MATCH (r)-[:ABOUT]->(c:Client {clientId: $clientId})
RETURN r.status AS status, c IS NOT NULL AS mine, r.quote AS quote, r.certainty AS certainty,
       EXISTS { (r)-[:PROVIDED_BY]->(:Organization) } AS provided"""


def held_relation_state(driver, client_id, proposal):
    """既にある記録を根拠にする続柄（relations の evidenceRecordId）を、その記録と照らす。返り値 ({記録の ID: 確度}, 止める理由の一覧)。
    理由の文に、引用・記録の文を入れない（ID だけ）。
    - 記録は、この本人の有効な記録であること
    - 案の引用は、記録に残っている引用の中にある文字と一字も違わないこと
    - キーパーソンの根拠にできるのは、補足メモの一行だけの記録（記録の引用の全体が、その一行。推測でなく、他の機関の書面でない）
    形の違う案（ID や引用が無い）は、ここでは見ない（入口の点検が止める）。同じことを、ゲートも書く前に見る（write._check_relation_records）。"""
    certainty, errors, items = {}, [], []
    if not isinstance(proposal, dict):
        return certainty, errors
    rels = proposal.get("relations")
    items += [("relations %d" % n, rel) for n, rel in enumerate(rels if isinstance(rels, list) else [], start=1)]
    people = proposal.get("newPeople")
    for person in people if isinstance(people, list) else []:  # 新しい人の続柄を、後から足す形
        if isinstance(person, dict):
            items += [("newPeople の %s の relation" % person.get("ref"), rel) for rel in intake._relations_of(person) or []]
    involvements = proposal.get("involvements")   # 関わりを、後から足す形（kind は続柄の値でないので、キーパーソンの確かめには当たらない）
    items += [("関わり %d" % n, inv) for n, inv in enumerate(involvements if isinstance(involvements, list) else [], start=1)]
    for where, rel in items:
        rid, quote = (rel.get("evidenceRecordId"), rel.get("quote")) if isinstance(rel, dict) else (None, None)
        if not ids.is_valid_id(rid, "REC") or not isinstance(quote, str) or not quote.strip():
            continue
        records, _, _ = driver.execute_query(HELD_RELATION, {"id": rid, "clientId": client_id}, database_="neo4j")
        row = records[0] if records else None
        if not row or row["status"] != "Active" or not row["mine"]:
            errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・未確定・差し戻し済み・取り消し済み・ほかの本人の記録）。"
                          "有効な記録を根拠にするか、原文を添えて新しい記録として出す" % (where, rid))
            continue
        if not isinstance(row["quote"], str) or quote not in row["quote"]:
            errors.append("%s: 引用が、記録 %s に残っている引用の中に無い（一字も違わないこと。空白や句読点も変えない）" % (where, rid))
            continue
        if rel.get("kind") == "KeyPerson":
            memo = intake.memo_of(row["quote"])
            if memo is None or memo != intake.memo_of(quote):
                errors.append("%s: キーパーソンの根拠にできるのは、補足メモの一行だけの記録（%s）。記録 %s は、そうでない。"
                              "職員に、補足メモの一行を原文にして出し直してもらう" % (where, intake.MEMO_FORM, rid))
                continue
            if row["certainty"] == "Inference":
                errors.append("%s: 根拠の記録 %s が推測（見立て）。キーパーソンは、希望や推測では書かない" % (where, rid))
                continue
            if row["provided"]:
                errors.append("%s: 根拠の記録 %s が他の機関の書面の記録。キーパーソンを決めるのは自分の事業所。自分の記録（補足メモ）で出す" % (where, rid))
                continue
        certainty[rid] = row["certainty"]
    return certainty, errors


# 交代の案の前の人：順位で決まる一本（有効・終わりの日が空・この本人・その種類。2027-01-02 河原さん。台帳 G-183）
HANDOVER_PREVIOUS = """MATCH (p:Person)-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $clientId})
WHERE r.rank = $rank AND r.until IS NULL
RETURN p.personId AS id ORDER BY id"""


def _held_change(proposal):
    """交代の案が、既にある記録を根拠にする形（changes の Handover に evidenceRecordId）なら、その変更。そうでなければ None。"""
    changes = proposal.get("changes") if isinstance(proposal, dict) else None
    if not intake.is_handover(proposal) or len(changes) != 1 or not isinstance(changes[0], dict) or "evidenceRecordId" not in changes[0]:
        return None
    return changes[0]


def held_handover(driver, client_id, proposal):
    """既にある記録を根拠にする交代の案（出し直し。2027-01-02 河原さん。台帳 G-184）の、その記録を読む。
    返り値 ({"recordId", "quote", "certainty"} か None, 止める理由)。その形の案でない・ID の形が違うときは (None, None)
    （形の誤りは、入口の点検が言う）。条件は relations のときと同じ：この本人の有効な記録、補足メモの一行だけ、推測でない、
    他の機関の書面でない。理由の文に、引用・記録の文を入れない（ID だけ）。同じことを、ゲートも書く前に見る（write._check_handover）。"""
    change = _held_change(proposal)
    rid = change.get("evidenceRecordId") if change else None
    if not ids.is_valid_id(rid, "REC"):
        return None, None
    where = "changes 1"
    records, _, _ = driver.execute_query(HELD_RELATION, {"id": rid, "clientId": client_id}, database_="neo4j")
    row = records[0] if records else None
    if row and row["status"] == "Pending" and row["mine"]:
        return None, ["%s: 根拠の記録 %s は未確定。先にその記録を承認するか、差し戻す（承認した後に、同じ案を出し直す。差し戻した後は、"
                      "補足メモの一行を原文にして出し直す）。何も書いていない" % (where, rid)]
    if not row or row["status"] != "Active" or not row["mine"]:
        return None, ["%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・差し戻し済み・取り消し済み・ほかの本人の記録）。"
                      "補足メモの一行を原文にして、新しい記録として出す。何も書いていない" % (where, rid)]
    if not isinstance(row["quote"], str) or intake.handover_of(row["quote"]) is None:
        return None, ["%s: %s。職員に、補足メモの一行を原文にして出し直してもらう。何も書いていない" % (where, intake.HANDOVER_HELD_MEMO % rid)]
    if row["certainty"] == "Inference":
        return None, ["%s: 根拠の記録 %s が推測（見立て）。交代は、希望や推測では書かない。何も書いていない" % (where, rid)]
    if row["provided"]:
        return None, ["%s: 根拠の記録 %s が他の機関の書面の記録。キーパーソンを決めるのは自分の事業所。自分の記録（補足メモ）で出す。"
                      "何も書いていない" % (where, rid)]
    return {"recordId": rid, "quote": row["quote"], "certainty": row["certainty"]}, None


def _handover_memo(proposal, held=None):
    changes = proposal.get("changes") if isinstance(proposal, dict) else None
    if not intake.is_handover(proposal) or len(changes) != 1 or not isinstance(changes[0], dict):
        return None
    if "evidenceRecordId" in changes[0]:   # 既にある記録を根拠にする：補足メモは、受付が読んだその記録の引用
        return intake.handover_of(held["quote"]) if held and held.get("recordId") == changes[0]["evidenceRecordId"] else None
    return intake.handover_of(changes[0]["quote"]) if isinstance(changes[0].get("quote"), str) else None


def handover_needs_choice(proposal, driver=None, code=None):
    """交代の案で、次の人が既にいる人（職員が窓で選ぶ）か。新しい人（successor・newPeople）と、終わりだけの案は、選ばない。
    既にある記録を根拠にする案は、補足メモがその記録にあるので、driver と code を渡したときだけ読んで決める（読めなければ偽）。"""
    held = None
    if _held_change(proposal) and driver is not None:
        records, _, _ = driver.execute_query(CLIENT_OF, {"code": code}, database_="neo4j")
        held = held_handover(driver, records[0]["id"], proposal)[0] if records else None
    h = _handover_memo(proposal, held)
    return bool(h and h["form"] != "End" and proposal["changes"][0].get("successor") is None and not proposal.get("newPeople"))


TWIN_HEAD = "二重登録："
TWIN_RECORD = re.compile(r"既にある記録 (REC-[0-9A-Z]{26}) と同じ内容")


def twin_guidance(proposal, errors):
    """交代の案が、同じ補足メモの記録（二重登録）で止まったときの案内（出し直しの道。台帳 G-184）。ほかの案・ほかの理由には足さない。"""
    if not intake.is_handover(proposal):
        return []
    found = sorted({m.group(1) for e in errors or [] if isinstance(e, str) and e.startswith(TWIN_HEAD) for m in [TWIN_RECORD.search(e)] if m})
    return ["交代の案の出し直し：同じ補足メモの記録が既にある（%s）。その記録が有効なら、原文を空にし、changes の Handover に quote の代わりに "
            "evidenceRecordId でその記録を書いて出し直す（facts は書かない）。未確定なら、先にその記録を承認するか、差し戻す" % "・".join(found)] \
        if found else []


def handover_previous(driver, client_id, proposal, held=None):
    """交代の案の前の人を、補足メモの順位で読む。返り値 (previous, 止める理由)。交代の案でない・補足メモを読めないときは (None, None)
    （書き方の誤りは、入口の点検が言う）。0 本・2 本以上なら止める。理由の文に、人の ID・名前・続柄の語を入れない。"""
    h = _handover_memo(proposal, held)
    if not h or h["rank"] < 1:
        return None, None
    records, _, _ = driver.execute_query(HANDOVER_PREVIOUS, {"clientId": client_id, "kind": "KeyPerson", "rank": h["rank"]}, database_="neo4j")
    if len(records) != 1:
        return None, ["changes 1: 順位 %d の今のキーパーソン（有効で、終わりの日が空の続柄）が一本に決まらない（%d 本）。何も書いていない。"
                      "職員に、今のキーパーソンと順位を照会口で確かめてもらう（順位が違えば、補足メモを書き直してもらう）" % (h["rank"], len(records))]
    return {"personId": records[0]["id"]}, None


def _choices(resource_driver, proposal, made_ids, staff_id, code, now, store):
    """orgName のある関わりごとに、候補の数と候補の印を返す。候補の中身は返さない（職員が、受付の出す窓で見て選ぶ）。"""
    out = []
    for n, inv in enumerate(proposal.get("involvements") or [], start=1):
        name = inv.get("orgName")
        if not name:
            continue
        involvement_id = made_ids.get("involvement-%d" % n)
        try:
            found = org_candidates.for_involvement(resource_driver, name)
            item = org_link.issue(staff_id, code, involvement_id, name, found, now, store)
            if not found["candidates"]:
                item["note"] = "候補が無い。関わりは機関未確定のまま入っている"
        except Exception as e:  # 書いた後なので、候補を引けなくても止めない（書いたことを隠さない）
            item = {"involvementId": involvement_id, "orgName": name, "candidateCount": 0, "truncated": False, "choiceToken": None,
                    "validSeconds": 0,
                    "note": "候補を引けなかった（資源の側：%s）。関わりは機関未確定のまま入っている" % type(e).__name__}
        out.append(item)
    return out


def submit(driver, staff_id, code, original, proposal, resource_driver=None, now=time.time, store=None):
    """返り値：通れば {"ok": True, "pending", "counts", "ids", "warnings"}、止まれば {"ok": False, "stage", "errors", "warnings"}。
    stage は input（案の形・本人の指定）・intake（入口の点検）・gate（ゲート）のどれか。"""
    if not isinstance(proposal, dict):
        return _stop("input", ["案は JSON のオブジェクト"])
    if proposal.get("documentKind") != "OwnCaseRecord":
        return _stop("input", ["ここは自分の記録（OwnCaseRecord）だけを受ける。書面は、書き込み受付で提供元を職員が選ぶ手順で出す"])
    if "relations" in proposal:  # 既にいる人に続柄を足す案は、職員が窓で人を選ぶ（nest/gate/person_choice.py。台帳 G-182）
        return _stop("input", ["既にいる人に続柄を足す案（relations）は、書き込み受付（submit_proposal → choose_person）で、職員が窓で人を選んで出す"])
    records, _, _ = driver.execute_query(CLIENT_OF, {"code": code}, database_="neo4j")
    if not records:
        return _stop("input", ["仮名 %s の本人がいない" % code])
    client_id = records[0]["id"]
    written = proposal.get("clientId")
    if ids.is_valid_id(written, "CLI") and written != client_id:
        return _stop("input", ["案の clientId が仮名 %s の本人と違う" % code])
    proposal = dict(proposal, clientId=client_id)
    certainty, stopped = held_relation_state(driver, client_id, proposal)  # 続柄・関わりを、既にある記録を根拠に足す形（台帳 G-182）
    if stopped:
        return _stop("intake", stopped)
    memo, stopped = held_handover(driver, client_id, proposal)   # 交代の案を、承認済みの補足メモの記録を根拠に出し直す形（台帳 G-184）
    if stopped:
        return _stop("intake", stopped)
    if handover_needs_choice(proposal, driver, code):   # 交代の次の人が既にいる人：職員が窓で選ぶ（nest/gate/person_choice.py。台帳 G-183）
        return _stop("input", ["交代の次の人が既にいる人の案は、書き込み受付（submit_proposal → choose_person）で、職員が窓で人を選んで出す"])
    previous, stopped = handover_previous(driver, client_id, proposal, memo)
    if stopped:
        return _stop("intake", stopped)
    checked = intake.check(proposal, original, staff_id, "req-proposal-" + uuid.uuid4().hex, held_certainty=certainty, previous=previous,
                           held_handover=memo)
    if not checked["ok"]:
        return _stop("intake", checked["errors"], checked["warnings"])
    warnings = list(checked["warnings"])
    stopped = held_evidence_errors(driver, client_id, checked.get("changes"), warnings)
    stopped += held_fact_errors(driver, client_id, checked.get("heldFacts"))
    if stopped:
        return _stop("intake", stopped, warnings)
    held = same_document_count(driver, client_id, original) if original.strip() else 0
    if held:  # 自分の記録は止めない（同じ原文から後で事実を足すことがある）。注意だけ出す
        warnings.append("同じ原文から、すでに %d 件の記録が入っている（未確定・有効）。同じ事実を二度入れていないかを、職員が一覧で確かめる" % held)
    out = gw.submit(checked["request"], driver)
    if not out["ok"]:
        return _stop("gate", out["errors"] + twin_guidance(proposal, out["errors"]), warnings)
    warnings += out.get("warnings") or []  # ゲートの注意（差し戻した記録と同じ内容など。台帳 G-145）
    made = [n for n in checked["request"]["nodes"] if n["origin"] == "AiExtracted"]
    return {"ok": True, "pending": len(made), "counts": dict(Counter(n["label"] for n in made)),
            "ids": out.get("ids", {}), "warnings": warnings, "handover": intake.is_handover(proposal),
            "orgChoices": _choices(resource_driver, proposal, out.get("ids", {}), staff_id, code, now,
                                   org_link.STORE if store is None else store)}
