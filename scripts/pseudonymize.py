"""語り・記録を、Claude に渡す前に手元で仮名の文にする（試作。2026-12-23 河原さん。台帳 G-118。docs/PSEUDONYM_INTAKE.md）。

職員が手元のターミナルで打つ。**who の出力と ~/nest-private/ の中身は、Claude に見せない・貼らない。**
- 原文・対応表・下書きは ~/nest-private/pseudonym/<仮名>/（700・600、Time Machine の対象外）だけに置く
- confirm を通った文だけが ~/nest-intake/ に出る。Claude に渡すのはその文だけ
- 今は架空の事例だけ（台帳 G-80）。NEXT-01 の設定と記録がそろうまで、confirm には --fictional が要る

使い方（LM Studio を開き、モデルを読み込んでから）:
  uv run python scripts/pseudonymize.py make --code C-…… --source 原文.txt        # 下書きを作る
  uv run python scripts/pseudonymize.py who --code C-……                           # 人A がだれかを見る（自分だけが見る）
  uv run python scripts/pseudonymize.py role --code C-…… --label 人A --role 母    # 続柄・役割を当てる
  uv run python scripts/pseudonymize.py add --code C-…… --name はると --label 人A  # 取りこぼした・切れた名前を足して、下書きを作り直す
  uv run python scripts/pseudonymize.py same --code C-…… --label 人C --to 人B    # あだ名などで分かれた同じ人をまとめる
  uv run python scripts/pseudonymize.py confirm --code C-……                       # 点検の結果を見る（まだ出さない）
  uv run python scripts/pseudonymize.py confirm --code C-…… --reviewed 件数 --rare-checked --fictional   # 確かめて出す
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from nest import egress  # noqa: E402
from nest import pseudonym as ps  # noqa: E402
from nest.ids import DISPLAY_ALPHABET  # noqa: E402

PRIVATE = Path.home() / "nest-private" / "pseudonym"
OUT = Path.home() / "nest-intake"
CODE = re.compile(r"C-[%s]{6}" % DISPLAY_ALPHABET)


def exclude_from_backup(path):
    subprocess.run(["tmutil", "addexclusion", str(path)], capture_output=True)


def _folder(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _write(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.chmod(path, 0o600)


def _read(path):
    return Path(path).read_bytes().decode("utf-8")


def _dumps(data):
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def _home(code):
    if not CODE.fullmatch(code):
        raise ps.Stop("本人は仮名（C- と 6 字）で指す。名前では指さない")
    return PRIVATE / code


def _table(home):
    p = home / "table.json"
    return json.loads(_read(p)) if p.is_file() else ps.new_table()


def _job(home):
    jobs = sorted(p for p in home.iterdir() if p.is_dir()) if home.is_dir() else []
    if not jobs:
        raise ps.Stop("下書きが無い。先に make を打つ")
    return jobs[-1]


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make(a):
    home = _home(a.code)
    original = _read(a.source)
    if not original.strip():
        raise ps.Stop("原文が空")
    if ps.LABEL.search(original):
        raise ps.Stop("原文に「人A」の形の語がある。置き換えた後と区別できない")
    table = _table(home)
    found = ps.detect(original, a.model)
    ps.learn(table, found)
    draft = ps.render(original, table, found)
    again = [e for e in ps.detect(draft, a.model, allow_empty=True) if e["kind"] in ("person", "facility", "address")
             and not re.search(r"[（）]", e["text"]) and e["text"] in original]  # 置き換えた後にもう一度見つけ、取りこぼしを拾う
    if again:
        ps.learn(table, again)
        found += again
        draft = ps.render(original, table, found)
    _folder(PRIVATE.parent)
    _folder(PRIVATE)
    exclude_from_backup(PRIVATE.parent)
    _folder(home)
    job = _folder(home / dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    _write(home / "table.json", _dumps(table))
    _write(job / "original.txt", original)
    _write(job / "draft.md", draft)
    _write(job / "found.json", _dumps(found))
    _write(job / "record.json", _dumps({"originalHash": _sha(original), "model": a.model, "documentHash": None}))
    got = ps.check(draft, table)
    print("下書きを作った：%s" % (job / "draft.md"))
    print("人 %d・施設 %d。止める %d 件・要確認 %d 件" % (sum(1 for p in table["people"].values() if p["names"]), len(table["facilities"]), len(got["stop"]), len(got["review"])))
    print("次：who で人を確かめ、role で続柄・役割を当て、下書きを開いて直してから confirm")
    return 0


def who(a):
    table = _table(_home(a.code))
    print("（この出力は Claude に貼らない）")
    for label, p in table["people"].items():
        if not p["names"]:
            continue
        print("%s\t%s\t%s" % (label, p["role"] or "（まだ決めていない）", "・".join(p["names"])))
    if table["shared"]:
        print("（姓）\t（だれか決めていない）\t" + "・".join(table["shared"]))
    return 0


def role(a):
    home = _home(a.code)
    table, job = _table(home), _job(home)
    old = (table["people"].get(a.label) or {}).get("role")
    ps.set_role(table, a.label, a.role)
    _write(home / "table.json", _dumps(table))
    if old:
        print("役割を変えた。前の役割で置き換えた下書きは変わらないので、下書きを自分で直す")
        return 0
    draft = re.sub(re.escape(a.label) + r"(?![A-Za-z])", a.role, _read(job / "draft.md"))
    _write(job / "draft.md", draft)
    print("%s を「%s」にした" % (a.label, a.role))
    return 0


def add(a):
    home = _home(a.code)
    table, job = _table(home), _job(home)
    label = ps.add_name(table, a.name, a.label)
    _write(home / "table.json", _dumps(table))
    _write(job / "draft.md", ps.render(_read(job / "original.txt"), table, json.loads(_read(job / "found.json"))))
    print("%s に足し、下書きを原文から作り直した（下書きを自分で直していたら、もう一度直す）" % label)
    return 0


def same(a):
    home = _home(a.code)
    table, job = _table(home), _job(home)
    ps.same(table, a.label, a.to)
    _write(home / "table.json", _dumps(table))
    to = table["people"][a.to]["role"] or a.to
    _write(job / "draft.md", re.sub(re.escape(a.label) + r"(?![A-Za-z])", to, _read(job / "draft.md")))
    print("%s を %s と同じ人にした" % (a.label, to))
    return 0


def confirm(a):
    home = _home(a.code)
    table, job = _table(home), _job(home)
    draft = _read(job / "draft.md")
    got = ps.check(draft, table)
    for name in ps.short_kana(table):
        got["review"].append({"line": 0, "what": "短いかなの名前。後ろの字まで名前なら add で足す", "text": name})
    for e in [f["text"] for f in json.loads(_read(job / "found.json")) if f["kind"] == "event"]:
        for no, line in enumerate(draft.splitlines(), 1):
            if e in line:
                got["review"].append({"line": no, "what": "珍しい出来事・経歴（ローカル LLM の指摘）", "text": e})
    for kind, word in (("stop", "止める"), ("review", "要確認")):
        for x in got[kind]:
            print("%s：%d 行目「%s」（%s）" % (word, x["line"], x["text"], x["what"]))
    if got["stop"]:
        print("出していない。止める %d 件を、下書き（%s）で直す" % (len(got["stop"]), job / "draft.md"))
        return 1
    n = len(got["review"])
    if a.reviewed != n:
        print("出していない。要確認 %d 件を一つずつ見て、直すか、そのままでよいと決めたら --reviewed %d を付ける" % (n, n))
        return 1
    if not a.rare_checked:
        print("出していない。名前が無くても本人と分かる珍しい出来事・経歴が残っていないか、下書きを終わりまで読み、読んだら --rare-checked を付ける")
        return 1
    try:
        egress.authorize("NEXT-01")
    except egress.EgressDenied:
        if not a.fictional:
            print("出していない。契約の確認の記録がそろっていないので、今は架空の事例だけ（台帳 G-80）。架空なら --fictional を付ける")
            return 1
    _folder(OUT)
    to = OUT / ("%s-%s.md" % (a.code, job.name))
    _write(to, draft)
    record = json.loads(_read(job / "record.json"))
    record.update(documentHash=_sha(draft), reviewed=n, confirmedAt=dt.datetime.now().isoformat(timespec="seconds"), fictional=bool(a.fictional))
    _write(job / "record.json", _dumps(record))
    print("出した：%s（Claude に渡すのはこのファイルだけ）" % to)
    return 0


def parse(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("make", "who", "role", "add", "same", "confirm"):
        sub.add_parser(name).add_argument("--code", required=True, help="本人の仮名（C-……）")
    c = sub.choices
    c["make"].add_argument("--source", required=True, help="原文のファイル（文字だけのファイル）")
    c["make"].add_argument("--model", default=ps.MODEL, help="LM Studio のモデルの名")
    c["role"].add_argument("--label", required=True, help="who に出た呼び名（人A など）")
    c["role"].add_argument("--role", required=True, help="続柄・役割（本人・母・上の姉・主治医 など）")
    c["add"].add_argument("--name", required=True, help="原文にある書き方のままの名前")
    c["add"].add_argument("--label", help="その人の呼び名（人A など）。書かなければ新しい人")
    c["same"].add_argument("--label", required=True, help="まとめられる側（人C など）")
    c["same"].add_argument("--to", required=True, help="まとめる先（人B など）")
    c["confirm"].add_argument("--reviewed", type=int, default=-1, help="見た要確認の件数")
    c["confirm"].add_argument("--rare-checked", action="store_true", help="珍しい出来事・経歴が残っていないかを読んで確かめた")
    c["confirm"].add_argument("--fictional", action="store_true", help="架空の事例")
    return ap.parse_args(argv)


def main(argv=None):
    a = parse(argv)
    try:
        return {"make": make, "who": who, "role": role, "add": add, "same": same, "confirm": confirm}[a.cmd](a)
    except (ps.Stop, OSError, UnicodeDecodeError) as e:
        print("止めた：%s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
