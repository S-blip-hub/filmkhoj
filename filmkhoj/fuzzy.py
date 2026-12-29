"""Typo-tolerant title and cast search.

Trigrams narrow 5,700 films to a few dozen candidates, then an edit distance that
counts swapped letters as one mistake decides how close each one really is.
"""
from collections import defaultdict

from .text import fold


def trigrams(text: str) -> set[str]:
    padded = f"  {text} "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def distance(a: str, b: str, cap: int) -> int:
    """Damerau-Levenshtein (adjacent swaps count once), stopping early past `cap`."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    before, prev = [], list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            row[j] = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                row[j] = min(row[j], before[j - 2] + 1)
        if min(row) > cap:
            return cap + 1
        before, prev = prev, row
    return prev[-1]


def allowed(length: int) -> int:
    """How many mistakes to forgive: none in very short names, up to three in long ones."""
    return 0 if length < 4 else 1 if length < 6 else 2 if length < 12 else 3


class FuzzyNames:
    def __init__(self, names: list[tuple[str, int]]):
        """`names` holds (name, film id) pairs; a film can appear under several names."""
        self.names = [(fold(n), n, i) for n, i in names if fold(n)]
        self.index = defaultdict(list)
        self.size = []
        for n, (folded, _, _) in enumerate(self.names):
            grams = trigrams(folded)
            self.size.append(len(grams))
            for g in grams:
                self.index[g].append(n)

    def __call__(self, query: str, limit: int = 20) -> list[tuple[int, float, str]]:
        q = fold(query)
        if not q:
            return []
        shared: dict[int, int] = defaultdict(int)
        grams = trigrams(q)
        for g in grams:
            for n in self.index.get(g, ()):
                shared[n] += 1
        likely = sorted(shared, key=lambda n: -2 * shared[n] / (len(grams) + self.size[n]))[:80]
        best: dict[int, tuple[float, str]] = {}
        for n in likely:
            folded, name, film = self.names[n]
            forms = [folded] + ([folded[4:]] if folded.startswith("the ") else [])
            cap = allowed(min(len(q), len(folded)))
            d = min(distance(q, f, cap) for f in forms)
            if d > cap:
                continue
            score = 1 - d / max(len(q), len(folded))
            if score > best.get(film, (0, ""))[0]:
                best[film] = (score, name)
        ranked = sorted(((f, s, n) for f, (s, n) in best.items()), key=lambda x: (-x[1], x[0]))
        return ranked[:limit]
