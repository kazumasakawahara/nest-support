"""手元での仮名化の、原文・下書き・仮名の文を消す（2026-12-23 河原さんの決めごと。docs/PSEUDONYM_INTAKE.md「消す」）。

置き場所（作るのは scripts/pseudonymize.py）：
  ~/nest-private/pseudonym/<仮名>/table.json                       対応表
  ~/nest-private/pseudonym/<仮名>/<日時>/original.txt ほか          原文・下書き・見つけた語・指紋（一件ごとのフォルダ）
  ~/nest-intake/<仮名>-<日時>.md                                   確かめ終わった仮名の文

- 一件（原文・下書き・仮名の文）は、その documentHash の記録（Record）が DB にあり、未確定（Pending）が一件も無くなったら消す。
  未確定を見るのは、記録そのもの、記録に EVIDENCED_BY で結ばれたもの（禁忌・推奨ケア・支援記録・関わりなど）、記録の話し手（TOLD_BY）、
  その関わりの相手（CONCERNS）、記録を根拠にした続柄（RELATED_TO の evidenceRecordIds）とその人（台帳 G-121 (c)。2026-12-23 河原さん）。
  記録を先に承認し、禁忌や人の承認がこれからという間に、原文が消えないようにするため
  遅くとも 30 日で消す（原文を置いた日時＝フォルダの名前から数える）。記録が一件も DB に無いものは、30 日まで残す
- 対応表は残す。本人のデータの廃棄（scripts/purge_client.py）のときに、その本人の残りと一緒に消す（remove_client）
- 既定は数えるだけ。write のときだけ消す。DB を読めないときは 30 日過ぎだけを消す
- 消すのは決まった名前のファイルだけ、一つずつ。知らないファイル・フォルダ・リンクは残して、置き場所と個数だけを知らせる
  （名前は出さない。名前に個人の手がかりがあるかもしれない）。リンクはたどらない。フォルダは空になったときだけ外す
- 職員が用意した元の原文のファイル（make の --source）は、この道具では消さない
- 中身を読むのは record.json（指紋）だけ。DB は読むだけ
- nest/ には置かない（Claude が使う包みと同じパッケージに、原文の置き場所を知るコードを入れない。tests/test_org_link_local.py）
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nest.ids import DISPLAY_ALPHABET  # noqa: E402

PRIVATE = Path.home() / "nest-private" / "pseudonym"
OUT = Path.home() / "nest-intake"
KEEP_DAYS = 30
CODE = re.compile(r"C-[%s]{6}" % DISPLAY_ALPHABET)
JOB = re.compile(r"\d{8}-\d{6}-\d{6}")
TABLE = "table.json"
JOB_FILES = ("original.txt", "draft.md", "found.json", "record.json", ".DS_Store")  # .DS_Store は Finder が作る見た目の設定
HASH = re.compile(r"[0-9a-f]{64}")
STATES = """MATCH (r:Record) WHERE r.documentHash IN $hashes
WITH r, (r.status = 'Pending'
  OR EXISTS { MATCH (f)-[:EVIDENCED_BY]->(r) WHERE f.status = 'Pending' }
  OR EXISTS { MATCH (r)-[:TOLD_BY]->(t) WHERE t.status = 'Pending' }
  OR EXISTS { MATCH (i)-[:EVIDENCED_BY]->(r) MATCH (i)-[:CONCERNS]->(o) WHERE o.status = 'Pending' }
  OR EXISTS { MATCH (p:Person)-[rel:RELATED_TO]->(:Client)
              WHERE r.recordId IN rel.evidenceRecordIds AND (rel.status = 'Pending' OR p.status = 'Pending') }) AS open
RETURN r.documentHash AS h, count(r) AS n, sum(CASE WHEN open THEN 1 ELSE 0 END) AS pending"""


def record_states(driver, hashes, database="neo4j"):
    """documentHash → (記録の件数, そのうち、記録か、記録に結ばれたもの・人に未確定が残る件数)。DB に記録の無い documentHash は返らない。読むだけ。"""
    with driver.session(database=database) as s:
        return s.execute_read(lambda tx: {r["h"]: (r["n"], r["pending"]) for r in tx.run(STATES, hashes=sorted(hashes))})


def _placed(job):
    try:
        return datetime.strptime(job[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        return None


def _entries(folder):
    """（本物のフォルダ, 本物のファイル, そのほかの個数）。リンクはそのほかに数える。"""
    dirs, files, other = {}, {}, 0
    with os.scandir(folder) as it:
        for e in it:
            if e.is_dir(follow_symlinks=False):
                dirs[e.name] = Path(e.path)
            elif e.is_file(follow_symlinks=False):
                files[e.name] = Path(e.path)
            else:
                other += 1
    return dirs, files, other


def _is_place(path, errors):
    if path.is_symlink():
        errors.append("%s がリンクなので、開いていない（本物のフォルダにする）" % path)
        return False
    return path.is_dir()


def _hash(record):
    try:
        got = json.loads(record.read_bytes().decode("utf-8")).get("documentHash")
    except (OSError, ValueError, AttributeError):
        return None
    return got if isinstance(got, str) and HASH.fullmatch(got) else None


def _job(code, name, folder):
    dirs, files, other = _entries(folder)
    known = [files[n] for n in JOB_FILES if n in files]
    record = files.get("record.json")
    return {"id": "%s/%s" % (code, name), "code": code, "placed": _placed(name), "dir": folder, "files": known,
            "hash": _hash(record) if record else None, "unknown": other + len(dirs) + len(files) - len(known)}


def scan(private, out):
    """置き場所にあるもの。jobs：一件ごと。tables：対応表。unknown：[(置き場所, 知らないものの個数)]。"""
    private, out = Path(private), Path(out)
    found = {"jobs": [], "tables": {}, "homes": {}, "unknown": [], "errors": []}
    texts, strays = {}, 0
    if _is_place(out, found["errors"]):
        dirs, files, other = _entries(out)
        for name, path in files.items():
            m = re.fullmatch(r"(%s)-(%s)\.md" % (CODE.pattern, JOB.pattern), name)
            if m and _placed(m.group(2)):
                texts[(m.group(1), m.group(2))] = path
        strays = other + len(dirs) + len(files) - len(texts)
    if _is_place(private, found["errors"]):
        homes, files, other = _entries(private)
        unknown = other + len(files)
        for code, home in sorted(homes.items()):
            if not CODE.fullmatch(code):
                unknown += 1
                continue
            found["homes"][code] = home
            jobs, files, other = _entries(home)
            mine = other + len(files)
            if TABLE in files:
                found["tables"][code] = files[TABLE]
                mine -= 1
            for name, folder in sorted(jobs.items()):
                if not JOB.fullmatch(name) or not _placed(name):
                    mine += 1
                    continue
                job = _job(code, name, folder)
                job["text"] = texts.pop((code, name), None)
                found["jobs"].append(job)
                if job["unknown"]:
                    found["unknown"].append((str(folder), job["unknown"]))
            if mine:
                found["unknown"].append((str(home), mine))
        if unknown:
            found["unknown"].append((str(private), unknown))
    for (code, name), path in sorted(texts.items()):  # 一件のフォルダが無い仮名の文
        found["jobs"].append({"id": "%s/%s（仮名の文だけ）" % (code, name), "code": code, "placed": _placed(name), "dir": None,
                              "files": [], "hash": None, "unknown": 0, "text": path})
    if strays:
        found["unknown"].append((str(out), strays))
    return found


def _remove(job, errors):
    """仮名の文 → 一件のファイル → 空になったフォルダ、の順に一つずつ。返り値は消したファイルの数。"""
    n = 0
    for path in ([job["text"]] if job["text"] else []) + job["files"]:
        try:
            path.unlink()
            n += 1
        except OSError as e:
            errors.append("%s の %s を消せなかった（%s）" % (job["id"], path.name, type(e).__name__))
    if job["dir"] is not None and not job["unknown"]:
        _rmdir(job["dir"], errors)
    return n


def _rmdir(folder, errors):
    try:
        folder.rmdir()  # 空のときだけ外れる
    except OSError as e:
        errors.append("フォルダ %s を外せなかった（%s）" % (folder, type(e).__name__))


def purge(private, out, states_of, write=False, now=None):
    """states_of(hashes) は documentHash → (記録の件数, 未確定が残る件数) を返す。読めなければ 30 日過ぎだけを消す。
    返り値 {settled（未確定なし）, expired（30 日過ぎ）, kept, unknown, errors, write}。"""
    now = now or datetime.now()
    found = scan(private, out)
    errors = found["errors"]
    hashes = {j["hash"] for j in found["jobs"] if j["hash"]}
    try:
        states = states_of(hashes) if hashes else {}
    except Exception as e:
        states = {}
        errors.append("DB を読めないので、未確定が残っているかは確かめていない（%s）。30 日を過ぎたものだけ消す" % type(e).__name__)
    result = {"settled": [], "expired": [], "kept": [], "unknown": found["unknown"], "errors": errors, "write": write}
    for job in found["jobs"]:
        n, pending = states.get(job["hash"], (0, 0))
        if now - job["placed"] >= timedelta(days=KEEP_DAYS):
            kind = "expired"
        elif n > 0 and pending == 0:
            kind = "settled"
        else:
            kind = "kept"
        result[kind].append(job["id"])
        if write and kind != "kept":
            _remove(job, errors)
    return result


def remove_client(private, out, code, write=False):
    """本人のデータの廃棄のとき：その本人の対応表・原文・下書き・仮名の文。返り値 {files, removed, unknown, errors}。"""
    if not CODE.fullmatch(code or ""):
        raise ValueError("本人は仮名（C- と 6 字）で指す")
    found = scan(private, out)
    jobs = [j for j in found["jobs"] if j["code"] == code]
    table, home = found["tables"].get(code), found["homes"].get(code)
    result = {"files": sum(len(j["files"]) + bool(j["text"]) for j in jobs) + bool(table), "removed": 0,
              "unknown": [u for u in found["unknown"] if home is not None and Path(u[0]) in (home, *(j["dir"] for j in jobs))],
              "errors": found["errors"]}
    if not write:
        return result
    for job in jobs:
        result["removed"] += _remove(job, result["errors"])
    if table is not None:
        try:
            table.unlink()
            result["removed"] += 1
        except OSError as e:
            result["errors"].append("%s の対応表を消せなかった（%s）" % (code, type(e).__name__))
    if home is not None and not result["unknown"] and not result["errors"]:
        _rmdir(home, result["errors"])
    return result
