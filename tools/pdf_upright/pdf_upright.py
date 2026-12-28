"""兼容入口：工具目录已迁移到 tools/pdf-upright/。"""
from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).resolve().parent.parent / "pdf-upright" / "pdf_upright.py"), run_name="__main__")
