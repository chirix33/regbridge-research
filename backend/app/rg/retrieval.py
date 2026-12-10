"""Small deterministic lexical utilities: tokenisation, BM25, coverage.

Used by the pipeline to pick candidate sentences for the semantic check, and by the offline model.
W4 may reuse ``lexical_tags`` as the keyword tagger of B-Rules.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

_TOKEN = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
STOPWORDS = frozenset(
    """a an and are as at be been by for from has have how if in into is it its of on or such that
    the their there these this those to was were which who will with within any all each other
    than then they them we our us not no can may should would could also both either where when
    what why including include includes described describe description report reported reporting
    details detail used using use any""".split()
)


def tokenize(text: str) -> list[str]:
    return [
        token for token in _TOKEN.findall(text.lower()) if token not in STOPWORDS and len(token) > 1
    ]


def _stem(token: str) -> str:
    for suffix in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def terms(text: str) -> list[str]:
    return [_stem(token) for token in tokenize(text)]


class BM25:
    def __init__(self, documents: Sequence[str], k1: float = 1.2, b: float = 0.75) -> None:
        self.docs = [terms(doc) for doc in documents]
        self.k1, self.b = k1, b
        self.avgdl = sum(len(doc) for doc in self.docs) / max(len(self.docs), 1) or 1.0
        df: Counter[str] = Counter()
        for doc in self.docs:
            df.update(set(doc))
        n = len(self.docs)
        self.idf = {
            term: math.log(1 + (n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()
        }
        self.tf = [Counter(doc) for doc in self.docs]

    def scores(self, query: str) -> list[float]:
        query_terms = terms(query)
        result = []
        for index, doc in enumerate(self.docs):
            length = len(doc) or 1
            score = 0.0
            for term in query_terms:
                freq = self.tf[index].get(term, 0)
                if freq:
                    score += (
                        self.idf.get(term, 0.0)
                        * freq
                        * (self.k1 + 1)
                        / (freq + self.k1 * (1 - self.b + self.b * length / self.avgdl))
                    )
            result.append(score)
        return result

    def top(self, query: str, k: int) -> list[tuple[int, float]]:
        ranked = sorted(enumerate(self.scores(query)), key=lambda pair: (-pair[1], pair[0]))
        return [(index, score) for index, score in ranked[:k] if score > 0]


def coverage(requirement: str, passages: Sequence[str]) -> float:
    """Share of the requirement's content terms that appear in the passages."""
    wanted = set(terms(requirement))
    if not wanted:
        return 0.0
    present: set[str] = set()
    for passage in passages:
        present.update(terms(passage))
    return len(wanted & present) / len(wanted)


def lexical_tags(
    sentences: Sequence[tuple[str, str]],
    items: Sequence[tuple[str, str]],
    *,
    min_score: float = 4.0,
    max_items: int = 2,
) -> list[tuple[str, list[str], float]]:
    """Keyword tagger: (sid, text) x (item_id, item_text) -> [(sid, item_ids, confidence)]."""
    if not items:
        return []
    index = BM25([text for _, text in items])
    tagged: list[tuple[str, list[str], float]] = []
    for sid, text in sentences:
        scores = index.scores(text)
        ranked = sorted(range(len(items)), key=lambda i: (-scores[i], i))
        best = scores[ranked[0]] if ranked else 0.0
        if best < min_score:
            continue
        chosen = [
            items[i][0] for i in ranked[:max_items] if scores[i] >= max(min_score, 0.8 * best)
        ]
        confidence = round(min(0.95, 0.4 + best / 25.0), 3)
        tagged.append((sid, chosen, confidence))
    return tagged
