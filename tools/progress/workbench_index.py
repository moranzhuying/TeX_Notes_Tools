"""工作台书架元数据遍历：快速指纹与变更扫描共用。

从已解析的书架根用 os.scandir 递归，不对每个文件调用 Path.resolve；
符号链接与重解析点仍按原有边界规则检查。
"""

import hashlib
import json
import os
import stat
from pathlib import Path

from workbench_store import StoreError

_SKIP_DIRS = frozenset({"backups", "backup", "__pycache__", "_backup"})


def _is_link(metadata):
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & 0x400
    )


def _watched(name, relative):
    suffix = os.path.splitext(name)[1].lower()
    if suffix == ".tex":
        return True
    if suffix == ".md" and (
        relative.startswith("Materials/")
        or relative in {"Source.md", "README.md"}
        or name.endswith("_Content.md")
    ):
        return True
    return relative in {
        "main.pdf",
        "Materials/workbench/runtime.json",
        "Materials/workbench/book.json",
    }


class ShelfWalk:
    """遍历工作区书架，返回每册受监控文件的元数据与目录表。"""

    def __init__(self, root, discover):
        self.root = Path(root)
        self.discover = discover

    @staticmethod
    def version(entries):
        """按路径、mtime_ns 与大小计算稳定的版本摘要。"""
        return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()

    @staticmethod
    def _checked(path, boundary):
        resolved = path.resolve()
        if not resolved.is_relative_to(boundary):
            raise StoreError("变化扫描路径越界：" + str(path))
        return not _is_link(path.lstat())

    def _scan_book(self, book):
        files, dirs = {}, {}
        stack = [(str(book), "")]
        while stack:
            folder, prefix = stack.pop()
            try:
                stream = os.scandir(folder)
            except OSError as exc:
                raise StoreError("变化扫描失败：" + str(exc)) from exc
            with stream:
                for entry in stream:
                    try:
                        metadata = entry.stat(follow_symlinks=False)
                    except OSError as exc:
                        raise StoreError("变化扫描失败：" + str(exc)) from exc
                    if _is_link(metadata):
                        link = Path(entry.path)
                        if not link.resolve().is_relative_to(book):
                            raise StoreError("变化扫描路径越界：" + str(link))
                        continue
                    name = entry.name
                    relative = prefix + name
                    if stat.S_ISDIR(metadata.st_mode):
                        if name.startswith(".") or name.lower() in _SKIP_DIRS:
                            continue
                        dirs[relative] = metadata.st_mtime_ns
                        stack.append((entry.path, relative + "/"))
                    elif stat.S_ISREG(metadata.st_mode):
                        if name.startswith((".", "~")):
                            continue
                        if not _watched(name, relative):
                            continue
                        files[relative] = (metadata.st_mtime_ns, metadata.st_size)
        return files, dirs

    def scan(self):
        """扫描整个书架；错误文字与链接拒绝语义与旧实现一致。"""
        root = self.root.resolve()
        shelf = (
            root / "Learning/LaTeXNotes"
            if (root / "Learning/LaTeXNotes").is_dir()
            else root
        )
        if not self._checked(shelf, root):
            raise StoreError("变化扫描书架入口为链接：" + str(shelf))
        shelf = shelf.resolve()
        books = []
        for item in self.discover(self.root):
            book = Path(item)
            if not self._checked(book, shelf):
                continue
            book = book.resolve()
            if book == shelf:
                raise StoreError("变化扫描书目录不能是书架根")
            files, dirs = self._scan_book(book)
            books.append(
                {"name": book.name, "book": book, "files": files, "dirs": dirs}
            )
        return books
