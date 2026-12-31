"""書き込み受付の MCP（ADR-002 D1・D2・D6。段階 L の L-1 の最初の一つ）。新しい個人の側（127.0.0.1:37687）にだけつなぐ。

- 照会口（nest/mcp_personal.py）とは別のプロセス。照会口に書く道具を足さない
- 道具は submit_proposal・link_organization・organization_candidates・choose_provider（承認・差し戻しは L-2 で足す。それまでは scripts/review_proposals.py）
- choose_provider：他の機関の書面の提供元を、職員が候補から選んで渡す（L-ウ。2026-12-30 河原さん。nest/gate/provider_choice.py）。
  submit_proposal は書面を書かず、候補の全部と候補の印を返す。Claude Desktop で「常に許可」にしない（docs/OPERATIONS.md）
- link_organization：submit_proposal が返した機関の候補から職員が選んだ機関を、未確定の関わりに結ぶ（2026-11-11 河原さん）。
  Claude は候補を番号つきで見せて尋ねるだけで、自分で選ばない。資源の側は読むだけ
- 職員の ID は道具の引数で受けない。環境変数 NEST_GATE_STAFF_ID か ~/.config/nest/nest-gate.env から読む（中身は Claude に読ませない）。
  Claude が別の人の名で案を出す余地を作らない
- 照会口と同じ歯止め（mcp_guard.require_personal_allowed）を通す：NEXT-02 がそろうか、架空の印のある DB のときだけ動く
- 書くのはゲート（nest/gate/）だけ。通った案は未確定（Pending）で入る。返すのは仮名・件数・新しい ID・理由だけで、実名も clientId も返さない。
  入れた先の仮名と件数は、通っても止まっても（0 件）必ず返す（summary・code・pending・counts。2026-11-10 河原さん）

起動：uv run --quiet python -m nest.mcp_gate
"""
import os
import time
from pathlib import Path

from nest import ids, mcp_entry, mcp_guard
from nest.gate import org_link, proposal, provider_choice

CONFIG = Path.home() / ".config" / "nest" / "nest-gate.env"
KEY = "NEST_GATE_STAFF_ID"
AGAIN = ("何も書いていない。止めた理由のとおりに案を作り直し、もう一度 submit_proposal で出す"
         "（理由を読み替えて通さない。JSON を人が手で直さない）")
DONE = "未確定（Pending）で入れた。承認は職員が一件ずつ、引用を見てから行う（今は scripts/review_proposals.py）"
CHOOSE = ("orgChoices の関わりごとに、候補を全部、番号つきで職員に見せ（名前・所在地・見分ける情報）、どれかを尋ねる。"
          "自分で選ばない。おすすめを付けない（候補が一件でも尋ねる）。selectable が偽の候補は「見分けられないので選べない」と添える。"
          "職員が会話で選んだ後にだけ、link_organization で結ぶ（印は一度だけ、%d 秒だけ有効。切れたら organization_candidates で"
          "引き直す）。「無い」と言われたら結ばない（機関未確定のまま）" % org_link.VALID_SECONDS)
LINK_AGAIN = "何も書いていない。印は使い切った。organization_candidates で候補を引き直し、職員に見せ直す（理由を読み替えて通さない）"
CHOOSE_PROVIDER = ("書面は何も書いていない。providerChoice の候補を全部、番号つきで職員に見せ（名前・所在地・見分ける情報）、"
                   "selectable が偽の候補は「見分けられないので選べない」と添え、"
                   "原文の提供元の名前と並べて、どれかを尋ねる。自分で選ばない。おすすめを付けない。候補が一件でも尋ねる。"
                   "職員が会話で選んだ後にだけ、choose_provider を呼ぶ（印は一度だけ、%d 秒だけ有効）。"
                   "「無い」「分からない」と言われたら呼ばない（書面は入れない）" % provider_choice.VALID_SECONDS)
NO_PROVIDER = "何も書いていない。候補を作らない・似た名前で代えない。職員に伝え、資源の側にその機関があるかを管理者に確かめてもらう"
TWINS = ("何も書いていない。候補は、名前も所在地も見分ける情報も同じで見分けられない。候補を職員に見せて、見分けられないことを伝える。"
         "どれかに決めない。管理者に資源の側を確かめてもらう")
DUPLICATE = "何も書いていない。同じ書面の同じ引用がすでに入っていることと、どの引用かを職員に伝える。この後どうするかは理由（errors）のとおりで、職員が決める"
CHOOSE_AGAIN = "何も書いていない。印は使い切った。submit_proposal からやり直し、候補を職員に見せ直す（理由を読み替えて通さない）"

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
    if isinstance(proposal_, dict) and proposal_.get("documentKind") == "ProvisionDocument":  # 書面：候補と印を返すだけ（L-ウ）
        out = provider_choice.offer(driver, resource_driver, staff_id(), code, original, proposal_)
        choice = out.get("providerChoice")
        nxt = (CHOOSE_PROVIDER if choice and choice["choiceToken"] else TWINS if choice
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
    summary = "%s の関わり %s の機関「%s」の候補は %d 件。何も書いていない" % (code, involvement_id, org_name, len(out["candidates"]))
    return dict(out, code=code, summary=summary, next=CHOOSE if out["choiceToken"] else out.get("note", ""))


def _link(driver, resource_driver, code, involvement_id, org_name, shown_name, shown_location, shown_detail, org_id, token):
    mcp_guard.require_personal_allowed(driver)
    out = org_link.confirm(driver, resource_driver, staff_id(), code, involvement_id, org_name, org_id, shown_name, shown_location,
                           shown_detail, token, now=time.time, store=org_link.STORE)
    if out["ok"]:
        summary = "%s の関わり %s を、原文の「%s」の機関として「%s」（所在地 %s。%s）に結んだ。関わりは未確定のまま。確定は職員の承認" % (
            code, involvement_id, org_name, out["name"], out["location"], out["detail"])
        return dict(out, code=code, summary=summary)
    return dict(out, code=code, summary="%s の関わり %s は機関に結んでいない" % (code, involvement_id), next=LINK_AGAIN)


def _choose(driver, code, provider_name, org_name, org_location, org_detail, org_id, token):
    mcp_guard.require_personal_allowed(driver)
    out = provider_choice.confirm(driver, staff_id(), code, token, provider_name, org_id, org_name, org_location, org_detail)
    if out["ok"]:
        parts = "・".join("%s %d" % (k, v) for k, v in sorted(out["counts"].items()))
        p = out["provider"]
        summary = "%s に未確定（Pending）で %d 件入れた（%s）。原文の提供元「%s」を、機関「%s」（所在地 %s。%s）として結んだ" % (
            code, out["pending"], parts, p["providerName"], p["name"], p["location"], p["detail"])
        return dict(out, code=code, summary=summary, next=DONE + "。提供元が違っていれば、その記録を差し戻す")
    return dict(out, pending=0, counts={}, code=code, summary="%s には何も入れていない（0 件）" % code,
                next=DUPLICATE if out.get("stage") == "duplicate" else CHOOSE_AGAIN)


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
    他の機関の書面（documentKind が ProvisionDocument）は、ここでは書かない。providerChoice（原文の提供元の名前・候補の全部・
    候補の印）が返るので、next のとおりに候補を全部職員に見せて尋ね、職員が選んだ後に choose_provider を呼ぶ。
    候補が無いときは、書かずに止まる。"""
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
    """未確定で機関の無い関わりについて、原文の機関の名前から候補を引き直す（読むだけ。何も書かない）。

    submit_proposal が返した候補の印（choiceToken）が切れたとき、使い切ったときに使う。
    code は本人の仮名、involvement_id は関わりの ID、org_name_in_document は根拠の記録の引用に書かれた機関の名前。
    返った候補を全部、番号つきで職員に見せて尋ねる。自分で選ばない。おすすめを付けない。候補が一件でも尋ねる。
    selectable が偽の候補は、見分けられないので選べない。職員が選んだ後に link_organization を呼ぶ。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d, resource_target.driver(d) as r:
        return _candidates(d, r, code, involvement_id, org_name_in_document)


@server.tool()
def link_organization(code: str, involvement_id: str, org_name_in_document: str, chosen_org_name: str, chosen_org_location: str,
                      chosen_org_detail: str, chosen_org_id: str, choice_token: str) -> dict:
    """submit_proposal か organization_candidates が返した候補から、職員が選んだ機関を、その関わりに結ぶ。

    呼んでよいのは、候補を全部、番号つきで職員に見せ（名前・所在地・見分ける情報）、職員が会話で一つを選んだ後だけ。
    自分で選ばない。おすすめを付けない。候補が一件でも尋ねる。「無い」と言われたら呼ばない（関わりは機関未確定のまま）。
    この道具は、Claude Desktop で毎回、人に可否を聞く設定で使う（「常に許可」にしない）。可否の画面で、職員が
    原文の機関の名前・選んだ機関の名前・所在地・見分ける情報を読んでから許可する。
    code は本人の仮名、involvement_id は関わりの ID、org_name_in_document は候補の orgName（原文の名前）。
    chosen_org_name・chosen_org_location・chosen_org_detail・chosen_org_id は、職員が選んだ候補の name・location・detail・orgId を
    そのまま（detail は見分ける情報：種類・サービスの種類・事業所番号）。
    choice_token は候補の印（choiceToken。一度だけ、短い時間だけ有効）。
    名前・所在地・見分ける情報が機関 ID と合わなければ、候補の一覧に無ければ、見分けられない候補なら、印が切れていれば、何も書かずに止まる。
    止まったら印は使い切りなので、organization_candidates で候補を引き直す。関わりは未確定のまま結ばれ、確定は職員の承認。
    返り値の summary（仮名・関わり・機関）を職員にそのまま伝える。ok が偽なら何も書いていない。errors をそのまま示す。"""
    from nest import connections, resource_target
    connections.probe("personal")
    with connections.driver("personal") as d, resource_target.driver(d) as r:
        return _link(d, r, code, involvement_id, org_name_in_document, chosen_org_name, chosen_org_location, chosen_org_detail,
                     chosen_org_id, choice_token)


@server.tool()
def choose_provider(code: str, provider_name_in_document: str, chosen_org_name: str, chosen_org_location: str,
                    chosen_org_detail: str, chosen_org_id: str, choice_token: str) -> dict:
    """他の機関の書面の提供元として、職員が候補から選んだ機関を渡し、書面の案を未確定（Pending）で入れる。

    呼んでよいのは、submit_proposal が返した候補を全部、番号つきで職員に見せ、職員が会話で一つを選んだ後だけ。
    自分で選ばない。おすすめを付けない。候補が一件でも職員に確かめる。「無い」「分からない」と言われたら呼ばない。
    この道具は、Claude Desktop で毎回、人に可否を聞く設定で使う（「常に許可」にしない）。可否の画面で、職員が
    原文の提供元の名前・選んだ機関の名前・所在地・見分ける情報を読んでから許可する。
    code は本人の仮名。provider_name_in_document は原文に書かれた提供元の名前（providerChoice の providerName）。
    chosen_org_name・chosen_org_location・chosen_org_detail・chosen_org_id は、職員が選んだ候補の name・location・detail・orgId を
    そのまま（detail は見分ける情報：種類・サービスの種類・事業所番号）。
    choice_token は候補の印（choiceToken。一度だけ、短い時間だけ有効）。
    名前・所在地・見分ける情報が機関 ID と合わなければ、候補の一覧に無ければ、印が切れていれば、何も書かずに止まる。
    止まったら印は使い切りなので、submit_proposal からやり直す。返り値の summary を職員にそのまま伝える。"""
    from nest import connections
    connections.probe("personal")
    with connections.driver("personal") as d:
        return _choose(d, code, provider_name_in_document, chosen_org_name, chosen_org_location, chosen_org_detail, chosen_org_id,
                       choice_token)


if __name__ == "__main__":
    server.run()
