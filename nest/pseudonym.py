"""手元での仮名化（試作。2026-12-23 河原さん。台帳 G-118。docs/PSEUDONYM_INTAKE.md）。

語り・記録を Claude に渡す前に、この Mac の中だけで、個人の手がかりになる語を置き換える。
- 見つける（detect）：ローカル LLM（LM Studio。127.0.0.1 だけ）。原文に無い語は捨てる。答えが空・壊れている・途中で切れたら止める
- 覚える（learn）：本人ごとの対応表。同じ人は、次の記録でも同じ呼び名（人A…）になる。職員が続柄・役割（母・主治医）を当てる（台帳 G-42）
  **同じ人かどうかをモデルに決めさせない**（架空の文で、モデルが全員を同じ人と答え、母と本人が混ざった）。氏名とその名だけの形のときだけまとめ、
  姓だけの書き方は「（姓）」にし、あだ名・イニシャルは別の人のままにして、職員が same でまとめる。分け過ぎは見えるが、混ぜ過ぎは見えないため
- 置き換える（render）：規則だけ。番号・電話・メール・SNS・日まである生年月日はモデルを頼らずに置き換える
- 点検（check）：規則だけ。stop が残れば外に出さない。review は人が見る（珍しい出来事・地名など。規則で決められないもの）
仮名にしても、対応表を持つ事業所にとっては個人情報のまま（docs/external-api.md 注 1）。契約の確認の記録に代わるものではない。
もとの道具：河原さんの別の案件で作った仮名化の試作（見つけ方の指示文・敬称の外し方・かたまりに分ける作り）。
"""
import json
import re
import urllib.error
import urllib.request

LOCAL = re.compile(r"http://(?:localhost|127\.0\.0\.1)(?::\d+)?/?")
URL = "http://127.0.0.1:1234"
MODEL = "qwen/qwen4-35b-a3b"
KINDS = ("person", "address", "facility", "organization", "event")
HONORIFICS = ("さん", "くん", "ちゃん", "さま", "先生", "君", "氏", "様")
FACILITY_TYPES = ("放課後等デイサービス", "相談支援事業所", "訪問看護ステーション", "グループホーム", "デイサービス", "ショートステイ", "特別支援学校",
                  "こども園", "保育園", "幼稚園", "小学校", "中学校", "高等学校", "高校", "大学", "作業所", "事業所", "学童")
PROMPT = (
    "次の文書から、個人を特定できる語を、文書に書かれている文字のまま、もれなく抜き出してください。\n"
    "種類は 5 つです。\n"
    "person＝人の氏名・姓・名・あだ名・イニシャル。\n"
    "address＝住所、地名（市・区・町・地区）、駅の名前、部屋の番号。\n"
    "facility＝学校・保育所・学童、障害・高齢・児童の施設や事業所と営業所、人の勤め先の店や会社、町内会などの団体の、固有の名前。\n"
    "organization＝役所とその部署、公社、電気・ガス・水道の会社、病院・診療所・薬局の名前。\n"
    "event＝その人だと分かってしまう珍しい出来事や経歴（報道された事故、議員だったことなど）。\n"
    "続柄（母・長男）、役割（主治医・支援員）、年齢、病名、手帳の等級、制度の名前、好みや禁忌は抜き出しません。\n"
    "文書に無い語を作らないでください。一字も変えないでください。"
)
SCHEMA = {"type": "object", "required": ["entities"], "properties": {"entities": {"type": "array", "items": {
    "type": "object", "required": ["text", "kind"],
    "properties": {"text": {"type": "string"}, "kind": {"type": "string", "enum": list(KINDS)}}}}}}

D = "[0-9０-９]"
K = "[〇零一二三四五六七八九]"
H = r"[-－‐―−ー()（） 　]?"
DAY = r"(?:明治|大正|昭和|平成|令和|[MTSHR]|西暦)?\s*(?:元|%s{1,4})\s*[年./-]\s*%s{1,2}\s*[月./-]\s*%s{1,2}\s*日?" % (D, D, D)
# (何か, 形, 置き換え)。順に当てる。モデルを頼らない
RULES = [
    ("URL", re.compile(r"https?://[^\s、。）)]+"), "（URL）"),
    ("メール", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "（メール）"),
    ("SNS の名", re.compile(r"[@＠][A-Za-z0-9_.]{3,}"), "（SNS の名）"),
    ("電話番号", re.compile(r"(?<!%s)[0０]%s{1,4}%s%s{1,4}%s%s{3,4}(?!%s)" % (D, D, H, D, H, D, D)), "（電話番号）"),
    ("電話番号", re.compile(r"%s{2,5}の?%s{2,4}の%s{3,4}" % (K, K, K)), "（電話番号）"),
    ("生年月日", re.compile(DAY + r"(?=\s*(?:生|うまれ))"), "（生年月日）"),
    ("生年月日", re.compile(r"(?<=生年月日)([：:はが \t　]{0,3})" + DAY), r"\1（日付）"),
    ("車両の番号", re.compile(r"[一-龥]{2,4}\s?%s{3}\s?[ぁ-ん]\s?%s{1,4}" % (D, D)), "（車両の番号）"),
    ("暗証番号", re.compile(r"(暗証番号[^\n0-9０-９]{0,24})%s{4}(?!%s)" % (D, D)), r"\1（番号）"),
    ("番号", re.compile(r"(?<!%s)%s{5,}(?!%s)" % (D, D, D)), "（番号）"),
]
LABEL = re.compile(r"人[A-Z]{1,2}(?![A-Za-z])")
ROLE_WORDS = ("お母", "母", "お父", "父", "お姉", "姉", "お兄", "兄", "妹", "弟", "祖母", "祖父", "おば", "おじ", "叔母", "叔父", "伯母", "伯父", "皆", "みな",
              "本人", "長男", "次男", "三男", "長女", "次女", "三女", "妻", "夫", "奥", "旦那", "子ども", "子供", "お子", "お孫", "孫", "利用者", "相談者",
              "支援員", "相談員", "世話人", "看護師", "医師", "ヘルパー", "職員", "担当", "主治医", "民生委員", "運転手", "担任の", "担任", "あの", "その", "この", "後見人", "保佐人", "補助人", "同じ班の人")
REVIEWS = [
    ("呼び名の扱い（置き換えで意味が変わっていないか）", re.compile(r"(?:本人|母|父|人[A-Z]{1,2}|（姓）)[」』]?と(?:呼|書)")),
    ("続柄・役割が決まっていない人", LABEL),
    ("だれの姓か", re.compile(r"（姓）")),
    ("地名・駅", re.compile(r"[一-龥々ヶァ-ヴー]{1,8}(?:市|区|町|村|駅|団地|丁目)(?![一-龥])")),
    ("病院・学校の名", re.compile(r"[一-龥々ァ-ヴー]{2,12}(?:病院|医院|クリニック|学校|保育園|幼稚園|大学)")),
    ("珍しい出来事・経歴", re.compile(r"新聞|ニュース|報道|テレビに|事故|事件|裁判|逮捕|表彰|受賞|元(?:市|県|区|町|国会)?議|元(?:市長|町長|校長|選手|社長)")),
]
NAMED = re.compile(r"([一-龥々ァ-ヴーぁ-ん]{1,8}?)(さん|くん|君|ちゃん|氏|さま|様|先生)")


class Stop(Exception):
    """止める。何も渡さない。"""


# --- 見つける ---

def _post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


def _chunks(text, size):
    out, cur = [], ""
    for line in text.splitlines(True):
        if cur and len(cur) + len(line) > size:
            out.append(cur)
            cur = ""
        cur += line
    return out + [cur] if cur else out


def _ask(chunk, model, url, post):
    body = {"model": model, "temperature": 0, "stream": False, "max_tokens": 6000,
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": chunk}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "entities", "strict": "true", "schema": SCHEMA}}}
    try:
        reply = (post or _post)(url.rstrip("/") + "/v1/chat/completions", body)
    except (urllib.error.URLError, OSError) as e:
        raise Stop("ローカル LLM に届かない（%s）。LM Studio を開き、モデル %s を読み込む" % (type(e).__name__, model))
    try:
        choice = reply["choices"][0]
        if choice.get("finish_reason") == "length":
            raise Stop("ローカル LLM の答えが途中で切れた")
        found = json.loads(choice["message"]["content"])["entities"]
        assert isinstance(found, list)
    except (KeyError, IndexError, TypeError, ValueError, AssertionError):
        raise Stop("ローカル LLM の答えが決まりの形でない")
    return found


def detect(text, model=MODEL, url=URL, post=None, chunk=3000, allow_empty=False):
    """個人の手がかりになる語（原文に在るものだけ）。1 件も無ければ止める（モデルが答えていないことがある）。"""
    if not LOCAL.fullmatch(url):
        raise Stop("送り先がこの Mac の中（127.0.0.1）でない")
    out, seen = [], set()
    for part in _chunks(text, chunk):
        for e in _ask(part, model, url, post):
            word = e.get("text") if isinstance(e, dict) else None
            if not isinstance(word, str) or not word.strip() or e.get("kind") not in KINDS or word not in text or (word, e["kind"]) in seen:
                continue
            seen.add((word, e["kind"]))
            out.append({"text": word, "kind": e["kind"]})
    if not out and not allow_empty:
        raise Stop("ローカル LLM が 1 語も見つけなかった。名前の無い記録か、モデルが答えていない")
    return out


# --- 対応表（本人ごと） ---

def new_table():
    """people：呼び名 → {"role", "names"}。shared：二人以上が持つ姓。facilities：施設の名前 → 置き換え。"""
    return {"version": 1, "people": {}, "shared": [], "facilities": {}}


def _bare(name):
    name = name.strip()
    for h in HONORIFICS:
        if name.endswith(h) and len(name) > len(h) and not (h == "ちゃん" and re.fullmatch(r"[ぁ-んァ-ヴー]+", name)):
            return name[: -len(h)].strip()
    return name


def _label(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return "人" + s


def _owner(table, name):
    return next((k for k, p in table["people"].items() if name in p["names"]), None)


def _squash(name):
    return re.sub(r"[ 　]", "", name)


def learn(table, found):
    """見つけた語を対応表に足す。まとめるのは、氏名と、その名だけの形だけ。姓だけの形は、だれか決めずに shared に置く。"""
    names = []
    for e in found:
        if e["kind"] == "person":
            name = _bare(e["text"])
            if name and not LABEL.fullmatch(name) and not re.fullmatch(r"[A-Za-zＡ-Ｚａ-ｚ]", name) and not name.startswith(("@", "＠")) and name not in ROLE_WORDS and name not in names:
                names.append(name)
        elif e["kind"] == "facility" and e["text"] not in table["facilities"]:
            kind = next((k for k in FACILITY_TYPES if k in e["text"]), "施設")
            n = sum(1 for v in table["facilities"].values() if re.fullmatch(re.escape(kind) + "[A-Z]", v))
            table["facilities"][e["text"]] = kind + (chr(65 + n) if n < 26 else "")
    before = len(table["people"])
    for name in sorted(names, key=lambda n: -len(_squash(n))):  # 氏名を先に、名だけを後に
        if _owner(table, name) or name in table["shared"]:
            continue
        parts = [x for x in re.split(r"[ 　]+", name) if x]
        known = {k for k, p in table["people"].items() for n in p["names"]
                 if len(_squash(n)) > len(_squash(name)) and _squash(n).endswith(_squash(name))}
        if len(known) == 1:
            table["people"][known.pop()]["names"].append(name)
            continue
        given = _owner(table, parts[-1]) if len(parts) == 2 else None
        if not given and len(parts) == 1:
            tails = {k for k, p in table["people"].items() for n in p["names"] if len(n) > 1 and len(n) < len(name) and name.endswith(n)}
            given = tails.pop() if len(tails) == 1 else None
        if not given:
            given = _label(len(table["people"]))
            table["people"][given] = {"role": None, "names": []}
        mine = table["people"][given]["names"]
        mine.append(name)
        if len(parts) == 2:
            if parts[1] not in mine:
                mine.append(parts[1])
            _to_shared(table, parts[0])
        else:
            for n in list(mine):
                if n != name and len(n) > 1 and name.endswith(n):
                    _to_shared(table, name[: -len(n)])
    everyone = [_squash(n) for p in table["people"].values() for n in p["names"]]
    for p in table["people"].values():
        for n in list(p["names"]):
            if any(x != _squash(n) and x.startswith(_squash(n)) for x in everyone):
                _to_shared(table, n)
    people = list(table["people"].items())  # 新しい人の呼び名は、原文に出た順に付け直す
    fresh = sorted(people[before:], key=lambda kp: min([names.index(n) for n in kp[1]["names"] if n in names] or [len(names)]))
    table["people"] = dict(people[:before] + [(_label(before + i), p) for i, (_, p) in enumerate(fresh)])
    return table


def _to_shared(table, surname):
    """姓だけの書き方。家族は姓が同じなので、だれのことかを決めない（「（姓）」にして、人が見る）。"""
    if surname and surname not in table["shared"]:
        table["shared"].append(surname)
    for p in table["people"].values():
        p["names"] = [n for n in p["names"] if n != surname]


def add_name(table, name, label=None):
    """モデルが取りこぼした・途中で切った名前を、職員が足す。label が無ければ新しい人。返り値はその人の呼び名。"""
    name = _bare(name or "")
    if not name or re.search(r"[\n（）]", name) or LABEL.search(name) or name in ROLE_WORDS:
        raise Stop("名前を、原文にある書き方のまま書く")
    if label is not None and label not in table["people"]:
        raise Stop("%s という呼び名は表に無い" % label)
    if _owner(table, name):
        raise Stop("その名前は %s に入っている" % _owner(table, name))
    table["shared"] = [n for n in table["shared"] if n != name]
    if label is None:
        label = _label(len(table["people"]))
        table["people"][label] = {"role": None, "names": []}
    table["people"][label]["names"].append(name)
    return label


def short_kana(table):
    """二字までのかなの名前。後ろの字まで名前かもしれない（「はると」を「はる」と取った。2026-12-23）。長い形が表にあれば出さない。"""
    names = [n for p in table["people"].values() for n in p["names"]]
    return [n for n in names if re.fullmatch(r"[ぁ-んァ-ヴー]{1,2}", n) and not any(x != n and x.startswith(n) for x in names)]


def same(table, label, target):
    """label の人は target と同じ人だった（あだ名・イニシャルなど）。職員が決める。"""
    if label == target or label not in table["people"] or target not in table["people"]:
        raise Stop("who に出た呼び名を二つ指す")
    a, b = table["people"][label], table["people"][target]
    if a["role"]:
        raise Stop("%s には役割が当ててある。役割の無いほうを --label に書く" % label)
    b["names"] += [n for n in a["names"] if n not in b["names"]]
    a["names"] = []
    a["sameAs"] = target


def set_role(table, label, role):
    if label not in table["people"]:
        raise Stop("%s という呼び名は表に無い" % label)
    names = [n for p in table["people"].values() for n in p["names"]] + table["shared"]
    if not re.fullmatch(r"[一-龥々ぁ-んァ-ヴー]{1,12}", role or "") or LABEL.search(role):
        raise Stop("役割は、母・上の姉・主治医 のように 12 字までの言葉で書く（数字・記号・空白は使わない）")
    if any(n in role for n in names):
        raise Stop("役割に名前が入っている")
    if any(p["role"] == role for k, p in table["people"].items() if k != label):
        raise Stop("「%s」は別の人に当ててある。同じ人なら same でまとめ、別の人なら 上の姉・下の姉 のように分ける" % role)
    table["people"][label]["role"] = role


# --- 置き換える ---

def _name_pattern(name):
    body = r"[ 　]?".join(re.escape(p) for p in re.split(r"[ 　]+", name))
    if len(name) == 1:  # 一字の名前は、ほかの漢字とつながった語（日光の光）の中では置き換えない
        body = r"(?<![一-龥々])" + body + r"(?![一-龥々])"
    if re.fullmatch(r"[A-Za-z.．・]+", name):
        body = r"(?<![A-Za-z])" + body + r"(?![A-Za-z])"
    return body


def _pairs(table):
    pairs = [(n, p["role"] or k) for k, p in table["people"].items() for n in p["names"]]
    return pairs + [(n, "（姓）") for n in table["shared"]]


def render(text, table, found=()):
    """置き換えた文。役所・病院の名前（organization）は残す。event は置き換えない（人が言い換える）。"""
    for _, pattern, to in RULES:
        text = pattern.sub(to, text)
    swaps = [(n, _name_pattern(n) + "(?:%s)?" % "|".join(HONORIFICS), to) for n, to in _pairs(table)]
    swaps += [(n, re.escape(n), to) for n, to in table["facilities"].items()]
    swaps += [(e["text"], re.escape(e["text"]), "（住所）") for e in found if e["kind"] == "address"]
    swaps += [(e["text"], re.escape(e["text"]), None) for e in found if e["kind"] == "organization"]
    if not swaps:
        return text
    swaps.sort(key=lambda s: -len(s[0]))
    pattern = re.compile("|".join("(%s)" % s[1] for s in swaps))
    text = pattern.sub(lambda m: m.group(0) if swaps[m.lastindex - 1][2] is None else swaps[m.lastindex - 1][2], text)
    return re.sub(r"(?:（住所）){2,}", "（住所）", text)


# --- 点検（規則だけ） ---

def check(text, table):
    """{"stop": [...], "review": [...]}。どちらも {"line", "what", "text"}。"""
    out = {"stop": [], "review": []}
    known = [(n, re.compile(_name_pattern(n))) for n, _ in _pairs(table)] + [(n, re.compile(re.escape(n))) for n in table["facilities"]]
    roles = {p["role"] for p in table["people"].values() if p["role"]}
    for no, line in enumerate(text.splitlines(), 1):
        def put(where, what, m):
            out[where].append({"line": no, "what": what, "text": m.group(0)})
        for what, pattern, _ in RULES:
            for m in pattern.finditer(line):
                put("stop", what, m)
        for _, pattern in known:
            for m in pattern.finditer(line):
                put("stop", "名前・施設の名", m)
        for what, pattern in REVIEWS:
            for m in pattern.finditer(line):
                put("review", what, m)
        for m in NAMED.finditer(line):
            who = m.group(1)
            if not any(who.endswith(r) for r in (*ROLE_WORDS, *roles)) and not re.search(r"[A-Z]$|たく$", who):
                put("review", "敬称の付いた語（名前ではないか）", m)
    return out
