"""読み取りだけの MCP の包みの歯止め（N-22。ADR-001 D6・D11-2、external-api NEXT-02）。個人の側と資源の側で共有する。

Community 版には DB の側の権限が無いので、ここで止める。手本：tsunagu-net の枝 claude/tender-dijkstra-xo3wwc の
コミット d8e6e2d の tsunagu/mcp_resource.py（読むだけ）。
- 受け取った Cypher を先に EXPLAIN にかけ、問い合わせの種類（query_type）が読み取り（r）でなければ実行しない。歯止めはここ。
  実行のときの routing_="r"（読み取りのトランザクション）は保険で、アクセス制御にはならない（tsunagu-net G-14）
- 種類が r でも、計画に LOAD CSV があれば実行しない（DB から外への通信・ファイル読みになる）
- 手続きの呼び出しは許可の一覧（ALLOWED_PROCEDURES）だけ。apoc.* は入れない
- 計画が読めないときは実行しない（閉じる側に倒す）。EXPLAIN・PROFILE つきと空も拒否する
- 返す行は流しながら MAX_ROWS で止める。全部を受け取ってから切らない。Cypher に行数の制限を差し込まない
  切れたかどうかは、上限の次の 1 行があるかで知る。MCP の道具は行の一覧と別に truncated と上限（maxRows）を返す（台帳 G-87）
個人の側だけ（personal=True）：
- 注釈（// と /* */）、実名・かな・電話・住所・生年月日（SENSITIVE）の項目の名前を含む問い合わせ、properties()・keys()・{.*}、
  動的な項目の読み（n[k]・n['…']）を、実行の前に拒否する
- 返すノード・マップから SENSITIVE の項目を外す。返す値のうち、DB にある SENSITIVE の値とそっくり同じ文字列は伏せる
- 記録の原文全体（text）は返さない。引用（quote）は自由な Cypher では読ませず、求められたときだけ専用の道具で
  QUOTE_MAX 字までを返す（2026-11-06 河原さん。台帳 G-42 (1)。語りの中の人は役割の名前で書く運用と両方）
- 包みが動く条件（require_personal_allowed）：NEXT-02 の歯止め（機能の設定と契約の確認の記録）がそろうか、
  つないでいる DB に架空の印（NestLiveProbe。台帳 G-51）があるときだけ。どちらも無ければ拒否する（台帳 G-54 (3)）
  この歯止めは Claude へ送る経路（MCP の包み、caller="mcp"。既定）のため。外に送らない画面（field-ui・SOS、caller="screen"）は
  歯止めを通さず、伏せ字（run_read の personal=True）だけを当てる。知らない呼び出し元は拒否する（2026-11-06 河原さん。台帳 G-85）
  架空の DB に印を置くのは人の手（ゲートを通さない）：CREATE (:NestLiveProbe {fictional: true})
- 差し戻しの理由（AuditLog.reason。職員が自由に書く文）を返さない（2026-12-31 河原さん。台帳 G-146・G-149・G-150）。三つで止める：
  (1) 照会の文に 変数.reason があれば、NgAction か RetentionDecision のラベルが書かれ、AuditLog が書かれていないときだけ流す
  (2) 変数.reason を、読む所で DB が種類を確かめる形（REASON_GUARD）に書き換えてから流す。禁忌・保存の判断のノードでなければ null。
      値を比べないので、禁忌の理由は、差し戻しの理由と同じ文でも読める。変数.reason と読み切れない .reason は止める
  (3) 返すノードが AuditLog なら reason を外す。同じ文字列かどうかでは伏せない
  条件に書く形（{reason: '…'}・{text: '…'}・{quote: '…'}）は、推測した文と同じかを確かめられるので止める。
  入れ物を作る形（{reason: 変数.reason}）だけを通す
- 文字の並びを見る歯止めをすり抜ける書き方を止める（2026-12-31 河原さんが Mac の試験用の DB で確かめた穴）：
  見えない文字（書式の文字・制御の文字。タブ・改行・復帰は除く。備え）、
  項目の名前を、字の番号（バックスラッシュと u）で書く形（文字列の中でも）、.* を後ろに置く形（a{x: 1, .*}）、関数の名前を ` で囲む形（`properties`(a)）
"""
import re
import unicodedata

from mcp.server.mcpserver.exceptions import ToolError
from neo4j.exceptions import ClientError

MAX_ROWS = 500
MASK = "［伏せ字］"
REFUSED_PREFIXES = ("EXPLAIN", "PROFILE")
DENIED_OPERATORS = frozenset({"LoadCSV"})
ALLOWED_PROCEDURES = frozenset({"db.labels", "db.relationshipTypes", "db.propertyKeys"})
SENSITIVE = ("familyName", "givenName", "familyNameKana", "givenNameKana", "phone", "address", "birthDate")
# 書面の提供元の線（PROVIDED_BY）の項目。原文に書かれた提供元の名前と、職員が受付の窓に打った呼び名（正典 v0.15。SEM-REC-07。
# 2026-12-31 河原さん。台帳 G-155・G-156）。照会の文に名前があれば止め、線・道筋をまるごと返したときも外す。
# 同じ値の文字列を伏せる一覧（SENSITIVE）には入れない（機関の名前まで伏せるため）
PROVIDER_NAMES = ("nameInDocument", "searchedName")
PROVIDER_NAMES_REFUSED = ("個人の側では %s を読まない（書面の提供元の、原文の名前と職員が打った呼び名は、照会口では返さない）。"
                          "端末の道具（review_proposals.py の list・show）で見る")
# 個人の側で、返さない（text）・専用の道具でだけ返す（quote）項目
RECORD_TEXT = ("text", "quote")
TEXT_ACCESS = re.compile(r"\.\s*`?(text|quote)`?(?![\w$])")
QUOTE_MAX = 200
FICTIONAL_MARK = "MATCH (m:NestLiveProbe) RETURN count(m) > 0 AS marked"
# 置く位置によらず止める（a{x: 1, .*}）。関数の名前を ` で囲んでも止める（`properties`(a)）
WHOLE_PROPERTIES = re.compile(r"\b(properties|keys)`?\s*\(|\.\s*\*", re.I)
UNICODE_ESCAPE = re.compile(r"\\u", re.I)
# 差し戻しの理由（AuditLog.reason）。読んでよいのは、禁忌と保存の判断の reason だけ
REASON_LABELS = ("NgAction", "RetentionDecision")
REASON_OWNER = "AuditLog"
REASON_REFUSED = "差し戻しの理由は照会口では読めない（職員が自由に書く文のため）。端末の道具（review_proposals.py）で見る"
REASON_HOW = REASON_REFUSED + "。禁忌・保存の判断の理由は、ラベル（NgAction・RetentionDecision）を書いた照会で、変数.reason の形で読む"
REASON_GUARD = "CASE WHEN %(v)s:NgAction OR %(v)s:RetentionDecision THEN %(v)s.reason END"
REASON_GUARDED = re.compile(r"CASE WHEN (\w+):NgAction OR \1:RetentionDecision THEN \1\.reason END")
REASON_READ = re.compile(r"\.\s*`?reason`?(?![\w$])")
REASON_LABEL = re.compile(r":\s*(?:%s)(?![\w$])" % "|".join(REASON_LABELS))
SIMPLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# 条件に書けない項目（{reason: '…'} など）。入れ物を作る形（{reason: 変数.reason}）だけ別に通す
FREE_TEXT_KEY = re.compile(r"(?<![\w$])`?(reason|text|quote)`?\s*:")
REASON_VALUE = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)\.reason\s*(?=[,}])")
# 角かっこの前がこれらの語なら、一覧の書き方（[1, 2]）であって、項目の読みではない
LIST_KEYWORDS = frozenset({"RETURN", "WITH", "IN", "WHERE", "AND", "OR", "NOT", "XOR", "UNWIND", "CASE", "WHEN", "THEN",
                           "ELSE", "YIELD", "DISTINCT", "BY", "CONTAINS", "IS", "SKIP"})
# この字の後の角かっこは一覧の書き方（[1, 2]）。区切り・演算子・開きかっこ
LIST_OPENERS = frozenset("(,[{=|:+-*<>%^")
INDEX_ONLY = re.compile(r"\s*(-?\d+\s*(\.\.\s*-?\d*\s*)?|\.\.\s*-?\d+\s*)\]")


class NotReadOnly(ToolError):
    """読み取り以外、または個人の側で返さない項目に触れる問い合わせ。"""


def _operators(plan):
    stack = [plan]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            raise NotReadOnly("計画が読めないので実行しない")
        op = str(node.get("operatorType", "")).split("@")[0]
        details = str((node.get("args") or {}).get("Details", ""))
        yield op, details
        stack.extend(node.get("children") or [])


def _procedure_name(details):
    if "(" not in details:
        return ""
    return details.split("(")[0].strip()


def check_plan(plan):
    if not isinstance(plan, dict) or not plan:
        raise NotReadOnly("計画が取れないので実行しない")
    for op, details in _operators(plan):
        if not op:
            raise NotReadOnly("計画が読めないので実行しない")
        if op in DENIED_OPERATORS:
            raise NotReadOnly("LOAD CSV は使えない（DB から外への通信・ファイル読みになるため）")
        if op == "ProcedureCall" and _procedure_name(details) not in ALLOWED_PROCEDURES:
            raise NotReadOnly("許可の一覧に無い手続きは呼ばない（使えるのは %s）" % "・".join(sorted(ALLOWED_PROCEDURES)))


def _dynamic_access(text):
    """n[k]・n['x']・(n)[…] のような、名前を文字で組み立てられる項目の読みを見つける。
    角かっこは、一覧の書き方と分かる位置（文の始め・演算子や区切りの後・LIST_KEYWORDS の語の後）だけ通し、
    ほかの位置では数の添字（xs[0]・xs[1..2]）のときだけ通す（閉じる側に倒す）。"""
    for m in re.finditer(r"\[", text):
        before = text[:m.start()].rstrip()
        if not before or before[-1] in LIST_OPENERS:
            continue
        # 語は、後ろに続く識別子の字（日本語の字・数字・$ を含む）をまるごと取り、英字だけで LIST_KEYWORDS と同じときだけ通す
        word = re.search(r"[\w$]+$", before)
        if word and re.fullmatch(r"[A-Za-z]+", word.group(0)) and word.group(0).upper() in LIST_KEYWORDS:
            continue
        if not INDEX_ONLY.match(text, m.end()):
            return True
    return False


def _without_strings(text):
    """文字列（'…'・"…"）の中身を空白に替えた文。長さと位置は変えない。` で囲んだ名前はそのまま残す。"""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "`":  # ` で囲んだ名前。中の ' や " は文字列の始まりではない
            j = text.find("`", i + 1)
            j = n - 1 if j < 0 else j
            out.append(text[i:j + 1])
            i = j + 1
        elif ch in "'\"":
            out.append(ch)
            i += 1
            while i < n and text[i] != ch:
                step = 2 if text[i] == "\\" and i + 1 < n else 1
                out.append(" " * step)
                i += step
            if i < n:
                out.append(ch)
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _reason_reads(bare):
    """bare（文字列を除いた文）の中の 変数.reason の場所 [(始め, 終わり, 変数)]。変数.reason と読み切れない .reason があれば止める。"""
    found = []
    for m in REASON_READ.finditer(bare):
        if m.group(0) != ".reason" or bare[m.end():m.end() + 1] == ".":
            raise NotReadOnly(REASON_HOW)
        name = re.search(r"[\w$]+\Z", bare[:m.start()])
        if not name or not SIMPLE_NAME.fullmatch(name.group(0)):
            raise NotReadOnly(REASON_HOW)
        before = bare[:name.start()].rstrip()
        if before and before[-1] in ".`)]}":  # a.b.reason・`b c`.reason など。変数そのものでない
            raise NotReadOnly(REASON_HOW)
        found.append((name.start(), m.end(), name.group(0)))
    return found


def _check_free_text_keys(bare):
    for m in FREE_TEXT_KEY.finditer(bare):
        if bare[:m.start()].rstrip().endswith("."):
            continue  # 項目の読み（n.reason など）。別の点検が見る
        if m.group(1) == "reason" and REASON_VALUE.match(bare, m.end()):
            continue  # 入れ物を作る形（{reason: 変数.reason}）
        if m.group(1) == "reason":
            raise NotReadOnly(REASON_REFUSED + "。reason を条件に書く形（{reason: …}）は使えない")
        raise NotReadOnly("個人の側では %s を条件に書く形（{%s: …}）は使えない（記録の文を当てて確かめる読み方になるため）"
                          % (m.group(1), m.group(1)))


def guard_reason(text):
    """個人の側の照会の文を、差し戻しの理由が読めない形にして返す。読めてしまう形・読み切れない形は止める。"""
    bare = _without_strings(text)
    _check_free_text_keys(bare)
    reads = _reason_reads(bare)
    if not reads:
        return text
    if REASON_OWNER.lower() in text.lower() or not REASON_LABEL.search(bare):
        raise NotReadOnly(REASON_HOW)
    for start, end, name in reversed(reads):
        text = text[:start] + REASON_GUARD % {"v": name} + text[end:]
    return text


def written_name(column):
    """列の名前の中の、書き換えた形を元の書き方（変数.reason）に戻す。"""
    return REASON_GUARDED.sub(r"\1.reason", column)


def _invisible(ch):
    """見えない文字か。書式の文字（Cf。幅の無い空白など）と、制御の文字（Cc。タブ・改行・復帰は除く）。
    neo4j 5.26.32 では、これらを挟んでも点検をすり抜けなかった（2026-12-31 河原さんが Mac で 166 種・11 通りを試した）。
    版が変わったときの備えとして止める。"""
    category = unicodedata.category(ch)
    return category == "Cf" or (category == "Cc" and ch not in "\t\n\r")


def check_personal_text(text):
    """個人の側の照会の文を点検し、流す文（差し戻しの理由を読めない形に書き換えたもの）を返す。"""
    for ch in text:
        if _invisible(ch):
            raise NotReadOnly("個人の側では見えない文字（U+%04X）を使わない（項目の名前の点検をすり抜ける形になりうるため）。"
                              "文字列の中でも使わない" % ord(ch))
    if UNICODE_ESCAPE.search(text):
        raise NotReadOnly("個人の側では \\u（字を番号で書く書き方）を使わない（項目の名前の点検をすり抜ける形になるため）。文字列の中でも使わない")
    if "//" in text or "/*" in text:
        raise NotReadOnly("個人の側では注釈（// と /* */）を使わない（点検をすり抜ける形になるため）")
    low = text.lower()
    for name in SENSITIVE:
        if name.lower() in low:
            raise NotReadOnly("個人の側では %s を読まない（実名・かな・電話・住所・生年月日は返さない）" % name)
    for name in PROVIDER_NAMES:  # 条件に書く形・文字列の中も含めて、名前があれば止める
        if name.lower() in low:
            raise NotReadOnly(PROVIDER_NAMES_REFUSED % name)
    if TEXT_ACCESS.search(text):
        raise NotReadOnly("個人の側では記録の原文（text）と引用（quote）を読まない。引用は read_quote で求める（台帳 G-42）")
    if WHOLE_PROPERTIES.search(text):
        raise NotReadOnly("個人の側では properties()・keys()・{.*} を使わない（返さない項目まで出るため）")
    if _dynamic_access(text):
        raise NotReadOnly("個人の側では項目を名前の文字で読まない（n[k] など）。n.項目名 で読む")
    return guard_reason(text)


def check_read_only(driver, query, params, personal=False, database="neo4j"):
    text = (query or "").strip()
    if not text:
        raise NotReadOnly("問い合わせが空")
    if text.upper().startswith(REFUSED_PREFIXES):
        raise NotReadOnly("EXPLAIN・PROFILE を付けずに渡す")
    written = text
    if personal:
        text = check_personal_text(text)
    try:
        _, summary, _ = driver.execute_query("EXPLAIN " + text, params or {}, database_=database)
    except ClientError:
        if text == written:
            raise
        # reason の読みを書き換えた文を、DB が受け付けなかった。DB の文（照会の文を含む）は出さない
        raise NotReadOnly("reason を読む照会を DB が受け付けなかった。理由は、禁忌・保存の判断のノードから 変数.reason の形で直接読む"
                          "（入れ物に入れた後で m.reason と読み直す形は使えない）") from None
    if summary.query_type != "r":
        raise NotReadOnly("読み取り以外の問い合わせ（種類 %s）は実行しない" % summary.query_type)
    check_plan(getattr(summary, "plan", None))
    return text


def to_plain(value, personal, sensitive_values=frozenset()):
    """ドライバの値を JSON にできる形にする。個人の側では SENSITIVE の項目と、その値とそっくり同じ文字列を伏せる。"""
    if hasattr(value, "labels") and hasattr(value, "items"):  # Node
        out = {"_labels": sorted(value.labels)}
        out.update(_props(value.items(), personal, sensitive_values))
        if personal and REASON_OWNER in value.labels:  # 差し戻しの記録から来た値だけを外す
            out.pop("reason", None)
        return out
    if hasattr(value, "type") and hasattr(value, "items") and hasattr(value, "start_node"):  # Relationship
        out = {"_type": value.type}
        out.update(_props(value.items(), personal, sensitive_values))
        return out
    if hasattr(value, "nodes") and hasattr(value, "relationships"):  # Path
        return {"nodes": [to_plain(n, personal, sensitive_values) for n in value.nodes],
                "relationships": [to_plain(r, personal, sensitive_values) for r in value.relationships]}
    if isinstance(value, dict):
        return _props(value.items(), personal, sensitive_values)
    if isinstance(value, (list, tuple)):
        return [to_plain(v, personal, sensitive_values) for v in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = value if isinstance(value, str) else str(value.isoformat() if hasattr(value, "isoformat") else value)
    if personal and text in sensitive_values:
        return MASK
    return text


def _props(items, personal, sensitive_values):
    return {k: to_plain(v, personal, sensitive_values) for k, v in items
            if not (personal and (k in SENSITIVE or k in RECORD_TEXT or k in PROVIDER_NAMES))}


SENSITIVE_VALUES = ("MATCH (n) UNWIND [k IN $names WHERE n[k] IS NOT NULL | n[k]] AS v "
                    "RETURN collect(DISTINCT toString(v)) AS vs")


def stream(tx, text, params, personal, sensitive_values=frozenset()):
    """結果を流しながら読み、MAX_ROWS 行で止める。上限の次の 1 行があれば truncated（その行は返さない）。"""
    rows, truncated = [], False
    for record in tx.run(text, params or {}):
        if len(rows) >= MAX_ROWS:
            truncated = True
            break
        rows.append({(written_name(k) if personal else k): to_plain(v, personal, sensitive_values) for k, v in record.items()})
    return {"rows": rows, "truncated": truncated, "maxRows": MAX_ROWS}


def stream_rows(tx, text, params, personal, sensitive_values=frozenset()):
    """行の一覧だけ（画面・スキルの試験など、切れた印を別に扱う呼び出し元のため）。"""
    return stream(tx, text, params, personal, sensitive_values)["rows"]


def run_read_meta(driver, query, params, personal, database="neo4j"):
    """読み取りを流し、{"rows", "truncated", "maxRows"} を返す（MCP の道具が使う。台帳 G-87）。"""
    text = check_read_only(driver, query, params, personal=personal, database=database)

    def work(tx):
        values = frozenset()
        if personal:
            values = frozenset(list(tx.run(SENSITIVE_VALUES, names=list(SENSITIVE)))[0]["vs"])
        return stream(tx, text, params, personal, values)

    with driver.session(database=database) as s:
        return s.execute_read(work)


def run_read(driver, query, params, personal, database="neo4j"):
    """読み取りを流し、行の一覧だけを返す。"""
    return run_read_meta(driver, query, params, personal, database)["rows"]


CALLERS = ("mcp", "screen")


def require_personal_allowed(driver, database="neo4j", caller="mcp"):
    """個人の側の包みが動いてよいかを確かめる（台帳 G-54 (3)・G-85）。

    caller="mcp"（既定）：NEXT-02 がそろうか、架空の印のある DB のときだけ。caller="screen"：外に送らない画面なので通す。
    """
    if caller not in CALLERS:
        raise NotReadOnly("知らない呼び出し元（%s）なので読まない" % caller)
    if caller == "screen":
        return
    from nest import egress
    try:
        egress.authorize("NEXT-02")
        return
    except egress.EgressDenied as e:
        reason = str(e)
    records, _, _ = driver.execute_query(FICTIONAL_MARK, {}, database_=database, routing_="r")
    if records and records[0]["marked"]:
        return
    raise NotReadOnly("NEXT-02 の歯止めがそろっていない（%s）。架空の印（NestLiveProbe）のある DB でもないので読まない" % reason)


def cap_quote(quote):
    """引用を QUOTE_MAX 字までにする（台帳 G-42 (1)）。"""
    text = quote or ""
    return {"quote": text[:QUOTE_MAX], "truncated": len(text) > QUOTE_MAX}
