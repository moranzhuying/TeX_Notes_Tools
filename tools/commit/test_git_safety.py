"""限定范围提交与仓库操作的离线回归测试。"""

import importlib.util
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from shutil import copyfile
from tempfile import mkdtemp
from unittest.mock import patch

_TOOLS = Path(__file__).resolve().parents[1]
_WORKSPACE = _TOOLS.parents[1]
_TOKEN = "fictional-private-marker"


def _load_tool(name, folder=None):
    spec = importlib.util.spec_from_file_location(
        name, _TOOLS / (folder or name) / (name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GitSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = _WORKSPACE / "tmp"
        scratch.mkdir(exist_ok=True)
        cls.root = Path(mkdtemp(prefix="git-safety-tests-", dir=scratch))
        cls.table = cls.root / "sensitive"
        cls.table.mkdir()
        (cls.table / "words.txt").write_text(
            f"# @level A\n{_TOKEN}\n", encoding="utf-8", newline=""
        )
        cls.watch = _load_tool("watch_notes", "watch-notes")
        cls.manager = _load_tool("manager")
        cls.symbols = _load_tool("symbols")
        print(f"Isolated test data at {cls.root}")

    def setUp(self):
        self.repo = self.root / self._testMethodName.replace("_", "-")
        self.repo.mkdir()
        self.env = {
            **os.environ,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.hooksPath",
            "GIT_CONFIG_VALUE_0": str(self.root / "unused-hooks"),
            "SENSITIVE_TABLE_DIR": str(self.table),
        }
        self.initialize_repo(self.repo)

    def initialize_repo(self, repo):
        self.git("init", "-b", "test", cwd=repo)
        self.git("config", "--local", "user.name", "Fixture", cwd=repo)
        self.git("config", "--local", "user.email", "fixture@example.invalid", cwd=repo)
        for name in ("a.md", "b.md", "CHANGELOG.md"):
            (repo / name).write_text("base\n", encoding="utf-8", newline="")
        self.git("add", "--", "a.md", "b.md", "CHANGELOG.md", cwd=repo)
        self.git("commit", "-m", "fixture baseline", cwd=repo)

    def git(self, *args, cwd=None):
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout.strip()

    def write(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8", newline="")

    def commit(self, *options, reply="", script=_TOOLS / "commit/commit.py"):
        return subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(script),
                "fix(content): 修正说明",
                "--repo",
                str(self.repo),
                *options,
            ],
            input=reply,
            capture_output=True,
            encoding="utf-8",
            env=self.env,
        )

    def test_scoped_commit_rejects_other_staged_file(self):
        self.write("a.md", "staged\n")
        self.write("b.md", "selected\n")
        self.git("add", "--", "a.md")
        index = self.repo / ".git/index"
        initial = index.read_bytes()
        result = self.commit("--path", "b.md", "--local", "-y")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(index.read_bytes(), initial)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "a.md")

    def test_cancel_keeps_log_and_index(self):
        self.write("b.md", "edited\n")
        initial = (self.repo / ".git/index").read_bytes()
        result = self.commit("--path", "b.md", "--log", "--local", reply="n\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.repo / "CHANGELOG.md").read_text(encoding="utf-8"), "base\n"
        )
        self.assertEqual((self.repo / ".git/index").read_bytes(), initial)

    def test_scoped_commit_only_changes_selected_file(self):
        self.write("a.md", "independent work\n")
        self.write("b.md", "selected\n")
        result = self.commit("--path", "b.md", "--local", "-y")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.git("show", "--format=", "--name-only", "HEAD"), "b.md")
        self.assertEqual(self.git("status", "--porcelain"), "M a.md")

    def test_sensitive_scan_blocks_without_echoing_input(self):
        self.write("b.md", _TOKEN + "\n")
        old = self.git("rev-parse", "HEAD")
        result = self.commit("--path", "b.md", "--local", "-y")
        self.assertEqual(result.returncode, 1)
        self.assertIn("命中词表", result.stderr)
        self.assertNotIn(_TOKEN, result.stdout + result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), old)

    def test_scanner_failure_or_malformed_response_stops_commit(self):
        tool_copy = self.root / "fake-scanner-tools"
        tool_copy.mkdir()
        script = tool_copy / "commit.py"
        copyfile(_TOOLS / "commit/commit.py", script)
        scanner = tool_copy / "sensitive_scan" / "scan.py"
        scanner.parent.mkdir()
        cases = {
            "nonzero-exit": "import sys\nprint(sys.stdin.read(), file=sys.stderr)\nraise SystemExit(2)\n",
            "invalid-json": "import sys\nprint(sys.stdin.read())\n",
            "incomplete-json": "print('{\"a\": []}')\n",
            "inconsistent-json": 'print(\'{"a": [], "b": [], "crossline": [], "ok": false}\')\n',
        }
        for case, source in cases.items():
            with self.subTest(case=case):
                content = f"{_TOKEN} {case}\n"
                self.write("b.md", content)
                old = self.git("rev-parse", "HEAD")
                scanner.write_text(source, encoding="utf-8", newline="")
                result = self.commit("--path", "b.md", "--local", "-y", script=script)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("未返回有效结果", result.stderr)
                self.assertNotIn(_TOKEN, result.stdout + result.stderr)
                self.assertEqual(self.git("rev-parse", "HEAD"), old)
                self.assertEqual(
                    (self.repo / "b.md").read_bytes(), content.encode("utf-8")
                )

    def test_push_preview_scans_intermediate_outgoing_commit(self):
        old = self.git("rev-parse", "HEAD")
        self.git("remote", "add", "review", str(self.root / "unused-remote"))
        self.git("config", "--local", "branch.test.remote", "review")
        self.git("config", "--local", "branch.test.merge", "refs/heads/stable")
        self.git("update-ref", "refs/remotes/review/stable", old)
        for content in (_TOKEN + "\n", "base\n"):
            self.write("b.md", content)
            self.git("add", "--", "b.md")
            self.git("commit", "-m", "fixture outgoing commit")
        result = self.commit("--push-only", "--dry-run")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("命中词表", result.stderr)
        self.assertNotIn(_TOKEN, result.stdout + result.stderr)

    def test_one_poll_keeps_branch_index_and_source(self):
        self.write("b.md", "in progress\n")
        old = self.git("rev-parse", "HEAD")
        initial = (self.repo / ".git/index").read_bytes()
        state = self.root / "watch-fixture"
        with patch.dict(os.environ, self.env), patch.object(
            self.watch, "STATE_DIR", state
        ):
            self.assertEqual(self.watch.run_loop(self.repo, 10, False, True, None), 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), old)
        self.assertEqual((self.repo / ".git/index").read_bytes(), initial)
        self.assertEqual(
            (self.repo / "b.md").read_text(encoding="utf-8"), "in progress\n"
        )

    def test_prune_uses_backup_reference_without_reset(self):
        self.write("b.md", "later\n")
        self.git("add", "--", "b.md")
        self.git("commit", "-m", "fixture update")
        head = self.git("rev-parse", "HEAD")
        original_tree = self.git("rev-parse", "HEAD^{tree}")
        initial = (self.repo / ".git/index").read_bytes()
        with patch.dict(os.environ, self.env):
            self.assertTrue(self.watch.prune_to(self.repo, 1)[0])
            self.assertEqual(self.git("rev-parse", "HEAD"), head)
            ok, message = self.watch.prune_to(self.repo, 1, head)
        self.assertTrue(ok, message)
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")
        self.assertEqual(
            self.git("rev-parse", "refs/workingtools/history-backups/" + head), head
        )
        self.assertEqual(self.git("rev-parse", "HEAD^{tree}"), original_tree)
        self.assertEqual((self.repo / ".git/index").read_bytes(), initial)

    def test_concurrent_edit_stops_prune_before_reference_changes(self):
        self.write("b.md", "later\n")
        self.git("add", "--", "b.md")
        self.git("commit", "-m", "fixture update")
        head = self.git("rev-parse", "HEAD")
        status = self.watch.status_text
        reads = 0

        def status_with_edit(repo):
            nonlocal reads
            reads += 1
            if reads == 2:
                self.write("b.md", "concurrent edit\n")
            return status(repo)

        with patch.dict(os.environ, self.env), patch.object(
            self.watch, "status_text", status_with_edit
        ):
            ok, _ = self.watch.prune_to(self.repo, 1, head)
        self.assertFalse(ok)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(
            (self.repo / "b.md").read_text(encoding="utf-8"), "concurrent edit\n"
        )

    def test_repository_snapshot_uses_configured_upstream_and_worktree(self):
        import repository_status

        old = self.git("rev-parse", "HEAD")
        self.git("remote", "add", "review", str(self.root / "unused-remote"))
        self.git("config", "--local", "branch.test.remote", "review")
        self.git("config", "--local", "branch.test.merge", "refs/heads/stable")
        self.git("update-ref", "refs/remotes/review/stable", old)
        self.write("b.md", "new commit\n")
        self.git("add", "--", "b.md")
        self.git("commit", "-m", "fixture update")
        link = self.root / "test-linked-worktree"
        self.git("worktree", "add", "--detach", str(link), "HEAD")
        self.write("another.md", "untracked\n")
        with patch.dict(os.environ, self.env):
            snapshot = repository_status.describe(self.repo)
            worktree = repository_status.describe(link)
            self.assertIn(link, repository_status.repository_candidates(self.root))
        self.assertEqual(snapshot["upstream"], "review/stable")
        self.assertEqual((snapshot["ahead"], snapshot["behind"]), (1, 0))
        self.assertEqual(snapshot["sync_status"], "ahead")
        self.assertTrue(snapshot["dirty"])
        self.assertEqual(snapshot["changed_count"], 1)
        self.assertEqual(worktree["status"], "clean")
        self.assertEqual(worktree["diagnostic"], "detached-head")

    def test_repository_status_reads_fetch_head_and_reports_behind(self):
        import repository_status

        self.git("switch", "-c", "upstream-fixture")
        self.git("commit", "--allow-empty", "-m", "fixture upstream update")
        newer = self.git("rev-parse", "HEAD")
        self.git("switch", "test")
        self.git("remote", "add", "review", str(self.repo))
        self.git("config", "--local", "branch.test.remote", "review")
        self.git("config", "--local", "branch.test.merge", "refs/heads/stable")
        self.git("update-ref", "refs/remotes/review/stable", newer)
        with patch.dict(os.environ, self.env):
            self.assertIsNone(repository_status.describe(self.repo)["last_fetch"])

        self.git("fetch", "--no-tags", ".", "HEAD")
        fetch_head = self.repo / self.git("rev-parse", "--git-path", "FETCH_HEAD")
        os.utime(fetch_head, (1_700_000_000, 1_700_000_000))
        with patch.dict(os.environ, self.env):
            snapshot = repository_status.describe(self.repo)
        self.assertEqual(snapshot["last_fetch"], "2023-11-14T22:13:20+00:00")
        self.assertEqual(
            (snapshot["ahead"], snapshot["behind"], snapshot["sync_status"]),
            (0, 1, "behind"),
        )
        self.assertEqual(fetch_head.stat().st_mtime, 1_700_000_000)

    def test_create_repo_initializes_only_explicit_local_folder(self):
        shelf = self.root / "isolated-books"
        shelf.mkdir()
        one, two = shelf / "one", shelf / "two"
        one.mkdir()
        two.mkdir()
        (one / ".gitignore").write_text("# preserve\n", encoding="utf-8", newline="")
        with patch.dict(os.environ, self.env):
            self.assertEqual(
                self.manager.create_repo({"root": str(shelf)}, selection=""), 0
            )
            self.assertFalse((one / ".git").exists())
            self.assertEqual(
                self.manager.create_repo({"root": str(shelf)}, selection="1"), 0
            )
        self.assertTrue((one / ".git").is_dir())
        self.assertFalse((two / ".git").exists())
        self.assertEqual(self.git("remote", cwd=one), "")
        self.assertEqual(self.git("ls-files", cwd=one), "")
        self.assertEqual(
            (one / ".gitignore").read_text(encoding="utf-8"), "# preserve\n"
        )

    def test_batch_preview_failure_never_starts_execution(self):
        first, second, third = (
            self.root / name for name in ("preview-1", "preview-2", "preview-3")
        )
        calls = []

        def run(command, **kwargs):
            target = Path(command[command.index("--repo") + 1])
            calls.append((target, command[-1]))
            return subprocess.CompletedProcess(command, int(target == second))

        with patch.object(
            self.manager, "pick_repos", return_value=[first, second, third]
        ), patch.object(
            self.manager.subprocess, "run", side_effect=run
        ), redirect_stdout(
            StringIO()
        ) as output:
            status = self.manager.commit_push_all(
                {},
                msg=self.manager.DEFAULT_MSG,
                only_push=True,
                selection="1,2,3",
                execute=True,
            )
        self.assertEqual(status, 1)
        self.assertEqual(calls, [(first, "--dry-run"), (second, "--dry-run")])
        self.assertIn("预览失败，未执行本批操作", output.getvalue())

    def test_batch_execution_failure_preserves_remaining_repos(self):
        targets = [self.root / f"execute-{index}" for index in (1, 2, 3)]
        heads = []
        for repo, content in zip(
            targets, ("safe first change", _TOKEN, "safe third change")
        ):
            repo.mkdir()
            self.initialize_repo(repo)
            heads.append(self.git("rev-parse", "HEAD", cwd=repo))
            (repo / "b.md").write_text(content + "\n", encoding="utf-8", newline="")
        with patch.dict(os.environ, self.env), patch.object(
            self.manager, "pick_repos", return_value=targets
        ), redirect_stdout(StringIO()) as output:
            status = self.manager.commit_push_all(
                {},
                msg=self.manager.DEFAULT_MSG,
                only_push=False,
                selection="1,2,3",
                execute=True,
            )
        self.assertEqual(status, 1)
        self.assertIn("批处理在 execute-2 处停止", output.getvalue())
        self.assertNotEqual(self.git("rev-parse", "HEAD", cwd=targets[0]), heads[0])
        self.assertEqual(self.git("status", "--porcelain", cwd=targets[0]), "")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=targets[1]), heads[1])
        self.assertEqual(self.git("status", "--porcelain", cwd=targets[1]), "M  b.md")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=targets[2]), heads[2])
        self.assertEqual(self.git("status", "--porcelain", cwd=targets[2]), "M b.md")

    def test_symbol_preview_and_backup_preserve_target_bytes(self):
        source = self.repo / "a.md"
        destination = self.repo / "b.md"
        self.write("a.md", "symbol source\n")
        self.write("b.md", "independent symbol\n")
        with patch.object(self.symbols, "_workspace", return_value=self.root):
            self.assertTrue(
                self.symbols.show_distribution_plan(source, [("fixture", destination)])
            )
            archived = self.symbols.backup(source)
        self.assertEqual(destination.read_bytes(), b"independent symbol\n")
        self.assertEqual(archived.read_bytes(), b"symbol source\n")


if __name__ == "__main__":
    unittest.main()
