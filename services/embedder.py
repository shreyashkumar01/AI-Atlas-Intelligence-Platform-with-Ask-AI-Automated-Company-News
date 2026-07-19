from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer


class Embedder(ABC):
    @abstractmethod
    def embed(self, text: str) -> list[float]:
        raise NotImplementedError

    @abstractmethod
    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class LocalTFIDFEmbedder(Embedder):
    """A local, offline embedding implementation based on scikit-learn TF-IDF.

    This is a pragmatic choice for the assessment because it avoids network/API cost
    while still giving a meaningful retrieval signal. Once fitted on the existing
    knowledge-base documents, a single new document can be embedded without refitting.
    """

    def __init__(self, ngram_range=(1, 2)) -> None:
        self.vectorizer = TfidfVectorizer(ngram_range=ngram_range, lowercase=True)
        self._fitted = False

    def fit(self, texts: list[str]) -> "LocalTFIDFEmbedder":
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        self.vectorizer.fit(texts)
        self._fitted = True
        return self

    def ensure_fitted(self, texts: list[str] | None = None) -> "LocalTFIDFEmbedder":
        if self._fitted:
            return self
        if texts:
            self.fit(texts)
        return self

    def embed(self, text: str) -> list[float]:
        if not self._fitted:
            self.ensure_fitted([text])
        vector = self.vectorizer.transform([text]).toarray().astype(float).ravel()
        return vector.tolist()

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        self.ensure_fitted(texts)
        matrix = self.vectorizer.transform(texts).toarray().astype(float)
        return matrix.tolist()
