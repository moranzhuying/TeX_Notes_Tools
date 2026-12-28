"""兼容入口：工具目录已迁移到 tools/repo-check/。"""
from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).resolve().parent.parent / "repo-check" / "repo_check.py"), run_name="__main__")
