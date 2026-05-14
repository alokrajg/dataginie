"""Index cloned DataGenie repo chunks into FAISS and retrieve similar patterns for RAG."""

from knowledge_base.builder import KnowledgeBaseBuilder
from knowledge_base.chunker import DocumentChunk, chunk_file, classify_doc_type, discover_repo_files
from knowledge_base.retriever import KnowledgeRetriever

__all__ = [
    "KnowledgeBaseBuilder",
    "KnowledgeRetriever",
    "DocumentChunk",
    "chunk_file",
    "classify_doc_type",
    "discover_repo_files",
]
