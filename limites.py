"""Rate limiting del chat por sesión (LLM10, ASI08).

Streamlit no tiene endpoints HTTP propios donde poner `slowapi`: el límite se
aplica por sesión, antes de crear el crew. Un mensaje rechazado no llama al
modelo (0 tokens). Ventana deslizante: se cuentan los mensajes de los últimos
`VENTANA_SEGUNDOS`.
"""

from __future__ import annotations

import time
from collections import deque

MAX_MENSAJES_POR_MINUTO = 6
VENTANA_SEGUNDOS = 60


class LimitadorTasa:
    def __init__(self, maximo: int = MAX_MENSAJES_POR_MINUTO, ventana: float = VENTANA_SEGUNDOS):
        self.maximo = maximo
        self.ventana = ventana
        self._marcas: deque[float] = deque()

    def _limpiar(self, ahora: float) -> None:
        while self._marcas and ahora - self._marcas[0] >= self.ventana:
            self._marcas.popleft()

    def permitir(self, ahora: float | None = None) -> bool:
        """Registra el intento si cabe en la ventana; False si hay que esperar."""
        ahora = time.monotonic() if ahora is None else ahora
        self._limpiar(ahora)
        if len(self._marcas) >= self.maximo:
            return False
        self._marcas.append(ahora)
        return True

    def espera(self, ahora: float | None = None) -> int:
        """Segundos hasta que se libere un cupo."""
        ahora = time.monotonic() if ahora is None else ahora
        self._limpiar(ahora)
        if len(self._marcas) < self.maximo:
            return 0
        return max(1, int(self.ventana - (ahora - self._marcas[0]) + 0.999))
