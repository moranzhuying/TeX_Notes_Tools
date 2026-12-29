import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

_TOOLS = Path(__file__).resolve().parents[1]
_TOKEN = "fixture-guard-" + "classified"
_FILENAME = "example.txt"


def _new_note_module():
    with patch.object(sys, "path", [str(_TOOLS / "new_note"), *sys.path]):
        import new_note
    return new_note


class PublishNoteTests(unittest.TestCase):
    revision = "1" * 40
    repo = "fixture/fixture-book"
    files = ["README.md", "Content/示例.tex"]
    target = Path("fixture-book")
    pre_confirmation = [
        call(["git", "rev-parse", "--verify", "HEAD"], cwd=str(target)),
        call(
            [
                "git",
                "-c",
                "core.quotePath=false",
                "ls-tree",
                "-r",
                "--name-only",
                revision,
            ],
            cwd=str(target),
        ),
    ]
    post_confirmation = [
        call(["git", "rev-parse", "--verify", "master"], cwd=str(target)),
        call(
            [
                "gh",
                "repo",
                "create",
                repo,
                "--public",
                "--description",
                "fixture-book 自学笔记（LaTeX 源码）",
            ]
        ),
        call(
            ["git", "remote", "add", "origin", f"git@github.com:{repo}.git"],
            cwd=str(target),
        ),
        call(
            ["git", "push", "origin", f"{revision}:refs/heads/master"], cwd=str(target)
        ),
        call(
            ["git", "branch", "--set-upstream-to=origin/master", "master"],
            cwd=str(target),
        ),
    ]

    def publish(self, replies, confirmation):
        note = _new_note_module()
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(note, "read_conf", return_value={"account": "fixture"}),
            patch.object(note, "sh", side_effect=replies) as commands,
            patch.dict(os.environ, {"TOOLBOX_CONFIRM": "publish"}),
            patch(
                "builtins.input",
                side_effect=lambda *_: self.confirm(confirmation, commands),
            ),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            status = note.publish_note(self.target, self.target.name)
        prompt = stderr.getvalue().strip().removeprefix("TOOLBOX_CONFIRM ")
        self.assertEqual(
            json.loads(prompt),
            {"action": "publish", "repo": self.repo, "files": self.files},
        )
        self.assertIn("\n".join(self.files), stdout.getvalue())
        return status, commands.call_args_list, stdout.getvalue()

    def confirm(self, answer, commands):
        self.assertEqual(commands.call_args_list, self.pre_confirmation)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def listing(self):
        return [(True, self.revision, ""), (True, "\n".join(self.files), "")]

    def test_cancellation_never_creates_or_pushes_remote(self):
        for answer in ("", "wrong/repo", EOFError()):
            with self.subTest(answer=answer):
                status, commands, _ = self.publish(self.listing(), answer)
                self.assertEqual(status, 2)
                self.assertEqual(commands, self.pre_confirmation)

    def test_changed_commit_after_confirmation_stops_publication(self):
        status, commands, output = self.publish(
            self.listing() + [(True, "2" * 40, "")], self.repo
        )
        self.assertEqual(status, 1)
        self.assertEqual(commands, self.pre_confirmation + self.post_confirmation[:1])
        self.assertIn("本地提交已变化", output)

    def test_remote_failure_stops_at_failing_step(self):
        steps = [
            (True, self.revision, ""),
            (True, "created", ""),
            (True, "", ""),
            (True, "", ""),
        ]
        for failed_at, detail in (
            (1, "创建失败"),
            (2, "推送失败"),
            (3, "推送失败"),
            (4, "上游设置失败"),
        ):
            with self.subTest(failed_at=failed_at):
                replies = (
                    self.listing()
                    + steps[:failed_at]
                    + [(False, "", "fixture failure")]
                )
                status, commands, output = self.publish(replies, self.repo)
                self.assertEqual(status, 1)
                self.assertEqual(
                    commands,
                    self.pre_confirmation + self.post_confirmation[: failed_at + 1],
                )
                self.assertIn(detail, output)

    def test_exact_confirmation_pushes_the_previewed_commit(self):
        replies = (
            self.listing()
            + [(True, self.revision, ""), (True, "created", "")]
            + [(True, "", "")] * 3
        )
        status, commands, output = self.publish(replies, self.repo)
        self.assertEqual(status, 0)
        self.assertEqual(commands, self.pre_confirmation + self.post_confirmation)
        self.assertIn("已推送", output)


class CheckSensitiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="check-sensitive-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "fixture repo"
        self.repo.mkdir()
        self.table = self.root / "fixture table"
        self.table.mkdir()
        (self.table / "words.txt").write_text(
            f"# @level A\n{_TOKEN}\n", encoding="utf-8", newline=""
        )
        self.tools = self.root / "WorkingTools/tools"
        self.script = self.tools / "check_sensitive/check_sensitive.py"
        for relative in (
            "check_sensitive/check_sensitive.py",
            "commit/commit.py",
            "sensitive_scan/scan.py",
        ):
            target = self.tools / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(_TOOLS / relative, target)
        self.env = os.environ.copy()
        self.env.update(
            {
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": str(self.root / "empty-global-config"),
                "SENSITIVE_TABLE_DIR": str(self.table),
                "PATH": os.pathsep.join(
                    (str(Path(sys.executable).parent), self.env.get("PATH", ""))
                ),
            }
        )
        self.git("init", "-q")
        self.git("config", "--local", "user.name", "Fixture")
        self.git("config", "--local", "user.email", "fixture@example.invalid")
        self.git("config", "--local", "color.ui", "always")

    def call(self, args, cwd=None, check=True):
        return subprocess.run(
            args,
            cwd=cwd or self.repo,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            check=check,
        )

    def git(self, *args, check=True):
        return self.call(["git", *args], check=check)

    def checker(self, *args, cwd=None):
        return self.call(
            [sys.executable, "-X", "utf8", "-B", str(self.script), *args],
            cwd=cwd,
            check=False,
        )

    def stage(self, text):
        self.write_file(text)
        self.git("add", "--", _FILENAME)

    def write_file(self, text):
        (self.repo / _FILENAME).write_text(text, encoding="utf-8", newline="")

    def install(self):
        destination = self.repo / ".git/hooks/pre-commit"
        shutil.copyfile(_TOOLS / "check_sensitive/pre-commit", destination)
        destination.chmod(0o755)
        return destination

    def test_hook_checks_staged_text_without_exposing_token(self):
        self.stage("clean\n")
        self.install()
        self.write_file(_TOKEN + "\n")
        self.assertEqual(
            self.git("commit", "-qm", "staged clean", check=False).returncode, 0
        )
        baseline = self.git("rev-parse", "HEAD").stdout
        self.stage("++" + _TOKEN + "\n")
        self.write_file("clean again\n")
        result = self.git("commit", "-qm", "must stop", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("命中词表 1 次", result.stderr)
        self.assertNotIn(_TOKEN, result.stdout + result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, baseline)

    def test_scope_excludes_deletions_and_separates_worktree_checks(self):
        self.stage(_TOKEN + "\n")
        self.git("commit", "-qm", "premigration fixture")
        self.stage("replacement\n")
        self.write_file(_TOKEN + "\n")
        self.assertEqual(self.checker().returncode, 0)
        untracked = self.repo / "untracked.txt"
        untracked.write_text(_TOKEN + "\n", encoding="utf-8", newline="")
        tracked = self.checker("--tracked")
        directory = self.checker("--dir", str(self.repo), cwd=self.root)
        self.assertEqual((tracked.returncode, directory.returncode), (1, 1))
        self.assertIn("命中词表 1 次", tracked.stderr)
        self.assertIn("命中词表 2 次", directory.stderr)
        self.assertNotIn(
            _TOKEN,
            tracked.stdout + tracked.stderr + directory.stdout + directory.stderr,
        )

    def test_unreadable_index_and_missing_table_fail_closed(self):
        self.stage("clean\n")
        self.env["SENSITIVE_TABLE_DIR"] = str(self.root / "absent-table")
        missing_table = self.checker()
        self.assertEqual(missing_table.returncode, 2)
        self.assertIn("没有可用词表", missing_table.stderr)
        self.env["SENSITIVE_TABLE_DIR"] = str(self.table)
        (self.repo / ".git/index").write_bytes(b"broken index fixture")
        broken_index = self.checker()
        self.assertEqual(broken_index.returncode, 2)
        self.assertIn("无法读取待发布的差异", broken_index.stderr)

    def test_invalid_utf8_staged_text_fails_closed(self):
        (self.repo / _FILENAME).write_bytes(b"invalid utf8: \xff\n")
        self.git("add", "--", _FILENAME)
        result = self.checker()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("无法按 UTF-8 读取待发布的差异", result.stderr)

    def test_scanner_failure_does_not_print_child_output(self):
        self.stage(_TOKEN + "\n")
        scanner = self.tools / "sensitive_scan/scan.py"
        scanner.write_text(
            "import sys\nprint(sys.stdin.read(), file=sys.stderr)\nraise SystemExit(3)\n",
            encoding="utf-8",
            newline="",
        )
        result = self.checker()
        self.assertEqual(result.returncode, 2)
        self.assertIn("未返回有效结果", result.stderr)
        self.assertNotIn(_TOKEN, result.stdout + result.stderr)

    def test_hook_requires_repository_scripts_and_interpreter(self):
        hook = self.install()
        shell = shutil.which("sh")
        if not shell and os.name == "nt":
            git = Path(shutil.which("git")).resolve()
            shell = str(git.parents[1] / "usr/bin/sh.exe")
        if not shell or not Path(shell).is_file():
            self.skipTest("未找到可直接调用的 Git sh。")
        result = self.call([shell, hook.as_posix()], cwd=self.root, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("无法确认 Git 仓库", result.stderr)

        no_python = 'git() { pwd; }; PATH=; . "$1"'
        result = self.call(
            [shell, "-c", no_python, "fixture", hook.as_posix()], check=False
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("未找到可用的 Python", result.stderr)

        self.script.rename(self.script.with_suffix(".fixture"))
        result = self.call([shell, hook.as_posix()], check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("未找到提交检查脚本及项目扫描器", result.stderr)

    def test_new_note_hook_permission_error_stops_before_commit_and_publish(self):
        note = _new_note_module()
        template = self.root / "template"
        template.mkdir()
        destination = self.root / "fixture-book"
        commands = []
        chmod = os.chmod

        def fake_git(command, cwd=None):
            commands.append(command)
            if command[1] == "rev-parse":
                return True, (Path(cwd) / ".git/hooks/pre-commit").as_posix(), ""
            return True, "fixture", ""

        def fail_hook_chmod(path, mode, *args, **kwargs):
            if Path(path).name == "pre-commit" and mode == 0o755:
                raise PermissionError("fixture hook permission error")
            return chmod(path, mode, *args, **kwargs)

        output = io.StringIO()
        with (
            patch.object(note, "WORKSPACE", self.root),
            patch.object(note, "sh", side_effect=fake_git),
            patch.object(note, "read_conf", return_value={"account": "fixture"}),
            patch.object(note.os, "chmod", side_effect=fail_hook_chmod),
            patch(
                "builtins.input",
                side_effect=AssertionError("unexpected publish prompt"),
            ),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(
                note.run(destination.name, template, destination, True, [], [], False),
                1,
            )
        self.assertFalse(destination.exists())
        self.assertIn("提交前保护安装失败", output.getvalue())
        self.assertIn(["git", "init"], [command[:2] for command in commands])
        self.assertTrue(
            all(
                command[:2]
                in (["git", "config"], ["git", "init"], ["git", "rev-parse"])
                for command in commands
            )
        )

    def test_new_note_checks_git_hook_location_and_does_not_overwrite(self):
        note = _new_note_module()
        hook = self.repo / ".git/hooks/pre-commit"
        previous = b"#!/bin/sh\nexit 0\n"
        hook.write_bytes(previous)
        custom = self.root / "custom hooks"
        custom.mkdir()
        redirected = custom / "pre-commit"
        redirected.write_bytes(previous)
        self.git(
            "config",
            "--file",
            self.env["GIT_CONFIG_GLOBAL"],
            "core.hooksPath",
            custom.as_posix(),
        )

        def run_git(command, cwd=None):
            result = self.call(command, cwd=cwd, check=False)
            return result.returncode == 0, result.stdout.strip(), result.stderr.strip()

        with patch.object(note, "sh", side_effect=run_git):
            ok, message = note.install_hook(self.repo, False)
            self.assertFalse(ok)
            self.assertIn("core.hooksPath", message)
            self.assertEqual(redirected.read_bytes(), previous)
            self.assertEqual(hook.read_bytes(), previous)

            self.git(
                "config",
                "--file",
                self.env["GIT_CONFIG_GLOBAL"],
                "--unset",
                "core.hooksPath",
            )
            ok, message = note.install_hook(self.repo, False)
            self.assertFalse(ok)
            self.assertIn("已有 pre-commit", message)
            self.assertEqual(hook.read_bytes(), previous)

            template = note.HOOK_SRC.read_bytes()
            hook.write_bytes(template)
            self.assertTrue(note.install_hook(self.repo, False)[0])
            self.assertEqual(hook.read_bytes(), template)


if __name__ == "__main__":
    unittest.main()
