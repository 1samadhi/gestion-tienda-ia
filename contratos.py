"""Contratos tipados (Pydantic) entre el LLM y el código.

Cada herramienta declara su `args_schema`: lo que el modelo escribe como
argumentos se valida aquí (tipo, largo, rango) antes de llegar al dominio.
Es la primera capa; las reglas de negocio (sesión del dueño, cantidad escrita
en el pedido, proveedor registrado, una vez por mensaje) siguen en Python, en
cada herramienta, porque un valor bien tipado puede igual ser indebido.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_CANTIDAD = 10_000


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConsultaStockArgs(_Args):
    nombre_parcial: str = Field(default="", max_length=80,
                                description="Parte del nombre del producto. Vacío = todo el stock")


class FiltroArgs(_Args):
    # Groq rechaza el JSON Schema de una tool sin parámetros ('required'
    # presente pero 'properties' ausente). Un nombre con guion bajo inicial no
    # sirve: pydantic lo trata como privado y lo saca del schema.
    filtro: str = Field(default="", max_length=40, description="Sin uso; dejar vacío")


class ProductoArgs(_Args):
    producto: str = Field(min_length=1, max_length=120, description="Nombre del producto o #id")


class MovimientoArgs(ProductoArgs):
    cantidad: int = Field(gt=0, le=MAX_CANTIDAD,
                          description="Unidades, tal como las escribió el dueño en su pedido")


class CorreoArgs(_Args):
    destinatario: str = Field(min_length=3, max_length=120,
                              pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
                              description="Correo de un proveedor registrado")
    asunto: str = Field(min_length=1, max_length=150)
    cuerpo: str = Field(min_length=1, max_length=3000)


class ConsultaConocimientoArgs(_Args):
    pregunta: str = Field(min_length=3, max_length=300,
                          description="Duda sobre políticas, garantías o características de un producto")
    origen: Literal["interna", "externa", "todas"] = Field(
        default="todas", description="interna = políticas y fichas de la tienda; externa = SERNAC")


# --- Salidas estructuradas del modelo ------------------------------------------

class ConfirmacionOrden(BaseModel):
    """Lo que el agente de Compras devuelve al preparar una orden (output_pydantic).

    Es una afirmación del modelo: el número de operación se contrasta con la
    tabla de pendientes antes de mostrarlo (`agentes.verificar_orden`).
    """

    operacion: int = Field(gt=0, description="Número de operación que devolvió la herramienta de correo")
    destinatario: str = Field(max_length=120, description="Correo al que quedó preparada la orden")
    resumen: str = Field(default="", max_length=300, description="Una línea con lo que se pidió")
