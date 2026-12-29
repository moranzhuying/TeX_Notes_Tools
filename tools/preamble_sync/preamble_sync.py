"""校验并同步 Math-Note 导言区与十一本笔记仓库。"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app_paths

SOURCE = Path("Learning/LaTeXTemplate/Math-Note/preamble")
_NOTES = (
    "Algebra",
    "Algebraic_Topology",
    "Commutative_Algebra",
    "Differential_and_Analytic_Manifolds",
    "Functions_of_a_Real_Variable",
    "General_Topology",
    "Integral_Theory",
    "Lie_Groups_and_Lie_Algebras",
    "Set_Theory",
    "Spectral_Theory",
    "Topological_Vector_Space",
)
TARGETS = tuple(Path("Learning/LaTeXNotes") / note / "preamble" for note in _NOTES)
BACKUP_ROOT = Path(".workbuddy/backup/preamble-sync")
_SCHEMA = 1


class Conflict(Exception):
    """出现预期外的路径、文件状态或确认结果。"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")


def _reject_redirect(path, info):
    windows_reparse = (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )
    if stat.S_ISLNK(info.st_mode) or windows_reparse:
        raise Conflict(f"样式路径不能是符号链接或重解析点：{path}")


def _safe_path(root, relative):
    """要求路径各段都在所选工作区内且为普通路径。"""
    path = root
    for name in relative.parts:
        path = path / name
        try:
            _reject_redirect(path, path.lstat())
        except FileNotFoundError:
            pass
    return path


def _read_file(path):
    info = path.lstat()
    _reject_redirect(path, info)
    if not stat.S_ISREG(info.st_mode):
        raise Conflict(f"样式不是普通文件：{path}")
    if info.st_nlink > 1:
        raise Conflict(f"样式存在硬链接：{path}")
    return path.read_bytes()


def _inventory(directory):
    """读取整棵普通文件树，按相对 POSIX 路径建索引。"""
    _reject_redirect(directory, directory.lstat())
    if not directory.is_dir():
        raise Conflict(f"样式路径不是目录：{directory}")
    files = {}
    seen = set()

    def visit(folder):
        for path in sorted(folder.iterdir()):
            info = path.lstat()
            _reject_redirect(path, info)
            name = path.relative_to(directory).as_posix()
            if name.casefold() in seen or "\\" in name or ":" in name:
                raise Conflict(f"样式路径无法在不同系统中安全区分：{path}")
            seen.add(name.casefold())
            if stat.S_ISDIR(info.st_mode):
                visit(path)
            else:
                files[name] = _read_file(path)

    visit(directory)
    if not files:
        raise Conflict(f"样式目录没有文件：{directory}")
    return files


def _hashes(files):
    return {name: digest(data) for name, data in sorted(files.items())}


def _validate_source(files):
    for name, data in files.items():
        if name.endswith((".tex", ".sty")):
            if data.startswith(b"\xef\xbb\xbf") or b"\r" in data:
                raise Conflict(f"样式必须使用 UTF-8 无 BOM 和 LF：{name}")
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as error:
                raise Conflict(f"样式不是 UTF-8：{name}") from error


def _read_targets(root):
    return {target: _inventory(_safe_path(root, target)) for target in TARGETS}


def _differences(expected, actual):
    return sorted(
        name
        for name in expected.keys() | actual.keys()
        if expected.get(name) != actual.get(name)
    )


def baseline(root, manifest, from_directory=None):
    reference = (
        from_directory if from_directory is not None else _safe_path(root, SOURCE)
    )
    source_hashes = _hashes(_inventory(reference))
    notes = _read_targets(root)
    drift = [
        f"{target.as_posix()}/{name}"
        for target, files in notes.items()
        for name in _differences(source_hashes, _hashes(files))
    ]
    if drift:
        raise Conflict("无法登记基线，以下文件与基准树不同：\n" + "\n".join(drift))
    with manifest.open("xb") as stream:
        stream.write(json_bytes({"schema": _SCHEMA, "files": source_hashes}))
    print(f"已登记 12 份样式同源的基线：{manifest}")


def _read_baseline(manifest):
    document = json.loads(manifest.read_text(encoding="utf-8"))
    if (
        not isinstance(document, dict)
        or type(document.get("schema")) is not int
        or document["schema"] != _SCHEMA
    ):
        raise Conflict(f"未知基线格式：{manifest}")
    files = document.get("files")
    if not isinstance(files, dict) or not files:
        raise Conflict(f"基线没有文件：{manifest}")
    for name, value in files.items():
        path = PurePosixPath(name)
        if (
            not name
            or path.is_absolute()
            or path.as_posix() != name
            or any(part in {".", ".."} for part in path.parts)
            or "\\" in name
            or ":" in name
            or not isinstance(value, str)
            or not re.fullmatch("[0-9a-f]{64}", value)
        ):
            raise Conflict(f"基线含有无效的相对路径或摘要：{name}")
    if len({name.casefold() for name in files}) != len(files):
        raise Conflict("基线含有仅大小写不同的重复路径。")
    return files


def _check(root):
    source = _hashes(_inventory(_safe_path(root, SOURCE)))
    notes = _read_targets(root)
    drift = [
        f"{target.as_posix()}/{name}"
        for target, files in notes.items()
        for name in _differences(source, _hashes(files))
    ]
    if drift:
        raise Conflict("以下文件和当前 Math-Note 样式不同：\n" + "\n".join(drift))
    print(f"样式一致：1 份 Math-Note、{len(TARGETS)} 本笔记，各 {len(source)} 个文件。")


def make_plan(root, manifest):
    base = _read_baseline(manifest)
    source_files = _inventory(_safe_path(root, SOURCE))
    _validate_source(source_files)
    source = _hashes(source_files)
    removed = base.keys() - source.keys()
    if removed:
        raise Conflict(
            "模板删除或移动了基线文件，需先人工处理这些路径：\n"
            + "\n".join(sorted(removed))
        )

    notes = _read_targets(root)
    edits = []
    drift = []
    for target, files in notes.items():
        current = _hashes(files)
        for name in sorted(current.keys() | source.keys()):
            before, after = current.get(name), source.get(name)
            relative = target / name
            if name not in source or (before != after and before != base.get(name)):
                drift.append(relative.as_posix())
            elif before != after:
                path = _safe_path(root, relative)
                if before is None and path.exists():
                    drift.append(relative.as_posix())
                    continue
                edits.append(
                    {
                        "path": relative.as_posix(),
                        "component": name,
                        "before": before,
                        "after": after,
                    }
                )
    if drift:
        raise Conflict("检测到超出基线或当前模板的变更，未同步：\n" + "\n".join(drift))
    return {
        "schema": _SCHEMA,
        "workspace": root.as_posix(),
        "baseline": base,
        "source": source,
        "edits": edits,
    }, source_files


def _show(plan):
    for change in plan["edits"]:
        action = "新增" if change["before"] is None else "替换"
        print(f"{action} {change['path']}")
    token = digest(json_bytes(plan))
    print(f"变更文件数：{len(plan['edits'])}\n计划 SHA256: {token}")
    return token


@contextmanager
def _lock(directory):
    """串行化同一工作区内的应用操作。"""
    lock_path = _safe_path(directory, Path("apply.lock"))
    with lock_path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise Conflict("另一个样式同步正在运行。") from error
        yield


def replace_file(path, contents, staging):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix="component-", suffix=".pending", dir=staging, delete=False
    ) as stream:
        stream.write(contents)
        stream.flush()
        os.fsync(stream.fileno())
        temporary = Path(stream.name)
    os.replace(temporary, path)


def apply(root, manifest, expect):
    plan, payload = make_plan(root, manifest)
    if _show(plan) != expect:
        raise Conflict("计划 SHA256 不匹配，请重新预览。")
    if not plan["edits"]:
        print("样式已一致。")
        return

    backups = _safe_path(root, BACKUP_ROOT)
    backups.mkdir(parents=True, exist_ok=True)
    with _lock(backups):
        if make_plan(root, manifest)[0] != plan:
            raise Conflict("计划在取得写入锁之前发生变化，请重新预览。")
        archive = Path(tempfile.mkdtemp(prefix="transaction-", dir=backups))
        print(f"同步备份：{archive}", flush=True)
        (archive / "plan.json").write_bytes(json_bytes(plan))
        for edit in plan["edits"]:
            if edit["before"] is None:
                continue
            relative = Path(edit["path"])
            previous = _read_file(_safe_path(root, relative))
            if digest(previous) != edit["before"]:
                raise Conflict(f"文件在备份时发生变化：{relative}")
            destination = archive / "before" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(previous)
            if digest(destination.read_bytes()) != edit["before"]:
                raise Conflict(f"备份字节核验失败：{destination}")
        if make_plan(root, manifest)[0] != plan:
            raise Conflict("文件在备份期间发生变化，未写入任何样式。")
        staging = archive / "staging"
        staging.mkdir()
        with (archive / "applied.jsonl").open(
            "x", encoding="utf-8", newline=""
        ) as journal:
            for edit in plan["edits"]:
                relative = Path(edit["path"])
                path = _safe_path(root, relative)
                before = digest(_read_file(path)) if path.exists() else None
                if before != edit["before"]:
                    raise Conflict(f"文件在同步期间发生变化：{path}")
                replace_file(path, payload[edit["component"]], staging)
                if digest(_read_file(path)) != edit["after"]:
                    raise Conflict(f"写入后核验失败：{path}")
                journal.write(json.dumps(edit, ensure_ascii=False) + "\n")
                journal.flush()
        _check(root)
        (archive / "complete").write_bytes(b"ok\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="包含模板和十一笔记的工作区")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("check", help="只读核对 12 份样式")
    base = commands.add_parser("baseline", help="登记当前或历史同源树的摘要")
    base.add_argument("--manifest", type=Path, required=True)
    base.add_argument("--from-directory", type=Path, help="保存的旧模板 preamble 目录")
    for command in ("plan", "apply"):
        subparser = commands.add_parser(command)
        subparser.add_argument("--manifest", type=Path, required=True)
        if command == "apply":
            subparser.add_argument("--expect", required=True, metavar="SHA256")
    args = parser.parse_args(argv)
    root = (args.root or app_paths.workspace()).resolve()
    try:
        match args.command:
            case None | "check":
                _check(root)
            case "baseline":
                baseline(root, args.manifest, args.from_directory)
            case "plan":
                _show(make_plan(root, args.manifest)[0])
                print("预览完成，未写入。")
            case "apply":
                apply(root, args.manifest, args.expect)
    except (Conflict, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
