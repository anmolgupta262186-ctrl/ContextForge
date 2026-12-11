"""Run the real app against temporary storage and deterministic test embeddings."""
import os
from tempfile import TemporaryDirectory

import uvicorn

from conftest import FixtureEncoder
from contextforge.index import Index


def main():
    encoder = FixtureEncoder()

    def embed(self, texts):
        return encoder.encode(texts).tolist()

    Index.embed = embed
    with TemporaryDirectory(prefix="contextforge-browser-") as data:
        os.environ["CONTEXTFORGE_DATA"] = data
        uvicorn.run("backend.main:app", host="127.0.0.1", port=18081, access_log=False)


if __name__ == "__main__":
    main()
