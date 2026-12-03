"""Postura de despliegue (IL3.5): lo que el Dockerfile, el compose y Caddy
tienen que mantener. Lectura de archivos, sin Docker ni red."""

import re
from pathlib import Path

RAIZ = Path(__file__).parent
DOCKERFILE = (RAIZ / "Dockerfile").read_text()
COMPOSE = (RAIZ / "docker-compose.yml").read_text()
CADDY = (RAIZ / "Caddyfile").read_text()
IGNORE = (RAIZ / ".dockerignore").read_text().splitlines()


def test_imagen_base_fijada_y_slim():
    base = re.search(r"^FROM (\S+)", DOCKERFILE, re.M).group(1)
    assert "slim" in base and ":latest" not in base and re.search(r":\d+\.\d+\.\d+", base)


def test_corre_sin_root():
    usuario = re.findall(r"^USER (\S+)", DOCKERFILE, re.M)
    assert usuario and usuario[-1] not in ("root", "0")


def test_healthcheck_contra_el_endpoint_de_salud():
    assert re.search(r"^HEALTHCHECK .*", DOCKERFILE, re.M)
    assert "/_stcore/health" in DOCKERFILE


def test_secretos_y_datos_fuera_de_la_imagen():
    for patron in (".env", "credentials.json", "gmail_token.json", "tienda.db", "logs", ".git"):
        assert patron in IGNORE, patron
    assert "!.env.example" in IGNORE


def test_la_app_no_publica_su_puerto():
    app = COMPOSE.split("  caddy:")[0]
    assert "ports:" not in app and "8501" in app  # solo `expose`, red interna
    assert "no-new-privileges:true" in app and "- ALL" in app


def test_env_sin_interpolar():
    assert "format: raw" in COMPOSE


def test_caddy_con_https_y_cabeceras_defensivas():
    for cabecera in ("Strict-Transport-Security", "X-Content-Type-Options", "X-Frame-Options",
                     "Referrer-Policy", "Content-Security-Policy", "Permissions-Policy"):
        assert cabecera in CADDY, cabecera
    assert "-Server" in CADDY and "frame-ancestors 'none'" in CADDY
    assert "reverse_proxy app:8501" in CADDY


def test_sin_eval_exec_ni_shell():
    """ASI05: ningún módulo ejecuta código dinámico ni comandos de shell."""
    prohibido = re.compile(r"(?<![\w.])(eval|exec)\(|shell\s*=\s*True|os\.system\(|pickle\.loads?\(")
    hallados = [p.name for p in RAIZ.glob("*.py")
                if not p.name.startswith("test_") and prohibido.search(p.read_text())]
    assert hallados == []
