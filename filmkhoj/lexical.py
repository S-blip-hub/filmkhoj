"""BM25 keyword search over title, cast, genre and plot, with the title counted most."""
import math
from collections import Counter, defaultdict

from .text import terms

WEIGHTS = {"title": 4, "cast": 2, "genres": 2, "plot": 1}


class Bm25:
    def __init__(self, movies: list[dict], k1: float = 1.2, b: float = 0.75):
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        lengths, counts = [], []
        for m in movies:
            tf: Counter = Counter()
            for field, weight in WEIGHTS.items():
                value = m[field] if isinstance(m[field], str) else " ".join(m[field])
                for t in terms(value):
                    tf[t] += weight
            counts.append((m["id"], tf))
            lengths.append(sum(tf.values()))
        average, total = sum(lengths) / len(lengths), len(movies)
        for (mid, tf), length in zip(counts, lengths):
            for t, f in tf.items():
                self.postings[t].append((mid, f * (k1 + 1) / (f + k1 * (1 - b + b * length / average))))
        self.idf = {t: math.log(1 + (total - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def __call__(self, query: str, limit: int = 50) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for t in set(terms(query)):
            for mid, weight in self.postings.get(t, ()):
                scores[mid] += weight * self.idf[t]
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:limit]
