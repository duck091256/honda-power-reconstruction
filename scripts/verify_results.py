"""Check the archived Honda result files without installing dependencies."""
from hashlib import file_digest
import json
from pathlib import Path
import sys


def verify(directory):
    manifest = json.loads((directory / "checksums.json").read_text(encoding="utf-8"))
    hashes = manifest["sha256"]
    if not hashes:
        raise ValueError("Empty result manifest")
    errors = []
    for name, expected in hashes.items():
        path = directory / name
        if not path.is_file():
            errors.append(f"Missing file: {name}")
            continue
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                errors.append(f"SHA-256 mismatch: {name}")
    if errors:
        raise ValueError("\n".join(errors))
    return f"{manifest['run']}: {len(hashes)} files verified (SHA-256)"


if __name__ == "__main__":
    try:
        print(verify(Path(__file__).resolve().parents[1] / "results"))
    except (OSError, KeyError, ValueError) as error:
        sys.exit(str(error))
