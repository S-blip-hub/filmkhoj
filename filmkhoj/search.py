"""The search box: works out what was typed and blends the four methods.

1. A title or actor typed exactly, or with a small typo, goes to the top.
2. Otherwise keyword (BM25) and meaning (embeddings) results are merged with
   reciprocal rank fusion, which needs no tuning between their two score scales.
"""
import gzip
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .fuzzy import FuzzyNames
from .lexical import Bm25
from .semantic import Encoder, SemanticIndex
from .suggest import Suggester
from .text import fold, story, story_sentences, terms

ROOT = Path(__file__).resolve().parents[1]
RRF_K = 30
MEANING_WEIGHT = 3.0


def read_movies(root: Path = ROOT) -> list[dict]:
    return json.loads(gzip.decompress((root / "data/movies.json.gz").read_bytes()))


def story_text(movie: dict) -> str:
    return f"{', '.join(movie['genres'])} film. {story(movie['plot'])}"


class SearchEngine:
    def __init__(self, movies: list[dict], vectors, encoder: Encoder | None = None):
        self.semantic = SemanticIndex([m["id"] for m in movies], vectors["stories"], vectors["sentences"], vectors["owners"], encoder or Encoder())
        self.load(movies)
        self._cached = lru_cache(maxsize=2048)(self._search)

    @classmethod
    def from_files(cls, root: Path = ROOT, encoder: Encoder | None = None) -> "SearchEngine":
        movies = read_movies(root)
        read = lambda *names: np.frombuffer(b"".join((root / "web/data" / n).read_bytes() for n in names), np.int8).reshape(-1, 384)  # noqa: E731
        rows = np.frombuffer((root / "web/data/owners.bin").read_bytes(), np.uint16)
        return cls(movies, {"stories": read("stories.bin"), "sentences": read("sentences-1.bin", "sentences-2.bin"),
                            "owners": np.array([m["id"] for m in movies])[rows]}, encoder)

    def load(self, movies: list[dict]) -> None:
        self.movies = {m["id"]: m for m in movies}
        self.suggest = Suggester(movies)
        self.titles = FuzzyNames([(m["title"], m["id"]) for m in movies])
        people: dict[str, list[int]] = {}
        for m in movies:
            for name in m["cast"]:
                people.setdefault(name, []).append(m["id"])
        self.people = people
        self.names = list(people)
        self.actors = FuzzyNames([(name, n) for n, name in enumerate(self.names)])
        self.lexical = Bm25(movies)

    # Changes made by an admin

    def upsert(self, movie: dict) -> None:
        self.semantic.add(movie["id"], story_text(movie), story_sentences(movie["plot"]))
        self.load([m for m in self.movies.values() if m["id"] != movie["id"]] + [movie])
        self._cached.cache_clear()

    def delete(self, film: int) -> None:
        self.semantic.remove(film)
        self.load([m for m in self.movies.values() if m["id"] != film])
        self._cached.cache_clear()

    # Search

    def fuzzy(self, query: str, limit: int = 20) -> list[dict]:
        hits = []
        for film, score, name in self.titles(query, limit):
            hits.append({"id": film, "score": round(score, 4), "why": "title" if score == 1 or fold(name) in (fold(query), "the " + fold(query)) else "typo", "matched": name})
        for person, score, name in self.actors(query, 3):
            if score < 0.8:
                continue
            for film in sorted(self.people[name], key=lambda i: -self.movies[i]["year"]):
                hits.append({"id": film, "score": round(score - 0.05, 4), "why": "cast", "matched": name})
        seen, out = set(), []
        for h in sorted(hits, key=lambda h: -h["score"]):
            if h["id"] not in seen:
                seen.add(h["id"])
                out.append(h)
        return out[:limit]

    def blended(self, query: str, limit: int = 20) -> list[dict]:
        words, meaning = self.lexical(query, 50), self.semantic(query, 50)
        score: dict[int, float] = {}
        for ranked, weight in ((words, 1.0), (meaning, MEANING_WEIGHT)):
            for place, (film, _) in enumerate(ranked, 1):
                score[film] = score.get(film, 0) + weight / (RRF_K + place)
        by_words = {f for f, _ in words[:20]}
        by_meaning = {f for f, _ in meaning[:20]}
        out = []
        for film in sorted(score, key=lambda f: (-score[f], f))[:limit]:
            why = "both" if film in by_words and film in by_meaning else "meaning" if film in by_meaning else "words"
            out.append({"id": film, "score": round(score[film], 5), "why": why, "matched": None})
        return out

    def _search(self, query: str, limit: int) -> tuple:
        names = self.fuzzy(query, limit)
        # A long sentence is a description, not a misspelt title.
        sure = [h for h in names if h["score"] >= (0.75 if len(terms(query)) <= 4 else 0.9)]
        if sure and sure[0]["why"] in ("title", "typo") and sure[0]["score"] >= 0.75:
            rest = self.around(sure[0]["id"], limit)
        else:
            rest = self.blended(query, limit)
        seen = {h["id"] for h in sure}
        return tuple((sure + [h for h in rest if h["id"] not in seen])[:limit])

    def around(self, film: int, limit: int) -> list[dict]:
        """Once we know which film was meant: its sequels first, then films with a similar story."""
        name = fold(self.movies[film]["title"]).removeprefix("the ")
        series = [m for m in self.movies.values() if m["id"] != film and (fold(m["title"]).removeprefix("the ") + " ").startswith(name + " ")]
        series.sort(key=lambda m: m["year"])
        out = [{"id": m["id"], "score": 0.5, "why": "series", "matched": name} for m in series[:8]]
        known = {h["id"] for h in out}
        out += [{"id": f, "score": round(s, 4), "why": "similar", "matched": None} for f, s in self.semantic.similar(film, limit) if f not in known]
        return out[:limit]

    def search(self, query: str, limit: int = 20, genre: str | None = None, start: int | None = None, end: int | None = None) -> list[dict]:
        query = query.strip()
        if not query:
            return []
        wide = 200 if genre or start or end else limit
        out = []
        for hit in self._cached(query, wide):
            m = self.movies[hit["id"]]
            if genre and genre not in m["genres"] or start and m["year"] < start or end and m["year"] > end:
                continue
            out.append({**hit, "movie": m})
        return out[:limit]

    def similar(self, film: int, limit: int = 6) -> list[dict]:
        return [{"id": f, "score": round(s, 3), "movie": self.movies[f]} for f, s in self.semantic.similar(film, limit)]
