"""既にいる人に続柄を足す案（relations）の、人を選ぶ手順（2027-01-02 河原さん。台帳 G-182。計画の 4 の (2)・6 の (ク)）。ゲートの一部。

機関を選ぶ手順（provider_choice）と同じ作りで、二段で受ける。選ぶまでは何も書かない。
- 一段目 offer：案を入口の点検に通し、開いている本人の周りの人を読み（読むだけ）、候補の数と「候補の印」だけを返す
- 二段目 confirm：受付が Mac に窓（一覧の窓と確かめの窓）を出し、職員がそこで人を選ぶ。選んだ人を、入口の点検とゲートに通す。
  続柄は未確定（Pending）で入り、職員が承認する
- 名前・かな・今の続柄は、窓にだけ出す。返事・理由・注意・next のどこにも入れない。選んだ人の ID も Claude を通らない
- 一覧に出すのは、開いている本人に、有効な続柄のある有効な人だけ。続柄がすべて取り消し・差し戻しになった人は出さない。
  終わった続柄だけの人は「終了」と添えて出す（戻る人がいるため）
- 未確定の人・未確定の続柄だけの人は一覧に出さず、件数だけを返して「先にその人を承認する」と案内する
- 名前の無い人は「名前の記録なし」と、続柄と登録の日で出す。並べても見分けられない人が二人以上いれば、その人たちは選べない
- 補足メモの呼び方（姉など）を、窓の上に出す。選んだ人の続柄が呼び方と合わないときは、確かめの窓で一行で知らせる
  （止めない。決めるのは職員）
- 既にある記録を根拠にするとき（evidenceRecordId）は、その記録を読んで照らす（proposal.held_relation_state）。キーパーソンの
  根拠にできるのは、補足メモの一行だけの記録
"""
import time
import uuid
from collections import Counter

from nest import ids, semantics
from nest.gate import choice, intake, proposal, window
from nest.gate import write as gw
from nest.gate.choice import VALID_SECONDS, Store

STORE = Store()
WRITE_BUTTON = "この人で書き込む"
NO_NAME = "名前の記録なし"
ENDED = "終了"
APPROVE_FIRST = "先にその人を承認する"

# 開いている本人に続柄のある人と、その続柄（読むだけ）。終わったかどうかは、日本の今日で見る（その日までは続く。SEM-HND-01）
PEOPLE = """MATCH (p:Person)-[r:RELATED_TO]->(:Client {displayCode: $code})
WITH p, collect({kind: r.kind, status: r.status, rank: r.rank,
                 ended: r.until IS NOT NULL AND r.until < date({timezone: 'Asia/Tokyo'})}) AS rels
RETURN p.personId AS id, p.status AS status, p.familyName AS familyName, p.givenName AS givenName,
       p.familyNameKana AS familyNameKana, p.givenNameKana AS givenNameKana,
       toString(date({date: datetime({datetime: p.registeredAt, timezone: 'Asia/Tokyo'})})) AS registeredOn, rels"""


def _stop(stage, errors, warnings=()):
    return {"ok": False, "stage": stage, "errors": list(errors), "warnings": list(warnings)}


def _joined(*parts):
    return " ".join(p.strip() for p in parts if isinstance(p, str) and p.strip())


def relation_name(kind, rank=None, ended=False):
    """続柄の表示名。キーパーソンは順位を、終わった続柄は「終了」を添える。"""
    name = semantics.enum_names()["clientRelationKind"].get(kind, kind)
    notes = (["順位 %s" % rank] if kind == "KeyPerson" and rank is not None else []) + ([ENDED] if ended else [])
    return name + ("（%s）" % "。".join(notes) if notes else "")


def shown(rows):
    """窓に出す候補と、一覧に出さない未確定の人の数。返り値 {"candidates": [{personId, name, location, detail, selectable, kinds, now}], "pending"}。
    now は、終わっていない続柄の値（キーパーソンを除く。同じ値の人がほかにいるかを数えるのに使う）。
    location は今の続柄、detail は登録の日（機関を選ぶ窓と同じ部品 choice.row・choice.pick を使うので、鍵の名前をそろえている）。"""
    found, pending = [], 0
    for row in rows:
        live = [r for r in row["rels"] if r["status"] == "Active"]
        if row["status"] == "Pending" or (row["status"] == "Active" and not live and any(r["status"] == "Pending" for r in row["rels"])):
            pending += 1
        if row["status"] != "Active" or not live:
            continue
        live = sorted(live, key=lambda r: (r["kind"] != "KeyPerson", bool(r["ended"]), relation_name(r["kind"]), r["rank"] or 0))
        name, kana = _joined(row["familyName"], row["givenName"]), _joined(row["familyNameKana"], row["givenNameKana"])
        found.append({"personId": row["id"], "name": (name + ("（%s）" % kana if kana else "")) if name else NO_NAME,
                      "location": "・".join(dict.fromkeys(relation_name(r["kind"], r["rank"], r["ended"]) for r in live)),
                      "detail": "登録 %s" % (row["registeredOn"] or "日付の記録なし"), "selectable": True,
                      "kinds": sorted({r["kind"] for r in live}),
                      "now": sorted({r["kind"] for r in live if not r["ended"] and r["kind"] != "KeyPerson"})})
    found.sort(key=lambda c: (c["name"] == NO_NAME, c["name"], c["detail"], c["personId"]))
    seen = Counter((c["name"], c["location"], c["detail"]) for c in found)
    for c in found:
        c["selectable"] = seen[(c["name"], c["location"], c["detail"])] == 1
    return {"candidates": found, "pending": pending}


def _pending_note(n):
    return "未確定の人（または、この本人への続柄が未確定だけの人）が %d 人いる（一覧に出ない）。その人に足すときは、%s" % (n, APPROVE_FIRST)


def _client(driver, code, proposal_):
    records, _, _ = driver.execute_query(proposal.CLIENT_OF, {"code": code}, database_="neo4j")
    if not records:
        return None, ["仮名 %s の本人がいない" % code]
    written = proposal_.get("clientId")
    if ids.is_valid_id(written, "CLI") and written != records[0]["id"]:
        return None, ["案の clientId が仮名 %s の本人と違う" % code]
    return records[0]["id"], None


def offer(driver, staff_id, code, original, proposal_, now=time.time, store=STORE):
    """一段目。返り値はいつも ok が偽（何も書いていない）。選べる人がいれば stage は choice で、personChoice
    （candidateCount・pendingPeople・choiceToken・validSeconds）が付く。人の名前・続柄は返さない。"""
    if not isinstance(proposal_, dict) or not ("relations" in proposal_ or proposal.handover_needs_choice(proposal_, driver, code)):
        return _stop("input", ["人を選ぶ手順は、既にいる人に続柄を足す案（relations）と、次の人が既にいる人の交代の案だけ"])
    client_id, stopped = _client(driver, code, proposal_)
    if stopped:
        return _stop("input", stopped)
    proposal_ = dict(proposal_, clientId=client_id)
    certainty, stopped = proposal.held_relation_state(driver, client_id, proposal_)
    if stopped:
        return _stop("intake", stopped)
    memo, stopped = proposal.held_handover(driver, client_id, proposal_)   # 交代の案を、承認済みの記録を根拠に出し直す形（台帳 G-184）
    if stopped:
        return _stop("intake", stopped)
    previous, stopped = proposal.handover_previous(driver, client_id, proposal_, memo)   # 交代の案：前の人を順位で読む（台帳 G-183）
    if stopped:
        return _stop("intake", stopped)
    checked = intake.check(proposal_, original, staff_id, "req-person-offer-" + uuid.uuid4().hex, held_certainty=certainty, previous=previous,
                           held_handover=memo)
    errors = [e for e in checked["errors"] if not e.startswith(intake.PERSON_CHOICE_ERROR)]
    if errors or "needsPersonChoice" not in checked:  # 選ぶ前に、ほかの理由で止まる案は、人の一覧を読まない
        return _stop("intake", errors or checked["errors"], checked["warnings"])
    records, _, _ = driver.execute_query(PEOPLE, {"code": code}, database_="neo4j")
    found = shown([dict(r) for r in records])
    candidates, pending = found["candidates"], found["pending"]
    warnings = list(checked["warnings"]) + ([_pending_note(pending)] if pending and candidates else [])
    if not candidates:
        why = "この本人に、続柄のある有効な人がいない。何も書いていない"
        if pending:
            why += "。" + _pending_note(pending)
        return _stop("choice", [why + "。初めての人は、新しい人（newPeople）として出す"], warnings)
    info = {"candidateCount": len(candidates), "pendingPeople": pending, "choiceToken": None, "validSeconds": 0}
    if not any(c["selectable"] for c in candidates):
        return dict(_stop("choice", ["この本人の周りの人は、名前も続柄も登録の日も同じで見分けられない。選べない。何も書いていない。"
                                     "管理者が、人の登録を確かめる"], warnings), personChoice=info)
    token = store.issue({"staff": staff_id, "code": code, "original": original, "proposal": proposal_, "candidates": candidates,
                         "pending": pending, "need": checked["needsPersonChoice"]}, now())
    return dict(_stop("choice", ["続柄を足す人を職員が窓で選ぶまで、何も書いていない"], warnings),
                personChoice=dict(info, choiceToken=token, validSeconds=VALID_SECONDS))


def _prompt(code, need, pending):
    memo = "\n補足メモの呼び方：%s" % need["name"] if need.get("name") else ""
    waiting = "\n未確定の人が %d 人います（一覧に出ません。その人に足すときは、先にその人を承認してください）。" % pending if pending else ""
    if need.get("handover"):   # 交代の次の人（2027-01-02 河原さん。台帳 G-183）
        return ("本人 %s の、交代の次の人（%s）を選びます。%s\n\n一覧に出るのは、この本人に続柄のある有効な人だけです（名前・今の続柄・登録の日）。%s\n"
                "一人選んで「%s」を押してください。分からないとき・一覧にいないときは「%s」を押してください。"
                % (code, relation_name(need["kind"], need.get("rank")), memo, waiting, window.NEXT, window.NONE))
    return ("本人 %s に、続柄「%s」を足す人を選びます。%s\n\n一覧に出るのは、この本人に続柄のある有効な人だけです（名前・今の続柄・登録の日）。%s\n"
            "一人選んで「%s」を押してください。分からないとき・一覧にいないときは「%s」を押してください。"
            % (code, relation_name(need["kind"], need.get("rank")), memo, waiting, window.NEXT, window.NONE))


def fits(name, kinds):
    """補足メモの呼び方（続柄の語）が、その人の今の続柄と合うか。呼び方が続柄の語でないとき（既にいる人）は、比べない（真）。"""
    values = {v for v, words in semantics.relation_words().items() if name in words}
    return not values or bool(values & set(kinds))


def same_value_lines(candidate, candidates):
    """選んだ人と同じ続柄の値の人が、一覧にほかにもいるときの行（父と母、姉と兄は、値では分けられない。台帳 G-183）。ほかの人の名前は入れない。"""
    lines = []
    for kind in candidate.get("now") or []:
        n = sum(1 for c in candidates if c["personId"] != candidate["personId"] and kind in (c.get("now") or []))
        if n:
            lines.append("同じ「%s」の人が、ほかに %d 人います。名前で確かめてください。" % (relation_name(kind), n))
    return lines


def _confirm_text(code, need, candidate, candidates=()):
    memo = "\n補足メモの呼び方：%s" % need["name"] if need.get("name") else ""
    notice = ""
    if need.get("name") and not fits(need["name"], candidate["kinds"]):
        notice = "\n\n【確かめてください】選んだ人の今の続柄は、補足メモの呼び方「%s」と合いません。" % need["name"]
    same = same_value_lines(candidate, candidates)
    if same:
        notice += ("\n" if notice else "\n\n【確かめてください】") + "\n".join(same)
    if need.get("handover"):
        return ("本人：%s\n交代の次の人にする：%s%s\n\n選んだ人：%s\n今の続柄：%s\n%s%s\n\n"
                "この人を次の人にして、交代の案を未確定で書き込みます（前の人・日付は、この後の承認の窓で確かめます）。"
                "違っていれば「%s」を押してください。"
                % (code, relation_name(need["kind"], need.get("rank")), memo, candidate["name"], candidate["location"], candidate["detail"],
                   notice, window.CANCEL))
    return ("本人：%s\n足す続柄：%s%s\n\n選んだ人：%s\n今の続柄：%s\n%s%s\n\n"
            "この人に、続柄を未確定で書き込みます。違っていれば「%s」を押してください。"
            % (code, relation_name(need["kind"], need.get("rank")), memo, candidate["name"], candidate["location"], candidate["detail"],
               notice, window.CANCEL))


REFUSED = "職員が窓で選んだ人は、名前も続柄も登録の日も同じ人がほかにいて、見分けられない。選べない。何も書いていない"


def confirm(driver, staff_id, code, token, now=time.time, store=STORE):
    """二段目。受付が Mac に窓を出し、職員がそこで人を選ぶ。返り値：通れば {"ok": True, "pending", "counts", "ids", "warnings", "relation"}、
    止まれば {"ok": False, "stage", "errors"}。stage が window のときは window に止まり方。書かれたかどうかが分からないときは unknown が真。
    印は、通っても止まっても、ここで捨てる（一度だけ）。別の窓が開いていて止まったとき（busy）だけは、必ず印が残る。
    選んだ人の名前・続柄・ID は返さない。"""
    deadline = window.now() + window.WINDOW_SECONDS
    if window.is_open():
        return dict(_stop("window", choice.stop("busy")["errors"]), window="busy")
    entry, reason = store.take(token, now())
    if entry is None:
        return _stop("choice", [reason + "。submit_proposal からやり直す"])
    if entry["staff"] != staff_id or entry["code"] != code:
        return _stop("choice", ["候補の印は、別の本人か別の職員の案のもの"])
    need = entry["need"]
    chosen, stopped = choice.pick(_prompt(code, need, entry["pending"]), entry["candidates"],
                                  lambda c: _confirm_text(code, need, c, entry["candidates"]), WRITE_BUTTON, deadline)
    if stopped:
        if stopped["kind"] == "busy":  # ほぼ同時に始まった別の道具が、先に窓を出した。印を戻す（期限は延ばさない）
            store[token] = entry
        return dict(_stop("window", [REFUSED] if stopped["kind"] == "refused" else stopped["errors"]), window=stopped["kind"])
    client_id = entry["proposal"]["clientId"]
    certainty, held = proposal.held_relation_state(driver, client_id, entry["proposal"])  # 窓の間に、記録が変わっていないか
    if held:
        return _stop("intake", held)
    memo, stopped = proposal.held_handover(driver, client_id, entry["proposal"])   # 窓の間に、根拠の記録が変わっていないか
    if stopped:
        return _stop("intake", stopped)
    previous, stopped = proposal.handover_previous(driver, client_id, entry["proposal"], memo)   # 窓の間に、前の人が変わっていないか
    if stopped:
        return _stop("intake", stopped)
    checked = intake.check(entry["proposal"], entry["original"], staff_id, "req-person-" + uuid.uuid4().hex,
                           existing_person_id=chosen["personId"], held_certainty=certainty, previous=previous, held_handover=memo)
    if not checked["ok"]:
        return _stop("intake", checked["errors"], checked["warnings"])
    warnings = list(checked["warnings"])
    if window.now() >= deadline:  # 書く直前。職員が選んでいても書かない
        return dict(_stop("window", choice.stop("timeout")["errors"], warnings), window="timeout")
    out = gw.submit(checked["request"], driver, time_limit=window.WRITE_SECONDS)
    if not out["ok"]:
        stopped = _stop("gate", out["errors"] + proposal.twin_guidance(entry["proposal"], out["errors"]), warnings)
        return dict(stopped, unknown=True) if out.get("unknown") else stopped
    warnings += list(out.get("warnings") or [])
    made = Counter(n["label"] for n in checked["request"]["nodes"] if n["origin"] == "AiExtracted")
    made["RELATED_TO"] += 1
    return {"ok": True, "pending": sum(made.values()), "counts": dict(made), "ids": out.get("ids", {}), "warnings": warnings,
            "relation": {"kind": need["kind"], "rank": need.get("rank")}, "handover": bool(need.get("handover"))}
