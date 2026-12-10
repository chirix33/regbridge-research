"""Retrieval components for B-RAG and B-Agent: BM25, dense embeddings, RRF and reranking.

Dense embedding and cross-encoder reranking use local open models through ``fastembed`` (ONNX,
CPU), installed from the optional ``rag`` dependency group. Model names are pinned in
``DEFAULT_EMBEDDER`` / ``DEFAULT_RERANKER`` and recorded in run manifests. Tests use the
deterministic hashing implementations below and never download weights.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

DEFAULT_EMBEDDER = "BAAI/bge-small-en-v1.5"
DEFAULT_RERANKER = "Xenova/ms-marco-MiniLM-L-6-v2"

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was were "
    "will with which who whom what when where how not no".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, documents: Sequence[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.docs = [tokenize(d) for d in documents]
        self.lengths = [len(d) for d in self.docs]
        self.avg = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        self.freqs = [Counter(d) for d in self.docs]
        df: Counter[str] = Counter()
        for doc in self.docs:
            df.update(set(doc))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str) -> list[float]:
        terms = tokenize(query)
        out: list[float] = []
        for freq, length in zip(self.freqs, self.lengths, strict=True):
            score = 0.0
            for term in terms:
                tf = freq.get(term, 0)
                if not tf:
                    continue
                norm = tf + self.k1 * (1 - self.b + self.b * length / (self.avg or 1.0))
                score += self.idf.get(term, 0.0) * tf * (self.k1 + 1) / norm
            out.append(score)
        return out


class Embedder(Protocol):
    name: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class Reranker(Protocol):
    name: str

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]: ...


class HashingEmbedder:
    """Deterministic bag-of-hashed-words embedder for tests and offline smoke runs."""

    name = "hashing-embedder-v1"

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vec = [0.0] * self.dim
            for token in tokenize(text):
                index = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim
                vec[index] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


class OverlapReranker:
    """Deterministic token-overlap reranker for tests and offline smoke runs."""

    name = "overlap-reranker-v1"

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]:
        q = set(tokenize(query))
        return [len(q & set(tokenize(t))) / (len(q) or 1) for t in texts]


class FastEmbedEmbedder:  # pragma: no cover - needs the optional rag extra and model weights
    def __init__(self, model_name: str = DEFAULT_EMBEDDER) -> None:
        from fastembed import TextEmbedding

        self.name = model_name
        self._model = TextEmbedding(model_name=model_name)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._model.embed(list(texts))]


class FastEmbedReranker:  # pragma: no cover - needs the optional rag extra and model weights
    def __init__(self, model_name: str = DEFAULT_RERANKER) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = model_name
        self._model = TextCrossEncoder(model_name=model_name)

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, list(texts))]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def rrf(rankings: Sequence[Sequence[int]], k: int = 60) -> dict[int, float]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, index in enumerate(ranking, start=1):
            fused[index] = fused.get(index, 0.0) + 1.0 / (k + rank)
    return fused


@dataclass(frozen=True)
class Hit:
    index: int
    score: float
    bm25_rank: int | None
    dense_rank: int | None


class HybridRetriever:
    """BM25 + dense, fused by RRF, then cross-encoder rerank of the fused top ``candidates``."""

    def __init__(
        self,
        passages: Sequence[str],
        embedder: Embedder,
        reranker: Reranker | None,
        *,
        candidates: int = 30,
        rrf_k: int = 60,
    ) -> None:
        self.passages = list(passages)
        self.bm25 = BM25(self.passages)
        self.embedder = embedder
        self.reranker = reranker
        self.candidates = candidates
        self.rrf_k = rrf_k
        self._vectors = embedder.embed(self.passages) if self.passages else []

    def search(self, query: str, top_k: int) -> list[Hit]:
        if not self.passages:
            return []
        bm = self.bm25.scores(query)
        bm_rank = sorted(range(len(bm)), key=lambda i: (-bm[i], i))
        qv = self.embedder.embed([query])[0]
        dense = [cosine(qv, v) for v in self._vectors]
        dense_rank = sorted(range(len(dense)), key=lambda i: (-dense[i], i))
        fused = rrf([bm_rank[: self.candidates * 2], dense_rank[: self.candidates * 2]], self.rrf_k)
        pool = sorted(fused, key=lambda i: (-fused[i], i))[: self.candidates]
        if self.reranker is not None:
            scores = self.reranker.rerank(query, [self.passages[i] for i in pool])
            ranked = sorted(zip(pool, scores, strict=True), key=lambda p: (-p[1], p[0]))
        else:
            ranked = [(i, fused[i]) for i in pool]
        bm_pos = {i: r for r, i in enumerate(bm_rank, start=1)}
        dn_pos = {i: r for r, i in enumerate(dense_rank, start=1)}
        return [Hit(i, s, bm_pos.get(i), dn_pos.get(i)) for i, s in ranked[:top_k]]


def build_retrieval_backends(kind: str) -> tuple[Embedder, Reranker | None]:
    """``local`` = pinned fastembed models; ``hashing`` = deterministic offline stand-ins."""

    if kind == "hashing":
        return HashingEmbedder(), OverlapReranker()
    if kind == "local":
        return FastEmbedEmbedder(), FastEmbedReranker()
    raise ValueError(f"unknown retrieval backend {kind!r}")
