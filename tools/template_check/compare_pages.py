"""Compare two PDFs page by page at 144 dpi. Requires PyMuPDF."""
import argparse
import pymupdf


def compare(before, after):
    with pymupdf.open(before) as a, pymupdf.open(after) as b:
        if not len(a) or len(a) != len(b):
            raise ValueError(f"page counts {len(a)}, {len(b)}")
        changed = []
        for i, (first, second) in enumerate(zip(a, b), 1):
            if first.rect != second.rect or first.get_pixmap(dpi=144).samples != second.get_pixmap(dpi=144).samples:
                changed.append(i)
        if changed:
            raise ValueError(f"changed pages {changed}")
        print(f"PASS {len(a)} pages at 144 dpi: {after}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    args = parser.parse_args()
    compare(args.before, args.after)
