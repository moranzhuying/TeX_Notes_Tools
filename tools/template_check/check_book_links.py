"""校验含交叉引用的 Math-Note 构建的远程 PDF 目标。"""

import argparse
from pathlib import Path

import pymupdf as fitz


def _check(root):
    book = root / "note/main.pdf"
    exercises = root / "exercises/main.pdf"
    with fitz.open(book) as target, fitz.open(exercises) as source:
        destinations = target.resolve_names()
        count = 0
        for page in source:
            for link in page.get_links():
                ref = link["xref"]
                if not ref or source.xref_get_key(ref, "A/S")[1] != "/GoToR":
                    continue
                path = Path(source.xref_get_key(ref, "A/F")[1])
                if (
                    path.is_absolute()
                    or (exercises.parent / path).resolve() != book.resolve()
                ):
                    raise ValueError(
                        f"unexpected external file on page {page.number + 1}: {link}"
                    )
                index = link.get("page", -1)
                if index < 0:
                    key = source.xref_get_key(ref, "A/D")[1]
                    index = destinations.get(key, {}).get("page", -1)
                if not 0 <= index < len(target):
                    raise ValueError(
                        f"unresolved destination on page {page.number + 1}: {link}"
                    )
                count += 1
        if not count:
            raise ValueError("No external PDF links found")
        print(f"PASS {count} remote PDF links to {book}")


if __name__ == "__main__":
    _parser = argparse.ArgumentParser(description=__doc__)
    _parser.add_argument("directory", type=Path)
    _check(_parser.parse_args().directory)
