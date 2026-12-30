"""語り・記録を、Claude に渡す前に手元で仮名の文にする（試作。2026-12-23 河原さん。台帳 G-118。docs/PSEUDONYM_INTAKE.md）。

職員が手元のターミナルで打つ。**who の出力と ~/nest-private/ の中身は、Claude に見せない・貼らない。**
- 原文・対応表・下書きは ~/nest-private/pseudonym/<仮名>/（700・600、Time Machine の対象外）だけに置く
- confirm を通った文だけが ~/nest-intake/ に出る。Claude に渡すのはその文だけ
- 原文・下書き・仮名の文は scripts/purge_pseudonym.py で消す（記録に未確定が無くなったら・遅くとも 30 日）。対応表は本人のデータの廃棄のときに消える
- make に渡した元の原文のファイルは、この道具では消さない（自分で消す）
- 今は架空の事例だけ（台帳 G-80）。NEXT-01 の設定と記録がそろうまで、confirm には --fictional が要る

使い方（LM Studio を開き、モデルを読み込んでから）:
  uv run python scripts/pseudonymize.py make --code C-…… --source 原文.txt        # 下書きを作る
  uv run python scripts/pseudonymize.py who --code C-……                           # 人A がだれかを見る（自分だけが見る）
  uv run python scripts/pseudonymize.py role --code C-…… --label 人A --role 母    # 続柄・役割を当てる
  uv run python scripts/pseudonymize.py add --code C-…… --name はると --label 人A  # 取りこぼした・切れた名前を足して、下書きを作り直す
  uv run python scripts/pseudonymize.py same --code C-…… --label 人C --to 人B    # あだ名などで分かれた同じ人をまとめる
  uv run python scripts/pseudonymize.py confirm --code C-……                       # 点検の結果を見る（まだ出さない）
  uv run python scripts/pseudonymize.py confirm --code C-…… --reviewed 件数 --rare-checked --fictional   # 確かめて出す

機関を結ぶ（台帳 G-119。仮名の文では事業所の名が「施設A」になり、書き込み受付が候補を出せないので、手元で結ぶ）。
元の名前は対応表から引く（引数で打たない）。**候補の出力も Claude に貼らない。** DB に書くのはゲートだけで、元の名前は書かない:
  uv run python scripts/pseudonymize.py org --code C-……                                       # 置き換えた名前のある、機関未確定の関わり
  uv run python scripts/pseudonymize.py org --code C-…… --id INV-…                            # 元の名前で引いた候補（番号つき）
  uv run python scripts/pseudonymize.py org --code C-…… --id INV-… --staff STF-… --org ORG-…  # 選んだ機関を結ぶ
  （引用に置き換えた名前が二つ以上あるときは、--label 施設A を足して、この関わりがどれのものかを指す）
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
from nest import ids, org_candidates  # noqa: E402
from nest.gate import org_link  # noqa: E402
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
    print("自分で用意した元の原文のファイル（--source に渡したもの）は、この道具では消さない。写しを取り終えたので、要らなければ自分で消す")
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
    exclude_from_backup(OUT)
    to = OUT / ("%s-%s.md" % (a.code, job.name))
    _write(to, draft)
    record = json.loads(_read(job / "record.json"))
    record.update(documentHash=_sha(draft), reviewed=n, confirmedAt=dt.datetime.now().isoformat(timespec="seconds"), fictional=bool(a.fictional))
    _write(job / "record.json", _dumps(record))
    print("出した：%s（Claude に渡すのはこのファイルだけ）" % to)
    return 0


def _replaced(table, quotes):
    """引用にある置き換えた名前 → 対応表の元の名前（一つとは限らない）。「相談支援事業所A」を「事業所A」と読まない。
    英字の無い置き換え（27 か所目から）は、普通の語（入所施設）と区別できないので拾わない。"""
    by = {}
    for name, label in table["facilities"].items():
        by.setdefault(label, []).append(name)
    kinds = ("施設",) + ps.FACILITY_TYPES
    found = {}
    for q in quotes:
        for m in re.finditer(r"(%s)([A-Z])(?![A-Za-z])" % "|".join(map(re.escape, kinds)), q):
            kind = max((k for k in kinds if q[:m.end(1)].endswith(k)), key=len)
            if kind + m.group(2) in by:
                found[kind + m.group(2)] = by[kind + m.group(2)]
    return found


def org(a, driver, resource_driver):
    home = _home(a.code)
    errors = []
    if a.id is not None and not ids.is_valid_id(a.id, "INV"):
        errors.append("関わりの ID %r は INV-… の形でない" % (a.id,))
    if (a.staff is None) != (a.org is None) or (a.org is not None and a.id is None):
        errors.append("結ぶときは --id・--staff・--org の三つを書く")
    if a.staff is not None and not ids.is_valid_id(a.staff, "STF"):
        errors.append("職員の ID %r は STF-… の形でない" % (a.staff,))
    if a.org is not None and not ids.is_valid_org_id(a.org):
        errors.append("機関 ID %r は資源の側の機関 ID（ORG-…）の形でない" % (a.org,))
    if errors:
        raise ps.Stop("／".join(errors))
    if not (home / "table.json").is_file():
        raise ps.Stop("%s の対応表が無い。仮名の文を作った Mac で打つ（対応表が無いと、置き換えた名前を元に戻せない）" % a.code)
    table = _table(home)
    if a.id is None:
        rows = [(r, _replaced(table, r["quotes"])) for r in org_link.unlinked(driver, a.code)]
        for r, labels in rows:
            if labels:
                print("%s\t%s\t%s\t%s" % (r["id"], r["kind"], r["service"] or "（サービス名なし）", "・".join(sorted(labels))))
        print("%s：置き換えた名前のある、機関未確定の関わり %d 件。置き換えた名前の無い、機関未確定の関わり %d 件（病院・役所などは今までの手順で結ぶ）"
              % (a.code, sum(1 for _, x in rows if x), sum(1 for _, x in rows if not x)))
        return 0
    facts = org_link._facts(driver, a.code, a.id)
    errors = org_link.involvement_errors(facts, a.code, a.id)
    if errors:
        raise ps.Stop("／".join(errors))
    labels = _replaced(table, facts["quotes"])
    if not labels:
        raise ps.Stop("関わり %s の根拠の記録の引用に、対応表にある置き換えた名前が無い" % a.id)
    if a.label is not None and a.label not in labels:
        raise ps.Stop("%s は、関わり %s の引用にある置き換えた名前（%s）でない" % (a.label, a.id, "・".join(sorted(labels))))
    if a.org is not None and a.label is None and len(labels) > 1:
        raise ps.Stop("関わり %s の引用に置き換えた名前が二つ以上ある（%s）。この関わりがどれのものかを確かめ、--label で指す" % (a.id, "・".join(sorted(labels))))
    groups = []
    for label in sorted(labels) if a.label is None else [a.label]:
        for name in labels[label]:
            try:
                groups.append((label, name, org_candidates.for_involvement(resource_driver, name)))
            except ValueError:
                groups.append((label, name, None))  # 元の名前が短すぎて引けない
    if a.org is None:
        print("（この出力は Claude に貼らない）")
        print("関わり %s\t%s\t%s" % (a.id, facts.get("kind"), facts.get("service") or "（サービス名なし）"))
        for q in facts["quotes"]:
            print("引用：%s" % q)
        n = 0
        for label, name, got in groups:
            if got is None:
                print("%s（元の名前：%s）は、元の名前が短すぎて候補を引けない" % (label, name))
                continue
            print("%s（元の名前：%s）の候補 %d 件%s" % (label, name, len(got["candidates"]),
                                              "（多いので途中まで。この一覧に無いものは、この道具では結べない）" if got["truncated"] else ""))
            for c in got["candidates"]:
                n += 1
                print("%d. %s\t%s\t%s\t%s\t%s" % (n, c["orgId"], c["name"], c["kind"],
                                                  "%s／%s" % (org_candidates.place(c), org_candidates.detail(c)),
                                                    "・".join(c["serviceTypes"]) or "サービス無し"))
        if len(labels) > 1 and a.label is None:
            print("引用に置き換えた名前が二つ以上ある。この関わりがどれのものかを引用で確かめ、結ぶときに --label %s のように指す" % sorted(labels)[0])
        print("選んだら --staff STF-… --org ORG-… を足して打つ。候補に無ければ結ばない（機関未確定のまま）")
        return 0
    pick = next(((label, name) for label, name, got in groups if got and a.org in {c["orgId"] for c in got["candidates"]}), None)
    if pick is None:
        raise ps.Stop("機関 ID %s は %s の候補に無い（候補の中から選んだ ID だけを結ぶ）" % (a.org, "・".join(sorted({g[0] for g in groups}))))
    out = org_link.link(driver, resource_driver, a.staff, a.code, a.id, pick[0], a.org, lookup_name=pick[1])
    if not out["ok"]:
        raise ps.Stop("／".join(out["errors"]))
    print("（この出力は Claude に貼らない）")
    print("%s の関わり %s を機関「%s」（%s）に結んだ。関わりは未確定のまま。確定は職員の承認"
          % (a.code, a.id, out["name"], org_candidates.place(out)))
    return 0


def parse(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("make", "who", "role", "add", "same", "confirm", "org"):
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
    c["org"].add_argument("--id", help="関わりの ID（INV-…）。書かなければ一覧")
    c["org"].add_argument("--staff", help="結ぶ職員の ID（STF-…）")
    c["org"].add_argument("--org", help="候補から選んだ機関 ID（ORG-…）")
    c["org"].add_argument("--label", help="引用に置き換えた名前が二つ以上あるとき、この関わりのもの（施設A など。元の名前は書かない）")
    return ap.parse_args(argv)


def _org(a, driver, resource_driver):
    if driver is not None:
        return org(a, driver, resource_driver)
    from nest import connections, resource_target
    try:  # 資源の側は、二つの DB の架空の印を確かめてから開く（D-1。台帳 G-137）
        with connections.driver("personal") as d, resource_target.driver(d) as r:
            return org(a, d, r)
    except resource_target.Stop as e:
        raise ps.Stop(str(e)) from None


def main(argv=None, driver=None, resource_driver=None):
    a = parse(argv)
    try:
        if a.cmd == "org":
            return _org(a, driver, resource_driver)
        return {"make": make, "who": who, "role": role, "add": add, "same": same, "confirm": confirm}[a.cmd](a)
    except (ps.Stop, OSError, UnicodeDecodeError) as e:
        print("止めた：%s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
