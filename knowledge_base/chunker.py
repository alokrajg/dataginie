"""Split indexed repo files into text chunks with stable metadata for RAG."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator


@dataclass
class DocumentChunk:
    """One searchable segment of a source file."""

    text: str
    source_path: str  # posix relative to repo root
    doc_type: str  # notebook | framework | json_config | dag | ddl | terraform | test | unknown
    language: str
    start_line: int
    end_line: int
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "source_path": self.source_path,
            "doc_type": self.doc_type,
            "language": self.language,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, d: dict) -> DocumentChunk:
        return cls(
            text=d["text"],
            source_path=d["source_path"],
            doc_type=d["doc_type"],
            language=d["language"],
            start_line=int(d["start_line"]),
            end_line=int(d["end_line"]),
            extra=dict(d.get("extra") or {}),
        )


def classify_doc_type(rel_posix: str) -> str:
    """Map relative path to indexer doc_type (see readme knowledge base table)."""
    p = rel_posix.replace("\\", "/").lower()
    if "databricks_notebook" in p and p.endswith(".py"):
        if p.endswith("common_functions.py"):
            return "framework"
        return "notebook"
    if "metadata_json" in p and p.endswith(".json"):
        return "json_config"
    if "/dag/" in p and "_dag.dir" in p and p.endswith(".py"):
        return "dag"
    if "/brms/" in p and p.endswith(".csv"):
        return "brms_csv"
    if "db/resources" in p and p.endswith(".sql"):
        return "ddl"
    if "databricks_resources" in p and p.endswith(".tf"):
        return "terraform"
    if p.startswith("test/") and p.endswith(".py"):
        return "test"
    return "unknown"


def discover_repo_files(repo_root: Path) -> list[Path]:
    """Collect files under ``repo_root`` that match knowledge-base indexing rules."""
    repo_root = repo_root.resolve()
    if not repo_root.is_dir():
        return []

    candidates: list[Path] = []
    globs: list[tuple[str, str]] = [
        ("src/databricks_notebook/**/*.py", "py"),
        ("src/config/metadata_json/**/*.json", "json"),
        ("src/dag/**/*_dag.dir/**/*.py", "py"),
        ("src/BRMS/**/*.csv", "csv"),
        ("db/resources/**/*.sql", "sql"),
        ("iaac/services/databricks_resources/**/*.tf", "tf"),
        ("test/**/*.py", "py"),
    ]
    for pattern, _ in globs:
        for path in repo_root.glob(pattern):
            if path.is_file():
                candidates.append(path)
    # de-dupe, stable order
    seen: set[str] = set()
    unique: list[Path] = []
    for p in sorted(candidates, key=lambda x: str(x).lower()):
        key = str(p.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _rel_posix(repo_root: Path, path: Path) -> str:
    return path.resolve().relative_to(repo_root.resolve()).as_posix()


def _language_for_suffix(suffix: str) -> str:
    return {".py": "python", ".sql": "sql", ".tf": "hcl", ".json": "json", ".csv": "csv"}.get(
        suffix, "text"
    )


def _line_windows(lines: list[str], max_lines: int, overlap: int) -> Iterator[tuple[int, int, str]]:
    n = len(lines)
    if n == 0:
        return
    step = max(1, max_lines - overlap)
    start = 0
    while start < n:
        end = min(n, start + max_lines)
        body = "".join(lines[start:end])
        yield start + 1, end, body
        if end >= n:
            break
        start += step


def _chunk_python_like(
    text: str, rel: str, doc_type: str, max_lines: int = 140, overlap: int = 35
) -> list[DocumentChunk]:
    lines = text.splitlines(keepends=True)
    chunks: list[DocumentChunk] = []
    for start_line, end_line, body in _line_windows(lines, max_lines, overlap):
        body_stripped = body.strip()
        if len(body_stripped) < 40:
            continue
        chunks.append(
            DocumentChunk(
                text=body_stripped,
                source_path=rel,
                doc_type=doc_type,
                language="python",
                start_line=start_line,
                end_line=end_line,
            )
        )
    return chunks or [
        DocumentChunk(
            text=text.strip() or " ",
            source_path=rel,
            doc_type=doc_type,
            language="python",
            start_line=1,
            end_line=max(1, len(lines)),
        )
    ]


def _chunk_sql(text: str, rel: str) -> list[DocumentChunk]:
    # split on semicolons; merge tiny fragments
    parts = [p.strip() for p in re.split(r";\s*\n?", text) if p.strip()]
    merged: list[str] = []
    buf = ""
    for p in parts:
        if len(buf) + len(p) < 2800:
            buf = f"{buf}\n{p}".strip() if buf else p
        else:
            if buf:
                merged.append(buf)
            buf = p
    if buf:
        merged.append(buf)
    if not merged:
        merged = [text.strip() or " "]
    out: list[DocumentChunk] = []
    line = 1
    for i, body in enumerate(merged):
        out.append(
            DocumentChunk(
                text=body,
                source_path=rel,
                doc_type="ddl",
                language="sql",
                start_line=line,
                end_line=line,
                extra={"sql_fragment_index": i},
            )
        )
    return out


def _chunk_json(text: str, rel: str) -> list[DocumentChunk]:
    try:
        pretty = json.dumps(json.loads(text), indent=2, sort_keys=True)
    except (json.JSONDecodeError, TypeError):
        pretty = text
    max_chars = 6000
    if len(pretty) <= max_chars:
        return [
            DocumentChunk(
                text=pretty,
                source_path=rel,
                doc_type="json_config",
                language="json",
                start_line=1,
                end_line=pretty.count("\n") + 1,
            )
        ]
    chunks: list[DocumentChunk] = []
    pos = 0
    idx = 0
    while pos < len(pretty):
        piece = pretty[pos : pos + max_chars]
        chunks.append(
            DocumentChunk(
                text=piece,
                source_path=rel,
                doc_type="json_config",
                language="json",
                start_line=idx + 1,
                end_line=idx + piece.count("\n"),
                extra={"json_part": idx},
            )
        )
        pos += max_chars - 400
        idx += 1
    return chunks


def _chunk_csv(text: str, rel: str) -> list[DocumentChunk]:
    lines = text.splitlines()
    max_rows = 200
    if len(lines) <= max_rows:
        body = text.strip() or " "
        return [
            DocumentChunk(
                text=body,
                source_path=rel,
                doc_type="brms_csv",
                language="csv",
                start_line=1,
                end_line=len(lines),
            )
        ]
    chunks: list[DocumentChunk] = []
    header = lines[0] if lines else ""
    for i in range(1, len(lines), max_rows):
        block = [header] + lines[i : i + max_rows]
        chunks.append(
            DocumentChunk(
                text="\n".join(block),
                source_path=rel,
                doc_type="brms_csv",
                language="csv",
                start_line=i,
                end_line=min(len(lines), i + max_rows - 1),
                extra={"csv_slice": f"{i}-{i+max_rows}"},
            )
        )
    return chunks


def _chunk_terraform(text: str, rel: str) -> list[DocumentChunk]:
    # split on top-level blocks (rough)
    blocks = re.split(r"\n(?=(?:resource|module|variable|output|data)\s+[\"{])", text)
    blocks = [b.strip() for b in blocks if b.strip()]
    if not blocks:
        blocks = [text.strip() or " "]
    out: list[DocumentChunk] = []
    for i, body in enumerate(blocks):
        if len(body) > 8000:
            for j, (sl, el, frag) in enumerate(_line_windows(body.splitlines(keepends=True), 200, 40)):
                out.append(
                    DocumentChunk(
                        text=frag.strip(),
                        source_path=rel,
                        doc_type="terraform",
                        language="hcl",
                        start_line=j + 1,
                        end_line=el,
                        extra={"tf_block": i, "sub": j},
                    )
                )
        else:
            out.append(
                DocumentChunk(
                    text=body,
                    source_path=rel,
                    doc_type="terraform",
                    language="hcl",
                    start_line=i + 1,
                    end_line=i + body.count("\n"),
                    extra={"tf_block": i},
                )
            )
    return out


def chunk_file(repo_root: Path, path: Path) -> list[DocumentChunk]:
    """Return chunks for a single file under ``repo_root``."""
    repo_root = repo_root.resolve()
    path = path.resolve()
    rel = _rel_posix(repo_root, path)
    doc_type = classify_doc_type(rel)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    suffix = path.suffix.lower()
    if suffix == ".py":
        return _chunk_python_like(text, rel, doc_type if doc_type != "unknown" else "notebook")
    if suffix == ".sql":
        return _chunk_sql(text, rel)
    if suffix == ".json":
        return _chunk_json(text, rel)
    if suffix == ".csv":
        return _chunk_csv(text, rel)
    if suffix == ".tf":
        return _chunk_terraform(text, rel)
    return [
        DocumentChunk(
            text=text.strip() or " ",
            source_path=rel,
            doc_type=doc_type,
            language=_language_for_suffix(suffix),
            start_line=1,
            end_line=text.count("\n") + 1,
        )
    ]
