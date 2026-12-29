"""兼容入口：工具目录已迁移到 tools/git-setup/。"""

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().parent.parent / "git-setup" / "git_setup.py"),
    run_name="__main__",
)
