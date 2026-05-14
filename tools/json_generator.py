"""Build metadata JSON dict / serialized JSON for each notebook from parsed LLD."""

from __future__ import annotations

import json
from typing import Any

from .lld_parser import LLDNotebook
from .template_env import render_template


def generate_notebook_config_dict(
    notebook: LLDNotebook,
    pipeline: dict[str, str],
    *,
    rag_context: str | None = None,
) -> dict[str, Any]:
    """Return a JSON-serializable config object for one notebook."""
    widgets: dict[str, Any] = {}
    for p in notebook.parameters:
        name = p.get("name", "").strip()
        if not name:
            continue
        widgets[name] = {
            "example": p.get("example", ""),
            "notes": p.get("notes", ""),
        }
    return {
        "pipeline_job_id": pipeline.get("Pipeline job id", pipeline.get("**Pipeline job id**", "")),
        "pipeline_name": pipeline.get("Pipeline name", pipeline.get("**Pipeline name**", "")),
        "owner_domain": pipeline.get("Owner / domain", ""),
        "databricks_job_name": notebook.databricks_job_name,
        "depends_on": notebook.depends_on,
        "write_mode": notebook.write_mode,
        "source_tables": notebook.source_tables,
        "target_table": notebook.target_table,
        "target_physical": notebook.target_physical,
        "widgets": widgets,
        "rag_context_excerpt": (rag_context or "")[:8000],
    }


def generate_notebook_config_json(
    notebook: LLDNotebook,
    pipeline: dict[str, str],
    *,
    indent: int = 2,
    rag_context: str | None = None,
) -> str:
    """Pretty-printed JSON string for ``*_config.json`` (via ``json_config.json.j2``)."""
    # Jinja ``tojson`` indent is fixed in the template (2); keep API ``indent`` via stdlib fallback if needed.
    if indent != 2:
        return json.dumps(
            generate_notebook_config_dict(notebook, pipeline, rag_context=rag_context),
            indent=indent,
        ) + "\n"
    return render_template(
        "json_config.json.j2",
        config=generate_notebook_config_dict(notebook, pipeline, rag_context=rag_context),
    )
