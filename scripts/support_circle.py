"""「支援の輪の確認事項」の HTML を、材料のファイル（JSON）から作る端末の道具（L-3。2027-01-02 河原さん）。

  uv run python scripts/support_circle.py --input 材料.json --out 出力.html

- 読むだけ。DB につながない。材料のファイルは、Claude が照会口で読んで作る（スキル support-circle-check）
- 端末に出すのは、件数と出力の所在だけ（中身は出さない）。点検で止まったときは、理由だけを出し、ファイルを作らない
- PDF にするのは html-to-pdf（ヘッドレスの Chrome）
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nest import support_circle as sc  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="支援の輪の確認事項の HTML を作る（読むだけ）")
    parser.add_argument("--input", required=True, help="材料のファイル（JSON）")
    parser.add_argument("--out", required=True, help="出力の HTML")
    a = parser.parse_args(argv)
    source, out = Path(a.input), Path(a.out)
    if source.resolve() == out.resolve():
        print("止めた：出力の所在が、材料のファイルと同じ。何も作っていない")
        return 1
    try:
        material = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("止めた：材料のファイルを読めない（無いか、JSON の形でない）。何も作っていない")
        return 1
    try:
        page = sc.render(material)
    except sc.Stop as stop:
        print("止めた：何も作っていない")
        for error in stop.errors:
            print("- " + error)
        return 1
    out.write_text(page, encoding="utf-8")
    n = sc.counts(material)
    print("作った：%s（%d 項目。材料のある項目 %d 件、見立ての案のある項目 %d 件）" % (out, n["items"], n["withKnown"], n["withView"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
