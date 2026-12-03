"""Contratos de las herramientas: el schema que llega a Groq y la validación
de los argumentos que escribe el modelo. Sin red ni LLM."""

import pytest
from crewai.utilities.agent_utils import convert_tools_to_openai_schema
from pydantic import ValidationError

import agentes
import contratos

TOOLS = [
    agentes.tool_consultar_stock, agentes.tool_bajo_minimo, agentes.tool_historial_producto,
    agentes.tool_registrar_venta, agentes.tool_registrar_reposicion, agentes.tool_enviar_correo,
    agentes.tool_conocimiento,
]


def _schemas():
    r = convert_tools_to_openai_schema(TOOLS)
    return {s["function"]["name"]: s["function"]["parameters"] for s in (r[0] if isinstance(r, tuple) else r)}


def test_todas_las_herramientas_declaran_args_schema():
    for t in TOOLS:
        assert issubclass(t.args_schema, contratos._Args), t.name


def test_schema_para_groq_siempre_trae_properties():
    # Groq responde 400 si hay 'required' sin 'properties' (tool sin parametros)
    for nombre, schema in _schemas().items():
        assert schema["properties"], nombre
        assert set(schema.get("required", [])) <= set(schema["properties"]), nombre


def test_schema_de_movimientos_acota_la_cantidad():
    cantidad = _schemas()["registrar_venta"]["properties"]["cantidad"]
    assert cantidad["type"] == "integer"
    assert cantidad["exclusiveMinimum"] == 0 and cantidad["maximum"] == contratos.MAX_CANTIDAD


@pytest.mark.parametrize("args", [
    {"producto": "Cuaderno universitario", "cantidad": -5},
    {"producto": "Cuaderno universitario", "cantidad": 0},
    {"producto": "Cuaderno universitario", "cantidad": contratos.MAX_CANTIDAD + 1},
    {"producto": "", "cantidad": 2},
    {"producto": "Cuaderno universitario", "cantidad": 2, "precio": 0},
])
def test_argumentos_invalidos_no_llegan_a_la_venta(args):
    with pytest.raises(ValidationError):
        contratos.MovimientoArgs(**args)


@pytest.mark.parametrize("destinatario", ["no-es-correo", "a@b", "x@y.cl\nBcc: otro@z.cl", "a" * 130 + "@x.cl"])
def test_correo_valida_la_forma_del_destinatario(destinatario):
    with pytest.raises(ValidationError):
        contratos.CorreoArgs(destinatario=destinatario, asunto="Orden", cuerpo="x")


def test_cuerpo_de_correo_acotado():
    with pytest.raises(ValidationError):
        contratos.CorreoArgs(destinatario="p@example.com", asunto="Orden", cuerpo="x" * 3001)


def test_run_con_kwargs_valida_antes_de_tocar_la_base(monkeypatch):
    llamadas = []
    monkeypatch.setattr(agentes, "registrar_venta", lambda *a: llamadas.append(a))
    agentes.nueva_peticion(dueno=True, pedido="vende -5 cuadernos")
    with pytest.raises(Exception):
        agentes.tool_registrar_venta.run(producto="Cuaderno universitario", cantidad=-5)
    assert llamadas == []


def test_espacios_se_recortan():
    assert contratos.ProductoArgs(producto="  #4  ").producto == "#4"
