"""Embedding interface (D-07). OpenAI adapter when a key is set, deterministic fake otherwise."""

import hashlib
import math
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings


class EmbeddingProvider(Protocol):
    dimension: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FakeEmbeddingProvider:
    """Deterministic pseudo-embeddings: same text, same vector; unit length. No network."""

    def __init__(self, dimension: int = 1536) -> None:
        self.dimension = dimension

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        values: list[float] = []
        counter = 0
        while len(values) < self.dimension:
            digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
            values.extend((byte - 127.5) / 127.5 for byte in digest)
            counter += 1
        values = values[: self.dimension]
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]


class OpenAIEmbeddingProvider:
    """OpenAI embeddings. Only knowledge text and short queries are sent, never personal data."""

    def __init__(self, api_key: str, model: str, dimension: int, base_url: str | None = None):
        from openai import OpenAI  # lazy: the offline demo never imports it

        self.dimension = dimension
        self._model = model
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=30)

    def embed(self, texts: list[str]) -> list[list[float]]:
        response = self._client.embeddings.create(model=self._model, input=texts)
        return [item.embedding for item in response.data]


def build_embedder(settings: Settings) -> EmbeddingProvider:
    from app.knowledge.models import EMBEDDING_DIM

    if settings.effective_llm_provider == "openai" and settings.openai_api_key:
        return OpenAIEmbeddingProvider(
            settings.openai_api_key.get_secret_value(),
            settings.embedding_model,
            EMBEDDING_DIM,
            settings.openai_base_url,
        )
    return FakeEmbeddingProvider(EMBEDDING_DIM)


@lru_cache
def _cached() -> EmbeddingProvider:
    return build_embedder(get_settings())


def get_embedder() -> EmbeddingProvider:
    """FastAPI dependency. Tests override it."""
    return _cached()
