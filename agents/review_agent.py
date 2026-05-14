"""Validate generated artifacts (syntax, presence, basic consistency)."""

from __future__ import annotations

import ast
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from tools.lld_parser import LLDNotebook, ParsedLLD

logger = logging.getLogger(__name__)


@dataclass
class ReviewReport:
    """Outcome of :meth:`ReviewAgent.review`."""

    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def merge(self, other: ReviewReport) -> None:
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)
        self.ok = self.ok and other.ok


class ReviewAgent:
    """Static checks on paths produced by codegen (no cluster execution)."""

    def review(
        self,
        parsed: ParsedLLD,
        repo_root: Path,
        paths: Iterable[Path | str],
        *,
        require_notebooks_have_job_name: bool = True,
    ) -> ReviewReport:
        """
        Validate that ``paths`` exist under ``repo_root`` and meet MVP rules.

        - JSON: UTF-8, parses as JSON object/array
        - Python (``.py``): valid :func:`ast.parse`
        - ``.sql``: contains ``CREATE`` (case-insensitive)
        - ``.tf``: non-empty
        - Parsed LLD: each notebook has ``databricks_job_name`` when required
        """
        errors: list[str] = []
        warnings: list[str] = []
        root = repo_root.resolve()

        if require_notebooks_have_job_name:
            for nb in parsed.notebooks:
                if not (nb.databricks_job_name or "").strip():
                    errors.append(f"Notebook {nb.index}: missing databricks_job_name in LLD parse")

        seen: set[Path] = set()
        for p in paths:
            rel = Path(p)
            full = (root / rel).resolve() if not rel.is_absolute() else rel
            if full in seen:
                continue
            seen.add(full)

            if not full.is_file():
                errors.append(f"Missing file: {full.relative_to(root) if full.is_relative_to(root) else full}")
                continue

            suf = full.suffix.lower()
            try:
                text = full.read_text(encoding="utf-8")
            except OSError as e:
                errors.append(f"Cannot read {full}: {e}")
                continue

            if suf == ".json":
                try:
                    json.loads(text)
                except json.JSONDecodeError as e:
                    errors.append(f"Invalid JSON {full.name}: {e}")

            elif suf == ".py":
                try:
                    ast.parse(text, filename=str(full))
                except SyntaxError as e:
                    errors.append(f"Syntax error in {full.name}: {e}")

            elif suf == ".sql":
                if "create" not in text.lower():
                    warnings.append(f"{full.name}: DDL does not contain CREATE (may be comment-only)")

            elif suf == ".tf":
                if not text.strip():
                    errors.append(f"Empty Terraform file: {full.name}")

            elif suf in (".md", ".txt", ""):
                pass
            else:
                warnings.append(f"Skipping unknown suffix for deep checks: {full.suffix or '(none)'}")

        # Light consistency: DAG should mention each job var when DAG file is in the set
        dag_files = [
            f
            for f in seen
            if f.is_file() and f.suffix.lower() == ".py" and f.parent.name.endswith("_dag.dir")
        ]
        if dag_files and parsed.notebooks:
            dag_text = "\n".join(f.read_text(encoding="utf-8") for f in dag_files if f.is_file())
            for nb in parsed.notebooks:
                jn = nb.databricks_job_name
                if not jn:
                    continue
                var = f"{jn.upper()}_JOB_ID"
                if var not in dag_text:
                    warnings.append(f"DAG text may not reference expected Airflow var: {var}")

        ok = not errors
        if not ok:
            logger.warning("Review failed: %s", errors)
        return ReviewReport(ok=ok, errors=errors, warnings=warnings)

    def review_notebook_llm_ready(self, notebook: LLDNotebook) -> ReviewReport:
        """Heuristic checklist before asking an LLM to fill ``transform()`` (optional)."""
        errors: list[str] = []
        warnings: list[str] = []
        if not notebook.target_table:
            errors.append("target_table is empty")
        if not notebook.target_columns:
            warnings.append("target_columns empty — DDL/columns may be incomplete")
        if not notebook.source_tables:
            warnings.append("source_tables empty")
        if not notebook.transformation_logic.strip():
            warnings.append("transformation_logic section empty or whitespace-only")
        return ReviewReport(ok=not errors, errors=errors, warnings=warnings)
