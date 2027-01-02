"""書き込み受付の MCP（ADR-002 D1・D2・D6。段階 L の L-1 の最初の一つ）。新しい個人の側（127.0.0.1:37687）にだけつなぐ。

- 照会口（nest/mcp_personal.py）とは別のプロセス。照会口に書く道具を足さない
- provider_alias（E-2。2026-12-31 河原さん。台帳 G-154）：書面の提供元の候補が、原文の名前では無い・多すぎるとき、受付が Mac に
  文字を打つ窓を出し、職員がそこに別の呼び名を打つ。道具は呼び名を引数で受けず、返事・理由・注意・次にすることのどこにも呼び名を入れない
- 道具は submit_proposal・link_organization・organization_candidates・choose_provider・provider_alias・review_item・reject_reason・
  withdraw_reason
- 取り消しの案（changes の Withdraw。正典 v0.17。2027-01-01 河原さん。台帳 G-170）：submit_proposal が取り消しの案（CHP-…）を未確定で入れ、
  review_item の窓で職員が「承認する」を選んだ後、withdraw_reason の窓に職員が理由を打ったときに、対象と一緒に外れるものが無効になる。
  理由は道具の引数で受けず、返事のどこにも入れない。返事には、外したもの・残したもののラベルと ID だけを入れる
- 失効の案（changes。正典 v0.16。2027-01-01 河原さん。台帳 G-167）：submit_proposal が変更の案（CHP-…）を未確定で入れ、review_item の窓で
  職員が承認したときに、対象の禁忌・推奨ケアの終わりの日が書かれる。返事には、対象のラベルと ID だけを入れ、日付と事実の文は入れない
- review_item・reject_reason（L-エ。2027-01-01 河原さん。台帳 G-161〜G-163。nest/gate/review_window.py）：承認・差し戻しは、受付が Mac に出す窓で
  職員が行う。窓に出す中身（事実の文・引用・人や機関の名前）と差し戻しの理由は、返事・理由・注意・次にすることのどこにも入れない。
  長い中身は何枚かの窓に分け、承認・差し戻しのボタンは最後の一枚にだけ出す。読み切れなければ続きの印を返す。端末の道具は、窓を使えないときのために残す
- choose_provider・link_organization：機関を選ぶのは職員で、受付が Mac の画面に出す窓で行う（案 B。2026-12-31 河原さん。台帳 G-142・G-148。
  nest/gate/window.py）。道具は、選んだ機関を引数で受けない（候補の印だけ）。submit_proposal・organization_candidates は、候補の数と
  候補の印を返し、候補の中身を Claude に返さない。窓は、一覧と確かめを合わせて 110 秒で閉じ、書き込みは 10 秒まで。
  「選ばない」「やめる」・時間切れ・窓を出せないときは、何も書かない。会話で選ぶ形（Claude Desktop の可否の画面）に戻す道は無い
- 受付が終わるとき（Claude Desktop を閉じたとき）は、開いている窓を閉じ、何も書かない（_run）
- 資源の側は読むだけ
- 職員の ID は道具の引数で受けない。環境変数 NEST_GATE_STAFF_ID か ~/.config/nest/nest-gate.env から読む（中身は Claude に読ませない）。
  Claude が別の人の名で案を出す余地を作らない
- 照会口と同じ歯止め（mcp_guard.require_personal_allowed）を通す：NEXT-02 がそろうか、架空の印のある DB のときだけ動く
- 書くのはゲート（nest/gate/）だけ。通った案は未確定（Pending）で入る。返すのは仮名・件数・新しい ID・理由だけで、実名も clientId も返さない。
  入れた先の仮名と件数は、通っても止まっても（0 件）必ず返す（summary・code・pending・counts。2026-11-10 河原さん）

起動：uv run --quiet python -m nest.mcp_gate
"""
import os
import sys
import time
from pathlib import Path

from nest import ids, mcp_entry, mcp_guard
from nest.gate import org_link, person_choice, proposal, provider_choice, review_window, window

CONFIG = Path.home() / ".config" / "nest" / "nest-gate.env"
KEY = "NEST_GATE_STAFF_ID"
AGAIN = ("何も書いていない。止めた理由のとおりに案を作り直し、もう一度 submit_proposal で出す"
         "（理由を読み替えて通さない。JSON を人が手で直さない）")
DONE = ("未確定（Pending）で入れた。承認・差し戻しは職員が一件ずつ、受付が Mac に出す窓で中身を読んでから行う"
        "（review_item。窓を使えないときは、職員が端末で scripts/review_proposals.py）")
CUT_OFF = ("道具が時間切れやつながりの切れで終わったら（Request timed out など）、書かれたかどうかは分からない。"
           "出し直す前に、未確定の一覧で確かめる（確かめずに出し直さない）")
WINDOW = "窓は、一覧と確かめを合わせて %d 秒で閉じ、閉じたら何も書かない" % window.WINDOW_SECONDS
CHOOSE = ("orgChoices の関わりごとに、候補の数（candidateCount）と候補の印（choiceToken）が返る。候補の中身は返らない。"
          "印がある関わりは、職員に「Mac の画面に、機関を選ぶ窓が出ます」と伝えてから、一つずつ link_organization を呼ぶ"
          "（窓が閉じるまで、次を呼ばない）。選ぶのは職員で、受付が出す窓で行う。自分で選ばない・候補を言い当てようとしない。"
          + WINDOW + "。印は一度だけ、%d 秒だけ有効。切れたら organization_candidates で引き直す。" % org_link.VALID_SECONDS + CUT_OFF)
LINK_AGAIN = ("何も書いていない。印は使い切った。職員に理由（errors）をそのまま伝える。職員がもう一度選ぶと言ったら、"
              "organization_candidates で印を取り直してから link_organization を呼ぶ（理由を読み替えて通さない）")
CHOOSE_PROVIDER = ("書面は何も書いていない。候補の数（candidateCount）と候補の印（choiceToken）だけが返る。候補の中身は返らない。"
                   "職員に「Mac の画面に、提供元の機関を選ぶ窓が出ます」と伝えてから、choose_provider を呼ぶ。"
                   "選ぶのは職員で、受付が出す窓で行う。自分で選ばない・候補を言い当てようとしない。"
                   + WINDOW + "。印は一度だけ、%d 秒だけ有効。" % provider_choice.VALID_SECONDS + CUT_OFF)
ALIAS = ("書面は何も書いていない。原文の提供元の名前では、候補を示せなかった。引き直しの印（providerAlias の aliasToken）が返る。"
         "職員に、理由（errors）と、「Mac の画面に、別の呼び名を打つ窓が出ます。別の呼び名を知っていれば、そこに打ってください」と伝えてから、"
         "provider_alias を呼ぶ。呼び名は、職員が窓に打つ。会話では呼び名を尋ねない・受け取らない・自分で考えない。"
         "職員が会話に呼び名を書いても、案の providerName を書き換えて出し直さない（providerName は、原文に書かれた名前のまま）。"
         "窓に打つよう案内する。職員が別の呼び名を知らないと言ったら、provider_alias を呼ばず、資源の側にその機関があるかを管理者に確かめてもらう。"
         "窓は %d 秒で閉じる。印は一度だけ、%d 秒だけ有効" % (window.WINDOW_SECONDS, provider_choice.VALID_SECONDS))
ALIAS_FOUND = ("書面は何も書いていない。職員が窓に打った呼び名で、候補が見つかった。候補の数（candidateCount）と候補の印（choiceToken）だけが返る。"
               "呼び名も候補の中身も返らない（尋ねない・言い当てようとしない）。"
               "職員に「Mac の画面に、提供元の機関を選ぶ窓が出ます」と伝えてから、choose_provider を呼ぶ。選ぶのは職員で、受付が出す窓で行う。"
               + WINDOW + "。印は一度だけ、%d 秒だけ有効。" % provider_choice.VALID_SECONDS + CUT_OFF)
ALIAS_AGAIN = ("何も書いていない。引き直しの印は使い切った。職員に理由（errors）をそのまま伝える。職員がもう一度試すと言ったら、"
               "submit_proposal からやり直す（案の providerName は原文の名前のまま。書き換えて出し直さない。会話で呼び名を尋ねない）")
ALIAS_NO_WINDOW = ("何も書いていない。この Mac では窓を出せない。会話で呼び名を受ける形に戻さない。"
                   "職員に理由（errors）を伝え、管理者に確かめてもらう")
NO_PROVIDER = "何も書いていない。候補を作らない・似た名前で代えない。職員に伝え、資源の側にその機関があるかを管理者に確かめてもらう"
TWINS = ("何も書いていない。候補は、名前も所在地も見分ける情報も同じで見分けられない。見分けられないことを職員に伝える。"
         "どれかに決めない。管理者に資源の側を確かめてもらう")
DUPLICATE = "何も書いていない。同じ書面の同じ引用がすでに入っていることと、どの引用かを職員に伝える。この後どうするかは理由（errors）のとおりで、職員が決める"
CHOOSE_AGAIN = ("何も書いていない。印は使い切った。職員に理由（errors）をそのまま伝える。職員がもう一度選ぶと言ったら、"
                "submit_proposal からやり直す（理由を読み替えて通さない）")
CHOOSE_PERSON = ("何も書いていない。候補の数（candidateCount）と候補の印（choiceToken）だけが返る。人の名前・続柄は返らない（尋ねない・推測しない）。"
                 "職員に「Mac の画面に、続柄を足す人を選ぶ窓が出ます」と伝えてから、choose_person を印で呼ぶ。選ぶのは職員で、自分で選ばない。"
                 "pendingPeople が 1 以上なら、一覧に出ない未確定の人がいる。件数だけを伝え、その人に足すときは、先にその人を承認する（review_item）。" + WINDOW)
NO_PERSON = ("何も書いていない。職員に理由（errors）をそのまま伝える。未確定の人がいるときは、先にその人を承認する（review_item）。"
             "初めての人は、新しい人（newPeople）として出す。人を作らない・推測で選ばない")
PERSON_AGAIN = ("何も書いていない。印は使い切った。職員に理由（errors）をそのまま伝える。職員がもう一度選ぶと言ったら、"
                "submit_proposal からやり直す")
PERSON_DONE = ("続柄を未確定（Pending）で入れた。だれに足したかは、Claude には返らない。承認・差し戻しは、職員が受付の窓で、名前と根拠を読んでから行う"
               "（照会口で、この本人の支える人の照会（neo4j-support-db の照会 5）から、続柄が未確定の人の ID を引き、review_item を呼ぶ）。人が違っていれば、その続柄を差し戻す")
HANDOVER_DONE = ("交代の案を未確定（Pending）で入れた。まだ何も変わっていない（前の人は今のまま）。承認・差し戻しは、職員が受付の窓で、前の人・次の人の名前と"
                 "日付、「今日の緊急時には」の行を読んでから行う。ids の変更の案（CHP-…）を review_item に渡す。根拠の記録（REC-…）が未確定なら、"
                 "先にその記録を review_item で確かめる。次の人の未確定の続柄は、交代の案と一組で、人の窓（PER-… の review_item）・端末からは"
                 "承認も差し戻しもできない（交代の案の窓から決める）。だれが前の人・次の人かは、Claude には返らない（尋ねない・言い当てない）")
BUSY = "何も書いていない。別の窓が開いている。職員にその窓を先に済ませてもらい、閉じてから同じ印でもう一度呼ぶ"
NO_WINDOW = "何も書いていない。この Mac では窓を出せない。会話で選ぶ形に戻さない。職員に理由（errors）を伝え、管理者に確かめてもらう"
UNKNOWN = ("書かれたかどうかは分からない。出し直さない。職員に伝え、未確定の一覧で、入っているかを確かめる"
           "（照会口で本人の未確定の記録を見るか、職員が端末で scripts/review_proposals.py list）。入っていなければ、やり直す")


def _after_window(out, again):
    """窓の道具が止まったときの、次にすること。"""
    if out.get("unknown"):
        return UNKNOWN
    return {"busy": BUSY, "unavailable": NO_WINDOW}.get(out.get("window"), again)


REVIEW_NEXT = {
    "approved": ("承認した（有効になった）。職員に、承認した ID をそのまま伝える。ほかの未確定は、一件ずつ review_item で確かめる。"
                 "older があれば、同じ記録を根拠にする、危険度の違う古い禁忌が残っている。二件以上のこともある。"
                 "older の一件ずつ、ID を職員に伝え、その一件の riskChange と status で、下のとおりに分ける（まとめて「古いほう」と言わない）。"
                 "riskChange が Higher（新しいほうが重い）で、その一件の status が Active なら、その一件（ID を言う）を取り消すかを職員に尋ねる"
                 "（取り消しの案を一件ずつ出す。自分で決めて出さない）。status が Pending なら、取り消しでなく、"
                 "review_item の窓でその一件（ID を言う）を差し戻すよう職員に伝える。"
                 "riskChange が Lower（新しいほうが軽い）なら、危険度が下がったことを職員に伝える。"
                 "重いほうを残すか取り消すかは職員が決める。Claude から取り消しを勧めない"),
    "reject": ("まだ何も書いていない。職員が窓で「差し戻す」を選んだ。職員に「Mac の画面に、差し戻す理由を打つ窓が出ます」と伝えてから、"
               "rejectToken で reject_reason を呼ぶ。理由は職員が窓に打つ。会話で理由を尋ねない・受け取らない・自分で考えない"),
    "more": ("まだ何も書いていない。中身が長く、読み切れていない。職員に「続きの窓が出ます」と伝えてから、同じ code・target_id と "
             "continueToken で review_item を呼ぶ。印は一度だけ、%d 秒だけ有効。中身を言い当てようとしない" % review_window.choice.VALID_SECONDS),
    "rejected": ("差し戻した（理由は記録に残した。Claude には返らない）。dependents があれば、その記録を根拠にする未確定の事実が残っている。"
                 "自動では差し戻していない。件数と ID を職員に伝え、一件ずつ review_item で確かめる"),
    "withdraw": ("まだ何も変えていない。職員が窓で、取り消しの案の「承認する」を選んだ。職員に「Mac の画面に、取り消す理由を打つ窓が出ます」と"
                 "伝えてから、withdrawToken で withdraw_reason を呼ぶ。理由は職員が窓に打つ。会話で理由を尋ねない・受け取らない・自分で考えない"),
    "withdrawn": ("取り消した（理由は記録に残した。Claude には返らない）。職員に、取り消した件数と ID をそのまま伝える。"
                  "restored があれば「有効に戻った禁忌・推奨ケアがある」と ID を伝える。expired があれば「失効に変わった禁忌・推奨ケアが"
                  "ある（今日から、失効として出る）」と ID を伝える（有効に戻ったものと分けて言う）。handovers があれば、交代を取り消した："
                  "previousRestored が真なら「前の人の終わりの日を空に戻し、次の人のキーパーソンの続柄を外した」、偽なら"
                  "「前の人は戻らない。キーパーソンがいなくなる」と、人の ID でそのまま伝える（名前・日付は返らない。言い当てない）。sameRank があれば「同じ順位の有効なキーパーソンが n 人になった」と数を伝え、どちらかの終わりの案を出すかを職員に尋ねる。kept の pending（未確定のまま残したもの）は、"
                  "一件ずつ review_item で確かめて差し戻す。kept の siblings（同じ書面から入った、ほかの記録）があれば、件数と ID を"
                  "有効と未確定に分けて伝え、別人の書面なら残りも取り消しを続けるかを職員に尋ねる（自分で決めて続けない。"
                  "有効は一件ずつ取り消しの案、未確定は差し戻し）。取り消したものの中身は、照会口では読めない"),
    "withdraw_reason": ("何も変えていない。打たれた理由は使えなかった（どれで止まったかは reason）。職員に理由（errors）を伝え、"
                        "もう一度 withdrawToken で withdraw_reason を呼ぶ（会話で理由を尋ねない）"),
    "first": "何も書いていない。窓は出していない。first の記録（根拠の記録）を、先に一件ずつ review_item で確かめる",
    "restart": "何も書いていない。印は使い切った。職員に理由（errors）をそのまま伝え、初めから（印なしで）review_item を呼ぶ",
    "stopped": "何も書いていない。職員に理由（errors）をそのまま伝える。職員がもう一度と言ったら、review_item を呼ぶ（理由を読み替えて通さない）",
    "reason": ("何も書いていない。打たれた理由は使えなかった（どれで止まったかは reason）。職員に理由（errors）を伝え、"
               "もう一度 rejectToken で reject_reason を呼ぶ（会話で理由を尋ねない）"),
    "busy": "何も書いていない。別の窓が開いている。職員にその窓を先に済ませてもらい、閉じてからもう一度呼ぶ",
    "unavailable": ("何も書いていない。この Mac では窓を出せない。会話で承認・差し戻しを受ける形に戻さない。職員に理由（errors）を伝える。"
                    "職員が端末で scripts/review_proposals.py を使うか、管理者に確かめてもらう"),
}


HANDED = ("。handover は、交代を当てた印（前の人と次の人の ID だけ。名前・日付は返らない）。職員に、交代の案を承認したことと二人の ID を伝える。"
          "今日の緊急時にだれが出るかは、窓で職員が読んだとおり（Claude は言い当てない。照会口で確かめる）")
OTHER_RANKS = ("。otherRanks があれば、次の人は、その順位（順位 %s）のキーパーソンでもあり、その続柄は残っている。職員に伝え、"
               "その順位を終えるなら、終わりの案（補足メモの一行）を出すかを尋ねる（自分で決めて出さない）")
REMAINING = ("。remaining は、この人の、ほかの本人への未確定の続柄の件数。件数だけを職員に伝え、その本人を開いて review_item で確かめて"
             "もらう（どの本人かは返らない。尋ねない・言い当てない）")


def _review_next(out):
    if out.get("unknown"):
        return UNKNOWN
    if out.get("decision") in ("approved", "reject", "more", "rejected", "withdraw", "withdrawn"):
        hand = out.get("handover") or {}
        ranks = OTHER_RANKS % "・".join(str(r) for r in hand["otherRanks"]) if hand.get("otherRanks") else ""
        return REVIEW_NEXT[out["decision"]] + (HANDED if hand else "") + ranks + (REMAINING if out.get("remaining") else "")
    if out.get("first"):
        return REVIEW_NEXT["first"]
    if out.get("window") in ("busy", "unavailable"):
        return REVIEW_NEXT[out["window"]]
    if out.get("reason"):
        return REVIEW_NEXT["withdraw_reason" if out.get("withdrawToken") else "reason"]
    return REVIEW_NEXT["restart" if out.get("restart") else "stopped"]


HANDOVER_GONE = "前の人は戻らない。キーパーソンがいなくなる"


def _handover_back(h):
    """交代の取り消しの一行。人の ID だけ（名前・日付は入れない）。"""
    nxt = "、次の人 %s のキーパーソンの続柄を外した" % h["successorPersonId"] if h.get("successorPersonId") else ""
    if h.get("previousRestored"):
        two = "。同じ順位（%s）の有効なキーパーソンが %d 人になった" % (h["rank"], h["sameRank"]) if h.get("sameRank") else ""
        return "（交代の案 %s を取り消した：前の人 %s の終わりの日を空に戻し%s%s）" % (h["id"], h["previousPersonId"], nxt or "た", two)
    return "（交代の案 %s を取り消した%s。%s）" % (h["id"], nxt, HANDOVER_GONE)


def _review_summary(out, no_target="本人の仮名か対象の ID を確かめられなかった"):
    target = out.get("target")
    if not target:  # 印を読めなかったときなど、対象が分からない（2027-01-01 河原さん。台帳 G-165）
        return "%s：対象が分からない（%s）。%s" % (out["code"], no_target,
                                           "書かれたかどうかは分からない" if out.get("unknown") else "何も変えていない")
    name = "%s %s" % (target["label"], target["id"])
    if out.get("unknown"):
        return "%s：%s が書かれたかどうかは分からない" % (out["code"], name)
    applied = "".join("（%s %s の終わりの日を書いた）" % (a["label"], a["id"]) for a in out.get("applied") or [])  # 失効の案。日付は入れない
    if out.get("decision") == "withdrawn":  # 取り消し。件数と ID だけ（事実の文・理由・日付は入れない）
        gone = out.get("withdrawn") or []
        extra = len(gone) - 1 + len(out.get("relations") or [])
        return "%s：%s を承認し、%s %s を取り消した%s%s" % (
            out["code"], name, gone[0]["label"] if gone else "対象", gone[0]["id"] if gone else "",
            "。一緒に取り消したものは %d 件" % extra if extra > 0 else "",
            "".join("（%s %s は有効に戻った）" % (r["label"], r["id"]) for r in out.get("restored") or [])
            + "".join("（%s %s は失効に変わった）" % (r["label"], r["id"]) for r in out.get("expired") or [])
            + "".join(_handover_back(h) for h in out.get("handovers") or []))
    if out.get("handover"):  # 交代。人の ID だけ（名前・日付は入れない）
        h = out["handover"]
        applied += "（交代を当てた：前の人 %s%s%s）" % (
            h["previousPersonId"], "、次の人 %s" % h["successorPersonId"] if h.get("successorPersonId") else "（終わりだけ）",
            "。次の人も有効にした" if h.get("personActivated") else "")
    did = {"approved": "承認した", "rejected": "差し戻した"}.get(out.get("decision"))
    rest = "。ほかの本人への未確定の続柄が %d 件残っている" % out["remaining"] if did and out.get("remaining") else ""
    if did and out.get("decided") == "relations":  # 有効な人などの、続柄だけ（2027-01-02 河原さん。台帳 G-180）。人を承認したと言わない
        return "%s：%s の続柄 %d 本を%s（人の状態は変えていない）%s" % (out["code"], name, out.get("relations") or 0, did, rest)
    return "%s：%s %s%s%s" % (out["code"], name, "を" + did if did else "は何も変えていない", applied, rest)


def _review(driver, code, target_id, token, open_resource=None):
    mcp_guard.require_personal_allowed(driver)
    out = review_window.review(driver, staff_id(), code, target_id, token or None, open_resource)
    return dict(out, summary=_review_summary(out), next=_review_next(out))


def _reject_reason(driver, code, token, open_resource=None):
    mcp_guard.require_personal_allowed(driver)
    out = review_window.reason(driver, staff_id(), code, token, open_resource)
    return dict(out, summary=_review_summary(out, "差し戻しの印を読めなかった"), next=_review_next(out))


def _withdraw_reason(driver, code, token, open_resource=None):
    mcp_guard.require_personal_allowed(driver)
    out = review_window.withdraw(driver, staff_id(), code, token, open_resource)
    return dict(out, summary=_review_summary(out, "取り消しの印を読めなかった"), next=_review_next(out))


server = mcp_entry.Server("nest-gate")


class StaffSetting(mcp_entry.Told):
    """職員の ID の設定の誤り。文に、設定の値を入れない。"""


def staff_id():
    """この Mac の専門職の Staff ID。環境変数、無ければ設定のファイルから読む。"""
    value = os.environ.get(KEY)
    if not value and CONFIG.is_file():
        from dotenv import dotenv_values
        value = dotenv_values(CONFIG).get(KEY)
    if not value:
        raise StaffSetting("%s が設定されていない（%s）。管理者が設定する" % (KEY, CONFIG))
    if not ids.is_valid_id(value, "STF"):
        raise StaffSetting("%s は職員の ID（STF-…）でなければならない（%s）。管理者が直す" % (KEY, CONFIG))
    return value


def _submit(driver, code, original, proposal_, resource_driver=None):
    mcp_guard.require_personal_allowed(driver)
    if isinstance(proposal_, dict) and ("relations" in proposal_ or proposal.handover_needs_choice(proposal_, driver, code)):
        # 既にいる人に続柄を足す案（台帳 G-182）と、次の人が既にいる人の交代の案（台帳 G-183）：候補の数と印を返すだけ
        out = person_choice.offer(driver, staff_id(), code, original, proposal_)
        found = out.get("personChoice")
        nxt = CHOOSE_PERSON if found and found["choiceToken"] else NO_PERSON if out["stage"] == "choice" else AGAIN
        return dict(out, pending=0, counts={}, code=code, summary="%s には何も入れていない（0 件）" % code, next=nxt)
    if isinstance(proposal_, dict) and proposal_.get("documentKind") == "ProvisionDocument":  # 書面：候補と印を返すだけ（L-ウ）
        out = provider_choice.offer(driver, resource_driver, staff_id(), code, original, proposal_)
        choice = out.get("providerChoice")
        nxt = (CHOOSE_PROVIDER if choice and choice["choiceToken"] else TWINS if choice else ALIAS if out.get("providerAlias")
               else NO_PROVIDER if out["stage"] == "choice" else DUPLICATE if out["stage"] == "duplicate" else AGAIN)
        return dict(out, pending=0, counts={}, code=code, summary="%s には何も入れていない（0 件）" % code, next=nxt)
    out = proposal.submit(driver, staff_id(), code, original, proposal_, resource_driver=resource_driver)
    if out["ok"]:
        parts = "・".join("%s %d" % (k, v) for k, v in sorted(out["counts"].items()))
        summary = "%s に未確定（Pending）で %d 件入れた（%s）" % (code, out["pending"], parts)
    else:
        out = dict(out, pending=0, counts={})
        summary = "%s には何も入れていない（0 件）" % code
    nxt = (DONE + "。" + CHOOSE if out.get("orgChoices") else DONE) if out["ok"] else AGAIN
    if out["ok"] and out.get("handover"):
        nxt = HANDOVER_DONE
    return dict(out, code=code, summary=summary, next=nxt)


def _uses_resource(proposal_):
    """案が資源の側を使うか。書面（提供元の候補）と、機関の名前（orgName）のある関わりだけが使う。"""
    if not isinstance(proposal_, dict):
        return False
    if proposal_.get("documentKind") == "ProvisionDocument":
        return True
    involvements = proposal_.get("involvements")
    return isinstance(involvements, list) and any(isinstance(i, dict) and i.get("orgName") for i in involvements)


class _Down:
    """つながらないと分かった資源の側の代わり。使おうとしたら、待たずに元の例外を出す（候補は「引けなかった」と出る）。"""

    def __init__(self, cause):
        self._cause = cause

    def __getattr__(self, name):
        raise self._cause


def _candidates(driver, resource_driver, code, involvement_id, org_name):
    mcp_guard.require_personal_allowed(driver)
    out = org_link.offer(driver, resource_driver, staff_id(), code, involvement_id, org_name, now=time.time, store=org_link.STORE)
    if not out["ok"]:
        return dict(out, code=code, summary="%s の関わり %s の候補は引いていない" % (code, involvement_id))
    summary = "%s の関わり %s の機関「%s」の候補は %d 件。何も書いていない" % (code, involvement_id, org_name, out["candidateCount"])
    return dict(out, code=code, summary=summary, next=CHOOSE if out["choiceToken"] else out.get("note", ""))


def _link(driver, resource_driver, code, involvement_id, token):
    mcp_guard.require_personal_allowed(driver)
    out = org_link.confirm(driver, resource_driver, staff_id(), code, involvement_id, token, now=time.time, store=org_link.STORE)
    if out["ok"]:
        summary = "%s の関わり %s を、原文の「%s」の機関として「%s」（所在地 %s。%s）に結んだ。職員が窓で選んだ。関わりは未確定のまま。確定は職員の承認" % (
            code, involvement_id, out["orgName"], out["name"], out["location"], out["detail"])
        return dict(out, code=code, summary=summary)
    summary = ("%s の関わり %s を機関に結んだかどうかは分からない" if out.get("unknown") else "%s の関わり %s は機関に結んでいない") % (
        code, involvement_id)
    return dict(out, code=code, summary=summary, next=_after_window(out, LINK_AGAIN))


def _alias(driver, resource_driver, code, token):
    mcp_guard.require_personal_allowed(driver)
    out = provider_choice.alias(driver, resource_driver, staff_id(), code, token)
    found = out.get("providerChoice")
    if found and found["choiceToken"]:
        nxt = ALIAS_FOUND
    elif found:
        nxt = TWINS
    elif out.get("stage") == "duplicate":
        nxt = DUPLICATE
    else:
        nxt = {"busy": BUSY, "unavailable": ALIAS_NO_WINDOW}.get(out.get("window"), ALIAS_AGAIN)
    return dict(out, pending=0, counts={}, code=code, summary="%s には何も入れていない（0 件）" % code, next=nxt)


def _choose(driver, code, token):
    mcp_guard.require_personal_allowed(driver)
    out = provider_choice.confirm(driver, staff_id(), code, token)
    if out["ok"]:
        parts = "・".join("%s %d" % (k, v) for k, v in sorted(out["counts"].items()))
        p = out["provider"]
        summary = "%s に未確定（Pending）で %d 件入れた（%s）。原文の提供元「%s」を、機関「%s」（所在地 %s。%s）として結んだ。職員が窓で選んだ" % (
            code, out["pending"], parts, p["providerName"], p["name"], p["location"], p["detail"])
        if p.get("byAlias"):
            summary += "。候補は、職員が窓に打った別の呼び名で探した（呼び名は、原文の名前と並べて記録に残した。承認のときに職員が確かめる）"
        return dict(out, code=code, summary=summary, next=DONE + "。提供元が違っていれば、その記録を差し戻す")
    summary = "%s に書かれたかどうかは分からない" % code if out.get("unknown") else "%s には何も入れていない（0 件）" % code
    return dict(out, pending=0, counts={}, code=code, summary=summary,
                next=DUPLICATE if out.get("stage") == "duplicate" else _after_window(out, CHOOSE_AGAIN))


def _choose_person(driver, code, token):
    mcp_guard.require_personal_allowed(driver)
    out = person_choice.confirm(driver, staff_id(), code, token)
    if out["ok"]:
        parts = "・".join("%s %d" % (k, v) for k, v in sorted(out["counts"].items()))
        summary = "%s に未確定（Pending）で %d 件入れた（%s）。職員が窓で選んだ人に、続柄「%s」を足した" % (
            code, out["pending"], parts, person_choice.relation_name(out["relation"]["kind"], out["relation"]["rank"]))
        if out.get("handover"):
            summary = "%s に未確定（Pending）で %d 件入れた（%s）。職員が窓で選んだ人を次の人にして、交代の案を入れた" % (code, out["pending"], parts)
        return dict(out, code=code, summary=summary, next=HANDOVER_DONE if out.get("handover") else PERSON_DONE)
    summary = "%s に書かれたかどうかは分からない" % code if out.get("unknown") else "%s には何も入れていない（0 件）" % code
    return dict(out, pending=0, counts={}, code=code, summary=summary, next=_after_window(out, PERSON_AGAIN))


@server.tool()
def submit_proposal(code: str, original: str, proposal: dict) -> dict:
    """書き込みの案（narrative-extractor の JSON）を、入口の点検とゲートに通し、未確定（Pending）で入れる。

    呼ぶ前に、対象の本人の仮名（C-……）を職員に復唱して確かめ、「はい」を得てから呼ぶ（取り違えを防ぐ）。
    code は本人の仮名、original は職員が渡した原文（引用の照合と指紋にだけ使い、DB に入れない）、proposal は案。
    返り値の summary（入れた先の仮名と件数）は、通っても止まっても、そのまま職員に伝える。復唱した仮名と同じかを職員が確かめる。
    返り値の ok が偽なら何も書いていない。errors の理由を職員に示し、理由のとおりに案を作り直して出し直す。
    stage は止まった場所（input：案の形・本人の指定、intake：入口の点検、gate：ゲート、choice：書面の提供元を選ぶ前、
    duplicate：同じ書面の、同じ引用の記録がすでに入っている）。duplicate のときは、どの引用がすでに入っているかを職員に伝える。
    自分で言い換えて出し直さない。新しい引用だけで作り直すか、差し戻すかは、errors の案内のとおりに職員が決める。
    warnings に「同じ原文から、すでに … 件」「同じ書面から、すでに … 件」「別の書面から、同じ引用」と出たら、そのまま職員に伝える。
    他の機関の書面（documentKind が ProvisionDocument）は、ここでは書かない。providerChoice（原文の提供元の名前・候補の数・
    候補の印）が返る。候補の中身は返らない。next のとおりに、窓が出ることを職員に伝えてから choose_provider を呼ぶ。
    選ぶのは職員で、受付が Mac に出す窓で行う。候補が無いときは、書かずに止まる。
    候補が無いとき・多すぎて全部を示せないときは、providerAlias（原文の提供元の名前・引き直しの印）が返る。next のとおりに、
    別の呼び名を打つ窓が出ることを職員に伝えてから provider_alias を呼ぶ。呼び名は職員が窓に打つ。会話で呼び名を尋ねない・受け取らない。
    職員が会話に呼び名を書いても、案の providerName を書き換えて出し直さない（providerName は原文に書かれた名前のまま）。
    関わりの機関（orgChoices）も同じで、候補の数と印だけが返る。link_organization を呼ぶと、窓が出る。
    失効の案（proposal の changes。今ある禁忌・推奨ケアが、今は当てはまらなくなったとき）も、ここから出す。変更の案（CHP-…）が
    未確定で入り、禁忌・推奨ケアはまだ変わらない。職員が review_item の窓で承認したときに、終わりの日が書かれる。
    既にある有効な記録（REC-…）を根拠にする失効の案だけのときは、original は空でよい。終わりの日を自分で決めない
    （根拠の引用か、記録の日付に無ければ止まる）。同じ対象に未確定の失効の案があると止まり、先にある案の ID（CHP-…）が errors に出る。
    根拠の引用に違う日付が二つ以上あると、warnings に注意が出る（止まらない）。どれが終わりの日かを職員に確かめる。受診した日・聞いた日を、
    終わりの日と取り違えない。
    取り消しの案（changes の kind が Withdraw。そもそも事実でなかったもの：取り違え・別人の書面・読み違い）も、ここから出す。
    形は {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Withdraw", "targetId": 有効な禁忌・推奨ケア・記録・承認済みの失効の案・交代の案の ID}]}。
    承認済みの交代の案（と、その根拠の記録）を取り消すと、前の人の終わりの日が空に戻り、次の人のキーパーソンの続柄が外れる（次の人と、
    ほかの続柄は残る）。同じ順位に、後から承認された交代・終わりの案があると止まる：errors に出る ID を、新しいものから順に取り消す。
    一回に一件で、ほかのものと一緒に出さない。original は空。理由・引用・日付を案に書かない（書くと止まる）。
    理由は、職員が承認のときに Mac の窓に打つ。Claude は受け取らない・尋ねない。前は事実で今は当てはまらないものは、取り消しではなく失効で出す。
    承認済みの記録に、書き漏らした事実を後から足すのも、ここから出す。禁忌・推奨ケア・手帳と受給者証・診断・希望・親の役割・
    年金と手当・生活歴の欄の一件ずつに、evidenceRecordId（有効な記録の ID。REC-…）を書ける。quote は、その記録に残っている引用の
    中にある文字と一字も違わないこと（空白や句読点も変えない）。事実だけが未確定で入り、新しい記録は作らない。既にある記録だけを
    根拠にするときは、facts は要らず、original は空でよい。書面の記録を根拠にするときも documentKind は OwnCaseRecord。
    続柄と関わりも、同じ形で足せる（新しい人の relation と、機関の名前（orgName）が指した引用にある involvements に evidenceRecordId）。
    後見（任意後見を含む）・任意代理の関わり、本人以外の人の関わり、終了予定日は足せない（原文を添えて出す）。
    面接記録は、この形では足せない。同じ記録を根拠に、同じ内容の事実が未確定・有効・失効であれば止まり、その ID が
    errors に出る。前に取り消した・差し戻した同じ内容があるとき、危険度の違う同じ禁忌があるときは、warnings に ID が出る（止まらない）。
    そのまま職員に伝える。危険度の違う同じ禁忌は、新しいほうが承認された後に、古いほうの取り消しの案を出す（先に取り消さない）。
    新しい人（newPeople）をキーパーソンにする案も、ここから出す。その人の relation を一覧にして、続柄と KeyPerson を並べる
    （[{"kind": "Sibling", "quote": …}, {"kind": "KeyPerson", "quote": …, "rank": 1}]）。書けるのは、自分の記録の案で、
    職員が原文に足した補足メモの一行があるときだけ（キーパーソン：〈呼び方〉（順位 n）。原文の一行がそれだけ）。原文の事実からは書かない
    （原文にそう書いてあれば、職員に補足メモの一行を頼む。自分で足さない）。呼び方は続柄の語ちょうど一つで、その人の続柄の引用に同じ語が
    あること。rank は補足メモに書かれた順位と同じ数。書かれていなければ職員に尋ねる（自分で決めない）。同じ順位で期間の重なる人がいると止まる（errors をそのまま職員に示す）。
    既にいる人に続柄を足す案（proposal の relations）も、ここから出す。形は {"documentKind": "OwnCaseRecord", "facts": […],
    "relations": [{"kind": …, "quote": …}]}。一回に一件で、一緒に書けるのは facts だけ。人の ID・名前は書かない（書くと止まる）。
    personChoice（候補の数・未確定の人の数・候補の印）が返る。人の名前・続柄は返らない。next のとおりに、窓が出ることを職員に伝えてから
    choose_person を呼ぶ。選ぶのは職員で、受付が Mac に出す窓で行う。既にいる人をキーパーソンにするときは、kind を KeyPerson、
    quote を補足メモの一行、rank をその順位にする。続柄の語が無い人（支援者など）は、職員に「キーパーソン：既にいる人（順位 n）」と
    書いてもらう（新しい人には使えない）。既にある有効な記録を根拠にするときは evidenceRecordId を書く（facts と original は要らない）。
    キーパーソンの根拠にできるのは、補足メモの一行だけの記録。
    キーパーソンの交代・終わりの案（changes の Handover）も、ここから出す。形は {"documentKind": "OwnCaseRecord", "facts": [補足メモの一行の事実],
    "changes": [{"kind": "Handover", "quote": 補足メモの一行}]}。書けるのは、職員が原文に足した補足メモの決まった一行があるときだけ
    （「キーパーソンの交代：〈前の人〉から〈次の人〉へ（順位 n、YYYY年M月D日から）」か「キーパーソンの終わり：〈前の人〉（順位 n、YYYY年M月D日まで）」。
    原文の一行がそれだけ。年・月・日がそろっていなければ職員に尋ねる）。人の ID・日付・順位は書かない（受付が補足メモから読み、前の人は
    その順位の今のキーパーソンを DB から読む。一本に決まらなければ止まる）。次の人が新しい人なら、newPeople にその一人（続柄つき。KeyPerson は
    書かない）を書き、changes の successor にその名札を書く。次の人が既にいる人なら、successor も newPeople も書かない：personChoice が返るので、
    窓が出ることを職員に伝えてから choose_person を呼ぶ（職員が窓で選ぶ）。一回に一つの交代。一緒に書けるのは facts と newPeople だけ。
    入った交代の案（CHP-…）は、review_item の窓で職員が承認する（承認で、前の人の終わりの日と次の人の続柄が一度に入る）。
    次の人を選び間違えて差し戻した後など、同じ補足メモの記録が既にあって「二重登録」で止まるときは、その記録を根拠に出し直す：
    original は空、形は {"documentKind": "OwnCaseRecord", "changes": [{"kind": "Handover", "evidenceRecordId": 有効な補足メモの記録の ID}]}
    （quote と facts は書かない。日付・順位・呼び方は、受付がその記録の引用から読む。次の人の書き方は同じ）。その記録が
    未確定なら、先にその記録を承認するか差し戻す。
    この道具が時間切れやつながりの切れで終わったら、書かれたかどうかは分からない。出し直す前に、未確定の一覧で確かめる。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d:
        public = connections.resource_target() == "public"
        if public and not _uses_resource(proposal):  # 資源の側を使わない案は、資源の側を開かない（2026-12-31 河原さん。台帳 G-139）
            return _submit(d, code, original, proposal)
        down = None
        try:
            with resource_target.driver(d) as r:  # 印が合わなければ、書く前にここで止まる
                return _submit(d, code, original, proposal, resource_driver=r)
        except resource_target.Unreachable as e:
            # 向き先が公開で、自分の記録のときだけ、main と同じく記録は入れる。書面と、向き先が架空のときは、何も書かずに止まる
            if not public or proposal.get("documentKind") == "ProvisionDocument":
                raise
            down = e
        return _submit(d, code, original, proposal, resource_driver=_Down(down.cause))


@server.tool()
def organization_candidates(code: str, involvement_id: str, org_name_in_document: str) -> dict:
    """未確定で機関の無い関わりについて、原文の機関の名前から候補を引き直し、候補の数と候補の印を返す（読むだけ。何も書かない）。

    submit_proposal が返した候補の印（choiceToken）が切れたとき、使い切ったときに使う。
    code は本人の仮名、involvement_id は関わりの ID、org_name_in_document は根拠の記録の引用に書かれた機関の名前。
    候補の中身は返らない（職員が、受付の出す窓で見る）。印が返ったら、窓が出ることを職員に伝えてから link_organization を呼ぶ。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d, resource_target.driver(d) as r:
        return _candidates(d, r, code, involvement_id, org_name_in_document)


@server.tool()
def link_organization(code: str, involvement_id: str, choice_token: str) -> dict:
    """未確定で機関の無い関わりについて、受付が Mac の画面に窓を出し、職員がそこで候補から機関を選んで、関わりに結ぶ。

    選ぶのは職員。この道具は、選んだ機関を受け取らない（引数は、本人の仮名・関わりの ID・候補の印だけ）。
    呼ぶ前に、職員に「Mac の画面に、機関を選ぶ窓が出ます」と伝える。窓は、候補の一覧（名前・所在地・見分ける情報）と、
    選んだ機関を確かめる窓の二つ。両方を通ったときだけ結ぶ。「選ばない」「やめる」・時間切れ・窓を出せないときは、何も書かない。
    窓は、二つを合わせて 110 秒で閉じる。窓が開いている間は、ほかの窓の道具を呼ばない（呼んでも止まる）。
    choice_token は submit_proposal か organization_candidates が返した候補の印（一度だけ、短い時間だけ有効）。
    関わりは未確定のまま結ばれ、確定は職員の承認。返り値の summary（仮名・関わり・選ばれた機関）を職員にそのまま伝える。
    ok が偽なら errors をそのまま示し、next のとおりにする。unknown が真なら、書かれたかどうかは分からない。
    この道具が時間切れやつながりの切れで終わったとき（Request timed out など）も、書かれたかどうかは分からない。
    出し直す前に、未確定の一覧で確かめる。確かめずに出し直さない。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d, resource_target.driver(d) as r:
        return _link(d, r, code, involvement_id, choice_token)


@server.tool()
def choose_provider(code: str, choice_token: str) -> dict:
    """他の機関の書面の提供元について、受付が Mac の画面に窓を出し、職員がそこで候補から機関を選んで、書面の案を未確定（Pending）で入れる。

    選ぶのは職員。この道具は、選んだ機関を受け取らない（引数は、本人の仮名と候補の印だけ）。
    呼ぶ前に、職員に「Mac の画面に、提供元の機関を選ぶ窓が出ます」と伝える。窓は、候補の一覧（名前・所在地・見分ける情報）と、
    選んだ機関を確かめる窓の二つ。両方を通ったときだけ書く。「選ばない」「やめる」・時間切れ・窓を出せないときは、何も書かない。
    候補が一件でも、窓で職員が確かめる。窓は、二つを合わせて 110 秒で閉じる。窓が開いている間は、ほかの窓の道具を呼ばない。
    choice_token は submit_proposal が返した候補の印（providerChoice の choiceToken。一度だけ、短い時間だけ有効）。
    返り値の summary（仮名・件数・選ばれた機関）を職員にそのまま伝える。ok が偽なら errors をそのまま示し、next のとおりにする。
    unknown が真なら、書かれたかどうかは分からない。
    この道具が時間切れやつながりの切れで終わったとき（Request timed out など）も、書かれたかどうかは分からない。
    出し直す前に、未確定の一覧で確かめる。確かめずに出し直さない。"""
    from nest import connections
    connections.probe("personal")
    with connections.driver("personal") as d:
        return _choose(d, code, choice_token)


@server.tool()
def choose_person(code: str, choice_token: str) -> dict:
    """既にいる人に続柄を足す案について、受付が Mac の画面に窓を出し、職員がそこで人を選んで、続柄を未確定（Pending）で入れる。

    選ぶのは職員。この道具は、選んだ人を受け取らない（引数は、本人の仮名と候補の印だけ）。人の名前・かな・今の続柄は、窓にだけ出る。
    返事には入らない（尋ねない・推測しない）。
    呼ぶ前に、職員に「Mac の画面に、続柄を足す人を選ぶ窓が出ます」と伝える。窓は、人の一覧（名前・今の続柄・登録の日）と、
    選んだ人を確かめる窓の二つ。両方を通ったときだけ書く。「選ばない」「やめる」・時間切れ・窓を出せないときは、何も書かない。
    一覧に出るのは、その本人に続柄のある有効な人だけ。未確定の人は出ない（先にその人を承認してから、出し直す）。
    交代の次の人（既にいる人）も、この窓で職員が選ぶ。前の人と同じ人を選ぶと止まる。入るのは未確定の交代の案で、承認は review_item の窓で行う。
    並べても見分けられない人は選べない。窓は、二つを合わせて 110 秒で閉じる。窓が開いている間は、ほかの窓の道具を呼ばない。
    choice_token は submit_proposal が返した候補の印（personChoice の choiceToken。一度だけ、短い時間だけ有効）。
    返り値の summary（仮名・件数・足した続柄）を職員にそのまま伝える。ok が偽なら errors をそのまま示し、next のとおりにする。
    unknown が真なら、書かれたかどうかは分からない。
    この道具が時間切れやつながりの切れで終わったとき（Request timed out など）も、書かれたかどうかは分からない。
    出し直す前に、未確定の一覧で確かめる。確かめずに出し直さない。"""
    from nest import connections
    connections.probe("personal")
    with connections.driver("personal") as d:
        return _choose_person(d, code, choice_token)


@server.tool()
def provider_alias(code: str, alias_token: str) -> dict:
    """他の機関の書面の提供元の候補が、原文の名前では無い・多すぎるとき、受付が Mac の画面に文字を打つ窓を出し、職員がそこに打った別の呼び名で候補を引き直す（読むだけ。何も書かない）。

    呼び名を打つのは職員。この道具は、呼び名を受け取らない（引数は、本人の仮名と引き直しの印だけ）。呼び名は Claude に返らない。
    職員が機関を選んで書き込んだときは、呼び名は原文の名前と並べて記録に残る（承認する人が端末で確かめる。照会口からは読めない）。
    会話で呼び名を尋ねない・受け取らない・自分で考えない。職員が会話に呼び名を書いても、案の providerName を書き換えて出し直さない。
    窓に打つよう案内する。呼ぶ前に、職員に「Mac の画面に、別の呼び名を打つ窓が出ます」と伝える。窓は 110 秒で閉じる。
    窓が開いている間は、ほかの窓の道具を呼ばない（呼んでも止まる）。
    alias_token は submit_proposal が返した引き直しの印（providerAlias の aliasToken。一度だけ、短い時間だけ有効）。
    候補が見つかれば、providerChoice（原文の提供元の名前・候補の数・候補の印）が返る。候補の中身は返らない。next のとおりに、
    窓が出ることを職員に伝えてから choose_provider を呼ぶ。窓には、原文の名前と職員が打った呼び名の両方が出る。
    呼び名が使えないとき（空・短すぎる・長すぎる・見えない文字・原文の名前と同じ）は、候補を引かずに止まり、どれで止まったか（alias）だけが返る。
    「やめる」・時間切れ・窓を出せないとき・呼び名でも候補が無いときも、何も書かない。errors をそのまま職員に伝え、next のとおりにする。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d, resource_target.driver(d) as r:
        return _alias(d, r, code, alias_token)


@server.tool()
def review_item(code: str, target_id: str, continue_token: str = "") -> dict:
    """未確定の一件について、受付が Mac の画面に確かめの窓を出し、職員がそこで中身を読んで、承認する・差し戻す・やめるを選ぶ。

    決めるのは職員。この道具は、承認か差し戻しかを引数で受けない（引数は、本人の仮名・対象の ID・続きの印だけ）。
    呼ぶ前に、対象の本人の仮名（C-……）と ID を職員に復唱し、「Mac の画面に、確かめの窓が出ます」と伝える。
    窓には、その一件の中身（事実の文、根拠の引用、確度と情報源、出どころ、人や機関の名前）が出る。中身は Claude に返らない。
    尋ねない・言い当てようとしない。長い中身は何枚かの窓に分かれ、承認・差し戻しのボタンは最後の一枚にだけ出る。
    Return キーだけでは承認にも差し戻しにもならない（既定のボタンは「やめる」）。窓は 110 秒で閉じる。窓が開いている間は、ほかの窓の道具を呼ばない。
    decision が approved なら承認した。reject なら、まだ何も書いていない：next のとおりに reject_reason を呼ぶ。
    人（PER-…）の承認で変わるのは、code の本人への続柄だけ。decided が relations のときは、有効な人の未確定の続柄だけを承認した
    （人の状態は変えていない。summary のとおりに「続柄を承認した」と伝え、「人を承認した」と言わない）。remaining は、この人の、
    ほかの本人への未確定の続柄の件数。件数だけを職員に伝え、その本人を開いて確かめてもらう（どの本人かは返らない。尋ねない）。
    失効の案（CHP-…）を承認すると、対象の禁忌・推奨ケアに終わりの日が書かれ、applied に対象のラベルと ID が返る（日付と事実の文は返らない）。
    取り消しの案（CHP-…）で職員が「承認する」を選んだときは、decision が withdraw で、まだ何も変えていない：next のとおりに、
    withdrawToken で withdraw_reason を呼ぶ（理由を打つ窓が出る）。窓には、一緒に取り消すものが一つずつ出る。
    more なら、読み切れていない：next のとおりに、continueToken を continue_token に渡してもう一度呼ぶ（印は一度だけ、短い時間だけ有効）。
    first が返ったら、根拠の記録が未確定で、窓は出していない。first の記録を先に確かめる。
    ok が偽なら errors をそのまま職員に示し、next のとおりにする。理由を読み替えて通さない。一件ずつ呼ぶ（まとめて承認する道具は無い）。
    unknown が真なら、書かれたかどうかは分からない。この道具が時間切れやつながりの切れで終わったとき（Request timed out など）も同じ。
    出し直す前に、未確定の一覧で確かめる。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d:
        return _review(d, code, target_id, continue_token, open_resource=lambda: resource_target.driver(d))


@server.tool()
def reject_reason(code: str, reject_token: str) -> dict:
    """review_item の窓で職員が「差し戻す」を選んだ後に、受付が Mac の画面に理由を打つ窓を出し、職員が打った理由で差し戻す。

    理由を打つのは職員。この道具は、理由を受け取らない（引数は、本人の仮名と差し戻しの印だけ）。理由は Claude に返らない
    （記録に残り、承認する人が端末で見る。照会口からは読めない）。会話で理由を尋ねない・受け取らない・自分で考えない。
    呼ぶ前に、職員に「Mac の画面に、差し戻す理由を打つ窓が出ます」と伝える。窓は 110 秒で閉じる。
    reject_token は review_item が返した差し戻しの印（rejectToken。一度だけ、短い時間だけ有効）。
    理由が使えないとき（空・短すぎる・長すぎる・改行）は、書かずに止まり、どれで止まったか（reason）と新しい印が返る。
    decision が rejected なら差し戻した。dependents（その記録を根拠にする未確定の事実のラベルと ID）があれば、件数と ID を職員に伝える。
    人（PER-…）の差し戻しで変わるのは、code の本人への続柄だけ。decided が relations のときは、続柄だけを差し戻した
    （人の状態は変えていない：有効な人か、ほかの本人への未確定の続柄が残っている人）。remaining は、ほかの本人への未確定の続柄の件数。
    件数だけを職員に伝える。
    「やめる」・窓を出せないときは、何も書かない。errors をそのまま職員に伝え、next のとおりにする。
    unknown が真なら、書かれたかどうかは分からない。出し直す前に、未確定の一覧で確かめる。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d:
        return _reject_reason(d, code, reject_token, open_resource=lambda: resource_target.driver(d))


@server.tool()
def withdraw_reason(code: str, withdraw_token: str) -> dict:
    """review_item の窓で職員が取り消しの案の「承認する」を選んだ後に、受付が Mac の画面に理由を打つ窓を出し、職員が打った理由で取り消す。

    理由を打つのは職員。この道具は、理由を受け取らない（引数は、本人の仮名と取り消しの印だけ）。理由は Claude には返らない
    （記録に残り、管理者が端末で見る。照会口からは読めない）。会話で理由を尋ねない・受け取らない・自分で考えない。
    呼ぶ前に、職員に「Mac の画面に、取り消す理由を打つ窓が出ます」と伝える。窓は 110 秒で閉じる。
    withdraw_token は review_item が返した取り消しの印（withdrawToken。一度だけ、短い時間だけ有効）。
    理由が使えないとき（空・短すぎる・長すぎる・改行）は、何も変えずに止まり、どれで止まったか（reason）と新しい印が返る。
    decision が withdrawn なら取り消した。withdrawn は取り消したもの（対象が先頭。記録を取り消したときは、その記録だけを根拠にする
    事実・確認の記録・承認済みの失効の案・交代の案も）、relations は続柄を外した人、restored は有効に戻った禁忌・推奨ケア、
    handovers は取り消した交代（前の人と次の人の ID、順位、previousRestored：前の人の終わりの日を空に戻したか。偽なら、前の人は戻らず、
    その順位のキーパーソンがいなくなる。sameRank があれば、前の人を戻した後の、同じ順位の有効なキーパーソンの人数）、
    expired は失効に変わった禁忌・推奨ケア（後の失効の案を取り消して、過ぎた日に戻ったもの。今日から失効として出る）、kept は残したもの
    （pending：未確定のまま残した事実。後で差し戻す。siblings：同じ書面から入った、ほかの記録の ID。active は有効、pending は未確定）。
    どれもラベルと ID だけで、中身は返らない。siblings があれば、件数と ID を職員に伝え、別人の書面なら残りも続けるかを職員に尋ねる。
    窓を出した後に中身が変わっていたら、何も変えずに止まる（初めから review_item）。
    「やめる」・窓を出せないときは、何も変えない。errors をそのまま職員に伝え、next のとおりにする。
    unknown が真なら、書かれたかどうかは分からない。出し直す前に、未確定の一覧で確かめる。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d:
        return _withdraw_reason(d, code, withdraw_token, open_resource=lambda: resource_target.driver(d))


def _run():
    """受付を動かす。終わるとき（Claude Desktop を閉じたとき・止められたとき）は、開いている窓を閉じる。窓を閉じた後は何も書かない。"""
    import atexit
    import signal
    atexit.register(window.shutdown)
    try:
        window.watch(os.dup(sys.stdin.fileno()))  # 道具が窓を待っている間に Claude Desktop が閉じても、窓を閉じる
    except (OSError, ValueError):
        pass
    signal.signal(signal.SIGTERM, lambda *a: (window.shutdown(), sys.exit(0)))
    try:
        server.run()
    finally:
        window.shutdown()


if __name__ == "__main__":
    _run()
