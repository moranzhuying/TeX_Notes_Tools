"""共用的 XeLaTeX 运行器；调用方提供全新的私有输出目录。"""

from __future__ import annotations

import subprocess
from pathlib import Path


def _inspect_pass(log: Path) -> dict:
    pdf = log.with_suffix(".pdf")
    errors = []
    text = ""
    if not log.is_file():
        errors.append("缺少本轮日志")
    else:
        text = log.read_text(encoding="utf-8", errors="replace")
        errors.extend(line for line in text.splitlines() if line.startswith("!"))
        if "Output written on " not in text:
            errors.append("日志没有完整输出记录")
    if not pdf.is_file():
        errors.append("缺少本轮 PDF")
    else:
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                errors.append("PDF 文件头无效")
    return {
        "errors": errors,
        "missing_characters": text.count("Missing character"),
        "log": str(log),
        "pdf": str(pdf),
    }


def run_passes(engine, entry, cwd, out, count=2):
    """多遍编译之间保留辅助文件，但不沿用上一次的 PDF 与日志。"""
    if count < 1:
        raise ValueError("至少需要一遍编译")
    log = out / Path(entry).with_suffix(".log").name
    pdf = log.with_suffix(".pdf")
    steps = []
    for turn in range(1, count + 1):
        if log.exists() or pdf.exists():
            raise FileExistsError("输出目录中已有日志或 PDF")
        proc = subprocess.run(
            [
                str(engine),
                "-interaction=nonstopmode",
                "-halt-on-error",
                "-no-shell-escape",
                "-recorder",
                f"-output-directory={out}",
                str(entry),
            ],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=600,
        )
        with (out / f"pass-{turn}.txt").open("xb") as stream:
            stream.write(proc.stdout)
        step = _inspect_pass(log)
        step.update(number=turn, returncode=proc.returncode)
        steps.append(step)
        if step["errors"]:
            break
        if turn < count:
            for key, path in (("log", log), ("pdf", pdf)):
                archive = out / f"pass-{turn}{path.suffix}"
                if archive.exists():
                    raise FileExistsError(archive)
                path.rename(archive)
                step[key] = str(archive)
    return steps
