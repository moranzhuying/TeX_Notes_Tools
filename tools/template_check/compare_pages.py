"""以 144 dpi 逐页比较两份 PDF；需要 PyMuPDF。"""

import argparse

import pymupdf


def _compare(before, after):
    with pymupdf.open(before) as handle, pymupdf.open(after) as item:
        if not len(handle) or len(handle) != len(item):
            raise ValueError(f"page counts {len(handle)}, {len(item)}")
        changed = []
        for i, (first, second) in enumerate(zip(handle, item), 1):
            if (
                first.rect != second.rect
                or first.get_pixmap(dpi=144).samples
                != second.get_pixmap(dpi=144).samples
            ):
                changed.append(i)
        if changed:
            raise ValueError(f"changed pages {changed}")
        print(f"PASS {len(handle)} pages at 144 dpi: {after}")


if __name__ == "__main__":
    _parser = argparse.ArgumentParser(description=__doc__)
    _parser.add_argument("before")
    _parser.add_argument("after")
    _args = _parser.parse_args()
    _compare(_args.before, _args.after)
