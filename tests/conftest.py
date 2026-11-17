"""Herramientas comunes para las pruebas: un "falso internet" para no llamar a las APIs reales."""

import json
import time

import pytest

from evaluador.servicios.cliente_http import ClienteHTTP


class RespuestaFalsa:
    def __init__(self, estado: int, cuerpo: dict | None = None, encabezados: dict | None = None):
        self.status_code = estado
        self._cuerpo = cuerpo or {}
        self.text = json.dumps(self._cuerpo)
        self.headers = encabezados or {}

    def json(self):
        return self._cuerpo


class SesionFalsa:
    """Devuelve respuestas predefinidas según un fragmento de la URL o de los parámetros."""

    def __init__(self, reglas: list[tuple[str, int, dict | None]]):
        self.reglas = reglas
        self.llamadas: list[str] = []

    def get(self, url, params=None, headers=None, timeout=None):
        texto = url + " " + json.dumps(params or {})
        self.llamadas.append(texto)
        for fragmento, estado, cuerpo in self.reglas:
            if fragmento in texto:
                return RespuestaFalsa(estado, cuerpo)
        return RespuestaFalsa(404)


@pytest.fixture
def crear_cliente(tmp_path, monkeypatch):
    # Las pruebas no esperan de verdad entre reintentos ni entre consultas.
    monkeypatch.setattr(time, "sleep", lambda segundos: None)

    def _crear(reglas):
        sesion = SesionFalsa(reglas)
        cliente = ClienteHTTP(ruta_cache=tmp_path / "cache.sqlite",
                              ruta_registro=tmp_path / "consultas.jsonl",
                              sesion=sesion, espera_inicial=0)
        return cliente, sesion
    return _crear
