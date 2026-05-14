"""Generate Airflow DAG Python for a parsed multi-notebook LLD."""

from __future__ import annotations

import re

from .lld_parser import ParsedLLD
from .template_env import render_template
from .terraform_generator import airflow_job_var_name


def _dag_id(pipeline_job_id: str) -> str:
    s = pipeline_job_id.strip().strip("`").lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:120] or "datagenie_pipeline"


def _task_id(notebook_index: int, job_name: str) -> str:
    base = job_name.lower().replace("-", "_")
    base = re.sub(r"[^a-z0-9_]", "_", base)
    base = re.sub(r"_+", "_", base).strip("_")
    tid = f"nb{notebook_index}_{base}"[:120]
    return tid or f"nb{notebook_index}"


def generate_dag_py(parsed: ParsedLLD) -> str:
    """Full ``dag.py`` source (single pipeline) via ``dag_pipeline.py.j2``."""
    pipe = parsed.pipeline
    pid = pipe.get("Pipeline job id", "").strip().strip("`") or "pipeline"
    dag_id = _dag_id(pid)
    schedule = pipe.get("Airflow schedule", "0 2 * * *").strip().strip("`")
    owner = "DG"
    od = pipe.get("Owner / domain", "")
    if "`" in od:
        m = re.search(r"`([^`]+)`", od)
        if m:
            owner = m.group(1)

    tasks: list[dict[str, str]] = []
    task_names: list[str] = []
    for nb in parsed.notebooks:
        tname = _task_id(nb.index, nb.databricks_job_name)
        task_names.append(tname)
        tasks.append(
            {
                "task_var": tname,
                "task_id": tname,
                "airflow_var": airflow_job_var_name(nb.databricks_job_name),
            }
        )

    if len(task_names) > 1:
        dep_block = "    " + " >> ".join(task_names)
    else:
        dep_block = "    pass  # single-notebook DAG"

    return render_template(
        "dag_pipeline.py.j2",
        dag_id=dag_id,
        schedule=schedule,
        owner=owner,
        tasks=tasks,
        dep_block=dep_block,
    )
