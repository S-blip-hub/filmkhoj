"""The website searches in JavaScript. This checks it gives the same answers as the Python service."""
import json
import shutil
import subprocess

import pytest

from tests.conftest import ROOT

READY = shutil.which("node") and (ROOT / "model/vocab.txt").exists() and (ROOT / "web/data/films.json.gz").exists()


@pytest.mark.skipif(not READY, reason="needs node and the model")
def test_browser_and_server_agree():
    from filmkhoj.search import SearchEngine
    engine = SearchEngine.from_files()
    queries = ["godfahter", "the matrx", "star w", "leonardo dicapro", "amélie", "toy story", "tom h", "wall e", "don't look up"]
    queries += [s["query"] for s in json.loads((ROOT / "eval/stories.json").read_text("utf-8"))]
    asked = [{"q": q, "vector": engine.semantic.encoder([q])[0].tolist()} for q in queries]
    answer = subprocess.run(["node", str(ROOT / "tests/parity.mjs")], input=json.dumps(asked), capture_output=True, text=True, check=True, timeout=300)
    same = 0
    for q, js in zip(queries, json.loads(answer.stdout)):
        assert js["suggest"] == [s["text"] for s in engine.suggest(q)], q
        assert js["tokens"] == engine.semantic.encoder.tokenizer.encode(q).ids, q
        assert js["words"] == [f for f, _ in engine.lexical(q, 10)], q
        same += js["search"] == [h["id"] for h in engine.search(q, 10)]
    assert same >= 0.97 * len(queries)        # tiny rounding differences may swap two near-equal films
