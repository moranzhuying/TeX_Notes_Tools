#!/usr/bin/env python3
"""
panel_qt.py — 工具集图形面板（Qt 桌面窗口，Fluent / WinUI 风格）

布局参照 Watt Toolkit：左侧竖向导航把工具分组，右侧是当前组的卡片流，
顶部一条工具栏放标题、搜索与主题切换。深浅主题跟随系统，可手动切换。

菜单来自 `panel_core`（它再 import `launcher.MENU`），命令行面板、Qt
面板
与网页备用版共用同一份清单。

- **交互面板类**（多数工具）→ 弹出独立控制台，`input()` 行为与命令行一致
- **一次性命令类** → 捕获输出，结果显示在下方输出面板

    python panel_qt.py                 # 打开面板
    python panel_qt.py --selftest      # 打包后自检

依赖 PySide6（装在 .workbuddy 的 venv 里，不进系统 Python）。
"""

import os
import re
import subprocess
import sys
from pathlib import Path


def _venv_python():
    """找装了 PySide6 的工具 venv 解释器；没有就返回 None。

    为什么要在脚本里自找：双击 .py、从别的目录 `python panel_qt.py`、
    或者 bat 的路径判断被系统环境影响时，拉起的都是系统那个精简 Python，
    它没有 PySide6。与其让用户自己配环境，不如换解释器重启一次。

    注意 venv 在**用户主目录**下的 .workbuddy（工具数据区），
    不是工作区里的那个 .workbuddy（项目数据区），两者同名但不同处。
    """
    override = os.environ.get("PANEL_PYTHON")
    if override and Path(override).is_file():
        return Path(override)
    bases = [Path.home() / ".workbuddy" / "binaries" / "python" / "envs" / "default"]
    # 工作区里也放一份的机器：WorkingTools/src/panel_qt.py →
    # 上溯三级到工作区
    bases.append(
        Path(__file__).resolve().parents[2]
        / ".workbuddy"
        / "binaries"
        / "python"
        / "envs"
        / "default"
    )
    for base in bases:
        if not (base / "Lib" / "site-packages" / "PySide6").is_dir():
            continue
        for name in ("pythonw.exe", "python.exe"):
            cand = base / "Scripts" / name
            if cand.is_file():
                return cand
    return None


def _dbg(msg):
    """PANEL_DEBUG=1 时把诊断写进文件
    （windowed 模式没有控制台可看）。
    """
    if not os.environ.get("PANEL_DEBUG"):
        return
    try:
        log = Path(os.environ.get("PANEL_DEBUG_LOG", "panel_debug.log"))
        with open(log, "a", encoding="utf-8", errors="replace", newline="") as fh:
            fh.write(f"{msg}\n")
    except OSError:
        pass


def _bind_console():
    """把标准流接回来。windowed exe 启动时 stdout/stdin 是 None。

    两种来源，按优先级：
    1. **继承来的句柄**（父进程给的管道）：直接接管 fd 0/1。QProcess
       启动时
       就是这种，交互工具的 input() 要靠它。
    2. **自己开控制台**：双击 exe、没有管道时，AllocConsole 后绑
       CONOUT$/CONIN$。
       注意 `CREATE_NEW_CONSOLE` 对 GUI 子系统程序无效，不能指望它。
    """
    if sys.stderr is None and os.environ.get("TOOLBOX_CONFIRM"):
        # Qt 独立读取确认清单。无法接管管道时退出，避免在 input 等待。
        sys.stderr = open(
            2, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False
        )
    if sys.stdout is not None and sys.stdin is not None:
        _dbg("bind: 标准流已就绪，跳过")
        return

    if sys.stdout is None:
        try:
            sys.stdout = open(
                1, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False
            )
        except OSError as exc:
            _dbg(f"接管 fd 1 失败: {exc}")
    if sys.stdin is None:
        try:
            sys.stdin = open(0, "r", encoding="utf-8", errors="replace", closefd=False)
        except OSError as exc:
            _dbg(f"接管 fd 0 失败: {exc}")

    if sys.stdout is None or sys.stdin is None:
        if os.name == "nt":
            try:
                import ctypes

                kernel32 = ctypes.windll.kernel32
                if not kernel32.GetConsoleWindow():
                    if not kernel32.AllocConsole():
                        _dbg("AllocConsole 返回失败")
            except Exception as exc:  # noqa: BLE001 —— 开控制台失败不该拖垮工具
                _dbg(f"AllocConsole 异常: {exc}")
        if sys.stdout is None:
            try:
                sys.stdout = open(
                    "CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1
                )
            except OSError:
                sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stdin is None:
            try:
                sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
            except OSError:
                pass
    if sys.stderr is None:
        sys.stderr = sys.stdout
    _dbg(f"bind 之后: stdout={sys.stdout!r} stdin={sys.stdin!r}")


def _error_log_path():
    """崩溃日志的落点。日志统一进「日志目录」（便携版
    `WorkingTools/logs/`，
    安装版 `%LOCALAPPDATA%\\LaTeX-Toolbox\\logs\\`）——
    别写进解包临时目录，
    也别写程序目录（安装后只读）。
    """
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import app_paths

        return app_paths.log_dir() / "_panel_error.log"
    except Exception:  # noqa: BLE001 —— 拿不到路径也要能留痕
        base = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent.parent
        )
        return base / "_panel_error.log"


def _pause(msg):
    """崩溃后等一次回车。只在真的有终端时才停 —— 被面板捕获输出时停住
    会让子进程永远不退出。
    """
    try:
        if sys.stdin is not None and sys.stdin.isatty():
            input(msg)
    except (EOFError, OSError, ValueError):
        pass


def _exec_tool(argv):
    """以自身当解释器执行一个 .py —— 打包成 exe 且找不到 venv python
    时走这里。

    工具脚本必须从磁盘上的真实 WorkingTools
    目录跑（它们要操作真实工作区），
    不能塞进 exe 的解包临时目录，所以这里是「解释器」而不是「导入器」。

    注意这条路是兜底：exe 的解释器没有工具依赖（pymupdf / numpy /
    faster-whisper 都在 venv 里），正常情况下 panel_core 直接用 venv 的
    python 跑工具，不会走到这儿。
    """
    import runpy
    import traceback

    _bind_console()

    # 先洗掉 PyInstaller 注入的环境：目标脚本可能再派生解释器
    # （pdf-upright、
    # video2text 都会），那些子进程若继承了 _MEIPASS 的 PATH，会去加载
    # exe
    # 解包目录里的 python313.dll，然后静默挂死。
    try:
        import panel_core as _core

        clean = _core.child_env()
        os.environ.clear()
        os.environ.update(clean)
    except Exception:  # noqa: BLE001 —— 环境清理失败不该挡住工具
        pass

    if not argv:
        print("用法：<exe> --exec <脚本.py> [-- 参数...]")
        return 2
    script = Path(argv[0]).resolve()
    rest = argv[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]
    if not script.is_file():
        print(f"找不到脚本：{script}")
        return 2

    sys.argv = [str(script)] + rest
    os.chdir(str(script.parent))
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as exc:
        code = exc.code
        if isinstance(code, int):
            return code
        return 0 if code is None else 1
    except BaseException:  # noqa: BLE001 —— 子工具崩了要留下栈，别静默退出
        traceback.print_exc()
        _pause("\n按回车关闭…")
        return 1
    return 0


#: `_selftest` 检查工具解释器与入口/资源完整性；媒体工具依赖需另行配置。
def _selftest():
    """打包后自检：工具根、工具解释器、入口与资源完整性、子进程环境、
    能否拉起子工具探针。
    """
    _bind_console()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import panel_core

    print("exe            :", sys.executable)
    print("frozen         :", getattr(sys, "frozen", False))
    print("工具根         :", panel_core.TOOLS_ROOT)
    print("脚本根         :", panel_core.SCRIPTS_DIR)
    print("工作区         :", panel_core.WORKSPACE)

    py = panel_core.tool_python()
    print("工具解释器     :", py or "（未找到 venv —— 回退 exe --exec，依赖会缺）")

    env = panel_core.child_env()
    mei = _normcase(getattr(sys, "_MEIPASS", ""))
    dirty = [
        part
        for part in env.get("PATH", "").split(os.pathsep)
        if part and mei and _normcase(part).startswith(mei)
    ]
    print("子进程环境     :", "干净" if not dirty else f"仍含 _MEIPASS：{dirty}")
    if "QT_PLUGIN_PATH" in env:
        print("                 QT_PLUGIN_PATH 未清除")

    if not py:
        print("媒体工具依赖   : 需另行配置带可选依赖的解释器")

    tools = panel_core.describe_tools()
    missing = [
        tool["id"] for tool in tools if not tool["exists"] and not tool["local_only"]
    ]
    local_missing = [
        tool["id"] for tool in tools if not tool["exists"] and tool["local_only"]
    ]
    print("工具数         :", len(tools), "公开入口缺失:", missing or "无")
    if local_missing:
        print("本机扩展未配置 :", ", ".join(local_missing))
    if missing:
        return 1
    probe = panel_core.probe_path()
    program, argv = panel_core.spawn_command(probe, [panel_core.PROBE_ARGUMENT])
    if not probe.is_file():
        print("缺少子进程探针 :", probe)
        return 1
    try:
        import importlib

        from PySide6 import QtGui, QtWidgets

        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        resources = probe.parent
        if app is None or QtGui.QIcon(str(resources / "tools.ico")).isNull():
            raise ValueError("Qt 或图标不可用")
        if not (resources / "panel-gui.html").is_file():
            raise ValueError("缺少网页工具面板")
        help_dir = resources / "help"
        missing_help = [
            item["id"]
            for item in tools
            if not item["help"] or not (help_dir / (item["help"] + ".html")).is_file()
        ]
        if missing_help or not (help_dir / "index.html").is_file():
            raise ValueError(
                f"帮助文档不全，相关工具：{', '.join(missing_help) or '首页'}"
            )
        if (panel_core.SCRIPTS_DIR / "workspace_view.py").is_file():
            overview = importlib.import_module("workspace_view")
            if not overview.render().strip():
                raise ValueError("工作区总览页面为空")
        result = subprocess.run(
            [program, *argv],
            cwd=str(resources),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (ImportError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print("自检异常       :", exc)
        return 1
    if result.returncode != 0 or result.stdout.strip() != panel_core.PROBE_OUTPUT:
        print(
            "探针输出异常   :",
            result.returncode,
            (result.stdout or result.stderr)[:200],
        )
        return 1
    print("自检通过")
    return 0


def _normcase(value):
    """大小写 + 8.3 短名归一，供前缀比较（PATH 里长名短名混用）。"""
    try:
        return os.path.normcase(os.path.realpath(str(value)))
    except (OSError, ValueError):
        return os.path.normcase(os.path.abspath(str(value)))


if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] == "--exec":
        sys.exit(_exec_tool(sys.argv[2:]))
    if sys.argv[1] == "--selftest":
        sys.exit(_selftest())


try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:  # pragma: no cover - 只在环境缺包时触发
    if os.environ.get("PANEL_QT_REEXEC") != "1":
        _alt = _venv_python()
        if _alt is not None and Path(sys.executable).resolve() != _alt.resolve():
            _env = dict(os.environ, PANEL_QT_REEXEC="1")
            subprocess.Popen(
                [str(_alt), str(Path(__file__).resolve()), *sys.argv[1:]], env=_env
            )
            raise SystemExit(0)
    sys.stderr.write(
        "缺少 PySide6，且没找到可用的工具 venv。装到工具专用环境：\n"
        "  <venv>/Scripts/python.exe -m pip install PySide6-Essentials "
        "--index-url https://mirrors.aliyun.com/pypi/simple/\n"
    )
    raise SystemExit(2)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel_actions as actions  # noqa: E402
import panel_config as config  # noqa: E402
import panel_core as core  # noqa: E402
import panel_pages as pages  # noqa: E402

#: 界面总缩放（系统文本大小 × 用户档位）。所有写死的尺寸都经 px() 换算，
#: 控件构造时读一次即可 —— 改档位会重建 QSS 并重设固定尺寸。
_UI_SCALE = 1.0


def text_scale():
    """Windows「辅助功能 → 文本大小」的倍率。

    Qt 只跟随显示缩放（devicePixelRatio），**不理会**这个独立设置：
    用户把文本调到 125%，Qt 应用一律不变。这是 DPI
    适配里唯一真正缺的一环，
    读的是 HKCU\\Software\\Microsoft\\Accessibility 的
    TextScaleFactor（100 = 100%）。
    """
    if os.name != "nt":
        return 1.0
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility"
        ) as key:
            value = winreg.QueryValueEx(key, "TextScaleFactor")[0]
    except (OSError, ValueError):
        return 1.0
    try:
        factor = float(value) / 100.0
    except (TypeError, ValueError):
        return 1.0
    return min(2.0, max(0.8, factor))


def dpi_scale():
    """按屏幕物理像素密度给出的建议字号倍率。

    Qt 已经把逻辑 px 按 devicePixelRatio 放大到物理 px，所以「物理尺寸」
    是
    恒定的。但同样 19px 的字，在 20 吋 2880 宽的屏上比在 24 吋 1920
    宽的屏上
    看着小一圈 —— 屏大了、视距没变。所以按物理 DPI 给一点补偿：
    普通屏 1.0，高密度屏略放大，克制地分三档。
    """
    app = QtWidgets.QApplication.instance()
    screen = app.primaryScreen() if app is not None else None
    if screen is None:
        return 1.0
    dpi = screen.physicalDotsPerInch()
    if dpi <= 0:
        return 1.0
    if dpi >= 180:  # 4K / 高分屏
        return 1.18
    if dpi >= 130:  # 2K 及典型的 150% 缩放屏
        return 1.10
    return 1.0


def ui_scale():
    """当前生效的界面倍率，供其它模块算固定尺寸。"""
    return _UI_SCALE


def px(value):
    """把设计稿里的逻辑像素换算成当前倍率下的逻辑像素。"""
    return max(1, int(round(value * _UI_SCALE)))


def _scale_px(text, scale):
    """把一段样式表里的 px 数值统一乘倍率。

    1px、2px 不动 —— 那是边框与分隔线，放大后线条变粗会显得笨重，
    而且 1px 逻辑在高 DPI 下本来就会被渲染成 1~2 物理像素。
    """

    def repl(match):
        value = int(match.group(1))
        if value <= 2:
            return match.group(0)
        return f"{max(1, int(round(value * scale)))}px"

    return re.sub(r"(\d+)px", repl, text)


_CARD_MIN_WIDTH = 360
_CARD_MAX_WIDTH = 660
_GAP = 12

#: 窗口标题。单实例激活要靠它找到已经打开的窗口，所以只在这里写一次。
_WINDOW_TITLE = "LaTeX 工具箱"

#: 每个工具的图标（单个汉字，不依赖彩色 emoji 字体）
_ICONS = {
    "1": "配",
    "2": "库",
    "3": "符",
    "4": "进",
    "5": "新",
    "6": "纲",
    "7": "记",
    "8": "清",
    "9": "检",
    "10": "敏",
    "11": "路",
    "12": "交",
    "13": "视",
    "14": "同",
    "15": "正",
    "16": "看",
}

#: Fluent 色板。dark / light 两套，QSS 由 token 生成，
#: 切换主题只换样式表。
_TOKENS = {
    "dark": {
        "bg": "#1F1F1F",
        "layer": "#272727",
        "card": "#2C2C2C",
        "card_hover": "#323232",
        "stroke": "#3A3A3A",
        "stroke_strong": "#4A4A4A",
        "fg": "#FFFFFF",
        "fg2": "#C5C5C5",
        "fg3": "#9A9A9A",
        "accent": "#60CDFF",
        "accent_hover": "#8AD8FF",
        "accent_fg": "#003A5C",
        "subtle": "rgba(255,255,255,0.06)",
        "subtle_hover": "rgba(255,255,255,0.10)",
        "nav_sel": "rgba(255,255,255,0.09)",
        "ok": "#6CCB5F",
        "warn": "#FCE100",
        "bad": "#FF99A4",
        "field": "#1F1F1F",
        # 图标块底色：实色而非半透明 —— 半透明底 + 淡色 emoji
        # 在浅色主题下
        # 整块发白，认不出是什么图标。
        "icon_bg": "#0F4C75",
        "row_alt": "#23272D",
        # 表头底色：必须不透明。半透明色在 windows11 样式下会被
        # QHeaderView 当成「透明」并回落到系统色，
        # 浅色主题下就变黑底白字。
        "head_bg": "#383838",
    },
    "light": {
        "bg": "#F3F3F3",
        "layer": "#EAEAEA",
        "card": "#FFFFFF",
        "card_hover": "#FAFAFA",
        "stroke": "#E1E1E1",
        "stroke_strong": "#CCCCCC",
        "fg": "#1A1A1A",
        "fg2": "#5D5D5D",
        "fg3": "#8A8A8A",
        "accent": "#0067C0",
        "accent_hover": "#1975C5",
        "accent_fg": "#FFFFFF",
        "subtle": "rgba(0,0,0,0.04)",
        "subtle_hover": "rgba(0,0,0,0.07)",
        "nav_sel": "rgba(0,0,0,0.06)",
        "ok": "#0F7B0F",
        "warn": "#9D5D00",
        "bad": "#C42B1C",
        "field": "#FFFFFF",
        "icon_bg": "#B8D8F0",
        "row_alt": "#F5F6F8",
        "head_bg": "#EFEFEF",
    },
}


def _build_qss(record, scale=1.0):
    """生成样式表。scale 是界面倍率（系统文本大小 × 用户档位）。

    尺寸全写成 px，缩放时统一乘一遍 —— 不只字号，padding / margin /
    border-radius / min-height 都得跟着走。只放字号的话，字一大就把
    容器挤满，行距、内边距、按钮高度都还是按小字量的，看着很憋。
    """
    accent = record["accent"]
    accent_fg = record["accent_fg"]
    accent_hover = record["accent_hover"]
    bad = record["bad"]
    bg = record["bg"]
    card = record["card"]
    card_hover = record["card_hover"]
    fg = record["fg"]
    fg2 = record["fg2"]
    fg3 = record["fg3"]
    field = record["field"]
    head_bg = record["head_bg"]
    icon_bg = record["icon_bg"]
    layer = record["layer"]
    nav_sel = record["nav_sel"]
    ok = record["ok"]
    row_alt = record["row_alt"]
    stroke = record["stroke"]
    stroke_strong = record["stroke_strong"]
    subtle = record["subtle"]
    subtle_hover = record["subtle_hover"]
    warn = record["warn"]
    qss = f"""
QMainWindow, QWidget#Root {{ background: {bg}; }}
QWidget {{ color: {fg}; }}

/* ---------- 左侧导航 ---------- */
QWidget#Sidebar {{
    background: {layer};
    border-right: 1px solid {stroke};
}}
QLabel#Brand {{ font-size: 14px; font-weight: 600; color: {fg}; }}
QLabel#BrandSub {{ font-size: 11px; color: {fg3}; }}
QLabel#NavGroup {{ font-size: 11px; color: {fg3}; padding: 10px 14px 4px 14px; }}

QPushButton#NavBtn {{
    text-align: left;
    padding: 0 12px;
    height: 38px;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0;
    background: transparent;
    color: {fg2};
    font-size: 13px;
}}
QPushButton#NavBtn:hover {{ background: {subtle}; color: {fg}; }}
QPushButton#NavBtn:checked {{
    background: {nav_sel};
    border-left: 3px solid {accent};
    color: {fg};
    font-weight: 600;
}}

/* ---------- 顶部工具栏 ---------- */
QLabel#PageTitle {{ font-size: 20px; font-weight: 600; color: {fg}; }}
QLabel#PageDesc {{ font-size: 12px; color: {fg2}; }}

QLineEdit#Search {{
    background: {field};
    border: 1px solid {stroke};
    border-radius: 4px;
    padding: 7px 10px;
    color: {fg};
    font-size: 13px;
    selection-background-color: {accent};
    selection-color: {accent_fg};
}}
QLineEdit#Search:focus {{ border-color: {accent}; }}

/* ---------- 卡片 ---------- */
QFrame#Card {{
    background: {card};
    border: 1px solid {stroke};
    border-radius: 8px;
}}
QFrame#Card:hover {{ background: {card_hover}; border-color: {stroke_strong}; }}
QFrame#Card[running="true"] {{ border-color: {ok}; }}
QFrame#Card[failed="true"] {{ border-color: {bad}; }}
QFrame#Card[done="true"] {{ border-color: {warn}; }}

QLabel#CardIcon {{
    background: {icon_bg};
    border-radius: 8px;
    font-family: "Segoe UI Emoji", "Segoe UI Symbol", "Segoe UI";
    font-size: 19px;
}}
QLabel#CardTitle {{ font-size: 13px; font-weight: 600; color: {fg}; }}
QLabel#CardScript {{ font-size: 11px; color: {fg3};
    font-family: "Cascadia Mono", Consolas, monospace; }}
QLabel#CardDesc {{ font-size: 12px; color: {fg2}; }}
QLabel#CardStatus {{ font-size: 11px; color: {fg3}; }}
QLabel#CardStatus[running="true"] {{ color: {ok}; }}
QLabel#CardStatus[done="true"] {{ color: {warn}; }}
QLabel#CardStatus[failed="true"] {{ color: {bad}; }}
QLabel#Star {{ color: {warn}; font-size: 11px; }}

/* ---------- 控件 ---------- */
QPushButton#Primary {{
    background: {accent}; color: {accent_fg};
    border: none; border-radius: 4px;
    padding: 6px 16px; font-size: 12px; font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {accent_hover}; }}
QPushButton#Primary:disabled {{ background: {subtle}; color: {fg3}; }}

QPushButton#Secondary {{
    background: {subtle}; color: {fg};
    border: 1px solid {stroke}; border-radius: 4px;
    padding: 6px 12px; font-size: 12px;
}}
QPushButton#Secondary:hover {{ background: {subtle_hover}; border-color: {stroke_strong}; }}

QPushButton#IconBtn {{
    background: {subtle}; color: {fg2};
    border: 1px solid {stroke}; border-radius: 15px;
    font-size: 15px; font-weight: 600;
}}
QPushButton#IconBtn:hover {{ background: {subtle_hover}; color: {fg}; border-color: {stroke_strong}; }}

QPushButton#Danger {{
    background: transparent; color: {bad};
    border: 1px solid {bad}; border-radius: 4px;
    padding: 6px 12px; font-size: 12px;
}}
QPushButton#Danger:hover {{ background: {subtle_hover}; }}

QPushButton#Ghost {{
    background: transparent; color: {fg2};
    border: none; border-radius: 4px;
    padding: 6px 10px; font-size: 12px;
}}
QPushButton#Ghost:hover {{ background: {subtle}; color: {fg}; }}

QLineEdit#Args {{
    background: {field}; border: 1px solid {stroke};
    border-radius: 4px; padding: 5px 9px;
    color: {fg}; font-size: 12px;
    font-family: "Cascadia Mono", Consolas, monospace;
}}
QLineEdit#Args:focus {{ border-color: {accent}; }}

/* ---------- 结果表格 ---------- */
QTableWidget#ResultTable {{
    background: {card};
    alternate-background-color: {row_alt};
    gridline-color: {stroke};
    color: {fg};
    font-size: 12px;
    selection-background-color: {accent};
    selection-color: {accent_fg};
}}
QTableWidget#ResultTable::item {{ padding: 5px 8px; border: none; }}
QTableWidget#ResultTable::item:selected {{ background: {accent}; color: {accent_fg}; }}
QHeaderView {{
    background: {head_bg};
    border: none;
}}
QHeaderView::section {{
    background: {head_bg}; color: {fg2};
    padding: 6px 8px;
    border: none; border-right: 1px solid {stroke};
    font-size: 11px; font-weight: 600;
}}
QTableCornerButton::section {{ background: {head_bg}; border: none; }}

/* ---------- 表单 ---------- */
QLabel#FieldLabel {{ font-size: 12px; color: {fg2}; }}
QPlainTextEdit#FormOutput {{
    background: {field}; color: {fg2};
    border: 1px solid {stroke}; border-radius: 8px;
    padding: 8px;
    font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px;
    selection-background-color: {accent};
}}

/* ---------- 输出面板 ---------- */
QFrame#OutputBox {{
    background: {card};
    border: 1px solid {stroke};
    border-radius: 8px;
}}
QPlainTextEdit#Output {{
    background: transparent; color: {fg2};
    border: none; selection-background-color: {accent};
    font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px;
}}

/* ---------- 滚动区 ---------- */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {stroke_strong}; border-radius: 5px; min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: {fg3}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}

/* ---------- 底部状态条 ---------- */
QLabel#StatusText {{ font-size: 11px; color: {fg3}; }}
QFrame#Divider {{ background: {stroke}; max-height: 1px; border: none; }}

/* ---------- 设置页 / 帮助页 ---------- */
QLabel#SectionTitle {{
    font-size: 12px; font-weight: 600; color: {fg};
    padding: 4px 2px 0px 2px;
}}
QLabel#PathText {{
    font-size: 11px; color: {fg3};
    font-family: "Cascadia Mono", Consolas, monospace;
}}
QTextBrowser#HelpDoc {{
    /* 文档正文的颜色由 HTML 自带（会随主题重算），这里只管容器 */
    background: {card};
    border: 1px solid {stroke}; border-radius: 8px;
    padding: 10px 12px;
    color: {fg2};
    font-size: 13px;
    selection-background-color: {accent};
    selection-color: {accent_fg};
}}
QComboBox {{
    background: {field}; color: {fg};
    border: 1px solid {stroke}; border-radius: 4px;
    padding: 5px 10px; font-size: 12px;
    min-height: 20px;
}}
QComboBox:hover {{ border-color: {stroke_strong}; }}
QComboBox:focus {{ border-color: {accent}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background: {card}; color: {fg};
    border: 1px solid {stroke};
    selection-background-color: {accent};
    selection-color: {accent_fg};
    font-size: 12px;
}}
QCheckBox {{ font-size: 12px; color: {fg}; spacing: 8px; }}
"""
    # 兜底夹一遍：传 0（「跟随画面」的存储值）会让所有尺寸乘成 1px，
    # 字直接看不见
    scale = min(2.0, max(0.8, float(scale or 1.0)))
    if abs(scale - 1.0) > 0.001:
        qss = _scale_px(qss, scale)
    return qss


def _rel_time(ts):
    secs = max(0, int(QtCore.QDateTime.currentSecsSinceEpoch() - ts))
    if secs < 60:
        return f"{secs} 秒前"
    if secs < 3600:
        return f"{secs // 60} 分钟前"
    return f"{secs // 3600} 小时前"


def _system_is_dark():
    """读 Windows 的应用主题偏好；读不到就按深色处理（面板的主要使用场
    景）。
    """
    if os.name != "nt":
        return True
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return True


class _ToolCard(QtWidgets.QFrame):
    """一张工具卡片：图标 + 标题 + 说明 + 状态 + 操作。"""

    panel_requested = QtCore.Signal(str)

    def __init__(self, tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.setObjectName("Card")
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred
        )
        self.setProperty("missing", "true" if not tool["exists"] else "false")

        row = QtWidgets.QHBoxLayout(self)
        self._row = row

        icon = QtWidgets.QLabel(_ICONS.get(tool["id"], "•"))
        icon.setObjectName("CardIcon")
        icon.setAlignment(QtCore.Qt.AlignCenter)
        self._icon = icon
        row.addWidget(icon, 0, QtCore.Qt.AlignTop)

        col = QtWidgets.QVBoxLayout()
        col.setSpacing(3)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        title = QtWidgets.QLabel(tool["title"])
        title.setObjectName("CardTitle")
        title.setWordWrap(True)
        head.addWidget(title, 1)
        if tool["submit"]:
            star = QtWidgets.QLabel("※")
            star.setObjectName("Star")
            star.setToolTip("提交项")
            head.addWidget(star, 0, QtCore.Qt.AlignTop)
        col.addLayout(head)

        desc = QtWidgets.QLabel(tool["desc"])
        desc.setObjectName("CardDesc")
        desc.setWordWrap(True)
        col.addWidget(desc)

        col.addSpacing(2)

        foot = QtWidgets.QHBoxLayout()
        foot.setSpacing(6)
        self.status = QtWidgets.QLabel("")
        self.status.setObjectName("CardStatus")
        foot.addWidget(self.status, 1)

        self.has_form = actions.has_form(tool["id"])
        self.panel_btn = QtWidgets.QPushButton("打开")
        self.panel_btn.setObjectName("Primary")
        self.panel_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.panel_btn.setEnabled(tool["exists"])
        self.panel_btn.clicked.connect(
            lambda _c=False: self.panel_requested.emit(tool["id"])
        )
        foot.addWidget(self.panel_btn)
        col.addLayout(foot)

        row.addLayout(col, 1)

        if not tool["exists"]:
            self.status.setText("本机扩展未配置" if tool["local_only"] else "脚本缺失")

        self.resize_parts()

    def resize_parts(self):
        """按当前倍率重设写死的尺寸。

        QSS 管不到 setFixedSize / setContentsMargins；不改这里的话，
        字号放大后图标和边距还是原尺寸，卡片会显得挤。
        """
        self.setMinimumWidth(px(_CARD_MIN_WIDTH))
        self.setMaximumWidth(px(_CARD_MAX_WIDTH))
        self._row.setContentsMargins(px(14), px(13), px(14), px(12))
        self._row.setSpacing(px(12))
        self._icon.setFixedSize(px(40), px(40))
        # 显式指定 emoji 字体：QSS 里的 font-family 会被 QLabel
        # 的字体覆盖，
        # 不显式设的话会落到默认的西文字体，彩色 emoji 就变 monochrome
        # 了。
        emoji_font = QtGui.QFont("Segoe UI Emoji")
        emoji_font.setFamilies(["Segoe UI Emoji", "Segoe UI Symbol", "Segoe UI"])
        emoji_font.setPixelSize(px(17))
        self._icon.setFont(emoji_font)

    def set_status(self, text):
        """表单页执行时把状态同步到卡片。"""
        self.status.setText(text)
        running = "运行" in text or "执行" in text
        self.setProperty("running", "true" if running else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class _CardGrid(QtWidgets.QWidget):
    """按可用宽度自动换列的卡片网格。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred
        )
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(px(_GAP))
        self.cards = []
        self._cols = 0

    def refresh_spacing(self):
        """倍率变了：间距与换列阈值都要跟着走，
        否则卡片间距还是老样子。
        """
        self.grid.setSpacing(px(_GAP))
        self._cols = 0
        self._relayout()

    def set_cards(self, cards):
        self.cards = list(cards)
        self._cols = 0
        self._relayout()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self):
        width = self.width()
        if width < 80 or not self.cards:
            return
        gap = px(_GAP)
        min_width = px(_CARD_MIN_WIDTH)
        cols = max(1, (width + gap) // (min_width + gap))
        if cols == self._cols:
            return
        self._cols = cols
        while self.grid.count():
            self.grid.takeAt(0)
        # 不带 AlignTop：同一行的卡片由 grid 拉到等高，视觉上才齐
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // cols, i % cols)
        total = max(cols, self.grid.columnCount())
        for index in range(total):
            self.grid.setColumnStretch(index, 1 if index < cols else 0)


class _Sidebar(QtWidgets.QWidget):
    """左侧导航：品牌区 + 分组按钮 + 底部帮助/设置。"""

    group_selected = QtCore.Signal(str)
    special_selected = QtCore.Signal(str)

    def __init__(self, groups, icon=None, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(px(214))
        self._icon = icon

        lay = QtWidgets.QVBoxLayout(self)
        self._lay = lay
        lay.setContentsMargins(0, px(16), 0, px(12))
        lay.setSpacing(0)

        brand_row = QtWidgets.QHBoxLayout()
        self._brand_row = brand_row
        brand_row.setContentsMargins(px(16), 0, px(16), 0)
        brand_row.setSpacing(px(10))
        logo = QtWidgets.QLabel()
        self._logo = logo
        if icon is not None and not icon.isNull():
            logo.setPixmap(icon.pixmap(QtCore.QSize(px(30), px(30))))
        else:
            logo.setText("工")
            logo.setAlignment(QtCore.Qt.AlignCenter)
        logo.setFixedSize(px(34), px(34))
        brand_row.addWidget(logo, 0)
        texts = QtWidgets.QVBoxLayout()
        texts.setSpacing(0)
        name = QtWidgets.QLabel("LaTeX 工具箱")
        name.setObjectName("Brand")
        sub = QtWidgets.QLabel("笔记维护工具集")
        sub.setObjectName("BrandSub")
        texts.addWidget(name)
        texts.addWidget(sub)
        brand_row.addLayout(texts, 1)
        lay.addLayout(brand_row)
        lay.addSpacing(14)

        self.buttons = {}
        for i, group in enumerate(groups):
            btn = QtWidgets.QPushButton(group)
            btn.setObjectName("NavBtn")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(QtCore.Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda _c=False, value=group: self.group_selected.emit(value)
            )
            lay.addWidget(btn)
            self.buttons[group] = btn
            if i == 0:
                btn.setChecked(True)

        lay.addStretch(1)
        line = QtWidgets.QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        lay.addWidget(line)
        lay.addSpacing(6)

        # 「工具」与「其他」之间的分隔：让底部的帮助/设置不像是又一个分
        # 组
        cap = QtWidgets.QLabel("其他")
        cap.setObjectName("NavGroup")
        lay.addWidget(cap)

        # 帮助与设置：和分组按钮同款，但不走 group_selected。
        # 不用 emoji —— 齿轮与扳手在 Segoe UI Emoji
        # 下分别是紫灰色齿轮和浅色扳手，
        # 浅色主题里几乎看不见。纯文字更稳，换机器也不会变样。
        self.special_buttons = {}
        for key, text in (("帮助", "使用帮助"), ("设置", "设置")):
            btn = QtWidgets.QPushButton(text)
            btn.setObjectName("NavBtn")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(QtCore.Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self.special_selected.emit(k))
            lay.addWidget(btn)
            self.special_buttons[key] = btn

        # 主题切换只放在设置页 —— 侧栏底部只留「帮助 / 设置」两个入口。

    def resize_parts(self):
        """倍率变了：侧栏宽、品牌区留白、Logo 尺寸一起改。"""
        self.setFixedWidth(px(214))
        self._lay.setContentsMargins(0, px(16), 0, px(12))
        self._brand_row.setContentsMargins(px(16), 0, px(16), 0)
        self._brand_row.setSpacing(px(10))
        self._logo.setFixedSize(px(34), px(34))
        if self._icon is not None and not self._icon.isNull():
            self._logo.setPixmap(self._icon.pixmap(QtCore.QSize(px(30), px(30))))

    def select(self, group):
        """选中某个分组按钮。

        组按钮和特殊按钮（帮助/设置）分属两个 QButtonGroup，
        autoExclusive
        不会互相取消，所以这里要手动把另一边清掉 —— 否则会出现
        「核心工具」和「运行监测」同时显示选中态。
        """
        btn = self.buttons.get(group)
        if btn is not None:
            btn.setChecked(True)
        for other, other_btn in self.buttons.items():
            if other != group:
                other_btn.setChecked(False)
        for other in self.special_buttons.values():
            other.setChecked(False)

    def select_special(self, key):
        """选中帮助或设置按钮，其余全部取消。"""
        btn = self.special_buttons.get(key)
        if btn is not None:
            btn.setChecked(True)
        for other in self.special_buttons.values():
            if other is not btn:
                other.setChecked(False)
        for other in self.buttons.values():
            other.setChecked(False)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(_WINDOW_TITLE)
        self.tools = core.describe_tools()
        self.cards = {}
        # 打开过的工具面板：切换工具页时只摘下来藏好，不销毁 ——
        # 表单值、结果、正在跑的子进程都靠它留着。
        self._panels = {}
        self._workspace_server = None
        self.groups = []
        for tool in self.tools:
            if tool["group"] not in self.groups:
                self.groups.append(tool["group"])
        # 配置：主题偏好与字号缩放。0 表示「跟随画面」
        # ——按屏幕物理密度自动定档，
        # 高 DPI 屏开箱就是合适大小，普通屏仍是原样。
        self._config = config.load()
        self._theme_pref = self._config.get("theme", "auto")
        self._font_scale = float(self._config.get("font_scale", 0.0) or 0.0)
        self._dark = _system_is_dark()
        self._help_back = None
        self._apply_scale_value()

        root = QtWidgets.QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        shell = QtWidgets.QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self.icon = _app_icon()
        if not self.icon.isNull():
            self.setWindowIcon(self.icon)
        self.sidebar = _Sidebar(self.groups, self.icon)
        self.sidebar.group_selected.connect(self._on_sidebar_group)
        self.sidebar.special_selected.connect(self._on_sidebar_special)
        shell.addWidget(self.sidebar)

        right = QtWidgets.QWidget()
        right_lay = QtWidgets.QVBoxLayout(right)
        right_lay.setContentsMargins(24, 16, 24, 12)
        right_lay.setSpacing(10)
        right_lay.addLayout(self._build_toolbar())

        self.stack = QtWidgets.QStackedWidget()
        right_lay.addWidget(self.stack, 1)

        self.detail_host = QtWidgets.QWidget()
        self.detail_lay = QtWidgets.QVBoxLayout(self.detail_host)
        self.detail_lay.setContentsMargins(0, 2, 6, 2)
        self.detail_lay.setSpacing(8)
        self.stack.addWidget(self.detail_host)

        bottom = QtWidgets.QHBoxLayout()
        bottom.setSpacing(8)
        self.status_text = QtWidgets.QLabel(f"工作区 {core.WORKSPACE}")
        self.status_text.setObjectName("StatusText")
        bottom.addWidget(self.status_text, 1)
        self.count_text = QtWidgets.QLabel(f"{len(self.tools)} 个工具")
        self.count_text.setObjectName("StatusText")
        bottom.addWidget(self.count_text)
        right_lay.addLayout(bottom)

        shell.addWidget(right, 1)

        self._build_pages()
        self.show_group(self.groups[0])
        self.apply_theme()
        self.apply_font_scale(self._font_scale)
        self._fit_window()

    # 构建

    def _apply_scale_value(self):
        """算出界面倍率。0 = 跟随画面，其余为用户手选档位。"""
        global _UI_SCALE
        base = self._font_scale if self._font_scale > 0 else dpi_scale()
        _UI_SCALE = min(2.0, max(0.8, text_scale() * base))

    def _fit_window(self):
        """按可用屏幕定初始窗口大小。

        写死 1200×780 在 150% 缩放的 1366×768 屏上（逻辑只有 911×512）
        会直接超出屏幕，标题栏跑到屏幕外就拖不动了。取可用区域的六成，
        再夹在设计范围内。
        """
        app = QtWidgets.QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            self.resize(px(1200), px(780))
            return
        avail = screen.availableGeometry()
        width = min(px(1200), int(avail.width() * 0.82))
        height = min(px(780), int(avail.height() * 0.86))
        self.resize(max(px(880), width), max(px(560), height))
        # 居中，且保证不出屏
        self.move(
            avail.left() + (avail.width() - self.width()) // 2,
            avail.top() + (avail.height() - self.height()) // 2,
        )
        self.setMaximumSize(avail.width(), avail.height())

    def _build_toolbar(self):
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(12)
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(1)
        self.page_title = QtWidgets.QLabel("")
        self.page_title.setObjectName("PageTitle")
        self.page_desc = QtWidgets.QLabel("")
        self.page_desc.setObjectName("PageDesc")
        self.page_desc.setWordWrap(True)
        left.addWidget(self.page_title)
        left.addWidget(self.page_desc)
        bar.addLayout(left, 1)

        self.search = QtWidgets.QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText("搜索工具 · 按 / 聚焦")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(px(260))
        self.search.textChanged.connect(self.apply_filter)
        bar.addWidget(self.search, 0, QtCore.Qt.AlignVCenter)

        workspace_btn = QtWidgets.QPushButton("工作区总览")
        workspace_btn.setObjectName("Secondary")
        workspace_btn.clicked.connect(self.open_workspace)
        bar.addWidget(workspace_btn, 0, QtCore.Qt.AlignVCenter)

        # 右上角常驻一个「?」：按当前页面给对应帮助（工具页 → 该工具，
        # 分组页 → 本板块全部工具）。点完它会变成返回键。
        self.context_help = QtWidgets.QPushButton("?")
        self.context_help.setObjectName("IconBtn")
        self.context_help.setFixedSize(px(30), px(30))
        self.context_help.setCursor(QtCore.Qt.PointingHandCursor)
        self.context_help.setToolTip("查看当前页面相关帮助（F1）")
        self.context_help.clicked.connect(self.open_context_help)
        bar.addWidget(self.context_help, 0, QtCore.Qt.AlignVCenter)
        return bar

    def open_workspace(self):
        import threading
        import webbrowser

        from panel_gui import Server

        if self._workspace_server is None:
            try:
                server = Server(("127.0.0.1", 0), workspace_only=True)
            except OSError as exc:
                self.toast(f"无法启动工作区总览：{exc}")
                return
            try:
                threading.Thread(target=server.serve_forever, daemon=True).start()
            except RuntimeError:
                server.server_close()
                self.toast("无法启动工作区总览服务")
                return
            self._workspace_server = server
        url = f"http://127.0.0.1:{self._workspace_server.server_port}/workspace"
        try:
            if webbrowser.open(url):
                return
        except OSError:
            pass
        self.toast(f"请在浏览器打开 {url}")

    def closeEvent(self, event):
        if self._workspace_server is not None:
            self._workspace_server.shutdown()
            self._workspace_server.server_close()
            self._workspace_server = None
        super().closeEvent(event)

    def _build_pages(self):
        self.pages = {}
        self.group_cards = {}
        self.grids = {}
        for group in self.groups:
            page = QtWidgets.QWidget()
            lay = QtWidgets.QVBoxLayout(page)
            lay.setContentsMargins(0, 4, 6, 4)
            lay.setSpacing(0)
            scroll = QtWidgets.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            inner = QtWidgets.QWidget()
            inner_lay = QtWidgets.QVBoxLayout(inner)
            inner_lay.setContentsMargins(0, 0, 0, 8)
            grid = _CardGrid()
            self.grids[group] = grid
            inner_lay.addWidget(grid)
            inner_lay.addStretch(1)
            scroll.setWidget(inner)
            lay.addWidget(scroll)

            cards = []
            for tool in self.tools:
                if tool["group"] != group:
                    continue
                card = _ToolCard(tool)
                card.panel_requested.connect(self.open_panel)
                self.cards[tool["id"]] = card
                cards.append(card)
            grid.set_cards(cards)
            self.group_cards[group] = cards
            self.pages[group] = page
            self.stack.addWidget(page)

        # 帮助页与设置页：不是分组，但同样占一个栈页
        self.help_page = pages.HelpPage(_TOKENS["dark" if self._dark else "light"])
        self.stack.addWidget(self.help_page)
        self.settings_page = pages.SettingsPage(self)
        self.stack.addWidget(self.settings_page)

    # 主题

    def apply_theme(self, preference=None):
        """应用主题。preference 为
        auto/dark/light；不给就用当前状态。
        """
        if preference is None:
            preference = self._theme_pref
        if preference == "auto":
            dark = _system_is_dark()
        elif preference == "light":
            dark = False
        else:
            dark = True
        self._dark = dark
        tokens = _TOKENS["dark" if dark else "light"]
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.setStyleSheet(_build_qss(tokens, _UI_SCALE))
        # 帮助文档是磁盘 HTML，颜色按当前主题重算一遍
        if hasattr(self, "help_page"):
            self.help_page.set_dark(dark)
        palette = self.palette()
        palette.setColor(QtGui.QPalette.Window, QtGui.QColor(tokens["bg"]))
        palette.setColor(QtGui.QPalette.WindowText, QtGui.QColor(tokens["fg"]))
        self.setPalette(palette)

    def apply_font_scale(self, scale):
        """改界面字号。scale=0 表示跟随画面（按屏幕密度自动），>0
        为用户档位。

        倍率一路管到三处：QSS（字号与全部间距）、app 默认字体（菜单、
        消息框这些不吃 QSS 的部分）、以及写死尺寸的控件（侧栏宽、
        卡片图标、
        搜索框）。三处不一起动就会出现「字大了但框没大」的挤压。
        """
        scale = float(scale)
        if scale > 0:
            scale = min(1.6, max(0.8, scale))
        self._font_scale = 0.0 if scale <= 0 else scale
        self._apply_scale_value()

        app = QtWidgets.QApplication.instance()
        tokens = _TOKENS["dark" if self._dark else "light"]
        if app is not None:
            app.setStyleSheet(_build_qss(tokens, _UI_SCALE))
        font = QtGui.QFont("Segoe UI Variable Text", 9)
        font.setFamilies(["Segoe UI Variable Text", "Microsoft YaHei UI", "Segoe UI"])
        font.setPointSizeF(max(7.0, 9.0 * _UI_SCALE))
        if app is not None:
            app.setFont(font)

        self._resize_fixed_parts()
        if hasattr(self, "help_page"):
            self.help_page.set_ui_scale(_UI_SCALE)

    def _resize_fixed_parts(self):
        """重设写死尺寸的控件。QSS 管不到 setFixedSize /
        setContentsMargins。
        """
        self.sidebar.setFixedWidth(px(214))
        self.search.setFixedWidth(px(260))
        if hasattr(self, "context_help"):
            self.context_help.setFixedSize(px(30), px(30))
        self.sidebar.resize_parts()
        for card in self.cards.values():
            card.resize_parts()
        for grid in getattr(self, "grids", {}).values():
            grid.refresh_spacing()
        # 工具页不重建：面板留着进度和正在跑的任务，
        # 只把写死的尺寸补一遍。
        # 之前这里先清再重开，改一次字号就把手上的活全丢了。
        for panel in getattr(self, "_panels", {}).values():
            panel.resize_parts()

    def reset_column_widths(self):
        """让所有已打开的结果表忘掉记住的列宽
        （设置页那个按钮调这里）。
        """
        for panel in getattr(self, "_panels", {}).values():
            panel.reset_column_widths()

    def toggle_theme(self):
        """主题按钮：在 深色/浅色 之间切，并把选择记住。"""
        new_pref = "light" if self._dark else "dark"
        self._theme_pref = new_pref
        if not config.update(theme=new_pref):
            self.toast("主题保存失败，重启后可能恢复原值")
        self.apply_theme(preference=new_pref)

    # 交互

    def _detach_detail(self):
        """把工具页的控件从布局里摘下，但不销毁面板本身。

        以前这里是 deleteLater：点「返回工具列表」
        等于把面板连同表单里填的值、
        结果表、还在跑的子进程一起扔掉，回来只能从头再来。现在 FormPanel
        一律
        留在 `self._panels` 里，摘下来只是藏起来。
        """
        while self.detail_lay.count():
            item = self.detail_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                if not isinstance(widget, actions.FormPanel):
                    widget.deleteLater()
                continue
            sub = item.layout()
            if sub is not None:
                while sub.count():
                    child = sub.takeAt(0).widget()
                    if child is not None:
                        child.hide()
                        child.setParent(None)
                        child.deleteLater()
                sub.deleteLater()

    def open_panel(self, key):
        self._leave_help()
        tool = next((title for title in self.tools if title["id"] == key), None)
        if tool is None:
            return
        current_tool = getattr(self, "_current_tool", None)
        if (
            current_tool is not None
            and current_tool["id"] == key
            and self.stack.currentWidget() is self.detail_host
        ):
            return

        panel = self._panels.get(key)
        if panel is None:
            panel = actions.build(key, tool)
            if panel is None:
                self.toast("该工具还没有可视化面板，先用控制台")
                return
            panel.status_changed.connect(
                lambda text, cid=key: self.cards[cid].set_status(text)
            )
            self._panels[key] = panel

        self._detach_detail()

        back = QtWidgets.QPushButton("← 返回工具列表")
        back.setObjectName("Secondary")
        back.setCursor(QtCore.Qt.PointingHandCursor)
        back.setMinimumWidth(px(132))
        back.setMinimumHeight(px(32))
        back.clicked.connect(self.close_panel)

        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(back)
        row.addStretch(1)
        # 不再单放「? 查看帮助」：右上角那个「?」已覆盖，
        # 且它点完会变成返回键
        self.detail_lay.addLayout(row)
        self.detail_lay.addWidget(panel, 1)
        panel.show()

        self._current_tool = tool
        self.stack.setCurrentWidget(self.detail_host)
        self.page_title.setText(tool["title"])
        # 工具页不放副标题：横线上面那行小字多余，留白反而更清爽
        self.page_desc.setText("")
        # 侧栏高亮跟着工具所属的分组走，别停在「帮助」或「设置」上
        group = tool.get("group")
        if group:
            self.sidebar.select(group)

    def close_panel(self):
        self._current_tool = None
        self._help_back = None
        if hasattr(self, "context_help"):
            self._set_context_help(back=False)
        self._detach_detail()
        group = getattr(self, "_current_group", self.groups[0])
        self.stack.setCurrentWidget(self.pages[group])
        self.page_title.setText(group)
        # 分组页不放副标题：下面几张卡已经把工具列全了，再罗列一遍是重复
        self.page_desc.setText("")
        # 回到分组页，侧栏高亮也跟着回去
        self.sidebar.select(group)

    def showEvent(self, event):
        super().showEvent(event)
        # 窗口创建后才能取到 hwnd；再延一拍执行，确保盖在 Qt
        # 自己设图标之后
        path = _icon_path()
        if path is not None:
            QtCore.QTimer.singleShot(0, lambda: _apply_win32_icons(self, path))
        # 多显示器 DPI 不同：拖到另一块屏要按新屏重算自动档
        handle = self.windowHandle()
        if handle is not None and not getattr(self, "_screen_hooked", False):
            handle.screenChanged.connect(self._on_screen_changed)
            self._screen_hooked = True

    def _on_screen_changed(self, _screen):
        if self._font_scale <= 0:
            self.apply_font_scale(0.0)
            self._fit_window()

    def _on_sidebar_group(self, group):
        self._leave_help()
        self.show_group(group)

    def _on_sidebar_special(self, key):
        self._leave_help()
        self.show_special(key)

    def show_group(self, group):
        if self.search.text().strip():
            self.search.clear()
        page = self.pages.get(group)
        if page is None:
            return
        self._current_group = group
        self.stack.setCurrentWidget(page)
        self.page_title.setText(group)
        # 分组页不放副标题：下面几张卡已经把工具列全了，再罗列一遍是重复
        self.page_desc.setText("")
        self.sidebar.select(group)

    def show_tool_help(self, tool):
        """跳到帮助页并直接打开这个工具那篇。"""
        slug = tool.get("help")
        if not slug:
            return
        self.show_special("帮助", title="帮助：" + tool["title"])
        self.help_page.show_doc(slug + ".html")

    def show_group_help(self, group):
        """板块级帮助：这个分组下所有工具的清单与入口。"""
        slug = core.GROUP_SLUGS.get(group)
        if not slug:
            return
        self.show_special("帮助", title="帮助：" + group)
        self.help_page.show_doc(slug + ".html")

    def open_context_help(self):
        """右上角按钮：进帮助，或从帮助返回。

        从工具页/分组页点进来时把「来处」记下，按钮同时换成「←」；
        再点一下
        回到原页面。原先两个按钮各管一头，点完「?」后再点一次只是把标题
        换回「使用帮助」，什么都没发生 —— 那个按钮没有存在意义。
        """
        if self._help_back is not None:
            self._help_back()
            return

        current = self.stack.currentWidget()
        tool = getattr(self, "_current_tool", None)
        if current is self.detail_host and tool is not None:
            self._remember_help_origin()
            self.show_tool_help(tool)
        elif current in self.pages.values():
            self._remember_help_origin()
            self.show_group_help(getattr(self, "_current_group", self.groups[0]))
        else:
            # 本来就在帮助页：回总览即可，不需要「返回」
            self.show_special("帮助")
            self.help_page.show_doc("index.html")

    def _leave_help(self):
        """从任何别的入口离开帮助页，都把「返回」状态作废 ——
        否则侧栏跳到分组页后按钮还写着「←」，
        点它会跳回早已不相关的地方。
        """
        if self._help_back is None:
            return
        self._help_back = None
        self._set_context_help(back=False)

    def _remember_help_origin(self):
        """记下离开时的页面、标题与侧栏状态，返回按钮据此还原。"""
        widget = self.stack.currentWidget()
        title = self.page_title.text()
        desc = self.page_desc.text()
        special = next(
            (
                k
                for k, value in self.sidebar.special_buttons.items()
                if value.isChecked()
            ),
            None,
        )
        group = getattr(self, "_current_group", None)

        def restore():
            self.stack.setCurrentWidget(widget)
            self.page_title.setText(title)
            self.page_desc.setText(desc)
            self._help_back = None
            self._set_context_help(back=False)
            if special is not None:
                self.sidebar.select_special(special)
            elif group is not None:
                self.sidebar.select(group)

        self._help_back = restore
        self._set_context_help(back=True)

    def _set_context_help(self, back):
        """把「?」换成「←」，或换回来。"""
        btn = self.context_help
        btn.setText("←" if back else "?")
        btn.setToolTip("返回刚才的页面" if back else "查看当前页面相关帮助（F1）")

    def show_special(self, key, title=None):
        """切到帮助页或设置页。"""
        if self.search.text().strip():
            self.search.clear()
        if key == "帮助":
            self.stack.setCurrentWidget(self.help_page)
            self.page_title.setText(title or "使用帮助")
            self.page_desc.setText("")
            self.sidebar.select_special("帮助")
        else:
            self.stack.setCurrentWidget(self.settings_page)
            self.page_title.setText("设置")
            self.page_desc.setText("")
            self.sidebar.select_special("设置")

    def apply_filter(self, text):
        if text.strip() and self.stack.currentWidget() is self.detail_host:
            self.close_panel()
        query = text.strip().lower()
        if not query:
            # 回到当前组
            for group, cards in self.group_cards.items():
                self.pages[group].findChild(_CardGrid).set_cards(cards)
            current = self.stack.currentWidget()
            for group, page in self.pages.items():
                if page is current:
                    self.page_title.setText(group)
                    self.page_desc.setText("")
                    break
            self.sidebar.show()
            return

        matched = []
        for tool in self.tools:
            hay = " ".join(
                (tool["title"], tool["desc"], tool["script"], tool["group"])
            ).lower()
            if query in hay:
                matched.append(self.cards[tool["id"]])

        # 用当前页承载搜索结果，其余页清空，避免控件在多个布局间反复搬
        current = self.stack.currentWidget()
        grid = current.findChild(_CardGrid)
        for group, page in self.pages.items():
            if page is not current:
                page.findChild(_CardGrid).set_cards([])
        grid.set_cards(matched)
        self.page_title.setText("搜索结果")
        self.page_desc.setText(f"“{text.strip()}” 命中 {len(matched)} 个工具")
        if not matched:
            self.page_desc.setText(f"“{text.strip()}” 没有匹配的工具")

    def toast(self, text, bad=False):
        self.status_text.setText(text)
        tokens = _TOKENS["dark" if self._dark else "light"]
        color = tokens["bad"] if bad else tokens["fg2"]
        self.status_text.setStyleSheet(f"color: {color};")

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key_Slash and not self.search.hasFocus():
            self.search.setFocus()
            self.search.selectAll()
            return
        if event.key() == QtCore.Qt.Key_Escape:
            if self.search.text():
                self.search.clear()
            elif self._help_back is not None:
                self._help_back()
            elif self.stack.currentWidget() is self.detail_host:
                self.close_panel()
            return
        if event.key() == QtCore.Qt.Key_F1:
            # 与右上角那个按钮同一条路径：进帮助 / 从帮助返回
            self.open_context_help()
            return
        # Ctrl+1~6 跳组；Ctrl+, 打开设置
        if event.modifiers() & QtCore.Qt.ControlModifier:
            key = event.key()
            if key == QtCore.Qt.Key_Comma:
                self.show_special("设置")
                return
            if QtCore.Qt.Key_1 <= key <= QtCore.Qt.Key_9:
                index = key - QtCore.Qt.Key_1
                if index < len(self.groups):
                    self.show_group(self.groups[index])
                    return
        super().keyPressEvent(event)


def _icon_path():
    """图标文件路径。打包后在解包目录里，源码运行时在 src/ 下。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parent.parent / "resources"
    for name in ("tools.ico", "tools.png"):
        path = base / name
        if path.is_file():
            return path
    return None


def _app_icon():
    """应用图标。

    打包时 `--icon` 只改 exe 自身的 PE 资源（资源管理器里看到的那个），
    **标题栏与任务栏的图标来自 QWidget.windowIcon**，不设就是 Qt
    的默认图标。
    """
    path = _icon_path()
    return QtGui.QIcon(str(path)) if path else QtGui.QIcon()


def _apply_win32_icons(win, path):
    """把窗口标题栏与任务栏的图标换成自己的。

    两个坑：
    1. **标题栏用的是窗口类的图标**（GetClassLongPtr(GCLP_HICON)），Qt
       建类时
       放的是它自己的默认图标，只调 setWindowIcon 换不掉 —— 得改类图标。
    2. Qt 的 setWindowIcon 只设了 ICON_BIG，标题栏在 Vista+ 优先取
       ICON_BIG2，
       缺了就退回系统默认图标。三个尺寸都要补。
    判据用 GetClassLongPtr 读：Qt 窗口上 WM_GETICON 读不回来，
    不代表没设上。
    """
    if sys.platform != "win32" or path is None:
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = int(win.winId())
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x007F
        GWL_HICON = -14
        ICON_SMALL, ICON_BIG, ICON_BIG2 = 0x00, 0x01, 0x31

        def load(size):
            return user32.LoadImageW(
                None, str(path), IMAGE_ICON, size, size, LR_LOADFROMFILE
            )

        big = load(32)
        small = load(16)
        if big:
            user32.SetClassLongPtrW(hwnd, GWL_HICON, big)  # 标题栏
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG2, big)
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big)
        if small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, small)
    except Exception:
        pass


def _claim_taskbar_identity():
    """设 AppUserModelID。

    **故意不启用**：设了之后 Windows 11 任务栏改为取窗口级图标
    （WM_GETICON），而 Qt 会吞掉外部发的 WM_SETICON，取不到就显示
    Windows 的默认图标（一张白纸）。不设的话，任务栏直接用 exe 资源里
    的图标 —— 那份是对的。标题栏另走「改窗口类图标」的路子。
    """
    return


def _excepthook(exc_type, exc, tb):
    """未捕获的 Python 异常兜底。

    GUI 程序没有 stderr，异常默认被静默吞掉 —— 表现是「点了没反应、
    应用挂住」，
    很难查。这里落盘 + 弹窗，让问题看得见。
    """
    import traceback

    text = "".join(traceback.format_exception(exc_type, exc, tb))
    log = _error_log_path()
    try:
        with open(log, "a", encoding="utf-8", errors="replace", newline="") as fh:
            fh.write(text + "\n")
    except OSError:
        pass
    try:
        QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        QtWidgets.QMessageBox.critical(
            None, "面板出错了", text[-1200:] + "\n\n已写入 " + str(log)
        )
    except Exception:
        pass


# 单实例
#
# 两个面板同时开着会互相干扰：同一个工具能在两边各跑一份，
# 配置文件（列宽、
# 设置）也会互相覆盖。所以进程层面只留一个，
# 再开就把已经有的那个叫到前面。
#
# 实现用命名互斥体而不是「查进程名」：进程名可以被改，互斥体由内核持有，
# 进程一退出（包括崩溃）就自动释放，不会留下假的「已经在运行」。

#: `Local\` = 只在本用户会话内互斥。同一台机器两个用户各开一个互不干扰，
#: 用 `Global\` 反而会让第二个用户永远打不开。
MUTEX_NAME = "Local\\LaTeX-Toolbox-Panel"
_ERROR_ALREADY_EXISTS = 183
_SINGLETON_HANDLE = None  # 模块级持有：只要进程活着，互斥体就在


def _pid_file():
    """第一个实例把 pid 写在设置目录里，第二个靠它精确找到那个窗口。

    比可执行文件路径可靠：venv 里的 python.exe 只是个 shim，
    进程的真实映像
    是基础解释器，比路径会全部落空；pid 没有这个问题。
    """
    try:
        import panel_config

        return Path(panel_config.CONFIG_PATH).parent / "_panel.pid"
    except Exception:  # noqa: BLE001 —— 拿不到落点就别记，不影响互斥
        return None


def _claim_single_instance():
    """抢单实例。抢到了返回 True，已有实例在跑返回 False。

    `PANEL_ALLOW_MULTI=1` 可以放行 —— 改代码时要同时开新旧两份对比，
    没有这个开关就只能先杀掉正在用的那个。
    """
    global _SINGLETON_HANDLE
    if os.name != "nt" or os.environ.get("PANEL_ALLOW_MULTI") == "1":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = [
            wintypes.LPCVOID,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        already = ctypes.get_last_error() == _ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001 —— 拿不到 API 就放行，别把面板锁死
        return True

    if not handle:
        return True
    if already:
        try:
            kernel32.CloseHandle(handle)
        except Exception:  # noqa: BLE001
            pass
        return False
    _SINGLETON_HANDLE = handle
    path = _pid_file()
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass
    return True


def _peer_pid():
    """读第一个实例记下的 pid；没有或读坏了返回 None。"""
    path = _pid_file()
    if path is None:
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _find_panel_window(pid=None):
    """找已经打开的那个面板窗口，返回 hwnd；没有则 None。

    优先认 pid（见 `_pid_file`）。pid 对不上时退回只看标题 ——
    那对应两种瞬态：
    窗口刚建好、pid 还没落盘；或者上一次异常退出留下了别的 pid。
    标题以外唯一排除的是「自己」，避免把本进程的窗口当成别人的。
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
    except Exception:  # noqa: BLE001
        return None

    # 64 位上 HWND 是 8 字节：不声明 argtypes，ctypes 按 32 位 int 传，
    # 高位被截断 —— 窗口找得到，叫不到前面。
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    mine = os.getpid()
    exact = []
    loose = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_cb(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value != _WINDOW_TITLE:
            return True
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == mine:
            return True
        if pid is not None and owner.value == pid:
            exact.append(hwnd)
        else:
            loose.append(hwnd)
        return True

    user32.EnumWindows(enum_cb, 0)
    if exact:
        return exact[0]
    return loose[0] if loose else None


def _activate_running_instance():
    """把已有窗口叫到前面。返回是否成功。"""
    hwnd = _find_panel_window(_peer_pid())
    if not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE：最小化了也拉回来
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:  # noqa: BLE001
        return False


def _warn_already_running():
    """叫不出窗口时至少说一句 —— 双击图标毫无反应最让人困惑。"""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None,
            "LaTeX 工具箱已经在运行了。\n请切换到已经打开的那个窗口。",
            _WINDOW_TITLE,
            0x40,
        )  # MB_ICONINFORMATION
    except Exception:  # noqa: BLE001
        pass


def main():
    if not _claim_single_instance():
        if not _activate_running_instance():
            _warn_already_running()
        return 0
    _claim_taskbar_identity()
    sys.excepthook = _excepthook
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName(_WINDOW_TITLE)
    app.setStyle("Fusion")
    font = QtGui.QFont("Segoe UI Variable Text", 9)
    font.setFamilies(["Segoe UI Variable Text", "Microsoft YaHei UI", "Segoe UI"])
    app.setFont(font)
    icon = _app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    win = MainWindow()
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001 —— 兜底只为留下痕迹
        import traceback

        _text = traceback.format_exc()
        _log = _error_log_path()
        try:
            with open(_log, "a", encoding="utf-8", errors="replace", newline="") as _fh:
                _fh.write(_text + "\n")
        except OSError:
            pass
        try:
            QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
            QtWidgets.QMessageBox.critical(
                None, "面板启动失败", _text[-1500:] + "\n\n已写入 " + str(_log)
            )
        except Exception:
            pass
        sys.exit(1)
