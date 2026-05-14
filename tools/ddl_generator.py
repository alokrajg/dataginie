"""Generate SQL / Liquibase-oriented DDL from LLD target schema + physical layer."""

from __future__ import annotations

from .lld_parser import LLDNotebook
from .template_env import render_template


def _spark_to_sql(t: str) -> str:
    t = t.strip().upper()
    mapping = {
        "STRING": "STRING",
        "INT": "INT",
        "BIGINT": "BIGINT",
        "TINYINT": "TINYINT",
        "BOOLEAN": "BOOLEAN",
        "DATE": "DATE",
        "TIMESTAMP": "TIMESTAMP",
        "DOUBLE": "DOUBLE",
        "FLOAT": "FLOAT",
        "ARRAY<STRING>": "ARRAY<STRING>",
    }
    return mapping.get(t, t)


def _physical(notebook: LLDNotebook, needle: str) -> str:
    for k, v in notebook.target_physical.items():
        if needle.lower() in k.lower():
            return v.split("_(user)")[0].strip().strip("_").strip().strip("`")
    return ""


def generate_ddl_sql(notebook: LLDNotebook) -> str:
    """Return a single SQL file body (Delta / UC style — review before apply)."""
    if not notebook.target_table:
        return "-- No target_table parsed from LLD\n"

    fq = notebook.target_table
    loc = _physical(notebook, "location") or _physical(notebook, "s3")
    fmt = (_physical(notebook, "format") or "delta").lower()
    tbl_type = (_physical(notebook, "table type") or "EXTERNAL").upper()

    columns: list[dict[str, str]] = []
    for c in notebook.target_columns:
        name = c.get("column", "").strip("`")
        st = _spark_to_sql(c.get("spark_type", "STRING"))
        null = " NOT NULL" if c.get("nullable", "Y").upper().startswith("N") else ""
        columns.append({"name": name, "spark_sql": st, "not_null": null})

    if not columns:
        columns = [{"name": "placeholder", "spark_sql": "STRING", "not_null": ""}]

    part_keys: list[str] = []
    for c in notebook.target_columns:
        if "partition" in c.get("key_partition", "").lower():
            part_keys.append(c.get("column", "").strip("`"))

    part_clause = ""
    if part_keys:
        part_clause = "\nPARTITIONED BY (" + ", ".join(f"`{p}`" for p in part_keys) + ")"

    loc_clause = f"\nLOCATION '{loc}'" if loc else ""

    header = f"""-- Auto-generated DDL (MVP) for {notebook.databricks_job_name}
-- Target: {fq}
-- Review against Unity Catalog / Liquibase standards before merge.

"""

    managed_note = ""
    if tbl_type == "MANAGED" and loc:
        managed_note = "\n-- NOTE: MANAGED table with LOCATION — verify org convention.\n"

    return render_template(
        "ddl_table.sql.j2",
        header=header,
        fq=fq,
        columns=columns,
        fmt=fmt,
        part_clause=part_clause,
        loc_clause=loc_clause,
        managed_note=managed_note,
    )
