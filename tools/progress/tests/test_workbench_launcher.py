"""启动配置隔离回归：python -m unittest discover -s progress/tests -p
test_workbench_launcher.py。
"""

import contextlib
import io
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

_PROJECT = Path(__file__).resolve().parents[3]
_TOOLS = _PROJECT / "tools"
sys.path.insert(0, str(_TOOLS / "progress"))
sys.path.insert(0, str(_PROJECT / "src"))
import launcher
import workbench_launcher as workbench_launcher


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="workbench startup ")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.root = self.base / "shelf with spaces"
        self.book = self.make_book(self.root, "Probe")
        self.config = self.base / "local.json"
        self.data = workbench_launcher.defaults() | {"root": "shelf with spaces"}
        workbench_launcher.save_config(self.data, self.config)

    def make_book(self, root, name):
        book = root / name
        (book / "Materials/C1/N1").mkdir(parents=True)
        (book / "unit.tex").write_text("正文\n", encoding="utf-8")
        (book / "Probe_Content.md").write_text(
            "| 目编号 | TeX | 资料目录 |\n|---|---|---|\n| C1/N1 | unit.tex | Materials/C1/N1 |\n",
            encoding="utf-8",
        )
        return book

    def drive(self, answers):
        with patch.object(sys, "stdin", io.StringIO(answers)), patch.object(
            workbench_launcher.webbrowser,
            "open",
            side_effect=AssertionError("不得打开浏览器"),
        ), contextlib.redirect_stdout(io.StringIO()) as output:
            status = workbench_launcher.panel(self.config, True)
        return status, output.getvalue()

    def free_port(self):
        with socket.socket() as pick:
            pick.bind(("127.0.0.1", 0))
            return pick.getsockname()[1]

    def test_config_and_root_permissions(self):
        self.assertEqual(workbench_launcher.load_config(self.config), self.data)
        self.assertEqual(
            workbench_launcher.root_path(self.data["root"], self.config),
            self.root.resolve(),
        )
        self.assertEqual(self.data["port"], 7656)
        self.assertFalse(workbench_launcher.defaults()["allow_write"])
        self.assertEqual(workbench_launcher.defaults()["write_books"], [])
        self.assertEqual(workbench_launcher.defaults()["write_root"], "")
        old = self.data | {
            "allow_open": True,
            "allow_write": True,
            "write_books": ["Probe"],
        }
        other = self.base / "second shelf"
        self.make_book(other, "Other")
        changed = workbench_launcher.change_root(old, str(other), self.config)
        self.assertFalse(changed["allow_open"])
        self.assertFalse(changed["allow_write"])
        self.assertEqual(changed["write_books"], [])
        self.assertEqual(
            workbench_launcher.change_root(old, str(self.root), self.config)[
                "write_books"
            ],
            ["Probe"],
        )

    def test_bad_paths_and_registration(self):
        for bad in (
            "",
            str(self.book / "unit.tex"),
            str(self.base / "missing"),
            str(self.base),
        ):
            with self.subTest(root=bad), self.assertRaises((ValueError, OSError)):
                workbench_launcher.root_path(bad, self.config)
        for bad in (
            "relative.exe",
            str(self.base / "missing.exe"),
            str(self.book / "unit.tex"),
        ):
            with self.subTest(texstudio=bad), self.assertRaises(ValueError):
                workbench_launcher.checked(self.data | {"texstudio": bad})
        second = self.book / "Second_Content.md"
        second.write_bytes((self.book / "Probe_Content.md").read_bytes())
        with self.assertRaisesRegex(ValueError, "登记入口不唯一"):
            workbench_launcher.root_path(str(self.root), self.config)
        second.unlink()
        (self.book / "unit.tex").unlink()
        with self.assertRaisesRegex(ValueError, "绑定无效"):
            workbench_launcher.root_path(str(self.root), self.config)

    def test_registration_symlink_escape(self):
        outside = self.base / "outside.md"
        outside.write_bytes((self.book / "Probe_Content.md").read_bytes())
        entry = self.book / "Probe_Content.md"
        original = entry.read_bytes()
        entry.unlink()
        try:
            entry.symlink_to(outside)
        except OSError:
            entry.write_bytes(original)
            self.skipTest("系统未授予符号链接创建权限")
        with self.assertRaisesRegex(ValueError, "越过书界"):
            workbench_launcher.root_path(str(self.root), self.config)

    @unittest.skipUnless(os.name == "nt", "目录junction仅Windows适用")
    def test_registered_tex_through_junction_escape(self):
        from _winapi import CreateJunction

        outside = self.base / "external chapter"
        outside.mkdir()
        external = outside / "unit.tex"
        external.write_text("外部哨兵", encoding="utf-8", newline="")
        link = self.book / "linked-chapter"
        CreateJunction(str(outside.resolve()), str(link))
        self.addCleanup(link.rmdir)
        self.assertEqual(link.resolve(), outside.resolve())
        entry = self.book / "Probe_Content.md"
        contents = entry.read_text(encoding="utf-8")
        entry.write_text(
            contents.replace("unit.tex", "linked-chapter/unit.tex"),
            encoding="utf-8",
            newline="",
        )
        real_open = Path.open

        def guarded_open(path, *args, **kwargs):
            if path in (external, link / "unit.tex"):
                self.fail("不得读取越过书界的登记正文")
            return real_open(path, *args, **kwargs)

        with patch.object(Path, "open", guarded_open), self.assertRaisesRegex(
            ValueError, "越过书界"
        ):
            workbench_launcher.root_path(str(self.root), self.config)
        self.assertEqual(external.read_bytes(), "外部哨兵".encode("utf-8"))

    def test_corrupt_and_atomic_failure(self):
        self.config.write_text("{坏配置", encoding="utf-8")
        original = self.config.read_bytes()
        status, output = self.drive("")
        self.assertEqual(status, 2)
        self.assertIn("原文件保留", output)
        self.assertEqual(self.config.read_bytes(), original)
        workbench_launcher.save_config(self.data, self.config)
        with patch.object(
            workbench_launcher.os, "replace", side_effect=OSError("模拟替换失败")
        ), self.assertRaises(OSError):
            workbench_launcher.save_config(self.data | {"port": 12345}, self.config)
        self.assertEqual(workbench_launcher.load_config(self.config), self.data)
        self.assertEqual(list(self.base.glob("local.json.*.tmp")), [])

    def test_occupied_port_not_reused(self):
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            session = workbench_launcher.Session()
            with self.assertRaises(OSError):
                session.start(
                    self.data | {"port": occupied.getsockname()[1]}, self.config, True
                )
            self.assertIsNone(session.server)

    def test_incomplete_legacy_permission_readonly_and_cleanup(self):
        session = workbench_launcher.Session()
        self.addCleanup(session.stop)
        port = self.free_port()
        data = self.data | {
            "port": port,
            "allow_open": True,
            "allow_write": True,
            "write_books": ["Probe"],
        }
        with patch.object(
            workbench_launcher.webbrowser,
            "open",
            side_effect=AssertionError("不得打开浏览器"),
        ):
            origin = session.start(data, self.config, True)
        self.assertFalse(session.server.allow_write)
        self.assertEqual(session.server.write_books, set())
        self.assertTrue(session.server.allow_open)
        with urlopen(origin + "/navigation", timeout=3) as response:
            self.assertEqual(response.status, 200)
        with self.assertRaises(ValueError):
            session.start(data, self.config, True)
        session.stop()
        with socket.socket() as released:
            released.bind(("127.0.0.1", port))

    def test_stdin_configuration(self):
        status, output = self.drive("2\nabc\n1\n\n3\n4\n\n0\n")
        self.assertEqual(status, 0)
        self.assertIn("操作失败", output)
        self.assertTrue(workbench_launcher.load_config(self.config)["allow_open"])

    def test_stop_cancel_and_confirm(self):
        port = self.free_port()
        workbench_launcher.save_config(self.data | {"port": port}, self.config)
        status, output = self.drive("5\n2\n6\nn\n0\nn\n6\ny\n0\n")
        self.assertEqual(status, 0)
        self.assertIn("修改配置前请先选择6", output)
        self.assertEqual(output.count("已取消停止"), 2)
        self.assertIn("尚未保存的输入", output)
        self.assertIn("实际写入：禁用", output)
        with socket.socket() as released:
            released.bind(("127.0.0.1", port))
        status, output = self.drive("5\n0\ny\n")
        self.assertEqual(status, 0)
        with socket.socket() as released:
            released.bind(("127.0.0.1", port))

    def test_eof_cleanup(self):
        port = self.free_port()
        workbench_launcher.save_config(self.data | {"port": port}, self.config)
        status, output = self.drive("5\n")
        self.assertEqual(status, 0)
        self.assertIn("输入结束或中断", output)
        with socket.socket() as released:
            released.bind(("127.0.0.1", port))

    def test_main_menu_compatibility(self):
        four = next(x for x in launcher.MENU if x[0] == "4")
        self.assertEqual(four[2:4], ("progress/workbench_launcher.py", "面板"))
        self.assertEqual(
            [x[2] for x in launcher.MENU if x[2].startswith("progress/")], [four[2]]
        )
        self.assertEqual(launcher.SUBMIT_NO, "12")
        with patch.object(launcher.subprocess, "run") as run, patch.object(
            launcher.subprocess, "Popen"
        ) as popen:
            self.assertTrue(launcher.run(four))
            run.assert_called_once_with(
                [sys.executable, str(_TOOLS / four[2])], cwd=str(_TOOLS / "progress")
            )
            popen.assert_not_called()
        with patch.object(sys, "stdin", io.StringIO("99\n4\n\n0\n")), patch.object(
            launcher, "clear"
        ), patch.object(launcher.subprocess, "run") as run, patch.object(
            launcher.subprocess, "Popen"
        ) as popen, contextlib.redirect_stdout(
            io.StringIO()
        ) as output:
            self.assertEqual(launcher.main(), 0)
            run.assert_called_once_with(
                [sys.executable, str(_TOOLS / four[2])], cwd=str(_TOOLS / "progress")
            )
            popen.assert_not_called()
            self.assertNotIn("写作进度追踪表（旧版）", output.getvalue())
            self.assertIn("已退出工具集面板", output.getvalue())
        for path in (
            _PROJECT / "src/launcher.py",
            _TOOLS / "progress/workbench_launcher.py",
            _PROJECT / "README.md",
            _PROJECT / ".gitignore",
        ):
            self.assertNotIn(b"\r", path.read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
