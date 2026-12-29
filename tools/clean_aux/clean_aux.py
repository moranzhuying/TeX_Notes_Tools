"""兼容入口：工具目录已迁移到 tools/clean-aux/。"""

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().parent.parent / "clean-aux" / "clean_aux.py"),
    run_name="__main__",
)
