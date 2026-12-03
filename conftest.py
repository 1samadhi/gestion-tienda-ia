import pytest


@pytest.fixture(autouse=True)
def _sin_memoria_real(monkeypatch):
    """Las pruebas no escriben en la memoria de largo plazo real (logs/memoria);
    test_memoria.py la prende con su propia carpeta temporal."""
    monkeypatch.setenv("MEMORIA_LARGO_PLAZO", "false")
