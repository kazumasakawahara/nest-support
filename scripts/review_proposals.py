"""書き込みの案（未確定のもの）を点検し、一つずつ承認・差し戻しする（計画 N-44。2026-11-06 河原さん）。職員が手元で打つ。

- list：未確定（Pending）の一覧を古い順（registeredAt）に出す。本人は仮名（displayCode）で出す。実名は出さない。
  --code C-…… で本人に絞る。本人「―」は、どの本人にも結ばれていないもの（2026-11-11 河原さん）
- show：一件の中身を「対象の項目（正典の順。項目は SEMANTICS SEM-FIELD-01 の表示名、列挙値は表示名を添える）→ 根拠の引用（記録の quote）」の順に出す。
  伏せる項目（実名・かな・電話・住所・生年月日）と、ゲートが付ける項目（ID・状態・由来・登録日時・指紋）は出さない。
  関わりには、結ばれた機関の名前（資源の側から引く。無ければ「機関未確定」）も出す（2026-11-11 河原さん）
- 人（Person）の show には続柄（「この人は本人 C-…… の〈続柄〉」）と、その根拠の引用を出す。人の承認・差し戻しで、その人の未確定の
  続柄も一緒に変わり、結果に出す（正典 v0.14 §7。2026-11-12 河原さん。台帳 G-102）
- list の人の行は、本人の仮名を一度だけ出し、続柄（と状態）を添える。人の show で出す項目が無いときは、伏せているから出さないと書く
  （Claude Desktop での確かめの表示の気づき。2026-11-12 河原さん）
- 関わり（Involvement）の承認・差し戻しの結果にも、show と同じ言い回しで機関（「機関：名前（ID）」か「機関：機関未確定」）と、
  サービスの種類・終わり方の行を出す。名前は資源の側から引く（2026-11-12 河原さん。journal 2026-11-11 の論点 5）
- list の各行に、根拠の引用の冒頭を短く添える（記録はその引用、ほかは根拠の一つ目の引用。人は続柄の根拠の一つ目。記録の ID の順）。
  長ければ切る。どれを承認するか一覧で選べるように（2026-11-12 河原さん）
- 確度と情報源は、必ず並べて日本語の表示名で出す（list・show・approve・reject。例：「伝聞／家族・親族」）。根拠の記録の出どころ
  （他の機関の書面／他の機関の人から聞いた話／記録者の観察／機関の情報（出どころの記録なし））も出す（2027-01-01 河原さん。台帳 G-161・G-163）
- 失効の案（ChangeProposal。正典 v0.16。2027-01-01 河原さん。台帳 G-167）の show には、対象の事実の文、今と新しい終わりの日、
  終わりの日の出どころ、承認するとどう出るか、対象を登録したときの根拠の記録の件数を出す。承認の結果には、対象に書いた終わりの日を出す
- list --rejected：差し戻したものを、差し戻した順に理由と出す（台帳 G-91）
- list --withdrawn：取り消したものを、取り消した順に理由と出す（正典 v0.17。2027-01-01 河原さん。台帳 G-170）。理由を読めるのは、ここと show だけ
- 取り消しの案（ChangeProposal の Withdraw）の show には、取り消す対象と、一緒に取り消すもの・残すものを ID で出す
- withdraw：取り消しの案を、理由（--reason。必須。4〜200 字、一行。名前を書かない）を書いて承認する。approve は理由を受けないので、
  取り消しの案は approve では承認できない
- show は、取り消した後のもの（状態 Inactive）の中身も出す（間違えて取り消したときに、出し直すため）。取り消した日・人・理由も出す
- approve・reject：一件ずつ承認（Active）・差し戻し（Inactive）する。差し戻しには理由を一行添えられる（--reason。AuditLog の reason。名前を書かない）。ゲートの承認（nest.gate.approve）を通すので、
  AuditLog（Approve・Reject）が残る。自分で登録したものを承認したら selfApproval が付く（自己承認）
- まとめての承認はしない。ID の形から種類（ラベル）を決め、承認の対象でない ID は DB に触れる前に止める

使い方:
  uv run python scripts/review_proposals.py list
  uv run python scripts/review_proposals.py list --code C-……
  uv run python scripts/review_proposals.py show --id REC-…
  uv run python scripts/review_proposals.py approve --staff STF-… --id REC-…
  uv run python scripts/review_proposals.py approve --staff STF-… --id PER-… --code C-……   （人は、開いている本人の仮名を必ず渡す）
  uv run python scripts/review_proposals.py reject --staff STF-… --id REC-… [--reason "…"]
  uv run python scripts/review_proposals.py list --rejected
  uv run python scripts/review_proposals.py list --withdrawn
  uv run python scripts/review_proposals.py withdraw --staff STF-… --id CHP-… --reason "…"   （取り消しの案の承認）
"""
import argparse
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from nest import canon, ids, mcp_guard, semantics  # noqa: E402
from nest.gate import approve as ap  # noqa: E402
from nest.gate import review_window  # noqa: E402
from nest.gate import write as gw  # noqa: E402

# 有効な人に足した未確定の続柄も、人の行として出す（2027-01-02 河原さん。台帳 G-180）
PENDING = """MATCH (n) WHERE (n.status = 'Pending' OR (n:Person AND EXISTS { (n)-[:RELATED_TO {status: 'Pending'}]->(:Client) }))
  AND labels(n)[0] IN $labels
OPTIONAL MATCH (n)--(c:Client)
OPTIONAL MATCH (n)<-[:TOLD_BY]-(:Record)-[:ABOUT]->(t:Client)
OPTIONAL MATCH (n)-[:HAS_INVOLVEMENT]-(:Involvement)-[:CONCERNS]->(v:Client)
OPTIONAL MATCH (n)<-[:CONCERNS]-(:Involvement)-[:CONCERNS]->(w:Client)
OPTIONAL MATCH (n)-[r:RELATED_TO]->(rc:Client)
WITH n, [x IN collect(DISTINCT c.displayCode) + collect(DISTINCT t.displayCode) + collect(DISTINCT v.displayCode)
         + collect(DISTINCT w.displayCode) WHERE x IS NOT NULL] AS codes,
     collect(DISTINCT CASE WHEN r IS NULL THEN NULL ELSE {kind: r.kind, status: r.status, code: rc.displayCode} END) AS relations
RETURN labels(n)[0] AS label, n.origin AS origin, n.registeredAt AS at, codes, relations, n AS node,
       COLLECT { MATCH (n)-[:PROVIDED_BY]->(po:Organization) RETURN po.orgId ORDER BY po.orgId } AS providerOrgs,
       COLLECT { MATCH (n)-[p:PROVIDED_BY]->(po:Organization)
                 RETURN {nameInDocument: p.nameInDocument, searchedName: p.searchedName} ORDER BY po.orgId } AS providerNames,
       COLLECT { MATCH (n)-[:EVIDENCED_BY]->(ev:Record) RETURN ev.quote ORDER BY ev.recordId } AS evidenceQuotes,
       COLLECT { MATCH (n)-[:EVIDENCED_BY]->(ev:Record) RETURN [ev.certainty, ev.informantKind] ORDER BY ev.recordId } AS evidenceMarks,
       COLLECT { MATCH (n)-[rr:RELATED_TO]->(:Client) MATCH (re:Record) WHERE re.recordId IN rr.evidenceRecordIds
                 RETURN [re.certainty, re.informantKind] ORDER BY re.recordId } AS relationMarks,
       COLLECT { MATCH (n)-[rr:RELATED_TO]->(:Client) MATCH (re:Record) WHERE re.recordId IN rr.evidenceRecordIds
                 RETURN re.quote ORDER BY re.recordId } AS relationQuotes
ORDER BY at, label"""
SNIPPET = 24  # 一覧に添える引用の冒頭の字数
REJECTED = """MATCH (a:AuditLog {action: 'Reject'})-[:ACTED_BY]->(s:Staff)
WHERE $id IS NULL OR a.targetId = $id
RETURN a.targetLabel AS label, a.targetId AS id, a.at AS at, a.reason AS reason, s.staffId AS by
ORDER BY at, id"""
# 取り消したもの（正典 v0.17）。理由は、取り消しの案の Approve の記録一件にだけある。外したものは、同じ依頼の Inactivate の記録
WITHDRAWN = """MATCH (a:AuditLog {action: 'Approve', targetLabel: 'ChangeProposal'})-[:AUDIT_FOR]->(p:ChangeProposal {kind: 'Withdraw'})
MATCH (a)-[:ACTED_BY]->(s:Staff)
OPTIONAL MATCH (p)-[:ABOUT]->(c:Client)
OPTIONAL MATCH (i:AuditLog {action: 'Inactivate', requestId: a.requestId})
WITH a, p, s, c, i ORDER BY i.targetLabel, i.targetId
WITH a, p, s, c, [x IN collect({label: i.targetLabel, id: i.targetId}) WHERE x.id IS NOT NULL] AS items
RETURN p.changeProposalId AS id, p.targetLabel AS label, p.targetId AS target, c.displayCode AS code, a.at AS at,
       a.reason AS reason, s.staffId AS by, items
ORDER BY at, id"""
WITHDRAWN_FOR = """MATCH (i:AuditLog {action: 'Inactivate', targetId: $id})
MATCH (a:AuditLog {action: 'Approve', targetLabel: 'ChangeProposal', requestId: i.requestId})-[:ACTED_BY]->(s:Staff)
RETURN DISTINCT a.targetId AS proposal, a.at AS at, a.reason AS reason, s.staffId AS by ORDER BY at"""
SCHEMA = REPO / "docs" / "SCHEMA.md"
NOT_SHOWN = set(mcp_guard.SENSITIVE) | {"sourceHash", "documentHash", "quote"}  # quote は根拠の引用の行で出す
DASH = "本人「―」は、どの本人にも結ばれていないもの（本人の記録・関わりのどれともつながっていない）。承認の前に show で中身を見る"


def parse(argv):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list", help="未確定の一覧（古い順）")
    s.add_argument("--rejected", action="store_true", help="差し戻したものを理由と出す")
    s.add_argument("--withdrawn", action="store_true", help="取り消したものを理由と出す")
    s.add_argument("--code", help="本人の仮名（C-……）で絞る")
    s = sub.add_parser("show", help="一件の項目と根拠の引用")
    s.add_argument("--id", required=True)
    for name in ("approve", "reject"):
        s = sub.add_parser(name)
        s.add_argument("--staff", required=True, help="決める職員の ID（STF-…）")
        s.add_argument("--id", required=True)
        s.add_argument("--code", help="開いている本人の仮名（C-……）。人（PER-…）を決めるときは必ず渡す。その本人への続柄だけを変える")
        if name == "reject":
            s.add_argument("--reason", help="差し戻しの理由を一行（任意。名前を書かない）")
    s = sub.add_parser("withdraw", help="取り消しの案（CHP-…）を、理由を書いて承認する")
    s.add_argument("--staff", required=True, help="決める職員の ID（STF-…）")
    s.add_argument("--id", required=True)
    s.add_argument("--reason", required=True, help="取り消す理由を一行（4〜200 字。名前を書かない）")
    return p.parse_args(argv)


def is_display_code(code):
    body = code[2:] if code.startswith("C-") else ""
    return len(body) == gw.DISPLAY_CODE_LENGTH and all(ch in ids.DISPLAY_ALPHABET for ch in body)


def label_of(target_id):
    for label, prefix in ids.LABEL_PREFIX.items():
        if label in ap.DECIDABLE and ids.is_valid_id(target_id, prefix):
            return label
    return None


def _print_quotes(quotes, target_id=None, providers=None):
    """providers は、根拠の記録ごとの提供元の行（_evidence_provider_lines）。引用のすぐ下に出す。"""
    if not quotes:
        print("  根拠の引用：無い")
    for q in quotes:
        state = "" if q["recordId"] == target_id else (
            "・未確定。先に承認する" if q.get("status") == "Pending" else "・" + ap.gone_word(q.get("ended")) if q.get("status") == "Inactive" else "")
        print("  根拠 %s（確度／情報源：%s%s）：%s" % (q["recordId"], semantics.marks(q["certainty"], q["informantKind"]), state, q["quote"]))
        lines = (providers or {}).get(q["recordId"], [])
        for line in lines:
            print(line)
        source = semantics.source_of(q["informantKind"], q.get("provided") or bool(lines), q.get("told"), q.get("kind"))
        if source:
            print("  出どころ（根拠 %s）：%s" % (q["recordId"], source))


def _snippet(r):
    """一覧の行に添える引用の冒頭。記録はその引用、ほかは根拠の一つ目（人は続柄の根拠の一つ目）。"""
    quotes = ([r["node"].get("quote")] if r["label"] == "Record" else []) + list(r.get("evidenceQuotes") or []) \
        + list(r.get("relationQuotes") or [])
    quote = next((" ".join(q.split()) for q in quotes if q), None)
    if not quote:
        return "引用 無い"
    return "「%s」" % (quote if len(quote) <= SNIPPET else quote[:SNIPPET] + "…")


def _marks(r):
    """一覧の行に添える、確度と情報源（_snippet と同じ記録のもの。2027-01-01 河原さん。台帳 G-163）。"""
    node = r["node"]
    found = ([[node.get("certainty"), node.get("informantKind")]] if r["label"] == "Record" else []) \
        + list(r.get("evidenceMarks") or []) + list(r.get("relationMarks") or [])
    mark = next((m for m in found if m and m[0] and m[1]), None)
    return "確度／情報源 %s" % semantics.marks(mark[0], mark[1]) if mark else "確度／情報源 無い"


def _places(resource_driver, org_ids, open_resource=None):
    """機関の名前と所在地（資源の側。読むだけ）。資源の側を開けなくても、一覧と表示は止めない。"""
    if not org_ids:
        return {}
    if resource_driver is not None:
        return ap._org_places(resource_driver, org_ids)
    if open_resource is None:
        return {}
    from nest import resource_target
    try:
        with open_resource() as r:
            return ap._org_places(r, org_ids)
    except resource_target.Stop as e:
        print("（資源の側を読まなかった：%s）" % e)
        return {}
    except Exception:
        return {}


def _place(places, org_id):
    p = places.get(org_id)
    return "%s・所在地 %s" % (p["name"], p["location"]) if p else "名前を引けない"


def _detail_line(places, org_id, head):
    p = places.get(org_id)
    return ["  %s：%s" % (head, p["detail"])] if p else []


def _provider_lines(s, target_id, resource_driver, open_resource=None):
    """他の機関の書面の記録に、原文の提供元の名前と、職員が選んだ機関を並べて出す（L-ウ。2026-12-30 河原さんの条件 4）。"""
    orgs = s.execute_read(lambda tx: [r["orgId"] for r in tx.run(ap.RECORD_PROVIDERS, id=target_id)])
    if not orgs:
        return []
    places = _places(resource_driver, orgs, open_resource)
    names = s.execute_read(ap.provider_names, target_id)
    lines = ["  原文の提供元の名前：%s" % (names["nameInDocument"] or ap.NAME_NOT_HELD)]
    if names["searchedName"]:  # 原文の名前では候補を示せず、職員が窓に打った呼び名で探した（正典 v0.15）
        lines.append("  職員が打った呼び名：%s" % names["searchedName"])
    for o in orgs:
        lines.append("  提供元（職員が選んだ機関）：%s（%s）" % (_place(places, o), o))
        lines += _detail_line(places, o, "見分ける情報")
    return lines + ["  原文の提供元と、選んだ機関が違っていれば差し戻す（reject）"]


def when(at):
    """日時を、日本時間で出す（「2027-01-01 19:20（日本時間）」。2027-01-01 河原さん。台帳 G-173）。DB の日時は世界標準時で入っている。"""
    import datetime as dt
    import re
    from nest import semantics
    if at is None or at == "":
        return "―"
    native = at.to_native() if hasattr(at, "to_native") else at
    if isinstance(native, str):
        text = re.sub(r"(\.\d{6})\d+", r"\1", native.strip()).replace("Z", "+00:00")
        try:
            native = dt.datetime.fromisoformat(text)
        except ValueError:
            return native
    if not hasattr(native, "astimezone"):
        return str(native)
    if native.tzinfo is None:  # 時差の無い日時は、世界標準時とみる（ゲートは時差つきで書く）
        native = native.replace(tzinfo=dt.timezone.utc)
    return native.astimezone(semantics.JAPAN).strftime("%Y-%m-%d %H:%M") + "（日本時間）"


def _twin_lines(s, label, target_id):
    """記録と同じ内容で、前に差し戻した記録の ID・日付・理由（2026-12-31 河原さん。台帳 G-146）。
    理由の文は、受付（Claude Desktop）には返さず、承認する人がここ（端末）で見る。"""
    if label != "Record":  # 事実：同じ記録を根拠にする、前に取り消した・差し戻した同じ内容と、危険度の違う同じ禁忌（台帳 G-173）
        return review_window.twin_lines(label, s.execute_read(gw.fact_twins, label, target_id))
    return ["  前に差し戻した同じ内容の記録：%s（差し戻した日 %s）理由：%s" % (t["id"], gw.day(t["at"]), t["reason"] or "―（書いていない）")
            for t in s.execute_read(gw.rejected_twins, target_id)]


def _evidence_provider_lines(s, quotes, target_id, resource_driver, open_resource=None):
    """事実の根拠の記録ごとに、提供元（職員が選んだ機関）の一行（2026-12-31 河原さん。台帳 G-143）。{recordId: [行]}。
    提供元の無い記録（自分の記録）と、対象の記録そのものには、何も足さない。"""
    ids = [q["recordId"] for q in quotes if q["recordId"] != target_id]
    by_record = {rid: orgs for rid, orgs in s.execute_read(ap.record_providers, ids).items() if orgs}
    if not by_record:
        return {}
    places = _places(resource_driver, sorted({o for orgs in by_record.values() for o in orgs}), open_resource)
    out = {}
    for rid, orgs in by_record.items():
        out[rid] = ["  根拠 %s の提供元（職員が選んだ機関）：%s（%s）%s" % (
            rid, _place(places, o), o, "／見分ける情報：%s" % places[o]["detail"] if o in places else "") for o in orgs]
        names = s.execute_read(ap.provider_names, rid)  # 原文の名前と、職員が打った呼び名（正典 v0.15）
        out[rid].append("  根拠 %s の書面に書かれた名前：%s%s" % (rid, names["nameInDocument"] or ap.NAME_NOT_HELD,
                                                         "／職員が打った呼び名：%s" % names["searchedName"] if names["searchedName"] else ""))
    return out


def _list(d, code=None, resource_driver=None, open_resource=None):
    with d.session(database="neo4j") as s:
        rows = s.execute_read(lambda tx: [r.data() for r in tx.run(PENDING, labels=sorted(ap.DECIDABLE))])
    if code:
        rows = [r for r in rows if code in r["codes"]]
    places = _places(resource_driver, sorted({o for r in rows for o in r.get("providerOrgs") or []}), open_resource)
    print("未確定 %d 件（古い順%s）" % (len(rows), "・本人 %s" % code if code else ""))
    for r in rows:
        node_id = r["node"][gw.key_of(r["label"])]
        codes = list(dict.fromkeys(r["codes"]))  # 続柄と話した記録の両方から同じ本人に着くので、一度だけ出す
        line = "%s  %s  %s  %s  本人 %s" % (node_id, r["label"], r["origin"], when(r["at"]), "・".join(codes) or "―")
        if r["label"] == "Person":
            line += "  続柄 %s" % ("、".join("%s・%s" % (_relation_name(x["kind"]), x["status"]) for x in r.get("relations") or []) or "無い")
            if r["node"].get("status") == "Active":
                line += "  続柄だけが未確定（人は承認済み）"
        for o in r.get("providerOrgs") or []:  # 他の機関の書面の記録：職員が選んだ提供元
            line += "  提供元 %s" % ("%s・%s" % (_place(places, o), places[o]["detail"]) if o in places else "名前を引けない（%s）" % o)
        if r.get("providerOrgs"):  # 原文の名前と、職員が打った呼び名（正典 v0.15）。項目の無い古い線は「記録なし」
            names = (r.get("providerNames") or [{}])[0]
            line += "  原文の名前「%s」" % names["nameInDocument"] if names.get("nameInDocument") else "  %s" % ap.NAME_NOT_HELD
            if names.get("searchedName"):
                line += "  呼び名「%s」" % names["searchedName"]
        print(line + "  " + _marks(r) + "  " + _snippet(r))
    if not code and any(not r["codes"] for r in rows):
        print(DASH)
    return 0


def items_of(label, node):
    """承認の対象の項目を、正典の順（必須→任意）に [(項目の表示名, 出す値)] で返す。列挙値は「値（表示名）」。"""
    c = canon.load(SCHEMA)
    spec, names = c["personal"]["nodes"][label], semantics.enum_names()
    fields = semantics.field_names().get(label, {})
    out = []
    for key in spec["required"] + spec["optional"]:
        value = node.get(key)
        if key == gw.key_of(label) or key in NOT_SHOWN or value in (None, ""):
            continue
        if key == "text" and value == node.get("quote"):
            continue  # 引用と同じなら根拠の行で足りる
        enum = c["enumBindings"].get("%s.%s" % (label, key))
        if enum and value in names.get(enum, {}):
            value = "%s（%s）" % (value, names[enum][value])
        out.append((fields.get(key, key), value))
    return out


def _rejected(s, target_id=None):
    return s.execute_read(lambda tx: [r.data() for r in tx.run(REJECTED, id=target_id)])


def _print_rejected(r):
    print("  差し戻し %s（%s）理由：%s" % (when(r["at"]), r["by"], r["reason"] or "―（書いていない）"))


def _list_rejected(d):
    with d.session(database="neo4j") as s:
        rows = _rejected(s)
    print("差し戻したもの %d 件（差し戻した順）" % len(rows))
    for r in rows:
        print("%s  %s" % (r["id"], r["label"]))
        _print_rejected(r)
    return 0


def _item_name(item):
    return "続柄 %s" % item["id"] if item["label"] == "RELATED_TO" else "%s %s" % (item["label"], item["id"])


def _list_withdrawn(d):
    with d.session(database="neo4j") as s:
        rows = s.execute_read(lambda tx: [r.data() for r in tx.run(WITHDRAWN)])
    print("取り消したもの %d 件（取り消した順）" % len(rows))
    for r in rows:
        print("%s  本人 %s  対象 %s %s" % (r["id"], r["code"] or "―", r["label"], r["target"]))
        print("  取り消し %s（%s）理由：%s" % (when(r["at"]), r["by"], r["reason"] or "―（書いていない）"))
        others = [i for i in r["items"] or [] if i["id"] != r["target"]]
        if others:
            print("  一緒に取り消したもの %d 件：%s" % (len(others), "・".join(_item_name(i) for i in others)))
    if rows:
        print("  中身は、show --id で読める（取り消した後も出る）")
    return 0


def _siblings_line(kept, head):
    found = (kept or {}).get("siblings") or {"active": [], "pending": []}
    if not found["active"] and not found["pending"]:
        return None
    return "%s：有効 %d 件%s・未確定 %d 件%s" % (
        head, len(found["active"]), "（%s）" % "・".join(found["active"]) if found["active"] else "",
        len(found["pending"]), "（%s）" % "・".join(found["pending"]) if found["pending"] else "")


def _withdraw_lines(world, target_id):
    """取り消しの案（正典 v0.17）：取り消す対象と、一緒に取り消すもの・残すものを ID で出す。中身は、それぞれ show --id で読む。"""
    plan = ap.withdraw_plan(world)
    change = (world or {}).get("change") or {}
    out = ["  取り消す対象：%s %s" % (change.get("targetLabel"), change.get("targetId"))]
    if plan["errors"]:
        return out + ["  承認できない：%s" % e for e in plan["errors"]]
    out += ["  一緒に取り消すもの：%s %s" % (i["label"], i["id"]) for i in plan["items"][1:]]
    out += ["  一緒に外す続柄：Person %s（%s）" % (r["personId"], _relation_name(r["kind"])) for r in plan["relations"]]
    out += ["  終わりの日を決め直す：%s %s（今 %s → %s）" % (v["label"], v["id"], v["before"] or "無い", v["after"] or "無い") for v in plan["validTo"]]
    out += ["  " + x for x in ap.handover_back_lines(world, plan, (world or {}).get("today") or semantics.today(), names=False)]   # 交代の取り消し（人の ID で出す）
    out += ["  有効に戻る：%s %s" % (r["label"], r["id"]) for r in plan["restored"]]
    out += ["  失効に変わる：%s %s（今日から、失効として出る）" % (r["label"], r["id"]) for r in plan["expired"]]
    if plan["kept"]["facts"]:
        out.append("  ほかに有効な根拠がある事実：%d 件（有効のまま残る）" % plan["kept"]["facts"])
    out += ["  未確定のまま残る（後で差し戻す）：%s %s" % (k["label"], k["id"]) for k in plan["kept"]["pending"]]
    out += ["  未確定のまま残る失効の案（後で差し戻す）：%s" % c for c in plan["kept"]["pendingChanges"]]
    line = _siblings_line(plan["kept"], "  同じ書面から入った、ほかの記録")
    if line:
        out.append(line)
    out.append("  承認には理由が要る：withdraw --staff STF-… --id %s --reason \"…\"" % target_id)
    return out


def _relation_name(kind):
    return "%s（%s）" % (semantics.enum_names()["clientRelationKind"].get(kind, kind), kind)


def _relation_lines(relations):
    if not relations:
        return ["  続柄：無い"]
    names, out = semantics.enum_names(), []
    for r in relations:
        shown = names.get("status", {}).get(r["status"])
        status = "%s（%s）" % (r["status"], shown) if shown else r["status"]
        out.append("  続柄：この人は本人 %s の%s。状態 %s・確度 %s（%s）" % (
            r["code"], _relation_name(r["kind"]), status, r["certainty"], names["certainty"].get(r["certainty"], r["certainty"])))
        for e in r["evidence"]:
            state = "・未確定。先に承認する" if e.get("status") == "Pending" else "・" + ap.gone_word(e.get("ended")) if e.get("status") == "Inactive" else ""
            out.append("  続柄の根拠 %s（確度／情報源：%s%s）：%s" % (e["recordId"], semantics.marks(e["certainty"], e["informantKind"]), state, e["quote"]))
            source = semantics.source_of(e["informantKind"], e.get("provided"), e.get("told"), e.get("kind"))
            if source:
                out.append("  出どころ（続柄の根拠 %s）：%s" % (e["recordId"], source))
    return out


def _org_lines(s, resource_driver, target_id):
    orgs = s.execute_read(lambda tx: [r["orgId"] for r in tx.run(ap.INVOLVEMENT_ORGS, id=target_id)])
    if not orgs:
        return ["  機関：機関未確定"]
    names = ap._org_names(resource_driver, orgs)
    places = ap._org_places(resource_driver, orgs)  # 所在地と見分ける情報（2026-12-30 河原さん。台帳 G-134）
    lines = []
    for o in orgs:
        lines.append("  機関：%s（%s）" % (names.get(o) or "名前を引けない", o))
        if o in places:
            lines.append("  機関の所在地：%s／見分ける情報：%s" % (places[o]["location"], places[o]["detail"]))
    return lines


def _change_lines(row, node, quotes):
    """失効の案（正典 v0.16。台帳 G-167）：対象の事実の文と、終わりの日の行（承認の窓と同じ行。ap.change_lines）。"""
    if not row or not row.get("label"):
        return ["  対象：読めない（管理者が確かめる）"]
    name, shown, main = ap.change_subject(row["label"], dict(row.get("node") or {}))
    out = ["  対象：%s%s「%s」" % (name, "（%s）" % shown if shown else "", main or "")]
    out += ap.change_lines(row, node.get("payload"), quotes, semantics.today())
    out.append("  この%sを登録したときの根拠の記録：%d 件" % (name, row.get("registered") or 0))
    return out


def _handover_lines(world, quotes):
    """交代の案（正典 v0.18。台帳 G-183）：承認の窓と同じ行（ap.handover_lines）。名前は出さず、人の ID で出す。"""
    if not world or not world.get("prev"):
        return ["  対象：読めない（管理者が確かめる）"]
    return ["  %s" % line for line in ap.handover_lines(world, ap.handover_plan(world), quotes, semantics.today(), names=False)]


def _show(d, label, target_id, resource_driver=None, open_resource=None):
    with d.session(database="neo4j") as s:
        rows = s.execute_read(lambda tx: [r.data() for r in tx.run(
            "MATCH (n:%s {%s: $id}) RETURN n AS node" % (label, gw.key_of(label)), id=target_id)])
        if not rows:
            print("止めた：%s %s は無い" % (label, target_id))
            return 1
        quotes = s.execute_read(ap._quotes, label, gw.key_of(label), target_id)
        rejected = _rejected(s, target_id)
        orgs = _org_lines(s, resource_driver, target_id) if label == "Involvement" else []
        if label == "Person":
            orgs += _relation_lines(s.execute_read(ap.relations, target_id))
        if label == "Record":
            orgs += _provider_lines(s, target_id, resource_driver, open_resource)
        twins = _twin_lines(s, label, target_id)
        providers = _evidence_provider_lines(s, quotes, target_id, resource_driver, open_resource)
        change = s.execute_read(ap.change_target, target_id) if label == "ChangeProposal" else None
        world = s.execute_read(ap.withdraw_world, target_id) if change and change.get("kind") == "Withdraw" else None
        handed = s.execute_read(ap.handover_world, target_id) if change and change.get("kind") == "Handover" else None
        withdrawn = (s.execute_read(lambda tx: [r.data() for r in tx.run(WITHDRAWN_FOR, id=target_id)])
                     if dict(rows[0]["node"]).get("status") == "Inactive" else [])  # 取り消したものだけ、取り消しの日・人・理由を読む
    node = dict(rows[0]["node"])
    print("%s  %s  状態 %s  由来 %s" % (target_id, label, node.get("status"), node.get("origin")))
    items = items_of(label, node)
    if not items:  # 「無い」だけでは欠けているように読める（2026-11-12 河原さん）
        print("  項目：名前・かな・電話・住所・生年月日は、ここでは出さない。ほかに出す項目は無い")
    for key, value in items:
        print("  %s：%s" % (key, value))
    for line in orgs:
        print(line)
    if label == "ChangeProposal":
        for line in (_withdraw_lines(world, target_id) if node.get("kind") == "Withdraw" else
                     _handover_lines(handed, quotes) if node.get("kind") == "Handover" else _change_lines(change, node, quotes)):
            print(line)
    _print_quotes(quotes, target_id, providers)
    for line in twins:
        print(line)
    for r in rejected:
        _print_rejected(r)
    for r in withdrawn:  # 取り消した後も、中身はここで読める（出し直しのため）
        print("  取り消し %s（%s）取り消しの案 %s　理由：%s" % (when(r["at"]), r["by"], r["proposal"], r["reason"] or "―（書いていない）"))
    return 0


DECIDED_ITEMS = ("serviceTypeName", "howEnded")  # 関わりの承認の結果に添える項目（show と同じ行）


def _involvement_lines(d, target_id, resource_driver):
    with d.session(database="neo4j") as s:
        rows = s.execute_read(lambda tx: [r.data() for r in tx.run(
            "MATCH (n:Involvement {involvementId: $id}) RETURN n AS node", id=target_id)])
        out = _org_lines(s, resource_driver, target_id)
    names = semantics.field_names()["Involvement"]
    shown = {names.get(k, k) for k in DECIDED_ITEMS}
    out += ["  %s：%s" % (key, value) for key, value in items_of("Involvement", dict(rows[0]["node"]) if rows else {}) if key in shown]
    return out


def _decide(d, a, label, resource_driver=None, open_resource=None):
    target, rid = {"label": label, "id": a.id}, "req-review-" + uuid.uuid4().hex
    if a.cmd == "withdraw":  # 取り消しの案の承認（理由つき）。取り消しの案でなければ、ゲートが止める
        out = ap.approve_withdraw(d, a.staff, target, rid, a.reason)
    else:
        more = {"client_code": a.code} if label == "Person" else {}  # 人：開いている本人への続柄だけを変える（台帳 G-180）
        out = (ap.approve(d, a.staff, target, rid, **more) if a.cmd == "approve"
               else ap.reject(d, a.staff, target, rid, reason=a.reason, **more))
    if not out["ok"]:
        print("止めた：" + "；".join(out["errors"]))
        return 1
    only_relations = out.get("decided") == "relations"  # 続柄だけを変えた（有効な人の未確定の続柄など）。人を承認したと言わない
    if only_relations and a.cmd == "approve":
        print("承認した：%s %s の続柄 %d 本（人の状態は変えていない）" % (label, a.id, len(out.get("relations") or [])))
    elif only_relations:
        print("差し戻した：%s %s の続柄 %d 本（人の状態は変えていない。理由：%s）" % (
            label, a.id, len(out.get("relations") or []), a.reason or "―（書いていない）"))
    elif a.cmd in ("approve", "withdraw"):
        print("承認した：%s %s → Active" % (label, a.id))
        if out.get("selfApproval"):
            print("自己承認（自分で登録したもの）として記録した（selfApproval）")
    else:
        print("差し戻した：%s %s → Inactive（理由：%s）" % (label, a.id, a.reason or "―（書いていない）"))
    if out.get("remaining"):
        print("ほかの本人への未確定の続柄が %d 件残っている（その本人の仮名を --code に渡して、もう一度決める）" % out["remaining"])
    for c in out.get("changes") or []:  # 失効の案を承認したとき：対象に書いた終わりの日
        print("終わりの日を書いた：%s %s の終わりの日（validTo）を %s に（前は %s）" % (c["label"], c["id"], c["validTo"], c.get("before") or "無い"))
    h = out.get("handover")
    if h:  # 交代の案を承認したとき：前の人の終わりの日と、次の人の始まりの日（人は ID で）
        print("交代を当てた：前の人 %s の続柄（順位 %s）の終わりの日を %s に%s" % (
            h["previousPersonId"], h["rank"], h["until"],
            "、次の人 %s の続柄を %s から有効に" % (h["successorPersonId"], h["since"]) if h.get("successorPersonId") else "（次の人はいない）"))
        if h.get("personActivated"):
            print("次の人（新しい人）と、この本人への続柄も有効にした")
        for r in h.get("otherRanks") or []:
            print("次の人は、順位 %s のキーパーソンでもある（その続柄は残っている）" % r)
    gone = out.get("withdrawn")
    if gone:  # 取り消しの案を承認したとき：外したもの・決め直した終わりの日・残したもの（ID だけ）
        for i in gone["items"]:
            print("取り消した：%s %s → Inactive" % (i["label"], i["id"]))
        for r in gone["relations"]:
            print("続柄を外した：Person %s（%s）" % (r["personId"], _relation_name(r["kind"])))
        for v in gone["validTo"]:
            print("終わりの日を決め直した：%s %s（前は %s → %s）" % (v["label"], v["id"], v["before"] or "無い", v["after"] or "無い"))
        for h in gone.get("handovers") or []:   # 交代の取り消し（人の ID だけ）
            print("前の人 %s の終わりの日を空に戻した" % h["previousPersonId"] if h["previousRestored"] else ap.GONE_FOR_GOOD)
            if h.get("sameRank"):
                print("同じ順位（%s）の有効なキーパーソンが %d 人になった" % (h["rank"], h["sameRank"]))
            if h.get("successorPersonId"):
                print("次の人 %s のキーパーソン（順位 %s）の続柄を外した（人と、ほかの続柄は残っている）" % (h["successorPersonId"], h["rank"]))
        for r in gone["restored"]:
            print("有効に戻った：%s %s" % (r["label"], r["id"]))
        for r in gone.get("expired") or []:
            print("失効に変わった：%s %s（今日から、失効として出る）" % (r["label"], r["id"]))
        kept = gone["kept"]
        if kept["pending"]:
            print("未確定のまま残した %d 件（後で差し戻す）：" % len(kept["pending"]))
            for k in kept["pending"]:
                print("  %s  %s" % (k["id"], k["label"]))
        for c in kept.get("pendingChanges") or []:
            print("未確定のまま残した失効の案（後で差し戻す）：%s" % c)
        line = _siblings_line(kept, "同じ書面から入った、ほかの記録が残っている")
        if line:
            print(line + "。別人の書面なら、残りも一件ずつ取り消す")
    dependents = out.get("dependents") or []
    if dependents:  # 自動では差し戻さない（2026-12-31 河原さん。台帳 G-145）
        print("この記録を根拠にしている未確定の事実が %d 件ある。自動では差し戻していない。残りも差し戻すか、確かめる：" % len(dependents))
        for dep in dependents:
            print("  %s  %s" % (dep["id"], dep["label"]))
    for r in out.get("relations") or []:
        print("続柄も %s にした：本人 %s の%s" % (r["status"], r["code"], _relation_name(r["kind"])))
    if label == "Involvement":
        for line in _involvement_lines(d, a.id, resource_driver):
            print(line)
    if label == "Record":
        with d.session(database="neo4j") as s:
            lines = _provider_lines(s, a.id, resource_driver, open_resource)
        for line in lines[:-1]:
            print(line)
    with d.session(database="neo4j") as s:
        providers = _evidence_provider_lines(s, out["shown"], a.id, resource_driver, open_resource)
        twins = _twin_lines(s, label, a.id)
    _print_quotes(out["shown"], a.id, providers)
    for line in twins:
        print(line)
    return 0


def _run(d, a, resource_driver=None, open_resource=None):
    if a.cmd == "list":
        if a.withdrawn:
            return _list_withdrawn(d)
        return _list_rejected(d) if a.rejected else _list(d, a.code, resource_driver, open_resource)
    label = label_of(a.id)
    if a.cmd == "show":
        return _show(d, label, a.id, resource_driver, open_resource)
    return _decide(d, a, label, resource_driver, open_resource)


def main(argv=None, driver=None, resource_driver=None):
    a = parse(argv)
    if a.cmd == "list" and a.code is not None and not is_display_code(a.code):
        print("止めた：%r は本人の仮名（C-と 6 字）の形でない" % (a.code,))
        return 1
    if a.cmd != "list" and label_of(a.id) is None:
        print("止めた：%r は承認の対象の ID の形でない" % (a.id,))
        return 1
    if a.cmd in ("approve", "reject"):
        if a.code is not None and not is_display_code(a.code):
            print("止めた：%r は本人の仮名（C-と 6 字）の形でない" % (a.code,))
            return 1
        if label_of(a.id) == "Person" and a.code is None:
            print("止めた：人（PER-…）の承認・差し戻しには、開いている本人の仮名が要る（--code C-……）。その本人への続柄だけを変える。"
                  "何も変えていない")
            return 1
    if driver is not None:
        return _run(driver, a, resource_driver)
    from nest import connections, resource_target
    with connections.driver("personal") as d:
        if a.cmd in ("show", "approve", "reject") and label_of(a.id) == "Involvement":  # 機関の名前は資源の側から引く（読むだけ）
            try:  # 資源の側は、二つの DB の架空の印を確かめてから開く（D-1。台帳 G-137）
                with resource_target.driver(d) as r:
                    return _run(d, a, r)
            except resource_target.Stop as e:
                print("止めた：%s" % e)
                return 1
        # 書面の記録の提供元の名前と所在地は、要るときだけ資源の側から引く（読むだけ。開けなくても止めない）
        return _run(d, a, open_resource=lambda: resource_target.driver(d))


if __name__ == "__main__":
    sys.exit(main())
