"""手元での仮名化の、原文・下書き・仮名の文を消す（2026-12-23 河原さん。決まりは scripts/pseudonym_files.py の先頭）。

職員が手元のターミナルで打つ。その documentHash の記録に未確定が一件も無くなったものと、原文を置いてから 30 日を過ぎたものを消す。
DB には触れない（読むだけ）。DB を読めなくても、30 日を過ぎたものは消す。対応表（table.json）は消さない。
職員が用意した元の原文のファイル（make の --source に渡したもの）も消さない。

使い方:
  uv run python scripts/purge_pseudonym.py            # 数えるだけ（消さない）
  uv run python scripts/purge_pseudonym.py --write    # 消す
"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from scripts import pseudonym_files  # noqa: E402


def main(argv=None, driver=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--private", default=str(pseudonym_files.PRIVATE))
    ap.add_argument("--out", default=str(pseudonym_files.OUT))
    a = ap.parse_args(argv)

    def states_of(hashes):
        if driver is not None:
            return pseudonym_files.record_states(driver, hashes)
        from nest import connections
        with connections.driver("personal") as d:
            return pseudonym_files.record_states(d, hashes)

    out = pseudonym_files.purge(Path(a.private), Path(a.out), states_of, write=a.write)
    for e in out["errors"]:
        print("注意：" + e)
    verb = "消した" if a.write else "消すもの（まだ消していない。--write で消す）"
    print("%s：未確定なし %d 件・30 日過ぎ %d 件。残す %d 件" % (verb, len(out["settled"]), len(out["expired"]), len(out["kept"])))
    for name in out["settled"]:
        print("  未確定なし " + name)
    for name in out["expired"]:
        print("  30 日過ぎ  " + name)
    for place, n in out["unknown"]:
        print("知らないファイル・フォルダ・リンクが %d 個ある（消していない。自分で見て片づける）：%s" % (n, place))
    print("対応表（table.json）は残している。本人のデータの廃棄（scripts/purge_client.py）のときに消える")
    print("自分で用意した元の原文のファイル（make の --source に渡したもの）は、この道具では消さない。要らなくなったら自分で消す")
    return 1 if out["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
