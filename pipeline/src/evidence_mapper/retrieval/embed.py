"""Local sentence embeddings (spec 007 FR-10; MI-03; ADR 0004).

`BAAI/bge-small-en-v1.5` (MIT license), run on CPU through sentence-transformers, pinned by
its Hugging Face revision. It is fixed in advance, not chosen on dev (R8). The weights are
downloaded once by `models embed-download` (a public model; no comment data leaves the
machine) and every run after that loads them offline, refusing if they are missing.

Texts are embedded as they are, with no query instruction: every use here compares statement
with statement (a symmetric task), not a short query with a passage. Vectors are
L2-normalized, so a dot product is the cosine.

Stage code depends only on the `Embedder` protocol, so tests use `HashEmbedder` and CI needs
no torch (the `embed` extra). sentence-transformers is imported only inside `BgeEmbedder`.
"""

from __future__ import annotations

import hashlib
import math
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

MODEL_NAME = "BAAI/bge-small-en-v1.5"
MODEL_REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"  # checked 2026-12-09
MODEL_LICENSE = "MIT"
DIMENSIONS = 384
BATCH_SIZE = 32
# What a sentence-transformers load needs; leaves out the ONNX export and the .bin copy.
ALLOW_PATTERNS = [
    "*.json",
    "model.safetensors",
    "vocab.txt",
    "1_Pooling/*",
]

Vector = list[float]


class EmbedError(Exception):
    pass


class EmbedderInfo(BaseModel):
    """What a run manifest records about the embedder."""

    model_config = ConfigDict(frozen=True)

    name: str
    revision: str
    dimensions: int
    normalized: bool = True
    query_instruction: str | None = None


class Embedder(Protocol):
    @property
    def info(self) -> EmbedderInfo: ...

    def embed(self, texts: Sequence[str]) -> list[Vector]: ...


def cosine(a: Vector, b: Vector) -> float:
    """Dot product of two normalized vectors."""
    return sum(x * y for x, y in zip(a, b, strict=True))


def _normalize(v: list[float]) -> Vector:
    norm = math.sqrt(sum(x * x for x in v))
    return [x / norm for x in v] if norm else v


class HashEmbedder:
    """Deterministic bag-of-words vectors from token hashes, for tests. Texts that share
    words get positive cosine; identical texts get 1."""

    def __init__(self, dimensions: int = 64) -> None:
        self._dims = dimensions

    @property
    def info(self) -> EmbedderInfo:
        return EmbedderInfo(name="hash", revision="test", dimensions=self._dims)

    def embed(self, texts: Sequence[str]) -> list[Vector]:
        out = []
        for text in texts:
            v = [0.0] * self._dims
            for token in text.lower().split():
                h = hashlib.sha256(token.strip(".,;:!?\"'()").encode()).digest()
                v[int.from_bytes(h[:4], "big") % self._dims] += 1.0
            out.append(_normalize(v))
        return out


def download(hf_cache: Path | None) -> Path:
    """Fetch the pinned revision once. Needs the network and the `embed` extra."""
    try:
        from huggingface_hub import snapshot_download
    except ImportError as err:
        raise EmbedError("The embed extra isn't installed: `uv sync --extra embed`") from err
    path = snapshot_download(
        repo_id=MODEL_NAME,
        revision=MODEL_REVISION,
        cache_dir=str(hf_cache) if hf_cache else None,
        allow_patterns=ALLOW_PATTERNS,
    )
    return Path(path)


def local_path(hf_cache: Path | None) -> Path:
    """The pinned revision's local snapshot, without the network; refuses if it's missing."""
    try:
        from huggingface_hub import snapshot_download
        from huggingface_hub.errors import LocalEntryNotFoundError
    except ImportError as err:
        raise EmbedError("The embed extra isn't installed: `uv sync --extra embed`") from err
    try:
        path = snapshot_download(
            repo_id=MODEL_NAME,
            revision=MODEL_REVISION,
            cache_dir=str(hf_cache) if hf_cache else None,
            allow_patterns=ALLOW_PATTERNS,
            local_files_only=True,
        )
    except LocalEntryNotFoundError:
        raise EmbedError(
            f"{MODEL_NAME}@{MODEL_REVISION[:12]} isn't downloaded: run "
            "`evidence-mapper models embed-download` once"
        ) from None
    return Path(path)


class BgeEmbedder:
    """bge-small-en-v1.5 on CPU, offline, from the pinned local snapshot."""

    def __init__(self, hf_cache: Path | None = None) -> None:
        path = local_path(hf_cache)
        os.environ["HF_HUB_OFFLINE"] = "1"  # no network from here on
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as err:
            raise EmbedError("The embed extra isn't installed: `uv sync --extra embed`") from err
        self._model: Any = SentenceTransformer(str(path), device="cpu")
        model = self._model
        get_dims = getattr(model, "get_embedding_dimension", None)
        get_dims = get_dims or model.get_sentence_embedding_dimension
        dims = get_dims()
        if dims != DIMENSIONS:
            raise EmbedError(f"{MODEL_NAME} gave {dims} dimensions, not {DIMENSIONS}")

    @property
    def info(self) -> EmbedderInfo:
        return EmbedderInfo(name=MODEL_NAME, revision=MODEL_REVISION, dimensions=DIMENSIONS)

    def embed(self, texts: Sequence[str]) -> list[Vector]:
        if not texts:
            return []
        arr = self._model.encode(
            list(texts),
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in arr]
