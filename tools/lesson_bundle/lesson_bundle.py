"""从一份 TeX 讲义生成笔记、讲义、幻灯片与讲者稿。"""

import argparse
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "template_check"))
from template_check import ROOT, TEMPLATES, compile_entry

_TARGETS = {
    "note": "Math-Note",
    "handout": "Math-Article-Writing",
    "slides": "Beamer-Presentation-Normal",
    "presenter": "Beamer-Presentation-Normal",
}


def _render(target, work):
    template = TEMPLATES / _TARGETS[target]
    dest = work / target
    dest.mkdir()
    for part in ("preamble", "config", "features"):
        if (template / part).is_dir():
            shutil.copytree(template / part, dest / part)
    for item in template.glob("*.sty"):
        shutil.copyfile(item, dest / item.name)
    if target in ("slides", "presenter"):
        entry = template / ("presenter.tex" if target == "presenter" else "main.tex")
        prefix, marker, _ = entry.read_text(encoding="utf-8").partition(
            r"\input{./deck}"
        )
        if not marker:
            raise ValueError(f"Missing deck in {entry}")
        prefix += (
            (template / "deck.tex")
            .read_text(encoding="utf-8")
            .split(r"\input{\YukinaMetadata}")[0]
        )
        body = "slides.tex"
    elif target == "note":
        prefix = r"""\documentclass[10pt,a4paper,oneside,scheme=plain]{ctexbook}
\makeatletter
\input{./preamble/layout}
\input{./preamble/environments}
\input{./preamble/references}
\input{./preamble/macros}
\input{./preamble/toc}
\makeatother
\usepackage{quiver}
"""
        body = "reader.tex"
    else:
        prefix = r"""\documentclass[10pt,a4paper,oneside,scheme=plain]{ctexart}
\newcommand{\ArticleBibliographyMode}{none}
\input{./preamble/article-setup}
"""
        body = "reader.tex"
    tex = dest / (target + ".tex")
    tex.write_text(
        prefix
        + "\n"
        + r"\input{../shared/title}"
        + "\n"
        + (_HERE / body).read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="",
    )
    log, errors = compile_entry(tex, dest / "out")
    if errors:
        raise RuntimeError(f"{log}: {errors}")
    return log.with_suffix(".pdf")


def _verify_example(pdfs):
    import pymupdf

    for path in pdfs:
        with pymupdf.open(path) as doc:
            text = "".join("".join(page.get_text() for page in doc).split())
            for term in ("数轴上的反射", "唯一的不动点"):
                if term not in text:
                    raise ValueError(f"missing {term}: {path}")
            if ("也可以从图像看出" in text) != (path.stem in ("note", "handout")):
                raise ValueError(f"reading text visibility: {path}")
            if ("先请学生画出" in text) != (path.stem == "presenter"):
                raise ValueError(f"speaker text visibility: {path}")
            print("PASS", path.stem, len(doc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source",
        type=Path,
        nargs="?",
        help="trusted folder with title.tex and lesson.tex",
    )
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    source = args.source or _HERE / "example"
    build = ROOT / "tmp/build"
    build.mkdir(exist_ok=True, parents=True)
    work = Path(tempfile.mkdtemp(dir=build, prefix="lesson-bundle-"))
    print(work, flush=True)
    shared = work / "shared"
    shared.mkdir()
    for name in ("title.tex", "lesson.tex"):
        shutil.copyfile(source / name, shared / name)
    with ThreadPoolExecutor(args.jobs) as pool:
        pdfs = list(pool.map(lambda text: _render(text, work), _TARGETS))
    if not args.source:
        _verify_example(pdfs)
    for pdf in pdfs:
        print(pdf)


if __name__ == "__main__":
    main()
