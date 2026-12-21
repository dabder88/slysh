from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_has_no_git_dependencies():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "git+" not in text, "pyproject.toml must not require git.exe on end-user Windows PCs"


def test_uv_lock_has_no_git_sources():
    text = (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert not re.search(r'source\s*=\s*\{\s*git\s*=', text), (
        "uv.lock must not contain git sources; use direct HTTPS archive URLs instead"
    )
