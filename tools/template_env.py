"""Shared Jinja2 environment for ``templates/*.j2`` (codegen artifacts)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader


def templates_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "templates"


@lru_cache(maxsize=1)
def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(templates_dir())),
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def render_template(name: str, **context: object) -> str:
    """Render a template file under ``templates/`` (e.g. ``notebook_base.py.j2``)."""
    return _environment().get_template(name).render(**context).rstrip() + "\n"
