"""Offline regression tests for scoped commits and repository operations."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import mkdtemp
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[1]
WORKSPACE = TOOLS.parents[1]
TOKEN = "fictional-private-marker"


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / name / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GitSafety(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = WORKSPACE / "tmp"
        scratch.mkdir(exist_ok=True)
        cls.root = Path(mkdtemp(prefix="git-safety-tests-", dir=scratch))
        cls.table = cls.root / "sensitive"
        cls.table.mkdir()
        (cls.table / "words.txt").write_text(f"# @level A\n{TOKEN}\n", encoding="utf-8", newline="")
        cls.watch = load_tool("watch_notes")
        cls.manager = load_tool("manager")
        cls.symbols = load_tool("symbols")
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
        self.git("init", "-b", "test")
        self.git("config", "--local", "user.name", "Fixture")
        self.git("config", "--local", "user.email", "fixture@example.invalid")
        for name in ("a.md", "b.md", "CHANGELOG.md"):
            self.write(name, "base\n")
        self.git("add", "--", "a.md", "b.md", "CHANGELOG.md")
        self.git("commit", "-m", "fixture baseline")

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env,
                              capture_output=True, encoding="utf-8", check=True).stdout.strip()

    def write(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8", newline="")

    def commit(self, *options, reply=""):
        return subprocess.run([sys.executable, "-X", "utf8", str(TOOLS / "commit/commit.py"),
                               "fix(content): 修正说明", "--repo", str(self.repo), *options],
                              input=reply, capture_output=True, encoding="utf-8", env=self.env)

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
        self.assertEqual((self.repo / "CHANGELOG.md").read_text(encoding="utf-8"), "base\n")
        self.assertEqual((self.repo / ".git/index").read_bytes(), initial)

    def test_scoped_commit_only_changes_selected_file(self):
        self.write("a.md", "independent work\n")
        self.write("b.md", "selected\n")
        result = self.commit("--path", "b.md", "--local", "-y")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.git("show", "--format=", "--name-only", "HEAD"), "b.md")
        self.assertEqual(self.git("status", "--porcelain"), "M a.md")

    def test_sensitive_scan_blocks_without_echoing_input(self):
        self.write("b.md", TOKEN + "\n")
        old = self.git("rev-parse", "HEAD")
        result = self.commit("--path", "b.md", "--local", "-y")
        self.assertEqual(result.returncode, 1)
        self.assertIn("命中词表", result.stderr)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), old)

    def test_push_preview_scans_intermediate_outgoing_commit(self):
        old = self.git("rev-parse", "HEAD")
        self.git("remote", "add", "review", str(self.root / "unused-remote"))
        self.git("config", "--local", "branch.test.remote", "review")
        self.git("config", "--local", "branch.test.merge", "refs/heads/stable")
        self.git("update-ref", "refs/remotes/review/stable", old)
        for content in (TOKEN + "\n", "base\n"):
            self.write("b.md", content)
            self.git("add", "--", "b.md")
            self.git("commit", "-m", "fixture outgoing commit")
        result = self.commit("--push-only", "--dry-run")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("命中词表", result.stderr)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)

    def test_one_poll_keeps_branch_index_and_source(self):
        self.write("b.md", "in progress\n")
        old = self.git("rev-parse", "HEAD")
        initial = (self.repo / ".git/index").read_bytes()
        state = self.root / "watch-fixture"
        with patch.dict(os.environ, self.env), patch.object(self.watch, "STATE_DIR", state):
            self.assertEqual(self.watch.run_loop(self.repo, 10, False, True, None), 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), old)
        self.assertEqual((self.repo / ".git/index").read_bytes(), initial)
        self.assertEqual((self.repo / "b.md").read_text(encoding="utf-8"), "in progress\n")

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
        self.assertEqual(self.git("rev-parse", "refs/workingtools/history-backups/" + head), head)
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

        with patch.dict(os.environ, self.env), patch.object(self.watch, "status_text", status_with_edit):
            ok, _ = self.watch.prune_to(self.repo, 1, head)
        self.assertFalse(ok)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual((self.repo / "b.md").read_text(encoding="utf-8"), "concurrent edit\n")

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

    def test_create_repo_initializes_only_explicit_local_folder(self):
        shelf = self.root / "isolated-books"
        shelf.mkdir()
        one, two = shelf / "one", shelf / "two"
        one.mkdir()
        two.mkdir()
        (one / ".gitignore").write_text("# preserve\n", encoding="utf-8", newline="")
        with patch.dict(os.environ, self.env):
            self.assertEqual(self.manager.create_repo({"root": str(shelf)}, selection=""), 0)
            self.assertFalse((one / ".git").exists())
            self.assertEqual(self.manager.create_repo({"root": str(shelf)}, selection="1"), 0)
        self.assertTrue((one / ".git").is_dir())
        self.assertFalse((two / ".git").exists())
        self.assertEqual(self.git("remote", cwd=one), "")
        self.assertEqual(self.git("ls-files", cwd=one), "")
        self.assertEqual((one / ".gitignore").read_text(encoding="utf-8"), "# preserve\n")

    def test_symbol_preview_and_backup_preserve_target_bytes(self):
        source = self.repo / "a.md"
        destination = self.repo / "b.md"
        self.write("a.md", "symbol source\n")
        self.write("b.md", "independent symbol\n")
        with patch.object(self.symbols, "_workspace", return_value=self.root):
            self.assertTrue(self.symbols.show_distribution_plan(source, [("fixture", destination)]))
            archived = self.symbols.backup(source)
        self.assertEqual(destination.read_bytes(), b"independent symbol\n")
        self.assertEqual(archived.read_bytes(), b"symbol source\n")


if __name__ == "__main__":
    unittest.main()
