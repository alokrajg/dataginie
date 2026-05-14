"""Query the FAISS knowledge index for similar repo patterns."""

from __future__ import annotations

import json
import logging
import os
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from knowledge_base.builder import DEFAULT_EMBEDDING_MODEL
from knowledge_base.chunker import DocumentChunk

logger = logging.getLogger(__name__)


@dataclass
class RetrievalHit:
    """One chunk returned from a similarity search."""

    chunk: DocumentChunk
    score: float
    rank: int


class KnowledgeRetriever:
    """Load persisted FAISS index + chunks and run top-k similarity search."""

    def __init__(
        self,
        index_dir: str | Path | None = None,
        embedding_model: str | None = None,
    ) -> None:
        try:
            from config.settings import settings
        except ImportError:
            settings = None  # type: ignore[assignment]

        root = Path(__file__).resolve().parents[1]
        self.index_dir = Path(
            index_dir
            or (settings.knowledge_base_path if settings else root / "knowledge_base/data/faiss_index")
        )
        self._index: faiss.Index | None = None
        self._chunks: list[DocumentChunk] = []
        self._manifest: dict[str, Any] = {}
        self._model: SentenceTransformer | None = None
        self._embedding_model_name = (
            embedding_model
            or os.environ.get("KB_EMBEDDING_MODEL")
            or (settings.kb_embedding_model if settings and settings.kb_embedding_model else None)
        )

    def _paths(self) -> dict[str, Path]:
        return {
            "index": self.index_dir / "index.faiss",
            "chunks": self.index_dir / "chunks.pkl",
            "manifest": self.index_dir / "manifest.json",
        }

    def load(self) -> None:
        """Load index, chunk metadata, and embedding model from disk."""
        paths = self._paths()
        if not paths["index"].exists() or not paths["chunks"].exists():
            raise FileNotFoundError(
                f"Missing index under {self.index_dir}. Run KnowledgeBaseBuilder().build() first."
            )
        with open(paths["manifest"], "r", encoding="utf-8") as f:
            self._manifest = json.load(f)
        model_name = (
            self._embedding_model_name
            or self._manifest.get("embedding_model")
            or DEFAULT_EMBEDDING_MODEL
        )
        logger.info("Loading retriever model %s …", model_name)
        self._model = SentenceTransformer(model_name)
        self._index = faiss.read_index(str(paths["index"]))
        with open(paths["chunks"], "rb") as f:
            raw = pickle.load(f)
        self._chunks = [DocumentChunk.from_dict(d) for d in raw]
        if self._index.ntotal != len(self._chunks):
            raise ValueError(
                f"FAISS ntotal={self._index.ntotal} != chunks={len(self._chunks)}; rebuild index."
            )

    @property
    def is_loaded(self) -> bool:
        return self._index is not None and self._model is not None

    def retrieve(
        self,
        query: str,
        top_k: int = 8,
        doc_types: set[str] | None = None,
    ) -> list[RetrievalHit]:
        """
        Return up to ``top_k`` chunks most similar to ``query``.

        ``doc_types`` filters by chunk ``doc_type`` (e.g. ``{"notebook", "ddl"}``).
        """
        if not self.is_loaded:
            self.load()
        assert self._model is not None and self._index is not None

        multiplier = 12 if doc_types else 1
        k_search = min(self._index.ntotal, max(top_k * multiplier, top_k))
        q = self._model.encode(
            [query],
            convert_to_numpy=True,
            normalize_embeddings=True,
        ).astype(np.float32)
        faiss.normalize_L2(q)
        scores, indices = self._index.search(q, k_search)
        hits: list[RetrievalHit] = []
        for rank, (score, idx) in enumerate(zip(scores[0].tolist(), indices[0].tolist())):
            if idx < 0:
                continue
            chunk = self._chunks[idx]
            if doc_types is not None and chunk.doc_type not in doc_types:
                continue
            hits.append(RetrievalHit(chunk=chunk, score=float(score), rank=len(hits)))
            if len(hits) >= top_k:
                break
        return hits

    def retrieve_context(
        self,
        query: str,
        top_k: int = 6,
        doc_types: set[str] | None = None,
        max_chars: int = 12000,
    ) -> str:
        """Concatenate top hits into a single string for LLM context (truncated)."""
        parts: list[str] = []
        n = 0
        for hit in self.retrieve(query, top_k=top_k, doc_types=doc_types):
            header = f"### {hit.chunk.source_path} ({hit.chunk.doc_type}) L{hit.chunk.start_line}-{hit.chunk.end_line}\n"
            block = header + hit.chunk.text.strip() + "\n\n"
            if n + len(block) > max_chars:
                break
            parts.append(block)
            n += len(block)
        return "".join(parts).strip()
