"""ゲートの書き込み（N-20。ADR-001 D5・D6・D8）。個人の側への書き込みは、ここ（と bootstrap・承認）だけを通す。

流れ：
  1. validate() で検証する。誤りがあれば DB に触れない
  2. ID・Client の displayCode を発番し、共通の項目（registeredAt・status・origin）と Record の sourceHash を付ける。
     AI 由来は Pending（validate が決めた status を使う）
  3. 一つのトランザクションで、前提（職員が Active、職員を登録するなら Administrator、既にあるノード、
     sourceHash の重複）を確かめてから書く。前提が崩れていたら何も書かずに戻す
  4. 書いたノードとリレーションごとに AuditLog を作り、AUDIT_FOR（対象）と ACTED_BY（職員）でつなぐ

変更の案（ChangeProposal。正典 v0.16。台帳 G-167）は、未確定で書くだけで、対象の禁忌・推奨ケアは変えない（変えるのは承認）。
書く前に、対象・同じ対象の未確定の案・根拠の記録・終わりの日の出どころを、同じトランザクションの中で確かめる（_check_changes）。
書き込みの問い合わせは CREATE だけ。既にあるノードの項目を書き換えない。似たものを自動でまとめない（D5）。
禁忌などの事実と聞いた記録：
  - 依頼の中で作った事実と記録は、依頼の中で EVIDENCED_BY で結べる（linkedBy・at はゲートが付ける）
  - 既にある事実に根拠を結ぶのは人の指定だけ。依頼の中では結ばず、link_evidence で結ぶ（D5）
  - 新しい事実は、既にある有効な記録を根拠にできる（承認済みの記録に、書き漏らした事実を後から足す。台帳 G-173。
    AI 由来のときは、記録がその本人の有効な記録か・推測だけの禁忌でないか・二重の登録でないかを、書く前に確かめる）
  - 既にある事実と食い違う話は、新しい記録から CONTRADICTS を足して保留する。事実のほうは変えない（raisedAt はゲートが付ける）
手本：tsunagu-net の tsunagu/gate/write.py（読むだけ）。
"""
import hashlib
import json
import secrets
import threading
import unicodedata
from datetime import date, datetime, timedelta, timezone

from nest import area_code, ids, semantics
from nest.gate import intake
from nest.gate import validate as gv

HASHED = ("kind", "aboutDate", "heardOn", "text", "quote", "certainty", "informantKind",
          "documentHash", "providerCertainty", "receivedOn")
ACTION = {"CONTRADICTS": "RaiseContradiction", "EVIDENCED_BY": "LinkEvidence"}
DISPLAY_CODE_LENGTH = 6
AUDIT_QUERY = ("MATCH (t:%s {%s: $id}) MATCH (s:Staff {staffId: $actor}) "
               "CREATE (a:AuditLog) SET a = $props CREATE (a)-[:AUDIT_FOR]->(t), (a)-[:ACTED_BY]->(s)")


# 二重登録の比べる相手は、未確定と有効の記録だけ（2026-12-31 河原さん。台帳 G-145）。絞るのは、この一か所だけ。
# 無効の記録と同じ内容は、止めずに注意を出す。「差し戻した」と書くのは、AuditLog の Reject がある記録だけ（失効と取り違えない）
COMPARED = ("Pending", "Active")
SAME_CONTENT = """MATCH (r:Record) WHERE r.sourceHash IN $hashes
OPTIONAL MATCH (a:AuditLog {action: 'Reject'})-[:AUDIT_FOR]->(r)
RETURN r.sourceHash AS h, r.recordId AS id, r.status AS status, a.at AS at, a.reason IS NOT NULL AS hasReason ORDER BY id, at"""
# 新しい記録と同じ内容で、前に差し戻した記録（ID・日時・理由の文）。読むだけ。理由の文は、承認する人が端末で見る（show と承認の出力）。
# 受付（nest-gate）の返事には載せない（2026-12-31 河原さん。台帳 G-146）
REJECTED_TWINS = """MATCH (n:Record {recordId: $id})
MATCH (old:Record {sourceHash: n.sourceHash}) WHERE old <> n
MATCH (a:AuditLog {action: 'Reject'})-[:AUDIT_FOR]->(old)
RETURN old.recordId AS id, a.at AS at, a.reason AS reason ORDER BY at, id"""


def rejected_twins(tx, record_id):
    return [{"id": r["id"], "at": r["at"], "reason": r["reason"]} for r in tx.run(REJECTED_TWINS, id=record_id)]


def _day(at):
    """AuditLog の日時を、この Mac の時刻の日付にする。"""
    native = at.to_native() if hasattr(at, "to_native") else at
    if getattr(native, "tzinfo", None) is not None:
        native = native.astimezone()
    return native.date().isoformat() if hasattr(native, "date") else str(native)[:10]


day = _day


def _inactive_twin(row):
    if row["at"] is None:  # 差し戻しの記録が無い（失効など）
        return ("無効の記録 %s と同じ内容。未確定で入れた。無効になった理由と、入れ直してよいかを、職員が確かめる" % row["id"])
    return ("差し戻した記録 %s（差し戻した日 %s、%s）と同じ内容。未確定で入れた。理由は承認する人が端末で見る"
            "（uv run python scripts/review_proposals.py show --id に、新しい記録の ID）"
            % (row["id"], _day(row["at"]), "理由の記入あり" if row["hasReason"] else "理由の記入なし"))


class Rejected(Exception):
    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def new_display_code():
    """表示用の仮名。乱数で作り、名前・生年月日・連番から作らない（D8。連番は実名を引き出す手がかりになる）。"""
    return "C-" + "".join(secrets.choice(ids.DISPLAY_ALPHABET) for _ in range(DISPLAY_CODE_LENGTH))


def key_of(label):
    return gv.EXTERNAL_ID_PROP.get(label) or gv.canon.load(gv.SCHEMA)["personal"]["nodes"][label]["unique"][0]


def source_hash(props, links):
    """Record の二重登録を見分けるハッシュ。内容（HASHED）と、ID が決まっている相手（種類, 向き, label, id）から作る。
    NFC に正規化してから SHA-256 を取る。保存する本文の形は変えない。"""
    payload = {"properties": {k: props.get(k) for k in HASHED}, "links": sorted(list(l) for l in links)}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=lambda v: v.isoformat())
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()


def audit_props(new_id, now, action, target_label, target_id, request_id, origin):
    return {"auditId": new_id("AUD"), "at": now, "action": action, "targetLabel": target_label, "targetId": target_id,
            "requestId": request_id, "registeredAt": now, "status": "Active", "origin": origin}


def build_plan(rep, req, now, new_id, new_code):
    """検証済みの依頼から、書く内容を決める。DB に触れない。"""
    errors = []
    actor = req.get("actorStaffId")
    if not ids.is_valid_id(actor, "STF"):
        errors.append("actorStaffId %r は職員の ID（STF-…）でなければならない" % (actor,))

    ref_ids, origins, nodes = {}, {}, []
    for node in rep["nodes"]:
        label, props = node["label"], dict(node["properties"])
        key = key_of(label)
        if label in gv.EXTERNAL_ID_PROP:
            props["linkedAt"] = now
        else:
            props[key] = new_id(ids.LABEL_PREFIX[label])
        if label == "Client":
            props["displayCode"] = new_code()
        if label == "Residence":  # 区はゲートが手元の表で住所から出す（N-24a）。依頼の値が食い違えば止める
            derived = area_code.from_address(props.get("address"))
            if props.get("areaCode", derived) != derived:
                errors.append("%s: areaCode %r が住所から出した値（%r）と違う" % (node["ref"], props["areaCode"], derived or "一致なし"))
            props.pop("areaCode", None)
            if derived:
                props["areaCode"] = derived
        props.update(registeredAt=now, origin=node["origin"], status=node["status"])
        if label == "Staff" and node["origin"] != "Human":
            errors.append("職員は人が登録する（origin は Human。%s は %s）" % (node["ref"], node["origin"]))
        ref_ids[node["ref"]] = props[key]
        origins[node["ref"]] = node["origin"]
        nodes.append({"ref": node["ref"], "label": label, "key": key, "props": props})

    labels = {n["ref"]: n["label"] for n in nodes}
    known = {n["ref"] for n in nodes if n["label"] in gv.EXTERNAL_ID_PROP}

    def end(value):
        if isinstance(value, dict):
            return value["label"], key_of(value["label"]), value["id"]
        return labels[value], key_of(labels[value]), ref_ids[value]

    rels, existing = [], set()
    for rel in rep["relationships"]:
        if rel["type"] == "EVIDENCED_BY" and isinstance(rel["from"], dict):
            errors.append("既にある %s %s に根拠を結ぶのは人の指定だけ。依頼の中では結ばない（link_evidence で結ぶ。D5）"
                          % (rel["from"]["label"], rel["from"]["id"]))
            continue
        a, b = end(rel["from"]), end(rel["to"])
        for side in (rel["from"], rel["to"]):
            if isinstance(side, dict):
                existing.add((side["label"], side["id"]))
        origin = rel.get("origin") or next((origins[s] for s in (rel["from"], rel["to"]) if not isinstance(s, dict)), "Human")
        props = dict(rel["properties"])
        if rel["type"] == "EVIDENCED_BY":
            props.update(linkedBy=actor, at=now)
        if rel["type"] == "CONTRADICTS":
            props["raisedAt"] = now
        if rel["type"] == "RELATED_TO" and "evidenceRecordIds" in props:  # 同じ依頼の記録の名札を発番した ID に置き換える（正典 v0.14 §4.3）
            props["evidenceRecordIds"] = [ref_ids[r] if labels.get(r) == "Record" else r for r in props["evidenceRecordIds"]]
        rels.append({"type": rel["type"], "from": a, "to": b, "props": props, "origin": origin})

    for n in nodes:  # 交代の案の次の人が、同じ依頼で作る人のとき：案の中身の名札を、発番した ID に置き換える（正典 v0.18 §7）
        if n["label"] == "ChangeProposal" and n["props"].get("kind") == "Handover":
            found = gv.handover_payload_of(n["props"].get("payload"), set(ref_ids))
            if found and found.get("successorPersonId") in ref_ids:
                n["props"]["payload"] = gv.handover_payload_text(dict(found, successorPersonId=ref_ids[found["successorPersonId"]]))

    hashes = {}
    for n in nodes:
        if n["label"] != "Record":
            continue
        links = []
        for rel in rep["relationships"]:
            for mine, other, side in (("from", "to", "to"), ("to", "from", "from")):
                o = rel[other]
                if rel[mine] == n["ref"] and (isinstance(o, dict) or o in known):
                    lbl, _, oid = end(o)
                    links.append((rel["type"], side, lbl, oid))
        h = source_hash(n["props"], links)
        if h in hashes:
            errors.append("二重登録：依頼の中の記録 %s と %s が同じ内容（sourceHash %s…）" % (hashes[h], n["ref"], h[:12]))
        hashes[h] = n["ref"]
        n["props"]["sourceHash"] = h

    # ノードの監査はそのノードを指す。リレーションには ID が無いので、targetLabel に種類を、targetId と AUDIT_FOR に始点を置く
    targets = [(n["ref"], n["label"], n["key"], n["props"][n["key"]], n["label"], n["props"]["origin"]) for n in nodes]
    targets += [(None, r["from"][0], r["from"][1], r["from"][2], r["type"], r["origin"]) for r in rels]
    audits = [{"ref": ref, "label": label, "key": key, "id": tid, "actor": actor,
               "props": audit_props(new_id, now, ACTION.get(tlabel, "Create"), tlabel, tid, req.get("requestId"), origin)}
              for ref, label, key, tid, tlabel, origin in targets]
    return {"errors": errors, "actor": actor, "nodes": nodes, "relationships": rels, "existing": sorted(existing),
            "hashes": hashes, "audits": audits, "ids": ref_ids, "today": semantics.today(now)}


def actor_role(tx, staff_id, errors):
    """書く・決める職員が Active でいることを確かめ、役割を返す。だめなら errors に足して None を返す。"""
    rows = list(tx.run("MATCH (s:Staff {staffId: $id}) RETURN s.status AS status, s.role AS role", id=staff_id))
    if not rows or rows[0]["status"] != "Active":
        errors.append("職員 %s が無いか、Active でない（%s）" % (staff_id, rows[0]["status"] if rows else "無い"))
        return None
    return rows[0]["role"]


def exists(tx, label, oid):
    return list(tx.run("MATCH (n:%s {%s: $id}) RETURN count(n) AS n" % (label, key_of(label)), id=oid))[0]["n"] == 1


# 順位の重なり（2027-01-02 河原さん。計画の 14 の直し 7。台帳 G-180）：同じ本人・同じ順位で、期間の重なる有効か未確定のキーパーソン。
# 期間で見る（終わりの日が、新しい線の始まりより前の人とは重ならない。始まりの日の無い新しい線は、今日から）
RANK_TAKEN = """MATCH (p:Person)-[r:RELATED_TO {kind: 'KeyPerson'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND r.status IN ['Active', 'Pending'] AND ($skip IS NULL OR p.personId <> $skip)
  AND (r.until IS NULL OR r.until >= date($from))
  AND ($until IS NULL OR r.since IS NULL OR r.since <= date($until))
RETURN count(r) AS n"""


def handovers(plan):
    """依頼の中の交代の案：{(次の人の ID, 本人の ID, 順位): 前の人の ID}"""
    out = {}
    for node in plan["nodes"]:
        if node["label"] != "ChangeProposal" or node["props"].get("kind") != "Handover":
            continue
        found = gv.handover_payload_of(node["props"].get("payload"))
        cid = node["props"][node["key"]]
        client = next((r["to"][2] for r in plan["relationships"] if r["type"] == "ABOUT" and r["from"][2] == cid), None)
        if found and found.get("successorPersonId"):
            out[(found["successorPersonId"], client, found["rank"])] = node["props"]["targetId"]
    return out


def _check_ranks(tx, plan, errors):
    """未確定で入るキーパーソン（AI が出した案）の順位が、期間の重なる人と重ならないか。職員が直接書く有効な線は見ない
    （重なりは data-quality-agent の照会 7 が知らせる）。"""
    seen = set()
    ending = handovers(plan)   # 交代の次の人：前の人の線（終わる線）は、重なりに数えない
    for r in plan["relationships"]:
        props = r["props"]
        if r["type"] != "RELATED_TO" or props.get("kind") != "KeyPerson" or props.get("status") != "Pending":
            continue
        client, rank = r["to"][2], props.get("rank")
        skip = ending.get((r["from"][2], client, rank))
        start = semantics.iso_day(props.get("since")) or plan["today"].isoformat()
        until = semantics.iso_day(props.get("until"))
        found = list(tx.run(RANK_TAKEN, client=client, rank=rank, skip=skip, **{"from": start, "until": until}))
        taken = found[0]["n"] if found else 0
        if taken or (client, rank) in seen:
            errors.append("キーパーソンの順位 %s は、期間の重なる人が既にいる（有効か未確定。%d 人）。何も書いていない。職員に確かめる："
                          "前の人と代わるのなら交代の案で出す。並ぶのなら、別の順位を職員に決めてもらう（Claude が番号を決めない）"
                          % (rank, taken or 1))
        seen.add((client, rank))


# 既にいる人に足す続柄の前提（2027-01-02 河原さん。台帳 G-182）。既にある記録を根拠にするときは、その記録が有効で、この本人のもの。
# キーパーソンの根拠にできるのは、補足メモの一行だけの記録（推測でなく、他の機関の書面でない）。理由の文に、記録の引用を入れない
RELATION_RECORD_NOW = """MATCH (r:Record {recordId: $id})
OPTIONAL MATCH (r)-[:ABOUT]->(c:Client {clientId: $client})
RETURN r.status AS status, r.certainty AS certainty, r.quote AS quote, c IS NOT NULL AS mine,
       EXISTS { (r)-[:PROVIDED_BY]->(:Organization) } AS provided"""
SAME_RELATION = """MATCH (:Person {personId: $person})-[r:RELATED_TO]->(:Client {clientId: $client})
WHERE r.kind = $kind AND r.status IN ['Active', 'Pending'] AND (r.until IS NULL OR r.until >= date($today))
RETURN count(r) AS n"""


def _check_relation_records(tx, plan, errors):
    """未確定で入る続柄（AI が出した案）ごとに、書く前の前提を確かめる。既にある記録を根拠にする線は、その記録を読む
    （新しい人の続柄も、既にいる人に足す続柄も）。同じ種類の続柄が既にあるかは、既にいる人のときだけ見る。"""
    made = {n["props"][n["key"]] for n in plan["nodes"] if n["label"] == "Record"}
    new_people = {n["props"][n["key"]] for n in plan["nodes"] if n["label"] == "Person"}
    for r in plan["relationships"]:
        props = r["props"]
        if r["type"] != "RELATED_TO" or r.get("origin") != "AiExtracted" or props.get("status") != "Pending":
            continue
        person, client, kind = r["from"][2], r["to"][2], props.get("kind")
        handed = (person, client, props.get("rank")) in handovers(plan)   # 交代の次の人の線：根拠の記録は、交代の点検が読む
        for rid in props.get("evidenceRecordIds") or []:
            if rid in made or handed:
                continue
            rows = list(tx.run(RELATION_RECORD_NOW, id=rid, client=client))
            row = rows[0] if rows else None
            if row is None or row["status"] != "Active" or not row["mine"]:
                errors.append("続柄の根拠の記録 %s は、この本人の有効な記録でない（未確定なら先に承認する。取り消し・差し戻し済みなら、"
                              "原文から出し直す）。何も書いていない" % rid)
                continue
            if kind != "KeyPerson":
                continue
            from nest.gate import intake
            memo = intake.memo_of(row["quote"])
            if memo is None or memo[1] != props.get("rank"):
                errors.append("キーパーソンの根拠にできるのは、補足メモの一行だけの記録（%s。順位は案と同じ数）。記録 %s は、そうでない。"
                              "何も書いていない。職員に、補足メモの一行を原文にして出し直してもらう" % (intake.MEMO_FORM, rid))
            elif row["certainty"] == "Inference":
                errors.append("キーパーソンの根拠の記録 %s が推測（見立て）。キーパーソンは、希望や推測では書かない。何も書いていない" % rid)
            elif row["provided"]:
                errors.append("キーパーソンの根拠の記録 %s が他の機関の書面の記録。キーパーソンを決めるのは自分の事業所。何も書いていない" % rid)
        if person in new_people or handed:
            continue   # 交代の次の人には当てない（2 番目の人が 1 番目になる、一度終わった人が戻る。台帳 G-183）
        found = list(tx.run(SAME_RELATION, person=person, client=client, kind=kind, today=plan["today"].isoformat()))
        if found and found[0]["n"]:
            errors.append("選んだ人には、この本人への同じ種類の続柄が既にある（有効か未確定。%d 本）。何も書いていない。"
                          "未確定の一覧と、その人の続柄を確かめる" % found[0]["n"])


# 関わりを、既にある記録を根拠に後から足す形（2027-01-02 河原さん。台帳 G-182）。同じ記録を根拠にする同じ種類の関わりは、注意で通す
# （関わりは機関の名前を持たないので、同じ機関かどうかをゲートは見分けられない。一つの記録に、同じ種類の機関が二つ書かれることがある）
SAME_INVOLVEMENT = """MATCH (i:Involvement)-[:CONCERNS]->(:Client {clientId: $client})
WHERE i.kind = $kind AND i.status IN ['Active', 'Pending'] AND EXISTS { (i)-[:EVIDENCED_BY]->(:Record {recordId: $record}) }
RETURN count(i) AS n"""
NOT_ADDED_LATER = ("Guardianship", "AgencyContract")


def _check_held_involvements(tx, plan, errors, warnings):
    """AI 由来の新しい関わりが、既にある記録を根拠にするときの前提。理由・注意の文に、引用・機関の名前を入れない（ID だけ）。"""
    made = {n["props"][n["key"]] for n in plan["nodes"] if n["label"] == "Record"}
    for node in plan["nodes"]:
        props = node["props"]
        if node["label"] != "Involvement" or props.get("origin") != "AiExtracted":
            continue
        fid = props[node["key"]]
        held = [r["to"][2] for r in plan["relationships"] if r["type"] == "EVIDENCED_BY" and r["from"][2] == fid and r["to"][2] not in made]
        if not held:
            continue
        where = "関わり %s" % node["ref"]
        clients = [r["to"][2] for r in plan["relationships"] if r["type"] == "CONCERNS" and r["from"][2] == fid and r["to"][0] == "Client"]
        if not clients:
            errors.append("%s: 本人以外の人の関わりは、既にある記録を根拠に後から足せない（どの本人の記録かを照らせない）。何も書いていない" % where)
            continue
        if props.get("kind") in NOT_ADDED_LATER:
            errors.append("%s: 後見（任意後見を含む）・任意代理の関わりは、既にある記録を根拠に後から足せない。何も書いていない。"
                          "原文を添えて、新しい記録として出す" % where)
            continue
        for rid in held:
            got = list(tx.run(EVIDENCE_NOW, id=rid, client=clients[0]))
            if not got or got[0]["status"] != "Active" or not got[0]["mine"]:
                errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・未確定・差し戻し済み・取り消し済み・ほかの本人の記録）。"
                              "何も書いていない" % (where, rid))
                continue
            same = list(tx.run(SAME_INVOLVEMENT, client=clients[0], kind=props.get("kind"), record=rid))
            if same and same[0]["n"]:
                warnings.append("%s: 同じ記録 %s を根拠に、同じ種類の関わりが既にある（未確定か有効。%d 件）。同じ機関を二度入れていないかを、"
                                "職員が承認の前に確かめる" % (where, rid, same[0]["n"]))


def _apply(tx, plan):
    errors = []
    role = actor_role(tx, plan["actor"], errors)
    if role and role != "Administrator" and any(n["label"] == "Staff" for n in plan["nodes"]):
        errors.append("職員を登録できるのは Administrator だけ（%s は %s）" % (plan["actor"], role))
    if role and role != "Administrator" and any(n["label"] == "RetentionDecision" for n in plan["nodes"]):
        errors.append("保存の判断を書けるのは Administrator だけ（%s は %s。N-32）" % (plan["actor"], role))
    for label, oid in plan["existing"]:
        if not exists(tx, label, oid):
            errors.append("既にあるはずの %s %s が無い" % (label, oid))
    skip = {n["ref"] for n in plan["nodes"] if n["label"] in gv.EXTERNAL_ID_PROP and exists(tx, n["label"], n["props"][n["key"]])}
    warnings = []
    if plan["hashes"]:
        seen = set()
        for row in tx.run(SAME_CONTENT, hashes=sorted(plan["hashes"])):
            if row["status"] in COMPARED:
                errors.append("二重登録：依頼の記録 %s は既にある記録 %s と同じ内容（sourceHash %s…）"
                              % (plan["hashes"][row["h"]], row["id"], row["h"][:12]))
            elif row["id"] not in seen:
                seen.add(row["id"])
                warnings.append(_inactive_twin(row))
    _check_changes(tx, plan, errors, warnings)
    _check_held_facts(tx, plan, errors, warnings)
    _check_ranks(tx, plan, errors)
    _check_relation_records(tx, plan, errors)
    _check_held_involvements(tx, plan, errors, warnings)
    if errors:
        raise Rejected(errors)
    for node in plan["nodes"]:
        if node["ref"] not in skip:
            tx.run("CREATE (n:%s) SET n = $props" % node["label"], props=node["props"])
    for rel in plan["relationships"]:
        _create_rel(tx, rel["type"], rel["from"], rel["to"], rel["props"])
    for row in plan["audits"]:
        if row["ref"] not in skip:
            tx.run(AUDIT_QUERY % (row["label"], row["key"]), id=row["id"], actor=row["actor"], props=row["props"])
    return {"warnings": warnings}


# ---- 変更の案（失効）の前提（正典 v0.16。SEM-EXP-01） ----
CLIENT_TIE = {"NgAction": "MUST_AVOID", "CarePreference": "REQUIRES"}
# 対象の今の様子。対象がその本人のものかは、本人からの線で見る
TARGET_NOW = """MATCH (t:%s {%s: $id})
OPTIONAL MATCH (c:Client {clientId: $client})-[:%s]->(t)
RETURN t.status AS status, toString(t.validTo) AS validTo, toString(t.validFrom) AS validFrom, c IS NOT NULL AS mine"""
PENDING_CHANGES = """MATCH (p:ChangeProposal {status: 'Pending'})-[:TARGETS]->(t:%s {%s: $id})
WHERE p.kind = $kind
RETURN p.changeProposalId AS id ORDER BY id"""
# 取り消しの案の対象の今の様子（正典 v0.17。SEM-WDR-01）。対象がその本人のものかは、本人との線で見る。
# 対象が失効の案のときは、その種類と、失効の案の対象（禁忌・推奨ケア）の状態も読む
WITHDRAW_MINE = {"NgAction": "(c:Client {clientId: $client})-[:MUST_AVOID]->(t)", "CarePreference": "(c:Client {clientId: $client})-[:REQUIRES]->(t)",
                 "Record": "(t)-[:ABOUT]->(c:Client {clientId: $client})", "ChangeProposal": "(t)-[:ABOUT]->(c:Client {clientId: $client})"}
WITHDRAW_TARGET_NOW = """MATCH (t:%s {%s: $id})
OPTIONAL MATCH %s
OPTIONAL MATCH (t)-[:TARGETS]->(s)
RETURN t.status AS status, c IS NOT NULL AS mine, t.kind AS kind, s.status AS subjectStatus"""


def _check_withdraw(tx, where, label, target, client, errors):
    """取り消しの案の前提。一緒に外れるものは、承認のときに数える（approve.withdraw_plan）。ここは対象だけを見る。"""
    what = gv.WITHDRAW_TARGETS[label]
    rows = list(tx.run(WITHDRAW_TARGET_NOW % (label, key_of(label), WITHDRAW_MINE[label]), id=target, client=client))
    now = rows[0] if rows else None
    if not now or not now["mine"]:
        errors.append("%s: 対象 %s は、この本人の%sでない（無いか、ほかの本人のもの）" % (where, target, gv.withdraw_not_mine(label)))
    elif label == "ChangeProposal" and now["kind"] not in ("Expire", "Handover"):
        errors.append("%s: 対象 %s は失効の案でも交代の案でもない。取り消せる変更の案は、承認済みの失効の案と交代の案だけ" % (where, target))
    elif now["status"] == "Pending":
        errors.append("%s: 対象 %s は未確定。未確定のものは、取り消しではなく差し戻しで扱う" % (where, target))
    elif now["status"] != "Active":
        errors.append("%s: 対象 %s は有効でない（%s）。取り消せるのは、有効なものだけ" % (where, target, now["status"]))
    elif label == "ChangeProposal" and now["kind"] == "Expire" and now["subjectStatus"] != "Active":
        errors.append("%s: 失効の案 %s の対象（禁忌・推奨ケア）が有効でない。対象が取り消された後の失効の案は、取り消せない" % (where, target))
    else:
        older = [r["id"] for r in tx.run(PENDING_CHANGES % (label, key_of(label)), id=target, kind="Withdraw")]
        if older:
            errors.append("%s: 対象 %s には、未確定の取り消しの案が既にある（%s）。先にある案を承認するか差し戻す"
                          % (where, target, "・".join(older)))
EVIDENCE_NOW = """MATCH (r:Record {recordId: $id})
OPTIONAL MATCH (r)-[:ABOUT]->(c:Client {clientId: $client})
RETURN r.status AS status, r.certainty AS certainty, r.quote AS quote, toString(r.heardOn) AS heardOn,
       toString(r.aboutDate) AS aboutDate, c IS NOT NULL AS mine"""


# ---- 交代の案の前提（正典 v0.18 §7。SEM-HND-01。2027-01-02 河原さん。台帳 G-183） ----
# 前の人の、終える線。順位で決まる一本（有効・until が空・この本人）。0 本・2 本以上は止める
PREVIOUS_LINES = """MATCH (:Person {personId: $person})-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND r.until IS NULL
RETURN toString(r.since) AS since"""
# 同じ人・同じ本人を指す、未確定の交代・終わりの案（順位は中身を読んで比べる）
PENDING_HANDOVERS = """MATCH (p:ChangeProposal {kind: 'Handover', status: 'Pending'})-[:TARGETS]->(:Person {personId: $person})
MATCH (p)-[:ABOUT]->(:Client {clientId: $client})
RETURN p.changeProposalId AS id, p.payload AS payload ORDER BY id"""
SUCCESSOR_NOW = "MATCH (p:Person {personId: $id}) RETURN p.status AS status"


def _check_handover(tx, plan, node, client, errors):
    """交代の案の、書く前の前提。理由の文に、人の名前・続柄・引用を入れない（ID・順位・日付だけ）。"""
    props = node["props"]
    where = "交代の案 %s" % node["ref"]
    found = gv.handover_payload_of(props.get("payload"))
    prev, rank, until = props["targetId"], found["rank"], found["until"]
    lines = list(tx.run(PREVIOUS_LINES, person=prev, client=client, kind=found["kind"], rank=rank))
    if len(lines) != 1:
        errors.append("%s: 前の人 %s の、終える続柄（順位 %d のキーパーソン。有効で、終わりの日が空）が一本に決まらない（%d 本）。"
                      "何も書いていない。今のキーパーソンを照会で確かめる" % (where, prev, rank, len(lines)))
    else:
        start = semantics.iso_day(lines[0]["since"])
        if start and until < start:
            errors.append("%s: 終わりの日 %s が、前の人の続柄の始まりの日（%s）より前。何も書いていない" % (where, until, start))
    older = [r["id"] for r in tx.run(PENDING_HANDOVERS, person=prev, client=client)
             if (gv.handover_payload_of(r["payload"]) or {}).get("rank") == rank]
    if older:
        errors.append("%s: 同じ続柄（前の人 %s・順位 %d）に、未確定の交代・終わりの案が既にある（%s）。何も書いていない。"
                      "先にある案を承認するか差し戻してから、出し直す" % (where, prev, rank, "・".join(older)))
    successor = found.get("successorPersonId")
    cid, records = props[node["key"]], {n["props"][n["key"]] for n in plan["nodes"] if n["label"] == "Record"}
    for rid in [r["to"][2] for r in plan["relationships"] if r["type"] == "EVIDENCED_BY" and r["from"][2] == cid]:
        if rid in records:
            continue   # 同じ依頼の記録は、依頼の検査（validate）が見ている
        # 既にある記録を根拠にする（出し直し。台帳 G-184）。理由の文に、引用を入れない（ID だけ）
        rows = list(tx.run(RELATION_RECORD_NOW, id=rid, client=client))
        row = rows[0] if rows else None
        memo = intake.handover_of(row["quote"]) if row and isinstance(row["quote"], str) else None
        since = (date.fromisoformat(until) + timedelta(days=1)).isoformat() if successor is not None else None
        if row is not None and row["status"] == "Pending" and row["mine"]:
            errors.append("%s: 根拠の記録 %s は未確定。先にその記録を承認するか、差し戻す。何も書いていない" % (where, rid))
        elif row is None or row["status"] != "Active" or not row["mine"]:
            errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（取り消し・差し戻し済みなら、原文から出し直す）。何も書いていない"
                          % (where, rid))
        elif not memo or (memo["rank"], memo["until"], memo["since"]) != (rank, until, since):
            errors.append("%s: 根拠の記録 %s が、補足メモの決まった一行だけの記録（順位と日付は案と同じ）でない。何も書いていない" % (where, rid))
        elif row["certainty"] == "Inference":
            errors.append("%s: 根拠の記録 %s が推測（見立て）。交代は、希望や推測では書かない。何も書いていない" % (where, rid))
        elif row["provided"]:
            errors.append("%s: 根拠の記録 %s が他の機関の書面の記録。キーパーソンを決めるのは自分の事業所。何も書いていない" % (where, rid))
    made = {n["props"][n["key"]] for n in plan["nodes"] if n["label"] == "Person"}
    if successor is not None and successor not in made:
        rows = list(tx.run(SUCCESSOR_NOW, id=successor))
        if not rows or rows[0]["status"] != "Active":
            errors.append("%s: 次の人 %s は、有効な人でない（無い・未確定・差し戻し済み）。何も書いていない。未確定なら、先にその人を承認する"
                          % (where, successor))


def _check_changes(tx, plan, errors, warnings):
    """変更の案ごとに、書く前の前提を確かめる。理由の文に、記録の文・事実の文を入れない（ID と日付だけ）。"""
    made = {n["props"][n["key"]]: n for n in plan["nodes"] if n["label"] == "Record"}
    for node in plan["nodes"]:
        if node["label"] != "ChangeProposal":
            continue
        props, cid = node["props"], node["props"][node["key"]]
        where = "変更の案 %s" % node["ref"]
        label, target = props["targetLabel"], props["targetId"]
        client = next(r["to"][2] for r in plan["relationships"] if r["type"] == "ABOUT" and r["from"][2] == cid)
        if props["kind"] == "Withdraw":
            _check_withdraw(tx, "取り消しの案 %s" % node["ref"], label, target, client, errors)
            continue
        if props["kind"] == "Handover":
            _check_handover(tx, plan, node, client, errors)
            continue
        what = gv.CHANGE_TARGETS[label]
        day = gv.payload_of(props["payload"])["validTo"]
        rows = list(tx.run(TARGET_NOW % (label, key_of(label), CLIENT_TIE[label]), id=target, client=client))
        now = rows[0] if rows else None
        if not now or not now["mine"]:
            errors.append("%s: 対象 %s は、この本人の%sでない（無いか、ほかの本人のもの）" % (where, target, what))
        elif now["status"] != "Active":
            errors.append("%s: 対象 %s は有効でない（%s）。失効にできるのは、有効な%sだけ" % (where, target, now["status"], what))
        else:
            older = [r["id"] for r in tx.run(PENDING_CHANGES % (label, key_of(label)), id=target, kind="Expire")]
            if older:
                errors.append("%s: 対象 %s には、未確定の失効の案が既にある（%s）。先にある案を承認するか差し戻してから、出し直す"
                              % (where, target, "・".join(older)))
            if semantics.iso_day(now["validTo"]) == day:
                errors.append("%s: 対象 %s の今の終わりの日と同じ日（%s）。変わらないので入れない" % (where, target, day))
            start = semantics.iso_day(now["validFrom"])
            if start and day < start:
                errors.append("%s: 終わりの日 %s が、対象 %s の有効の始まり（%s）より前" % (where, day, target, start))
        evidence, bad = [], False
        for rel in plan["relationships"]:
            if rel["type"] != "EVIDENCED_BY" or rel["from"][2] != cid:
                continue
            rid = rel["to"][2]
            if rid in made:  # 同じ依頼の新しい記録（未確定で入る。承認は、根拠の記録が先）
                mine = any(r["type"] == "ABOUT" and r["from"][2] == rid and r["to"][2] == client for r in plan["relationships"])
                if not mine:
                    bad = True
                    errors.append("%s: 根拠にする新しい記録 %s は、同じ本人の記録（ABOUT）でなければならない" % (where, made[rid]["ref"]))
                evidence.append(made[rid]["props"])
                continue
            got = list(tx.run(EVIDENCE_NOW, id=rid, client=client))
            if not got or got[0]["status"] != "Active" or not got[0]["mine"]:
                bad = True
                errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・未確定・差し戻し済み・ほかの本人の記録）。"
                              "有効な記録を根拠にするか、新しい記録を根拠に出し直す" % (where, rid))
            else:
                evidence.append(got[0])
        if bad or not evidence:
            continue
        if all(e.get("certainty") == "Inference" for e in evidence):
            if label == "NgAction":
                errors.append("%s: 根拠が見立て（確度 推測）の記録だけの、禁忌の失効の案は作らない（推測だけで禁忌を外さない）。"
                              "確かめた記録を根拠に出し直す" % where)
            else:
                warnings.append("%s: 根拠が見立て（確度 推測）の記録だけの、推奨ケアの失効の案。承認の前に、今も要らない支え方かを確かめる" % where)
        if not any(intake.date_source(day, e.get("quote"), e.get("heardOn"), e.get("aboutDate")) for e in evidence):
            errors.append("%s: %s" % (where, intake.DATE_GUIDE % day))


# ---- 既にある記録を根拠に、事実だけを足す（2027-01-01 河原さん。台帳 G-144・G-145・G-173。SEM-ADD-01） ----
# 事実の種類 → (本人との線, 「同じ内容」を決める項目, ほかの項目, 呼び名)
HELD_FACTS = {
    "NgAction": ("(c)-[:MUST_AVOID]->(f:NgAction)", ("action",), ("riskLevel", "reason"), "禁忌"),
    "CarePreference": ("(c)-[:REQUIRES]->(f:CarePreference)", ("category", "instruction"), (), "推奨ケア"),
    "Certificate": ("(c)-[:HAS_CERTIFICATE]->(f:Certificate)", ("type",), ("grade", "issuedDate", "nextRenewalDate"), "手帳・受給者証"),
    "Condition": ("(c)-[:HAS_CONDITION]->(f:Condition)", ("name",), ("diagnosisDate",), "特性・診断"),
    "Wish": ("(c)-[:HAS_WISH]->(f:Wish)", ("content",), (), "本人の希望"),
    "CareRole": ("(f:CareRole)-[:ROLE_FOR]->(c)", ("name",), ("frequency", "note"), "親の役割"),
    "PublicAssistance": ("(c)-[:RECEIVES]->(f:PublicAssistance)", ("type",), ("startDate", "endDate"), "年金・手当"),
    "LifeHistory": ("(c)-[:HAS_HISTORY]->(f:LifeHistory)", ("episode",), ("era",), "生活歴"),
}
# 本人に既にある、同じ種類の事実。同じ記録を根拠にしているか、差し戻し・取り消しの記録があるかも読む。読むだけ
SAME_FACTS = """MATCH (c:Client {clientId: $client}) MATCH %s
OPTIONAL MATCH (f)-[e:EVIDENCED_BY]->(:Record {recordId: $record})
OPTIONAL MATCH (a:AuditLog)-[:AUDIT_FOR]->(f) WHERE a.action IN ['Reject', 'Inactivate']
WITH f, count(DISTINCT e) > 0 AS sameRecord, collect(DISTINCT a.action) AS ended, max(a.at) AS endedAt
RETURN f.%s AS id, f.status AS status, toString(f.validTo) AS validTo, properties(f) AS props, sameRecord, ended, endedAt
ORDER BY id"""
FIX_ITEMS = ("項目の書き漏らし・誤りを直す道は、今は「根拠の記録を取り消し、原文から出し直す」"
             "（根拠の記録を取り消すと、その記録だけを根拠にする事実も一緒に外れる）")


def _plain(value):
    """比べる形：空白と改行を除いた文字。日付は YYYY-MM-DD。空は空の文字。"""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = semantics.iso_day(value) if hasattr(value, "isoformat") or hasattr(value, "iso_format") else str(value)
    return "".join(value.split())


def _same(props, other, keys):
    return all(_plain(props.get(k)) == _plain(other.get(k)) for k in keys)


def japan_day(at):
    """日時を、日本の日付（YYYY-MM-DD）にする。"""
    native = at.to_native() if hasattr(at, "to_native") else at
    if getattr(native, "tzinfo", None) is not None:
        native = native.astimezone(semantics.JAPAN)
    return native.date().isoformat() if hasattr(native, "date") else str(native)[:10]


def _check_held_facts(tx, plan, errors, warnings):
    """AI 由来の新しい事実が、既にある記録を根拠にするときの前提。理由・注意の文に、事実の文・引用・理由を入れない（ID と日付だけ）。
    - 記録は、この本人の有効な記録であること
    - 根拠が見立て（確度 推測）の記録だけなら、禁忌は止め、ほかは注意で通す
    - 同じ記録を根拠に、同じ内容の事実が未確定・有効（失効を含む）であるときは止める。取り消した・差し戻したものは注意で通す。
      禁忌の文が同じで危険度だけ違うとき、種類が Other の手帳・手当で項目が違うときは、注意で通す
    - 別の記録を根拠に、同じ内容の事実が未確定・有効であるときは、注意で通す
    人の指定（origin が Human）の依頼と、新しい記録だけを根拠にする事実は、今までどおり（ここでは見ない）。"""
    made = {n["props"][n["key"]]: n for n in plan["nodes"] if n["label"] == "Record"}
    today, seen = plan.get("today") or semantics.today(), {}
    for node in plan["nodes"]:
        label, props = node["label"], node["props"]
        if label not in HELD_FACTS or props.get("origin") != "AiExtracted":
            continue
        fid = props[node["key"]]
        ends = [r["to"][2] for r in plan["relationships"] if r["type"] == "EVIDENCED_BY" and r["from"][2] == fid]
        held = [rid for rid in ends if rid not in made]
        if not held:
            continue
        tie, main, rest, what = HELD_FACTS[label]
        where = "事実 %s" % node["ref"]
        clients = [side[2] for r in plan["relationships"] for side, other in ((r["from"], r["to"]), (r["to"], r["from"]))
                   if side[0] == "Client" and other[2] == fid and r["type"] != "EVIDENCED_BY"]
        if not clients:
            errors.append("%s: 本人との線が無い。どの本人の記録かを照らせないので入れない" % where)
            continue
        client, certainties, bad = clients[0], [made[rid]["props"].get("certainty") for rid in ends if rid in made], False
        for rid in held:
            got = list(tx.run(EVIDENCE_NOW, id=rid, client=client))
            if not got or got[0]["status"] != "Active" or not got[0]["mine"]:
                bad = True
                errors.append("%s: 根拠の記録 %s は、この本人の有効な記録でない（無い・未確定・差し戻し済み・取り消し済み・ほかの本人の記録）。"
                              "有効な記録を根拠にするか、原文を添えて新しい記録として出す" % (where, rid))
            else:
                certainties.append(got[0]["certainty"])
        if bad:
            continue
        if certainties and all(c == "Inference" for c in certainties):
            if label == "NgAction":
                errors.append("%s: 根拠が見立て（確度 推測）の記録だけの禁忌は作らない（推測だけで禁忌にしない）。"
                              "確かめた話を新しい記録にして、それを根拠に出す" % where)
                continue
            warnings.append("%s: 根拠が見立て（確度 推測）の記録だけの%s。承認の前に、記録の引用と見比べて確かめる" % (where, what))
        for rid in held:  # 一つの案の中の二重（2027-01-01 河原さん。台帳 G-174）
            for other in seen.get((label, client, rid), []):
                if not _same(props, other, main):
                    continue
                if label == "NgAction" and not _same(props, other, ("riskLevel",)):
                    errors.append("%s: 一つの案の中に、同じ記録 %s を根拠にする、危険度だけが違う同じ禁忌が二つある。入れない。"
                                  "どちらが正しいかを決めてから出す" % (where, rid))
                elif _same(props, other, rest):
                    errors.append("%s: 一つの案の中に、同じ記録 %s を根拠にする、同じ内容の%sが二つある。入れない。一つにして出す"
                                  % (where, rid, what))
                elif _plain(props.get("type")) == "Other":
                    warnings.append("%s: 一つの案の中に、同じ記録 %s を根拠にする、種類が「その他」の%sが二つある。別の%sのことが"
                                    "あるので、未確定で入れた。同じものでないかを、職員が承認の前に確かめる" % (where, rid, what, what))
                else:
                    errors.append("%s: 一つの案の中に、同じ記録 %s を根拠にする、種類が同じで、ほかの項目だけが違う%sが二つある。"
                                  "入れない。一つにまとめて出す" % (where, rid, what))
            seen.setdefault((label, client, rid), []).append(props)
        for rid in held:
            for row in tx.run(SAME_FACTS % (tie, key_of(label)), client=client, record=rid):
                old = row["props"] or {}
                if not _same(props, old, main):
                    continue
                state = ("未確定" if row["status"] == "Pending" else "無効" if row["status"] != "Active"
                         else "失効" if semantics.expired(row["validTo"], today) else "有効")
                if not row["sameRecord"]:
                    if state in ("未確定", "有効"):
                        warnings.append("%s: 別の記録を根拠に、同じ内容の%s %s が既に%s。未確定で入れた。二重でないかを、職員が承認の前に確かめる"
                                        "（同じものなら、新しいほうを差し戻す）" % (where, what, row["id"], state))
                    continue
                if state == "無効":
                    ended = row["ended"] or []
                    day = "（%s）" % japan_day(row["endedAt"]) if row["endedAt"] is not None else ""
                    how = ("前に取り消した" if "Inactivate" in ended else "前に差し戻した" if "Reject" in ended else "無効の")
                    warnings.append("%s: 同じ記録 %s を根拠に、%s同じ内容の%s %s がある%s。未確定で入れた。入れ直してよいかは、"
                                    "職員が承認の窓で、前の日付と理由を見て決める" % (where, rid, how, what, row["id"], day))
                elif state == "失効":
                    errors.append("%s: 同じ記録 %s を根拠に、同じ内容の%s %s が既にあり、失効している。入れない。失効が誤りなら、"
                                  "失効の案を取り消す（終わりの日が外れ、有効に戻る）。また当てはまるようになったのなら、今回の話を"
                                  "新しい記録にして、それを根拠に出す" % (where, rid, what, row["id"]))
                elif label == "NgAction" and not _same(props, old, ("riskLevel",)):
                    if lower_risk(props.get("riskLevel"), old.get("riskLevel")):
                        warnings.append("%s: 同じ記録 %s を根拠に、同じ禁忌 %s が既に%s。この案は、それより危険度が下がる。未確定で入れた。"
                                        "今の危険度が正しければ、この案を差し戻す。重いほうを残すかどうかは、職員が承認の窓で"
                                        "見比べて、職員が決める" % (where, rid, row["id"], state))
                    else:
                        after = ("承認の後に、古いほうを差し戻す（未確定のものは、差し戻しで扱う）" if state == "未確定" else
                                 "承認の後に、古いほうを取り消す（取り消しの案を出す。先に取り消すと、その間、緊急時に出ない）")
                        warnings.append("%s: 同じ記録 %s を根拠に、危険度の違う同じ禁忌 %s が既に%s。未確定で入れた。職員が承認の窓で"
                                        "今の危険度と見比べる。%s" % (where, rid, row["id"], state, after))
                elif _plain(props.get("type")) == "Other" and not _same(props, old, rest):
                    warnings.append("%s: 同じ記録 %s を根拠に、種類が「その他」の%s %s が既に%s。別の%sのことがあるので、未確定で入れた。"
                                    "同じものでないかを、職員が承認の前に確かめる" % (where, rid, what, row["id"], state, what))
                else:
                    errors.append("%s: 同じ記録 %s を根拠に、同じ内容の%s %s が既に%s。入れない%s"
                                  % (where, rid, what, row["id"], state,
                                     "" if _same(props, old, rest) else "。" + FIX_ITEMS))


# 未確定の事実と、同じ記録を根拠にする同じ種類の事実（承認の窓と端末に出す行のもと）。理由は、窓と端末にだけ出す。読むだけ
FACT_TWINS = """MATCH (n:%s {%s: $id})-[:EVIDENCED_BY]->(:Record)<-[:EVIDENCED_BY]-(f:%s) WHERE f <> n
OPTIONAL MATCH (rej:AuditLog {action: 'Reject'})-[:AUDIT_FOR]->(f)
OPTIONAL MATCH (gone:AuditLog {action: 'Inactivate'})-[:AUDIT_FOR]->(f)
OPTIONAL MATCH (w:AuditLog {action: 'Approve', targetLabel: 'ChangeProposal', requestId: gone.requestId})
RETURN DISTINCT f.%s AS id, f.status AS status, toString(f.validTo) AS validTo, properties(f) AS props, properties(n) AS mine,
       rej.at AS rejectedAt, rej.reason AS rejectReason, gone.at AS withdrawnAt, w.reason AS withdrawReason
ORDER BY id, withdrawnAt, rejectedAt"""


RISK_ORDER = {"Discomfort": 1, "Panic": 2, "LifeThreatening": 3}


def lower_risk(new, old):
    """新しいほうの危険度が、古いほうより軽いか。"""
    return RISK_ORDER.get(new, 0) < RISK_ORDER.get(old, 0)


def fact_twins(tx, label, fact_id, today=None):
    """同じ記録を根拠にする、同じ内容の事実のうち、承認する人に見せるもの：前に取り消した・差し戻したもの（日付と理由）と、
    危険度の違う同じ禁忌で有効・未確定のもの。返り値の reason は、窓と端末にだけ出す（受付の返事にも、ゲートの注意にも入れない。
    台帳 G-146）。"""
    if label not in HELD_FACTS:
        return []
    _, main, _, _ = HELD_FACTS[label]
    key, today, out = key_of(label), today or semantics.today(), []
    for r in tx.run(FACT_TWINS % (label, key, label, key), id=fact_id):
        old, mine = r["props"] or {}, r["mine"] or {}
        if not _same(mine, old, main):
            continue
        if r["status"] == "Inactive" and r["withdrawnAt"] is not None:
            out.append({"kind": "withdrawn", "id": r["id"], "day": japan_day(r["withdrawnAt"]), "reason": r["withdrawReason"]})
        elif r["status"] == "Inactive" and r["rejectedAt"] is not None:
            out.append({"kind": "rejected", "id": r["id"], "day": japan_day(r["rejectedAt"]), "reason": r["rejectReason"]})
        elif (label == "NgAction" and r["status"] in ("Active", "Pending") and not semantics.expired(r["validTo"], today)
              and not _same(mine, old, ("riskLevel",))):
            out.append({"kind": "risk", "id": r["id"], "status": r["status"], "riskLevel": old.get("riskLevel"),
                        "newRiskLevel": mine.get("riskLevel"), "lower": lower_risk(mine.get("riskLevel"), old.get("riskLevel"))})
    return out


def _create_rel(tx, rtype, frm, to, props):
    (la, ka, ia), (lb, kb, ib) = frm, to
    q = ("MATCH (a:%s {%s: $a}) MATCH (b:%s {%s: $b}) CREATE (a)-[r:%s]->(b) SET r = $props RETURN count(r) AS n"
         % (la, ka, lb, kb, rtype))
    if list(tx.run(q, a=ia, b=ib, props=props))[0]["n"] != 1:
        raise Rejected(["リレーション %s（%s → %s）を作れなかった" % (rtype, ia, ib)])


UNKNOWN = "書かれたかどうかは分からない（%s）。出し直す前に、未確定の一覧で確かめる"
NOT_IN_TIME = "書き込みの時間の上限（%s 秒）までに、DB につながらなかった。何も書いていない"


class _TooLate(Exception):
    """時間の上限を過ぎた後に、書く処理に入ろうとした。書かずにやめる（自動のやり直しもしない）。"""


def _write_within(driver, database, plan, limit):
    """書き込みを、時間の上限（秒）の中で行う。上限は、接続を待つ時間と、neo4j の部品の自動のやり直しも含めた合計。
    返り値 (種類, 値)。種類は done（値はゲートの返り値）・unwritten（書く処理に入る前に上限。後からも書かない）・
    unknown（書く処理に入った後に、上限か接続の切れ。値は理由の短い語）。Rejected と、書く処理に入る前の例外は、そのまま出す。"""
    lock, state, box = threading.Lock(), {"entered": False, "late": False}, {}

    def work(tx):
        with lock:
            if state["late"]:
                raise _TooLate()
            state["entered"] = True
        return _apply(tx, plan)

    def run():
        try:
            with driver.session(database=database, connection_acquisition_timeout=limit, max_transaction_retry_time=limit) as s:
                box["done"] = s.execute_write(work)
        except BaseException as e:  # 呼んだ側に渡す
            box["error"] = e

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(limit)
    with lock:
        state["late"] = True  # この後は、書く処理に入らせない
        entered = state["entered"]
    if worker.is_alive():
        return ("unknown", "時間の上限 %s 秒を超えた" % limit) if entered else ("unwritten", None)
    error = box.get("error")
    if error is None:
        return "done", box.get("done")
    if isinstance(error, Rejected) or not entered:
        raise error
    return "unknown", "途中で接続が切れた：%s" % type(error).__name__


def submit(req, driver, now=None, new_id=ids.new_id, new_code=new_display_code, database="neo4j", time_limit=None):
    """依頼を検証し、通れば一つのトランザクションで書く。返り値の ok が偽なら何も書いていない。
    time_limit（秒。任意）を渡すと、接続を待つ時間と自動のやり直しも含めて、その時間で打ち切る（2026-12-31 河原さん。台帳 G-148）。
    打ち切ったときに書かれたかどうかが分からなければ、ok は偽で unknown が真。errors は「分からない。未確定の一覧で確かめる」。
    渡さなければ、今までと同じ動き（打ち切らない）。"""
    rep = gv.validate(req)
    out = {"ok": False, "errors": list(rep["errors"]), "warnings": [], "corrections": rep["corrections"],
           "requestId": req.get("requestId"), "ids": {}}
    if rep["errors"]:
        return out
    plan = build_plan(rep, req, now or datetime.now(timezone.utc), new_id, new_code)
    if plan["errors"]:
        out["errors"] = plan["errors"]
        return out
    try:
        if time_limit is None:
            with driver.session(database=database) as s:
                done = s.execute_write(_apply, plan)
        else:
            kind, done = _write_within(driver, database, plan, time_limit)
            if kind == "unwritten":
                out["errors"] = [NOT_IN_TIME % time_limit]
                return out
            if kind == "unknown":
                out.update(unknown=True, errors=[UNKNOWN % done])
                return out
    except Rejected as e:
        out["errors"] = e.errors
        return out
    out.update(ok=True, ids=plan["ids"], warnings=list((done or {}).get("warnings") or []))
    return out


# 根拠を結ぶ事実の本人（2027-01-01 河原さん。台帳 G-173）。関わりが本人以外（親など）に向いているときは、その人が続柄で
# 結ばれている本人で照らす（取り消した・差し戻した続柄は数えない）
LINK_PERSON = {
    "NgAction": "(c:Client)-[:MUST_AVOID]->(f)", "CarePreference": "(c:Client)-[:REQUIRES]->(f)",
    "Condition": "(c:Client)-[:HAS_CONDITION]->(f)", "Wish": "(c:Client)-[:HAS_WISH]->(f)",
    "LifeHistory": "(c:Client)-[:HAS_HISTORY]->(f)", "Certificate": "(c:Client)-[:HAS_CERTIFICATE]->(f)",
    "PublicAssistance": "(c:Client)-[:RECEIVES]->(f)", "Residence": "(c:Client)-[:RESIDES_AT]->(f)",
    "CareRole": "(f)-[:ROLE_FOR]->(c:Client)", "SupportLog": "(f)-[:ABOUT]->(c:Client)", "ChangeProposal": "(f)-[:ABOUT]->(c:Client)",
    "Involvement": "(f)-[:CONCERNS]->(x) OPTIONAL MATCH (x)-[rel:RELATED_TO]->(pc:Client) WHERE rel.status <> 'Inactive' "
                   "WITH f, r, about, CASE WHEN x:Client THEN x ELSE pc END AS c",
}
LINK_NOW = """MATCH (f:%s {%s: $f}) MATCH (r:Record {recordId: $r})
OPTIONAL MATCH (r)-[:ABOUT]->(rc:Client)
WITH f, r, collect(DISTINCT rc.clientId) AS about
OPTIONAL MATCH %s
RETURN f.status AS factStatus, r.status AS recordStatus, about, collect(DISTINCT c.clientId) AS clients"""


def _link(tx, actor, fact, record_id, request_id, now, new_id):
    errors = []
    actor_role(tx, actor, errors)
    if not exists(tx, fact["label"], fact["id"]):
        errors.append("%s %s が無い" % (fact["label"], fact["id"]))
    if not exists(tx, "Record", record_id):
        errors.append("記録 %s が無い" % record_id)
    if not errors:  # 記録は有効で、事実と同じ本人のもの。事実は有効か未確定（2027-01-01 河原さん。台帳 G-173）
        name = "%s %s" % (fact["label"], fact["id"])
        rows = list(tx.run(LINK_NOW % (fact["label"], key_of(fact["label"]), LINK_PERSON[fact["label"]]), f=fact["id"], r=record_id))
        state = rows[0] if rows else {"factStatus": None, "recordStatus": None, "about": [], "clients": []}
        if state["factStatus"] not in ("Active", "Pending"):
            errors.append("%s は有効でも未確定でもない（取り消し済み・差し戻し済み）。根拠を結べるのは、有効か未確定の事実だけ。"
                          "何も書いていない" % name)
        if state["recordStatus"] != "Active":
            errors.append("記録 %s は有効でない（未確定・取り消し済み・差し戻し済み）。根拠に結べるのは、有効な記録だけ。"
                          "未確定なら、先に記録を承認する。何も書いていない" % record_id)
        if not state["clients"]:
            errors.append("%s は、どの本人にも結ばれていない。同じ本人の記録かを照らせないので、結ばない。何も書いていない" % name)
        elif not set(state["clients"]) & set(state["about"] or []):
            errors.append("記録 %s は、%s と同じ本人の記録でない（ほかの本人の記録か、どの本人にも結ばれていない記録）。"
                          "何も書いていない" % (record_id, name))
    if fact["label"] == "ChangeProposal":  # 取り消しの案には、根拠の線を結ばない（正典 §4.3。2027-01-01 河原さん。台帳 G-171）
        kinds = list(tx.run("MATCH (p:ChangeProposal {changeProposalId: $id}) RETURN p.kind AS kind", id=fact["id"]))
        if kinds and kinds[0]["kind"] == "Withdraw":
            errors.append("ChangeProposal %s は取り消しの案。取り消しの案には、根拠の記録を結ばない（理由は、承認のときに職員が書く）。"
                          "何も書いていない" % fact["id"])
    key = key_of(fact["label"])
    q = "MATCH (:%s {%s: $f})-[e:EVIDENCED_BY]->(:Record {recordId: $r}) RETURN count(e) AS n" % (fact["label"], key)
    if not errors and list(tx.run(q, f=fact["id"], r=record_id))[0]["n"]:
        errors.append("%s %s と記録 %s は既に結ばれている" % (fact["label"], fact["id"], record_id))
    if errors:
        raise Rejected(errors)
    _create_rel(tx, "EVIDENCED_BY", (fact["label"], key, fact["id"]), ("Record", "recordId", record_id),
                {"linkedBy": actor, "at": now})
    tx.run(AUDIT_QUERY % (fact["label"], key), id=fact["id"], actor=actor,
           props=audit_props(new_id, now, "LinkEvidence", "EVIDENCED_BY", fact["id"], request_id, "Human"))


def review_request(actor, client_id, domain, reviewed_at, informant_kind, record_ids, request_id, note=None):
    """N-20a。確認の記録（Review）を作る依頼。人が確かめた記録なので origin は Human。
    reviewed_at は確かめた日時（時差つき）、domain は reviewDomain、record_ids は確かめた対象の記録（REC-…）。
    検証は validate が行う（欠けていれば止める。こちらで補わない）。"""
    props = {"domain": domain, "reviewedAt": reviewed_at, "informantKind": informant_kind}
    if note is not None:
        props["note"] = note
    props = {k: v for k, v in props.items() if v is not None}
    rels = [{"type": "REVIEWED", "from": {"label": "Staff", "id": actor}, "to": "review"},
            {"type": "ABOUT", "from": "review", "to": {"label": "Client", "id": client_id}}]
    rels += [{"type": "CONFIRMS", "from": "review", "to": {"label": "Record", "id": rid}} for rid in record_ids]
    return {"requestId": request_id, "actorStaffId": actor,
            "nodes": [{"ref": "review", "label": "Review", "origin": "Human", "properties": props}],
            "relationships": rels}


def record_review(driver, actor, client_id, domain, reviewed_at, informant_kind, record_ids, request_id, note=None,
                  now=None, database="neo4j"):
    """N-20a。確認の記録を作り、CONFIRMS で対象の記録に結ぶ（ゲートの submit を通す）。"""
    req = review_request(actor, client_id, domain, reviewed_at, informant_kind, record_ids, request_id, note)
    return submit(req, driver, now=now, database=database)


def retention_request(actor, client_id, decided_on, decision, reason, request_id, next_review_on=None):
    """N-32。保存の判断（RetentionDecision）を書く依頼。人の判断なので origin は Human（未確定を経ない）。
    decision は Keep か Delete。reason に名前を書かない。消すのは nest.gate.purge（判断を書くだけでは消えない）。"""
    props = {"decidedOn": decided_on, "decision": decision, "reason": reason}
    if next_review_on is not None:
        props["nextReviewOn"] = next_review_on
    return {"requestId": request_id, "actorStaffId": actor,
            "nodes": [{"ref": "rd", "label": "RetentionDecision", "origin": "Human", "properties": props}],
            "relationships": [{"type": "DECIDES_ON", "from": "rd", "to": {"label": "Client", "id": client_id}, "properties": {}}]}


def record_retention(driver, actor, client_id, decided_on, decision, reason, request_id, next_review_on=None,
                     now=None, database="neo4j"):
    """N-32。保存の判断を書く（ゲートの submit を通す。Administrator だけ）。"""
    req = retention_request(actor, client_id, decided_on, decision, reason, request_id, next_review_on)
    return submit(req, driver, now=now, database=database)


def link_evidence(driver, actor, fact, record_id, request_id, now=None, new_id=ids.new_id, database="neo4j"):
    """人の指定で、既にある事実（禁忌など）に聞いた記録を根拠として結ぶ（D5）。自動では呼ばない。
    結べるのは、有効な記録を、同じ本人の、有効か未確定の事実に（2027-01-01 河原さん。台帳 G-173）。"""
    allowed = gv.canon.load(gv.SCHEMA)["personal"]["relationships"]["EVIDENCED_BY"]["from"]
    out = {"ok": False, "errors": [], "requestId": request_id}
    if not isinstance(fact, dict) or set(fact) != {"label", "id"} or fact.get("label") not in allowed \
            or not gv.existing_id_ok(fact["label"], fact["id"]):
        out["errors"].append("結ぶ先は既にある事実の {label, id}（%s のどれか）" % "／".join(allowed))
    if not ids.is_valid_id(record_id, "REC"):
        out["errors"].append("記録の ID（REC-…）が正しくない（%r）" % (record_id,))
    if not ids.is_valid_id(actor, "STF"):
        out["errors"].append("actor %r は職員の ID（STF-…）でなければならない" % (actor,))
    if not request_id:
        out["errors"].append("requestId が無い")
    if out["errors"]:
        return out
    try:
        with driver.session(database=database) as s:
            s.execute_write(_link, actor, fact, record_id, request_id, now or datetime.now(timezone.utc), new_id)
    except Rejected as e:
        out["errors"] = e.errors
        return out
    out["ok"] = True
    return out
