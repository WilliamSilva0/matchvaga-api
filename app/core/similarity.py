"""Similaridade textual com o modelo "bag of words" + similaridade do cosseno.

Cada texto vira um vetor em que cada dimensão é um termo e o valor é quantas
vezes ele aparece (com escala logarítmica, para que repetir uma palavra 20 vezes
não "compre" pontos). O cosseno do ângulo entre os dois vetores mede o quanto
eles apontam na mesma direção: 1.0 = mesmo vocabulário, 0.0 = nada em comum.
"""

from __future__ import annotations

import math
from collections import Counter

from app.core.text import tokenize


def _weighted_vector(text: str) -> dict[str, float]:
    counts = Counter(tokenize(text))
    # TF sublinear: 1 + log(tf). Reduz o peso de termos repetidos demais.
    return {term: 1.0 + math.log(tf) for term, tf in counts.items()}


def cosine_similarity(text_a: str, text_b: str) -> float:
    """Retorna um valor entre 0.0 e 1.0."""
    vec_a, vec_b = _weighted_vector(text_a), _weighted_vector(text_b)
    if not vec_a or not vec_b:
        return 0.0

    # Produto escalar: só termos presentes nos dois textos contribuem.
    shared = vec_a.keys() & vec_b.keys()
    dot = sum(vec_a[t] * vec_b[t] for t in shared)

    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    return min(dot / (norm_a * norm_b), 1.0)
