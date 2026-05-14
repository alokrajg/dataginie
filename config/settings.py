"""Load configuration from `.env` at the repository root."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(_ROOT / ".env", override=False)


class Settings:
    """Application config from the environment."""

    def __init__(self) -> None:
        self.openai_api_key = os.getenv("OPENAI_API_KEY", "")
        self.llm_model = os.getenv("LLM_MODEL", "gpt-4o")
        self.llm_temperature = float(os.getenv("LLM_TEMPERATURE", "0.0"))
        self.llm_max_tokens = int(os.getenv("LLM_MAX_TOKENS", "8192"))

        self.datagenie_env = os.getenv("DATAGENIE_ENV", "dev")
        self.common_functions_path = os.getenv(
            "COMMON_FUNCTIONS_PATH",
            str(_ROOT / "knowledge_base/repo/src/databricks_notebook/CLAIMS_ARD/common_functions.py"),
        )

        self.knowledge_base_path = os.getenv(
            "KNOWLEDGE_BASE_PATH",
            str(_ROOT / "knowledge_base/data/faiss_index"),
        )
        self.standards_path = os.getenv(
            "STANDARDS_PATH",
            str(_ROOT / "knowledge_base/standards"),
        )
        self.repo_path = os.getenv("REPO_PATH", str(_ROOT / "knowledge_base/repo"))
        self.kb_embedding_model = os.getenv("KB_EMBEDDING_MODEL", "")

        self.git_base_branch = os.getenv("GIT_BASE_BRANCH", "main")
        self.git_branch_prefix = os.getenv("GIT_BRANCH_PREFIX", "codegen")
        self.git_commit_author_name = os.getenv(
            "GIT_COMMIT_AUTHOR_NAME",
            "DataGenie CodeGen Agent",
        )
        self.git_commit_author_email = os.getenv(
            "GIT_COMMIT_AUTHOR_EMAIL",
            "codegen@localhost",
        )

        self.github_token = os.getenv("GITHUB_TOKEN", "")
        self.github_repo = os.getenv("GITHUB_REPO", "")

        self.log_level = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()
