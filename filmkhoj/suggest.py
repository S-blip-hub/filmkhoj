"""Autocomplete: films and actors whose name has a word starting with what was typed."""
from bisect import bisect_left

from .text import fold


class Suggester:
    def __init__(self, movies: list[dict]):
        self.entries = []          # (label, kind, id, folded, weight)
        cast_count: dict[str, int] = {}
        for m in movies:
            self.entries.append((m["title"], "film", m["id"], fold(m["title"]), m["year"]))
            for name in m["cast"]:
                cast_count[name] = cast_count.get(name, 0) + 1
        for name, n in cast_count.items():
            if n >= 2:
                self.entries.append((name, "actor", None, fold(name), n))
        # Every word start is a key, so "ring" finds "The Lord of the Rings".
        self.keys = sorted((" ".join(e[3].split()[i:]), n) for n, e in enumerate(self.entries)
                           for i in range(len(e[3].split())))
        self.starts = [k for k, _ in self.keys]

    def __call__(self, typed: str, limit: int = 8) -> list[dict]:
        q = fold(typed)
        if not q:
            return []
        found: dict[int, bool] = {}
        for i in range(bisect_left(self.starts, q), len(self.keys)):
            key, n = self.keys[i]
            if not key.startswith(q):
                break
            found[n] = found.get(n, False) or self.entries[n][3].startswith(q)

        def rank(n: int):
            label, kind, _, folded, weight = self.entries[n]
            bare = folded[4:] if folded.startswith("the ") else folded
            return (folded != q and bare != q, not (found[n] or bare.startswith(q)), kind != "film", -weight if kind == "actor" else len(folded), label)

        out = []
        for n in sorted(found, key=rank)[:limit]:
            label, kind, mid, _, weight = self.entries[n]
            out.append({"text": label, "kind": kind, "id": mid, "year": weight if kind == "film" else None})
        return out
