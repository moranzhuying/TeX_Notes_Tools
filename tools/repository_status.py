"""Read one repository snapshot for workspace and repository tools."""
from datetime import datetime, timezone
from pathlib import Path
import subprocess


def git_read(path, *args):
    try:
        return subprocess.run(
            ["git", "--no-optional-locks", *args], cwd=path, capture_output=True,
            encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def has_git_entry(path):
    marker = path / ".git"
    return marker.exists() or marker.is_symlink()


def repository_candidates(directory, include_self=False):
    """Return registered Git directories and linked worktrees in one area."""
    directory = directory.resolve()
    if not directory.is_dir():
        return []
    candidates = [directory] if include_self and has_git_entry(directory) else []
    candidates.extend(
        path for path in sorted(directory.iterdir())
        if not path.name.startswith((".", "_")) and path.is_dir()
        and path.resolve() == path and has_git_entry(path)
    )
    return candidates


def describe(path: Path) -> dict:
    """Return worktree and upstream status without refreshing the index or fetching."""
    path = path.resolve()
    snapshot = {
        "path": str(path),
        "status": "unreadable",
        "head": None,
        "branch": None,
        "upstream": None,
        "ahead": None,
        "behind": None,
        "dirty": None,
        "changed_count": None,
        "sync_status": "unknown",
        "comparison": "local-tracking-ref",
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "diagnostic": None,
    }
    if not path.is_dir():
        snapshot["diagnostic"] = "directory-unavailable"
        return snapshot
    root = git_read(path, "rev-parse", "--show-toplevel")
    if root is None or root.returncode:
        if root is not None and "not a git repository" in root.stderr and not has_git_entry(path):
            snapshot["status"] = "not-repository"
            snapshot["diagnostic"] = "git-root-absent"
        else:
            snapshot["diagnostic"] = "git-root-unreadable"
        return snapshot
    if Path(root.stdout.strip()).resolve() != path:
        snapshot["status"] = "not-repository"
        snapshot["diagnostic"] = "inside-another-worktree"
        return snapshot
    result = git_read(path, "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all")
    if result is None or result.returncode:
        snapshot["diagnostic"] = "git-status-unreadable"
        return snapshot
    headers = {}
    changed = 0
    entries = iter(result.stdout.split("\0"))
    for entry in entries:
        if not entry:
            continue
        if entry.startswith("# "):
            _, key, value = entry.split(" ", 2)
            headers[key] = value
        elif entry[:2] in {"1 ", "2 ", "u ", "? "}:
            changed += 1
            if entry.startswith("2 "):
                next(entries, None)
    if "branch.head" not in headers or "branch.oid" not in headers:
        snapshot["diagnostic"] = "git-status-incomplete"
        return snapshot
    head = headers["branch.oid"]
    branch = headers["branch.head"]
    snapshot.update(
        head=None if head == "(initial)" else head,
        branch=None if branch == "(detached)" else branch,
        upstream=headers.get("branch.upstream"),
        status="dirty" if changed else "clean",
        dirty=bool(changed),
        changed_count=changed,
    )
    comparison = headers.get("branch.ab", "").split()
    if len(comparison) == 2 and comparison[0].startswith("+") and comparison[1].startswith("-"):
        try:
            ahead, behind = int(comparison[0][1:]), int(comparison[1][1:])
        except ValueError:
            snapshot["diagnostic"] = "git-upstream-count-unreadable"
        else:
            snapshot.update(
                ahead=ahead,
                behind=behind,
                sync_status=("diverged" if ahead and behind else "ahead" if ahead
                             else "behind" if behind else "in-sync"),
            )
    elif branch == "(detached)":
        snapshot["diagnostic"] = "detached-head"
    elif head == "(initial)":
        snapshot["diagnostic"] = "unborn-head"
    elif snapshot["upstream"]:
        snapshot["diagnostic"] = "git-upstream-count-unavailable"
    else:
        snapshot["sync_status"] = "no-upstream"
    return snapshot
