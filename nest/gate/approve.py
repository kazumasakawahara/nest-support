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
import hashlib
import json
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
       toString(r.heardOn) AS heardOn, toString(r.aboutDate) AS aboutDate, toString(r.receivedOn) AS receivedOn,
       [(ea:AuditLog)-[:AUDIT_FOR]->(r) WHERE ea.action IN ['Inactivate', 'Reject'] | ea.action] AS ended
ORDER BY recordId"""
# ended は、その記録がどう終わったか（取り消し Inactivate・差し戻し Reject の記録の種類だけ。理由は読まない。台帳 G-174）
EVIDENCE = ("MATCH (t:%s {%s: $id})-[:EVIDENCED_BY]->(e:Record) RETURN e.recordId AS id, e.status AS status, "
            "[(ea:AuditLog)-[:AUDIT_FOR]->(e) WHERE ea.action IN ['Inactivate', 'Reject'] | ea.action] AS ended ORDER BY id")
# 人の続柄（正典 v0.14 §7。台帳 G-102）。未確定の続柄は、その人の承認・却下で一緒に変わる
RELATIONS = """MATCH (p:Person {personId: $id})-[r:RELATED_TO]->(c:Client)
WHERE $code IS NULL OR c.displayCode = $code
OPTIONAL MATCH (e:Record) WHERE e.recordId IN r.evidenceRecordIds
WITH r, c, e, EXISTS { (e)-[:PROVIDED_BY]->(:Organization) } AS provided, EXISTS { (e)-[:TOLD_BY]->() } AS told,
     [(ea:AuditLog)-[:AUDIT_FOR]->(e) WHERE ea.action IN ['Inactivate', 'Reject'] | ea.action] AS ended
WITH r, c, collect(e {.recordId, .quote, .certainty, .informantKind, .status, .kind, provided: provided, told: told, ended: ended,
                       heardOn: toString(e.heardOn), aboutDate: toString(e.aboutDate), receivedOn: toString(e.receivedOn)}) AS evidence
RETURN r.kind AS kind, r.status AS status, r.certainty AS certainty, c.displayCode AS code, evidence, r.rank AS rank
ORDER BY kind, code"""
RELATION_EVIDENCE = """MATCH (:Person {personId: $id})-[r:RELATED_TO {status: 'Pending'}]->(c:Client)
WHERE $code IS NULL OR c.displayCode = $code
UNWIND r.evidenceRecordIds AS rid
MATCH (e:Record {recordId: rid})
RETURN DISTINCT e.recordId AS id, e.status AS status,
       [(ea:AuditLog)-[:AUDIT_FOR]->(e) WHERE ea.action IN ['Inactivate', 'Reject'] | ea.action] AS ended ORDER BY id"""
CHANGE_RELATIONS = """MATCH (p:Person {personId: $id})-[r:RELATED_TO {status: 'Pending'}]->(c:Client)
WHERE $code IS NULL OR c.displayCode = $code
SET r.status = $status
RETURN r.kind AS kind, r.status AS status, r.certainty AS certainty, c.displayCode AS code ORDER BY kind, code"""


def relations(tx, person_id, code=None):
    """人の続柄を、根拠の記録の引用つきで返す（承認の画面と承認の出力が使う）。code（本人の仮名）を渡せば、その本人への続柄だけ。"""
    return [r.data() for r in tx.run(RELATIONS, id=person_id, code=code)]


# 人の承認・差し戻しは、開いている本人への続柄だけを変える（2027-01-02 河原さん。台帳 G-180。計画の 14 の直し 8）。
# その人の未確定の続柄を、本人ごとに数える。本人の指定が無いとき、二人以上の本人へのものがあれば止める
PERSON_SCOPE = """MATCH (p:Person {personId: $id})
OPTIONAL MATCH (p)-[r:RELATED_TO {status: 'Pending'}]->(c:Client)
RETURN p.status AS status, c.displayCode AS code, count(r) AS n"""
MANY_CLIENTS = "Person %s の未確定の続柄が、二人以上の本人にある。開いている本人の仮名を渡して、一人ずつ決める。何も変えていない"
NOT_HERE = "Person %s には、この本人への未確定の続柄が無い（ほかの本人への未確定の続柄が残っている）。何も変えていない"


def person_scope(tx, person_id, code=None):
    """人の状態と、未確定の続柄の数。返り値 {"status", "code"（開いている本人。決まらなければ None）, "here"（その本人への数）,
    "elsewhere"（ほかの本人への数）, "many"（指定が無く、二人以上の本人にある）}。人が無ければ None。読むだけ。"""
    rows = [dict(r) for r in tx.run(PERSON_SCOPE, id=person_id)]
    if not rows:
        return None
    by_code = {r["code"]: r["n"] for r in rows if r["code"] is not None and r["n"]}
    many = code is None and len(by_code) > 1
    if code is None and len(by_code) == 1:
        code = next(iter(by_code))
    here = by_code.get(code, 0) if code is not None else 0
    return {"status": rows[0]["status"], "code": code, "here": here, "elsewhere": sum(by_code.values()) - here, "many": many}


def person_mode(scope, action):
    """人を対象にした承認・差し戻しで、何を変えるか。返り値 (止める理由の型, 種類)。種類は person（人と、開いている本人への続柄）か
    relations（続柄だけ。人の状態・人の承認の記録は変えない）。"""
    if scope["many"]:
        return MANY_CLIENTS, None
    if scope["status"] == "Active":   # 有効な人に足した未確定の続柄（計画の 6 の (ウ)）
        return (None, "relations") if scope["here"] else ("%s %s は Pending でない（Active）", None)
    if scope["status"] != "Pending":
        return "%%s %%s は Pending でない（%s）" % scope["status"], None
    if scope["elsewhere"] and not scope["here"]:   # 続柄は、ほかの本人へのものだけ：承認でも止める（人だけを有効にしない。台帳 G-181）
        return NOT_HERE, None
    if action == "Reject" and scope["elsewhere"]:   # ほかの本人への続柄が残る：人は未確定のまま
        return None, "relations"
    return None, "person"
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


NO_REASON = "理由を書いて承認できるのは、取り消しの案だけ。何も変えていない"


def _change_errors(tx, target_id, expect, reason=None, withdraw=False):
    """変更の案を当てる直前の点検。返り値 (止める理由, 当てる内容 {label, id, validTo, before})。"""
    row = change_target(tx, target_id)
    where = "ChangeProposal %s" % target_id
    if row and row.get("kind") == "Withdraw":  # 取り消し（正典 v0.17）。対象は記録・失効の案のこともあるので、別に読む
        return _withdraw_errors(tx, target_id, row, expect, reason if withdraw else None)
    if withdraw:
        return [NO_REASON], None
    if row and row.get("kind") == "Handover":  # 交代（正典 v0.18）。対象は人なので、別に読む
        return _handover_errors(tx, target_id, expect)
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


# ---- 取り消し（正典 v0.17 §7。SEM-WDR-01。2027-01-01 河原さん。台帳 G-170） ----
# 読む所（withdraw_world）と、読んだものから外すものを決める所（withdraw_plan。DB を使わない）を分ける。
# 承認の直前の点検、承認の窓、端末の表示が、同じ二つを使う
REASON_MIN = 4  # 取り消しの理由の短すぎ（承認の窓と同じ）
DOMAINS = ("NgAction", "CarePreference", "KeyPerson", "Guardianship", "Certificate", "CareRole")  # 確認の領域（reviewDomain）
W_CHANGE = """MATCH (p:ChangeProposal {changeProposalId: $id})
OPTIONAL MATCH (p)-[:ABOUT]->(c:Client)
RETURN p.kind AS kind, p.status AS status, p.targetLabel AS targetLabel, p.targetId AS targetId, p.payload AS payload,
       c.clientId AS client, c.displayCode AS code"""
W_TARGET = """MATCH (t:%s {%s: $id})
OPTIONAL MATCH %s
OPTIONAL MATCH (t)-[:TARGETS]->(s)
RETURN t.status AS status, c IS NOT NULL AS mine, t AS node, t.kind AS kind, t.payload AS payload,
       labels(s)[0] AS subjectLabel, coalesce(s.ngActionId, s.carePreferenceId) AS subjectId, s.status AS subjectStatus,
       toString(s.validTo) AS subjectValidTo, s AS subject"""
W_DEPENDENTS = """MATCH (t)-[:EVIDENCED_BY]->(:Record {recordId: $id})
WHERE t.status IN ['Active', 'Pending']
OPTIONAL MATCH (t)-[:EVIDENCED_BY]->(e:Record)
WITH t, collect(e {id: e.recordId, status: e.status, certainty: e.certainty, quote: e.quote,
                   heardOn: toString(e.heardOn), aboutDate: toString(e.aboutDate)}) AS evidence
OPTIONAL MATCH (t)-[:TARGETS]->(s)
RETURN labels(t)[0] AS label, t AS node, t.status AS status, evidence, t.kind AS kind, t.payload AS payload,
       labels(s)[0] AS subjectLabel, coalesce(s.ngActionId, s.carePreferenceId) AS subjectId, s.status AS subjectStatus,
       toString(s.validTo) AS subjectValidTo, s AS subject"""
W_RELATIONS = """MATCH (p:Person)-[r:RELATED_TO]->(:Client {clientId: $client})
WHERE $id IN r.evidenceRecordIds AND r.status IN ['Active', 'Pending']
OPTIONAL MATCH (e:Record) WHERE e.recordId IN r.evidenceRecordIds
WITH p, r, collect(e {id: e.recordId, status: e.status}) AS evidence
RETURN p.personId AS personId, r.kind AS kind, r.status AS status, r.rank AS rank,
       toString(r.since) AS since, toString(r.until) AS until,
       p.familyName AS familyName, p.givenName AS givenName, evidence ORDER BY personId, kind"""
W_REVIEWS = """MATCH (v:Review {status: 'Active'})-[:CONFIRMS]->(:Record {recordId: $id})
OPTIONAL MATCH (v)-[:CONFIRMS]->(e:Record)
RETURN v.reviewId AS id, v.domain AS domain, v.status AS status, toString(v.reviewedAt) AS reviewedAt,
       collect(e {id: e.recordId, status: e.status}) AS confirms ORDER BY id"""
W_SIBLINGS = """MATCH (r:Record {recordId: $id}) WHERE r.documentHash IS NOT NULL
MATCH (o:Record {documentHash: r.documentHash})-[:ABOUT]->(:Client {clientId: $client})
WHERE o.recordId <> $id AND o.status IN ['Active', 'Pending']
RETURN o.recordId AS id, o.status AS status ORDER BY id"""
W_EXPIRES = """MATCH (p:ChangeProposal {kind: 'Expire', status: 'Active'})-[:TARGETS]->(s)
WHERE coalesce(s.ngActionId, s.carePreferenceId) IN $ids
OPTIONAL MATCH (:Staff)-[a:APPROVED]->(p)
RETURN coalesce(s.ngActionId, s.carePreferenceId) AS subject, p.changeProposalId AS id, p.payload AS payload,
       toString(max(a.at)) AS at ORDER BY at, id"""
W_PENDING = """MATCH (p:ChangeProposal {status: 'Pending'})-[:TARGETS]->(t:%s {%s: $id})
WHERE p.changeProposalId <> $change
RETURN p.changeProposalId AS id, p.kind AS kind ORDER BY id"""
# 続柄と関わりは、状態だけで数えない（2027-01-02 河原さん。台帳 G-176。正典 v0.18）：終えた続柄は有効のまま、終わりの日（until）を持つ。
# 終わりの日までは続き、翌日から終了。「今日」は日本の日付。後見は、終わり方が終了のものも数えない（スキルの数え方と同じ）
# 残りの数は「今日のもの」だけ（2027-01-02 河原さん。台帳 G-177）：始まりの日が空か今日以前で、終わりの日が空か今日以降。
# 禁忌・推奨ケアも、失効したもの（終わりの日が昨日以前。有効のまま）を数えない（2027-01-02 河原さん。台帳 G-178・G-179）。
# 始まりの日が先のものは W_LATER で別に読み、窓に「YYYY-MM-DD から始まる人が n 人」と出す。外す数（withdraw_plan）も同じ数え方
W_COUNTS = """MATCH (c:Client {clientId: $client})
WITH c, date({timezone: 'Asia/Tokyo'}) AS today
RETURN COUNT { (c)-[:MUST_AVOID]->(n:NgAction {status: 'Active'})
               WHERE n.validTo IS NULL OR n.validTo >= today } AS NgAction,
       COUNT { (c)-[:REQUIRES]->(p:CarePreference {status: 'Active'})
               WHERE p.validTo IS NULL OR p.validTo >= today } AS CarePreference,
       COUNT { (:Person)-[r:RELATED_TO {kind: 'KeyPerson', status: 'Active'}]->(c)
               WHERE (r.since IS NULL OR r.since <= today) AND (r.until IS NULL OR r.until >= today) } AS KeyPerson,
       COUNT { (i:Involvement {kind: 'Guardianship', status: 'Active'})-[:CONCERNS]->(c)
               WHERE i.howEnded IN ['Ongoing', 'Unknown'] AND (i.startDate IS NULL OR i.startDate <= today)
                 AND (i.endDate IS NULL OR i.endDate >= today) } AS Guardianship,
       COUNT { (c)-[:HAS_CERTIFICATE]->(:Certificate {status: 'Active'}) } AS Certificate,
       COUNT { (:CareRole {status: 'Active'})-[:ROLE_FOR]->(c) } AS CareRole"""
W_LATER = """MATCH (:Person)-[r:RELATED_TO {kind: 'KeyPerson', status: 'Active'}]->(:Client {clientId: $client})
WHERE r.since > date({timezone: 'Asia/Tokyo'})
RETURN 'KeyPerson' AS domain, toString(r.since) AS day
UNION ALL
MATCH (i:Involvement {kind: 'Guardianship', status: 'Active'})-[:CONCERNS]->(:Client {clientId: $client})
WHERE i.startDate > date({timezone: 'Asia/Tokyo'}) AND i.howEnded IN ['Ongoing', 'Unknown']
RETURN 'Guardianship' AS domain, toString(i.startDate) AS day"""
W_REVIEW_COUNTS = """MATCH (v:Review {status: 'Active'})-[:ABOUT]->(:Client {clientId: $client})
RETURN v.domain AS domain, count(v) AS n"""
SET_INACTIVE = "MATCH (t:%s {%s: $id}) WHERE t.status = 'Active' SET t.status = 'Inactive' RETURN count(t) AS n"
# 外す続柄は、計画（lines）にある線だけ（2027-01-02 河原さん。計画の 14 の直し 3。台帳 G-179・G-180）：取り消す記録が根拠の一覧にあり、
# 種類・順位・始まりの日・終わりの日が合う線。同じ人に同じ種類の線が二本あっても（順位 1 で終わり、順位 2 で続く、など）、もう一本には触らない。
# 日付まで同じ線は見分けられないので、同じ組の本数（$n）を添え、見つかった本数が合うときだけ書く。合わなければ一本も書かない
# （計画に無い線＝ほかに有効な根拠があって残す線に当たるとき、窓を出した時と本数が違うとき）
SET_RELATION_INACTIVE = """MATCH (p:Person {personId: $id})-[r:RELATED_TO {status: 'Active'}]->(:Client {clientId: $client})
WHERE r.kind = $kind AND $record IN r.evidenceRecordIds AND coalesce(r.rank, -1) = coalesce($rank, -1)
  AND coalesce(toString(r.since), '') = $since AND coalesce(toString(r.until), '') = $until
WITH collect(r) AS found
WHERE size(found) = $n
UNWIND found AS r
SET r.status = 'Inactive' RETURN count(r) AS n"""
# 交代の取り消し（決定 7。2027-01-02 河原さん。台帳 G-184）：その本人の、承認済みの交代・終わりの案（後の案があるかを見る）
W_HANDOVERS = """MATCH (p:ChangeProposal {kind: 'Handover', status: 'Active'})-[:ABOUT]->(:Client {clientId: $client})
RETURN p.changeProposalId AS id, p.payload AS payload ORDER BY id"""
# 前の人の続柄の終わりの日を空に戻す（状態は変えない）。交代で書いた終わりの日のままの、有効な一本だけ
SET_HANDOVER_PREV_BACK = """MATCH (:Person {personId: $person})-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND toString(r.until) = $until
SET r.until = null
RETURN count(r) AS n"""
# 次の人の、交代で有効になったキーパーソンの線を外す（人と、ほかの続柄は残す）
SET_HANDOVER_NEXT_OFF = """MATCH (:Person {personId: $person})-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND toString(r.since) = $since
SET r.status = 'Inactive'
RETURN count(r) AS n"""
# 前の人を戻したとき、同じ順位で期間が重なる人を数えるための、ほかの人の有効な続柄（止めない。窓と返事で知らせる。台帳 G-185）
W_HANDOVER_OTHERS = """MATCH (p:Person)-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND p.personId <> $prev
RETURN p.personId AS personId, toString(r.since) AS since, toString(r.until) AS until ORDER BY personId, since"""
SET_VALID_TO_AGAIN = "MATCH (t:%s {%s: $id}) WHERE t.status = 'Active' SET t.validTo = date($day) RETURN count(t) AS n"


def _rows(result):
    return [r.data() if hasattr(r, "data") else dict(r) for r in result]


def _plain(node):
    """DB の一件を、日付を文字にした辞書にする。"""
    return {k: (v if v is None or isinstance(v, (str, int, float, bool, list)) else str(v)) for k, v in dict(node or {}).items()}


def _subject(row):
    if not row.get("subjectLabel"):
        return None
    return {"label": row["subjectLabel"], "id": row["subjectId"], "status": row.get("subjectStatus"),
            "validTo": semantics.iso_day(row.get("subjectValidTo")), "node": _plain(row.get("subject"))}


def _day_of(payload):
    found = gv.payload_of(payload)
    return found["validTo"] if found else None


def withdraw_world(tx, change_id, row=None):
    """取り消しの案と、その対象のまわりの今の様子を読む（読むだけ）。返り値は withdraw_plan に渡す形。案が無ければ None。"""
    found = _rows(tx.run(W_CHANGE, id=change_id))
    if not found:
        return None
    c = found[0]
    label, target_id, client = c["targetLabel"], c["targetId"], c["client"]
    world = {"change": {"id": change_id, "kind": c["kind"], "status": c["status"], "targetLabel": label, "targetId": target_id,
                        "payload": c["payload"], "client": client, "code": c["code"]},
             "target": None, "dependents": [], "relations": [], "reviews": [], "siblings": [], "expires": {}, "pendingChanges": [],
             "counts": {}, "reviewCounts": {}, "later": {}, "today": semantics.today().isoformat(),
             "handovers": {}, "handoverOthers": []}
    if label not in gv.WITHDRAW_TARGETS:
        return world
    got = _rows(tx.run(W_TARGET % (label, gw.key_of(label), gw.WITHDRAW_MINE[label]), id=target_id, client=client))
    subjects = set()
    if got:
        t = got[0]
        world["target"] = {"label": label, "id": target_id, "status": t["status"], "mine": bool(t["mine"]), "node": _plain(t["node"])}
        if label == "ChangeProposal":
            world["target"].update(kind=t.get("kind"), day=_day_of(t.get("payload")),
                                   subject=None if t.get("kind") == "Handover" else _subject(t))   # 交代の案の対象は人。失効の対象ではない
            if world["target"]["subject"]:
                subjects.add(world["target"]["subject"]["id"])
    if label == "Record":
        for d in _rows(tx.run(W_DEPENDENTS, id=target_id)):
            item = {"label": d["label"], "id": dict(d["node"]).get(gw.key_of(d["label"])), "status": d["status"],
                    "node": _plain(d["node"]), "evidence": sorted(d["evidence"], key=lambda e: e["id"])}
            if d["label"] == "ChangeProposal":
                item.update(kind=d.get("kind"), day=_day_of(d.get("payload")), subject=None if d.get("kind") == "Handover" else _subject(d))
                if item["subject"]:
                    subjects.add(item["subject"]["id"])
            world["dependents"].append(item)
        order = {"NgAction": 0, "CarePreference": 1, "ChangeProposal": 9}
        world["dependents"].sort(key=lambda i: (order.get(i["label"], 5), i["label"], i["id"] or ""))
        world["relations"] = _rows(tx.run(W_RELATIONS, id=target_id, client=client))
        world["reviews"] = _rows(tx.run(W_REVIEWS, id=target_id))
        world["siblings"] = _rows(tx.run(W_SIBLINGS, id=target_id, client=client))
    else:
        world["pendingChanges"] = _rows(tx.run(W_PENDING % (label, gw.key_of(label)), id=target_id, change=change_id))
    handed = [target_id] if label == "ChangeProposal" and (world["target"] or {}).get("kind") == "Handover" else \
        [d["id"] for d in world["dependents"] if d["label"] == "ChangeProposal" and d.get("kind") == "Handover" and d["status"] == "Active"]
    for hid in handed:   # 承認済みの交代の案：前の人・次の人の今の続柄（名前は、窓の行にだけ使う）
        h = handover_world(tx, hid)
        if h:
            world["handovers"][hid] = {k: h.get(k) for k in ("id", "payload", "prev", "next", "prevNode", "nextNode", "prevLines", "nextLines")}
            found = gv.handover_payload_of(h.get("payload"))
            if found:   # 同じ順位の、ほかの人の有効な続柄（前の人を戻すと二人になるかを数える）
                world["handovers"][hid]["others"] = _rows(tx.run(W_HANDOVER_OTHERS, client=client, kind=found["kind"], rank=found["rank"],
                                                                 prev=h.get("prev")))
    if handed:
        world["handoverOthers"] = _rows(tx.run(W_HANDOVERS, client=client))
    for e in _rows(tx.run(W_EXPIRES, ids=sorted(subjects))) if subjects else []:
        world["expires"].setdefault(e["subject"], []).append({"id": e["id"], "day": _day_of(e["payload"]), "at": e["at"] or ""})
    counts = _rows(tx.run(W_COUNTS, client=client))
    world["counts"] = {k: (counts[0].get(k) or 0) for k in DOMAINS} if counts else {}
    world["reviewCounts"] = {r["domain"]: r["n"] for r in _rows(tx.run(W_REVIEW_COUNTS, client=client))}
    for r in _rows(tx.run(W_LATER, client=client)):   # 始まりの日が先の、有効なキーパーソンと後見（領域ごとに、始まりの日の一覧）
        world["later"].setdefault(r["domain"], []).append(semantics.iso_day(r["day"]))
    world["later"] = {d: sorted(days) for d, days in world["later"].items()}
    return world


def _active_others(evidence, record_id):
    return [e for e in evidence or [] if e.get("id") != record_id and e.get("status") == "Active"]


def _domain(label, node=None, kind=None):
    if label == "RELATED_TO":
        return "KeyPerson" if kind == "KeyPerson" else None
    if label == "Involvement":
        return "Guardianship" if (node or {}).get("kind") == "Guardianship" else None
    return label if label in DOMAINS else None


def _when(today, start=None, end=None, how_ended=None):
    """今日のものか（"now"）、始まりの日が先か（"later"）、終わっているか（"ended"）。残りの数（W_COUNTS）と同じ数え方：
    終わりの日までは続き、翌日から終了。後見は、終わり方が続いている（Ongoing・Unknown）ものだけ。日付が無ければ、今日のもの。"""
    start, end = semantics.iso_day(start), semantics.iso_day(end)
    if how_ended is not None and how_ended not in ("Ongoing", "Unknown"):
        return "ended"
    if today and end and end < today:
        return "ended"
    if today and start and start > today:
        return "later"
    return "now"


def _expire_stays(item, record_id):
    """承認済みの失効の案が、残る有効な根拠だけで出せるか（禁忌は見立てだけでない。終わりの日が、残る根拠の引用か日付と合う）。"""
    rest = _active_others(item.get("evidence"), record_id)
    if not rest:
        return False
    if (item.get("subject") or {}).get("label") == "NgAction" and all(e.get("certainty") == "Inference" for e in rest):
        return False
    return any(intake.date_source(item.get("day"), e.get("quote"), e.get("heardOn"), e.get("aboutDate")) for e in rest)


def withdraw_plan(world):
    """取り消しの案を承認したときに、外すもの・決め直す終わりの日・残すものを決める（DB を使わない）。
    返り値 {"errors", "stops", "items"（対象が先頭）, "relations", "validTo", "unchanged", "restored", "expired", "kept", "emptied",
    "unconfirmed", "later", "lines"}。lines は、外す続柄の一本ずつ（人・種類・順位・根拠の記録・始まりの日・終わりの日。relations と同じ順）。emptied は、今日のものが 0 件になる領域（外す数も残りの数も、今日のものだけで数える。2027-01-02 河原さん。
    台帳 G-177）。later は、その領域で、この後も残る「始まりの日が先」のものの始まりの日の一覧。restored は失効から有効に戻るもの、expired は有効から失効に変わるもの（後の失効の案を取り消して、過ぎた日に戻るとき）。
    止める理由に、事実の文・引用を入れない（ID だけ）。stops は、止める理由の種類（errors と同じ順。窓が日本語の文にするのに使う）。"""
    plan = {"errors": [], "stops": [], "items": [], "relations": [], "validTo": [], "unchanged": [], "restored": [], "expired": [],
            "kept": {"facts": 0, "pending": [], "pendingChanges": [], "siblings": {"active": [], "pending": []}},
            "emptied": [], "unconfirmed": [], "later": {}, "lines": [], "handovers": []}
    change = (world or {}).get("change") or {}
    where = "ChangeProposal %s" % change.get("id")
    label, target_id = change.get("targetLabel"), change.get("targetId")
    target = (world or {}).get("target")
    errors = plan["errors"]

    def stop(kind, text, **more):
        errors.append(text)
        plan["stops"].append(dict(more, kind=kind))
    if change.get("kind") != "Withdraw" or change.get("payload") != "{}" or label not in gv.WITHDRAW_TARGETS:
        stop("shape", "%s は、取り消しの案の形でない。何も変えていない。管理者が確かめる" % where)
        return plan
    what = gv.WITHDRAW_TARGETS[label]
    if not target or target.get("label") != label or target.get("id") != target_id:
        stop("missing", "%s の対象が無いか、案の項目と違う。何も変えていない。管理者が確かめる" % where)
        return plan
    if not target.get("mine"):
        stop("notMine", "%s の対象 %s は、この本人の%sでない。何も変えていない" % (where, target_id, gv.withdraw_not_mine(label)), label=label)
    elif target.get("status") != "Active":
        stop("notActive", "%s の対象 %s は有効でない（%s）。取り消せるのは、有効なものだけ。差し戻す" % (where, target_id, target.get("status")),
             status=target.get("status"))
    elif label == "ChangeProposal" and target.get("kind") not in ("Expire", "Handover"):
        stop("notExpire", "%s の対象 %s は失効の案でも交代の案でもない。取り消せる変更の案は、承認済みの失効の案と交代の案だけ。差し戻す"
             % (where, target_id))
    elif label == "ChangeProposal" and target.get("kind") == "Expire" and (target.get("subject") or {}).get("status") != "Active":
        stop("subjectNotActive", "%s の対象 %s は、失効の案の対象（禁忌・推奨ケア）が有効でない。取り消せない。差し戻す" % (where, target_id))
    if errors:
        return plan
    items = [{"label": label, "id": target_id}]
    removed = {}     # 領域ごとの、外す有効なもののうち、今日のものの数（終わったもの・始まりの日が先のものは数えない）
    later_out = {}   # 領域ごとの、外すもののうち、始まりの日が先のものの始まりの日
    today = world.get("today")
    gone = {}        # 失効の案が外れる対象 {対象の ID: (対象, {外れる失効の案の ID})}
    facts_out = set()
    back = {}        # 領域ごとの、今日のものに戻る数（失効から戻る禁忌・推奨ケア、交代の取り消しで戻る前の人）

    def handover_back(hid, by_record):
        """承認済みの交代の案を外す：前の人の終わりの日を空に戻し、次の人のキーパーソンの線を外す（決定 7。台帳 G-184）。
        同じ順位で、後に別の交代・終わりが承認されていれば止める。前の人の線が既に外れていれば、戻さない。"""
        h = (world.get("handovers") or {}).get(hid) or {}
        found = gv.handover_payload_of(h.get("payload"))
        if not found:
            stop("shape", "%s：交代の案 %s の中身を読めない。何も変えていない。管理者が確かめる" % (where, hid))
            return
        kind, rank, until, nxt = found["kind"], found["rank"], found["until"], found.get("successorPersonId")
        later = []
        for o in world.get("handoverOthers") or []:
            other = gv.handover_payload_of(o.get("payload"))
            if o.get("id") != hid and other and (other["kind"], other["rank"]) == (kind, rank) and other["until"] > until:
                later.append((other["until"], o["id"]))
        if later:
            newest = [i for _, i in sorted(later, reverse=True)]
            stop("laterHandover", "%s：交代の案 %s の後に、同じ順位（%d）の交代・終わりの案が承認されている（%s）。新しいものから順に取り消す。"
                 "何も変えていない" % (where, hid, rank, "・".join(newest)), ids=newest)
            return
        since = _next_day(until) if nxt else None
        open_again = [l for l in h.get("prevLines") or [] if l["kind"] == kind and l.get("rank") == rank and l["status"] == "Active"
                      and l.get("until") == until]
        going = [l for l in h.get("nextLines") or [] if l["kind"] == kind and l.get("rank") == rank and l["status"] == "Active"
                 and l.get("since") == since] if nxt else []
        restore = len(open_again) == 1
        remove = bool(nxt) and not by_record and len(going) == 1   # 記録の取り消しでは、次の人の線は記録と一緒に外れる
        plan["handovers"].append({"id": hid, "prev": h.get("prev"), "next": nxt, "kind": kind, "rank": rank, "until": until, "since": since,
                                  "restore": restore, "removeNext": remove})
        if remove:
            count(_domain("RELATED_TO", kind=kind), _when(today, since, going[0].get("until")), since)
        if restore and _when(today, open_again[0].get("since"), until) == "ended" and _when(today, open_again[0].get("since")) == "now":
            back[kind] = back.get(kind, 0) + 1

    def count(domain, when="now", start=None):
        if domain and when == "now":
            removed[domain] = removed.get(domain, 0) + 1
        elif domain and when == "later":
            later_out.setdefault(domain, []).append(semantics.iso_day(start))
    if label in ("NgAction", "CarePreference"):
        count(label, _when(today, end=(target.get("node") or {}).get("validTo")))
        plan["kept"]["pendingChanges"] = [p["id"] for p in world.get("pendingChanges") or []]
    elif label == "ChangeProposal" and target.get("kind") == "Handover":
        handover_back(target_id, False)
    elif label == "ChangeProposal":
        gone[target["subject"]["id"]] = (target["subject"], {target_id})
    else:
        expires = []
        for d in world.get("dependents") or []:
            if d.get("status") == "Pending":
                plan["kept"]["pending"].append({"label": d["label"], "id": d["id"]})
            elif d.get("status") != "Active":
                continue
            elif d["label"] == "ChangeProposal" and d.get("kind") == "Handover":   # 承認済みの交代の案も、一緒に外す
                items.append({"label": "ChangeProposal", "id": d["id"]})
                handover_back(d["id"], True)
            elif d["label"] == "ChangeProposal":
                expires.append(d)
            elif _active_others(d.get("evidence"), target_id):
                plan["kept"]["facts"] += 1
            else:
                items.append({"label": d["label"], "id": d["id"]})
                facts_out.add(d["id"])
                node = d.get("node") or {}
                if d["label"] == "Involvement":
                    count(_domain(d["label"], node), _when(today, node.get("startDate"), node.get("endDate"), node.get("howEnded") or ""),
                          node.get("startDate"))
                else:   # 禁忌・推奨ケアは、失効したもの（終わりの日が昨日以前）を、外す数に数えない
                    count(_domain(d["label"], node), _when(today, end=node.get("validTo")))
        for d in expires:
            subject = d.get("subject") or {}
            if subject.get("id") in facts_out or subject.get("status") != "Active":
                items.append({"label": "ChangeProposal", "id": d["id"]})   # 対象ごと外れる。終わりの日は決め直さない
            elif not _expire_stays(d, target_id):
                items.append({"label": "ChangeProposal", "id": d["id"]})
                gone.setdefault(subject["id"], (subject, set()))[1].add(d["id"])
        for r in world.get("relations") or []:
            if r.get("status") == "Pending":
                plan["kept"]["pending"].append({"label": "Person", "id": r["personId"]})
            elif r.get("status") != "Active":
                continue
            elif _active_others(r.get("evidence"), target_id):
                plan["kept"]["facts"] += 1
            else:
                plan["relations"].append({"personId": r["personId"], "kind": r["kind"]})
                plan["lines"].append({"personId": r["personId"], "kind": r["kind"], "rank": r.get("rank"), "record": target_id,
                                      "since": r.get("since"), "until": r.get("until")})
                count(_domain("RELATED_TO", kind=r["kind"]), _when(today, r.get("since"), r.get("until")), r.get("since"))
        for s in world.get("siblings") or []:
            if s.get("status") in ("Active", "Pending"):
                plan["kept"]["siblings"]["active" if s["status"] == "Active" else "pending"].append(s["id"])
    reviews_out = {}
    if label == "Record":
        for v in world.get("reviews") or []:
            if v.get("status") == "Active" and not _active_others(v.get("confirms"), target_id):
                items.append({"label": "Review", "id": v["id"]})
                reviews_out[v["domain"]] = reviews_out.get(v["domain"], 0) + 1
    for sid, (subject, out_ids) in sorted(gone.items()):
        rows = sorted((world.get("expires") or {}).get(sid) or [], key=lambda r: (r.get("at") or "", r["id"]))
        before = semantics.iso_day(subject.get("validTo"))
        if not rows or rows[-1]["day"] != before or not out_ids <= {r["id"] for r in rows}:
            stop("dayMismatch", "%s：%s %s の終わりの日が、承認済みの失効の案から決まる日と合わない。何も変えていない。管理者が確かめる"
                 % (where, subject.get("label"), sid), label=subject.get("label"))
            continue
        rest = [r for r in rows if r["id"] not in out_ids]
        after = rest[-1]["day"] if rest else None
        if after == before:
            plan["unchanged"].append({"label": subject["label"], "id": sid, "by": rest[-1]["id"]})
            continue
        plan["validTo"].append({"label": subject["label"], "id": sid, "before": before, "after": after})
        if semantics.expired(before, today) and not semantics.expired(after, today):
            plan["restored"].append({"label": subject["label"], "id": sid})
        elif semantics.expired(after, today) and not semantics.expired(before, today):
            plan["expired"].append({"label": subject["label"], "id": sid})
    if errors:
        return dict(plan, relations=[], lines=[], validTo=[], unchanged=[], restored=[], expired=[], items=[], handovers=[])
    for h in plan["handovers"]:   # 前の人を戻すと、同じ順位の有効な人が期間で重なるか（止めない。数だけ。台帳 G-185）
        if not h["restore"]:
            continue
        back_from = _next_day(h["until"])
        out_lines = {(l["personId"], l.get("since")) for l in plan["lines"] if (l["kind"], l.get("rank")) == (h["kind"], h["rank"])}
        if h["removeNext"]:
            out_lines.add((h["next"], h["since"]))
        others = [o for o in ((world.get("handovers") or {}).get(h["id"]) or {}).get("others") or []
                  if (o.get("until") is None or o["until"] >= back_from) and (o.get("personId"), o.get("since")) not in out_lines]
        if others:
            h["sameRank"] = len(others) + 1
    plan["items"] = items
    counts = world.get("counts") or {}
    # 失効の案が外れて、残る禁忌・推奨ケアが有効に戻る・失効に変わる分も、今日のものの数に入れる（台帳 G-179）
    for item in plan["expired"]:
        removed[item["label"]] = removed.get(item["label"], 0) + 1
    for item in plan["restored"]:
        back[item["label"]] = back.get(item["label"], 0) + 1
    counts = {d: counts.get(d, 0) + back.get(d, 0) for d in DOMAINS}
    plan["emptied"] = [d for d in DOMAINS if removed.get(d) and counts.get(d, 0) - removed[d] <= 0]
    for d in plan["emptied"]:   # 今日は 0 件になるが、始まりの日が先のものが残る領域（一緒に外れる先のものは除く）
        days = sorted(x for x in ((world.get("later") or {}).get(d) or []) if x)
        for x in later_out.get(d) or []:
            if x in days:
                days.remove(x)
        if days:
            plan["later"][d] = days
    review_counts = world.get("reviewCounts") or {}
    plan["unconfirmed"] = [d for d in DOMAINS if reviews_out.get(d) and d not in plan["emptied"]
                           and counts.get(d, 0) - removed.get(d, 0) <= 0 and review_counts.get(d, 0) - reviews_out[d] <= 0]
    return plan


def withdraw_mark(plan):
    """外すもの・決め直す日・残すものの指紋。窓を出した時と、書く直前とで同じかを比べる。"""
    import hashlib
    import json
    kept = {k: plan.get(k) for k in ("errors", "items", "relations", "validTo", "unchanged", "kept")}
    if plan.get("handovers"):   # 交代の取り消し：前の人が戻るか、次の人の線を外すか
        kept["handovers"] = plan["handovers"]
    return hashlib.sha256(json.dumps(kept, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def withdraw_reason_problem(reason):
    """取り消しの理由が使えないときの種類（empty・lines・short・long）。使えれば None。文は返さない。"""
    if not isinstance(reason, str) or not reason.strip():
        return "empty"
    if "\n" in reason or "\r" in reason:
        return "lines"
    if len(reason.strip()) < REASON_MIN:
        return "short"
    if len(reason.strip()) > REASON_MAX:
        return "long"
    return None


WITHDRAW_REASON = {"empty": "取り消しの承認には、理由が要る（職員が、窓か、端末の withdraw --reason で書く）。何も変えていない",
                   "lines": "取り消しの理由は一行で書く（改行は不可）。何も変えていない",
                   "short": "取り消しの理由が短すぎる（%d 字以上）。何も変えていない" % REASON_MIN,
                   "long": "取り消しの理由は %d 字まで。何も変えていない" % REASON_MAX}


def _withdraw_errors(tx, target_id, row, expect, reason):
    """取り消しの案を当てる直前の点検。返り値 (止める理由, 当てる内容)。"""
    problem = withdraw_reason_problem(reason)
    if problem:
        return [WITHDRAW_REASON[problem]], None
    world = withdraw_world(tx, target_id, row)
    plan = withdraw_plan(world)
    if plan["errors"]:
        return plan["errors"], None
    if expect is not None and expect.get("withdraw") != withdraw_mark(plan):
        return ["ChangeProposal %s で一緒に取り消すものが、窓を出した後に変わった。何も変えていない。もう一度、窓で確かめる" % target_id], None
    return [], {"withdraw": plan, "client": world["change"]["client"]}


def _apply_withdraw(tx, actor, plan, client, request_id, now, new_id):
    """取り消し：対象と一緒に外れるものを無効にし、一つずつ Inactivate の記録を書く。理由は書かない（取り消しの案の Approve にだけ）。"""
    def fail(what):
        raise gw.Rejected(["%s を無効にできなかった（同時に他の操作があった可能性）。何も変えていない" % what])
    for item in plan["items"]:
        label, key = item["label"], gw.key_of(item["label"])
        done = list(tx.run(SET_INACTIVE % (label, key), id=item["id"]))
        if not done or done[0]["n"] != 1:
            fail("%s %s" % (label, item["id"]))
        tx.run(gw.AUDIT_QUERY % (label, key), id=item["id"], actor=actor,
               props=gw.audit_props(new_id, now, "Inactivate", label, item["id"], request_id, "Human"))
    groups = {}   # 同じ組（人・種類・順位・記録・始まりの日・終わりの日）の本数。組の順は lines の順
    for r in plan["lines"]:
        key = (r["personId"], r["kind"], r["rank"], r["record"], r.get("since") or "", r.get("until") or "")
        groups[key] = groups.get(key, 0) + 1
    for (person, kind, rank, record, since, until), n in groups.items():   # 本数が合わなければ、全部をやめる
        done = list(tx.run(SET_RELATION_INACTIVE, id=person, client=client, kind=kind, rank=rank, record=record,
                           since=since, until=until, n=n))
        if not done or done[0]["n"] != n:
            fail("Person %s の続柄（外す線が、窓で確かめた本数と合わない）" % person)
        for _ in range(n):   # 監査の記録は、外した線の数だけ
            tx.run(gw.AUDIT_QUERY % ("Person", "personId"), id=person, actor=actor,
                   props=gw.audit_props(new_id, now, "Inactivate", "RELATED_TO", person, request_id, "Human"))
    for h in plan.get("handovers") or []:   # 交代の取り消し：次の人の線を外し、前の人の終わりの日を空に戻す
        line = {"client": client, "kind": h["kind"], "rank": h["rank"]}
        if h["removeNext"]:
            done = list(tx.run(SET_HANDOVER_NEXT_OFF, person=h["next"], since=h["since"], **line))
            if not done or done[0]["n"] != 1:
                fail("Person %s の続柄（交代で有効になった線）" % h["next"])
            tx.run(gw.AUDIT_QUERY % ("Person", "personId"), id=h["next"], actor=actor,
                   props=gw.audit_props(new_id, now, "Inactivate", "RELATED_TO", h["next"], request_id, "Human"))
        if h["restore"]:
            done = list(tx.run(SET_HANDOVER_PREV_BACK, person=h["prev"], until=h["until"], **line))
            if not done or done[0]["n"] != 1:
                fail("Person %s の続柄の終わりの日を空に戻せなかった" % h["prev"])
    for v in plan["validTo"]:
        done = list(tx.run(SET_VALID_TO_AGAIN % (v["label"], gw.key_of(v["label"])), id=v["id"], day=v["after"]))
        if not done or done[0]["n"] != 1:
            fail("%s %s の終わりの日" % (v["label"], v["id"]))


# ---- 交代（正典 v0.18 §7。SEM-HND-01。2027-01-02 河原さん。台帳 G-183） ----
# 読む所（handover_world）と、読んだものから決める所（handover_plan。DB を使わない）を分ける。
# 承認の直前の点検、承認の窓、端末の表示が、同じ二つを使う。名前が出るのは、窓と端末の行（handover_lines）だけ
HANDOVER = """MATCH (p:ChangeProposal {changeProposalId: $id})
OPTIONAL MATCH (p)-[:ABOUT]->(c:Client)
OPTIONAL MATCH (p)-[:TARGETS]->(t:Person)
RETURN p.changeProposalId AS id, p.kind AS kind, p.status AS status, p.payload AS payload, p.targetId AS targetId,
       t.personId AS prev, c.clientId AS client, c.displayCode AS code"""
HANDOVER_PERSON = "MATCH (n:Person {personId: $id}) RETURN n AS node, n.status AS status"
HANDOVER_LINES = """MATCH (:Person {personId: $person})-[r:RELATED_TO]->(:Client {clientId: $client})
RETURN r.kind AS kind, r.rank AS rank, r.status AS status, toString(r.since) AS since, toString(r.until) AS until
ORDER BY kind, rank, since"""
# 次の人の順位が、期間で重なる有効な人（前の人は除く。前の人は、その前の日で終わる）
HANDOVER_TAKEN = """MATCH (p:Person)-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND p.personId <> $prev AND (r.until IS NULL OR r.until >= date($from))
RETURN count(r) AS n"""
# 一組に入っている未確定の続柄（次の人の ID は、案の payload にだけある）
HANDOVER_HOLDS = """MATCH (p:ChangeProposal {kind: 'Handover', status: 'Pending'})-[:ABOUT]->(c:Client)
WHERE ($code IS NULL OR c.displayCode = $code) AND p.payload CONTAINS $person
RETURN p.changeProposalId AS id ORDER BY id"""
SET_LINE_UNTIL = """MATCH (:Person {personId: $person})-[r:RELATED_TO {kind: $kind, status: 'Active'}]->(:Client {clientId: $client})
WHERE r.rank = $rank AND r.until IS NULL
SET r.until = date($until)
RETURN count(r) AS n"""
SET_NEXT_LINE = """MATCH (:Person {personId: $person})-[r:RELATED_TO {kind: $kind, status: 'Pending'}]->(:Client {clientId: $client})
WHERE r.rank = $rank
SET r.status = $status
RETURN count(r) AS n"""
SET_NEXT_PERSON = "MATCH (n:Person {personId: $person}) WHERE n.status = 'Pending' SET n.status = $status RETURN count(n) AS n"
SET_NEXT_OTHER_LINES = """MATCH (:Person {personId: $person})-[r:RELATED_TO {status: 'Pending'}]->(:Client {clientId: $client})
SET r.status = $status
RETURN count(r) AS n"""
# 新しい人の、キーパーソンのほかの未確定の続柄（姉など）の根拠の引用。交代の窓の一行にだけ使う（返事・端末には出さない。台帳 G-184）
HANDOVER_NEXT_QUOTES = """MATCH (:Person {personId: $person})-[r:RELATED_TO {status: 'Pending'}]->(:Client {clientId: $client})
WHERE r.kind <> $kind
UNWIND r.evidenceRecordIds AS rid
MATCH (e:Record {recordId: rid})
RETURN DISTINCT e.quote AS quote ORDER BY quote"""
NAME_KEYS = ("familyName", "givenName", "familyNameKana", "givenNameKana")
HANDOVER_HELD = ("Person %s の未確定の続柄は、交代の案（%s）の一組に入っている。人からは、承認も差し戻しもできない。"
                 "交代の案（%s）を対象にして決める。何も変えていない")


def handover_hold(tx, person_id, code=None):
    """その人の未確定の続柄が、未確定の交代の案の一組に入っていれば、止める文。入っていなければ None。読むだけ。"""
    found = [r["id"] for r in tx.run(HANDOVER_HOLDS, person=person_id, code=code)]
    return HANDOVER_HELD % (person_id, "・".join(found), "・".join(found)) if found else None


def _next_day(day):
    from datetime import date, timedelta
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def _names_of(node):
    node = dict(node or {})
    return {k: node[k] for k in NAME_KEYS if node.get(k)}


def handover_world(tx, change_id):
    """交代の案と、前の人・次の人の今の様子。無ければ None。読むだけ。"""
    rows = _rows(tx.run(HANDOVER, id=change_id))
    if not rows:
        return None
    w = dict(rows[0])
    found = gv.handover_payload_of(w.get("payload"))
    nxt = (found or {}).get("successorPersonId")
    w.update(prevNode=None, prevLines=[], next=nxt, nextNode=None, nextLines=[], nextStatus=None, taken=0, elsewhere=0,
             nextEvidence=(None, [], None), nextQuotes=[])
    if not found or not w.get("prev") or not w.get("client"):
        return w
    person = _rows(tx.run(HANDOVER_PERSON, id=w["prev"]))
    w["prevNode"] = _names_of(person[0]["node"]) if person else None
    w["prevLines"] = _rows(tx.run(HANDOVER_LINES, person=w["prev"], client=w["client"]))
    if nxt:
        person = _rows(tx.run(HANDOVER_PERSON, id=nxt))
        w["nextNode"] = _names_of(person[0]["node"]) if person else None
        w["nextStatus"] = person[0]["status"] if person else None
        w["nextLines"] = _rows(tx.run(HANDOVER_LINES, person=nxt, client=w["client"]))
        since = _next_day(found["until"])
        taken = _rows(tx.run(HANDOVER_TAKEN, kind=found["kind"], client=w["client"], rank=found["rank"], prev=w["prev"], **{"from": since}))
        w["taken"] = taken[0]["n"] if taken else 0
        scope = person_scope(tx, nxt, w.get("code"))
        w["elsewhere"] = scope["elsewhere"] if scope else 0
        if w["nextStatus"] == "Pending":   # 新しい人：この本人への未確定の続柄の根拠の記録
            w["nextEvidence"] = evidence_state(tx, "Person", "personId", nxt, w.get("code"))
            w["nextQuotes"] = [r["quote"] for r in _rows(tx.run(HANDOVER_NEXT_QUOTES, person=nxt, client=w["client"], kind=found["kind"]))
                               if r.get("quote")]
    return w


def _line_key(l):
    return [l.get("kind"), l.get("rank"), l.get("status"), l.get("since"), l.get("until")]


def handover_plan(world):
    """読んだものから、交代を当てられるか・何を書くかを決める（DB を使わない）。返り値の errors が空なら当てられる。
    mark は、窓を出したときの様子の印（承認の直前に比べる）。名前・続柄の語は入れない。"""
    where = "ChangeProposal %s" % world.get("id")
    found = gv.handover_payload_of(world.get("payload"))
    out = {"id": world.get("id"), "errors": [], "prev": world.get("prev"), "next": world.get("next"), "client": world.get("client"),
           "code": world.get("code"), "kind": None, "rank": None, "until": None, "since": None, "activatePerson": False,
           "otherRanks": [], "mark": None}
    errors = out["errors"]
    if world.get("kind") != "Handover":
        errors.append("%s は、交代の案でない（%s）" % (where, world.get("kind")))
    if found is None:
        errors.append("%s の payload を読めない。差し戻して出し直す" % where)
    if not world.get("prev") or world.get("prev") != world.get("targetId") or not world.get("client"):
        errors.append("%s の対象（前の人）か本人が無いか、案の項目と違う。何も変えていない。管理者が確かめる" % where)
    if errors:
        return out
    kind, rank, until, nxt = found["kind"], found["rank"], found["until"], found.get("successorPersonId")
    since = _next_day(until) if nxt else None
    out.update(kind=kind, rank=rank, until=until, since=since)
    open_lines = [l for l in world["prevLines"] if l["kind"] == kind and l["rank"] == rank and l["status"] == "Active" and not l.get("until")]
    if len(open_lines) != 1:
        errors.append("%s の前の人の続柄（%s・順位 %d・有効・終わりの日が空）が一本に決まらない（%d 本）。差し戻して、今の様子から出し直す"
                      % (where, semantics.enum_names()["clientRelationKind"][kind], rank, len(open_lines)))
    elif open_lines[0].get("since") and until < open_lines[0]["since"]:
        errors.append("%s の終わりの日 %s が、前の人の続柄の始まりの日（%s）より前。差し戻す" % (where, until, open_lines[0]["since"]))
    if nxt:
        if nxt == world["prev"]:
            errors.append("%s の前の人と次の人が同じ人。差し戻す" % where)
        if world.get("nextStatus") not in ("Active", "Pending"):
            errors.append("%s の次の人が、有効でも未確定でもない（%s）。差し戻す" % (where, world.get("nextStatus") or "無い"))
        pending = [l for l in world["nextLines"] if l["kind"] == kind and l["rank"] == rank and l["status"] == "Pending"]
        if len(pending) != 1:
            errors.append("%s の次の人の未確定の続柄（%s・順位 %d）が一本に決まらない（%d 本）。差し戻して出し直す"
                          % (where, semantics.enum_names()["clientRelationKind"][kind], rank, len(pending)))
        elif pending[0].get("since") != since:
            errors.append("%s の次の人の続柄の始まりの日（%s）が、前の人の終わりの日の翌日（%s）でない。差し戻して出し直す"
                          % (where, pending[0].get("since"), since))
        if world.get("taken"):
            errors.append("%s：順位 %d に、期間の重なる有効な%sが、ほかに %d 人いる。差し戻すか、先にその人の終わりの案を出す"
                          % (where, rank, semantics.enum_names()["clientRelationKind"][kind], world["taken"]))
        if world.get("nextStatus") == "Pending":
            state, records, word = world.get("nextEvidence") or (None, [], None)
            if state == "pending":
                errors.append("%s の次の人の続柄の根拠の記録が未確定（%s）。先に根拠の記録を一件ずつ承認してから、この案を承認する"
                              % (where, "・".join(records)))
            elif state == "rejected":
                errors.append("%s の次の人の続柄の根拠の記録がすべて%s（%s）。この案は承認できない。差し戻す"
                              % (where, word or GONE_EITHER, "・".join(records)))
            out["activatePerson"] = True
        out["otherRanks"] = sorted({l["rank"] for l in world["nextLines"] if l["kind"] == kind and l["status"] == "Active"
                                    and l["rank"] != rank and (not l.get("until") or l["until"] >= since)})
    seen = json.dumps([world.get("payload"), sorted(_line_key(l) for l in world["prevLines"]),
                       sorted(_line_key(l) for l in world["nextLines"]), world.get("nextStatus"), world.get("taken")],
                      ensure_ascii=False, sort_keys=True, default=str)
    out["mark"] = hashlib.sha256(seen.encode("utf-8")).hexdigest()[:16]
    return out


def person_name(node):
    node = node or {}
    name = " ".join(x for x in (node.get("familyName"), node.get("givenName")) if x)
    kana = " ".join(x for x in (node.get("familyNameKana"), node.get("givenNameKana")) if x)
    if not name and not kana:
        return "名前の記録なし"
    return "%s（%s）" % (name, kana) if name and kana else name or kana


def _line_words(lines, today, status="Active"):
    """続柄の行の呼び名（今のものだけ。キーパーソンを先に）。"""
    names = semantics.enum_names()["clientRelationKind"]
    day = today.isoformat()
    now = [l for l in lines if l["status"] == status and (not l.get("until") or l["until"] >= day)]
    now.sort(key=lambda l: (l["kind"] != "KeyPerson", l["kind"], l.get("rank") or 0))
    return "・".join("%s（順位 %s）" % (names[l["kind"]], l["rank"]) if l.get("rank") is not None else names.get(l["kind"], l["kind"])
                     for l in now) or "なし"


def _memo_of(evidence):
    for e in evidence or []:
        found = intake.handover_of(e.get("quote") or "")
        if found:
            return found
    return None


def handover_lines(world, plan, evidence, today, names=True):
    """交代の案の行（承認の窓と端末が、同じ行を出す）。前の人・次の人・日付・今日の緊急時に出る人。名前は、窓の行にだけ出る
    （names が偽の端末は、名前の代わりに人の ID を出す）。"""
    until, since, rank = plan.get("until"), plan.get("since"), plan.get("rank")
    out = ["前の人：%s" % (person_name(world.get("prevNode")) if names else world.get("prev")),
           "　今の続柄：%s" % _line_words(world.get("prevLines") or [], today)]
    memo = _memo_of(evidence)
    if memo and memo.get("prev"):
        values = {v for v, words in semantics.relation_words().items() if memo["prev"] in words}
        kinds = {l["kind"] for l in world.get("prevLines") or [] if l["status"] == "Active"}
        if values and not values & kinds:
            out.append("【確かめてください】前の人の今の続柄は、補足メモの呼び方「%s」と合いません。" % memo["prev"])
    if until:
        out.append("前の人の終わりの日：%s（この日までは続く。翌日から終了）" % until)
    day = today.isoformat()
    if plan.get("next"):
        out.append("次の人：%s" % (person_name(world.get("nextNode")) if names else world.get("next")))
        if plan.get("activatePerson") and names and world.get("nextQuotes"):   # 名前の無い人を、引用で確かめる（窓だけ）
            out.append("　続柄の根拠の引用：%s" % "／".join("「%s」" % q for q in world["nextQuotes"]))
        if plan.get("activatePerson"):
            out.append("　続柄（未確定）：%s" % _line_words(world.get("nextLines") or [], today, "Pending"))
            out.append("次の人は新しい人（未確定）。承認すると、人と、この本人への続柄も有効になる")
        else:
            out.append("　今の続柄：%s" % _line_words(world.get("nextLines") or [], today))
        for other in plan.get("otherRanks") or []:
            out.append("次の人は、順位 %d のキーパーソンでもある（その続柄は残る）" % other)
        if since:
            out.append("次の人の始まりの日：%s（順位 %s）" % (since, rank))
        if until and since:
            out.append("承認すると、今日（%s）の緊急時には：%s" % (
                day, "前の人が出る（%s まで）。次の人は %s から出る" % (until, since) if day <= until
                else "次の人が出る（前の人は終了し、出ない）"))
    elif until:
        out.append("次の人：いない（終わりだけ）")
        out.append("承認すると、今日（%s）の緊急時には：%s" % (
            day, "前の人が出る（%s まで）。その後、この順位のキーパーソンはいなくなる" % until if day <= until
            else "この順位のキーパーソンは出ない（前の人は終了し、出ない）"))
    for e in plan.get("errors") or []:
        out.append("承認できない：%s" % e)
    if plan.get("errors"):
        out.append("この案は、承認できない。差し戻すか、そのままにして管理者が確かめる")
    return out


GONE_FOR_GOOD = "前の人は戻らない。キーパーソンがいなくなる"


def handover_back_lines(world, plan, today, names=True):
    """交代の取り消しの行（承認の窓と端末が、同じ行を出す）。前の人が戻るか・次の人の線・今日の緊急時に出る人。
    名前は、窓の行にだけ出る（names が偽の端末は、人の ID）。"""
    out, day = [], today.isoformat() if hasattr(today, "isoformat") else str(today)
    for h in plan.get("handovers") or []:
        w = (world.get("handovers") or {}).get(h["id"]) or {}
        who = person_name(w.get("prevNode")) if names else h["prev"]
        out.append("前の人：%s　%s" % (who, "終わりの日（%s）を空に戻す（また、順位 %s のキーパーソンになる）" % (h["until"], h["rank"])
                                   if h["restore"] else GONE_FOR_GOOD))
        if h.get("sameRank"):
            out.append("戻すと、順位 %s のキーパーソンが%sになる" % (h["rank"], "二人" if h["sameRank"] == 2 else " %d 人" % h["sameRank"]))
        if h["next"]:
            out.append("次の人：%s　キーパーソン（順位 %s）の続柄を外す（人と、ほかの続柄は残る）"
                       % (person_name(w.get("nextNode")) if names else h["next"], h["rank"]))
        shown = ("前の人が出る（次の人は外れ、出ない）" if h["next"] else "前の人が出る") if h["restore"] \
            else "この順位のキーパーソンは出ない（%s）" % GONE_FOR_GOOD
        out.append("承認すると、今日（%s）の緊急時には：%s" % (day, shown))
    return out


def _handover_errors(tx, target_id, expect):
    """交代の案を当てる直前の点検。前の線が窓で見たときと同じか、次の人の順位が期間で重ならないかを、同じトランザクションで確かめる。"""
    world = handover_world(tx, target_id)
    if world is None:
        return ["ChangeProposal %s が無い。何も変えていない" % target_id], None
    plan = handover_plan(world)
    errors = list(plan["errors"])
    if not errors and expect is not None and expect.get("handover") != plan["mark"]:
        errors.append("ChangeProposal %s の前の人・次の人の続柄が、窓を出した後に変わった。何も変えていない。もう一度、窓で確かめる" % target_id)
    return errors, {"label": "ChangeProposal", "id": target_id, "handover": plan}


def _one(tx, query, what, **params):
    done = list(tx.run(query, **params))
    if not done or done[0]["n"] != 1:
        raise gw.Rejected(["%sを書けなかった（同時に他の操作があった可能性）。何も変えていない" % what])


def _apply_handover(tx, plan):
    """前の人の続柄に終わりの日を書き（状態は変えない）、次の人の未確定の続柄を有効にする。次の人が新しい人なら、人と、
    この本人への未確定の続柄も有効にする。どれか一つでも書けなければ、全部やめる（同じトランザクション）。"""
    line = {"client": plan["client"], "kind": plan["kind"], "rank": plan["rank"]}
    _one(tx, SET_LINE_UNTIL, "前の人の続柄の終わりの日", person=plan["prev"], until=plan["until"], **line)
    if not plan.get("next"):
        return None
    _one(tx, SET_NEXT_LINE, "次の人の続柄", person=plan["next"], status="Active", **line)
    if plan.get("activatePerson"):
        _one(tx, SET_NEXT_PERSON, "次の人", person=plan["next"], status="Active")
        list(tx.run(SET_NEXT_OTHER_LINES, person=plan["next"], client=plan["client"], status="Active"))
        return plan["next"]   # 有効にした人（監査の記録を一件残す）
    return None


def _person_audit(tx, action, actor, person, request_id, now, new_id, reason=None):
    """交代の承認・差し戻しで状態の変わった人の、監査の記録を一件（案の記録と同じ requestId。続柄の分は足さない。
    2027-01-02 河原さん。台帳 G-184）。"""
    props = gw.audit_props(new_id, now, action, "Person", person, request_id, "Human")
    if action == "Approve":
        props["selfApproval"] = _self(tx, actor, "Person", person)
    if reason is not None:
        props["reason"] = reason
    tx.run(gw.AUDIT_QUERY % ("Person", "personId"), id=person, actor=actor, props=props)


def _reject_handover(tx, change_id):
    """交代の案の差し戻し：前の人の終わりも、次の人の続柄も入らない。次の人が新しい人なら、この本人への未確定の続柄も差し戻し、
    ほかの本人への未確定の続柄が残っていなければ、人も差し戻す（残っていれば、人は未確定のまま）。"""
    world = handover_world(tx, change_id)
    found = gv.handover_payload_of((world or {}).get("payload"))
    if not world or not found or not world.get("next") or not world.get("client"):
        return None
    list(tx.run(SET_NEXT_LINE, person=world["next"], client=world["client"], kind=found["kind"], rank=found["rank"], status="Inactive"))
    if world.get("nextStatus") == "Pending":
        list(tx.run(SET_NEXT_OTHER_LINES, person=world["next"], client=world["client"], status="Inactive"))
        if not world.get("elsewhere"):
            list(tx.run(SET_NEXT_PERSON, person=world["next"], status="Inactive"))
            return world["next"]   # 差し戻した人（監査の記録を一件残す）
    return None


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


def evidence_state(tx, label, key, target_id, code=None):
    """根拠の記録の状態。返り値は、いつも三つ（種類, 記録の ID の並び, 呼び名。2027-01-02 河原さん。台帳 G-176）。種類は pending（未確定がある）・rejected（有効なものが無く、すべて差し戻し済みか取り消し済み）・None（承認を止めない）。
    三つ目は、rejected のときの呼び名（取り消し済み・差し戻し済み・どちらか分からない）。
    承認の窓（L-エ。2027-01-01 河原さん。台帳 G-163）が、窓を出す前に同じ点検をするのに使う。読むだけ。
    人は、code（開いている本人の仮名）を渡せば、その本人への未確定の続柄の根拠だけを見る（2027-01-02 河原さん。台帳 G-180）。"""
    rows = list(tx.run(EVIDENCE % (label, key), id=target_id))
    if label == "Person":  # 人は、未確定の続柄の根拠の記録を見る（人が話した記録は見ない。2026-11-12 河原さん）
        rows = list(tx.run(RELATION_EVIDENCE, id=target_id, code=code))
    pending = [r["id"] for r in rows if r["status"] == "Pending"]
    if pending:
        return "pending", pending, None
    if rows and not any(r["status"] == "Active" for r in rows):
        words = {gone_word(_ended(r)) for r in rows}
        return "rejected", [r["id"] for r in rows], (words.pop() if len(words) == 1 else GONE_EITHER)
    return None, [], None


GONE_EITHER = "差し戻し済みか、取り消し済み"


def _ended(row):
    try:
        return row["ended"]
    except (KeyError, IndexError):
        return None


def gone_word(ended):
    """有効でなくなった記録の呼び名（2027-01-01 河原さん。台帳 G-174）。取り消したものは「取り消し済み」、差し戻したものは
    「差し戻し済み」。どちらか見分けられないときは、両方を並べる。"""
    ended = list(ended or [])
    return "取り消し済み" if "Inactivate" in ended else "差し戻し済み" if "Reject" in ended else GONE_EITHER


def _evidence_errors(tx, label, key, target_id, code=None):
    """承認の前に、根拠の記録の状態を確かめる。根拠の無い対象（記録・人など）は確かめることが無い。"""
    state = evidence_state(tx, label, key, target_id, code)
    kind, found, word = state
    word = word or GONE_EITHER
    if kind == "pending":
        return ["%s %s の根拠の記録が未確定（%s）。先に根拠の記録を一件ずつ承認してから、この対象を承認する"
                "（根拠が未確定のまま有効にしない。正典 §7）" % (label, target_id, "・".join(found))]
    if kind == "rejected":
        return ["%s %s の根拠の記録がすべて%s（%s）。この対象は承認できない。差し戻すか、新しい根拠で出し直す"
                % (label, target_id, word, "・".join(found))]
    return []


def _self(tx, actor, label, target_id):
    rows = list(tx.run("MATCH (a:AuditLog {action: 'Create', targetLabel: $label, targetId: $id})-[:ACTED_BY]->"
                       "(:Staff {staffId: $actor}) RETURN count(a) AS n", label=label, id=target_id, actor=actor))
    return bool(rows and rows[0]["n"])


def _change(tx, action, actor, label, key, target_id, request_id, now, new_id, reason=None, scope=None, mode="person"):
    """状態を変え、監査の記録を書く。人は、開いている本人（scope["code"]）への未確定の続柄も一緒に変え、続柄ごとに記録を残す。
    mode が relations のときは、続柄だけ（人の状態・人の承認の記録・承認の線は書かない。2027-01-02 河原さん。台帳 G-180）。"""
    self_approval = None
    if mode == "person":
        done = list(tx.run("MATCH (t:%s {%s: $id}) WHERE t.status = 'Pending' SET t.status = '%s' RETURN count(t) AS n"
                           % (label, key, NEW_STATUS[action]), id=target_id))
        if not done or done[0]["n"] != 1:
            raise gw.Rejected(["%s %s の状態を変えられなかった（同時に他の操作があった可能性）" % (label, target_id)])
        props = gw.audit_props(new_id, now, action, label, target_id, request_id, "Human")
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
        changed = [r.data() for r in tx.run(CHANGE_RELATIONS, id=target_id, status=NEW_STATUS[action], code=(scope or {}).get("code"))]
        if mode == "relations" and len(changed) != scope["here"]:
            raise gw.Rejected(["Person %s の続柄の状態を変えられなかった（同時に他の操作があった可能性）。何も変えていない" % target_id])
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


def _decide_all(tx, action, actor, targets, request_id, now, new_id, reason=None, expect=None, withdraw=False, code=None):
    """全件を先に確かめ、一件でもだめなら何も変えない。code は、開いている本人の仮名（人を対象にしたときだけ使う）。"""
    errors = []
    gw.actor_role(tx, actor, errors)
    origins, planned, people, rejected = [], {}, {}, set()
    if not errors:
        for label, key, target_id in targets:
            scope = person_scope(tx, target_id, code) if label == "Person" else None
            if scope:   # 人：何を変えるか（人と続柄か、続柄だけか）を先に決める
                stop, mode = person_mode(scope, action)
                errs = [stop % ((target_id,) if stop in (MANY_CLIENTS, NOT_HERE) else (label, target_id))] if stop else []
                held = None if errs else handover_hold(tx, target_id, scope["code"])
                if held:   # 交代の一組に入っている未確定の続柄は、人からは決められない（台帳 G-183）
                    errs = [held]
                origin = None
                if not errs:
                    people[target_id] = (scope, mode)
                    origin = (list(tx.run("MATCH (t:%s {%s: $id}) RETURN t.status AS status, t.origin AS origin" % (label, key),
                                          id=target_id)) or [{"origin": None}])[0]["origin"]
            else:
                errs, origin = _check(tx, action, actor, label, key, target_id)
            if not errs and action == "Approve":
                errs = _evidence_errors(tx, label, key, target_id, scope["code"] if scope else None)
            if not errs and action == "Approve" and label == "ChangeProposal":
                errs, planned[target_id] = _change_errors(tx, target_id, expect, reason, withdraw)
            elif not errs and withdraw:
                errs = [NO_REASON]
            elif not errs and action == "Reject" and label == "ChangeProposal":
                row = change_target(tx, target_id)
                if row and row.get("kind") == "Handover":
                    rejected.add(target_id)
            errors.extend(errs)
            origins.append(origin)
    if not errors and len(targets) > 1 and "AiExtracted" in origins:
        errors.append("AI 由来のものはまとめて承認・却下しない。一件ずつ、原文の引用と照らして決める（D9）")
    if errors:
        raise gw.Rejected(errors)
    shown, selfs, related, changes, decided = [], [], [], [], []
    for label, key, target_id in targets:
        shown.extend(_quotes(tx, label, key, target_id))
        kept = reason.strip() if withdraw else reason  # 取り消しの理由は、前後の空白を落として残す
        scope, mode = people.get(target_id, (None, "person"))
        self_approval, changed = _change(tx, action, actor, label, key, target_id, request_id, now, new_id, kept, scope, mode)
        if scope:   # 返事には、変えた種類と、ほかの本人への未確定の続柄の件数だけ（仮名・ID は入れない）
            decided.append({"decided": mode, "remaining": scope["elsewhere"]})
        selfs.append(self_approval)
        related.extend(changed)
        if planned.get(target_id) and "withdraw" in planned[target_id]:  # 取り消し（正典 v0.17 §7）
            _apply_withdraw(tx, actor, planned[target_id]["withdraw"], planned[target_id]["client"], request_id, now, new_id)
            changes.append(planned[target_id])
        elif planned.get(target_id) and "handover" in planned[target_id]:  # 交代（正典 v0.18 §7）
            person = _apply_handover(tx, planned[target_id]["handover"])
            if person:
                _person_audit(tx, "Approve", actor, person, request_id, now, new_id)
            changes.append(planned[target_id])
        elif target_id in rejected:   # 交代の案の差し戻し：次の人の続柄も入れない
            person = _reject_handover(tx, target_id)
            if person:
                _person_audit(tx, "Reject", actor, person, request_id, now, new_id, kept)
        elif planned.get(target_id):  # 変更の案を、同じトランザクションで対象に当てる（正典 v0.16 §7）
            _apply_change(tx, planned[target_id])
            changes.append(planned[target_id])
    dependents = [d for label, _, target_id in targets for d in pending_dependents(tx, label, target_id)] if action == "Reject" else []
    return shown, selfs, related, dependents, changes, decided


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


BAD_CODE = "開いている本人は、本人の仮名（C-と %d 字）で渡す。何も変えていない" % gw.DISPLAY_CODE_LENGTH


def is_display_code(code):
    body = code[2:] if isinstance(code, str) and code.startswith("C-") else ""
    return len(body) == gw.DISPLAY_CODE_LENGTH and all(ch in ids.DISPLAY_ALPHABET for ch in body)


def _run(action, driver, actor, raw_targets, request_id, now, new_id, database, out, reason=None, expect=None, withdraw=False, code=None):
    if not ids.is_valid_id(actor, "STF"):
        out["errors"].append("actorStaffId %r は職員の ID（STF-…）でなければならない" % (actor,))
    if not request_id:
        out["errors"].append("requestId が無い")
    if not raw_targets:
        out["errors"].append("対象が無い")
    if code is not None and not is_display_code(code):
        out["errors"].append(BAD_CODE)
    targets = _targets(raw_targets or [], out)
    if out["errors"]:
        return out
    try:
        with driver.session(database=database) as s:
            shown, selfs, related, dependents, changes, decided = s.execute_write(
                _decide_all, action, actor, targets, request_id, now or datetime.now(timezone.utc), new_id, reason, expect, withdraw, code)
    except gw.Rejected as e:
        out["errors"] = e.errors
        return out
    out.update(ok=True, shown=shown, count=len(targets), relations=related)
    if len(decided) == 1:   # 人を一人：変えた種類（person・relations）と、ほかの本人への未確定の続柄の件数
        out.update(decided[0])
    if action == "Reject":
        out["dependents"] = dependents
    if action == "Approve":
        out["selfApproval"] = selfs[0] if len(selfs) == 1 else selfs
    withdrawn = [c["withdraw"] for c in changes if "withdraw" in c]
    changes = [c for c in changes if "withdraw" not in c]
    handed = [c for c in changes if "handover" in c]
    changes = [c for c in changes if "handover" not in c]
    if changes:  # 変更の案を当てた対象（ラベル・ID・新しい終わりの日・前の終わりの日）
        out["changes"] = changes
    if handed:  # 交代を当てた（人の ID・順位・日付だけ。名前・続柄の語は入れない）
        h = handed[0]["handover"]
        out["handover"] = {"previousPersonId": h["prev"], "successorPersonId": h["next"], "rank": h["rank"], "until": h["until"],
                           "since": h["since"], "personActivated": h["activatePerson"], "otherRanks": h["otherRanks"]}
    if withdrawn:  # 取り消しで外したもの（ラベルと ID、決め直した終わりの日、残したもの）。事実の文・理由は入れない
        out["withdrawn"] = {k: withdrawn[0][k] for k in ("items", "relations", "validTo", "restored", "expired", "kept")}
        if withdrawn[0].get("handovers"):   # 交代の取り消し（人の ID と順位だけ。名前・日付は入れない）
            out["withdrawn"]["handovers"] = [dict({"id": h["id"], "previousPersonId": h["prev"], "successorPersonId": h["next"],
                                                   "rank": h["rank"], "previousRestored": h["restore"]},
                                                  **({"sameRank": h["sameRank"]} if h.get("sameRank") else {}))
                                             for h in withdrawn[0]["handovers"]]
    return out


def approve(driver, actor_staff_id, target, request_id, now=None, new_id=ids.new_id, database="neo4j", expect=None, client_code=None):
    """一件を承認する。出力の shown に、その事実の原文の引用を並べる。
    client_code は、開いている本人の仮名（任意。人を対象にしたときだけ使う。2027-01-02 河原さん。台帳 G-180）：その本人への未確定の
    続柄だけを変える。無いとき、未確定の続柄が二人以上の本人にあれば止める。有効な人は、未確定の続柄だけを承認する（出力の decided が
    relations）。出力の remaining は、ほかの本人への未確定の続柄の件数。
    expect は、変更の案（ChangeProposal）を承認するときに、承認の画面が見た対象の今の終わりの日（{"validTo": 日付 | None}）。
    渡すと、書く直前に同じかを確かめ、違えば何も変えない。
    取り消しの案は、ここでは承認できない（理由が要る。approve_withdraw を使う）。"""
    out = {"ok": False, "errors": [], "requestId": request_id, "action": "Approve", "target": target}
    if not isinstance(target, dict):
        out["errors"].append("承認は一件ずつ（{label, id}）。一覧は渡せない")
        return out
    return _run("Approve", driver, actor_staff_id, [target], request_id, now, new_id, database, out, expect=expect, code=client_code)


def approve_withdraw(driver, actor_staff_id, target, request_id, reason, now=None, new_id=ids.new_id, database="neo4j", expect=None):
    """取り消しの案を、理由を添えて承認する（正典 v0.17 §7。2027-01-01 河原さん。台帳 G-170）。対象と一緒に外れるものを、同じ
    トランザクションで無効にする。reason は 4〜200 字、一行（職員が、窓か端末で書く）。取り消しの案の Approve の記録一件にだけ残る。
    expect は {"withdraw": withdraw_mark の指紋}（承認の窓が見た、外すもの）。渡すと、書く直前に同じかを確かめ、違えば何も変えない。
    取り消しの案でないものには使えない。出力の withdrawn に、外したもの・決め直した終わりの日・残したもの（ラベルと ID）。"""
    out = {"ok": False, "errors": [], "requestId": request_id, "action": "Approve", "target": target}
    if not isinstance(target, dict):
        out["errors"].append("承認は一件ずつ（{label, id}）。一覧は渡せない")
        return out
    return _run("Approve", driver, actor_staff_id, [target], request_id, now, new_id, database, out, reason=reason, expect=expect,
                withdraw=True)


def reject(driver, actor_staff_id, target, request_id, now=None, new_id=ids.new_id, database="neo4j", reason=None, client_code=None):
    """一件を却下（差し戻し）する。reason は任意の一行（AuditLog の reason。名前を書かない）。
    client_code は approve と同じ。人を対象にしたとき、ほかの本人への未確定の続柄が残っていれば、人の状態は変えず、開いている本人への
    続柄だけを差し戻す（出力の decided が relations）。"""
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
    return _run("Reject", driver, actor_staff_id, [target], request_id, now, new_id, database, out, reason, code=client_code)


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
