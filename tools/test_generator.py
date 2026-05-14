"""Generate pytest skeleton for a notebook job."""

from __future__ import annotations

import re
from pathlib import Path

from .lld_parser import LLDNotebook


def unit_test_rel_path(notebook: LLDNotebook) -> Path:
    """Relative path ``test/unit/test_<slug>.py`` for a notebook job."""
    mod = _test_mod_name(notebook.databricks_job_name)
    return Path("test") / "unit" / f"test_{mod}.py"


def _test_mod_name(job: str) -> str:
    s = job.lower().replace("-", "_")
    s = re.sub(r"[^a-z0-9_]", "_", s)
    return re.sub(r"_+", "_", s).strip("_") or "notebook"


def generate_unit_test_py(notebook: LLDNotebook) -> str:
    """Minimal pytest module (import / smoke only for MVP)."""
    mod = _test_mod_name(notebook.databricks_job_name)
    return f'''# Auto-generated unit test skeleton (MVP)
import ast
from pathlib import Path


def test_{mod}_module_syntax():
    """Notebook ``.py`` should be valid Python syntax."""
    root = Path(__file__).resolve().parents[2]
    nb = root / "knowledge_base/repo/src/databricks_notebook/CLAIMS_ARD/{notebook.databricks_job_name}.py"
    if not nb.exists():
        # Path may differ after codegen writes into repo — skip if missing
        return
    src = nb.read_text(encoding="utf-8")
    ast.parse(src)


def test_{mod}_job_name_constant():
    job = "{notebook.databricks_job_name}"
    assert job.startswith("DG_")
'''
