"""Logging estructurado en JSON (IL3.2, ASI10).

Una línea JSON por evento, a stderr y a `logs/app.jsonl`, con `trace_id` y
`conversacion_id` para correlacionar con la traza de `logs/trazas.jsonl`.
Los datos personales (correo, RUT, teléfono) y los id de organización de Groq
se redactan en el formateador, así que ningún log los guarda aunque el código
que llama se olvide.

    from registro import log_de
    log = log_de("tienda.agentes")
    log.info("tool.uso", extra={"trace_id": t, "tool": "registrar venta", "ms": 12})

`mostrar()` es otra cosa: la salida de consola de los scripts (tablas de la
batería, resultado de `rag.py`), lo que el usuario pidió ver. No es un log.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

RAIZ = Path(__file__).parent
ARCHIVO_LOG = RAIZ / "logs" / "app.jsonl"
NIVEL = os.getenv("LOG_LEVEL", "INFO").upper()

trace_id_actual: contextvars.ContextVar[str | None] = contextvars.ContextVar("trace_id", default=None)
conversacion_actual: contextvars.ContextVar[str | None] = contextvars.ContextVar("conversacion_id", default=None)

# Atributos propios de LogRecord: todo lo demás que llegue en `extra` va al JSON.
_ESTANDAR = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime"}
_ORG = re.compile(r"org_[0-9a-z]{10,}")


def _redactar(valor):
    from guardrails import sanitizar_pii

    if isinstance(valor, str):
        return _ORG.sub("org_***", sanitizar_pii(valor))
    if isinstance(valor, dict):
        return {k: _redactar(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_redactar(v) for v in valor]
    return valor


class FormatoJSON(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        datos = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "nivel": record.levelname,
            "logger": record.name,
            "evento": record.getMessage(),
            "trace_id": getattr(record, "trace_id", None) or trace_id_actual.get(),
            "conversacion_id": getattr(record, "conversacion_id", None) or conversacion_actual.get(),
        }
        for clave, valor in vars(record).items():
            if clave not in _ESTANDAR and clave not in datos:
                datos[clave] = valor
        if record.exc_info:
            datos["error"] = self.formatException(record.exc_info)
        datos = {k: v for k, v in datos.items() if v is not None}
        return json.dumps(_redactar(datos), ensure_ascii=False, default=str)


_configurado = False


def configurar(archivo: Path | None = ARCHIVO_LOG, consola: bool = True) -> None:
    """Idempotente: Streamlit re-ejecuta el script en cada interacción."""
    global _configurado
    if _configurado:
        return
    raiz = logging.getLogger("tienda")
    raiz.setLevel(NIVEL)
    raiz.propagate = False
    if consola:
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(FormatoJSON())
        raiz.addHandler(h)
    if "pytest" in sys.modules:
        archivo = None
    if archivo is not None:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        f = RotatingFileHandler(archivo, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        f.setFormatter(FormatoJSON())
        raiz.addHandler(f)
    _configurado = True


def log_de(nombre: str) -> logging.Logger:
    configurar()
    return logging.getLogger(nombre)


def mostrar(*partes: object, sep: str = " ", flush: bool = True) -> None:
    """Salida de consola de un script (no es log)."""
    sys.stdout.write(sep.join(str(p) for p in partes) + "\n")
    sys.stdout.flush()
