"""在 tmp/build 下的本地仓库中演练真实的笔记生成器。"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import new_note as new_note


def _read(path):
    return path.read_text(encoding="utf-8")


def _git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo, encoding="utf-8").strip()


def _check_documents(book, abbreviation):
    catalog = f"{abbreviation}_Content.md"
    expected = {
        "README.md",
        "Source.md",
        "GLOSSARY.md",
        "TOC.md",
        catalog,
        "CHANGELOG.md",
        "commit.md",
        "setup_mode.md",
    }
    assert {item.name for item in book.glob("*.md")} == expected
    assert not any(
        (book / name).exists()
        for name in (
            "docs",
            "tests",
            "examples",
            "BOOK_Content.md",
            "starter.tex",
            "Figures",
            "ExerciseBook",
            "Content/Preface",
            "Content/Appendix",
        )
    )
    assert new_note.read_abbr(book) == abbreviation
    assert f"项目资料标识：{abbreviation}" in _read(book / "Source.md")
    assert "模板示例" not in _read(book / "Source.md")
    headings = re.findall(r"^## (.*)$", _read(book / "README.md"), re.M)
    assert headings == [
        "简介",
        "构建与提交",
        "项目结构",
        "文档",
        "说明与限制",
        "变更记录",
    ]
    log = _read(book / "CHANGELOG.md")
    assert log.startswith(f"# {book.name} · 更新日志\n")
    assert (
        re.findall(r"^## \[\d{4}-\d{2}-\d{2}\]$", log, re.M) and log.count("\n## ") == 1
    )
    assert "Math-Note" in log and "统一新体例小节之间的空行" not in log
    assert "tests/" not in _read(book / "setup_mode.md")
    assert "不能直接切换" in _read(book / "setup_mode.md")
    for path in (book / name for name in expected):
        for link in re.findall(r"\]\(([^)]+)\)", _read(path)):
            if "://" not in link:
                rel = link.partition("#")[0]
                assert not rel or (book / rel).exists(), (path, link)
    assert not _git(book, "remote", "-v")
    assert not _git(book, "status", "--porcelain")
    assert _git(book, "rev-list", "--count", "HEAD") == "1"


def main():
    template = new_note.WORKSPACE / "Learning/LaTeXTemplate/Math-Note"
    build = new_note.WORKSPACE / "tmp/build"
    build.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="new-note-check-", dir=build))
    print(output, flush=True)
    dest = output / "sample-book"
    tree, _ = new_note.parse_md_outline("""# Chapter | 章
## Section | 节
### Item | 目
## Appendix_Chapter | 章附录
### Item | 补记
## Further | 续节
### Item | 续记
# Appendix_Book | 书附录
## Item | 附记
# Next | 次章
## Section | 节
### Item | 目
""")
    levels = ["chapter", "section", "subsection"]
    assert (
        new_note.run(dest.name, template, dest, False, tree, levels, True, "TST") == 0
    )
    assert not dest.exists()
    with patch.object(new_note, "catalog_script", return_value=output / "missing.py"):
        assert (
            new_note.run(dest.name, template, dest, False, tree, levels, False, "TST")
            == 1
        )
    assert not dest.exists()
    assert (
        new_note.run(dest.name, template, dest, False, tree, levels, False, "TST") == 0
    )
    _check_documents(dest, "TST")
    preview = subprocess.run(
        [sys.executable, "-X", "utf8", "-B", "setup_mode.py", "1"],
        cwd=dest,
        encoding="utf-8",
        capture_output=True,
    )
    assert (
        preview.returncode == 2
        and "main.tex: \\chapter" in preview.stdout + preview.stderr
    ), preview
    assert not _git(dest, "status", "--porcelain")
    for name in (
        "build.py",
        "features/indexes.tex",
        "config/device.tex",
        "preamble/layout/page.tex",
        "GLOSSARY.md",
    ):
        if (dest / name).read_bytes() != (template / name).read_bytes():
            raise AssertionError(name)
    metadata = _read(dest / "config/metadata.tex")
    if dest.name not in metadata or "\\author{}" not in metadata:
        raise AssertionError("metadata")
    assert not any(
        name in _read(dest / "main.tex")
        for name in ("Preface/index", "Content/Appendix/index", "测试")
    )
    record = _read(dest / "Materials/C01/S01/N01/record.md")
    assert "TST-C01-S01-N01" in record and "来源PDF：未检查" in record
    catalog = _read(dest / "TST_Content.md")
    assert "项目资料标识：TST" in catalog and "Materials/C01/S01/N01" in catalog
    assert "TST-C01-S01-N01" in _read(dest / "Materials/C01/S01/review.md")
    records = {
        path.relative_to(dest / "Materials").parent.as_posix(): re.search(
            r"^- TeX：(.*)$", _read(path), re.M
        )[1]
        for path in (dest / "Materials").rglob("record.md")
    }
    assert records == {
        "C01/S01/N01": "Content/1_Chapter/1_Section/1_Item.tex",
        "C01/A01/N01": "Content/1_Chapter/Appendix_Chapter/1_Item.tex",
        "C01/S02/N01": "Content/1_Chapter/3_Further/1_Item.tex",
        "A01/N01": "Content/Appendix_Book/1_Item.tex",
        "C02/S01/N01": "Content/3_Next/1_Section/1_Item.tex",
    }
    for tex in records.values():
        assert (dest / tex).is_file() and f"`{tex}`" in catalog, tex
    empty = output / "empty-book"
    assert new_note.run(empty.name, template, empty, False, [], [], False, "EMP") == 0
    _check_documents(empty, "EMP")
    assert (empty / "Materials/.gitkeep").is_file()
    assert list((empty / "Materials").rglob("record.md")) == []
    lint = new_note.WORKSPACE / ".workbuddy/tools/terms/lint.py"
    subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-B",
            str(lint),
            "--file",
            str(dest / "GLOSSARY.md"),
        ],
        check=True,
    )

    item_path = re.search(r"^- TeX：(.*)$", record, re.M)[1]
    item = dest / item_path
    with item.open("a", encoding="utf-8", newline="") as handle:
        handle.write(r"""
\begin{definition}{示例定义}{idx-first}
索引示例。
\end{definition}
\MathNoteIndexDefinition{shili}{示例定义}{idx-first}
""")
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "build.py",
            "check",
            "--output-root",
            str(output),
        ],
        cwd=dest,
        check=True,
    )
    (toc,) = output.glob("math-note-*/note/main.toc")
    assert toc.with_suffix(".pdf").is_file()
    assert not re.search(r"^!", _read(toc.with_suffix(".log")), re.M)
    if "定义索引" not in _read(toc):
        raise AssertionError(toc)
    empty_output = output / "empty-build"
    subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "build.py",
            "check",
            "--output-root",
            str(empty_output),
        ],
        cwd=empty,
        check=True,
    )
    (empty_pdf,) = empty_output.glob("math-note-*/note/main.pdf")
    assert not re.search(r"^!", _read(empty_pdf.with_suffix(".log")), re.M)
    print("PASS", toc)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
