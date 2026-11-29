"""Acquire the MiniLM inference files from an immutable upstream revision."""

import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REV = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
FILES = (
    "1_Pooling/config.json",
    "config.json",
    "config_sentence_transformers.json",
    "modules.json",
    "sentence_bert_config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "model.safetensors",
)


def main():
    base = Path(".local/models/minilm") / REV
    with urlopen(
        f"https://huggingface.co/api/models/{MODEL}/revision/{REV}?blobs=true",
        timeout=40,
    ) as r:
        metadata = {f["rfilename"]: f for f in json.load(r)["siblings"]}
    for name in FILES:
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        info = metadata[name]
        if path.exists() and path.stat().st_size == info["size"]:
            continue
        temp = path.with_suffix(".part")
        digest = hashlib.sha256()
        with (
            urlopen(
                f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}", timeout=90
            ) as r,
            temp.open("wb") as out,
        ):
            while chunk := r.read(262144):
                out.write(chunk)
                digest.update(chunk)
        if temp.stat().st_size != info["size"] or (
            "lfs" in info and digest.hexdigest() != info["lfs"]["sha256"]
        ):
            raise ValueError(f"Incomplete download of {name}")
        temp.replace(path)


if __name__ == "__main__":
    main()
