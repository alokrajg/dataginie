"""Orchestrate LLD → artifacts on disk → optional Git / draft PR."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tools import (
    generate_dag_py,
    generate_ddl_sql,
    generate_notebook_config_json,
    generate_notebook_py,
    generate_terraform_snippets,
    generate_unit_test_py,
    parse_lld_file,
)
from tools.git_tools import GitHubClient, GitTools
from tools.lld_parser import LLDNotebook, ParsedLLD
from tools.test_generator import unit_test_rel_path

logger = logging.getLogger(__name__)


def _pipeline_dag_slug(parsed: ParsedLLD) -> str:
    pipe = parsed.pipeline
    pid = (pipe.get("Pipeline job id", "") or "").strip().strip("`")
    if not pid:
        pid = "pipeline"
    s = pid.lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:120] or "datagenie_pipeline"


def _ddl_rel_path(notebook: LLDNotebook) -> Path:
    """``db/resources/<schema>/<table>.sql`` from fully-qualified ``target_table``."""
    fq = (notebook.target_table or "").strip().strip("`")
    parts = [p for p in fq.split(".") if p]
    if len(parts) >= 2:
        domain, stem = parts[-2], parts[-1]
    elif len(parts) == 1:
        domain, stem = "generated", parts[0]
    else:
        domain, stem = "generated", notebook.databricks_job_name or "target"
    domain = re.sub(r"[^a-zA-Z0-9_]+", "_", domain).strip("_").lower() or "generated"
    stem = re.sub(r"[^a-zA-Z0-9_]+", "_", stem).strip("_") or "table"
    return Path("db") / "resources" / domain / f"{stem}.sql"


@dataclass
class CodegenOptions:
    """Behavior flags for :meth:`CodegenAgent.run`."""

    repo_path: Path | None = None
    notebook_subdir: str = "CLAIMS_ARD"
    write_files: bool = True
    dry_run: bool = False
    use_rag: bool = True
    rag_top_k: int = 6
    create_git_branch: bool = False
    git_branch_name: str | None = None
    commit_and_push: bool = False
    open_draft_pr: bool = False
    pr_title: str | None = None
    git_base_branch: str | None = None


@dataclass
class CodegenResult:
    """Outputs of a codegen run (paths are relative to the DataGenie repo root)."""

    parsed: ParsedLLD
    written_paths: list[Path] = field(default_factory=list)
    planned_paths: list[Path] = field(default_factory=list)
    branch: str | None = None
    git_sha: str | None = None
    draft_pr: dict[str, Any] | None = None
    log: list[str] = field(default_factory=list)


class CodegenAgent:
    """
    Parse an LLD, optionally pull RAG context from the FAISS index, generate artifacts,
    write under ``REPO_PATH``, and optionally branch / commit / push / draft PR.
    """

    def __init__(self, repo_path: Path | str | None = None) -> None:
        try:
            from config.settings import settings
        except ImportError:
            settings = None  # type: ignore[assignment]
        root = Path(__file__).resolve().parents[1]
        self._settings = settings
        self._default_repo = Path(
            repo_path
            or (getattr(settings, "repo_path", None) if settings else None)
            or (root / "knowledge_base/repo")
        ).resolve()

    def _repo(self, opts: CodegenOptions) -> Path:
        return Path(opts.repo_path or self._default_repo).resolve()

    def _rag_context(self, query: str, top_k: int) -> str:
        if not query.strip():
            return ""
        try:
            from knowledge_base.retriever import KnowledgeRetriever

            r = KnowledgeRetriever()
            r.load()
            return r.retrieve_context(query, top_k=top_k, doc_types={"notebook", "ddl", "config"})
        except Exception as e:
            logger.warning("Knowledge RAG skipped: %s", e)
            return ""

    def run(self, lld_path: str | Path, options: CodegenOptions | None = None) -> CodegenResult:
        opts = options or CodegenOptions()
        lld = Path(lld_path).resolve()
        log: list[str] = []
        parsed = parse_lld_file(lld)
        if not parsed.notebooks:
            raise ValueError("LLD has no ## Notebook sections — nothing to generate.")

        log.append(f"Parsed LLD: {len(parsed.notebooks)} notebook(s).")
        repo = self._repo(opts)
        planned: list[Path] = []
        files_to_write: list[tuple[Path, str]] = []

        pipe = parsed.pipeline
        pipeline_job_id = (pipe.get("Pipeline job id", "") or "").strip().strip("`") or "UNKNOWN_PIPELINE"

        for nb in sorted(parsed.notebooks, key=lambda n: n.index):
            job = nb.databricks_job_name.strip()
            if not job:
                raise ValueError(f"Notebook {nb.index} has empty databricks_job_name (fix LLD Field table).")

            rag = ""
            if opts.use_rag:
                q = f"{job} {nb.target_table} {nb.transformation_logic}".strip()[:4000]
                rag = self._rag_context(q, opts.rag_top_k)
                if rag:
                    log.append(f"Notebook {nb.index}: attached RAG context ({len(rag)} chars).")
                else:
                    log.append(f"Notebook {nb.index}: no RAG context.")

            rel_nb = Path("src") / "databricks_notebook" / opts.notebook_subdir / f"{job}.py"
            rel_json = Path("src") / "config" / "metadata_json" / f"{job}_config.json"
            rel_ddl = _ddl_rel_path(nb)
            rel_test = unit_test_rel_path(nb)

            files_to_write.append(
                (rel_nb, generate_notebook_py(nb, pipe, rag_context=rag or None)),
            )
            files_to_write.append(
                (rel_json, generate_notebook_config_json(nb, pipe, rag_context=rag)),
            )
            files_to_write.append((rel_ddl, generate_ddl_sql(nb)))
            files_to_write.append((rel_test, generate_unit_test_py(nb)))

            planned.extend([rel_nb, rel_json, rel_ddl, rel_test])

        main_hcl_parts: list[str] = []
        var_hcl_parts: list[str] = []
        for nb in sorted(parsed.notebooks, key=lambda n: n.index):
            mod_hcl, var_hcl = generate_terraform_snippets(nb, pipeline_job_id)
            main_hcl_parts.append(mod_hcl.rstrip() + "\n")
            var_hcl_parts.append(var_hcl.rstrip() + "\n")

        rel_main_tf = Path("iaac/services/databricks_resources/main.tf")
        rel_var_tf = Path("iaac/services/databricks_resources/variable.tf")
        main_tf_path = repo / rel_main_tf
        var_tf_path = repo / rel_var_tf
        existing_main = main_tf_path.read_text(encoding="utf-8") if main_tf_path.is_file() else ""
        existing_var = var_tf_path.read_text(encoding="utf-8") if var_tf_path.is_file() else ""
        sep_main = "\n\n" if existing_main.strip() else ""
        sep_var = "\n\n" if existing_var.strip() else ""
        new_main = existing_main.rstrip() + sep_main + "\n\n".join(main_hcl_parts).rstrip() + "\n"
        new_var = existing_var.rstrip() + sep_var + "\n\n".join(var_hcl_parts).rstrip() + "\n"
        files_to_write.append((rel_main_tf, new_main))
        files_to_write.append((rel_var_tf, new_var))
        planned.extend([rel_main_tf, rel_var_tf])

        dag_slug = _pipeline_dag_slug(parsed)
        rel_dag = Path("src") / "dag" / f"{dag_slug}_dag.dir" / f"{dag_slug}_dag.py"
        files_to_write.append((rel_dag, generate_dag_py(parsed)))
        planned.append(rel_dag)

        written: list[Path] = []
        if opts.dry_run:
            log.append("Dry run: no files written.")
            return CodegenResult(parsed=parsed, planned_paths=planned, log=log)

        if not opts.write_files:
            log.append("write_files=False: skipping disk writes.")
            return CodegenResult(parsed=parsed, planned_paths=planned, log=log)

        for rel, body in files_to_write:
            dest = repo / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body, encoding="utf-8")
            written.append(rel)
            log.append(f"Wrote {rel}")

        result = CodegenResult(parsed=parsed, written_paths=written, planned_paths=planned, log=log)

        need_branch = opts.create_git_branch or opts.open_draft_pr
        need_commit = opts.commit_and_push or opts.open_draft_pr
        if not (need_branch or need_commit):
            return result

        git = GitTools(repo)
        base = (
            opts.git_base_branch
            or (getattr(self._settings, "git_base_branch", None) if self._settings else None)
            or "main"
        )
        prefix = getattr(self._settings, "git_branch_prefix", "codegen") if self._settings else "codegen"
        branch = opts.git_branch_name or f"{prefix}/lld-{dag_slug[:40]}-{int(time.time())}"

        if need_branch:
            git.create_branch(branch, from_branch=base)
            result.branch = branch
            log.append(f"Git branch: {branch}")
        elif need_commit:
            branch = git.current_branch()
            result.branch = branch

        if need_commit:
            msg = f"codegen: pipeline {pipeline_job_id} from {lld.name}"
            sha = git.commit_all(msg)
            result.git_sha = sha
            git.push(branch=branch)
            log.append(f"Committed {sha[:8]} and pushed.")

        if opts.open_draft_pr:
            gh = GitHubClient()
            title = opts.pr_title or f"[CodeGen] {pipe.get('Pipeline name', pipeline_job_id)}"
            body = (
                f"Auto-generated from LLD `{lld.name}`.\n\n"
                f"- Notebooks: {len(parsed.notebooks)}\n"
                f"- Branch: `{branch}`\n"
            )
            result.draft_pr = gh.create_draft_pull(
                title=title[:240],
                head_branch=branch,
                base_branch=base,
                body=body,
            )
            log.append(f"Draft PR: {result.draft_pr.get('html_url', '')}")

        return result
