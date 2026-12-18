"""Local embedding and reranking models (ONNX, CPU). No API calls, no per-query cost."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .config import settings


@lru_cache
def _embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(settings().embed_model)


@lru_cache
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(settings().rerank_model)


# bge models expect this prefix on queries (not on passages) for retrieval
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def embed_passages(texts: list[str], batch_size: int = 64) -> list[np.ndarray]:
    return list(_embedder().embed(texts, batch_size=batch_size))


def embed_query(text: str) -> np.ndarray:
    return next(iter(_embedder().embed([QUERY_PREFIX + text])))


def rerank(query: str, texts: list[str]) -> list[float]:
    return list(_reranker().rerank(query, texts))
