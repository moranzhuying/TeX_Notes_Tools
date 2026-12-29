"""校验最终 XeLaTeX 日志，或在隔离目录中编译模板入口。"""

from __future__ import annotations

import argparse
import concurrent.futures
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_paths
from latex_build import run_passes

ROOT = app_paths.workspace().resolve()
TEMPLATES = ROOT / "Learning/LaTeXTemplate"
_RULES = {
    "error": r"^!|^.*?:\d+: (?:.*?Error:|Undefined control sequence)",
    "reference": r"(?i:undefined (?:references|citations)|(?:reference|citation).*\bundefined\b|No file .*\.aux\b)",
    "duplicate": r"(?i:multiply defined|multiply-defined|duplicate (?:destination|identifier)|destination with the same identifier)",
    "glyph": r"Missing character:",
    "overflow": r"Overfull \\[hv]box",
}
_PATTERNS = [(name, re.compile(pattern)) for name, pattern in _RULES.items()]


def inspect(log: Path) -> list[str]:
    if not log.is_file():
        return [f"missing log {log}"]
    data = log.read_text(encoding="utf-8", errors="replace")
    issues = []
    for number, line in enumerate(data.splitlines(), 1):
        for kind, pattern in _PATTERNS:
            if pattern.search(line):
                issues.append(f"{kind} L{number} {line.strip()}")
    pdf = log.with_suffix(".pdf")
    if "Output written on " not in data:
        issues.append("no completed output in log")
    if not pdf.is_file() or not pdf.stat().st_size:
        issues.append(f"missing or empty {pdf.name}")
    else:
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                issues.append(f"invalid header {pdf.name}")
    return issues


def compile_entry(entry: Path, out: Path) -> tuple[Path, list[str]]:
    out.mkdir(parents=True, exist_ok=False)
    engine = shutil.which("xelatex") or r"C:\texlive\2025\bin\windows\xelatex.exe"
    log = out / entry.with_suffix(".log").name
    cwd = entry.parent.parent if entry.parent.name == "examples" else entry.parent
    steps = run_passes(engine, entry.relative_to(cwd).as_posix(), cwd, out)
    if steps[-1]["errors"]:
        return log, [f"pass {len(steps)} failed", *steps[-1]["errors"]]
    return log, inspect(log)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths", nargs="*", type=Path, help="logs or folders containing final logs"
    )
    parser.add_argument("--compile", nargs="+", type=Path, default=[], metavar="ENTRY")
    parser.add_argument(
        "--suite",
        action="store_true",
        help="compile five templates (separate book build for exercises)",
    )
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 9))
    args = parser.parse_args()
    results = []
    for item in args.paths:
        logs = sorted(item.rglob("*.log")) if item.is_dir() else [item]
        if not logs:
            results.append((item, ["no logs"]))
        results.extend((log, inspect(log)) for log in logs)
    entries = [page.resolve() for page in args.compile]
    if args.suite:
        variants = {
            "Math-Note": ("main", "starter"),
            "Math-Article-Writing": ("main", "demo"),
            "Exam-Workbook": ("main", "self-test", "demo", "demo-self-test"),
            "Beamer-Presentation-Normal": ("main", "demo", "handout", "presenter"),
        }
        entries.extend(
            TEMPLATES / project / f"{stem}.tex"
            for project, names in variants.items()
            for stem in names
        )
        cpge = TEMPLATES / "Teaching-Design-CPGE"
        entries.extend(
            cpge / name / "main.tex"
            for name in ("LectureScript", "LessonPlan", "TeacherTasks", "Reference")
        )
        entries.extend(sorted((cpge / "Examples").rglob("main.tex")))
    if entries:
        build = ROOT / "tmp/build"
        build.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="template-suite-", dir=build))
        print(work, flush=True)
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            jobs = []
            for i, entry in enumerate(entries):
                if not entry.is_file() or entry.suffix != ".tex":
                    results.append((entry, ["missing or invalid entry"]))
                    continue
                dest = work / f"{i:02}-{entry.parent.name}-{entry.stem}"
                jobs.append(pool.submit(compile_entry, entry, dest))
            results.extend(job.result() for job in jobs)
    if not results:
        parser.error("provide logs, --compile ENTRY or --suite")
    for path, issues in results:
        print("FAIL" if issues else "PASS", path)
        for issue in issues:
            print(" ", issue)
    return int(any(issues for _, issues in results))


if __name__ == "__main__":
    raise SystemExit(main())
