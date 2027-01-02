"""ゲートの検証（N-15。約束 4-3・4-4、ADR-001 D6）。DB には触れない。

依頼の形：
  {"requestId", "actorStaffId", "nodes": [{"ref", "label", "origin", "properties"}],
   "relationships": [{"type", "from", "to", "properties"}]}
  リレーションの両端は、同じ依頼のノードの ref か、既にあるノード {"label", "id"}。

規則（正典 docs/SCHEMA.md の machine-check JSON から読む）：
- ラベル・リレーションは正典にあるものだけ。旧い名前（PROHIBITED など）は読み替えずに止める
- 項目名は正典にあるものだけ。snake_case などの別の綴りは直さずに止める（tsunagu-net は直すが、nest-support は止める。計画 N-15）
- 列挙値で直すのは、大文字・小文字の違いと、確度の日本語名だけ。直したことを返す。ほかの値（riskLevel の「高」など）は止める
- ID・registeredAt・status・origin の外の共通項目・sourceHash はゲートが付ける。依頼に含まれていたら止める
  （Organization の orgId は資源の側の ID なので依頼で渡す。linkedAt はゲートが付ける）
- 埋め込みの項目（名前が embedding で始まる・終わる）は止める（D10）
- 日付は正典の types のとおり。形の違うもの・時差の無い日時は補わずに止める
- 後見の類型は kind が Guardianship の関わりにだけ書ける。kind が Guardianship の関わりには類型が要る（2026-12-30 河原さん。台帳 G-130）
- 新しい禁忌（NgAction）には根拠の記録（EVIDENCED_BY → Record）が一つは要る（台帳 G-52 (7)）。推奨ケア（CarePreference）も由来によらず同じ（台帳 G-63）
- 終わり方 Transitioned は、任意後見受任者（guardianshipType VoluntaryGuardianshipContracted）と任意代理（kind AgencyContract）の関わりにだけ書ける（正典 v0.8。台帳 G-62）
- 住所からの推定（inferenceBasis を持つ関わり）で作れる種類は Consultation と Administrative だけ。契約や選任で決まる関わりは住所から推し量れない（台帳 G-62・G-57）
- AI 由来（origin AiExtracted）のノードは Pending で作る。ほかは Active。機関の写し（Organization。公開 ID への参照）だけは AI 由来でも Active（止まる点 4。台帳 G-59）。返す nodes に status を添え、書き込み（N-20）がそれを使う（約束 4-5。N-16）
- AI 由来の新しい人（Person）は、同じ依頼の中で TOLD_BY の終点か、CONCERNS の終点か、RELATED_TO の始点のどれかであること。
  入口の点検を通らない道でも同じ規則が働くように、ここにも置く（確認点 L-0 の決めごと 11。2026-11-10 河原さん）。人が登録する人は対象にしない
- 確認の記録（Review）は人の記録（Human）。依頼の職員の REVIEWED、本人への ABOUT、記録への CONFIRMS が要る（N-20a）
- 保存の判断（RetentionDecision）は人の記録（Human）。本人一人に DECIDES_ON 一本で結ぶ。書けるのは Administrator だけ（write が確かめる。N-32）
- 既にあるノードは {"label", "id"} だけで指す。名前を添えたり名前で指したりしたら止める（D8。N-16）
- 変更の案（ChangeProposal。正典 v0.16。台帳 G-167）：AI 由来だけ（いつも未確定で入る）。kind は Expire、対象は禁忌か推奨ケア、
  payload は {"validTo": 実在する日} だけ。本人への ABOUT 一本、対象への TARGETS 一本（項目と同じもの）、根拠の記録への EVIDENCED_BY が一本以上
- 情報提供の書面の記録：PROVIDED_BY を持つ記録は providerCertainty を持ち、certainty は receiver_certainty の値に限る。
  PROVIDED_BY の無い記録は providerCertainty を持たない。documentHash は SHA-256 の 16 進 64 字
手本：tsunagu-net の tsunagu/gate/validate.py（読むだけ）。
"""
import datetime as dt
import json
import re
from pathlib import Path

from nest import canon, ids, semantics
from nest.gate.intake import receiver_certainty

REPO = Path(__file__).resolve().parents[2]
SCHEMA = REPO / "docs" / "SCHEMA.md"
GATE_ONLY_LABELS = {"AuditLog"}
GATE_ONLY_RELATIONSHIPS = {"AUDIT_FOR", "ACTED_BY", "APPROVED"}
GATE_MANAGED = {"registeredAt", "status", "origin", "sourceHash"}
GATE_MANAGED_REL = {"CONTRADICTS": {"raisedAt", "resolvedAt", "resolution", "resolvedBy"},
                    "EVIDENCED_BY": {"linkedBy", "at"}}
EXTERNAL_ID_PROP = {"Organization": "orgId"}
GATE_MANAGED_BY_LABEL = {"Organization": {"linkedAt"}}
# 確度の日本語名（tsunagu-net の SEMANTICS ENU-03 と同じ。nest-support の SEMANTICS ができたらそちらから読む。N-27）
# 住所からの推定で作れる関わりの種類（2026-11-05 河原さん。台帳 G-62）
INFERABLE_KINDS = ("Consultation", "Administrative")
# 確度の日本語の表示名 → 値。表示名は docs/SEMANTICS.md SEM-ENUM-01 から読む（台帳 G-47）
CERTAINTY_JA = {name: value for value, name in semantics.enum_names()["certainty"].items()}
EMBEDDING = re.compile(r"^embedding|embedding$", re.I)
FULL_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DOCUMENT_HASH = re.compile(r"^[0-9a-f]{64}$")


class _Checker:
    def __init__(self):
        self.c = canon.load(SCHEMA)
        self.personal = self.c["personal"]
        self.bindings = self.c["enumBindings"]
        self.types = self.c.get("types", {})
        self.errors, self.corrections = [], []

    def _lookup(self, table, owner, prop):
        return table.get("%s.%s" % (owner, prop)) or table.get("*.%s" % prop)

    def check_value(self, where, owner, prop, value):
        enum = self._lookup(self.bindings, owner, prop)
        if enum is None:
            return value
        allowed = self.c["enums"][enum]
        if value in allowed:
            return value
        fixed = None
        if isinstance(value, str):
            fixed = next((a for a in allowed if a.lower() == value.strip().lower()), None)
            if fixed is None and enum == "certainty":
                fixed = CERTAINTY_JA.get(value.strip())
        if fixed:
            self.corrections.append("%s: %s.%s の値 %r を %r に直した" % (where, owner, prop, value, fixed))
            return fixed
        self.errors.append("%s: %s.%s の値 %r は列挙値 %s に無い（推測で読み替えない）" % (where, owner, prop, value, enum))
        return value

    def check_type(self, where, owner, prop, value):
        typ = self._lookup(self.types, owner, prop)
        if typ == "Date":
            if isinstance(value, str) and FULL_DATE.match(value):
                try:
                    return dt.date.fromisoformat(value)
                except ValueError:
                    pass
            if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
                return value
            self.errors.append("%s: %s.%s の値 %r は日付（YYYY-MM-DD の実在する日）でない" % (where, owner, prop, value))
        elif typ == "DateTime":
            parsed = value if isinstance(value, dt.datetime) else None
            if isinstance(value, str):
                try:
                    parsed = dt.datetime.fromisoformat(value)
                except ValueError:
                    parsed = None
            if parsed is None:
                self.errors.append("%s: %s.%s の値 %r は日時（ISO 8601）でない" % (where, owner, prop, value))
            elif parsed.tzinfo is None:
                self.errors.append("%s: %s.%s の値 %r に時差が無い（推測で補わない）" % (where, owner, prop, value))
            else:
                return parsed
        elif typ == "Integer" and not (isinstance(value, int) and not isinstance(value, bool)):
            self.errors.append("%s: %s.%s の値 %r は整数でない" % (where, owner, prop, value))
        elif typ == "Boolean" and not isinstance(value, bool):
            self.errors.append("%s: %s.%s の値 %r は真偽値でない" % (where, owner, prop, value))
        elif typ == "List" and not isinstance(value, list):
            self.errors.append("%s: %s.%s の値 %r は一覧でない" % (where, owner, prop, value))
        return value

    def check_props(self, where, owner, spec, props, managed):
        out = {}
        allowed = set(spec["required"]) | set(spec["optional"])
        for name, value in (props or {}).items():
            if EMBEDDING.search(name):
                self.errors.append("%s: 埋め込みの項目 %s は置けない（D10）" % (where, name))
                continue
            if name in managed:
                self.errors.append("%s: %s はゲートが付ける。依頼に含めない" % (where, name))
                continue
            if name not in allowed:
                self.errors.append("%s: %s に %s という項目は無い（直さずに止める）" % (where, owner, name))
                continue
            out[name] = self.check_type(where, owner, name, self.check_value(where, owner, name, value))
        for name in sorted(set(spec["required"]) - managed):
            if out.get(name) in (None, "", []):
                self.errors.append("%s: 必須の %s が無い" % (where, name))
        return out


def existing_id_ok(label, value):
    if label in EXTERNAL_ID_PROP:
        return ids.is_valid_org_id(value)
    return label in ids.LABEL_PREFIX and ids.is_valid_id(value, ids.LABEL_PREFIX[label])


def validate(req):
    ck = _Checker()
    nodes_out, labels_by_ref = [], {}
    for n, node in enumerate(req.get("nodes", []), start=1):
        where = "ノード %d（%s）" % (n, node.get("ref"))
        label, ref = node.get("label"), node.get("ref")
        if not ref or ref in labels_by_ref:
            ck.errors.append("%s: ref が無いか重複している" % where)
            continue
        if label in GATE_ONLY_LABELS:
            ck.errors.append("%s: %s は依頼では作れない" % (where, label))
            continue
        spec = ck.personal["nodes"].get(label)
        if spec is None:
            ck.errors.append("%s: ラベル %s は正典に無い（読み替えない）" % (where, label))
            continue
        if node.get("origin") not in ck.c["enums"]["origin"]:
            ck.errors.append("%s: origin %r が正しくない" % (where, node.get("origin")))
        managed = set(GATE_MANAGED) | GATE_MANAGED_BY_LABEL.get(label, set())
        if label in EXTERNAL_ID_PROP:
            if not ids.is_valid_org_id((node.get("properties") or {}).get(EXTERNAL_ID_PROP[label])):
                ck.errors.append("%s: %s の orgId は資源の側の機関 ID（ORG-…）" % (where, label))
        else:
            managed |= set(spec["unique"])
        props = ck.check_props(where, label, spec, node.get("properties"), managed)
        labels_by_ref[ref] = label
        # 機関の写し（公開 ID への参照）は AI 由来でも Active。判断は Pending の関わりの側で承認する（止まる点 4。台帳 G-59）
        status = "Pending" if node.get("origin") == "AiExtracted" and label not in EXTERNAL_ID_PROP else "Active"
        nodes_out.append({"ref": ref, "label": label, "origin": node.get("origin"), "status": status, "properties": props})

    rels_out = []
    origins_by_ref = {n["ref"]: n["origin"] for n in nodes_out}
    ai_request = "AiExtracted" in origins_by_ref.values()  # AI 由来のノードを含む依頼の RELATED_TO は AI 由来とみる
    for n, rel in enumerate(req.get("relationships", []), start=1):
        rtype = rel.get("type")
        where = "リレーション %d（%s）" % (n, rtype)
        if rtype in GATE_ONLY_RELATIONSHIPS:
            ck.errors.append("%s: %s は依頼では作れない" % (where, rtype))
            continue
        spec = ck.personal["relationships"].get(rtype)
        if spec is None:
            ck.errors.append("%s: リレーション %s は正典に無い（旧い名前を読み替えない）" % (where, rtype))
            continue
        ends = []
        for side in ("from", "to"):
            end = rel.get(side)
            if isinstance(end, dict):
                if set(end) != {"label", "id"} or not existing_id_ok(end.get("label"), end.get("id")):
                    ck.errors.append("%s: %s 側の既にあるノードの ID が正しくない（%r）" % (where, side, end))
                    ends.append(None)
                else:
                    ends.append(end["label"])
            elif end in labels_by_ref:
                ends.append(labels_by_ref[end])
            else:
                ck.errors.append("%s: %s 側の ref %r が依頼の中に無い" % (where, side, end))
                ends.append(None)
        if None not in ends:
            frm, to = ends
            if ("*" not in spec["from"] and frm not in spec["from"]) or ("*" not in spec["to"] and to not in spec["to"]):
                ck.errors.append("%s: %s は %s → %s をつなげない（正典は %s → %s）" % (
                    where, rtype, frm, to, "／".join(spec["from"]), "／".join(spec["to"])))
        raw = dict(rel.get("properties") or {})
        managed = set(GATE_MANAGED_REL.get(rtype, set()))
        ai_relation = rtype == "RELATED_TO" and ai_request
        # 既にいる人に足す続柄（2027-01-02 河原さん。台帳 G-182）：受付が線に AI 由来の印（origin AiExtracted）を付けたものだけ、
        # 既にいる人から張れる。未確定（Pending）で入り、根拠の記録が要る。印の無い線は、今までどおり
        marked = rel.get("origin")
        added = False
        if marked is not None:
            if rtype != "RELATED_TO" or marked != "AiExtracted" or not isinstance(rel.get("from"), dict):
                ck.errors.append("%s: リレーションの origin は、既にいる人から張る RELATED_TO に AiExtracted と書くときだけ（%r）" % (where, marked))
            else:
                added = True
        if added:
            if "status" in raw and raw.pop("status") != "Pending":
                ck.errors.append("%s: AI 由来の RELATED_TO は未確定（Pending）で入る。status を Pending 以外にしない（ゲートが Pending にする）" % where)
            managed.add("status")
            if not raw.get("evidenceRecordIds"):
                ck.errors.append("%s: 既にいる人に足す AI 由来の RELATED_TO には、根拠の記録（evidenceRecordIds）が要る" % where)
        elif ai_relation:  # 正典 v0.14 §7（台帳 G-102）：状態はゲートが Pending にする。Pending 以外を書いていたら止める（自動で直さない）
            if "status" in raw and raw.pop("status") != "Pending":
                ck.errors.append("%s: AI 由来の RELATED_TO は未確定（Pending）で入る。status を Pending 以外にしない（ゲートが Pending にする）" % where)
            managed.add("status")
            frm = rel.get("from")
            if isinstance(frm, dict) or origins_by_ref.get(frm) != "AiExtracted" or labels_by_ref.get(frm) != "Person":
                ck.errors.append("%s: AI 由来の RELATED_TO は、同じ依頼で作る AI 由来の新しい Person からだけ張れる"
                                 "（既にいる人に続柄を足すのは、受付が人を選ぶ窓を通して出す依頼だけ）。AI 由来のものと職員が作る続柄は、別の依頼に分ける" % where)
        props = ck.check_props(where, rtype, spec, raw, managed)
        if rtype == "RELATED_TO":
            for rid in props.get("evidenceRecordIds") or []:
                if not (labels_by_ref.get(rid) == "Record" or ids.is_valid_id(rid, "REC")):
                    ck.errors.append("%s: evidenceRecordIds の %r は、同じ依頼の記録（Record）の名札か、既にある記録の ID（REC-…）" % (where, rid))
        if ai_relation or added:
            props["status"] = "Pending"
        rels_out.append({"type": rtype, "from": rel.get("from"), "to": rel.get("to"), "properties": props})
        if added:
            rels_out[-1]["origin"] = "AiExtracted"

    _check_guardianship(ck, nodes_out)
    _check_concerns_person(ck, nodes_out, rels_out)
    _check_person_tied(ck, nodes_out, rels_out)
    _check_key_person(ck, nodes_out, rels_out)
    _check_ngaction_evidence(ck, nodes_out, rels_out)
    _check_provided(ck, nodes_out, rels_out)
    _check_record_about(ck, nodes_out, rels_out)
    _check_review(ck, nodes_out, rels_out, req.get("actorStaffId"))
    _check_change(ck, nodes_out, rels_out)
    _check_no_last_day(ck, nodes_out)
    _check_retention(ck, nodes_out, rels_out)
    return {"ok": not ck.errors, "errors": ck.errors, "corrections": ck.corrections,
            "nodes": nodes_out, "relationships": rels_out, "requestId": req.get("requestId")}


def _check_record_about(ck, nodes, rels):
    """新しい記録は、本人（Client）に ABOUT で結ぶ（2027-01-01 河原さん。台帳 G-174）。結ばれていない記録には、取り消しも廃棄も届かない。
    本人は、既にいる本人（ID）か、同じ依頼で作る本人（名札）。"""
    made = {n.get("ref") for n in nodes if n.get("label") == "Client"}

    def is_client(end):
        return end in made if isinstance(end, str) else isinstance(end, dict) and end.get("label") == "Client"
    tied = {r.get("from") for r in rels if r.get("type") == "ABOUT" and isinstance(r.get("from"), str) and is_client(r.get("to"))}
    for n in nodes:
        if n.get("label") == "Record" and n.get("ref") not in tied:
            ck.errors.append("ノード %s: 記録（Record）は、本人（Client）に ABOUT で結ぶ（結ばれていない記録は、取り消しも廃棄も届かない）" % n["ref"])


def _check_review(ck, nodes, rels, actor):
    """N-20a（2026-11-06 河原さん）。確認の記録（Review）は人が確かめた記録：AI 由来にしない。依頼の職員が REVIEWED で結び、
    ABOUT で本人に、CONFIRMS で対象の記録（Record）に一つ以上結ぶ。domain・reviewedAt・informantKind は正典の必須。"""
    labels = {n["ref"]: n["label"] for n in nodes}

    def label_of(end):
        return end.get("label") if isinstance(end, dict) else labels.get(end)
    for n in nodes:
        if n["label"] != "Review":
            continue
        ref = n["ref"]
        if n["origin"] != "Human":
            ck.errors.append("ノード %s: Review は人が確かめた記録。origin は Human だけ（AI 由来にしない）" % ref)
        by = [r["from"] for r in rels if r["type"] == "REVIEWED" and r["to"] == ref]
        if by != [{"label": "Staff", "id": actor}]:
            ck.errors.append("ノード %s: Review は依頼の職員（%s）の REVIEWED 一本で結ぶ（%r）" % (ref, actor, by))
        if not any(r["type"] == "ABOUT" and r["from"] == ref and label_of(r["to"]) == "Client" for r in rels):
            ck.errors.append("ノード %s: Review は ABOUT で本人に結ぶ" % ref)
        if not any(r["type"] == "CONFIRMS" and r["from"] == ref and label_of(r["to"]) == "Record" for r in rels):
            ck.errors.append("ノード %s: Review は CONFIRMS で対象の記録（Record）に一つ以上結ぶ" % ref)


def _check_retention(ck, nodes, rels):
    """N-32（2026-11-06 河原さん。止まる点 F-1）。保存の判断は人の操作だけで作る（AI の案から作らない。未確定を経ない）。
    本人一人に DECIDES_ON 一本で結ぶ。書けるのが Administrator だけなのは、職員の役割を読む write が確かめる。"""
    labels = {n["ref"]: n["label"] for n in nodes}
    for n in nodes:
        if n["label"] != "RetentionDecision":
            continue
        ref = n["ref"]
        if n["origin"] != "Human":
            ck.errors.append("ノード %s: RetentionDecision は人が決めた判断。origin は Human だけ（AI の案から作らない）" % ref)
        to = [r["to"] for r in rels if r["type"] == "DECIDES_ON" and r["from"] == ref]
        if len(to) != 1 or (to[0].get("label") if isinstance(to[0], dict) else labels.get(to[0])) != "Client":
            ck.errors.append("ノード %s: RetentionDecision は DECIDES_ON 一本で本人（Client）一人に結ぶ（%r）" % (ref, to))


def _check_guardianship(ck, nodes):
    for n in nodes:
        p = n["properties"]
        if n["label"] == "Involvement" and p.get("kind") == "Guardianship" and not p.get("guardianshipType"):
            ck.errors.append("ノード %s: 後見（kind Guardianship）の関わりには、後見の類型（guardianshipType）が要る（正典の条件つきの必須。推し量って補わない）" % n["ref"])
        if n["label"] == "Involvement" and "guardianshipType" in p and p.get("kind") != "Guardianship":
            ck.errors.append("ノード %s: guardianshipType は kind が Guardianship の関わりにだけ書ける（kind %r）" % (n["ref"], p.get("kind")))
        if n["label"] == "Involvement" and "inferenceBasis" in p and p.get("certainty") != "Inference":
            ck.errors.append("ノード %s: inferenceBasis は確度が Inference の関わりにだけ書ける（certainty %r）" % (n["ref"], p.get("certainty")))
        if n["label"] == "Involvement" and "inferenceBasis" in p and p.get("kind") not in INFERABLE_KINDS:
            ck.errors.append("ノード %s: 住所からの推定（inferenceBasis）で作れる関わりは %s だけ（kind %r は契約や選任で決まるので推し量らない）"
                             % (n["ref"], "・".join(INFERABLE_KINDS), p.get("kind")))
        if (n["label"] == "Involvement" and p.get("howEnded") == "Transitioned" and p.get("kind") != "AgencyContract"
                and p.get("guardianshipType") != "VoluntaryGuardianshipContracted"):
            ck.errors.append("ノード %s: howEnded Transitioned は任意後見受任者（VoluntaryGuardianshipContracted）と任意代理（AgencyContract）の関わりにだけ書ける" % n["ref"])


def _check_ngaction_evidence(ck, nodes, rels):
    """新しい禁忌には、根拠の記録（EVIDENCED_BY → Record）が一つは要る（ADR D5。2026-11-06 河原さん。台帳 G-52 (7)）。
    職員が直接知った禁忌は、先に職員の記録（Record kind Observation）を作り、それを根拠にする。
    推奨ケアにも、由来によらず同じ規則を当てる（台帳 G-63。2026-11-06 河原さん）。"""
    labels = {n["ref"]: n["label"] for n in nodes}
    for n in nodes:
        what = {"NgAction": "新しい禁忌", "CarePreference": "新しい推奨ケア"}.get(n["label"])
        if what is None:
            continue
        hint = "。職員が直接知ったことは、先に職員の記録（kind Observation）を作って結ぶ"
        if not any(r["type"] == "EVIDENCED_BY" and r["from"] == n["ref"]
                   and (r["to"].get("label") if isinstance(r["to"], dict) else labels.get(r["to"])) == "Record" for r in rels):
            ck.errors.append("ノード %s: %sには根拠の記録（EVIDENCED_BY → Record）が要る%s" % (n["ref"], what, hint))


def _check_key_person(ck, nodes, rels):
    """AI 由来のキーパーソン（未確定で入る続柄）の点検（2027-01-02 河原さん。台帳 G-180）。受付（入口の点検）と同じものを、ゲートも止める：
    順位が無い、根拠が推測（見立て）の記録だけ、他の機関の書面の記録を根拠にしている。"""
    by_ref = {n["ref"]: n for n in nodes}
    provided = {r["from"] for r in rels if r["type"] == "PROVIDED_BY"}
    for i, r in enumerate(rels):
        props = r["properties"]
        if r["type"] != "RELATED_TO" or props.get("kind") != "KeyPerson" or props.get("status") != "Pending":
            continue
        where = "リレーション RELATED_TO（%s）" % (r["from"] if not isinstance(r["from"], dict) else r["from"].get("id"))
        rank = props.get("rank")
        if isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
            ck.errors.append("%s: KeyPerson の順位（rank）が無いか、1 以上の整数でない。職員に順位を尋ねる" % where)
        evidence = [by_ref[e] for e in props.get("evidenceRecordIds") or [] if e in by_ref]
        from nest.gate import intake   # 補足メモの一行の形は、入口の点検と同じものを読む
        memos = [m for m in (intake.memo_of(e["properties"].get("quote")) for e in evidence) if m]
        names = {w for ws in semantics.relation_words().values() for w in ws}
        if isinstance(r["from"], dict):   # 既にいる人：呼び方は「既にいる人」でもよい（続柄の語が無い支援者など。台帳 G-182）
            names = names | {intake.EXISTING_NAME}
        who = r["from"].get("id") if isinstance(r["from"], dict) else r["from"]
        if who in handover_successors(nodes):   # 交代の次の人：根拠の一行は、交代の案の側で確かめる（_check_handover）
            continue
        if evidence and not any(m[1] == rank and m[0] in names for m in memos):
            ck.errors.append("%s: KeyPerson の根拠が、補足メモの決まった一行（%s。呼び方は続柄の語一つ、順位は rank と同じ数）でない。原文の事実からは書かない。"
                             "職員に補足メモの一行を足してもらう" % (where, intake.MEMO_FORM))
        if evidence and all(e["properties"].get("certainty") == "Inference" for e in evidence):
            ck.errors.append("%s: KeyPerson の根拠が推測（見立て）の記録だけ。キーパーソンは、希望や推測では書かない" % where)
        if any(e["ref"] in provided for e in evidence):
            ck.errors.append("%s: KeyPerson の根拠が他の機関の書面の記録。キーパーソンを決めるのは自分の事業所。自分の記録で出す" % where)


def _check_person_tied(ck, nodes, rels):
    """確認点 L-0 の決めごと 11。根拠の記録にも本人にも結ばれない AI 由来の人を作らない（SEMANTICS SEM-REC-04）。"""
    for n in nodes:
        if n["label"] != "Person" or n["origin"] != "AiExtracted":
            continue
        ref = n["ref"]
        if not any((r["type"] in ("TOLD_BY", "CONCERNS") and r["to"] == ref) or (r["type"] == "RELATED_TO" and r["from"] == ref)
                   for r in rels):
            ck.errors.append("ノード %s: AI 由来の Person は、同じ依頼の中で TOLD_BY・CONCERNS・RELATED_TO のどれかで結ぶ"
                             "（根拠の記録にも本人にも結ばれない人を作らない）" % ref)


def _check_concerns_person(ck, nodes, rels):
    """本人以外の人（Person）に向けた関わり（正典 v0.7。台帳 G-60）：根拠の記録が要る、住所からの推定では作らない、いつも Pending。"""
    labels = {n["ref"]: n["label"] for n in nodes}

    def label_of(end):
        return end.get("label") if isinstance(end, dict) else labels.get(end)
    for n in nodes:
        if n["label"] != "Involvement":
            continue
        ref = n["ref"]
        to_person = any(r["type"] == "CONCERNS" and r["from"] == ref and label_of(r["to"]) == "Person" for r in rels)
        if not to_person:
            continue
        if not any(r["type"] == "EVIDENCED_BY" and r["from"] == ref for r in rels):
            ck.errors.append("ノード %s: 本人以外の人に向けた関わりには、原文の引用の根拠（EVIDENCED_BY → Record）が要る" % ref)
        if "inferenceBasis" in n["properties"]:
            ck.errors.append("ノード %s: 住所からの推定（inferenceBasis）では、本人以外の人の関わりを作らない（住所が本人と違うことがある）" % ref)
        n["status"] = "Pending"


SEARCHED_NAME_MAX = 60  # 職員が窓に打つ呼び名の上限（nest/gate/provider_choice.py の ALIAS_MAX と同じ）


def _check_provider_names(ck, ref, props):
    name, searched = props.get("nameInDocument"), props.get("searchedName")
    if "nameInDocument" in props and not (isinstance(name, str) and name.strip()):
        ck.errors.append("ノード %s: 提供元の線の nameInDocument は、空でない文字列（原文に書かれた提供元の名前）" % ref)
    if "searchedName" in props:
        if "nameInDocument" not in props:
            ck.errors.append("ノード %s: 提供元の線に searchedName を書くときは、原文の名前（nameInDocument）も要る" % ref)
        if not (isinstance(searched, str) and searched.strip() and searched == searched.strip() and len(searched) <= SEARCHED_NAME_MAX):
            ck.errors.append("ノード %s: 提供元の線の searchedName は、前後に空白の無い、%d 字までの文字列（文字は出さない）" % (ref, SEARCHED_NAME_MAX))


def _check_provided(ck, nodes, rels):
    for n in nodes:
        if n["label"] != "Record":
            continue
        p, ref = n["properties"], n["ref"]
        provided = [r for r in rels if r["type"] == "PROVIDED_BY" and r["from"] == ref]
        if len(provided) > 1:
            ck.errors.append("ノード %s: 提供元（PROVIDED_BY）は一つだけ（%d）" % (ref, len(provided)))
        for line in provided:  # 線の項目（正典 v0.15。SEM-REC-07）。原文の名前と、職員が窓に打った呼び名
            _check_provider_names(ck, ref, line.get("properties") or {})
        if provided:
            if "providerCertainty" not in p:
                ck.errors.append("ノード %s: 情報提供の書面の記録は、提供元の確度（providerCertainty）を持つ" % ref)
            elif p.get("certainty") != receiver_certainty(p["providerCertainty"]):
                ck.errors.append("ノード %s: 受けた側の確度は %s（提供元の確度 %s より強くしない）。%s は書けない"
                                 % (ref, receiver_certainty(p["providerCertainty"]), p["providerCertainty"], p.get("certainty")))
        elif "providerCertainty" in p:
            ck.errors.append("ノード %s: 提供元（PROVIDED_BY）の無い記録に、提供元の確度を書かない" % ref)
        if "documentHash" in p and not (isinstance(p["documentHash"], str) and DOCUMENT_HASH.match(p["documentHash"])):
            ck.errors.append("ノード %s: documentHash は SHA-256 の 16 進 64 字（%r）" % (ref, p["documentHash"]))


CHANGE_TARGETS = {"NgAction": "禁忌", "CarePreference": "推奨ケア"}  # 失効にできるもの（正典 v0.16）
# 取り消せるもの（正典 v0.17。2027-01-01 河原さん。台帳 G-170。SEM-WDR-01）。ChangeProposal は、承認済みの失効の案
WITHDRAW_TARGETS = {"NgAction": "禁忌", "CarePreference": "推奨ケア", "Record": "記録", "ChangeProposal": "承認済みの失効の案"}


def withdraw_not_mine(label):
    """「この本人の○でない」の○。変更の案は、失効の案か交代の案か分からないので、両方を言う（2027-01-02 河原さん。台帳 G-185）。"""
    return "承認済みの失効の案か交代の案" if label == "ChangeProposal" else WITHDRAW_TARGETS.get(label, "対象")


def payload_of(text):
    """変更の案の payload（JSON の文字列）を読む。{"validTo": "YYYY-MM-DD"（実在する日）} だけを受け、ほかは None。"""
    try:
        data = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        return None
    if not isinstance(data, dict) or set(data) != {"validTo"}:
        return None
    day = data["validTo"]
    if not (isinstance(day, str) and FULL_DATE.match(day)):
        return None
    try:
        dt.date.fromisoformat(day)
    except ValueError:
        return None
    return {"validTo": day}


def payload_text(day):
    """payload の書き方を一つにそろえる（空白の無い JSON）。"""
    return json.dumps({"validTo": day}, separators=(",", ":"))


HANDOVER_PAYLOAD_KEYS = {"kind", "rank", "until", "successorPersonId"}
HANDOVER_KINDS = ("KeyPerson",)   # 交代で終えられる続柄の種類（今回はキーパーソンだけ。計画の 13 の 4）


def handover_payload_of(text, refs=()):
    """交代の案の payload を読む。{"kind", "rank", "until", "successorPersonId"?} だけを書いた JSON ならその辞書、違えば None。
    successorPersonId は、既にいる人の ID（PER-…）か、同じ依頼で作る人の名札（refs にあるもの）。"""
    try:
        value = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        return None
    if not isinstance(value, dict) or not {"kind", "rank", "until"} <= set(value) or set(value) - HANDOVER_PAYLOAD_KEYS:
        return None
    rank, day, successor = value["rank"], value["until"], value.get("successorPersonId")
    if value["kind"] not in HANDOVER_KINDS or isinstance(rank, bool) or not isinstance(rank, int) or rank < 1:
        return None
    if not isinstance(day, str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
        return None
    try:
        dt.date.fromisoformat(day)
    except ValueError:
        return None
    if "successorPersonId" in value and not (isinstance(successor, str) and (ids.is_valid_id(successor, "PER") or successor in refs)):
        return None
    return value


def handover_payload_text(value):
    """payload の書き方を一つにそろえる（空白の無い JSON。項目の順も決める）。"""
    return json.dumps({k: value[k] for k in ("kind", "rank", "until", "successorPersonId") if k in value}, separators=(",", ":"))


def handover_successors(nodes):
    """依頼の中の交代の案が指す、次の人（名札か ID）の集まり"""
    refs = {n["ref"] for n in nodes if n["label"] == "Person"}
    found = (handover_payload_of(n["properties"].get("payload"), refs) for n in nodes
             if n["label"] == "ChangeProposal" and n["properties"].get("kind") == "Handover")
    return {h["successorPersonId"] for h in found if h and h.get("successorPersonId")}


def _check_handover(ck, ref, p, nodes, rels, label_of):
    """交代の案（正典 v0.18 §7。2027-01-02 河原さん。台帳 G-183）。前の線が順位で決まる一本か、重なりが無いかは、DB を読む write が確かめる。"""
    from nest.gate import intake   # 補足メモの一行の形は、入口の点検と同じものを読む
    by_ref = {n["ref"]: n for n in nodes}
    target = p.get("targetId")
    if p.get("targetLabel") != "Person" or not ids.is_valid_id(target, "PER"):
        ck.errors.append("ノード %s: 交代の案の targetLabel は Person（前の人）で、targetId はその人の ID（PER-…）" % ref)
    h = handover_payload_of(p.get("payload"), {n["ref"] for n in nodes if n["label"] == "Person"})
    if h is None:
        ck.errors.append("ノード %s: 交代の案の payload は {\"kind\": \"KeyPerson\", \"rank\": 1 以上の数, \"until\": 実在する日, "
                         "\"successorPersonId\": 次の人（終わりだけなら書かない）} だけを書いた JSON の文字列" % ref)
        return
    p["payload"] = handover_payload_text(h)
    successor = h.get("successorPersonId")
    if successor is not None and successor == target:
        ck.errors.append("ノード %s: 前の人と次の人が同じ人。交代にならない" % ref)
    since = (dt.date.fromisoformat(h["until"]) + dt.timedelta(days=1)).isoformat()
    about = [r["to"] for r in rels if r["type"] == "ABOUT" and r["from"] == ref]
    client = about[0] if len(about) == 1 else None
    if successor is not None:   # 次の人の未確定の続柄が、同じ依頼に一本（一組で入れる）
        lines = [r for r in rels if r["type"] == "RELATED_TO" and r["properties"].get("kind") == "KeyPerson"
                 and (r["from"].get("id") if isinstance(r["from"], dict) else r["from"]) == successor]
        fits = [r for r in lines if r["to"] == client and r["properties"].get("rank") == h["rank"]
                and str(r["properties"].get("since")) == since and r["properties"].get("status") == "Pending"]
        if len(lines) != 1 or len(fits) != 1:
            ck.errors.append("ノード %s: 交代の案には、次の人からこの本人への未確定の RELATED_TO（KeyPerson。順位は同じ、始まりの日は"
                             "終わりの日の翌日 %s）が、同じ依頼に一本要る（%d 本）" % (ref, since, len(fits)))
    elif any(r["type"] == "RELATED_TO" and r["properties"].get("kind") == "KeyPerson" for r in rels):
        ck.errors.append("ノード %s: 終わりだけの交代の案（次の人なし）と一緒に、KeyPerson の RELATED_TO を書かない" % ref)
    evidence = [r["to"] for r in rels if r["type"] == "EVIDENCED_BY" and r["from"] == ref]
    held = [e for e in evidence if isinstance(e, dict)]
    if held:   # 既にある記録を根拠にする（出し直し。2027-01-02 河原さん。台帳 G-184）。その記録の中身は、DB を読む write が確かめる
        if len(evidence) != 1 or held[0].get("label") != "Record" or not ids.is_valid_id(held[0].get("id"), "REC"):
            ck.errors.append("ノード %s: 既にある記録を根拠にする交代の案の根拠は、その記録（REC-…）一件だけ" % ref)
        return
    if not evidence or any(label_of(e) != "Record" for e in evidence):
        ck.errors.append("ノード %s: 交代の案の根拠は、同じ依頼の記録（補足メモの一行の記録）か、既にある記録（補足メモの一行だけの記録）一件" % ref)
        return
    memos = [intake.handover_of(by_ref[e]["properties"].get("quote")) for e in evidence]
    want = (h["rank"], h["until"], since if successor is not None else None)
    if not any(m and (m["rank"], m["until"], m["since"]) == want for m in memos):
        ck.errors.append("ノード %s: 交代の案の根拠が、補足メモの決まった一行（%s／%s。順位と日付は payload と同じ）でない。"
                         "職員に補足メモの一行を足してもらう" % (ref, intake.HANDOVER_FORM, intake.END_FORM))
    if all(by_ref[e]["properties"].get("certainty") == "Inference" for e in evidence):
        ck.errors.append("ノード %s: 交代の案の根拠が推測（見立て）の記録だけ。交代は、希望や推測では書かない" % ref)
    if any(r["type"] == "PROVIDED_BY" and r["from"] in evidence for r in rels):
        ck.errors.append("ノード %s: 交代の案の根拠が他の機関の書面の記録。キーパーソンを決めるのは自分の事業所" % ref)


def _check_change(ck, nodes, rels):
    """変更の案（正典 v0.16。2027-01-01 河原さん。台帳 G-167）。今ある事実を変える案は、いつも未確定で入り、承認で対象に当てる。
    対象がその本人の有効な禁忌・推奨ケアか、根拠の記録が有効か、終わりの日の出どころは、DB を読む write が確かめる。"""
    labels = {n["ref"]: n["label"] for n in nodes}

    def label_of(end):
        return end.get("label") if isinstance(end, dict) else labels.get(end)
    for n in nodes:
        if n["label"] != "ChangeProposal":
            continue
        ref, p = n["ref"], n["properties"]
        if n["origin"] != "AiExtracted":
            ck.errors.append("ノード %s: 変更の案は、いつも未確定（Pending）で入り、人が承認して当てる。origin は AiExtracted だけ"
                             "（人が直接作ると、承認を通らずに有効になる）" % ref)
        label, target = p.get("targetLabel"), p.get("targetId")
        if p.get("kind") == "Handover":
            about = [r["to"] for r in rels if r["type"] == "ABOUT" and r["from"] == ref]
            if len(about) != 1 or label_of(about[0]) != "Client":
                ck.errors.append("ノード %s: 変更の案は ABOUT 一本で本人（Client）一人に結ぶ（%d 本）" % (ref, len(about)))
            targets = [r["to"] for r in rels if r["type"] == "TARGETS" and r["from"] == ref]
            if targets != [{"label": label, "id": target}]:
                ck.errors.append("ノード %s: 変更の案は TARGETS 一本で、targetLabel・targetId と同じ対象に結ぶ（%d 本）" % (ref, len(targets)))
            _check_handover(ck, ref, p, nodes, rels, label_of)
            continue
        if label == "Person":
            ck.errors.append("ノード %s: targetLabel に人（Person）を書けるのは、交代の案（Handover）だけ" % ref)
            continue
        withdraw = p.get("kind") == "Withdraw"
        if withdraw and label not in WITHDRAW_TARGETS:
            ck.errors.append("ノード %s: 取り消しの案の targetLabel は NgAction（禁忌）・CarePreference（推奨ケア）・Record（記録）・"
                             "ChangeProposal（承認済みの失効の案）のどれか（%r）" % (ref, label))
        elif not withdraw and label not in CHANGE_TARGETS:
            ck.errors.append("ノード %s: targetLabel は NgAction（禁忌）か CarePreference（推奨ケア）（%r）" % (ref, label))
        elif not existing_id_ok(label, target):
            ck.errors.append("ノード %s: targetId %r は、targetLabel（%s）の ID でない" % (ref, target, label))
        found = None if withdraw else payload_of(p.get("payload"))
        if withdraw:
            if p.get("payload") != "{}":  # 中身は返さない（理由を書き込まれても、外に出さない）
                ck.errors.append("ノード %s: 取り消しの案の payload は {} だけ。理由は案に書かない（承認のときに、職員が窓に打つ）" % ref)
        elif found is None:
            ck.errors.append("ノード %s: payload は {\"validTo\": \"YYYY-MM-DD\"}（実在する日）だけを書いた JSON の文字列。"
                             "ほかの項目は変えられない" % ref)
        else:
            p["payload"] = payload_text(found["validTo"])
        about = [r["to"] for r in rels if r["type"] == "ABOUT" and r["from"] == ref]
        if len(about) != 1 or label_of(about[0]) != "Client":
            ck.errors.append("ノード %s: 変更の案は ABOUT 一本で本人（Client）一人に結ぶ（%d 本）" % (ref, len(about)))
        targets = [r["to"] for r in rels if r["type"] == "TARGETS" and r["from"] == ref]
        if targets != [{"label": label, "id": target}]:
            ck.errors.append("ノード %s: 変更の案は TARGETS 一本で、targetLabel・targetId と同じ対象に結ぶ（%d 本）" % (ref, len(targets)))
        evidenced = any(r["type"] == "EVIDENCED_BY" and r["from"] == ref for r in rels)
        if withdraw and evidenced:
            ck.errors.append("ノード %s: 取り消しの案に根拠の記録（EVIDENCED_BY）を結ばない（そもそも事実でなかったことに、根拠は求めない）" % ref)
        if not withdraw and not any(r["type"] == "EVIDENCED_BY" and r["from"] == ref and label_of(r["to"]) == "Record" for r in rels):
            ck.errors.append("ノード %s: 変更の案には根拠の記録（EVIDENCED_BY → Record）が要る" % ref)


def _check_no_last_day(ck, nodes):
    """禁忌・推奨ケアを作るときに、終わりの日（validTo）を書かない（正典 v0.17 §7。2027-01-01 河原さん。台帳 G-170）。
    終わりの日を書くのは失効の案の承認だけにして、失効の案を取り消したときに、前の終わりの日を決め直せるようにする。"""
    for n in nodes:
        if n["label"] in CHANGE_TARGETS and n["properties"].get("validTo") is not None:
            ck.errors.append("ノード %s: %sを作るときに validTo（終わりの日）を書かない。終わりの日は、作った後に失効の案を出し、"
                             "職員が承認して書く" % (n["ref"], CHANGE_TARGETS[n["label"]]))
