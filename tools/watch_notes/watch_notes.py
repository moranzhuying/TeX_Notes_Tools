"""兼容入口：工具目录已迁移到 tools/watch-notes/。"""

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().parent.parent / "watch-notes" / "watch_notes.py"),
    run_name="__main__",
)
