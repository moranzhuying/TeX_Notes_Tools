"""Read-only review reconciliation using the workbench's actual binding rules."""
import csv
import json
from pathlib import Path
import re
import sys
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "progress"))
import workbench_readonly as ro
from workbench_store import BookStore, StoreError


FIELDS = ("book", "unit", "diagnosis", "catalog", "line", "tex", "record_matches",
          "review", "review_line", "review_tex", "exists", "other_unit", "same_path_rows",
          "conclusion", "action")


def diagnose(store):
    nav = store.navigation()
    units = {u["id"]: u for u in nav["units"]}
    owners = {u["tex_path"]: uid for uid, u in units.items()}
    index = store.review_index()
    by_path = {}
    for uid, matches in index.items():
        for p, _, line, _, _, row in matches:
            by_path.setdefault(row.get("TeX"), []).append(
                f"{uid}@{p.relative_to(store.book).as_posix()}:{line+1}")
    items = []
    for issue in nav["conflicts"]:
        uid = issue["unit_id"]
        unit = units[uid]
        provenance = unit["binding_provenance"]
        tex = unit["tex_path"]
        record = store.path(unit["materials_path"] + "/record.md")
        match = re.search(r"^-\s*TeX：[ \t]*(.+)$", ro.read(record), re.M) if record.is_file() else None
        record_matches = bool(match and match[1].strip().strip(chr(96)) == tex)
        matches = index.get(uid, [])
        item = dict(book=store.book.name, unit=uid, diagnosis=issue["code"],
                    catalog=provenance["path"], line=provenance["line"], tex=tex,
                    record_matches=record_matches, same_path_rows=" | ".join(by_path.get(tex, [])))
        action = "核查表头与适用范围" if not matches else "核查重复行"
        if len(matches) == 1:
            p, _, number, _, _, row = matches[0]
            target = row.get("TeX", "")
            try:
                exists = bool(target) and store.path(target).is_file()
            except StoreError:
                exists = False
            owner = owners.get(target, "")
            item.update(review=p.relative_to(store.book).as_posix(), review_line=number + 1,
                        review_tex=target, exists=exists, other_unit=owner if owner != uid else "",
                        conclusion=row.get("结论", ""))
            if exists and target != tex:
                action = "异目标，核查重新编号，禁止继承结论"
            elif not store.path(unit["materials_path"]).is_relative_to(p.parent):
                action = "跨目录，核查历史编号"
            elif not exists and record_matches:
                action = "核对历史路径与内容后再改引用"
            else:
                action = "核查表格及绑定"
        elif not matches and item["same_path_rows"]:
            action = "同一TeX路径另有审核行，核对历史编号"
        item["action"] = "审核文件非 LF，保持只读" if issue["code"] == "review_non_lf" else action
        items.append(item)
    return len(units), items


def audit(root):
    shelf = root / "Learning/LaTeXNotes"
    errors, rows, counts = [], [], {}
    if shelf.is_dir():
        for book in ro.discover(shelf, diagnostics=errors):
            try:
                count, issues = diagnose(BookStore(shelf, book.name, request_read=True))
                counts[book.name] = {"units": count, "issues": len(issues)}
                rows.extend(issues)
            except (StoreError, OSError, ValueError, KeyError) as exc:
                errors.append({"book": book.name, "error": str(exc)})
    if not counts:
        errors.append({"error": "未读取任何登记书"})
    return dict(schema_version=1, operation="review-bindings", books=counts, errors=errors,
                actions=dict(Counter(row["action"] for row in rows)), issues=rows,
                status="error" if errors else "conflict" if rows else "passed")


def run(root, output=None, as_json=False):
    report = audit(root)
    if output:
        with output.open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
            writer.writeheader()
            for row in report["issues"]:
                writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(
                    ("=", "+", "-", "@")) else v for k, v in row.items()})
    if as_json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        for name, stats in report["books"].items():
            print(f"{name}  登记 {stats['units']}  待核查 {stats['issues']}")
        for row in report["errors"]:
            print(row)
        print(report["status"], len(report["issues"]), report["actions"])
    return 2 if report["errors"] else int(bool(report["issues"]))
