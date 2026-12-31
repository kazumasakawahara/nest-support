"""Claude Desktop の設定の控え（.bak）を、持ち主だけが読める権限（600）で作る（2026-12-31 河原さん。台帳 G-146）。

元の設定は 600。控えが 644 だと、同じ Mac のほかの利用者にも読める。前からある 644 の控えを上書きするときも 600 にする。
"""
import os
import stat

import pytest

from tests.test_desktop_resource_target import tool  # noqa: F401


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


@pytest.fixture
def cfg(tmp_path):
    path = tmp_path / "claude_desktop_config.json"
    path.write_text('{"mcpServers": {}}', encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def test_add_keeps_the_copy_readable_by_the_owner_only(tool, cfg):  # noqa: F811
    assert tool.main(["add"], path=cfg) == 0
    bak = cfg.with_name(cfg.name + ".bak")
    assert bak.read_text(encoding="utf-8") == '{"mcpServers": {}}'
    assert (_mode(bak), _mode(cfg)) == (0o600, 0o600)


def test_switching_the_target_keeps_the_copy_readable_by_the_owner_only(tool, cfg):  # noqa: F811
    assert tool.main(["add"], path=cfg) == 0
    bak = cfg.with_name(cfg.name + ".bak")
    os.chmod(bak, 0o644)  # 前に作られた、ほかの利用者にも読める控え
    assert tool.main(["fictional"], path=cfg) == 0
    assert (_mode(bak), _mode(cfg)) == (0o600, 0o600), "前からある控えを上書きするときも 600 にする"


def test_a_config_made_new_is_readable_by_the_owner_only(tool, tmp_path):  # noqa: F811
    path = tmp_path / "new" / "claude_desktop_config.json"
    assert tool.main(["add"], path=path) == 0
    assert _mode(path) == 0o600
