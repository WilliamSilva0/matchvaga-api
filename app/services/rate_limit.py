"""Rate limiting com janela deslizante (sliding window), sem dependências externas.

Protege a API contra abuso: cada cliente (IP) pode fazer no máximo `limit`
requisições a cada `window_seconds`. Para cada cliente guardamos os horários
das últimas requisições numa fila (deque); horários antigos saem pela esquerda.

Limitação consciente: o estado fica na memória do processo. Com vários
servidores, o próximo passo seria guardar os contadores no Redis.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowRateLimiter:
    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit precisa ser >= 1")
        self.limit = limit
        self.window = window_seconds
        self._clock = clock  # injetável: nos testes usamos um relógio falso
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()  # o servidor atende requisições em várias threads

    def hit(self, key: str) -> float | None:
        """Registra uma requisição.

        Retorna None se ela é permitida, ou quantos segundos o cliente deve
        esperar (para o header Retry-After) se o limite foi atingido.
        """
        now = self._clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window:
                hits.popleft()

            if len(hits) >= self.limit:
                return max(self.window - (now - hits[0]), 0.0)

            hits.append(now)
            self._cleanup(now)
            return None

    def _cleanup(self, now: float) -> None:
        """Remove clientes inativos para a memória não crescer para sempre."""
        if len(self._hits) < 10_000:
            return
        for key in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
            del self._hits[key]

    @staticmethod
    def retry_after_header(seconds: float) -> str:
        return str(max(1, math.ceil(seconds)))
