"""可复跑全套定位改动回归及真实源码SHA256保护。"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

_WS = Path(__file__).resolve().parents[4]
_OUT = _WS / "outputs/workbench_line_verify_20261013"
_OUT.mkdir(parents=True, exist_ok=True)
_TESTS = Path(__file__).parent


def _hashes():
    return {
        str(path.relative_to(_WS)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (_WS / "Learning/LaTeXNotes").rglob("*")
        if path.is_file()
    }


_before = _hashes()
(_OUT / "source_before.json").write_text(
    json.dumps(_before, ensure_ascii=False), encoding="utf-8"
)
_env = dict(os.environ)
_result = {"commands": []}
try:
    for _name in (
        "test_line_snapshot.py",
        "test_daily.py",
        "test_daily_independent.py",
        "test_workbench_launcher.py",
        "test_gt_daily.py",
        "browser_line_snapshot.py",
        "browser_daily.py",
    ):
        _value = subprocess.run(
            [sys.executable, "-X", "utf8", str(_TESTS / _name)],
            capture_output=True,
            env=_env,
        )
        _result["commands"].append(
            {
                "test": _name,
                "exit": _value.returncode,
                "stdout": _value.stdout.decode("utf-8", errors="replace"),
                "stderr": _value.stderr.decode("utf-8", errors="replace"),
            }
        )
        print(_name, _value.returncode, flush=True)
finally:
    _after = _hashes()
    _result["source_hash_count"] = len(_before)
    _result["source_changed"] = [
        k for k in _before.keys() | _after.keys() if _before.get(k) != _after.get(k)
    ]
    (_OUT / "regression.json").write_text(
        json.dumps(_result, ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )
assert not _result["source_changed"], _result["source_changed"]
assert all(x["exit"] == 0 for x in _result["commands"])
