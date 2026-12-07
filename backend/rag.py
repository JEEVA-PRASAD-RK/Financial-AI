"""Tiny retrieval layer over the PDFs in ``documents/``.

Chunks overlap so a sentence cut at a boundary still appears whole in one
chunk, and ``search_many`` returns the best few matches instead of one.
"""

import re
import threading

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

# Load embedding model once per process (~90 MB).
model = SentenceTransformer("all-MiniLM-L6-v2")
_encode_lock = threading.Lock()

documents: list[str] = []
vectors: list[np.ndarray] = []

CHUNK_SIZE = 900
CHUNK_OVERLAP = 150


def split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        if end < len(text):
            # Prefer to end on a sentence boundary inside the window.
            boundary = text.rfind(". ", start + chunk_size // 2, end)
            if boundary != -1:
                end = boundary + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in chunks if c]


def _encode(texts: list[str]) -> np.ndarray:
    with _encode_lock:
        return model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)


def add_document(text: str) -> None:
    chunks = split_text(text)
    if not chunks:
        return
    for chunk, emb in zip(chunks, _encode(chunks)):
        documents.append(chunk)
        vectors.append(emb)


def build_index():
    if not vectors:
        return None
    index = faiss.IndexFlatIP(len(vectors[0]))
    index.add(np.array(vectors, dtype=np.float32))
    return index


def search_many(query: str, index, k: int = 3, min_score: float = 0.35) -> list[tuple[str, float]]:
    """Return up to ``k`` (chunk, score) pairs scoring at least ``min_score``."""
    if index is None or not query.strip():
        return []
    scores, ids = index.search(_encode([query]), min(k, len(documents)))
    return [
        (documents[i], float(s))
        for s, i in zip(scores[0], ids[0])
        if i >= 0 and float(s) >= min_score
    ]


def search(query: str, index, k: int = 1):
    """Backward-compatible single best match: ``(text, score)`` or ``(None, 0)``."""
    hits = search_many(query, index, k=max(1, k), min_score=float("-inf"))
    return hits[0] if hits else (None, 0)
