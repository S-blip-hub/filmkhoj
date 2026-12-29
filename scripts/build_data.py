"""Build data/movies.json.gz from the open wikipedia-movie-data set.

    python scripts/build_data.py path/to/movies.json

Source: https://github.com/prust/wikipedia-movie-data (scraped from Wikipedia).
The film descriptions are Wikipedia text, shared under CC BY-SA 4.0. data/open_films.json adds
five openly licensed Blender films, which are the ones that can actually be played.
"""
import gzip
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from filmkhoj.text import fold  # noqa: E402

SKIP_GENRES = {"Erotic", "Short", "Silent", "Performance", "Live Action", "Documentary"}
RENAME = {"Sport": "Sports", "Suspense": "Thriller", "Animated": "Animation", "Biography": "Biopic"}


def clean(plot: str) -> str:
    return re.sub(r"\s+", " ", plot).strip()


def main(source: str) -> None:
    rows, seen = [], set()
    for m in json.loads(Path(source).read_text("utf-8")):
        plot = clean(m.get("extract") or "")
        genres = [RENAME.get(g, g) for g in m.get("genres", [])]
        if len(plot) < 380 or m["year"] < 1950 or len(m.get("cast") or []) < 3 or not genres:
            continue
        if set(genres) & SKIP_GENRES or re.search(r"\bupcoming\b|unreleased", plot):
            continue
        key = (fold(m["title"]), m["year"])
        if key in seen:
            continue
        seen.add(key)
        rows.append({"title": m["title"], "year": m["year"], "genres": sorted(set(genres)),
                     "cast": m["cast"][:8], "plot": plot, "wiki": m["href"]})
    for film in json.loads((ROOT / "data" / "open_films.json").read_text("utf-8")):
        rows.append({**film, "open": True})
    rows.sort(key=lambda r: (fold(r["title"]), r["year"]))
    for i, r in enumerate(rows, 1):
        r["id"] = i
    out = ROOT / "data" / "movies.json.gz"
    out.write_bytes(gzip.compress(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(f"{len(rows)} films -> {out.relative_to(ROOT)} ({out.stat().st_size/1e6:.1f} MB)")


if __name__ == "__main__":
    main(sys.argv[1])
