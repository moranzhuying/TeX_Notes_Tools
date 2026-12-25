"""Compile each real note preamble with the same small chapter, outside the source tree."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import tempfile

from template_check import ROOT, compile_entry

BODY = r"""
\frontmatter
\tableofcontents
\mainmatter
\part{布局}
\chapter{标题}
\section{引用}
\subsection{示例}
\begin{definition}{样例}{layout-check}
$A \xrightarrow{f} B$，$\mathrm{T}'$。
\end{definition}
\locref{layout-check}
\end{document}
"""


def probe(book, work):
    folder = work / book.name
    folder.mkdir()
    source = (book / "main.tex").read_text(encoding="utf-8")
    preamble, marker, _ = source.partition(r"\begin{document}")
    if not marker or "preamble/layout" not in preamble:
        raise ValueError(f"unexpected preamble {book}")
    for name in ("preamble", "config"):
        if (book / name).is_dir():
            shutil.copytree(book / name, folder / name)
    for file in book.glob("*.sty"):
        shutil.copyfile(file, folder / file.name)
    entry = folder / "probe.tex"
    entry.write_text(preamble + marker + BODY, encoding="utf-8", newline="")
    return compile_entry(entry, folder / "out")


def main():
    build = ROOT / "tmp/build"
    build.mkdir(exist_ok=True, parents=True)
    work = Path(tempfile.mkdtemp(prefix="notes-suite-", dir=build))
    print(work, flush=True)
    books = sorted(p.parent for p in (ROOT / "Learning/LaTeXNotes").glob("*/main.tex")
                   if (p.parent / "preamble").is_dir())
    if len(books) != 11:
        raise ValueError(f"Expected 11 notes, found {len(books)}")
    failed = False
    with ThreadPoolExecutor(3) as pool:
        for log, errors in pool.map(lambda book: probe(book, work), books):
            print(log, errors or "PASS", flush=True)
            failed |= bool(errors)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
