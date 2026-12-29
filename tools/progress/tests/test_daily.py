"""日常调整隔离探针：不改真实书，不调用真实编辑器。"""

import concurrent.futures
import hashlib
import http.client
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

_WS = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_WS / "WorkingTools/tools/progress"))
import workbench_daily as daily
import workbench_features as features
import workbench_pdf as workbench_pdf
import workbench_readonly as workbench_readonly
import workbench_server as workbench_server
import workbench_store as workbench_store

_RUN = Path(tempfile.mkdtemp(prefix="workbench_daily_", dir=_WS / "outputs"))
_results = []


def _check(name, value):
    _results.append({"test": name, "passed": bool(value)})
    assert value, name


def _real_hashes():
    paths = [
        item
        for path in workbench_readonly.discover(_WS)
        for item in path.rglob("*")
        if item.is_file()
        and ".git" not in item.parts
        and (
            item.suffix in {".tex", ".md", ".json", ".pdf"}
            or item.name.startswith("progress_")
        )
    ]
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


_before = _real_hashes()
_real = workbench_readonly.scan(_WS)
_book = next(item for item in _real["books"] if item["name"] == "Algebraic_Topology")
_record = next(item for item in _book["units"] if "review_path" in item)
_units = [
    value
    for value in _book["units"]
    if value.get("review_path") == _record["review_path"]
]
_root = _RUN / "shelf"
_item = _root / "Book"
_item.mkdir(parents=True)
_files = {_record["binding_provenance"]["path"], _record["review_path"], "Source.md"}
for _unit in _units:
    _files.add(_unit["tex_path"])
    _files.update(
        _unit["materials_path"] + "/" + item
        for item in ("record.md", "body.md", "proof.md")
    )
for _name in _files:
    _page = _item / _name
    _page.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_WS / "Learning/LaTeXNotes" / _book["name"] / _name, _page)
(_item / _record["binding_provenance"]["path"]).write_text(
    "| 目编号 | TeX | 资料目录 |\n| --- | --- | --- |\n"
    + "".join(
        "| "
        + x["display_id"]
        + " | "
        + x["tex_path"]
        + " | "
        + x["materials_path"]
        + " |\n"
        for x in _units
    ),
    encoding="utf-8",
    newline="\n",
)
_store = workbench_store.BookStore(_root, "Book")
_store.init()
_uid = _record["id"]
_target = _record["tex_path"]
main = _item / "main.tex"


def _put(text):
    main.write_text(text, encoding="utf-8", newline="\n")


def _part(text):
    _put(text)
    return daily.participation(_store, _uid)


_check("主动输入已见", _part("\\input{" + _target + "}")["status"] == "seen")
_check("注释输入未见", _part("%\\input{" + _target + "}")["status"] == "unseen")
(_item / "nest.tex").write_text("\\input{" + _target + "}", encoding="utf-8")
_check(
    "递归输入已见", _part("\\input{nest}")["chain"] == ["main.tex", "nest.tex", _target]
)
_check(
    "条件分支未知", _part("\\iftrue\\input{" + _target + "}\\fi")["status"] == "unknown"
)
_check(
    "includeonly排除",
    _part("\\includeonly{other}\\include{" + _target.removesuffix(".tex") + "}")[
        "status"
    ]
    == "unseen",
)
_check(
    "includeonly包含",
    _part(
        "\\includeonly{" + _target.removesuffix(".tex") + "}\\include{" + _target + "}"
    )["status"]
    == "seen",
)
_check("宏目标未知", _part("\\input{\\target}")["status"] == "unknown")
_check("缺目标未知", _part("\\input{missing}")["status"] == "unknown")
_check("环未知", _part("\\input{main}")["status"] == "unknown")
_check("越界未知", _part("\\input{../outside}")["status"] == "unknown")
_put("\\input{" + _target + "}")
(_item / "main.pdf").write_bytes(b"%PDF-fixture")
os.utime(_item / "main.pdf", (1, 1))
_check("PDF过期检测", daily.participation(_store, _uid)["pdf_may_be_stale"])
_changes = daily.Changes(_root, workbench_readonly.discover, ttl=300)
_first = _changes.read()
_versions = {x["name"]: x["version"] for x in _first["books"]}
with patch.object(Path, "read_bytes", side_effect=AssertionError("变化检测不应读内容")):
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as _pool:
        list(_pool.map(lambda _: _changes.read(json.dumps(_versions)), range(16)))
_check("TTL合并仅一次扫描且不读内容", _changes.scans == 1)
_new = _item / "new.tex"
_new.write_text("new", encoding="utf-8")
_changes.deadline = 0
_added = _changes.read(json.dumps(_versions))["books"][0]
_check("新增文件检测", "new.tex" in _added["added"])
_new.write_text("modified long", encoding="utf-8")
_changes.deadline = 0
_modified = _changes.read(json.dumps({"Book": _added["version"]}))["books"][0]
_check("修改文件检测", "new.tex" in _modified["modified"])
_new.unlink()
_changes.deadline = 0
_check(
    "删除文件检测",
    "new.tex"
    in _changes.read(json.dumps({"Book": _modified["version"]}))["books"][0]["deleted"],
)
# A/B：原实现与新实现的搜索结果及审核读值不变。
_old_path = _RUN / "old_features.py"
_old_path.write_bytes(
    (_WS / "WorkingTools/tools/progress/workbench_features.py").read_bytes()
)
_spec = importlib.util.spec_from_file_location("old_features", _old_path)
_old = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_old)
_server = workbench_server.Server(_root, 0, True, ["Book"])
_check(
    "A/B搜索结果一致",
    _old.search(_server, "TODO", "Book") == features.search(_server, "TODO", "Book"),
)
_check("默认打开拒绝", not _server.allow_open)
with patch.object(workbench_pdf.subprocess, "Popen") as _spawn:
    try:
        workbench_pdf.open_tex(_server, _store, _uid, True)
        _check("直接调用未授权拒绝", False)
    except workbench_store.StoreError:
        _check("直接调用未授权拒绝", not _spawn.called)
_server.allow_open = True
with patch.object(workbench_pdf, "executable", return_value="mock.exe"), patch.object(
    workbench_pdf.subprocess, "Popen"
) as _spawn:
    _expected = hashlib.sha256(_store.path(_target).read_bytes()).hexdigest()
    workbench_pdf.open_tex(_server, _store, _uid, True, 1, _target, _expected)
    _check(
        "搜索命中使用文档行参数",
        _spawn.call_args.args[0]
        == ["mock.exe", "--line", "1", str(_store.path(_target))],
    )
    for _bad in ["../main.tex", "main.tex", "C:/outside.tex"]:
        try:
            workbench_pdf.open_tex(_server, _store, _uid, True, 1, _bad, _expected)
            _check("错误目标拒绝" + _bad, False)
        except workbench_store.StoreError:
            _check("错误目标拒绝" + _bad, True)
_server.allow_open = False
_thread = threading.Thread(target=_server.serve_forever, daemon=True)
_thread.start()


def _api(path, args=None):
    conn = http.client.HTTPConnection("127.0.0.1", _server.server_port, timeout=10)
    if args is None:
        conn.request("GET", path)
    else:
        conn.request(
            "POST",
            path,
            json.dumps(args),
            {
                "Content-Type": "application/json",
                "Origin": _server.origin,
                "X-Workbench-CSRF": _server.token,
            },
        )
    response = conn.getresponse()
    data = response.read()
    conn.close()
    return response.status, json.loads(data)


try:
    _check(
        "API session身份", _api("/session")[1]["service"] == "latex-writing-workbench"
    )
    _check("API变化", _api("/changes?since=%7B%7D")[0] == 200)
    _check(
        "API未授权打开403",
        _api("/open", {"book": "Book", "unit": _uid, "confirm": True})[0] == 403,
    )
    _check("API越界书拒绝", _api("/participation?book=..&unit=x")[0] == 400)
    _ui = subprocess.run(
        [
            os.environ.get("NODE_BINARY", shutil.which("node") or "node"),
            str(Path(__file__).with_name("ui-daily.cjs")),
            _server.origin,
            _uid,
            str(_RUN),
        ],
        env=os.environ,
        capture_output=True,
        text=True,
    )
    (_RUN / "ui.log").write_text(_ui.stdout + _ui.stderr, encoding="utf-8")
    _check("jsdom日常交互", _ui.returncode == 0)
finally:
    _server.shutdown()
    _thread.join(10)
    _server.server_close()
_check("真实八书hash保护", _before == _real_hashes())
(_RUN / "evidence.json").write_text(
    json.dumps(
        {"results": _results, "real_hash_count": len(_before), "run": str(_RUN)},
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)
print(json.dumps({"passed": len(_results), "run": str(_RUN)}, ensure_ascii=False))
