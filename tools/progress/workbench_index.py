"""工作台书架元数据遍历与按册快照缓存。

ShelfWalk 从已解析的书架根用 os.scandir 递归，不对常规文件逐项调用
Path.resolve；符号链接与重解析点仍按原有边界规则检查。IndexStore 在
指纹未变时复用导航与完整扫描快照，保存成功后按册失效。
"""

import hashlib
import json
import os
import stat
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import workbench_readonly
from workbench_store import BookStore, StoreError

_SKIP_DIRS = frozenset({"backups", "backup", "__pycache__", "_backup"})
_SCHEMA = 1
_KINDS = ("navigation", "data", "aggregate", "search")
SNAPSHOT_TTL = 2.0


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


def default_cache_dir():
    """索引缓存根：安装形态在用户目录，便携形态在工具目录旁。"""
    here = Path(__file__).resolve().parent
    for candidate in (here.parent, here):
        if not (candidate / "app_paths.py").is_file():
            continue
        if str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
        try:
            import app_paths

            return Path(app_paths.data_dir("progress")) / "index-cache"
        except (ImportError, OSError, ValueError):
            break
    base = os.environ.get("LOCALAPPDATA") or str(
        Path.home() / ".local" / "share"
    )
    return Path(base) / "LaTeX-Toolbox" / "progress" / "index-cache"


class ShelfWalk:
    """遍历工作区书架，返回每册受监控文件的元数据与目录表。"""

    def __init__(self, root, discover, clock=time.monotonic):
        self.root = Path(root)
        self.discover = discover
        self.clock = clock
        self._lock = threading.Lock()
        self._snapshot = None
        self.walks = 0

    @staticmethod
    def version(entries):
        """按路径、mtime_ns 与大小计算稳定的版本摘要。"""
        return hashlib.sha256(
            json.dumps(entries, sort_keys=True).encode()
        ).hexdigest()

    @staticmethod
    def fingerprint(files, dirs):
        """按受监控文件与目录存在表计算快照指纹。"""
        payload = {"files": files, "dirs": sorted(dirs)}
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest()

    @staticmethod
    def _checked(path, boundary):
        resolved = path.resolve()
        if not resolved.is_relative_to(boundary):
            raise StoreError("变化扫描路径越界：" + str(path))
        return not _is_link(path.lstat())

    def _scan_book(self, book):
        files, dirs = {}, set()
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
                        dirs.add(relative)
                        stack.append((entry.path, relative + "/"))
                    elif stat.S_ISREG(metadata.st_mode):
                        if name.startswith((".", "~")):
                            continue
                        if not _watched(name, relative):
                            continue
                        files[relative] = (metadata.st_mtime_ns, metadata.st_size)
        return files, dirs

    def _scan_all(self):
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
                {
                    "name": book.name,
                    "book": book,
                    "files": files,
                    "dirs": dirs,
                    "fingerprint": self.fingerprint(files, dirs),
                }
            )
        return books

    def scan(self):
        """执行一次真实遍历，不使用共享快照。"""
        with self._lock:
            books = self._scan_all()
            self.walks += 1
            return books

    def snapshot(self, max_age, force=False):
        """在 max_age 秒内复用最近一次遍历，否则重新遍历。"""
        with self._lock:
            if not force and max_age > 0 and self._snapshot is not None:
                stamp, books = self._snapshot
                if self.clock() - stamp <= max_age:
                    return self._snapshot
            books = self._scan_all()
            self.walks += 1
            self._snapshot = (self.clock(), books)
            return self._snapshot

    def invalidate(self):
        """丢弃共享快照，下一次请求强制重新遍历。"""
        with self._lock:
            self._snapshot = None


class IndexStore:
    """按册快照缓存：导航与完整扫描按指纹命中，写后失效。"""

    def __init__(self, root, shelf, walk, cache_dir=None, enabled=True, persist=True):
        self.root = Path(root).resolve()
        self.shelf = Path(shelf).resolve()
        self.walk = walk
        self.enabled = enabled
        self.persist = enabled and persist
        self.builds = 0
        self._memory = {}
        self._locks = {}
        self._locks_guard = threading.Lock()
        if enabled:
            base = Path(cache_dir) if cache_dir is not None else default_cache_dir()
            digest = hashlib.sha256(
                str(self.root).casefold().encode("utf-8")
            ).hexdigest()[:16]
            self.cache_root = base / "v1" / digest
        else:
            self.cache_root = None

    def _lock(self, name):
        with self._locks_guard:
            lock = self._locks.get(name)
            if lock is None:
                lock = self._locks[name] = threading.Lock()
            return lock

    def snapshot(self):
        """取一次请求共用的册指纹表，避免逐册重建时反复遍历。"""
        if not self.enabled:
            return None
        _, books = self.walk.snapshot(SNAPSHOT_TTL)
        return {item["name"]: item for item in books}

    def _snapshot_book(self, name, snapshot=None):
        item = snapshot.get(name) if snapshot is not None else None
        if item is not None:
            return item
        _, books = self.walk.snapshot(SNAPSHOT_TTL)
        for item in books:
            if item["name"] == name:
                return item
        _, books = self.walk.snapshot(0, force=True)
        for item in books:
            if item["name"] == name:
                return item
        raise StoreError("书目录不在书架扫描结果中：" + name)

    def _paths(self, kind, name):
        if self.cache_root is None or Path(name).name != name or name in {".", ".."}:
            return None
        folder = self.cache_root / name
        return folder, folder / (kind + ".json")

    def _load(self, kind, name, fingerprint):
        paths = self._paths(kind, name)
        if paths is None:
            return None
        try:
            data = json.loads(paths[1].read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            return None
        if (
            not isinstance(data, dict)
            or data.get("schema") != _SCHEMA
            or data.get("kind") != kind
            or data.get("book") != name
            or data.get("root") != str(self.root)
            or data.get("fingerprint") != fingerprint
            or not isinstance(data.get("payload"), dict)
        ):
            return None
        payload = data["payload"]
        if kind == "navigation":
            if payload.get("name") != name or not isinstance(
                payload.get("units"), list
            ):
                return None
        elif kind == "data":
            book = payload.get("book")
            if (
                not isinstance(book, dict)
                or book.get("name") != name
                or not isinstance(payload.get("conflicts"), list)
            ):
                return None
        elif kind == "aggregate":
            if payload.get("book") != name or not isinstance(
                payload.get("units"), int
            ):
                return None
        else:
            if (
                payload.get("book") != name
                or not isinstance(payload.get("units"), list)
                or not isinstance(payload.get("diagnostics"), list)
            ):
                return None
        return payload

    def _save(self, kind, name, fingerprint, payload):
        paths = self._paths(kind, name)
        if paths is None:
            return
        folder, target = paths
        wrapper = {
            "schema": _SCHEMA,
            "kind": kind,
            "book": name,
            "root": str(self.root),
            "fingerprint": fingerprint,
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "payload": payload,
        }
        temporary = None
        try:
            folder.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(
                f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            temporary.write_text(
                json.dumps(wrapper, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            os.replace(temporary, target)
        except OSError:
            if temporary is not None:
                try:
                    temporary.unlink()
                except OSError:
                    pass

    def _remove(self, kind, name):
        paths = self._paths(kind, name)
        if paths is None:
            return
        try:
            paths[1].unlink()
        except OSError:
            pass

    def _cached(self, kind, name, builder, snapshot=None):
        if not self.enabled:
            return builder(name)
        key = (kind, name)
        with self._lock(name):
            item = self._snapshot_book(name, snapshot)
            fingerprint = item["fingerprint"]
            memory = self._memory.get(key)
            if memory is not None and memory["fingerprint"] == fingerprint:
                return memory["payload"]
            payload = self._load(kind, name, fingerprint)
            if payload is None:
                self.builds += 1
                payload = builder(name)
                if self.persist:
                    self._save(kind, name, fingerprint, payload)
            self._memory[key] = {"fingerprint": fingerprint, "payload": payload}
            return payload

    def cached_book(self, kind, name, builder, snapshot=None):
        """按册缓存已注册种类的负载，builder 仅在未命中时调用。"""
        return self._cached(kind, name, builder, snapshot)

    def navigation_book(self, name, snapshot=None):
        return self._cached(
            "navigation", name, self._build_navigation, snapshot
        )

    def catalog_book(self, name, snapshot=None):
        return self._cached("data", name, self._build_catalog, snapshot)

    def invalidate(self, name):
        with self._lock(name):
            for kind in _KINDS:
                self._memory.pop((kind, name), None)
                if self.persist:
                    self._remove(kind, name)
            self.walk.invalidate()

    def _build_navigation(self, name):
        return BookStore(self.shelf, name, request_read=True).navigation()

    def _build_catalog(self, name):
        result = workbench_readonly.scan(
            self.root, book_paths=(self.shelf / name,)
        )
        store = BookStore(self.shelf, name, request_read=True)
        for item in result["books"]:
            item["initialization"] = store.initialization()
            item["initialized"] = item["initialization"] == "ready"
            item["scopes"] = sorted(store._scopes(store._catalog()))
        if len(result["books"]) != 1:
            raise StoreError("书扫描结果缺失：" + name)
        return {"book": result["books"][0], "conflicts": result["conflicts"]}
