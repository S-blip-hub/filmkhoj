"""Score the search box and write eval/results.json.

Two tests:
- typos: 400 titles with one or two random spelling mistakes; is the right film first?
- stories: 100 films described in plain words, without using the title. A third of the
  descriptions were used to pick the blend weight; the scores come from the other two thirds.
"""
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from filmkhoj import search as search_module  # noqa: E402
from filmkhoj.search import SearchEngine  # noqa: E402
from filmkhoj.text import fold  # noqa: E402


def misspell(title: str, rng: random.Random) -> str:
    text = list(fold(title))
    for _ in range(1 if len(text) < 9 else 2):
        i = rng.randrange(1, len(text) - 1)
        kind = rng.choice(["swap", "drop", "double", "replace"])
        if kind == "swap":
            text[i], text[i + 1] = text[i + 1], text[i]
        elif kind == "drop":
            del text[i]
        elif kind == "double":
            text.insert(i, text[i])
        else:
            text[i] = rng.choice("abcdefghijklmnopqrstuvwxyz")
    return "".join(text)


def rank_of(targets: set[int], ranked: list[int]) -> int:
    return next((n for n, film in enumerate(ranked, 1) if film in targets), 0)


def summary(ranks: list[int]) -> dict:
    n = len(ranks)
    hit = lambda k: round(100 * sum(1 for r in ranks if 0 < r <= k) / n, 1)  # noqa: E731
    return {"n": n, "first": hit(1), "top_5": hit(5), "top_10": hit(10), "mrr": round(sum(1 / r for r in ranks if r) / n, 3)}


def main() -> None:
    engine = SearchEngine.from_files()
    by_title: dict[str, set[int]] = {}
    for m in engine.movies.values():
        by_title.setdefault(m["title"], set()).add(m["id"])

    rng = random.Random(7)
    long_enough = sorted(t for t in by_title if len(fold(t)) >= 6)
    typos = [(t, misspell(t, rng)) for t in rng.sample(long_enough, 400)]
    typo_scores = {
        "keyword only": summary([rank_of(by_title[t], [f for f, _ in engine.lexical(q, 10)]) for t, q in typos]),
        "full search": summary([rank_of(by_title[t], [h["id"] for h in engine.search(q, 10)]) for t, q in typos]),
    }

    stories = json.loads((ROOT / "eval/stories.json").read_text("utf-8"))
    tune, test = [s for n, s in enumerate(stories) if n % 3 == 0], [s for n, s in enumerate(stories) if n % 3]

    def blended(rows):
        return summary([rank_of(by_title[s["film"]], [h["id"] for h in engine.blended(s["query"], 10)]) for s in rows])

    weights = {}
    for w in (0.5, 1.0, 2.0, 3.0, 5.0):
        search_module.MEANING_WEIGHT = w
        weights[str(w)] = blended(tune)["mrr"]
    best = float(max(weights, key=weights.get))
    search_module.MEANING_WEIGHT = best
    story_scores = {
        "keyword only": summary([rank_of(by_title[s["film"]], [f for f, _ in engine.lexical(s["query"], 10)]) for s in test]),
        "meaning only": summary([rank_of(by_title[s["film"]], [f for f, _ in engine.semantic(s["query"], 10)]) for s in test]),
        "full search": summary([rank_of(by_title[s["film"]], [h["id"] for h in engine.search(s["query"], 10)]) for s in test]),
    }

    times = []
    for q in [q for _, q in typos[:100]] + [s["query"] for s in stories]:
        engine._cached.cache_clear()
        start = time.perf_counter()
        engine.search(q, 20)
        times.append(1000 * (time.perf_counter() - start))
    times.sort()
    typed = []
    for t, _ in typos[:100]:
        start = time.perf_counter()
        engine.suggest(t[:4])
        typed.append(1000 * (time.perf_counter() - start))

    result = {"films": len(engine.movies), "typos": typo_scores, "stories": story_scores,
              "blend_weight": {"chosen": best, "mrr_on_tuning_third": weights},
              "speed_ms": {"search_median": round(statistics.median(times), 1), "search_p95": round(times[int(.95 * len(times))], 1),
                           "autocomplete_median": round(statistics.median(typed), 2)},
              "missed": [s["query"] for s in test if not rank_of(by_title[s["film"]], [h["id"] for h in engine.search(s["query"], 10)])]}
    (ROOT / "eval/results.json").write_text(json.dumps(result, indent=2), "utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
