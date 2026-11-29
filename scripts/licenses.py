"""Inspect installed distribution metadata without fetching anything."""

from importlib.metadata import distributions
from pathlib import Path
import json

if __name__ == "__main__":
    for dist in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        meta = dist.metadata
        license_text = meta.get("License-Expression") or meta.get("License")
        if not license_text:
            license_text = ", ".join(
                v for v in meta.get_all("Classifier", []) if v.startswith("License")
            )
        print(
            meta["Name"],
            dist.version,
            (license_text or "inspect distribution notices").splitlines()[0][:160],
        )
    for name, details in json.loads(Path("frontend/package-lock.json").read_text())[
        "packages"
    ].items():
        if name:
            print(
                name,
                details["version"],
                details.get("license", "inspect package notices"),
            )
