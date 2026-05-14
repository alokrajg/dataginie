"""Parse Markdown LLDs (DataGenie standards) into structured dicts for codegen."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _strip_inline(s: str) -> str:
    s = s.strip().strip("*").strip()
    if s.startswith("`") and s.endswith("`"):
        s = s[1:-1]
    return s.strip()


def _parse_markdown_table(lines: list[str]) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in lines:
        line = line.rstrip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and set(cells[0]) <= {"-"}:
            continue  # separator
        rows.append(cells)
    return rows


def _table_to_kv(rows: list[list[str]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows:
        if len(row) < 2:
            continue
        k = _strip_inline(row[0])
        v = _strip_inline("|".join(row[1:]) if len(row) > 2 else row[1])
        if k and not k.lower().startswith("field"):
            out[k] = v
    return out


def _extract_section_lines(text: str, heading: str) -> list[str]:
    """Return lines under ``## {heading}`` until the next ``## `` at level 2 or EOF."""
    esc = re.escape(heading)
    m = re.search(rf"^##\s+{esc}\s*$", text, re.MULTILINE | re.IGNORECASE)
    if not m:
        return []
    start = m.end()
    rest = text[start:]
    m2 = re.search(r"^##\s+", rest, re.MULTILINE)
    block = rest[: m2.start()] if m2 else rest
    return block.splitlines()


def _extract_bullet_list(lines: list[str], start_idx: int) -> tuple[list[str], int]:
    items: list[str] = []
    i = start_idx
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith("- "):
            items.append(_strip_inline(ln[2:]))
            i += 1
            continue
        if ln.startswith("* "):
            items.append(_strip_inline(ln[2:]))
            i += 1
            continue
        if not ln or ln.startswith("---"):
            i += 1
            continue
        if ln.startswith("#") or ln.startswith("|") or ln.startswith(">"):
            break
        if ln.startswith("**"):
            break
        break
    return items, i


def _find_line_index(lines: list[str], needle: str) -> int:
    for i, ln in enumerate(lines):
        if needle.lower() in ln.lower():
            return i
    return -1


@dataclass
class LLDNotebook:
    index: int
    databricks_job_name: str
    depends_on: str
    source_tables: list[str] = field(default_factory=list)
    source_ddl_refs: list[dict[str, str]] = field(default_factory=list)
    target_table: str = ""
    target_columns: list[dict[str, str]] = field(default_factory=list)
    target_physical: dict[str, str] = field(default_factory=dict)
    write_mode: str = ""
    transformation_logic: str = ""
    parameters: list[dict[str, str]] = field(default_factory=list)
    raw_section: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "databricks_job_name": self.databricks_job_name,
            "depends_on": self.depends_on,
            "source_tables": list(self.source_tables),
            "source_ddl_refs": list(self.source_ddl_refs),
            "target_table": self.target_table,
            "target_columns": list(self.target_columns),
            "target_physical": dict(self.target_physical),
            "write_mode": self.write_mode,
            "transformation_logic": self.transformation_logic,
            "parameters": list(self.parameters),
        }


@dataclass
class ParsedLLD:
    """Structured representation of a pipeline LLD."""

    raw_markdown: str
    pipeline: dict[str, str]
    notebooks: list[LLDNotebook]

    def to_dict(self) -> dict[str, Any]:
        return {
            "pipeline": dict(self.pipeline),
            "notebooks": [n.to_dict() for n in self.notebooks],
        }


def _parse_notebook_section(index: int, block: str) -> LLDNotebook:
    lines = block.splitlines()
    raw = block.strip()
    nb = LLDNotebook(
        index=index,
        databricks_job_name="",
        depends_on="none",
        raw_section=raw,
    )

    # Key table (Field | Value)
    tbl_start = _find_line_index(lines, "| Field |")
    if tbl_start >= 0:
        tbl_lines: list[str] = []
        j = tbl_start
        while j < len(lines) and lines[j].strip().startswith("|"):
            tbl_lines.append(lines[j])
            j += 1
        kv = _table_to_kv(_parse_markdown_table(tbl_lines))
        for k, v in kv.items():
            lk = k.lower()
            if "databricks job name" in lk or "job name" == lk.replace("*", "").strip().lower():
                nb.databricks_job_name = _strip_inline(v)
            if "depends on" in lk:
                nb.depends_on = v.strip() or "none"

    # Source tables
    si = _find_line_index(lines, "**Source table")
    if si >= 0:
        items, _ = _extract_bullet_list(lines, si + 1)
        nb.source_tables = items

    # Source DDL table
    sdi = _find_line_index(lines, "**Source DDL**")
    if sdi >= 0:
        j = sdi + 1
        while j < len(lines) and not lines[j].strip().startswith("|"):
            j += 1
        tbl_lines = []
        while j < len(lines) and lines[j].strip().startswith("|"):
            tbl_lines.append(lines[j])
            j += 1
        rows = _parse_markdown_table(tbl_lines)
        if rows and len(rows[0]) >= 2:
            hdr = [c.lower() for c in rows[0]]
            for row in rows[1:]:
                if len(row) >= 2 and "source" in " ".join(hdr):
                    nb.source_ddl_refs.append(
                        {"source_object": _strip_inline(row[0]), "ddl_reference": _strip_inline(row[1])}
                    )

    # Target table (first bullet)
    ti = _find_line_index(lines, "**Target table**")
    if ti >= 0:
        items, _ = _extract_bullet_list(lines, ti + 1)
        if items:
            nb.target_table = items[0]

    # Target table schema — markdown table with Column | Spark type | ...
    tsi = _find_line_index(lines, "**Target table schema**")
    if tsi >= 0:
        j = tsi + 1
        while j < len(lines) and not lines[j].strip().startswith("|"):
            j += 1
        tbl_lines = []
        while j < len(lines) and lines[j].strip().startswith("|"):
            tbl_lines.append(lines[j])
            j += 1
        rows = _parse_markdown_table(tbl_lines)
        if len(rows) >= 2:
            for row in rows[1:]:
                if len(row) >= 5:
                    nb.target_columns.append(
                        {
                            "column": _strip_inline(row[0]),
                            "spark_type": _strip_inline(row[1]),
                            "nullable": _strip_inline(row[2]),
                            "key_partition": _strip_inline(row[3]),
                            "notes": _strip_inline(row[4]),
                        }
                    )

    # Target physical table
    tpi = _find_line_index(lines, "**Target physical")
    if tpi >= 0:
        j = tpi + 1
        while j < len(lines) and not lines[j].strip().startswith("|"):
            if lines[j].strip().startswith("```"):
                break
            j += 1
        tbl_lines = []
        while j < len(lines) and lines[j].strip().startswith("|"):
            tbl_lines.append(lines[j])
            j += 1
        nb.target_physical = _table_to_kv(_parse_markdown_table(tbl_lines))

    # Write mode
    wi = _find_line_index(lines, "**Write mode**")
    if wi >= 0 and wi + 1 < len(lines):
        ln = lines[wi + 1].strip()
        if ln.startswith("- "):
            nb.write_mode = _strip_inline(ln[2:])

    # Transformation logic — until Parameters or ---
    li = _find_line_index(lines, "**Transformation logic**")
    if li >= 0:
        buf: list[str] = []
        for k in range(li + 1, len(lines)):
            ln = lines[k]
            if ln.strip().startswith("**Parameters"):
                break
            if ln.strip() == "---":
                break
            buf.append(ln)
        nb.transformation_logic = "\n".join(buf).strip()

    # Parameters table
    pi = _find_line_index(lines, "| Parameter |")
    if pi < 0:
        pi = _find_line_index(lines, "**Parameters**")
        if pi >= 0:
            j = pi + 1
            while j < len(lines) and not lines[j].strip().startswith("|"):
                j += 1
            pi = j if j < len(lines) else -1
    if pi >= 0:
        tbl_lines: list[str] = []
        j = pi
        while j < len(lines) and lines[j].strip().startswith("|"):
            tbl_lines.append(lines[j])
            j += 1
        rows = _parse_markdown_table(tbl_lines)
        if len(rows) >= 2:
            for row in rows[1:]:
                if len(row) >= 3:
                    nb.parameters.append(
                        {
                            "name": _strip_inline(row[0]),
                            "example": _strip_inline(row[1]),
                            "notes": _strip_inline(row[2]),
                        }
                    )

    return nb


def _parse_pipeline_overview(text: str) -> dict[str, str]:
    lines = _extract_section_lines(text, "Pipeline overview")
    if not lines:
        return {}
    idx = _find_line_index(lines, "| Field |")
    if idx < 0:
        return {}
    tbl_lines: list[str] = []
    j = idx
    while j < len(lines) and lines[j].strip().startswith("|"):
        tbl_lines.append(lines[j])
        j += 1
    return _table_to_kv(_parse_markdown_table(tbl_lines))


def parse_lld_markdown(text: str) -> ParsedLLD:
    """Parse full LLD markdown into :class:`ParsedLLD`."""
    notebooks: list[LLDNotebook] = []
    # Heading must be one line only: ``\s*`` after the index must not swallow blank
    # lines, or the first ``| Field | Value |`` row is consumed into the match span.
    for m in re.finditer(r"^##\s+Notebook\s+(\d+)\b[^\n]*$", text, re.MULTILINE | re.IGNORECASE):
        idx = int(m.group(1))
        start = m.end()
        rest = text[start:]
        m2 = re.search(r"^##\s+", rest, re.MULTILINE)
        block = rest[: m2.start()] if m2 else rest
        notebooks.append(_parse_notebook_section(idx, block))
    notebooks.sort(key=lambda n: n.index)
    return ParsedLLD(raw_markdown=text, pipeline=_parse_pipeline_overview(text), notebooks=notebooks)


def parse_lld_file(path: str | Path) -> ParsedLLD:
    p = Path(path)
    return parse_lld_markdown(p.read_text(encoding="utf-8"))
