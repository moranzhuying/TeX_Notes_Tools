"""按需工作台功能；只读登记源码，不导入旧服务或私有旧标记。"""

import hashlib
import re
from collections import Counter
from datetime import datetime, timezone

import workbench_readonly as workbench_readonly
from workbench_store import StoreError


def terms(value):
    if not isinstance(value, str) or len(value) > 512 or "\x00" in value:
        raise StoreError("搜索须为不超过512字符的字符串")
    words = list(dict.fromkeys(value.lower().split()))
    if not words or len(words) > 16 or any(len(word) > 128 for word in words):
        raise StoreError("须为1至16个非空词，每词至多128字符")
    return words


def _registered(store):
    # navigation拒绝多登记入口、重复绑定和越界；不调用全量审计或旧JSON。
    return store.navigation()["units"]


def _tex_unit(store, uid):
    if not isinstance(uid, str):
        raise StoreError("unit须为字符串")
    matches = [item for item in _registered(store) if item["id"] == uid]
    if len(matches) != 1:
        raise StoreError("单位未登记")
    unit = matches[0]
    path = store.path(unit["tex_path"])
    if path.suffix.lower() != ".tex" or not path.is_file():
        raise StoreError("仅允许登记TeX文件")
    return unit, path


def _search_book(server, name):
    """构建单册搜索文本缓存：登记单元、原文、小写文本与摘要。"""
    store = server.store(name, request_read=True)
    units = _registered(store)
    prepared = []
    diagnostics = []
    for unit in units:
        path = store.path(unit["tex_path"])
        if path.suffix.lower() != ".tex":
            raise StoreError("登记文件不是TeX")
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8-sig")
        except (OSError, UnicodeError) as exc:
            diagnostics.append(
                {"book": name, "unit": unit["id"], "error": str(exc)}
            )
            continue
        prepared.append(
            {
                "unit": unit["id"],
                "title": unit["title"],
                "path": unit["tex_path"],
                "sha256": hashlib.sha256(raw).hexdigest(),
                "text": text,
                "lower": text.lower(),
            }
        )
    return {"book": name, "units": prepared, "diagnostics": diagnostics}


def search(server, query, book="", limit="100"):
    words = terms(query)
    if (
        not isinstance(limit, str)
        or len(limit) > 3
        or not limit.isascii()
        or not limit.isdigit()
        or not 1 <= int(limit) <= 300
    ):
        raise StoreError("搜索上限须为1至300")
    if not isinstance(book, str):
        raise StoreError("book须为字符串")
    from workbench_readonly import discover

    diagnostics = []
    names = (
        [book] if book else [item.name for item in discover(server.root, diagnostics)]
    )
    total = 0
    results = []
    index = getattr(server, "index", None)
    snapshot = index.snapshot() if index is not None else None

    def build(name):
        return _search_book(server, name)

    for name in names:
        try:
            if index is not None:
                payload = index.cached_book("search", name, build, snapshot)
            else:
                payload = _search_book(server, name)
        except (StoreError, OSError, UnicodeError) as exc:
            if book:
                raise
            diagnostics.append({"book": name, "error": str(exc)})
            continue
        diagnostics.extend(payload["diagnostics"])
        for item in payload["units"]:
            if not all(word in item["lower"] for word in words):
                continue
            total += 1
            if len(results) >= int(limit):
                continue
            hits = []
            for number, line in enumerate(item["text"].splitlines(), 1):
                low = line.lower()
                offsets = [low.find(word) for word in words if word in low]
                if offsets:
                    start = max(0, min(offsets) - 100)
                    hits.append(
                        {
                            "line": number,
                            "text": line[start : start + 400],
                            "column": start + 1,
                        }
                    )
                    if len(hits) == 6:
                        break
            results.append(
                {
                    "book": name,
                    "unit": item["unit"],
                    "title": item["title"],
                    "path": item["path"],
                    "sha256": item["sha256"],
                    "hits": hits,
                }
            )
    return {
        "terms": words,
        "total": total,
        "results": results,
        "truncated": total > len(results),
        "conflicts": diagnostics,
        "scope": "已登记TeX实时读取；同文件AND可不同行；不代表审核",
    }

def source(store, uid, line):
    if (
        not isinstance(line, str)
        or len(line) > 9
        or not line.isascii()
        or not line.isdigit()
    ):
        raise StoreError("line须为正整数")
    unit, path = _tex_unit(store, uid)
    raw = path.read_bytes()
    snapshot = hashlib.sha256(raw).hexdigest()
    lines = raw.decode("utf-8-sig").splitlines()
    number = int(line)
    if not 1 <= number <= len(lines):
        raise StoreError("源码行号越界")
    lo, hi = max(0, number - 15), min(len(lines), number + 14)
    return {
        "book": store.book.name,
        "unit": uid,
        "path": unit["tex_path"],
        "total_lines": len(lines),
        "line": number,
        "readonly": True,
        "sha256": snapshot,
        "lines": [{"n": i + 1, "text": lines[i]} for i in range(lo, hi)],
    }


def _stage_counts(rows, stage):
    states = Counter(row["states"].get(stage, "未登记") for row in rows)
    applicable = [row for row in rows if row["states"].get(stage) != "不适用"]
    done = "本轮通过" if stage == "math" else "本轮完成"
    return {
        "total": len(rows),
        "applicable": len(applicable),
        "states": dict(states),
        "declared_done": states[done],
        "verified_done": sum(
            record["states"].get(stage) == done
            and record["basis"].get(stage) == "current"
            for record in applicable
        ),
        "missing_basis": sum(
            record["basis"].get(stage) == "missing" for record in applicable
        ),
        "stale": sum(record["basis"].get(stage) == "stale" for record in applicable),
    }


def _source_todos(text):
    from workbench_tex import strip_comment

    for number, line in enumerate(text.splitlines(), 1):
        start = len(strip_comment(line))
        if start != len(line):
            match = re.search(r"\bTODO\b\s*[:：]?\s*(.*)", line[start:], re.I)
            if match:
                yield number, match[1] or "未编号TODO"


def unit_tasks(store, uid):
    from workbench_daily import registered_tex

    unit, path = registered_tex(store, uid)
    material = "Materials/" + unit["id"]
    todos = [
        {"line": line, "text": text}
        for line, text in _source_todos(path.read_text(encoding="utf-8-sig"))
    ]
    try:
        review = store.read_review(uid)
    except (StoreError, OSError, UnicodeError) as exc:
        review = {"error": str(exc)}
    row = review.get("row", {})
    proof = material + "/proof.md"
    record = material + "/record.md"
    return {
        "book": store.book.name,
        "unit": uid,
        "tex_path": unit["tex_path"],
        "todos": todos,
        "proof": {
            "path": proof,
            "exists": store.path(proof).is_file(),
            "state": row.get(workbench_readonly.STAGES["proof"], "未登记"),
        },
        "record": {"path": record, "exists": store.path(record).is_file()},
        "review": {
            "states": {
                stage: row.get(label, "未登记")
                for stage, label in workbench_readonly.STAGES.items()
                if stage != "summary"
            },
            "basis_status": review.get("basis_status", {}),
            "issues": row.get("疑点", ""),
            "conclusion": row.get("结论", ""),
            "error": review.get("error"),
            "independent_review": "须查独立复核记录，本面板不判定",
        },
    }


def aggregate_book(store):
    nav = store.navigation()
    initialized = nav["initialized"]
    units = store._catalog()
    hashes = {}
    issues, rows, conflicts = [], [], list(nav["conflicts"])

    def issue(uid, origin, text, path, line=None, stage=None):
        rid = re.search(r"\bR\d+\b", text)
        issues.append(
            {
                "book": store.book.name,
                "unit": uid,
                "origin": origin,
                "text": text,
                "id": rid[0] if rid else None,
                "key": store.book.name
                + ":"
                + (rid[0] if rid else uid + ":" + origin + ":" + str(line)),
                "path": path,
                "line": line,
                "stage": stage,
            }
        )

    for uid, unit in units.items():
        states = dict.fromkeys(list(workbench_readonly.STAGES)[:4], "未登记")
        evidence = dict.fromkeys(states, "missing")
        try:
            page, text, number, _, _, row = store._review(unit)
            states = {
                k: row.get(workbench_readonly.STAGES[k], "未登记") for k in states
            }
            markers = store._markers(text) if initialized else {}
            current = (
                store._basis([unit], hashes)
                if any((uid, stage) in markers for stage in states)
                else None
            )
            for stage in states:
                saved = markers.get((uid, stage))
                if saved and saved[1].get("basis") is not None:
                    evidence[stage] = (
                        "current" if saved[1]["basis"] == current else "stale"
                    )
            doubt = row.get("疑点", "").strip()
            if doubt not in {"", "无", "无疑点", "未检查", "未登记", "已解决"}:
                issue(
                    uid,
                    "review疑点",
                    doubt,
                    page.relative_to(store.book).as_posix(),
                    number + 1,
                )
            for stage, value in states.items():
                if value in {"待补", "待修订", "有疑点"}:
                    issue(
                        uid,
                        "阶段状态",
                        workbench_readonly.STAGES[stage] + "：" + value,
                        page.relative_to(store.book).as_posix(),
                        number + 1,
                        stage,
                    )
        except (StoreError, OSError, UnicodeError) as exc:
            if not any(
                item.get("unit_id") == uid and item.get("error") == str(exc)
                for item in conflicts
            ):
                conflicts.append({"unit_id": uid, "error": str(exc)})
        rows.append({"unit": uid, "states": states, "basis": evidence})
        path = store.path(unit["tex"])
        for number, todo in _source_todos(path.read_text(encoding="utf-8-sig")):
            issue(uid, "源码TODO", todo, unit["tex"], number)
    summary_rows = []
    summary_path = store.path("Materials/workbench/summaries.md")
    if summary_path.is_file():
        text = summary_path.read_bytes().decode("utf-8")
        try:
            markers = store._markers(text) if initialized else {}
        except StoreError as exc:
            markers = {}
            conflicts.append({"code": "summary_markers_invalid", "error": str(exc)})
        by_scope = {}
        allowed = store._scopes(units)
        for number, line in enumerate(text.splitlines(), 1):
            cells = [entry.strip() for entry in line.split("|")[1:-1]]
            if len(cells) != 3 or cells[0] not in allowed:
                continue
            scope, state, _ = cells
            by_scope.setdefault(scope, []).append((number, state))
        for scope, matches in by_scope.items():
            if len(matches) != 1:
                conflicts.append(
                    {
                        "code": "summary_scope_duplicate",
                        "unit_id": scope,
                        "lines": [line for line, _ in matches],
                        "error": "总结范围重复",
                    }
                )
                continue
            number, state = matches[0]
            saved = markers.get((scope, "summary"))
            ev = "missing"
            if saved and saved[1].get("basis") is not None:
                try:
                    current = store._basis(
                        [
                            entry
                            for uid, entry in units.items()
                            if uid == scope or uid.startswith(scope + "/")
                        ],
                        hashes,
                    )
                except (StoreError, OSError) as exc:
                    conflicts.append(
                        {
                            "code": "summary_basis_unavailable",
                            "unit_id": scope,
                            "error": str(exc),
                        }
                    )
                else:
                    ev = "current" if saved[1]["basis"] == current else "stale"
            summary_rows.append(
                {"unit": scope, "states": {"summary": state}, "basis": {"summary": ev}}
            )
            if state in {"待补", "待修订"}:
                issue(
                    scope,
                    "总结状态",
                    "总结导引：" + state,
                    "Materials/workbench/summaries.md",
                    number,
                    stage="summary",
                )
    runtime = store.read_runtime()["data"] if initialized else {}
    groups = {}
    for item in issues:
        if item["origin"] == "源码TODO" and item["id"]:
            groups.setdefault(item["id"], []).append(item)
    for rid, refs in groups.items():
        if len({ref["text"] for ref in refs}) > 1:
            conflicts.append(
                {"code": "todo_number_conflict", "book": store.book.name, "id": rid}
            )
    return {
        "book": store.book.name,
        "units": len(units),
        "initialized": initialized,
        "registration_status": nav["registration_status"],
        "initialization": nav["initialization"],
        "stages": {
            k: _stage_counts(rows, k) for k in list(workbench_readonly.STAGES)[:4]
        },
        "summary": {
            level: _stage_counts(
                [
                    summary_row
                    for summary_row in summary_rows
                    if ("/" in summary_row["unit"]) == (level == "section")
                ],
                "summary",
            )
            for level in ("chapter", "section")
        },
        "summary_scopes": [summary_row["unit"] for summary_row in summary_rows],
        "issues": issues,
        "conflicts": conflicts,
        "runtime": {
            "plan": runtime.get("plan", []),
            "current": {
                k: runtime.get("current_" + k) for k in ("body", "proof", "summary")
            },
        },
        "plan_scope": "主动计划独立展示，不作为欠账；阶段分母为全书登记目/直接节正文及附录单位",
        "summary_scope": "仅已有summaries登记scope；章和§分表不合成分母，避免嵌套重复覆盖；不读取review逐目总结",
    }


def aggregate(server, book):
    if not isinstance(book, str):
        raise StoreError("book须为字符串，空字符串代表全书架")
    conflicts, books = [], []
    names = (
        [book]
        if book
        else [path.name for path in workbench_readonly.discover(server.root, conflicts)]
    )
    index = getattr(server, "index", None)
    snapshot = index.snapshot() if index is not None else None

    def build(name):
        return aggregate_book(server.store(name, request_read=True))

    for name in names:
        try:
            if index is not None:
                payload = index.cached_book("aggregate", name, build, snapshot)
            else:
                payload = build(name)
            books.append(payload)
        except (StoreError, OSError, UnicodeError) as exc:
            if book:
                raise
            conflicts.append({"book": name, "error": str(exc)})
    return {
        "books": books,
        "conflicts": conflicts,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "privacy": "旧legacy备注和原始全文不读取、不导出；审核结论不混入未决问题；未检查不是欠账或通过",
        "readonly": True,
    }

def markdown(data):
    def escape(value):
        return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")

    lines = [
        "# 写作工作台进度报告",
        "",
        data["privacy"],
        "",
        "范围：全书登记单位；没有单一总完成率。",
        "",
    ]
    for conflict in data.get("conflicts", []):
        lines.append(
            f"- 读取失败 · {escape(conflict['book'])} · {escape(conflict['error'])}"
        )
    for book in data["books"]:
        lines += [
            "## " + book["book"],
            "",
            book["plan_scope"],
            "",
            book["summary_scope"],
            "",
            "| 阶段 | 适用分母 | 声明完成 | 版本核验完成 | 缺basis | stale | 状态计数 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        counts = [
            (workbench_readonly.STAGES[k], value) for k, value in book["stages"].items()
        ]
        counts += [
            ("总结章scope", book["summary"]["chapter"]),
            ("总结§scope", book["summary"]["section"]),
        ]
        for label, count in counts:
            lines.append(
                "| "
                + " | ".join(
                    map(
                        escape,
                        [
                            label,
                            count["applicable"],
                            count["declared_done"],
                            count["verified_done"],
                            count["missing_basis"],
                            count["stale"],
                            count["states"],
                        ],
                    )
                )
                + " |"
            )
        lines += ["", "### 未决清单（聚合只读，源码TODO不会因审核解决而自动消失）", ""]
        for item in book["issues"]:
            lines.append(
                "- "
                + escape(
                    item["origin"]
                    + " · "
                    + item["unit"]
                    + " · "
                    + (item["id"] or "未编号")
                    + " · "
                    + item["text"]
                    + " · "
                    + item["path"]
                    + ":"
                    + str(item["line"] or "")
                )
            )
        if not book["issues"]:
            lines.append("- 无已登记未决条目；不表示未检查单位已通过。")
        lines += [
            "",
            "主动计划（非欠账）：" + escape(book["runtime"]["plan"]),
            "当前位置：" + escape(book["runtime"]["current"]),
            "绑定/编号冲突：" + escape(book["conflicts"]),
            "",
        ]
    return "\n".join(lines) + "\n"
