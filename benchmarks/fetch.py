"""Explicit downloads only. Verify upstream file hashes before use."""

from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
import sys

E5 = "intfloat/multilingual-e5-small/resolve/main/onnx/"
LME = "datasets/xiaowu0162/longmemeval-cleaned/resolve/main/"
FILES = {
    "e5": [
        (
            E5 + "model_qint8_avx512_vnni.onnx",
            "model.onnx",
            "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
        ),
        (
            E5 + "tokenizer.json",
            "tokenizer.json",
            "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
        ),
    ],
    "oracle": [
        (
            LME + "longmemeval_oracle.json",
            "oracle.json",
            "821a2034d219ab45846873dd14c14f12cfe7776e73527a483f9dac095d38620c",
        )
    ],
}
if __name__ == "__main__":
    kind, out = sys.argv[1:]
    root = Path(out).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    for remote, name, digest in FILES[kind]:
        with urlopen("https://huggingface.co/" + remote, timeout=120) as response:
            data = response.read(150_000_000)
        if sha256(data).hexdigest() != digest:
            raise ValueError("SHA256 mismatch: " + name)
        target = root / name
        if target.exists() and sha256(target.read_bytes()).hexdigest() == digest:
            continue
        with target.open("xb") as f:
            f.write(data)
