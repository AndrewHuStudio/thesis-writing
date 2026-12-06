"""APIYI's observed embedding and text reranking protocols."""

import hashlib
import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import requests
from dotenv import dotenv_values

APP = Path(__file__).resolve().parents[2]
DEFAULT_EMBEDDING = "text-embedding-3-large"
DEFAULT_RERANK = "qwen3.7-text-rerank"
RETRYABLE = {408, 429, 500, 502, 503, 504}


class ModelError(RuntimeError):
    """Model request failed or returned an invalid response."""


@dataclass(frozen=True)
class ApiYi:
    base: str
    key: str = field(repr=False)
    embedding_model: str = DEFAULT_EMBEDDING
    rerank_model: str = DEFAULT_RERANK

    @classmethod
    def from_env(cls):
        values = {**dotenv_values(APP.parent / ".env"), **dotenv_values(APP / ".env"), **os.environ}
        base = (values.get("APIYI_BASE_URL") or "").rstrip("/")
        key = values.get("APIYI_API_KEY")
        url = urlsplit(base)
        if url.scheme != "https" or not url.hostname or any((url.username, url.password, url.query, url.fragment)):
            raise ValueError("APIYI_BASE_URL must be an HTTPS URL without credentials, query or fragment")
        if not key:
            raise ValueError("Set APIYI_API_KEY for retrieval model calls")
        return cls(
            base if base.endswith("/v1") else base + "/v1",
            key,
            values.get("APIYI_EMBEDDING_MODEL") or DEFAULT_EMBEDDING,
            values.get("APIYI_RERANK_MODEL") or DEFAULT_RERANK,
        )

    @property
    def embedding_key(self):
        identity = json.dumps([self.base, self.embedding_model, "default_dimensions", "unit-float32-v1"])
        return hashlib.sha256(identity.encode()).hexdigest()

    def _post(self, route, model, payload):
        for attempt in range(4):
            try:
                response = requests.post(
                    self.base + "/" + route,
                    headers={"Authorization": f"Bearer {self.key}"},
                    json={"model": model, **payload},
                    timeout=(15, 90),
                    allow_redirects=False,
                )
            except (requests.ConnectionError, requests.Timeout) as error:
                failure = type(error).__name__
            except requests.RequestException as error:
                raise ModelError(f"APIYI {route}: {type(error).__name__}") from None
            else:
                if response.status_code == 200:
                    try:
                        data = response.json()
                    except ValueError:
                        raise ModelError(f"APIYI {route}: invalid JSON") from None
                    if not isinstance(data, dict) or data.get("error"):
                        raise ModelError(f"APIYI {route}: invalid response object")
                    return data
                failure = f"HTTP {response.status_code}"
                if response.status_code not in RETRYABLE:
                    raise ModelError(f"APIYI {route}: {failure}")
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isascii() and retry_after.isdecimal() and attempt < 3:
                    time.sleep(min(int(retry_after), 60))
                    continue
            if attempt < 3:
                time.sleep(2 ** attempt)
        raise ModelError(f"APIYI {route}: {failure} after 4 attempts")

    def embed(self, texts):
        result = self._post("embeddings", self.embedding_model, {"input": list(texts)})
        items = indexed_results(result.get("data"), len(texts), "embedding")
        if result.get("model") != self.embedding_model:
            raise ModelError("APIYI embeddings: response model differs from the requested model")
        try:
            vectors = np.asarray([item["embedding"] for item in items], dtype="<f4")
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ModelError("APIYI embeddings: invalid vector payload") from None
        if vectors.ndim != 2 or not vectors.shape[1] or not np.isfinite(vectors).all():
            raise ModelError("APIYI embeddings: invalid vector dimensions or values")
        if self.embedding_model == DEFAULT_EMBEDDING and vectors.shape[1] != 3072:
            raise ModelError("APIYI embeddings: expected 3072 dimensions")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms <= 0).any():
            raise ModelError("APIYI embeddings: invalid vector norm")
        return vectors / norms, token_usage(result)

    def rerank(self, query, texts):
        result = self._post("rerank", self.rerank_model, {
            "query": query, "documents": list(texts), "top_n": len(texts), "return_documents": False,
        })
        items = indexed_results(result.get("results"), len(texts), "rerank")
        scores = [item.get("relevance_score") for item in items]
        if any(type(score) not in (float, int) or not math.isfinite(score) for score in scores):
            raise ModelError("APIYI rerank: invalid relevance score")
        return scores, token_usage(result)


def indexed_results(items, size, route):
    if not isinstance(items, list) or len(items) != size or not size:
        raise ModelError(f"APIYI {route}: expected {size} indexed results")
    indexed = {}
    for item in items:
        index = item.get("index") if isinstance(item, dict) else None
        if type(index) is not int or not 0 <= index < size or index in indexed:
            raise ModelError(f"APIYI {route}: invalid or duplicated result index")
        indexed[index] = item
    return [indexed[index] for index in range(size)]


def token_usage(result):
    usage = result.get("usage")
    tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
    return tokens if type(tokens) is int and tokens >= 0 else None
