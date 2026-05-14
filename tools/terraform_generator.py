"""Generate Terraform ``module`` + ``variable`` fragments for ``databricks_resources``."""

from __future__ import annotations

import re

from .lld_parser import LLDNotebook
from .template_env import render_template

_TF_SPLIT = "###DATAGENIE_TF_VAR###"


def _physical(notebook: LLDNotebook, needle: str) -> str:
    for k, v in notebook.target_physical.items():
        if needle.lower() in k.lower():
            return v.split("_(user)")[0].strip().strip("_").strip()
    return ""


def _hcl_snake(s: str) -> str:
    s = s.lower().replace("-", "_")
    s = re.sub(r"[^a-z0-9_]", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "job"


def airflow_job_var_name(databricks_job_name: str) -> str:
    """Airflow ``var.value.<NAME>`` token (upper snake + ``_JOB_ID``)."""
    return f"{databricks_job_name.upper()}_JOB_ID"


def generate_terraform_snippets(
    notebook: LLDNotebook,
    pipeline_job_id: str,
) -> tuple[str, str]:
    """Return ``(module_hcl, variable_hcl)`` for one notebook (``terraform_job.tf.j2``)."""
    ident = _hcl_snake(notebook.databricks_job_name)
    raw = render_template(
        "terraform_job.tf.j2",
        module_ident=ident,
        job=notebook.databricks_job_name,
        pipeline_job_id=pipeline_job_id,
        target_location=_physical(notebook, "location") or _physical(notebook, "s3"),
        source_schema_id=_physical(notebook, "source schema"),
        target_schema_id=_physical(notebook, "target schema"),
        write_mode=notebook.write_mode,
        variable_name=f"{ident}_job_id",
        job_for_description=notebook.databricks_job_name,
    )
    if _TF_SPLIT not in raw:
        raise RuntimeError("terraform_job.tf.j2 missing DATAGENIE_TF_VAR split marker")
    mod, var = raw.split(_TF_SPLIT, 1)
    return mod.strip() + "\n", var.strip() + "\n"


def generate_module_hcl(notebook: LLDNotebook, pipeline_job_id: str) -> str:
    """Single ``module`` block for ``main.tf``."""
    return generate_terraform_snippets(notebook, pipeline_job_id)[0]


def generate_variable_hcl(notebook: LLDNotebook, pipeline_job_id: str = "") -> str:
    """One ``variable`` block for ``variable.tf``."""
    return generate_terraform_snippets(notebook, pipeline_job_id)[1]
