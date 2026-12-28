"""兼容入口：工具目录已迁移到 tools/doc-hygiene/。"""
from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).resolve().parent.parent / "doc-hygiene" / "doc_hygiene.py"), run_name="__main__")
