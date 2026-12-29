"""Embed every film and write the files that the service and the website share (web/data)."""
import gzip
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from filmkhoj.search import read_movies, story_text  # noqa: E402
from filmkhoj.semantic import Encoder  # noqa: E402
from filmkhoj.text import story_sentences  # noqa: E402

OUT = ROOT / "web/data"


def embed(encode: Encoder, texts: list[str], batch: int = 48) -> np.ndarray:
    """Embed similar lengths together (less padding), then squeeze each vector to 8 bits."""
    order = sorted(range(len(texts)), key=lambda n: len(texts[n]))
    vectors = np.zeros((len(texts), 384), np.float32)
    for i in range(0, len(order), batch):
        rows = order[i:i + batch]
        vectors[rows] = encode([texts[n] for n in rows])
    return np.round(vectors * 127 / np.abs(vectors).max(1, keepdims=True)).astype(np.int8)


def write_films(movies: list[dict]) -> None:
    """A compact copy of the catalogue for the browser."""
    genres = sorted({g for m in movies for g in m["genres"]})
    rows = [[m["id"], m["title"], m["year"], [genres.index(g) for g in m["genres"]], m["cast"], m["plot"], m["wiki"],
             {k: m[k] for k in ("file", "minutes", "licence")} if m.get("open") else 0] for m in movies]
    text = json.dumps({"genres": genres, "films": rows}, ensure_ascii=False, separators=(",", ":"))
    (OUT / "films.json.gz").write_bytes(gzip.compress(text.encode(), mtime=0))


def main() -> None:
    movies, encode, start = read_movies(), Encoder(), time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    pairs = [(sentence, n) for n, m in enumerate(movies) for sentence in story_sentences(m["plot"])]
    sentences = embed(encode, [s for s, _ in pairs])
    half = len(sentences) // 2
    (OUT / "stories.bin").write_bytes(embed(encode, [story_text(m) for m in movies]).tobytes())
    (OUT / "sentences-1.bin").write_bytes(sentences[:half].tobytes())
    (OUT / "sentences-2.bin").write_bytes(sentences[half:].tobytes())
    (OUT / "owners.bin").write_bytes(np.array([n for _, n in pairs], np.uint16).tobytes())
    write_films(movies)
    print(f"{len(movies)} films and {len(sentences)} sentences embedded in {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
