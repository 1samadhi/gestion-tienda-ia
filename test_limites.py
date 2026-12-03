"""Límites: rate limiting por sesión y topes del LLM y de los agentes. Sin red."""

import agentes
from limites import LimitadorTasa


def test_permite_hasta_el_maximo_en_la_ventana():
    lim = LimitadorTasa(maximo=3, ventana=60)
    assert [lim.permitir(ahora=t) for t in (0, 1, 2, 3)] == [True, True, True, False]
    assert lim.espera(ahora=3) == 57


def test_la_ventana_se_desliza():
    lim = LimitadorTasa(maximo=2, ventana=60)
    assert lim.permitir(ahora=0) and lim.permitir(ahora=30)
    assert not lim.permitir(ahora=59)
    assert lim.permitir(ahora=60)          # el de t=0 ya salio de la ventana
    assert not lim.permitir(ahora=61)


def test_rechazo_no_consume_cupo():
    lim = LimitadorTasa(maximo=1, ventana=60)
    lim.permitir(ahora=0)
    for t in range(1, 50):
        lim.permitir(ahora=t)
    assert lim.permitir(ahora=60)


def test_llm_con_max_tokens_timeout_y_reintentos():
    p = agentes.modelo()._prepare_completion_params(messages=[{"role": "user", "content": "x"}])
    assert p["max_tokens"] == agentes.MAX_TOKENS_RESPUESTA
    assert p["timeout"] == agentes.TIMEOUT_LLM_SEGUNDOS
    assert p["max_retries"] == agentes.MAX_REINTENTOS


def test_agentes_con_limite_de_iteraciones_y_tiempo():
    for a in agentes.crear_agentes().values():
        assert a.max_iter == agentes.MAX_ITERACIONES
        assert a.max_execution_time == agentes.MAX_SEGUNDOS_AGENTE
    crew = agentes.crear_crew("hola")
    assert crew.manager_agent.max_iter == agentes.MAX_ITERACIONES_GERENTE
    assert crew.max_rpm == agentes.MAX_RPM
