"""Cliente del LLM independiente del proveedor (RNF-02, RNF-03, RNF-06, RNF-09)."""

import json
import time

import pytest
import requests

from evaluador import config, probar_llm
from evaluador.servicios.llm import (ClienteLLM, ConfiguracionLLM, ErrorConfiguracionLLM,
                                     ErrorFormatoLLM, ErrorLLM, extraer_json)
from conftest import RespuestaFalsa

CLAVE = "sk-clave-secreta-12345"
MENSAJES = [{"role": "system", "content": "Responde solo con un objeto json."},
            {"role": "user", "content": "Hola"}]


def respuesta_ok(contenido='{"ok": true}', uso=None, motivo="stop", modelo="deepseek-flash"):
    return RespuestaFalsa(200, {
        "model": modelo, "system_fingerprint": "fp_123",
        "choices": [{"message": {"role": "assistant", "content": contenido},
                     "finish_reason": motivo}],
        "usage": uso or {"prompt_tokens": 1000, "completion_tokens": 100}})


class SesionLLM:
    """Entrega las respuestas programadas, en orden, y guarda cada solicitud."""

    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.solicitudes: list[dict] = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.solicitudes.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


@pytest.fixture
def esperas(monkeypatch):
    registro = []
    monkeypatch.setattr(time, "sleep", registro.append)
    return registro


@pytest.fixture
def crear_llm(tmp_path, esperas):
    def _crear(*respuestas, **configuracion):
        datos = {"base_url": "https://api.deepseek.com", "modelo": "deepseek-flash",
                 "api_key": CLAVE, "precio_entrada": 0.30, "precio_salida": 1.20} | configuracion
        sesion = SesionLLM(*respuestas)
        llm = ClienteLLM(ConfiguracionLLM(**datos), sesion=sesion,
                         ruta_registro=tmp_path / "llm.jsonl")
        return llm, sesion
    return _crear


def registros(tmp_path):
    return [json.loads(linea) for linea in (tmp_path / "llm.jsonl").read_text("utf-8").splitlines()]


# ------------------------------------------------------------- formato de la API de OpenAI
def test_envia_la_solicitud_en_el_formato_de_openai(crear_llm):
    llm, sesion = crear_llm(respuesta_ok(), base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                            modelo="gemini-3.1-flash-lite")
    respuesta = llm.completar(MENSAJES)
    solicitud = sesion.solicitudes[0]
    assert solicitud["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert solicitud["headers"]["Authorization"] == f"Bearer {CLAVE}"
    assert solicitud["json"] == {"model": "gemini-3.1-flash-lite", "messages": MENSAJES,
                                 "temperature": 0.2, "max_tokens": 8192}
    assert respuesta.texto == '{"ok": true}' and respuesta.modelo == "deepseek-flash"
    assert respuesta.huella == "fp_123" and respuesta.motivo_fin == "stop"


def test_agrega_los_parametros_opcionales_del_proveedor(crear_llm):
    llm, sesion = crear_llm(respuesta_ok(), modo_json=True, esfuerzo_razonamiento="none",
                            parametros_extra={"top_p": 0.9})
    llm.completar(MENSAJES)
    cuerpo = sesion.solicitudes[0]["json"]
    assert cuerpo["response_format"] == {"type": "json_object"}
    assert cuerpo["reasoning_effort"] == "none" and cuerpo["top_p"] == 0.9


def test_sin_clave_no_envia_autorizacion(crear_llm):
    llm, sesion = crear_llm(respuesta_ok(), base_url="http://localhost:11434/v1", api_key="")
    llm.completar(MENSAJES)
    assert "Authorization" not in sesion.solicitudes[0]["headers"]
    assert sesion.solicitudes[0]["url"] == "http://localhost:11434/v1/chat/completions"


# ------------------------------------------------------------- registro, tokens y costo
def test_registra_cada_llamada_sin_la_clave(crear_llm, tmp_path):
    llm, _ = crear_llm(respuesta_ok())
    llm.completar(MENSAJES, etiqueta={"etapa": "juicio", "ciclo": 1})
    texto = (tmp_path / "llm.jsonl").read_text("utf-8")
    assert CLAVE not in texto
    entrada = registros(tmp_path)[0]
    assert entrada["modelo_solicitado"] == "deepseek-flash"
    assert entrada["modelo_respuesta"] == "deepseek-flash" and entrada["huella_sistema"] == "fp_123"
    assert entrada["parametros"] == {"temperature": 0.2, "max_tokens": 8192}
    assert entrada["mensajes"] == MENSAJES and entrada["respuesta"] == '{"ok": true}'
    assert entrada["etiqueta"] == {"etapa": "juicio", "ciclo": 1}
    assert entrada["uso"]["tokens_entrada"] == 1000 and entrada["uso"]["costo_usd"] == 0.00042


def test_calcula_el_costo_con_la_entrada_en_cache(crear_llm):
    # DeepSeek informa la parte de la entrada que ya tenía en caché, que cuesta mucho menos.
    uso_deepseek = {"prompt_tokens": 1000, "completion_tokens": 100,
                    "prompt_cache_hit_tokens": 800, "prompt_cache_miss_tokens": 200}
    uso_openai = {"prompt_tokens": 1000, "completion_tokens": 100,
                  "prompt_tokens_details": {"cached_tokens": 800}}
    for uso in (uso_deepseek, uso_openai):
        llm, _ = crear_llm(respuesta_ok(uso=uso), precio_entrada_cache=0.006)
        r = llm.completar(MENSAJES)
        assert r.uso.tokens_entrada_cache == 800
        assert r.uso.costo_usd == pytest.approx((200 * 0.30 + 800 * 0.006 + 100 * 1.20) / 1e6)


def test_sin_precios_registra_los_tokens_pero_no_el_costo(crear_llm):
    llm, _ = crear_llm(respuesta_ok(), respuesta_ok(), precio_entrada=None, precio_salida=None)
    llm.completar(MENSAJES)
    llm.completar(MENSAJES)
    assert llm.uso_total.costo_usd is None
    assert llm.uso_total.llamadas == 2 and llm.uso_total.tokens_entrada == 2000


# ------------------------------------------------------------- errores y reintentos
def test_ante_un_429_espera_lo_que_indica_el_proveedor(crear_llm, esperas):
    llm, sesion = crear_llm(RespuestaFalsa(429, {}, {"Retry-After": "12"}), respuesta_ok())
    llm.completar(MENSAJES)
    assert len(sesion.solicitudes) == 2 and esperas == [12.0]


def test_reintenta_los_errores_temporales_y_las_caidas_de_conexion(crear_llm, esperas):
    llm, sesion = crear_llm(RespuestaFalsa(503), requests.ConnectionError("sin red"), respuesta_ok())
    assert llm.completar(MENSAJES).texto == '{"ok": true}'
    assert len(sesion.solicitudes) == 3 and len(esperas) == 2


def test_si_el_error_persiste_lanza_error_y_lo_registra(crear_llm, tmp_path):
    llm, sesion = crear_llm(*[RespuestaFalsa(503)] * config.LLM_MAX_REINTENTOS)
    with pytest.raises(ErrorLLM, match="HTTP 503"):
        llm.completar(MENSAJES)
    assert len(sesion.solicitudes) == config.LLM_MAX_REINTENTOS
    assert len(registros(tmp_path)[0]["errores"]) == config.LLM_MAX_REINTENTOS


@pytest.mark.parametrize("estado, cuerpo, mensaje", [
    (401, {"error": {"message": f"Authentication Fails, Your api key: {CLAVE} is invalid"}},
     "LLM_API_KEY no es válida"),
    (402, {"error": {"message": "Insufficient Balance"}}, "no tiene saldo"),
    (404, {"error": {"message": "Model Not Exist"}}, "revisa LLM_BASE_URL y LLM_MODELO"),
    (400, {"error": {"message": "response_format is not supported"}},
     "response_format is not supported"),
])
def test_los_errores_definitivos_no_se_reintentan_y_se_explican(crear_llm, tmp_path, estado,
                                                                 cuerpo, mensaje):
    llm, sesion = crear_llm(RespuestaFalsa(estado, cuerpo))
    with pytest.raises(ErrorLLM) as error:
        llm.completar(MENSAJES)
    assert mensaje in str(error.value) and len(sesion.solicitudes) == 1
    assert CLAVE not in str(error.value) and CLAVE not in (tmp_path / "llm.jsonl").read_text("utf-8")


def test_una_respuesta_sin_contenido_se_reintenta(crear_llm):
    llm, sesion = crear_llm(RespuestaFalsa(200, {"error": {"message": "upstream error"}}),
                            respuesta_ok())
    assert llm.completar(MENSAJES).texto == '{"ok": true}' and len(sesion.solicitudes) == 2


# ------------------------------------------------------------- respuestas en JSON
@pytest.mark.parametrize("texto", [
    '{"consultas": ["a"]}',
    '```json\n{"consultas": ["a"]}\n```',
    '<think>Primero analizo la pregunta {no es json}</think>\n{"consultas": ["a"]}',
    'Claro, aquí está el resultado: {"consultas": ["a"]} Espero que sirva.',
])
def test_extrae_el_json_aunque_venga_con_texto_alrededor(texto):
    assert extraer_json(texto) == {"consultas": ["a"]}


@pytest.mark.parametrize("texto", ["", "   ", "No tengo una respuesta", "<think>pensando sin terminar"])
def test_falla_si_no_hay_json(texto):
    with pytest.raises(ErrorFormatoLLM):
        extraer_json(texto)


def test_si_la_respuesta_no_es_json_la_pide_de_nuevo(crear_llm):
    llm, sesion = crear_llm(respuesta_ok("Lo siento, no entendí"), respuesta_ok('{"ok": true}'))
    datos, respuesta = llm.completar_json(MENSAJES)
    assert datos == {"ok": True}
    segunda = sesion.solicitudes[1]["json"]["messages"]
    assert segunda[2] == {"role": "assistant", "content": "Lo siento, no entendí"}
    assert "no se pudo usar" in segunda[3]["content"]
    assert respuesta.uso.llamadas == 2 and respuesta.uso.tokens_entrada == 2000


def test_si_la_respuesta_llega_vacia_repite_la_misma_solicitud(crear_llm):
    llm, sesion = crear_llm(respuesta_ok("   "), respuesta_ok())
    llm.completar_json(MENSAJES)
    assert sesion.solicitudes[1]["json"]["messages"] == MENSAJES


def test_una_respuesta_cortada_por_el_tope_de_tokens_no_se_acepta(crear_llm):
    llm, _ = crear_llm(respuesta_ok('{"juicios": [', motivo="length"),
                       respuesta_ok('{"juicios": []}', motivo="length"))
    with pytest.raises(ErrorFormatoLLM, match="cortada"):
        llm.completar_json(MENSAJES)


def test_la_validacion_puede_rechazar_la_estructura(crear_llm):
    def validar(datos):
        if "consultas" not in datos:
            raise ErrorFormatoLLM("faltan las consultas")
        return datos["consultas"]
    llm, sesion = crear_llm(respuesta_ok('{"otra": 1}'), respuesta_ok('{"consultas": ["a"]}'))
    datos, _ = llm.completar_json(MENSAJES, validar=validar)
    assert datos == ["a"] and "faltan las consultas" in sesion.solicitudes[1]["json"]["messages"][3]["content"]


# ------------------------------------------------------------- configuración desde el .env
def configurar(monkeypatch, **valores):
    base = {"LLM_BASE_URL": "https://api.deepseek.com", "LLM_MODELO": "deepseek-flash",
            "LLM_API_KEY": CLAVE, "LLM_PRECIO_ENTRADA_USD": "", "LLM_PRECIO_SALIDA_USD": "",
            "LLM_PRECIO_ENTRADA_CACHE_USD": "", "LLM_ESFUERZO_RAZONAMIENTO": "",
            "LLM_MODO_JSON": "", "LLM_PARAMETROS_EXTRA": ""} | valores
    for nombre, valor in base.items():
        monkeypatch.setattr(config, nombre, valor)


def test_lee_la_configuracion_del_env(monkeypatch):
    configurar(monkeypatch, LLM_PRECIO_ENTRADA_USD="0,30", LLM_PRECIO_SALIDA_USD="1.20",
               LLM_MODO_JSON="si", LLM_ESFUERZO_RAZONAMIENTO="none",
               LLM_PARAMETROS_EXTRA='{"top_p": 0.9}')
    c = ConfiguracionLLM.desde_config()
    assert (c.base_url, c.modelo, c.api_key) == ("https://api.deepseek.com", "deepseek-flash", CLAVE)
    assert c.precio_entrada == 0.30 and c.precio_salida == 1.20 and c.precio_entrada_cache is None
    assert c.modo_json and c.esfuerzo_razonamiento == "none" and c.parametros_extra == {"top_p": 0.9}
    assert CLAVE not in json.dumps(c.descripcion())


def test_informa_juntos_todos_los_problemas_de_configuracion(monkeypatch):
    configurar(monkeypatch, LLM_BASE_URL="api.deepseek.com", LLM_MODELO="",
               LLM_PRECIO_SALIDA_USD="uno", LLM_MODO_JSON="quizás", LLM_PARAMETROS_EXTRA="[1, 2]")
    with pytest.raises(ErrorConfiguracionLLM) as error:
        ConfiguracionLLM.desde_config()
    mensaje = str(error.value)
    for problema in ("debe empezar con https://", "falta LLM_MODELO", "LLM_PRECIO_SALIDA_USD",
                     "LLM_MODO_JSON", "LLM_PARAMETROS_EXTRA"):
        assert problema in mensaje


# ------------------------------------------------------------- comando probar_llm
def test_probar_llm_muestra_el_modelo_y_el_costo(monkeypatch, tmp_path, capsys, esperas):
    sesion = SesionLLM(respuesta_ok())
    configuracion = ConfiguracionLLM("https://api.deepseek.com", "deepseek-flash", CLAVE,
                                     precio_entrada=0.30, precio_salida=1.20)
    monkeypatch.setattr(probar_llm, "ClienteLLM", lambda: ClienteLLM(
        configuracion, sesion=sesion, ruta_registro=tmp_path / "llm.jsonl"))
    assert probar_llm.main() == 0
    salida = capsys.readouterr().out
    assert "La conexión funciona" in salida and "huella del servidor: fp_123" in salida
    assert "US$ 0.000420" in salida and CLAVE not in salida
