"""Reintentos de la capa de servicios: esperas ante errores y ante el límite de tasa (429)."""

import json
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from conftest import RespuestaFalsa
from evaluador import config
from evaluador.servicios.cliente_http import ClienteHTTP, ErrorServicio, segundos_retry_after

URL = "https://api.openalex.org/works"


class SesionSecuencia:
    """Entrega las respuestas en el orden indicado, una por consulta."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = 0

    def get(self, url, params=None, headers=None, timeout=None):
        self.llamadas += 1
        return self.respuestas.pop(0)


@pytest.fixture
def esperas(monkeypatch):
    """Registra las pausas en vez de esperar de verdad."""
    registro = []
    monkeypatch.setattr(time, "sleep", registro.append)
    return registro


def cliente_con(tmp_path, respuestas, espera_inicial=1.0, espera_429=5.0):
    sesion = SesionSecuencia(respuestas)
    cliente = ClienteHTTP(ruta_cache=tmp_path / "cache.sqlite",
                          ruta_registro=tmp_path / "consultas.jsonl", sesion=sesion,
                          espera_inicial=espera_inicial, espera_429=espera_429)
    return cliente, sesion


def test_error_del_servidor_usa_la_espera_normal(tmp_path, esperas):
    cliente, _ = cliente_con(tmp_path, [RespuestaFalsa(503), RespuestaFalsa(200, {"ok": 1})])
    assert cliente.get_json("openalex", URL) == {"ok": 1}
    assert esperas == [1.0]


def test_429_sin_retry_after_espera_mas_y_cada_vez_el_doble(tmp_path, esperas):
    cliente, _ = cliente_con(tmp_path, [RespuestaFalsa(429), RespuestaFalsa(429),
                                        RespuestaFalsa(200, {"ok": 1})])
    assert cliente.get_json("openalex", URL) == {"ok": 1}
    assert esperas == [5.0, 10.0]


def test_429_respeta_el_retry_after_del_servicio(tmp_path, esperas):
    cliente, _ = cliente_con(tmp_path, [RespuestaFalsa(429, encabezados={"Retry-After": "12"}),
                                        RespuestaFalsa(200, {"ok": 1})])
    assert cliente.get_json("openalex", URL) == {"ok": 1}
    assert esperas == [12.0]


def test_retry_after_menor_que_la_espera_minima_no_la_acorta(tmp_path, esperas):
    cliente, _ = cliente_con(tmp_path, [RespuestaFalsa(429, encabezados={"Retry-After": "1"}),
                                        RespuestaFalsa(200, {"ok": 1})])
    cliente.get_json("openalex", URL)
    assert esperas == [5.0]


def test_ninguna_espera_supera_el_maximo(tmp_path, esperas):
    cliente, _ = cliente_con(tmp_path, [RespuestaFalsa(429, encabezados={"Retry-After": "3600"}),
                                        RespuestaFalsa(200, {"ok": 1})])
    cliente.get_json("openalex", URL)
    assert esperas == [config.ESPERA_MAXIMA_SEG]


def test_retry_after_como_fecha():
    dentro_de_30 = datetime.now(timezone.utc) + timedelta(seconds=30)
    segundos = segundos_retry_after(format_datetime(dentro_de_30, usegmt=True))
    assert 25 <= segundos <= 31
    assert segundos_retry_after("no es una fecha") is None
    assert segundos_retry_after(None) is None


def test_429_persistente_se_intenta_mas_veces_y_termina_en_error(tmp_path, esperas):
    cliente, sesion = cliente_con(tmp_path, [RespuestaFalsa(429)] * config.MAX_REINTENTOS_429)
    with pytest.raises(ErrorServicio, match="HTTP 429"):
        cliente.get_json("openalex", URL)
    assert sesion.llamadas == config.MAX_REINTENTOS_429 == 6
    # Unos 2 minutos en total; la última espera (80 s) se acota al máximo de 60 s.
    assert esperas == [5.0, 10.0, 20.0, 40.0, 60.0]  # no se espera después del último intento
    lineas = [json.loads(l) for l in (tmp_path / "consultas.jsonl").read_text("utf-8").splitlines()]
    assert [l["error"] for l in lineas] == ["HTTP 429"] * config.MAX_REINTENTOS_429
    assert [l.get("espera_seg") for l in lineas] == [5.0, 10.0, 20.0, 40.0, 60.0, None]


def test_error_del_servidor_persistente_se_intenta_las_veces_normales(tmp_path, esperas):
    cliente, sesion = cliente_con(tmp_path, [RespuestaFalsa(503)] * config.MAX_REINTENTOS)
    with pytest.raises(ErrorServicio, match="HTTP 503"):
        cliente.get_json("openalex", URL)
    assert sesion.llamadas == config.MAX_REINTENTOS and esperas == [1.0, 2.0, 4.0]


def test_registra_el_mensaje_del_servicio_sin_las_claves(tmp_path, esperas, monkeypatch):
    monkeypatch.setattr(config, "SEMANTIC_SCHOLAR_API_KEY", "clave-s2-secreta")
    cuerpo = {"message": "Too Many Requests", "eco": "clave-s2-secreta"}
    cliente, _ = cliente_con(tmp_path, [RespuestaFalsa(429, cuerpo), RespuestaFalsa(200, {"ok": 1})])
    cliente.get_json("semantic_scholar", URL)
    linea = json.loads((tmp_path / "consultas.jsonl").read_text("utf-8").splitlines()[0])
    assert "Too Many Requests" in linea["respuesta"]
    assert "clave-s2-secreta" not in linea["respuesta"]


def test_error_400_no_se_reintenta_pero_queda_registrado(tmp_path, esperas):
    cliente, sesion = cliente_con(tmp_path, [RespuestaFalsa(400)])
    with pytest.raises(ErrorServicio, match="HTTP 400"):
        cliente.get_json("openalex", URL)
    assert sesion.llamadas == 1 and esperas == []
    linea = json.loads((tmp_path / "consultas.jsonl").read_text("utf-8"))
    assert linea["error"] == "HTTP 400"
