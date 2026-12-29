"""Search by meaning: sentence embeddings from all-MiniLM-L6-v2, run on the CPU with ONNX.

Each film is stored as one vector for its whole story plus one per story sentence. The whole
story finds the right kind of film; the best single sentence finds the exact plot point someone
remembers. Vectors are worked out once by scripts/build_index.py and kept as 8-bit numbers, so
the server only embeds the visitor's query.
"""
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "model"


class Encoder:
    def __init__(self, folder: Path = MODEL_DIR, max_tokens: int = 192):
        import onnxruntime as ort
        from tokenizers import BertWordPieceTokenizer

        self.tokenizer = BertWordPieceTokenizer(str(folder / "vocab.txt"), lowercase=True)
        self.tokenizer.enable_truncation(max_tokens)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])

    def __call__(self, texts: list[str]) -> np.ndarray:
        batch = self.tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in batch], dtype=np.int64)
        mask = np.array([e.attention_mask for e in batch], dtype=np.int64)
        hidden = self.session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        pooled = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        return (pooled / np.linalg.norm(pooled, axis=1, keepdims=True)).astype(np.float32)


def unit(vectors: np.ndarray) -> np.ndarray:
    vectors = vectors.astype(np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


class SemanticIndex:
    def __init__(self, ids: list[int], stories: np.ndarray, sentences: np.ndarray, owners: np.ndarray, encoder: Encoder):
        """`owners[k]` is the film id that sentence vector k belongs to."""
        self.ids = np.array(ids)
        self.stories, self.sentences = unit(stories), unit(sentences)
        self.owners = np.array(owners)
        self.encoder = encoder
        self._link()

    def _link(self) -> None:
        self.row = {int(i): n for n, i in enumerate(self.ids)}
        self.owner_rows = np.array([self.row[int(o)] for o in self.owners])

    def scores(self, vector: np.ndarray) -> np.ndarray:
        whole = self.stories @ vector
        best = whole.copy()                     # films without a separate sentence keep their story score
        found = np.full(len(whole), -1.0, np.float32)
        np.maximum.at(found, self.owner_rows, self.sentences @ vector)
        best[found > -1] = found[found > -1]
        return (whole + best) / 2

    def _top(self, scores: np.ndarray, limit: int) -> list[tuple[int, float]]:
        limit = min(limit, len(scores))
        top = np.argpartition(-scores, limit - 1)[:limit]
        top = top[np.argsort(-scores[top])]
        return [(int(self.ids[n]), float(scores[n])) for n in top]

    def __call__(self, query: str, limit: int = 50) -> list[tuple[int, float]]:
        return self._top(self.scores(self.encoder([query])[0]), limit)

    def similar(self, film: int, limit: int = 6) -> list[tuple[int, float]]:
        if film not in self.row:
            return []
        near = self._top(self.stories @ self.stories[self.row[film]], limit + 1)
        return [x for x in near if x[0] != film][:limit]

    def add(self, film: int, story: str, sentences: list[str]) -> None:
        self.remove(film)
        self.ids = np.append(self.ids, film)
        self.stories = np.vstack([self.stories, self.encoder([story])])
        if sentences:
            self.sentences = np.vstack([self.sentences, self.encoder(sentences)])
            self.owners = np.append(self.owners, [film] * len(sentences))
        self._link()

    def remove(self, film: int) -> None:
        if film not in self.row:
            return
        self.stories = np.delete(self.stories, self.row[film], axis=0)
        self.ids = self.ids[self.ids != film]
        keep = self.owners != film
        self.sentences, self.owners = self.sentences[keep], self.owners[keep]
        self._link()
