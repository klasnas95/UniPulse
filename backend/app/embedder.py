"""Сервис векторных представлений (эмбеддингов) для русского текста."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Кэширующий энкодер на SentenceTransformers (CUDA/CPU) с безопасным резервом."""

    _model_cache: dict[str, Any] = {}

    def __init__(self, model_name: str = "sergeyzh/rubert-mini-frida") -> None:
        self.model_name = model_name
        self._vector_cache: dict[str, np.ndarray] = {}
        self._using_fallback = False

    def _load_model(self) -> Any:
        if self.model_name in self._model_cache:
            return self._model_cache[self.model_name]
        try:
            import torch
            from sentence_transformers import SentenceTransformer

            device = "cuda" if torch.cuda.is_available() else "cpu"
            logger.info("Loading embedding model %s on %s ...", self.model_name, device)
            model = SentenceTransformer(self.model_name, device=device)
            self._model_cache[self.model_name] = model
            self._using_fallback = False
            return model
        except Exception as exc:
            logger.warning(
                "Could not load SentenceTransformer %s (%s). Falling back to TF-IDF.",
                self.model_name,
                exc,
            )
            self._using_fallback = True
            return None

    def _apply_prefix(self, texts: list[str], task: str) -> list[str]:
        low_name = self.model_name.lower()
        if "frida" in low_name:
            prefix = "categorize_topic: " if task == "classify" else "paraphrase: "
            return [prefix + t for t in texts]
        if "e5" in low_name:
            prefix = "query: " if task == "classify" else "passage: "
            return [prefix + t for t in texts]
        return texts

    def encode(self, texts: list[str], task: str = "cluster") -> np.ndarray:
        """Кодирует список текстов в L2-нормированную матрицу float32 (N x D)."""
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)

        model = self._load_model()
        if model is None:
            vec = TfidfVectorizer(ngram_range=(1, 2), max_features=2048)
            mat = vec.fit_transform(texts).toarray().astype(np.float32)
            return normalize(mat, norm="l2")

        prefixed = self._apply_prefix(texts, task=task)
        keys = [
            hashlib.md5(f"{self.model_name}|{t}".encode("utf-8")).hexdigest()
            for t in prefixed
        ]
        missing_idx = [i for i, k in enumerate(keys) if k not in self._vector_cache]

        if missing_idx:
            to_encode = [prefixed[i] for i in missing_idx]
            encode_kwargs: dict[str, Any] = {
                "batch_size": 64,
                "normalize_embeddings": True,
                "show_progress_bar": False,
                "convert_to_numpy": True,
            }
            if "frida" in self.model_name.lower():
                encode_kwargs["prompt"] = ""
            encoded = model.encode(to_encode, **encode_kwargs).astype(np.float32)
            for idx, vec in zip(missing_idx, encoded):
                self._vector_cache[keys[idx]] = vec

        return np.vstack([self._vector_cache[k] for k in keys]).astype(np.float32)

    @property
    def active_model_label(self) -> str:
        if self._using_fallback:
            return "tfidf-fallback"
        return self.model_name
