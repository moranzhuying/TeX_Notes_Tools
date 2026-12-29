"""兼容入口：工具目录已迁移到 tools/doc-hygiene/。"""

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().parent.parent / "doc-hygiene" / "doc_hygiene.py"),
    run_name="__main__",
)
