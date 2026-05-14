"""Git branch/commit/push and GitHub draft PR helpers (MVP, subprocess + stdlib HTTP)."""

from __future__ import annotations

import json
import logging
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ("git", *args)
    logger.debug("git %s (cwd=%s)", " ".join(args), cwd)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        check=check,
        capture_output=True,
        text=True,
    )


class GitTools:
    """Thin wrapper around ``git`` CLI for the indexed DataGenie clone."""

    def __init__(self, repo_path: str | Path | None = None) -> None:
        try:
            from config.settings import settings
        except ImportError:
            settings = None  # type: ignore[assignment]
        root = Path(__file__).resolve().parents[1]
        self.repo = Path(
            repo_path
            or (getattr(settings, "repo_path", None) if settings else None)
            or (root / "knowledge_base/repo")
        ).resolve()
        self.author_name = (
            getattr(settings, "git_commit_author_name", None) or "DataGenie CodeGen Agent"
        )
        self.author_email = (
            getattr(settings, "git_commit_author_email", None) or "codegen@localhost"
        )

    def _ensure_repo(self) -> None:
        if not (self.repo / ".git").is_dir():
            raise FileNotFoundError(f"Not a git repository: {self.repo}")

    def current_branch(self) -> str:
        self._ensure_repo()
        p = _run_git(self.repo, "rev-parse", "--abbrev-ref", "HEAD")
        return p.stdout.strip()

    def create_branch(self, branch_name: str, *, from_branch: str | None = None) -> None:
        """``git checkout -b branch`` (from optional base)."""
        self._ensure_repo()
        base = from_branch
        if base:
            _run_git(self.repo, "checkout", base)
        _run_git(self.repo, "checkout", "-b", branch_name)

    def commit_all(self, message: str) -> str:
        """``git add -A`` + ``git commit``; returns new revision."""
        self._ensure_repo()
        _run_git(self.repo, "add", "-A")
        _run_git(
            self.repo,
            "-c",
            f"user.name={self.author_name}",
            "-c",
            f"user.email={self.author_email}",
            "commit",
            "-m",
            message,
        )
        p = _run_git(self.repo, "rev-parse", "HEAD")
        return p.stdout.strip()

    def push(self, remote: str = "origin", branch: str | None = None, *, set_upstream: bool = True) -> None:
        self._ensure_repo()
        br = branch or self.current_branch()
        if set_upstream:
            _run_git(self.repo, "push", "-u", remote, br)
        else:
            _run_git(self.repo, "push", remote, br)


class GitHubClient:
    """Minimal GitHub REST client for draft pull requests."""

    def __init__(self, token: str | None = None, repo: str | None = None) -> None:
        try:
            from config.settings import settings
        except ImportError:
            settings = None  # type: ignore[assignment]
        self.token = (token or (getattr(settings, "github_token", "") if settings else "") or "").strip()
        self.repo = (repo or (getattr(settings, "github_repo", "") if settings else "") or "").strip()

    def create_draft_pull(
        self,
        *,
        title: str,
        head_branch: str,
        base_branch: str = "main",
        body: str = "",
    ) -> dict[str, Any]:
        """POST ``/repos/{owner}/{repo}/pulls`` with ``draft: true``."""
        if not self.token or not self.repo:
            raise ValueError("GITHUB_TOKEN and GITHUB_REPO must be set for create_draft_pull")
        url = f"https://api.github.com/repos/{self.repo}/pulls"
        payload = {
            "title": title,
            "head": head_branch,
            "base": base_branch,
            "body": body or "Auto-opened draft PR from DataGenie CodeGen (MVP).",
            "draft": True,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GitHub API HTTP {e.code}: {err}") from e
