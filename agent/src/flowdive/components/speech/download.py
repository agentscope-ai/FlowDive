"""Explicit local model installation. Listening never initiates a download."""

import argparse
import hashlib
import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

_SENSEVOICE = (
    "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main"
)
_FILES = {
    "silero_vad.onnx": (
        "https://raw.githubusercontent.com/snakers4/silero-vad/v6.3/src/silero_vad/data/silero_vad.onnx",
        "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31",
    ),
    "sensevoice/model.int8.onnx": (
        f"{_SENSEVOICE}/model.int8.onnx",
        "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
    ),
    "sensevoice/tokens.txt": (
        f"{_SENSEVOICE}/tokens.txt",
        "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
    ),
}


def _verify(path: Path, expected: str) -> None:
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Invalid speech model file: {path.name}")


def verify(root: Path) -> None:
    for name, (_, digest) in _FILES.items():
        _verify(root / name, digest)


def _sources():
    """Only import local weights from an explicitly selected directory."""
    if source := os.getenv("FLOWDIVE_MODEL_SOURCE", "").strip():
        yield Path(source).expanduser()


def install(root: Path, *, local_only: bool = False) -> None:
    sources = list(_sources())
    for name, (url, digest) in _FILES.items():
        target = root / name
        if target.exists():
            _verify(target, digest)
            continue
        source = next((p / name for p in sources if (p / name).is_file()), None)
        if source is None and local_only:
            raise FileNotFoundError(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent) as tmp:
            if source:
                with source.open("rb") as f:
                    shutil.copyfileobj(f, tmp)
            else:
                with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        tmp.write(chunk)
            tmp.flush()
            _verify(Path(tmp.name), digest)
            # Publish complete files only. Never replace an existing model.
            target.hardlink_to(tmp.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local-only", action="store_true", help="Copy existing weights without network access"
    )
    args = parser.parse_args()
    models = Path(os.getenv("FLOWDIVE_HOME") or "~/.flowdive").expanduser() / "models"
    install(models, local_only=args.local_only)
    print(f"Speech models installed in {models}")
