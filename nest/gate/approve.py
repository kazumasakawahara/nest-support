"""Pending の承認と却下（N-21。ADR-001 D9）。ゲートの一部。書き込み（write.submit）とは別の操作。

- 承認・却下できるのは Active な職員。対象は Pending のノードだけ。承認で Active、却下で Inactive にする。変えるのは status だけ
- 一人で使う人の自己承認を認める（tsunagu-net の「自分で登録したものは自分で承認できない」とは、ここで分かれる）。
  自分で登録したもの（Create の AuditLog の ACTED_BY が自分）を承認したら、APPROVED と AuditLog に selfApproval: true を残す
- AI 由来のものはまとめて承認しない。approve_many は、2 件以上で AI 由来が一つでもあれば、何も変えずに断る
- 承認の出力には、事実ごとに原文の引用を並べる（review_items も同じ形。本人に直接つながるもの、本人について聞いた記録の話し手、
  本人の事実の根拠の記録、本人についての記録を根拠にした関わり（親など本人以外の人に向けたものを含む。正典 v0.7）を並べる）。関わりには中身（種類・確度・終わり方・推定の根拠・注記・機関）も添える（止まる点 4。台帳 G-59）。引用は、記録ならその記録、
  事実なら根拠（EVIDENCED_BY）の記録、人ならその人から聞いた（TOLD_BY）記録から引く
- 根拠（EVIDENCED_BY の先の記録）が未確定（Pending）なら、対象の承認を止め、先に承認する記録を名指す。根拠を一緒には承認しない
  （正典 §7「一回の操作で一つのノード」）。根拠がすべて差し戻し済み（Inactive）なら止める。差し戻しは止めない（2026-11-11 河原さん）
- 人（Person）の承認・却下では、その人から張った未確定の続柄（RELATED_TO）も一緒に Active・Inactive にし、関係ごとに AuditLog
  （targetLabel RELATED_TO、targetId は人の ID）を残す。人の承認は、続柄の根拠の記録が未確定なら止まる（正典 v0.14 §7。台帳 G-102）
- 承認は Staff -[:APPROVED {at, selfApproval}]-> 対象 で残す。承認・却下とも AuditLog（Approve／Reject）を残す
- 変更の案（ChangeProposal。正典 v0.16 §7。台帳 G-167）の承認は、同じトランザクションで対象に当てる：Expire なら、対象の validTo を書く。
  対象の status は変えない。AuditLog は変更の案の Approve 一件だけ。書く直前に、対象が今も有効で、その本人のもので、終わりの日が
  窓を出した時（expect）と同じであることを確かめ、違えば何も変えない。却下では対象は変わらない
- 却下には理由を一行（200 字まで）添えられる（任意）。AuditLog の reason に残す。名前を書かない（正典 v0.12。台帳 G-91）
手本：tsunagu-net の tsunagu/gate/approve.py（読むだけ）。
"""
from datetime import datetime, timezone

from nest import ids, semantics
from nest.gate import intake
from nest.gate import validate as gv
from nest.gate import write as gw

DECIDABLE = set(ids.LABEL_PREFIX) - gv.GATE_ONLY_LABELS - {"Staff"}
NEW_STATUS = {"Approve": "Active", "Reject": "Inactive"}
REASON_MAX = 200  # 差し戻しの理由の上限。read_quote の上限（nest.mcp_guard.QUOTE_MAX）と同じ（台帳 G-92）
QUOTES = """MATCH (n:%s {%s: $id})
OPTIONAL MATCH (n)-[:EVIDENCED_BY]->(e:Record)
OPTIONAL MATCH (t:Record)-[:TOLD_BY]->(n)
WITH n, collect(DISTINCT e) + collect(DISTINCT t) + CASE WHEN n:Record THEN [n] ELSE [] END AS recs
UNWIND recs AS r
WITH DISTINCT r
RETURN r.recordId AS recordId, r.quote AS quote, r.certainty AS certainty, r.informantKind AS informantKind, r.status AS status,
       r.kind AS kind, EXISTS { (r)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (r)-[:TOLD_BY]->() } AS told,
       toString(r.heardOn) AS heardOn, toString(r.aboutDate) AS aboutDate, toString(r.receivedOn) AS receivedOn
ORDER BY recordId"""
EVIDENCE = "MATCH (t:%s {%s: $id})-[:EVIDENCED_BY]->(e:Record) RETURN e.recordId AS id, e.status AS status ORDER BY id"
# 人の続柄（正典 v0.14 §7。台帳 G-102）。未確定の続柄は、その人の承認・却下で一緒に変わる
RELATIONS = """MATCH (p:Person {personId: $id})-[r:RELATED_TO]->(c:Client)
OPTIONAL MATCH (e:Record) WHERE e.recordId IN r.evidenceRecordIds
WITH r, c, e, EXISTS { (e)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (e)-[:TOLD_BY]->() } AS told
WITH r, c, collect(e {.recordId, .quote, .certainty, .informantKind, .status, .kind, provided: provided, told: told,
                       heardOn: toString(e.heardOn), aboutDate: toString(e.aboutDate), receivedOn: toString(e.receivedOn)}) AS evidence
RETURN r.kind AS kind, r.status AS status, r.certainty AS certainty, c.displayCode AS code, evidence
ORDER BY kind, code"""
RELATION_EVIDENCE = """MATCH (:Person {personId: $id})-[r:RELATED_TO {status: 'Pending'}]->(:Client)
UNWIND r.evidenceRecordIds AS rid
MATCH (e:Record {recordId: rid})
RETURN DISTINCT e.recordId AS id, e.status AS status ORDER BY id"""
CHANGE_RELATIONS = """MATCH (p:Person {personId: $id})-[r:RELATED_TO {status: 'Pending'}]->(c:Client)
SET r.status = $status
RETURN r.kind AS kind, r.status AS status, r.certainty AS certainty, c.displayCode AS code ORDER BY kind, code"""


def relations(tx, person_id):
    """人の続柄を、根拠の記録の引用つきで返す（承認の画面と承認の出力が使う）。"""
    return [r.data() for r in tx.run(RELATIONS, id=person_id)]
PENDING_AROUND = """MATCH (c:Client {clientId: $c})
CALL (c) {
  MATCH (c)--(n) WHERE n.status = 'Pending' RETURN n
  UNION
  MATCH (c)<-[:ABOUT]-(:Record)-[:TOLD_BY]->(n:Person) WHERE n.status = 'Pending' RETURN n
  UNION
  MATCH (c)--()-[:EVIDENCED_BY]->(n:Record) WHERE n.status = 'Pending' RETURN n
  UNION
  MATCH (c)<-[:ABOUT]-(:Record)<-[:EVIDENCED_BY]-(n:Involvement) WHERE n.status = 'Pending' RETURN n
}
RETURN DISTINCT labels(n)[0] AS label, n AS node"""


# 変更の案と、その対象の今の様子（正典 v0.16）。承認の直前の点検、承認の窓、端末の表示が同じこれを読む
CHANGE_TARGET = """MATCH (p:ChangeProposal {changeProposalId: $id})
OPTIONAL MATCH (p)-[:TARGETS]->(t)
OPTIONAL MATCH (p)-[:ABOUT]->(c:Client)
RETURN p.kind AS kind, p.targetLabel AS targetLabel, p.targetId AS targetId, p.payload AS payload,
       labels(t)[0] AS label, coalesce(t.ngActionId, t.carePreferenceId) AS id, t.status AS status,
       toString(t.validTo) AS validTo, toString(t.validFrom) AS validFrom,
       EXISTS { (c)-[:MUST_AVOID|REQUIRES]->(t) } AS mine, t AS node,
       COUNT { (t)-[:EVIDENCED_BY]->(:Record) } AS registered"""
SET_VALID_TO = "MATCH (t:%s {%s: $id}) WHERE t.status = 'Active' SET t.validTo = date($day) RETURN count(t) AS n"


def change_target(tx, change_id):
    """変更の案の項目と、対象の今の様子（一行）。無ければ None。読むだけ。"""
    rows = [r.data() if hasattr(r, "data") else dict(r) for r in tx.run(CHANGE_TARGET, id=change_id)]
    return rows[0] if rows else None


CHANGE_SHAPES = {"NgAction": ("riskLevel", "action"), "CarePreference": ("category", "instruction")}  # (括弧に出す項目, 事実の文)


def change_subject(label, node):
    """失効の案の対象を、人が読む言葉にする。返り値 (種類の名前, 括弧に出す言葉 | None, 事実の文 | None)。英語の値を出さない。"""
    head, main = CHANGE_SHAPES.get(label, (None, None))
    node = node or {}
    value = node.get(head) if head else None
    enum = gv.canon.load(gv.SCHEMA)["enumBindings"].get("%s.%s" % (label, head))
    shown = semantics.enum_names().get(enum, {}).get(value, value) if enum else value
    return gv.CHANGE_TARGETS.get(label, "対象"), shown if shown not in (None, "") else None, node.get(main) if main else None


def change_lines(change, payload, evidence, today):
    """失効の案の、終わりの日の行（承認の窓と端末の表示が同じこれを出す）：今の終わりの日 → 新しい終わりの日 → 出どころ → 承認するとどう出るか。
    change は対象の今の様子（status・validTo）、evidence は根拠の記録（quote・heardOn・aboutDate）、today は日本の日付。"""
    before, found = semantics.iso_day(change.get("validTo")), gv.payload_of(payload)
    out = ["  今の終わりの日：%s" % ("無い（有効）" if before is None else "%s（今は%s）" % (
        before, "失効" if semantics.expired(before, today) else "有効"))]
    if found is None:
        return out + ["  新しい終わりの日：読めない。差し戻す"]
    day = found["validTo"]
    out.append("  新しい終わりの日：%s（この日までは有効。翌日から失効）" % day)
    source = next((s for s in (intake.date_source(day, e.get("quote"), e.get("heardOn"), e.get("aboutDate")) for e in evidence) if s), None)
    if source is None:
        out.append("  終わりの日の出どころ：確かめられない（根拠の記録の引用・聞いた日・出来事の日のどれにも合わない）。差し戻す")
    else:
        out.append("  終わりの日の出どころ：%s%s" % (intake.SOURCE_WORDS[source[0]], "（%s）" % source[1] if source[1] else ""))
    # 受診した日・聞いた日を、終わりの日と取り違えないため（2027-01-01 河原さん。台帳 G-168）。一つの引用の中の日付を数える
    found_days = [days for days in (intake.quote_days(e.get("quote")) for e in evidence) if len(days) > 1]
    if found_days:
        out.append("  引用に日付が 2 つ以上ある（%s）。終わった日がどれかを、引用で確かめる" % "・".join(sorted({d for days in found_days for d in days})))
    if change.get("status") != "Active":
        out.append("  承認すると：承認できない（対象が有効でない）。差し戻す")
    elif before == day:
        out.append("  承認すると：承認できない（今の終わりの日と同じ日）。差し戻す")
    elif semantics.expired(day, today):
        out.append("  承認すると：今日（%s）から、失効として出る" % semantics.iso_day(today))
    else:
        out.append("  承認すると：%s までは有効として出る。翌日から、失効として出る" % day)
    return out


def _change_errors(tx, target_id, expect):
    """変更の案を当てる直前の点検。返り値 (止める理由, 当てる内容 {label, id, validTo, before})。"""
    row = change_target(tx, target_id)
    where = "ChangeProposal %s" % target_id
    if not row or not row.get("label") or row["label"] != row.get("targetLabel") or row.get("id") != row.get("targetId"):
        return ["%s の対象が無いか、案の項目と違う。何も変えていない。管理者が確かめる" % where], None
    errors = []
    label, tid = row["label"], row["id"]
    found = gv.payload_of(row.get("payload"))
    if row.get("kind") != "Expire":
        errors.append("%s の種類（%s）は、当て方が決まっていない。当てられるのは Expire（失効）だけ" % (where, row.get("kind")))
    if found is None:
        errors.append("%s の payload を読めない（{\"validTo\": 実在する日} だけ）。差し戻して出し直す" % where)
    if label not in gv.CHANGE_TARGETS:
        errors.append("%s の対象 %s %s は、禁忌でも推奨ケアでもない" % (where, label, tid))
    if errors:
        return errors, None
    day, before = found["validTo"], semantics.iso_day(row.get("validTo"))
    if not row.get("mine"):
        errors.append("%s の対象 %s は、この本人の%sでない" % (where, tid, gv.CHANGE_TARGETS[label]))
    if row.get("status") != "Active":
        errors.append("%s の対象 %s は有効でない（%s）。失効にできるのは、有効な%sだけ。差し戻す"
                      % (where, tid, row.get("status"), gv.CHANGE_TARGETS[label]))
    if before == day:
        errors.append("%s の対象 %s の今の終わりの日と同じ日（%s）。変わらないので当てない。差し戻す" % (where, tid, day))
    start = semantics.iso_day(row.get("validFrom"))
    if start and day < start:
        errors.append("%s の終わりの日 %s が、対象 %s の有効の始まり（%s）より前。差し戻す" % (where, day, tid, start))
    if expect is not None and semantics.iso_day(expect.get("validTo")) != before:
        errors.append("%s の対象 %s の終わりの日が、窓を出した後に変わった。何も変えていない。もう一度、窓で確かめる" % (where, tid))
    return errors, {"label": label, "id": tid, "validTo": day, "before": before}


def _apply_change(tx, change):
    """対象の終わりの日を書く（失効）。状態は変えない。"""
    done = list(tx.run(SET_VALID_TO % (change["label"], gw.key_of(change["label"])), id=change["id"], day=change["validTo"]))
    if not done or done[0]["n"] != 1:
        raise gw.Rejected(["%s %s の終わりの日を書けなかった（同時に他の操作があった可能性）。何も変えていない" % (change["label"], change["id"])])


def _quotes(tx, label, key, target_id):
    return [r.data() for r in tx.run(QUOTES % (label, key), id=target_id)]


def _check(tx, action, actor, label, key, target_id):
    rows = list(tx.run("MATCH (t:%s {%s: $id}) RETURN t.status AS status, t.origin AS origin" % (label, key), id=target_id))
    if not rows or rows[0]["status"] != "Pending":
        return ["%s %s は Pending でない（%s）" % (label, target_id, rows[0]["status"] if rows else "無い")], None
    return [], rows[0]["origin"]


def evidence_state(tx, label, key, target_id):
    """根拠の記録の状態。返り値 (種類, 記録の ID の並び)。種類は pending（未確定がある）・rejected（すべて差し戻し済み）・None（承認を止めない）。
    承認の窓（L-エ。2027-01-01 河原さん。台帳 G-163）が、窓を出す前に同じ点検をするのに使う。読むだけ。"""
    rows = list(tx.run(EVIDENCE % (label, key), id=target_id))
    if label == "Person":  # 人は、未確定の続柄の根拠の記録を見る（人が話した記録は見ない。2026-11-12 河原さん）
        rows = list(tx.run(RELATION_EVIDENCE, id=target_id))
    pending = [r["id"] for r in rows if r["status"] == "Pending"]
    if pending:
        return "pending", pending
    if rows and not any(r["status"] == "Active" for r in rows):
        return "rejected", [r["id"] for r in rows]
    return None, []


def _evidence_errors(tx, label, key, target_id):
    """承認の前に、根拠の記録の状態を確かめる。根拠の無い対象（記録・人など）は確かめることが無い。"""
    kind, found = evidence_state(tx, label, key, target_id)
    if kind == "pending":
        return ["%s %s の根拠の記録が未確定（%s）。先に根拠の記録を一件ずつ承認してから、この対象を承認する"
                "（根拠が未確定のまま有効にしない。正典 §7）" % (label, target_id, "・".join(found))]
    if kind == "rejected":
        return ["%s %s の根拠の記録がすべて差し戻し済み（%s）。この対象は承認できない。差し戻すか、新しい根拠で出し直す"
                % (label, target_id, "・".join(found))]
    return []


def _self(tx, actor, label, target_id):
    rows = list(tx.run("MATCH (a:AuditLog {action: 'Create', targetLabel: $label, targetId: $id})-[:ACTED_BY]->"
                       "(:Staff {staffId: $actor}) RETURN count(a) AS n", label=label, id=target_id, actor=actor))
    return bool(rows and rows[0]["n"])


def _change(tx, action, actor, label, key, target_id, request_id, now, new_id, reason=None):
    done = list(tx.run("MATCH (t:%s {%s: $id}) WHERE t.status = 'Pending' SET t.status = '%s' RETURN count(t) AS n"
                       % (label, key, NEW_STATUS[action]), id=target_id))
    if not done or done[0]["n"] != 1:
        raise gw.Rejected(["%s %s の状態を変えられなかった（同時に他の操作があった可能性）" % (label, target_id)])
    props = gw.audit_props(new_id, now, action, label, target_id, request_id, "Human")
    self_approval = None
    if action == "Approve":
        self_approval = _self(tx, actor, label, target_id)
        tx.run("MATCH (s:Staff {staffId: $actor}) MATCH (t:%s {%s: $id}) CREATE (s)-[:APPROVED {at: $at, selfApproval: $selfApproval}]->(t)"
               % (label, key), actor=actor, id=target_id, at=now, selfApproval=self_approval)
        props["selfApproval"] = self_approval
    if reason is not None:
        props["reason"] = reason
    tx.run(gw.AUDIT_QUERY % (label, key), id=target_id, actor=actor, props=props)
    changed = []
    if label == "Person":  # 正典 v0.14 §7：その人から張った未確定の続柄も一緒に変え、関係ごとに AuditLog を残す
        changed = [r.data() for r in tx.run(CHANGE_RELATIONS, id=target_id, status=NEW_STATUS[action])]
        for _ in changed:
            rel_props = gw.audit_props(new_id, now, action, "RELATED_TO", target_id, request_id, "Human")
            if reason is not None:
                rel_props["reason"] = reason
            tx.run(gw.AUDIT_QUERY % (label, key), id=target_id, actor=actor, props=rel_props)
    return self_approval, changed


DEPENDENTS = """MATCH (t)-[:EVIDENCED_BY]->(:Record {recordId: $id}) WHERE t.status = 'Pending'
RETURN labels(t)[0] AS label, coalesce(%s) AS id ORDER BY label, id"""


def pending_dependents(tx, label, target_id):
    """記録を根拠にしている、未確定の事実（ラベルと ID）。読むだけで、何も変えない（2026-12-31 河原さん。台帳 G-145）。
    記録を差し戻した人に、残りも差し戻すかを確かめてもらうために出す。"""
    if label != "Record":
        return []
    keys = ", ".join("t.%s" % k for k in sorted({gw.key_of(l) for l in DECIDABLE if l != "Record"}))
    return [{"label": r["label"], "id": r["id"]} for r in tx.run(DEPENDENTS % keys, id=target_id)]


def _decide_all(tx, action, actor, targets, request_id, now, new_id, reason=None, expect=None):
    """全件を先に確かめ、一件でもだめなら何も変えない。"""
    errors = []
    gw.actor_role(tx, actor, errors)
    origins, planned = [], {}
    if not errors:
        for label, key, target_id in targets:
            errs, origin = _check(tx, action, actor, label, key, target_id)
            if not errs and action == "Approve":
                errs = _evidence_errors(tx, label, key, target_id)
            if not errs and action == "Approve" and label == "ChangeProposal":
                errs, planned[target_id] = _change_errors(tx, target_id, expect)
            errors.extend(errs)
            origins.append(origin)
    if not errors and len(targets) > 1 and "AiExtracted" in origins:
        errors.append("AI 由来のものはまとめて承認・却下しない。一件ずつ、原文の引用と照らして決める（D9）")
    if errors:
        raise gw.Rejected(errors)
    shown, selfs, related, changes = [], [], [], []
    for label, key, target_id in targets:
        shown.extend(_quotes(tx, label, key, target_id))
        self_approval, changed = _change(tx, action, actor, label, key, target_id, request_id, now, new_id, reason)
        selfs.append(self_approval)
        related.extend(changed)
        if planned.get(target_id):  # 変更の案を、同じトランザクションで対象に当てる（正典 v0.16 §7）
            _apply_change(tx, planned[target_id])
            changes.append(planned[target_id])
    dependents = [d for label, _, target_id in targets for d in pending_dependents(tx, label, target_id)] if action == "Reject" else []
    return shown, selfs, related, dependents, changes


def _targets(raw, out):
    targets, seen = [], set()
    for t in raw:
        if not isinstance(t, dict) or set(t) != {"label", "id"}:
            out["errors"].append("対象は {label, id} だけで指す（%r）" % (t,))
            continue
        label, target_id = t["label"], t["id"]
        if label not in DECIDABLE:
            out["errors"].append("%r は承認・却下の対象にならない" % (label,))
        elif not ids.is_valid_id(target_id, ids.LABEL_PREFIX[label]):
            out["errors"].append("%s の ID %r が正しくない" % (label, target_id))
        elif (label, target_id) in seen:
            out["errors"].append("%s %s が重複している" % (label, target_id))
        else:
            seen.add((label, target_id))
            targets.append((label, gw.key_of(label), target_id))
    return targets


def _run(action, driver, actor, raw_targets, request_id, now, new_id, database, out, reason=None, expect=None):
    if not ids.is_valid_id(actor, "STF"):
        out["errors"].append("actorStaffId %r は職員の ID（STF-…）でなければならない" % (actor,))
    if not request_id:
        out["errors"].append("requestId が無い")
    if not raw_targets:
        out["errors"].append("対象が無い")
    targets = _targets(raw_targets or [], out)
    if out["errors"]:
        return out
    try:
        with driver.session(database=database) as s:
            shown, selfs, related, dependents, changes = s.execute_write(
                _decide_all, action, actor, targets, request_id, now or datetime.now(timezone.utc), new_id, reason, expect)
    except gw.Rejected as e:
        out["errors"] = e.errors
        return out
    out.update(ok=True, shown=shown, count=len(targets), relations=related)
    if action == "Reject":
        out["dependents"] = dependents
    if action == "Approve":
        out["selfApproval"] = selfs[0] if len(selfs) == 1 else selfs
    if changes:  # 変更の案を当てた対象（ラベル・ID・新しい終わりの日・前の終わりの日）
        out["changes"] = changes
    return out


def approve(driver, actor_staff_id, target, request_id, now=None, new_id=ids.new_id, database="neo4j", expect=None):
    """一件を承認する。出力の shown に、その事実の原文の引用を並べる。
    expect は、変更の案（ChangeProposal）を承認するときに、承認の画面が見た対象の今の終わりの日（{"validTo": 日付 | None}）。
    渡すと、書く直前に同じかを確かめ、違えば何も変えない。"""
    out = {"ok": False, "errors": [], "requestId": request_id, "action": "Approve", "target": target}
    if not isinstance(target, dict):
        out["errors"].append("承認は一件ずつ（{label, id}）。一覧は渡せない")
        return out
    return _run("Approve", driver, actor_staff_id, [target], request_id, now, new_id, database, out, expect=expect)


def reject(driver, actor_staff_id, target, request_id, now=None, new_id=ids.new_id, database="neo4j", reason=None):
    """一件を却下（差し戻し）する。reason は任意の一行（AuditLog の reason。名前を書かない）。"""
    out = {"ok": False, "errors": [], "requestId": request_id, "action": "Reject", "target": target}
    if reason is not None and (not isinstance(reason, str) or not reason.strip() or "\n" in reason or "\r" in reason):
        out["errors"].append("差し戻しの理由は一行の文字列で書く（空・改行は不可）")
        return out
    if reason is not None and len(reason) > REASON_MAX:
        out["errors"].append("差し戻しの理由は %d 字まで（%d 字）" % (REASON_MAX, len(reason)))
        return out
    if not isinstance(target, dict):
        out["errors"].append("却下は一件ずつ（{label, id}）。一覧は渡せない")
        return out
    return _run("Reject", driver, actor_staff_id, [target], request_id, now, new_id, database, out, reason)


def approve_many(driver, actor_staff_id, targets, request_id, now=None, new_id=ids.new_id, database="neo4j"):
    """まとめての承認。2 件以上で AI 由来が一つでもあれば、何も変えずに断る（D9）。"""
    out = {"ok": False, "errors": [], "requestId": request_id, "action": "Approve", "count": 0}
    return _run("Approve", driver, actor_staff_id, list(targets or []), request_id, now, new_id, database, out)


INVOLVEMENT_ORGS = """MATCH (o:Organization)-[:HAS_INVOLVEMENT]->(:Involvement {involvementId: $id})
RETURN o.orgId AS orgId ORDER BY orgId"""
ORG_NAMES = "MATCH (o:Organization) WHERE o.orgId IN $ids RETURN o.orgId AS orgId, o.name AS name"


RECORD_PROVIDERS = """MATCH (:Record {recordId: $id})-[p:PROVIDED_BY]->(o:Organization)
RETURN o.orgId AS orgId, p.nameInDocument AS nameInDocument, p.searchedName AS searchedName ORDER BY orgId"""
ORG_PLACES = """MATCH (o:Organization) WHERE o.orgId IN $ids
OPTIONAL MATCH (o)-[:LOCATED_IN]->(a:Area)
WITH o, collect(DISTINCT a.name) AS areas
OPTIONAL MATCH (o)-[:PROVIDES]->(s:Service {status: 'Active'})
RETURN o.orgId AS orgId, o.name AS name, o.kind AS kind, o.address AS address, areas,
       collect(DISTINCT s.serviceTypeName) AS services, collect(DISTINCT s.siteAddress) AS sites,
       o.wamnetOfficeNo AS wamnet, o.kaigoOfficeNo AS kaigo"""
NAME_NOT_HELD = "原文の名前の記録なし"  # 項目の無い線（正典 v0.15 より前に入ったもの）。止めない。原文で確かめる


def _org_places(resource_driver, org_ids):
    """機関の名前・所在地・見分ける情報（資源の側。読むだけ）。{orgId: {"name", "location", "detail"}}。引けなければ空。"""
    if resource_driver is None or not org_ids:
        return {}
    from nest import org_candidates
    rows = resource_driver.execute_query(ORG_PLACES, {"ids": sorted(org_ids)}).records
    places = {r["orgId"]: (r["name"], org_candidates.from_row(r)) for r in rows}
    return {o: {"name": name, "location": org_candidates.place(c), "detail": org_candidates.detail(c)} for o, (name, c) in places.items()}


def provider_names(tx, record_id):
    """記録の提供元の線の項目（正典 v0.15）。{"nameInDocument", "searchedName"}。項目の無い線・線の無い記録は、どちらも None。"""
    rows = list(tx.run(RECORD_PROVIDERS, id=record_id))
    first = rows[0] if rows else {}
    return {"nameInDocument": first.get("nameInDocument"), "searchedName": first.get("searchedName")}


def provider_content(org_ids, places, names=None):
    """承認の前に見せる、書面の提供元（L-ウ。2026-12-30 河原さん）。職員が選んだ機関の名前と所在地は資源の側から引いたもの。
    names は線の項目（provider_names）。原文の名前・職員が打った呼び名・選んだ機関を並べる（正典 v0.15。SEM-REC-07）。
    項目の無い古い線は、nameInDocumentNote に「原文の名前の記録なし」。"""
    places, names = places or {}, names or {}
    return {"organizations": [{"orgId": o, "name": (places.get(o) or {}).get("name"),
                               "location": (places.get(o) or {}).get("location"),
                               "detail": (places.get(o) or {}).get("detail")} for o in org_ids],
            "nameInDocument": names.get("nameInDocument"),
            "nameInDocumentNote": None if names.get("nameInDocument") else NAME_NOT_HELD,
            "searchedName": names.get("searchedName")}


def evidence_providers(providers, places):
    """事実の根拠の記録ごとの提供元（2026-12-31 河原さん。台帳 G-143）。providers は {recordId: [orgId]}。
    提供元の無い記録（自分の記録）は出さない。"""
    return [{"recordId": rid, "organizations": provider_content(orgs, places)["organizations"]}
            for rid, orgs in sorted(providers.items()) if orgs]


def record_providers(tx, record_ids):
    """記録ごとの提供元の機関 ID。{recordId: [orgId]}"""
    return {rid: [r["orgId"] for r in tx.run(RECORD_PROVIDERS, id=rid)] for rid in record_ids}


def involvement_content(props, org_ids, names, places=None):
    """承認の前に見せる関わりの中身（止まる点 4。台帳 G-59）。機関の名前は資源の側から引いたもの（無ければ None）。
    places（_org_places の返り値）を渡せば、機関ごとに所在地と見分ける情報を添える（2026-12-30 河原さん。台帳 G-134）。"""
    names = names or {}
    if places is not None:
        return dict(involvement_content(props, org_ids, names),
                    organizations=[{"orgId": o, "name": names.get(o), "location": (places.get(o) or {}).get("location"),
                                    "detail": (places.get(o) or {}).get("detail")} for o in org_ids])
    return {"kind": props.get("kind"), "certainty": props.get("certainty"), "howEnded": props.get("howEnded"),
            "inferenceBasis": props.get("inferenceBasis"), "note": props.get("note"),
            "organizations": [{"orgId": o, "name": names.get(o)} for o in org_ids], "organizationUndecided": not org_ids}


def _org_names(resource_driver, org_ids):
    if resource_driver is None or not org_ids:
        return {}
    rows = resource_driver.execute_query(ORG_NAMES, {"ids": sorted(org_ids)}).records
    return {r["orgId"]: r["name"] for r in rows}


def review_items(driver, client_id, database="neo4j", resource_driver=None):
    """本人のまわりの Pending を、事実ごとに原文の引用を添えて返す（読むだけ）。
    関わりには中身（content：種類・確度・終わり方・推定の根拠・注記・機関）を添える。resource_driver を渡せば機関の名前も引く。
    他の機関の書面の記録には、提供元（provider：職員が選んだ機関の名前と所在地）を添える。"""
    items = []
    with driver.session(database=database) as s:
        for row in s.execute_read(lambda tx: list(tx.run(PENDING_AROUND, c=client_id))):
            label, node = row["label"], row["node"]
            if label not in DECIDABLE:
                continue
            key = gw.key_of(label)
            quotes = s.execute_read(_quotes, label, key, node[key])
            item = {"label": label, "id": node[key], "origin": node.get("origin"), "quotes": quotes}
            if label == "Involvement":
                orgs = [r["orgId"] for r in s.execute_read(lambda tx: list(tx.run(INVOLVEMENT_ORGS, id=node[key])))]
                item["content"] = involvement_content(dict(node), orgs, _org_names(resource_driver, orgs),
                                                      _org_places(resource_driver, orgs) if resource_driver is not None else None)
            if label == "Record":  # 他の機関の書面の記録には、提供元を添える
                orgs = [r["orgId"] for r in s.execute_read(lambda tx: list(tx.run(RECORD_PROVIDERS, id=node[key])))]
                if orgs:
                    item["provider"] = provider_content(orgs, _org_places(resource_driver, orgs),
                                                        s.execute_read(provider_names, node[key]))
            else:  # 事実には、根拠の記録ごとの提供元を添える（書面から入った事実が、どの機関の書面かを見るため）
                by_record = s.execute_read(record_providers, [q["recordId"] for q in quotes])
                found = evidence_providers(by_record, _org_places(resource_driver, sorted({o for v in by_record.values() for o in v})))
                if found:
                    item["evidenceProviders"] = found
            items.append(item)
    return items
