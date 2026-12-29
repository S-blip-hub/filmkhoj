"""Small catalogue and a stand-in encoder, so most tests run in milliseconds."""
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from filmkhoj.api import create_app  # noqa: E402
from filmkhoj.search import SearchEngine, story_text  # noqa: E402
from filmkhoj.store import Store  # noqa: E402
from filmkhoj.text import story_sentences, terms  # noqa: E402

FILMS = [
    ("The Godfather", 1972, ["Crime", "Drama"], ["Marlon Brando", "Al Pacino"], "The youngest son of a crime family is slowly turned from outsider into its ruthless boss."),
    ("The Godfather Part II", 1974, ["Crime", "Drama"], ["Al Pacino", "Robert De Niro"], "The new boss of a crime family defends his power while the past shows his father's rise in New York."),
    ("Jaws", 1975, ["Thriller"], ["Roy Scheider"], "A police chief, a scientist and a hunter chase a giant shark that attacks swimmers at a beach town."),
    ("Finding Nemo", 2003, ["Animation", "Family"], ["Ellen DeGeneres"], "A nervous clownfish crosses the ocean to find his son, who was taken by a diver."),
    ("Heat", 1995, ["Crime"], ["Al Pacino", "Robert De Niro"], "A detective hunts a careful thief who is planning one last robbery in Los Angeles."),
    ("Sintel", 2010, ["Animation", "Fantasy"], ["Halina Reijn"], "A lonely young woman crosses mountains and snow to find the baby dragon she raised."),
]


class WordEncoder:
    """Turns shared words into similar vectors. Good enough to test the plumbing."""

    def __call__(self, texts):
        out = np.full((len(texts), 384), 1e-3, np.float32)
        for n, text in enumerate(texts):
            for t in terms(text):
                out[n, zlib.crc32(t.encode()) % 384] += 1
        return out / np.linalg.norm(out, axis=1, keepdims=True)


def make_engine():
    movies = [{"id": n, "title": t, "year": y, "genres": g, "cast": c, "plot": p} for n, (t, y, g, c, p) in enumerate(FILMS, 1)]
    movies[5].update(open=True, file="f/f1/Sintel_movie_4K.webm", licence="CC BY 3.0")
    encoder = WordEncoder()
    pairs = [(s, m["id"]) for m in movies for s in story_sentences(m["plot"])]
    return SearchEngine(movies, {"stories": encoder([story_text(m) for m in movies]), "sentences": encoder([s for s, _ in pairs]), "owners": np.array([i for _, i in pairs])}, encoder)


@pytest.fixture()
def engine():
    return make_engine()


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("FILMKHOJ_ADMINS", "boss@example.com")
    with TestClient(create_app(make_engine(), Store(), "test-secret", per_minute=10_000)) as c:
        yield c


@pytest.fixture()
def viewer(client):
    token = client.post("/api/signup", json={"name": "Asha", "email": "asha@example.com", "password": "correct horse"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin(client):
    token = client.post("/api/signup", json={"name": "Boss", "email": "boss@example.com", "password": "correct horse"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}
