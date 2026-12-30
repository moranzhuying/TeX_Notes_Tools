"""独立回环HTTP；默认只读，书白名单和页面确认均不可省略。"""

import argparse
import json
import os
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import workbench_daily as daily
import workbench_features as features
import workbench_pdf as workbench_pdf
import workbench_readonly as workbench_readonly
from workbench_index import IndexStore, ShelfWalk
from workbench_store import HASH, BookStore, Conflict, StoreError

_LIMIT = 65536
#: 同时处理的请求上限，超出直接 503，避免一次刷新把线程数打满
_CONCURRENCY = 16


class _InputError(ValueError):
    pass


class _Denied(ValueError):
    pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 上 SO_REUSEADDR 的语义是「允许在已被监听的地址上再次
    # bind」，
    # 会让两个实例同时监听同一端口，与「端口占用时不接管」的承诺冲突。
    # 关闭复用：端口真被占用时 bind 失败，由调用方提示用户。
    allow_reuse_address = False

    def __init__(
        self,
        root,
        port=0,
        allow_write=False,
        write_books=(),
        *,
        allow_open=False,
        texstudio=None,
        index_cache=None,
        use_index=None,
    ):
        self.root = Path(root).resolve(strict=True)
        self.shelf = (
            self.root / "Learning/LaTeXNotes"
            if (self.root / "Learning/LaTeXNotes").is_dir()
            else self.root
        )
        self.allow_open = allow_open
        self.open_lock = threading.RLock()
        self.previews = {}
        self.texstudio = (
            workbench_pdf.executable(texstudio, "texstudio") if texstudio else None
        )
        self.allow_write = allow_write
        self.write_books = set(write_books)
        self.token = secrets.token_urlsafe(32)
        self.session_id = secrets.token_hex(16)
        if use_index is None:
            raw = os.environ.get("LATEX_WORKBENCH_INDEX", "1")
            use_index = raw.strip().lower() not in {"0", "off", "false", "no"}
        self.walk = ShelfWalk(self.root, workbench_readonly.discover)
        self.index = IndexStore(
            self.root,
            self.shelf,
            self.walk,
            cache_dir=index_cache,
            enabled=use_index,
            persist=index_cache is not None or allow_write,
        )
        self.changes = daily.Changes(
            self.root, workbench_readonly.discover, walk=self.walk
        )
        # 并发上限：ThreadingHTTPServer 默认每连接一线程，
        # 浏览器一次刷新就能开十几个
        self._slots = threading.BoundedSemaphore(_CONCURRENCY)
        super().__init__(("127.0.0.1", port), _Handler)
        self.origin = "http://127.0.0.1:" + str(self.server_port)
        self.host = "127.0.0.1:" + str(self.server_port)
        known = {path.name for path in workbench_readonly.discover(self.root, [])}
        if self.write_books - known or (self.write_books and not allow_write):
            self.server_close()
            raise _InputError("写白名单须为已登记书名且同时指定--allow-write")

    def effective_permission(self):
        validator = getattr(self, "write_validator", None)
        if validator is None:
            return self.allow_write, self.write_books
        try:
            allowed, books = validator()
        except (ValueError, OSError):
            allowed, books = False, set()
        return allowed, set(books)

    def catalog(self):
        allowed, permitted = self.effective_permission()
        data = workbench_readonly.scan(self.root, book_paths=())
        problems = []
        snapshot = self.index.snapshot()
        for book in workbench_readonly.discover(self.root, problems):
            try:
                cached = self.index.catalog_book(book.name, snapshot)
            except (StoreError, OSError, UnicodeError) as exc:
                problems.append(
                    {"code": "book_audit_failed", "book": book.name, "error": str(exc)}
                )
                continue
            item = dict(cached["book"])
            item["writable"] = allowed and book.name in permitted
            data["books"].append(item)
            data["conflicts"].extend(cached["conflicts"])
        data["conflicts"].extend(problems)
        workbench_readonly.summarize_scan(data)
        data["book_errors"] = problems
        data["audit_completed"] = not problems
        data["audit_scope"] = (
            "现行登记绑定扫描；数学审核、原书目录核定及已保存版本依据另行核验"
        )
        data["readonly"] = not allowed
        data["write_books"] = sorted(permitted)
        data["states"] = {
            k: sorted(value) for k, value in workbench_readonly.KNOWN.items()
        }
        return data

    def navigation(self):
        allowed, permitted = self.effective_permission()
        books, problems = [], []
        snapshot = self.index.snapshot()
        for path in workbench_readonly.discover(self.root, problems):
            try:
                book = dict(self.index.navigation_book(path.name, snapshot))
            except (StoreError, OSError, UnicodeError) as exc:
                problems.append(
                    {
                        "code": "book_navigation_failed",
                        "book": path.name,
                        "error": str(exc),
                    }
                )
                continue
            book["writable"] = allowed and path.name in permitted
            books.append(book)
        return {
            "schema_version": 1,
            "audit_completed": False,
            "audit_scope": "轻量登记导航；未全量核验TeX、record、资料或版本依据",
            "readonly": not allowed,
            "write_books": sorted(permitted),
            "allow_open": self.allow_open,
            "states": {
                k: sorted(value) for k, value in workbench_readonly.KNOWN.items()
            },
            "books": books,
            "conflicts": problems,
        }

    def store(self, name, *, request_read=False):
        if not isinstance(name, str) or name not in {
            path.name for path in workbench_readonly.discover(self.root, [])
        }:
            raise _InputError("未知书或越界书名")
        return BookStore(self.shelf, name, request_read=request_read)


class _Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *_):
        pass

    def reply(self, status, data, html=False):
        payload = (
            data.encode("utf-8")
            if html
            else json.dumps(data, ensure_ascii=False).encode("utf-8")
        )
        self.send_response(status)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8" if html else "application/json; charset=utf-8",
        )
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection = True

    def guard(self, post=False):
        if self.headers.get_all("Host") != [self.server.host]:
            raise _Denied("Host不匹配")
        origins = self.headers.get_all("Origin") or []
        if (post and origins != [self.server.origin]) or (
            origins and origins != [self.server.origin]
        ):
            raise _Denied("Origin不匹配")
        if post and self.headers.get_all("X-Workbench-CSRF") != [self.server.token]:
            raise _Denied("CSRF验证失败")

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, post):
        # 每连接一线程，浏览器一次刷新就能并发十几个；超出上限直接 503
        if not self.server._slots.acquire(blocking=False):
            try:
                self.reply(503, {"error": "并发请求过多，请稍后重试"})
            except (ConnectionError, BrokenPipeError, OSError):
                pass
            self.close_connection = True
            return
        try:
            self._dispatch_inner(post)
        finally:
            self.server._slots.release()

    def _dispatch_inner(self, post):
        try:
            self.guard(post)
            url = urlsplit(self.path)
            if url.scheme or url.netloc or url.fragment:
                raise _InputError("请求路径不合法")
            if not post and url.path == "/" and not url.query:
                page = (
                    Path(__file__)
                    .with_name("workbench-editor.html")
                    .read_text(encoding="utf-8")
                )
                context = Path(__file__).with_name("context.js")
                if context.is_file():
                    page = page.replace(
                        "/*__UNIT_CONTEXT__*/", context.read_text(encoding="utf-8")
                    )
                return self.reply(
                    200, page.replace("__CSRF__", self.server.token), True
                )
            if not post and url.path == "/session" and not url.query:
                allowed, permitted = self.server.effective_permission()
                return self.reply(
                    200,
                    {
                        "service": "latex-writing-workbench",
                        "schema_version": 1,
                        "session_id": self.server.session_id,
                        "root": str(self.server.root),
                        "port": self.server.server_port,
                        "allow_open": self.server.allow_open,
                        "allow_write": allowed,
                        "write_books": sorted(permitted),
                        "texstudio": self.server.texstudio,
                    },
                )
            if not post and url.path == "/navigation" and not url.query:
                return self.reply(200, self.server.navigation())
            if not post and url.path == "/data" and not url.query:
                return self.reply(200, self.server.catalog())
            if post:
                if url.query:
                    raise _InputError("POST不接受query")
                if self.headers.get_all("Content-Type") != [
                    "application/json"
                ] or self.headers.get("Transfer-Encoding"):
                    raise _InputError("须为定长application/json")
                lengths = self.headers.get_all("Content-Length") or []
                if (
                    len(lengths) != 1
                    or len(lengths[0]) > 10
                    or not lengths[0].isascii()
                    or not lengths[0].isdigit()
                ):
                    raise _InputError("请求长度不合法或过长")
                length = int(lengths[0])
                if not 0 < length <= _LIMIT:
                    # 小幅超限先有限消费，避免Windows未读请求体导致RST吞
                    # 掉400；不解析或接受超限JSON。
                    if _LIMIT < length <= _LIMIT + 1024:
                        self.rfile.read(length)
                    raise _InputError("请求长度不合法或过长")
                raw = self.rfile.read(int(lengths[0]))
                if len(raw) != int(lengths[0]):
                    raise _InputError("请求不完整")
                try:
                    args = json.loads(raw)
                except (ValueError, UnicodeError) as exc:
                    raise _InputError("JSON无效") from exc
                if not isinstance(args, dict):
                    raise _InputError("JSON须为对象")
            else:
                query = parse_qs(url.query, keep_blank_values=True)
                if any(len(value) != 1 for value in query.values()):
                    raise _InputError("重复query")
                args = {k: value[0] for k, value in query.items()}
            if (
                not post
                and url.path in {"/unit-context", "/original-pdf", "/chapter-pdf"}
            ) or (post and url.path == "/chapter-preview"):
                import workbench_context

                return workbench_context.dispatch(self, url.path, args)
            if not post and url.path == "/changes":
                if set(args) not in ({"since"}, {"since", "force"}):
                    raise _InputError("字段缺失或多余")
                if "force" in args and args["force"] != "1":
                    raise _InputError("force只接受1，省略时使用短期缓存")
                return self.reply(
                    200, self.server.changes.read(args["since"], force="force" in args)
                )
            if not post and url.path == "/participation":
                if set(args) != {"book", "unit"}:
                    raise _InputError("字段缺失或多余")
                return self.reply(
                    200,
                    daily.participation(
                        self.server.store(args["book"], request_read=True), args["unit"]
                    ),
                )
            if not post and url.path == "/unit-tasks":
                if set(args) != {"book", "unit"}:
                    raise _InputError("字段缺失或多余")
                return self.reply(
                    200,
                    features.unit_tasks(
                        self.server.store(args["book"], request_read=True), args["unit"]
                    ),
                )
            if not post and url.path == "/api/pdfcontent":
                if set(args) != {"book", "offset", "stamp"}:
                    raise _InputError("字段缺失或多余")
                if self.headers.get("Sec-Fetch-Site") not in {
                    None,
                    "same-origin",
                    "none",
                }:
                    raise _Denied("须为同源读取")
                store = self.server.store(args["book"], request_read=True)
                return self.reply(
                    200, workbench_pdf.content(store, args["offset"], args["stamp"])
                )
            extra_reads = {
                "/aggregate": {"book"},
                "/stats": {"book"},
                "/issues": {"book"},
                "/report": {"book"},
                "/pdf": {"book"},
                "/pdfinfo": {"book"},
                "/pdfpage": {"book", "q"},
            }
            if not post and url.path in extra_reads:
                if set(args) != extra_reads[url.path]:
                    raise _InputError("字段缺失或多余")
                if url.path in {"/aggregate", "/stats", "/issues", "/report"}:
                    result = features.aggregate(self.server, args["book"])
                    if url.path == "/report":
                        payload = features.markdown(result).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/markdown; charset=utf-8")
                        self.send_header(
                            "Content-Disposition",
                            'attachment; filename="workbench-report.md"',
                        )
                        self.send_header("Content-Length", str(len(payload)))
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        self.wfile.write(payload)
                        self.close_connection = True
                        return
                else:
                    store = self.server.store(args["book"], request_read=True)
                    if url.path == "/pdf":
                        return workbench_pdf.serve(self, store)
                    result = (
                        workbench_pdf.locate(store, args["q"])
                        if url.path == "/pdfpage"
                        else workbench_pdf.info(store)
                    )
                return self.reply(200, result)
            if post and url.path == "/open":
                if set(args) not in (
                    {"book", "unit", "confirm"},
                    {"book", "unit", "confirm", "line", "path", "expected"},
                ):
                    raise _InputError("字段缺失或多余")
                if not self.server.allow_open:
                    raise _Denied(
                        "OS打开默认禁用；须显式启动--allow-open，此开关不授权TeX写入"
                    )
                store = self.server.store(args["book"], request_read=True)
                return self.reply(
                    200,
                    workbench_pdf.open_tex(
                        self.server,
                        store,
                        args["unit"],
                        args["confirm"],
                        args.get("line"),
                        args.get("path"),
                        args.get("expected"),
                    ),
                )
            if not post and url.path in {"/search", "/source"}:
                required = (
                    {"q", "book", "limit"}
                    if url.path == "/search"
                    else {"book", "unit", "line"}
                )
                if set(args) != required:
                    raise _InputError("字段缺失或多余")
                if url.path == "/search":
                    result = features.search(
                        self.server, args["q"], args["book"], args["limit"]
                    )
                else:
                    result = features.source(
                        self.server.store(args["book"], request_read=True),
                        args["unit"],
                        args["line"],
                    )
                return self.reply(200, result)
            schemas = {
                "/review": {"book", "unit"},
                "/runtime": {"book"},
                "/summary": {"book", "scope"},
                "/backups": {"book"},
                "/init": {"book", "confirm"},
                "/patch-review": {
                    "book",
                    "unit",
                    "patch",
                    "expected",
                    "expected_basis",
                },
                "/patch-runtime": {"book", "patch", "expected", "revision"},
                "/create-summaries": {"book", "confirm"},
                "/patch-summary": {
                    "book",
                    "scope",
                    "patch",
                    "expected",
                    "expected_basis",
                },
                "/restore": {"book", "backup_id", "expected", "confirm"},
            }
            reads = {"/review", "/runtime", "/summary", "/backups"}
            if url.path not in schemas or (url.path in reads) == post:
                return self.reply(404, {"error": "接口不存在"})
            optional_legacy = (
                {"expected_basis"}
                if post and url.path in {"/patch-review", "/patch-summary"}
                else set()
            )
            if set(args) not in (
                schemas[url.path],
                schemas[url.path] - optional_legacy,
            ):
                raise _InputError("字段缺失或多余")
            store = self.server.store(args["book"], request_read=not post)
            initialization = store.initialization()
            initialized = initialization == "ready"
            minimal = not post and not initialized
            ids = (
                store.registered_ids()
                if minimal and ("unit" in args or "scope" in args)
                else None
            )
            if not post and "unit" in args:
                if not isinstance(args["unit"], str):
                    raise _InputError("unit须为字符串")
                if minimal:
                    if args["unit"] not in ids:
                        raise _InputError("单位未登记")
                else:
                    store._unit(args["unit"])
            if (
                not post
                and "scope" in args
                and (
                    not isinstance(args["scope"], str)
                    or args["scope"]
                    not in store._scopes(ids if minimal else store._catalog())
                )
            ):
                raise _InputError("未知总结范围")
            if post:
                if (
                    not self.server.allow_write
                    or args["book"] not in self.server.write_books
                ):
                    raise _Denied("本书未授权写入")
                validator = getattr(self.server, "write_validator", None)
                if validator is not None:
                    try:
                        allowed, books = validator()
                        if not allowed or args["book"] not in books:
                            raise ValueError("保存许可已失效")
                    except (ValueError, OSError) as exc:
                        raise _Denied(f"保存许可核验失败：{exc}") from exc
                if "confirm" in args and args["confirm"] is not True:
                    raise _InputError("必须显式确认")
                if ("unit" in args and not isinstance(args["unit"], str)) or (
                    "scope" in args and not isinstance(args["scope"], str)
                ):
                    raise _InputError("unit和scope须为字符串")
                if "expected" in args and (
                    not isinstance(args["expected"], str)
                    or not HASH.fullmatch(args["expected"])
                ):
                    raise _InputError("expected须为完整SHA256")
                if optional_legacy and (
                    not isinstance(args.get("expected_basis"), str)
                    or not HASH.fullmatch(args["expected_basis"])
                ):
                    raise _InputError("expected_basis须为GET返回的完整basis_token")
                if "patch" in args and not isinstance(args["patch"], dict):
                    raise _InputError("patch须为对象")
                if "revision" in args and type(args["revision"]) is not int:
                    raise _InputError("revision须为整数")
                if url.path == "/init":
                    result = store.init()
                elif url.path == "/create-summaries":
                    result = store.create_summaries()
                elif url.path == "/patch-review":
                    result = store.patch_review(
                        args["unit"],
                        args["patch"],
                        args["expected"],
                        args["expected_basis"],
                    )
                elif url.path == "/patch-runtime":
                    result = store.patch_runtime(
                        args["patch"], args["expected"], args["revision"]
                    )
                elif url.path == "/patch-summary":
                    result = store.patch_summary(
                        args["scope"],
                        args["patch"],
                        args["expected"],
                        args["expected_basis"],
                    )
                else:
                    result = store.restore(args["backup_id"], args["expected"])
                self.server.index.invalidate(args["book"])
            elif url.path == "/review":
                result = store.read_review(args["unit"])
            elif not initialized:
                result = {"initialized": False, "initialization": initialization}
            elif url.path == "/runtime":
                result = store.read_runtime()
            elif url.path == "/summary":
                result = (
                    store.read_summary(args["scope"])
                    if store.path("Materials/workbench/summaries.md").is_file()
                    else {"missing": True}
                )
            else:
                result = store.list_backups()
            self.reply(200, result)
        except (ConnectionError, BrokenPipeError):
            # 页面关闭或取消请求后连接已断开，
            # 不再尝试向同一连接发送错误响应。
            self.close_connection = True
        except _Denied as exc:
            self.reply(403, {"error": str(exc)})
        except Conflict as exc:
            self.reply(409, {"error": str(exc)})
        except (_InputError, StoreError) as exc:
            # 替换后读回失败是持久化故障，而不是输入错误。
            self.reply(
                500 if "替换后核对失败" in str(exc) else 400, {"error": str(exc)}
            )
        except Exception:
            self.reply(
                500, {"error": "读取或持久化失败；勿视为保存成功，请重新读取核对"}
            )


def main():
    parser = argparse.ArgumentParser(
        description="独立本地工作台，默认只读；退出仅用CLI中断"
    )
    parser.add_argument("--root", required=True)
    parser.add_argument("--port", type=int, default=7656)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--allow-write", action="store_true")
    parser.add_argument("--write-book", action="append", default=[])
    parser.add_argument(
        "--allow-open",
        action="store_true",
        help="独立授权确认后调起TeXstudio，不授权TeX写入",
    )
    parser.add_argument("--texstudio", help="现有TeXstudio可执行文件的绝对路径")
    args = parser.parse_args()
    try:
        server = Server(
            args.root,
            args.port,
            args.allow_write,
            args.write_book,
            allow_open=args.allow_open,
            texstudio=args.texstudio,
        )
    except (ValueError, OSError) as exc:
        parser.exit(2, str(exc) + "\n")
    print(server.origin + "（默认只读或仅指定白名单；Ctrl+C退出）", flush=True)
    if not args.no_browser:
        webbrowser.open(server.origin)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
