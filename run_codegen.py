#!/usr/bin/env python3
"""CLI entry point: LLD → generated artifacts under ``REPO_PATH`` (optional Git / PR)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(levelname)s %(message)s",
    )


def cmd_status() -> int:
    """Print resolved paths and flags from ``config.settings``."""
    from config.settings import settings

    print("DataGenie CodeGen — configuration")
    print(f"  REPO_PATH           {settings.repo_path}")
    print(f"  STANDARDS_PATH      {settings.standards_path}")
    print(f"  KNOWLEDGE_BASE_PATH {settings.knowledge_base_path}")
    print(f"  GIT_BASE_BRANCH     {settings.git_base_branch}")
    print(f"  GITHUB_REPO         {settings.github_repo or '(unset)'}")
    print(f"  GITHUB_TOKEN        {'set' if settings.github_token else '(unset)'}")
    print(f"  templates/          {ROOT / 'templates'}")
    return 0


def cmd_interactive() -> int:
    """Prompt for LLD path and optional flags, then run codegen."""
    lld = input("Path to LLD markdown file: ").strip()
    if not lld:
        print("Aborted: empty path.", file=sys.stderr)
        return 2
    dry = input("Dry run only? [y/N]: ").strip().lower() in ("y", "yes")
    no_rag = input("Skip knowledge-base RAG? [y/N]: ").strip().lower() in ("y", "yes")
    job = input("Optional PR label / job name (Enter to skip): ").strip() or None

    from agents import CodegenAgent, CodegenOptions

    opts = CodegenOptions(dry_run=dry, use_rag=not no_rag, pr_title=f"[CodeGen] {job}" if job else None)
    agent = CodegenAgent()
    result = agent.run(lld, opts)
    for line in result.log:
        print(line)
    print(f"Planned paths: {len(result.planned_paths)}")
    if result.written_paths:
        print(f"Written: {len(result.written_paths)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate DataGenie pipeline artifacts from an LLD markdown file.",
    )
    parser.add_argument("--lld", type=Path, help="Path to LLD markdown (required unless --status)")
    parser.add_argument(
        "--job-name",
        help="Optional label for PR title / logs (e.g. pipeline display name)",
    )
    parser.add_argument("--repo", type=Path, help="Override DataGenie repo root (default: REPO_PATH from .env)")
    parser.add_argument("--notebook-subdir", default="CLAIMS_ARD", help="Under src/databricks_notebook/")
    parser.add_argument("--dry-run", action="store_true", help="Parse and plan only; do not write files")
    parser.add_argument("--no-write", action="store_true", help="Same as dry-run (alias)")
    parser.add_argument("--no-rag", action="store_true", help="Do not query FAISS knowledge index")
    parser.add_argument("--rag-top-k", type=int, default=6, help="Top-k chunks when RAG is enabled")
    parser.add_argument("--status", action="store_true", help="Print config and exit")
    parser.add_argument("--interactive", action="store_true", help="Prompt for LLD and options")
    parser.add_argument("--git-branch", action="store_true", help="Create a new branch before commit")
    parser.add_argument("--branch-name", help="Explicit git branch name (otherwise auto)")
    parser.add_argument("--push", action="store_true", help="git commit all and push")
    parser.add_argument("--draft-pr", action="store_true", help="Open GitHub draft PR (implies --git-branch and --push)")
    parser.add_argument("--git-base", help="Base branch for new branch / PR (default from settings)")
    parser.add_argument("--log-level", default="INFO", help="Logging level (DEBUG, INFO, ...)")

    args = parser.parse_args(argv)
    _configure_logging(args.log_level)

    if args.status:
        return cmd_status()
    if args.interactive:
        return cmd_interactive()

    if not args.lld:
        parser.error("--lld is required (or use --status / --interactive)")

    lld = args.lld.expanduser().resolve()
    if not lld.is_file():
        print(f"Error: LLD file not found: {lld}", file=sys.stderr)
        return 2

    from agents import CodegenAgent, CodegenOptions

    dry = args.dry_run or args.no_write
    pr_title = f"[CodeGen] {args.job_name}" if args.job_name else None

    opts = CodegenOptions(
        repo_path=args.repo,
        notebook_subdir=args.notebook_subdir,
        dry_run=dry,
        use_rag=not args.no_rag,
        rag_top_k=args.rag_top_k,
        create_git_branch=args.git_branch or args.draft_pr,
        git_branch_name=args.branch_name,
        commit_and_push=args.push or args.draft_pr,
        open_draft_pr=args.draft_pr,
        pr_title=pr_title,
        git_base_branch=args.git_base,
    )
    from config.settings import settings

    repo_display = Path(opts.repo_path).resolve() if opts.repo_path else Path(settings.repo_path).resolve()

    agent = CodegenAgent(repo_path=args.repo)
    result = agent.run(lld, opts)

    for line in result.log:
        logging.info("%s", line)
    if dry:
        print(f"Planned {len(result.planned_paths)} artifact path(s).")
        for rel in result.planned_paths[:20]:
            print(f"  {rel}")
        if len(result.planned_paths) > 20:
            print(f"  ... and {len(result.planned_paths) - 20} more")
    else:
        print(f"Wrote {len(result.written_paths)} file(s) under {repo_display}.")
        if result.branch:
            print(f"  Branch: {result.branch}")
        if result.git_sha:
            print(f"  Commit: {result.git_sha}")
        if result.draft_pr:
            print(f"  Draft PR: {result.draft_pr.get('html_url', result.draft_pr)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
