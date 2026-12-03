"""Memoria de la conversación: corto plazo + largo plazo con recuperación semántica (IL2.2).

    corto plazo   ventana deslizante: los últimos TURNOS_HISTORIAL mensajes van tal cual
                  en el pedido (agentes.armar_descripcion).
    largo plazo   cada mensaje queda en una colección Chroma propia, aislada por
                  `conversacion_id` (el `thread_id` de LangGraph). Al armar un pedido se
                  recuperan por similitud los MEMORIA_TOP_K mensajes que ya salieron de
                  la ventana, si superan UMBRAL_MEMORIA.

Mismo modelo de embeddings local que el RAG (`rag.embeber`): no gasta tokens de Groq.
Controles (ASI06): un mensaje con inyección no se guarda, la PII se redacta antes de
guardar, cada conversación solo ve lo suyo (filtro `where` por `conversacion_id`) y lo
recuperado llega al modelo delimitado como dato.

La memoria nativa de CrewAI (`MEMORIA_CREW=true`) es otra cosa: se midió que
multiplicaba la latencia por ~5, por eso está apagada; esta no llama al LLM.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from pydantic import BaseModel

from guardrails import detecto_injection, sanitizar_pii
from registro import log_de

log = log_de("tienda.memoria")

RAIZ = Path(__file__).parent
CARPETA_MEMORIA = Path(os.getenv("CARPETA_MEMORIA", RAIZ / "logs" / "memoria"))
COLECCION = "memoria_conversaciones"
MEMORIA_TOP_K = 2
UMBRAL_MEMORIA = 0.45
LARGO_RECUERDO = 300


def activa() -> bool:
    return os.getenv("MEMORIA_LARGO_PLAZO", "true").lower() == "true"


class Recuerdo(BaseModel):
    turno: int
    rol: str
    texto: str
    similitud: float


class MemoriaConversacion:
    def __init__(self, carpeta: Path = CARPETA_MEMORIA):
        self.carpeta = carpeta
        self._col = None
        self._lock = threading.RLock()

    def _coleccion(self):
        with self._lock:
            if self._col is None:
                import chromadb
                from chromadb.config import Settings

                cliente = chromadb.PersistentClient(path=str(self.carpeta),
                                                    settings=Settings(anonymized_telemetry=False))
                self._col = cliente.get_or_create_collection(
                    COLECCION, embedding_function=None, metadata={"hnsw:space": "cosine"})
            return self._col

    def guardar(self, conversacion_id: str, turno: int, rol: str, texto: str) -> bool:
        """Guarda un mensaje. False si no se guardó (vacío o con inyección)."""
        import rag

        texto = " ".join((texto or "").split())[:LARGO_RECUERDO]
        if not texto or (rol == "usuario" and detecto_injection(texto)):
            log.warning("memoria.descartado", extra={"conversacion_id": conversacion_id, "turno": turno})
            return False
        texto = sanitizar_pii(texto)
        self._coleccion().upsert(
            ids=[f"{conversacion_id}-{turno}"],
            documents=[texto],
            embeddings=rag.embeber([texto]),
            metadatas=[{"conversacion_id": conversacion_id, "turno": turno, "rol": rol}],
        )
        return True

    def recuperar(self, conversacion_id: str, consulta: str, antes_del_turno: int,
                  top_k: int = MEMORIA_TOP_K) -> list[Recuerdo]:
        """Mensajes de ESTA conversación, anteriores a `antes_del_turno` (los de la
        ventana corta ya van en el pedido), más parecidos a la consulta."""
        import rag

        if antes_del_turno <= 0:
            return []
        col = self._coleccion()
        filtro = {"$and": [{"conversacion_id": conversacion_id}, {"turno": {"$lt": antes_del_turno}}]}
        disponibles = len(col.get(where=filtro, include=[])["ids"])
        if not disponibles:
            return []
        r = col.query(query_embeddings=rag.embeber([consulta]), n_results=min(top_k, disponibles),
                      where=filtro, include=["documents", "metadatas", "distances"])
        recuerdos = [
            Recuerdo(turno=m["turno"], rol=m["rol"], texto=t, similitud=round(1 - d, 3))
            for t, m, d in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])
            if 1 - d >= UMBRAL_MEMORIA
        ]
        log.info("memoria.recuperacion", extra={"conversacion_id": conversacion_id,
                                                "candidatos": disponibles, "recuperados": len(recuerdos)})
        return sorted(recuerdos, key=lambda x: x.turno)


_memoria: MemoriaConversacion | None = None


def memoria() -> MemoriaConversacion:
    global _memoria
    if _memoria is None:
        _memoria = MemoriaConversacion()
    return _memoria
