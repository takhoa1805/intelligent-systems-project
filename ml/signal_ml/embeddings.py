"""Word embeddings (gensim Word2Vec / FastText) over product text, and product neighbours.

Each product document (category, name, description, tags) is tokenised; word vectors are
trained on the whole catalogue; a product vector is the tf-idf weighted mean of its word
vectors, L2-normalised, so cosine similarity is a dot product.
"""
from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np
from gensim.models import FastText, Word2Vec

CHUNK = re.compile(r"[a-z0-9-]+")   # candidate tokens: runs of letters, digits and hyphens
WORD = re.compile(r"[a-z][a-z-]+")  # kept: letters with inner hyphens, two or more characters


def tokenise(document: str) -> list[str]:
    # Letters only: drops prices, sizes and the generated hexadecimal product codes. A chunk
    # is kept or dropped whole, so a code such as "4fe644d7" leaves no fragment ("fe") behind.
    return [chunk for chunk in CHUNK.findall((document or "").lower()) if WORD.fullmatch(chunk)]


def train(corpus: list[list[str]], cfg: dict):
    model_class = FastText if cfg["algorithm"] == "fasttext" else Word2Vec
    return model_class(
        sentences=corpus, vector_size=cfg["vector_size"], window=cfg["window"],
        min_count=cfg["min_count"], sg=cfg["sg"], negative=cfg["negative"],
        epochs=cfg["epochs"], seed=cfg["seed"], workers=1)


def product_vectors(model, corpus: list[list[str]], weighting: str) -> np.ndarray:
    vectors = model.wv
    document_frequency = Counter(token for doc in corpus for token in set(doc))
    n_docs = len(corpus)
    idf = {t: math.log(n_docs / df) + 1.0 for t, df in document_frequency.items()}
    out = np.zeros((n_docs, vectors.vector_size), dtype=np.float32)
    for i, doc in enumerate(corpus):
        tokens = [t for t in doc if t in vectors.key_to_index]
        if not tokens:
            continue
        weights = np.array([idf[t] if weighting == "tfidf" else 1.0 for t in tokens],
                           dtype=np.float32)
        out[i] = weights @ np.stack([vectors[t] for t in tokens]) / weights.sum()
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norms == 0, 1, norms)


def neighbours(vectors: np.ndarray, candidate_mask: np.ndarray, n: int,
               chunk: int = 2048) -> tuple[np.ndarray, np.ndarray]:
    """Top-n cosine neighbours of every row among rows where candidate_mask is true."""
    candidates = np.flatnonzero(candidate_mask)
    pool = vectors[candidates]
    index = np.empty((len(vectors), n), dtype=np.int64)
    score = np.empty((len(vectors), n), dtype=np.float32)
    for start in range(0, len(vectors), chunk):
        block = vectors[start:start + chunk] @ pool.T
        rows = np.arange(start, min(start + chunk, len(vectors)))
        # Exclude the product itself.
        self_pos = np.searchsorted(candidates, rows)
        is_self = (self_pos < len(candidates)) & (candidates[np.minimum(self_pos, len(candidates) - 1)] == rows)
        block[np.flatnonzero(is_self), self_pos[is_self]] = -np.inf
        top = np.argpartition(-block, n, axis=1)[:, :n]
        top_scores = np.take_along_axis(block, top, axis=1)
        order = np.argsort(-top_scores, axis=1)
        index[rows] = candidates[np.take_along_axis(top, order, axis=1)]
        score[rows] = np.take_along_axis(top_scores, order, axis=1)
    return index, score
