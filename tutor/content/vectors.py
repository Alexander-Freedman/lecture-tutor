"""Meaning-based search vectors (optional): fastembed, local, no API key.

Same model as tutor/memory (BAAI/bge-small-en-v1.5, 384 dims, ~70 MB download on first use).
If fastembed is not installed, or TUTOR_CONTENT_VECTORS=0, search uses keywords only.
"""

from __future__ import annotations

import os

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
_models: dict = {}


def model_name() -> str:
    return os.environ.get("TUTOR_CONTENT_EMBED_MODEL", DEFAULT_MODEL)


def enabled() -> bool:
    if os.environ.get("TUTOR_CONTENT_VECTORS", "1").strip() == "0":
        return False
    try:
        import fastembed  # noqa: F401
    except ImportError:
        return False
    return True


def _model():
    name = model_name()
    if name not in _models:
        from fastembed import TextEmbedding

        _models[name] = TextEmbedding(name)
    return _models[name]


def _unit(rows):
    import numpy as np

    arr = np.asarray(rows, dtype=np.float32)
    return arr / np.maximum(np.linalg.norm(arr, axis=-1, keepdims=True), 1e-12)


def embed_passages(texts: list[str]) -> list[bytes]:
    """One float32 unit vector per text, as bytes for SQLite."""
    return [row.tobytes() for row in _unit(list(_model().passage_embed(texts)))]


def rank(query: str, rows: list[tuple[int, bytes]], limit: int) -> list[int]:
    """Row ids from `rows` [(id, vector bytes)], most similar to `query` first."""
    import numpy as np

    if not rows:
        return []
    q = _unit(list(_model().query_embed([query])))[0]
    matrix = np.stack([np.frombuffer(blob, dtype=np.float32) for _, blob in rows])
    order = np.argsort(-(matrix @ q))[:limit]
    return [rows[i][0] for i in order]
