# retriever.py — Single responsibility: ChromaDB semantic search

import os
import shutil
import tempfile
import threading

from . import config

_lock = threading.Lock()
_collection = None
_embedder = None


def _load():
    """Load lazily so the API can start (and /health can answer) immediately."""
    global _collection, _embedder
    with _lock:
        if _collection is None:
            import chromadb
            from chromadb.config import Settings
            from .embedder import Embedder

            embedder = Embedder()
            embedder.embed("warm up")  # loads the model now, not on the first case
            # Chroma writes to its folder even when only reading, so work on a copy.
            workdir = os.path.join(tempfile.mkdtemp(prefix="caseiq-chroma-"), "db")
            shutil.copytree(config.CHROMA_PATH, workdir)
            client = chromadb.PersistentClient(path=workdir, settings=Settings(anonymized_telemetry=False))
            _collection = client.get_collection(config.CHROMA_COLLECTION)
            _embedder = embedder
    return _collection, _embedder


def warm_up() -> None:
    try:
        _load()
        print("[retriever] case library ready")
    except Exception as e:
        print(f"[retriever] case library unavailable: {type(e).__name__}: {e}")


def is_ready() -> bool:
    return _collection is not None


def retrieve(query_text: str, n_results: int = 3) -> list[dict]:
    """Return the closest case-library entries as [{title, company, text}]."""
    if not query_text or not query_text.strip():
        return []
    collection, embedder = _load()
    results = collection.query(
        query_embeddings=[embedder.embed(query_text)],
        # Ask for extra: about a quarter of the library is unfilled template text.
        n_results=min(n_results * 4, collection.count()),
    )
    found = []
    for text, meta in zip(results["documents"][0], results["metadatas"][0]):
        if "[Insert" in text:
            continue
        found.append({"title": meta.get("title", "Case"), "company": meta.get("company", ""), "text": text})
    return found[:n_results]
