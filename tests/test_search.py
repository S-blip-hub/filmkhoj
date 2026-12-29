import json

import pytest

from filmkhoj.fuzzy import distance
from filmkhoj.text import fold, story, story_sentences
from tests.conftest import ROOT


def first(engine, query):
    return engine.search(query)[0]


def test_fold_handles_accents_and_punctuation():
    assert fold("Amélie & the Café: Part II") == "amelie and the cafe part ii"


def test_story_drops_production_notes():
    plot = ("Heat is a 1995 American film directed by Michael Mann. The film stars Al Pacino, Robert De Niro and Val Kilmer. "
            "It follows a detective who hunts a careful thief across Los Angeles. It grossed $187 million.")
    assert story(plot) == "It follows a detective who hunts a careful thief across Los Angeles."


def test_initials_do_not_end_a_sentence():
    assert len(story_sentences("The plot follows Samuel L. Jackson as a police officer in a small town by the sea.")) == 1


@pytest.mark.parametrize("a,b,d", [("jaws", "jaws", 0), ("jaws", "jasw", 1), ("jaws", "jows", 1), ("jaws", "jws", 1), ("heat", "jaws", 4)])
def test_distance(a, b, d):
    assert distance(a, b, 3) == d


@pytest.mark.parametrize("typed", ["Godfahter", "the godfater", "godfather", "THE GODFATHER"])
def test_misspelt_title_comes_first(engine, typed):
    assert first(engine, typed)["movie"]["title"] == "The Godfather"


def test_sequels_follow_the_film_that_was_meant(engine):
    assert [h["movie"]["title"] for h in engine.search("the godfather")][:2] == ["The Godfather", "The Godfather Part II"]


def test_misspelt_actor(engine):
    hits = engine.search("robert de nero")
    assert {h["movie"]["title"] for h in hits[:2]} == {"The Godfather Part II", "Heat"}
    assert hits[0]["why"] == "cast"


def test_plot_description(engine):
    assert first(engine, "shark attacks swimmers at a beach")["movie"]["title"] == "Jaws"


def test_filters(engine):
    assert all("Crime" in h["movie"]["genres"] and h["movie"]["year"] >= 1990 for h in engine.search("crime boss", genre="Crime", start=1990))
    assert engine.search("   ") == []


def test_autocomplete_matches_any_word_and_puts_title_starts_first(engine):
    assert [s["text"] for s in engine.suggest("god")][:2] == ["The Godfather", "The Godfather Part II"]
    assert engine.suggest("nemo")[0]["text"] == "Finding Nemo"
    assert engine.suggest("pac")[0] == {"text": "Al Pacino", "kind": "actor", "id": None, "year": None}
    assert engine.suggest("") == []


def test_admin_changes_show_up_in_every_search(engine):
    film = {"id": 99, "title": "Lagaan", "year": 2001, "genres": ["Sports"], "cast": ["Aamir Khan"], "plot": "Villagers must beat their colonial rulers at cricket to escape a cruel land tax."}
    engine.upsert(film)
    assert first(engine, "lagan")["id"] == 99 and first(engine, "villagers play cricket to avoid tax")["id"] == 99
    engine.delete(99)
    assert all(h["id"] != 99 for h in engine.search("lagaan"))


@pytest.mark.skipif(not (ROOT / "model/model.onnx").exists(), reason="run scripts/get_model.py first")
def test_real_model_finds_films_by_story():
    from filmkhoj.search import SearchEngine
    real = SearchEngine.from_files()
    for query, title in {"a man relives the same day over and over": "Groundhog Day", "robot left alone cleaning earth": "WALL-E", "jurasic park": "Jurassic Park"}.items():
        assert title in [h["movie"]["title"] for h in real.search(query, 3)], query
    saved = json.loads((ROOT / "eval/results.json").read_text())
    assert saved["typos"]["full search"]["first"] >= 95
