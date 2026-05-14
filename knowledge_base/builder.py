"""Build and persist a FAISS index over chunked repository files for RAG."""

from __future__ import annotations

import json
import logging
import os
import pickle
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

from knowledge_base.chunker import DocumentChunk, chunk_file, discover_repo_files

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

_PLACEHOLDER_TEXT = (
    "[NO_FILES_INDEXED] Clone your DataGenie repo into knowledge_base/repo/ "
    "and run build() again."
)


class KnowledgeBaseBuilder:
    """
    Walk ``repo_path`` with :func:`discover_repo_files`, chunk each file, embed with
    sentence-transformers, and write ``index.faiss`` + ``chunks.pkl`` + ``manifest.json``
    under ``index_dir``.
    """

    def __init__(
        self,
        repo_path: str | Path | None = None,
        index_dir: str | Path | None = None,
        embedding_model: str | None = None,
    ) -> None:
        try:
            from config.settings import settings
        except ImportError:  # pragma: no cover - tests without config package path
            settings = None  # type: ignore[assignment]

        root = Path(__file__).resolve().parents[1]
        self.repo_path = Path(
            repo_path or (settings.repo_path if settings else root / "knowledge_base/repo")
        )
        self.index_dir = Path(
            index_dir
            or (settings.knowledge_base_path if settings else root / "knowledge_base/data/faiss_index")
        )
        self.embedding_model = (
            embedding_model
            or os.environ.get("KB_EMBEDDING_MODEL")
            or (settings.kb_embedding_model if settings and settings.kb_embedding_model else None)
            or DEFAULT_EMBEDDING_MODEL
        )

    def _artifact_paths(self) -> dict[str, Path]:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        return {
            "index": self.index_dir / "index.faiss",
            "chunks": self.index_dir / "chunks.pkl",
            "manifest": self.index_dir / "manifest.json",
        }

    def build(self) -> Path:
        """Create the FAISS index and sidecar files. Returns ``index_dir``."""
        paths = self._artifact_paths()
        self.index_dir.mkdir(parents=True, exist_ok=True)

        files = discover_repo_files(self.repo_path)
        all_chunks: list[DocumentChunk] = []
        for fp in tqdm(files, desc="Chunking files", unit="file"):
            try:
                all_chunks.extend(chunk_file(self.repo_path, fp))
            except Exception as e:  # noqa: BLE001
                logger.warning("Skip %s: %s", fp, e)

        if not all_chunks:
            logger.warning("No chunks produced — writing placeholder index.")
            all_chunks = [
                DocumentChunk(
                    text=_PLACEHOLDER_TEXT,
                    source_path="__placeholder__",
                    doc_type="unknown",
                    language="text",
                    start_line=1,
                    end_line=1,
                )
            ]

        logger.info("Loading embedding model %s …", self.embedding_model)
        model = SentenceTransformer(self.embedding_model)
        dim = model.get_sentence_embedding_dimension()

        texts = [c.text for c in all_chunks]
        batch_size = int(os.environ.get("KB_ENCODE_BATCH_SIZE", "32"))
        embeddings = model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=True,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        if not isinstance(embeddings, np.ndarray):
            embeddings = np.asarray(embeddings, dtype=np.float32)
        embeddings = embeddings.astype(np.float32, copy=False)
        if embeddings.ndim != 2 or embeddings.shape[0] != len(all_chunks):
            raise RuntimeError("Embedding shape mismatch")
        # cosine similarity via inner product on L2-normalized vectors
        faiss.normalize_L2(embeddings)

        index = faiss.IndexFlatIP(dim)
        index.add(embeddings)

        faiss.write_index(index, str(paths["index"]))
        with open(paths["chunks"], "wb") as f:
            pickle.dump([c.to_dict() for c in all_chunks], f, protocol=pickle.HIGHEST_PROTOCOL)

        manifest: dict[str, Any] = {
            "version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "embedding_model": self.embedding_model,
            "embedding_dim": dim,
            "num_chunks": len(all_chunks),
            "num_source_files": len(files),
            "repo_path": str(self.repo_path.resolve()),
            "index_dir": str(self.index_dir.resolve()),
        }
        with open(paths["manifest"], "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

        logger.info(
            "Indexed %s chunks from %s files → %s",
            len(all_chunks),
            len(files),
            self.index_dir,
        )
        return self.index_dir.resolve()

    def rebuild(self) -> Path:
        """Remove existing artifacts and :meth:`build` again."""
        if self.index_dir.exists():
            for child in self.index_dir.iterdir():
                if child.name == ".gitkeep":
                    continue
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    shutil.rmtree(child)
        return self.build()
