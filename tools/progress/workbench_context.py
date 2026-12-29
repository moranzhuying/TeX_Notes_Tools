"""解析已登记单元的本地源文件与预览，不修改所属书籍。"""

import secrets
import sys
import threading
from pathlib import Path

import workbench_daily as daily
import workbench_pdf as workbench_pdf
from workbench_store import Conflict, StoreError, digest

_TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_TOOLS))
try:
    from build_single import build_single as chapter
    from materials_check import materials_check as materials
except ImportError:
    # 独立的 progress 副本没有同级的构建或资料工具。
    chapter = materials = None

_BUILD_LOCK = threading.Lock()


def _original(store, unit):
    record = store.path(unit["record"])
    name = materials.field(record, "来源PDF")
    pages = materials.field(record, "PDF 页序号")
    printed = materials.field(record, "印刷页码")
    page = materials.parse_span(pages)[1]
    result = dict(source=name, pages=pages, printed=printed, page=page, available=False)
    base = materials.default_ebook(chapter.ROOT).resolve()
    raw = Path(name)
    if (
        not name
        or raw.is_absolute()
        or ".." in raw.parts
        or raw.suffix.lower() != ".pdf"
        or not page
        or store.root != (chapter.ROOT / "Learning/LaTeXNotes").resolve()
    ):
        return result, None
    target = (base / raw).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        return result, None
    result["available"] = True
    return result, target


def resolve(store, uid):
    unit = store._unit(uid)
    if not chapter:
        return (
            {
                "chapter": None,
                "reason": "独立工作台未附带编译或素材模块",
                "source": {"images": 0, "materials": str(store.path(unit["material"]))},
            },
            [],
            None,
        )
    source, _ = _original(store, unit)
    folder = store.path(unit["material"])
    source["images"] = len(list(store.path(unit["material"] + "/images").glob("*.png")))
    source["materials"] = str(folder)
    entry = store.path("main.tex")
    raw = entry.read_bytes() if entry.is_file() else b""
    try:
        preamble, chapters = chapter.parse_main(raw.decode("utf-8-sig"))
    except SystemExit:
        preamble, chapters = [], []
    pieces = Path(unit["tex"]).parts
    options = [
        item
        for item in chapters
        if len(pieces) > 2 and pieces[:2] == ("Content", item["dir"])
    ]
    target = options[0] if len(options) == 1 else None
    result = dict(
        source=source,
        chapter=target and target["dir"],
        tex=unit["tex"],
        basis=digest(
            raw
            + b"\0"
            + unit["tex"].encode()
            + b"\0"
            + store.path(unit["tex"]).read_bytes()
        ),
        reason="" if target else "主文件中没有唯一匹配的活动章入口，未改动接入清单。",
    )
    return result, preamble, target


def _preview(server, store, args):
    if not chapter:
        raise StoreError("未安装章节构建工具")
    if (
        args["confirm"] is not True
        or store.root != (chapter.ROOT / "Learning/LaTeXNotes").resolve()
    ):
        raise StoreError("只允许确认后为已配置工作区生成临时预览")
    if not _BUILD_LOCK.acquire(blocking=False):
        raise Conflict("另一个章节正在编译")
    try:
        info, preamble, target = resolve(store, args["unit"])
        if not target:
            raise StoreError(info["reason"] or "主文件中没有唯一匹配的活动章入口。")
        if info["basis"] != args["basis"]:
            raise Conflict("正文或章入口已变化，请刷新")
        chain = daily.participation(store, args["unit"])
        result = chapter.build(store.book, preamble, target)
        result["chain_seen"] = chain["static_chain_seen"]
        if result["status"] == "passed":
            active = server.store(args["book"], request_read=True)
            if resolve(active, args["unit"])[0]["basis"] != info["basis"]:
                raise Conflict("编译期间正文或章入口发生变化，请重新生成")
            out = Path(result["directory"])
            recorder = out / "main.fls"
            inputs = (
                recorder.read_text(encoding="utf-8", errors="replace").splitlines()
                if recorder.is_file()
                else []
            )
            wanted = store.path(info["tex"])
            result["included"] = any(
                (store.book / line[6:]).resolve() == wanted
                for line in inputs
                if line.startswith("INPUT ") and line.endswith(".tex")
            )
            key = secrets.token_hex(16)
            if len(server.previews) >= 24:
                server.previews.pop(next(iter(server.previews)))
            server.previews[key] = (store.book.name, args["unit"], out / "main.pdf")
            result["preview"] = key
        return result
    finally:
        _BUILD_LOCK.release()


def dispatch(handler, path, args):
    required = {"book", "unit"}
    if path == "/chapter-preview":
        required.update({"confirm", "basis"})
    if path == "/chapter-pdf":
        required.add("preview")
    if set(args) != required or not isinstance(args["unit"], str):
        raise StoreError("写作单元参数不完整")
    store = handler.server.store(args["book"], request_read=True)
    if path == "/chapter-preview":
        return handler.reply(200, _preview(handler.server, store, args))
    if path == "/unit-context":
        return handler.reply(200, resolve(store, args["unit"])[0])
    if path == "/original-pdf":
        if not materials:
            raise StoreError("未安装素材工具")
        _, target = _original(store, store._unit(args["unit"]))
        if target is None:
            raise StoreError("原书或页码未登记，请查看素材目录")
    else:
        item = handler.server.previews.get(args["preview"])
        if not item or item[:2] != (args["book"], args["unit"]):
            raise StoreError("章节预览已失效")
        target = item[2]
        if target.resolve() != target or not target.is_file():
            raise StoreError("构建产物不可用")
    return workbench_pdf.serve_path(handler, target)
