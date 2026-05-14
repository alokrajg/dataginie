"""Generate Databricks-style notebook ``.py`` source from parsed LLD + optional RAG context."""

from __future__ import annotations

import textwrap

from .lld_parser import LLDNotebook
from .template_env import render_template


def generate_notebook_py(
    notebook: LLDNotebook,
    pipeline: dict[str, str],
    *,
    rag_context: str | None = None,
) -> str:
    """Return notebook Python source (Databricks ``# Databricks notebook source`` format)."""
    widgets: list[str] = []
    for p in notebook.parameters:
        nm = p.get("name", "").strip()
        if not nm:
            continue
        ex = str(p.get("example", "")).replace('"', '\\"')
        widgets.append(f'dbutils.widgets.text("{nm}", "{ex}", "{nm}")')
    widgets.append(
        f'dbutils.widgets.text("JobID", "", "Databricks job catalog id for {notebook.databricks_job_name}")'
    )

    widget_block = "\n".join(widgets) if widgets else "# (no parameters table parsed)"

    rag_block = ""
    if rag_context and rag_context.strip():
        rag_block = "\n# --- RAG context (trim in production) ---\n"
        rag_block += "\n".join(
            "# " + line for line in textwrap.wrap(rag_context.strip()[:4000], width=100)
        )
        rag_block += "\n# --- end RAG ---\n"

    logic = notebook.transformation_logic.strip()
    if not logic:
        logic_body = "    pass  # TODO: transformation from LLD"
    else:
        logic_body = "\n".join("    # " + ln if ln else "    #" for ln in logic.splitlines())

    return render_template(
        "notebook_base.py.j2",
        job_name=notebook.databricks_job_name,
        widget_block=widget_block,
        pipeline_name=pipeline.get("Pipeline name", ""),
        source_tables=list(notebook.source_tables),
        target_line=f"# Target: {notebook.target_table}" if notebook.target_table else "# Target: <unknown>",
        write_mode=notebook.write_mode or "unknown",
        rag_block=rag_block,
        logic_body=logic_body,
    )
