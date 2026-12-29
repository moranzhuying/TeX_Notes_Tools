"""检查五套 LaTeX 模板的现行文档，不执行文档中的命令。"""

import ast
import re
import subprocess
import unicodedata
from datetime import date
from urllib.parse import unquote, urlsplit

_TEMPLATES = (
    "Math-Note",
    "Math-Article-Writing",
    "Beamer-Presentation-Normal",
    "Exam-Workbook",
    "Teaching-Design-CPGE",
)
_GLOSSARY_HEADINGS = (
    "来源与版次",
    "状态",
    "一、已定（人工确认）",
    "二、待终审（不注入）",
    "三、待裁决",
    "四、不收",
    "五、维护",
)
_GLOSSARY_COLUMNS = ("法文", "英文", "中译", "状态", "备注")
_STATES = ("已定", "待终审", "待裁决", "不收")
_RECORD_FIELDS = (
    "TeX",
    "PDF 页序号",
    "印刷页码",
    "印作",
    "证明位置与待补事项",
    "待核对问题",
    "来源PDF",
    "章级来源",
)
_REVIEW_COLUMNS = (
    "目编号",
    "标题",
    "TeX",
    "正文整理",
    "来源对照",
    "数学审核",
    "证明回填",
    "总结导引",
    "疑点",
    "结论",
)
_CHANGELOG_GROUPS = ("新增", "变更", "修复", "移除")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?\s*$")
_LINK = re.compile(
    r"(?<!!)\[[^\]\n]+\]\(\s*(<[^>\n]+>|[^\s()]+(?:\([^()\n]*\)[^\s()]*)*)(?:\s+\"[^\"]*\")?\s*\)"
)
_IMAGE = re.compile(r"!\[[^\]\n]*\]\(\s*(<[^>\n]+>|[^\s()]+)(?:\s+\"[^\"]*\")?\s*\)")
_LINK_DEFINITION = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*(<[^>\n]+>|\S+)")
_CODE = re.compile(r"`+([^`]+)`+")
_PYTHON = re.compile(
    r"(?:^|\s)(?:python(?:3|\.exe)?|py)(?:\s+(?:-X\s+\S+|-[A-Za-z]+))*"
    r"\s+(?!-m\s)(?P<path>[^\s`\"']+\.py)(?P<args>[^`\r\n]*)"
)
_MONO_PATH = re.compile(
    r"(?:(?:\.{1,2}/)*(?:config|preamble|examples|tests|figures|features|WorkingTools|\.workbuddy/tools)/"
    r"[\w./-]+|[\w.-]+\.py|(?:main|presenter|starter)\.tex)"
    r"\Z"
)
_OLD_STRUCTURE = re.compile(
    r"\\(?:usepackage|input|RequirePackage)(?:\[[^\]]*\])?\s*\{(?:\.{1,2}/)*structure(?:\.sty)?\}"
    r"|(?<![\w/-])(?:\.{1,2}/)+structure(?:\.sty)?(?![\w/.-])"
    r"|(?<![\w.-])structure\.sty(?![\w.-])"
)
_USER_SUPPLIED = re.compile(
    r"(?:自行准备|自行创建|示意路径(?:为)?|假设已有)\s*[：:]?\s*$"
)


def _document_lines(path):
    """返回行号、原文和围栏状态。围栏中的命令仍可单独检查。"""
    fence = ""
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = _FENCE.match(line)
        if match:
            marker, rest = match.groups()
            if not fence:
                fence = marker
                continue
            if marker.startswith(fence) and not rest.strip():
                fence = ""
                continue
        yield number, line, bool(fence)


def _heading_anchors(path):
    anchors = set()
    previous = None
    for _, line, fenced in _document_lines(path):
        if fenced:
            previous = None
            continue
        anchors.update(
            re.findall(r"<a\b[^>]*(?:name|id)=[\"\']([^\"\']+)[\"\']", line, flags=re.I)
        )
        heading = _HEADING.match(line)
        title = (
            heading[2]
            if heading
            else previous if re.fullmatch(r"\s*(?:=+|-+)\s*", line) else None
        )
        previous = (
            line.strip()
            if line.strip() and not heading and not line.lstrip().startswith(("|", ">"))
            else None
        )
        if title is None:
            continue
        title = _LINK.sub(lambda record: record[0][1 : record[0].index("]")], title)
        title = re.sub(r"<[^>]+>", "", title).lower()
        title = "".join(
            item
            for item in title
            if item in "-_ " or unicodedata.category(item)[0] in "LMN"
        )
        slug = title.replace(" ", "-")
        unique = slug
        index = 1
        while unique in anchors:
            unique = f"{slug}-{index}"
            index += 1
        anchors.add(unique)
    return anchors


def _python_options(path):
    """仅从命令行声明和直接读取 argv 的判断中识别选项。"""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    options = set()

    def collect(node):
        for child in ast.walk(node):
            if (
                isinstance(child, ast.Constant)
                and isinstance(child.value, str)
                and child.value.startswith("-")
            ):
                options.add(child.value)

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            for argument in node.args:
                collect(argument)
        if isinstance(node, ast.Compare) and any(
            isinstance(item, ast.Name) and item.id in {"argv", "args"}
            for item in ast.walk(node)
        ):
            collect(node)
    argv_helpers = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        and node.args.args
        and any(
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == node.args.args[0].arg
            and any(
                isinstance(item, ast.Name) and item.id == "argv"
                for item in test.comparators
            )
            for test in ast.walk(node)
        )
    }
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in argv_helpers
            and node.args
        ):
            collect(node.args[0])
    return options | ({"--help", "-h"} if options else set())


def _table_cells(line):
    return tuple(
        cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))
    )


def _table_header(rows, columns):
    return (
        len(rows) >= 2
        and rows[0][1] == columns
        and len(rows[1][1]) == len(columns)
        and all(re.fullmatch(r":?-{3,}:?", cell) for cell in rows[1][1])
    )


def _github_repo(url):
    ssh = re.fullmatch(r"git@github\.com:(.+)", url)
    if ssh:
        path = ssh[1]
    else:
        parts = urlsplit(url)
        if parts.hostname != "github.com":
            return None
        path = parts.path.strip("/")
    pieces = path.removesuffix(".git").split("/")
    return tuple(piece.lower() for piece in pieces) if len(pieces) == 2 else None


def _github_origin(directory):
    if not (directory / ".git").exists():
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(directory), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError:
        return None
    return _github_repo(proc.stdout.strip()) if proc.returncode == 0 else None


class Audit:
    def __init__(self, root, emit, statuses):
        self.root = root
        self.emit = emit
        self.statuses = statuses
        self._anchors = {}
        self._options = {}
        self._directories = {}
        self._note_origin = _github_origin(root / "Learning/LaTeXTemplate/Math-Note")
        self.errors = 0
        self.documents = 0

    def fail(self, path, number, note):
        self.errors += 1
        self.emit(
            "FAIL",
            "template_docs",
            f"{path.relative_to(self.root).as_posix()}:{number}：{note}",
        )

    def exact_path_exists(self, path):
        """Windows 可访问大小写不同的文件名，
        GitHub 的本地链接仍会失效。
        """
        if not path.exists():
            return False
        try:
            pieces = path.relative_to(self.root).parts
        except ValueError:
            return True
        parent = self.root
        for component in pieces:
            if component == "..":
                parent = parent.parent
                continue
            if parent not in self._directories:
                self._directories[parent] = {entry.name for entry in parent.iterdir()}
            if component not in self._directories[parent]:
                return False
            parent = parent / component
        return True

    def markdown_link(self, document, number, link):
        link = link.strip("<>")
        parts = urlsplit(link)
        if parts.scheme or parts.netloc:
            return
        if parts.path.startswith("/"):
            self.fail(document, number, f"本地链接须使用相对路径：{link}")
            return
        target = document.parent / unquote(parts.path) if parts.path else document
        if not self.exact_path_exists(target):
            self.fail(document, number, f"链接目标不存在或大小写不符：{link}")
            return
        if target.is_dir() and (target / "README.md").is_file():
            target = target / "README.md"
        if not parts.fragment or target.suffix.lower() != ".md" or not target.is_file():
            return
        target = target.resolve()
        if target not in self._anchors:
            self._anchors[target] = _heading_anchors(target)
        if unquote(parts.fragment) not in self._anchors[target]:
            self.fail(document, number, f"找不到标题锚点：{link}")

    def resolve_reference(self, template, document, token):
        base = (
            self.root
            if token.startswith(("WorkingTools/", ".workbuddy/tools/", "Learning/"))
            else template
        )
        if token.startswith(("./", "../")):
            candidates = (document.parent / token, template / token)
        else:
            candidates = (base / token, document.parent / token)
        if "/" not in token and token.endswith(".py"):
            candidates += (template / "tests" / token,)
        if template.name == "Teaching-Design-CPGE" and token == "main.tex":
            candidates += tuple(
                template / project / token
                for project in ("LessonPlan", "LectureScript", "TeacherTasks")
            )
        if template.name == "Exam-Workbook" and token == "preamble/environments.tex":
            candidates += (template.parent / "Math-Article-Writing" / token,)
        return next(
            (
                candidate
                for candidate in candidates
                if candidate.is_file() and self.exact_path_exists(candidate)
            ),
            None,
        )

    def command(self, template, document, number, match):
        script = match["path"]
        target = self.resolve_reference(template, document, script)
        if target is None:
            self.fail(document, number, f"Python 命令指向不存在的脚本：{script}")
            return
        args = re.sub(r'"[^"\n]*"|\'[^\'\n]*\'', " ", match["args"])
        used = re.findall(r"(?<!\S)(--?[A-Za-z][\w-]*)(?=\s|[=,，。]|$)", args)
        if not used:
            return
        try:
            if target not in self._options:
                self._options[target] = _python_options(target)
        except (OSError, SyntaxError, UnicodeError) as exc:
            self.fail(document, number, f"无法读取 {script} 的命令行参数：{exc}")
            return
        for option in used:
            if option not in self._options[target]:
                self.fail(document, number, f"{script} 无参数 {option}")

    def check_document(self, template, document):
        self.documents += 1
        for number, line, fenced in _document_lines(document):
            if (
                document.name == "CHANGELOG.md"
                and not fenced
                and line.strip() == "## 历史记录"
            ):
                break
            if template.name in {
                "Math-Note",
                "Math-Article-Writing",
            } and _OLD_STRUCTURE.search(line):
                self.fail(document, number, "现行说明仍引用旧的 structure 导言区入口")
            if template.name == "Math-Note" and re.search(
                r"\bno\.\s*\d+(?=\s*(?:命题|定理|引理|推论|定义))", line, re.I
            ):
                self.fail(document, number, "跨目引用仍使用旧的 no. 编号")
            if (
                template.name == "Beamer-Presentation-Normal"
                and re.search(
                    r"(?:`(?:\./|\.\./)?main\.tex`.*(?:作者|单位)|(?:作者|单位).*`(?:\./|\.\./)?main\.tex`)",
                    line,
                )
                and "config/metadata.tex" not in line
            ):
                self.fail(
                    document, number, "课件作者或单位应在 config/metadata.tex 设置"
                )
            for scan in (line,) if fenced else _CODE.findall(line):
                for match in _PYTHON.finditer(scan):
                    self.command(template, document, number, match)
            if fenced:
                continue
            prose = _CODE.sub(
                lambda record: (
                    record[0]
                    if record.start() and line[record.start() - 1] == "["
                    else ""
                ),
                line,
            )
            for pattern in (_LINK, _IMAGE, _LINK_DEFINITION):
                for match in pattern.finditer(prose):
                    self.markdown_link(document, number, match[1])
                    if (
                        self._note_origin
                        and template.name == "Math-Article-Writing"
                        and re.match(
                            r"\[Math-Note(?:-Template)?\]", match[0], flags=re.I
                        )
                        and _github_repo(match[1].strip("<>")) != self._note_origin
                    ):
                        self.fail(
                            document,
                            number,
                            "Math-Note GitHub 链接与本地模板的 origin 不一致",
                        )
            for inline in _CODE.finditer(line):
                token = inline[1]
                if _USER_SUPPLIED.search(line[: inline.start()]):
                    continue
                if (
                    _MONO_PATH.fullmatch(token)
                    and not token.endswith("/")
                    and self.resolve_reference(template, document, token) is None
                ):
                    self.fail(document, number, f"配置或入口文件不存在：{token}")

    def changelog(self, document):
        dates = set()
        groups = set()
        active = None
        last_date = None
        history = False
        for number, line, fenced in _document_lines(document):
            if fenced or not (heading := _HEADING.match(line)):
                continue
            level, title = heading.groups()
            if level == "##" and title == "历史记录":
                if history:
                    self.fail(document, number, "历史记录标题重复")
                if active and not groups:
                    self.fail(document, active, "日期下缺少变更分类")
                active = None
                history = True
                continue
            if history:
                if level == "##" and re.fullmatch(r"\[\d{4}-\d{2}-\d{2}\]", title):
                    self.fail(document, number, "现行日期条目应位于历史记录之前")
                continue
            if level == "##":
                if active and not groups:
                    self.fail(document, active, "日期下缺少变更分类")
                active, groups = number, set()
                try:
                    if not re.fullmatch(r"\[\d{4}-\d{2}-\d{2}\]", title):
                        raise ValueError(title)
                    when = date.fromisoformat(title[1:-1])
                except ValueError:
                    self.fail(document, number, "日期标题应为有效日期 ## [YYYY-MM-DD]")
                    continue
                if when in dates or last_date is not None and when > last_date:
                    self.fail(document, number, "日期应唯一并按倒序排列")
                dates.add(when)
                last_date = when
            elif level == "###" and (
                not active or title not in _CHANGELOG_GROUPS or title in groups
            ):
                self.fail(
                    document,
                    number,
                    "分类应位于日期下且各出现一次，可用新增、变更、修复、移除",
                )
            elif level == "###":
                groups.add(title)
        if active and not groups:
            self.fail(document, active, "日期下缺少变更分类")

    def glossary(self, document):
        headings = []
        tables = {}
        section = None
        for number, line, fenced in _document_lines(document):
            if fenced:
                continue
            if (heading := _HEADING.match(line)) and heading[1] == "##":
                section = heading[2]
                headings.append(section)
            if line.lstrip().startswith("|"):
                tables.setdefault(section, []).append((number, _table_cells(line)))
        if tuple(headings) != _GLOSSARY_HEADINGS:
            self.fail(document, 1, "术语表二级标题或顺序不符")
        statuses = tables.get("状态", [])
        if (
            not _table_header(statuses, ("状态", "使用范围"))
            or tuple(row[0] for _, row in statuses[2:] if len(row) == 2) != _STATES
        ):
            self.fail(
                document,
                statuses[0][0] if statuses else 1,
                "术语状态表应说明已定、待终审、待裁决、不收",
            )
        for section, status in zip(_GLOSSARY_HEADINGS[2:6], _STATES):
            rows = tables.get(section, [])
            if not _table_header(rows, _GLOSSARY_COLUMNS):
                self.fail(
                    document, rows[0][0] if rows else 1, f"{section} 缺少现行术语表头"
                )
                continue
            for number, row in rows[2:]:
                if len(row) != len(_GLOSSARY_COLUMNS) or row[3] != status:
                    self.fail(
                        document, number, f"术语记录应有五列，且状态应为 {status}"
                    )

    def materials(self, note):
        directory = note / "Materials"
        records = sorted(directory.glob("**/record.md"))
        reviews = sorted(directory.glob("**/review.md"))
        if not records or not reviews:
            self.fail(directory, 1, "缺少 record.md 或 review.md 资料示例")
        for document in records:
            fields = {}
            for number, line, fenced in _document_lines(document):
                if not fenced and (
                    match := re.match(r"^\s*-\s+([^：:]+)[：:]\s*(.*)$", line)
                ):
                    key, value = (part.strip() for part in match.groups())
                    if key in _RECORD_FIELDS and key in fields:
                        self.fail(document, number, f"字段重复：{key}")
                    fields[key] = (number, value)
            for key in _RECORD_FIELDS:
                number, value = fields.get(key, (1, ""))
                if not value:
                    self.fail(document, number, f"缺少字段或填写值：{key}")
            for key, (allowed, prefixes) in self.statuses.items():
                number, value = fields.get(key, (1, ""))
                if value and value not in allowed and not value.startswith(prefixes):
                    self.fail(document, number, f"{key} 的状态不在词表中：{value}")
            number, source = fields.get("TeX", (1, ""))
            if source and not self.exact_path_exists(note / source.strip("`")):
                self.fail(document, number, f"TeX 源文件不存在：{source}")
        for document in reviews:
            rows = [
                (item, _table_cells(line))
                for item, line, fenced in _document_lines(document)
                if not fenced and line.lstrip().startswith("|")
            ]
            if not _table_header(rows, _REVIEW_COLUMNS):
                self.fail(document, 1, "review.md 缺少现行审核表头")
                continue
            for number, row in rows[2:]:
                if len(row) != len(_REVIEW_COLUMNS):
                    self.fail(document, number, "审核表数据列数与表头不符")
                elif not self.exact_path_exists(note / row[2].strip("`")):
                    self.fail(document, number, f"审核表 TeX 源文件不存在：{row[2]}")

    def run(self):
        base = self.root / "Learning/LaTeXTemplate"
        for name in _TEMPLATES:
            template = base / name
            required = ["README.md"]
            if name != "Teaching-Design-CPGE":
                required.append("CHANGELOG.md")
            if name == "Math-Note":
                required.append("GLOSSARY.md")
            for filename in required:
                if not (template / filename).is_file():
                    self.fail(template / filename, 1, "缺少模板文档")
            for document in sorted(template.rglob("*.md")):
                if any(
                    part.startswith(".")
                    for part in document.relative_to(template).parts
                ):
                    continue
                try:
                    self.check_document(template, document)
                    if document == template / "CHANGELOG.md":
                        self.changelog(document)
                    if name == "Math-Note" and document == template / "GLOSSARY.md":
                        self.glossary(document)
                except (OSError, UnicodeError, ValueError) as exc:
                    self.fail(document, 1, f"无法检查文档：{exc}")
            if name == "Math-Note":
                try:
                    self.materials(template)
                except (OSError, UnicodeError, ValueError) as exc:
                    self.fail(template / "Materials", 1, f"无法检查资料示例：{exc}")
        if not self.errors:
            self.emit(
                "PASS",
                "template_docs",
                f"{len(_TEMPLATES)} 套模板，检查 {self.documents} 份 Markdown 文档",
            )


def build_fixture(root):
    base = root / "Learning/LaTeXTemplate"

    def write(relative, content):
        target = base / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="")

    for name in _TEMPLATES:
        write(f"{name}/README.md", "# 模板\n")
        if name != "Teaching-Design-CPGE":
            write(
                f"{name}/CHANGELOG.md",
                "# 变更记录\n\n## [2026-01-01]\n\n### 修复\n\n"
                "- 修复示例。\n\n## 历史记录\n\n### 旧记录\n\n- [历史路径](retired.md)\n"
                "- 旧配置使用 `../structure` 和 `structure.sty`。\n",
            )
    write(
        "Math-Note/README.md",
        "# 模板\n\n[中文锚点](#重复标题-1)\n\n"
        "[编码锚点](GLOSSARY.md#%E7%8A%B6%E6%80%81)\n\n"
        "[本地配置](config/metadata.tex)\n\n先自行准备 `figures/example.tex`。\n\n"
        "## 重复标题\n\n## 重复标题\n\n```sh\npython -X utf8 build.py --dry-run\n```\n",
    )
    write(
        "Math-Note/build.py",
        "import argparse\np = argparse.ArgumentParser()\np.add_argument('--dry-run')\n",
    )
    write("Math-Note/config/metadata.tex", "\\title{Example}\n")
    glossary = "# 术语表\n\n"
    for title in _GLOSSARY_HEADINGS:
        glossary += f"## {title}\n\n"
        if title == "状态":
            glossary += "| 状态 | 使用范围 |\n|---|---|\n" + "".join(
                f"| {item} | 示例 |\n" for item in _STATES
            )
        elif title in _GLOSSARY_HEADINGS[2:6]:
            glossary += (
                "| " + " | ".join(_GLOSSARY_COLUMNS) + " |\n|---|---|---|---|---|\n"
            )
        glossary += "\n"
    write("Math-Note/GLOSSARY.md", glossary)
    write("Math-Note/Content/sample.tex", "Example\n")
    material = "Math-Note/Materials/C01/S01"
    record = {key: "未检查" for key in _RECORD_FIELDS}
    record["TeX"] = "Content/sample.tex"
    write(
        f"{material}/N01/record.md",
        "".join(f"- {key}：{value}\n" for key, value in record.items()),
    )
    write(
        f"{material}/review.md",
        "| " + " | ".join(_REVIEW_COLUMNS) + " |\n|" + "---|" * 10 + "\n"
        "| BOOK-C01-S01-N01 | Example | Content/sample.tex |" + " 未检查 |" * 7 + "\n",
    )
