"""Acquire the MiniLM inference files from an immutable upstream revision."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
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


def verified(path, info):
    if not path.is_file() or path.stat().st_size != info["size"]:
        return False
    if "lfs" in info:
        digest = hashlib.sha256()
        expected = info["lfs"]["sha256"]
    else:
        # Hugging Face identifies ordinary Git blobs by their header and bytes.
        digest = hashlib.sha1(f"blob {info['size']}\0".encode(), usedforsecurity=False)
        expected = info["blobId"]
    with path.open("rb") as stream:
        while chunk := stream.read(262144):
            digest.update(chunk)
    return digest.hexdigest() == expected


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
        if verified(path, info):
            continue
        with TemporaryDirectory(dir=path.parent) as scratch:
            temp = Path(scratch) / "download"
            with (
                urlopen(f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}", timeout=90) as r,
                temp.open("wb") as out,
            ):
                remaining = info["size"]
                while chunk := r.read(min(262144, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError(f"Oversized download of {name}")
                    out.write(chunk)
            if not verified(temp, info):
                raise ValueError(f"Integrity check failed for {name}")
            temp.replace(path)


if __name__ == "__main__":
    main()
