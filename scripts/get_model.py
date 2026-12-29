"""Download the embedding model (23 MB) from npm and check it is the exact file expected.

all-MiniLM-L6-v2 is by sentence-transformers, Apache-2.0; this package holds its 8-bit ONNX export.
"""
import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

URL = "https://registry.npmjs.org/@clay-design-system/embeddings/-/embeddings-0.24.1.tgz"
FILES = {
    "package/model/all-MiniLM-L6-v2-q8.onnx": ("model.onnx", "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1"),
    "package/model/vocab.txt": ("vocab.txt", None),
}
OUT = Path(__file__).resolve().parents[1] / "model"


def main() -> None:
    if (OUT / "model.onnx").exists() and (OUT / "vocab.txt").exists():
        print("model already here")
        return
    OUT.mkdir(exist_ok=True)
    blob = urllib.request.urlopen(URL, timeout=120).read()
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        for name, (target, digest) in FILES.items():
            data = tar.extractfile(name).read()
            if digest and hashlib.sha256(data).hexdigest() != digest:
                raise SystemExit(f"{target}: checksum does not match, not saving it")
            (OUT / target).write_bytes(data)
            print(f"{target}: {len(data)/1e6:.1f} MB")


if __name__ == "__main__":
    main()
