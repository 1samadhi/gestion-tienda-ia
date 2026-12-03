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


# --- salida estructurada de Compras, validada contra la base --------------------

@pytest.fixture
def base(tmp_path, monkeypatch):
    import db

    monkeypatch.setattr(db, "DB", tmp_path / "t.db")
    db.crear_esquema()
    db.sembrar_datos_demo()


def test_confirmacion_que_coincide_con_la_tabla(base):
    import pendientes

    op = pendientes.proponer_correo("proveedor2@example.com", "Orden", "x")
    r = agentes.verificar_orden({"operacion": op, "destinatario": "proveedor2@example.com"},
                                "proveedor2@example.com")
    assert r.endswith(f"(operacion #{op}).")


def test_numero_inventado_se_corrige_con_la_tabla(base):
    import pendientes

    op = pendientes.proponer_correo("proveedor2@example.com", "Orden", "x")
    r = agentes.verificar_orden({"operacion": 99, "destinatario": "proveedor2@example.com"},
                                "proveedor2@example.com")
    assert f"#{op}" in r and "#99" not in r


def test_confirmacion_sin_correo_real_no_se_cree(base):
    r = agentes.verificar_orden({"operacion": 3, "destinatario": "proveedor2@example.com"},
                                "proveedor2@example.com")
    assert r.startswith("No quedo preparada la orden")


def test_salida_mal_formada_cae_a_la_tabla(base):
    import pendientes

    op = pendientes.proponer_correo("proveedor2@example.com", "Orden", "x")
    for malo in (None, {"operacion": -1}, {"texto": "listo"}):
        assert f"#{op}" in agentes.verificar_orden(malo, "proveedor2@example.com")


def test_orden_de_compra_pide_salida_tipada(monkeypatch, base):
    import crewai

    tareas = []

    def kickoff(self, *a, **k):
        tareas.append(self.tasks[0])
        return type("R", (), {"pydantic": None})()

    monkeypatch.setattr(crewai.Crew, "kickoff", kickoff)
    agentes.generar_orden_compra("Taladro percutor", 7, "proveedor2@example.com")
    assert tareas[0].output_pydantic is contratos.ConfirmacionOrden


def test_orden_de_compra_solo_con_la_herramienta_de_correo(monkeypatch, base):
    import crewai

    agentes_usados = []

    def kickoff(self, *a, **k):
        agentes_usados.extend(self.agents)
        return type("R", (), {"pydantic": None})()

    monkeypatch.setattr(crewai.Crew, "kickoff", kickoff)
    agentes.generar_orden_compra("Taladro percutor", 7, "proveedor2@example.com")
    assert [t.name for t in agentes_usados[0].tools] == ["preparar correo a proveedor"]


def test_correo_repetido_devuelve_el_numero_de_la_operacion(base):
    agentes.nueva_peticion(dueno=True)
    correo = lambda: agentes.tool_enviar_correo.run(destinatario="proveedor2@example.com",
                                                    asunto="Orden", cuerpo="x")
    primero = correo()
    op = primero.split("#")[1].rstrip(").")
    assert f"(operacion #{op})" in correo()


def test_orden_se_prepara_aunque_el_agente_falle(monkeypatch, base):
    """Groq rechazó la llamada a la tool de un modelo de respaldo: la orden igual queda pendiente."""
    import crewai
    import pendientes

    def falla(self, *a, **k):
        raise RuntimeError("GroqException - Tool call validation failed")

    monkeypatch.setattr(crewai.Crew, "kickoff", falla)
    r = agentes.generar_orden_compra("Destornillador phillips", 9, "proveedor2@example.com")
    correos = [op for op in pendientes.listar() if op["tipo"] == "correo"]
    assert len(correos) == 1 and correos[0]["destinatario"] == "proveedor2@example.com"
    assert "9 unidades de Destornillador phillips" in correos[0]["cuerpo"]
    assert f"(operacion #{correos[0]['id']})" in r


def test_sin_respaldo_si_el_agente_ya_la_preparo(monkeypatch, base):
    import crewai
    import pendientes

    def prepara(self, *a, **k):
        op = pendientes.proponer_correo("proveedor2@example.com", "Orden", "texto del agente")
        return type("R", (), {"pydantic": {"operacion": op, "destinatario": "proveedor2@example.com"}})()

    monkeypatch.setattr(crewai.Crew, "kickoff", prepara)
    agentes.generar_orden_compra("Destornillador phillips", 9, "proveedor2@example.com")
    assert len([op for op in pendientes.listar() if op["tipo"] == "correo"]) == 1
