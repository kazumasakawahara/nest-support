"""Claude Desktop の設定に nest-personal・nest-resource・nest-gate を足す・足したか確かめる（N-46 詰まり #8。2026-11-09 河原さん。
書き込み受付の nest-gate は台帳 G-96 (f)。2026-11-10 河原さん）。

- add：設定（~/Library/Application Support/Claude/claude_desktop_config.json）に 3 つを足す。ほかの道具の設定は消さない。
  このフォルダの完全なパスと、uv の完全なパスを自動で埋める。前の設定は同じ場所に .bak として残す。
  設定が JSON として読めなければ、何も書かずに止める
- check：3 つがあり、このフォルダと、在る uv を指しているかを確かめる。nest-gate の職員の ID は scripts/gate_staff.py で設定する

- fictional・public：資源の側の向き先を、架空の機関だけの資源の DB にする・公開情報の資源の DB に戻す（D-1。2026-12-31 河原さん。
  台帳 G-137）。nest-gate と nest-resource の env に NEST_RESOURCE_TARGET=fictional を足す・外す。ほかの設定は変えない。
  架空の 3 事例の通しのときだけ使い、終わったら public で戻す。check は今の向き先も出す

使い方:
  uv run python scripts/desktop_config.py add
  uv run python scripts/desktop_config.py check
  uv run python scripts/desktop_config.py fictional
  uv run python scripts/desktop_config.py public
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT = Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
MODULES = {"nest-personal": "nest.mcp_personal", "nest-resource": "nest.mcp_resource", "nest-gate": "nest.mcp_gate"}
NAMES = "・".join(MODULES)
TARGET_KEY = "NEST_RESOURCE_TARGET"
TARGET_SERVERS = ("nest-gate", "nest-resource")  # 資源の側を読む二つ
which = shutil.which


def _entry(uv, module):
    return {"command": uv, "args": ["run", "--quiet", "--directory", str(REPO), "python", "-m", module]}


def _read(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("中身が JSON のオブジェクトでない")
    return data


OWNER_ONLY = 0o600  # 持ち主だけが読み書きできる。Claude Desktop が作る設定と同じ（2026-12-31 河原さん。台帳 G-146）


def _write(path, text):
    """設定を書く。新しく作るときも、前からあるときも、持ち主だけが読める権限にする。"""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, OWNER_ONLY)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, OWNER_ONLY)


def _keep(path):
    """前の設定の控え（.bak）を、持ち主だけが読める権限で残す。前からある控えを上書きするときも同じ。"""
    _write(path.with_name(path.name + ".bak"), path.read_text(encoding="utf-8"))


def add(path):
    uv = which("uv")
    if not uv:
        print("止めた：uv が見つからない（docs/SETUP_GUIDE.md の 0 で uv を入れる）。何も書いていない")
        return 1
    try:
        data = _read(path)
    except ValueError as e:  # json.JSONDecodeError を含む
        print("止めた：Desktop の設定が読めない（%s）。何も書いていない。%s" % (e, path))
        return 1
    servers = data.setdefault("mcpServers", {})
    for name, module in MODULES.items():
        servers[name] = _entry(uv, module)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") == text:
            print("足してある（変えていない）：%s" % path)
            return 0
        _keep(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, text)
    print("足した：%s（フォルダ %s、uv %s）。Claude Desktop を ⌘Q で終了して起動し直す" % (NAMES, REPO, uv))
    return 0


def check(path):
    try:
        servers = _read(path).get("mcpServers", {})
    except ValueError as e:
        print("足していない：Desktop の設定が読めない（%s）" % e)
        return 1
    bad = []
    for name, module in MODULES.items():
        e = servers.get(name)
        args = (e or {}).get("args", [])
        if not e:
            bad.append("%s が無い" % name)
        elif "--directory" not in args or args[args.index("--directory") + 1:][:1] != [str(REPO)]:
            bad.append("%s がこのフォルダを指していない" % name)
        elif not Path(e.get("command", "")).is_file():
            bad.append("%s の uv が見つからない" % name)
    if bad:
        print("足していない：" + "、".join(bad) + "。uv run python scripts/desktop_config.py add を打つ")
        return 1
    print("足してある：%s（%s）" % (NAMES, path))
    targets = {name: (servers[name].get("env") or {}).get(TARGET_KEY, "public") for name in TARGET_SERVERS}
    if len(set(targets.values())) > 1:
        print("資源の側の向き先がそろっていない（%s）。uv run python scripts/desktop_config.py public を打って公開に戻す"
              % "、".join("%s＝%s" % kv for kv in sorted(targets.items())))
        return 1
    if set(targets.values()) == {"fictional"}:
        print("資源の側の向き先：架空（架空の機関だけの資源の DB。通しが終わったら uv run python scripts/desktop_config.py public で戻す）")
    else:
        print("資源の側の向き先：公開（公開情報の資源の DB）")
    return 0


def retarget(path, target):
    """資源の側の向き先を変える。fictional：二つの env に足す。public：外す。ほかの設定は変えない。"""
    try:
        data = _read(path)
    except ValueError as e:
        print("止めた：Desktop の設定が読めない（%s）。何も書いていない。%s" % (e, path))
        return 1
    servers = data.get("mcpServers", {})
    missing = [name for name in TARGET_SERVERS if name not in servers]
    if missing:
        if target == "public":
            print("資源の側の向き先：公開（%s が設定に無いので、変えるものが無い）" % "・".join(missing))
            return 0
        print("止めた：%s が設定に無い。先に uv run python scripts/desktop_config.py add を打つ。何も書いていない" % "・".join(missing))
        return 1
    for name in TARGET_SERVERS:
        env = dict(servers[name].get("env") or {})
        if target == "fictional":
            env[TARGET_KEY] = "fictional"
        else:
            env.pop(TARGET_KEY, None)
        if env:
            servers[name]["env"] = env
        else:
            servers[name].pop("env", None)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if path.read_text(encoding="utf-8") != text:
        _keep(path)
        _write(path, text)
    if target == "fictional":
        print("資源の側の向き先を架空にした（%s）。Claude Desktop を ⌘Q で終了して起動し直す。"
              "通しが終わったら uv run python scripts/desktop_config.py public で戻す" % "・".join(TARGET_SERVERS))
    else:
        print("資源の側の向き先を公開に戻した（%s）。Claude Desktop を ⌘Q で終了して起動し直す" % "・".join(TARGET_SERVERS))
    return 0


def main(argv=None, path=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["add", "check", "fictional", "public"])
    a = ap.parse_args(argv)
    path = Path(path) if path else DEFAULT
    if a.action in ("fictional", "public"):
        return retarget(path, a.action)
    return add(path) if a.action == "add" else check(path)


if __name__ == "__main__":
    sys.exit(main())
