"""Cliente del modelo de lenguaje (LLM), independiente del proveedor (RNF-09).

Usa el formato de chat de la API de OpenAI (POST <dirección>/chat/completions), que
aceptan DeepSeek, Groq, Gemini, OpenRouter y Ollama, entre otros. Cambiar de proveedor
es cambiar tres variables del .env: LLM_BASE_URL, LLM_MODELO y LLM_API_KEY. Los demás
módulos solo usan los métodos completar() y completar_json() de esta clase.

Además, este módulo:
  - Reintenta ante errores de conexión, límites de tasa (429) y errores del servidor (RNF-03).
  - Registra cada llamada en registros/llm.jsonl: modelo y versión, parámetros, fecha,
    mensajes enviados, respuesta, tokens y costo estimado (RNF-02, RNF-06). Nunca
    registra la clave.
  - No guarda respuestas en caché: cada repetición del experimento debe ser una
    ejecución nueva del modelo.
"""

import json
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

import requests

from evaluador import config
from evaluador.servicios.cliente_http import encabezado, segundos_retry_after

# Errores temporales: se reintenta. Los demás (clave inválida, sin saldo, modelo
# inexistente, solicitud rechazada) no se arreglan reintentando.
ESTADOS_REINTENTABLES = {408, 429, 500, 502, 503, 504, 529}
MENSAJES_ERROR = {
    400: "el proveedor rechazó la solicitud",
    401: "la clave LLM_API_KEY no es válida",
    402: "la cuenta del proveedor no tiene saldo",
    403: "la clave no tiene permiso para usar este modelo",
    404: "la dirección o el modelo no existen; revisa LLM_BASE_URL y LLM_MODELO",
    422: "el proveedor rechazó la solicitud",
}

RAZONAMIENTO = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
RAZONAMIENTO_SIN_CERRAR = re.compile(r"<think>.*$", re.DOTALL | re.IGNORECASE)
CERCO_CODIGO = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


class ErrorLLM(Exception):
    """El LLM no respondió correctamente (después de los reintentos, si correspondía)."""


class ErrorConfiguracionLLM(ErrorLLM):
    """Faltan datos del proveedor en el .env o alguno no es válido."""


class ErrorFormatoLLM(ErrorLLM):
    """La respuesta no es un JSON válido o no tiene la estructura pedida."""


# ---------------------------------------------------------------------- configuración
def _numero(texto: str) -> float | None:
    """'0,30' o '0.30' -> 0.3; vacío -> None."""
    texto = texto.strip()
    if not texto:
        return None
    valor = float(texto.replace(",", "."))
    if valor < 0:
        raise ValueError(texto)
    return valor


@dataclass
class ConfiguracionLLM:
    base_url: str
    modelo: str
    api_key: str = ""
    temperatura: float | None = config.LLM_TEMPERATURA
    max_tokens: int | None = config.LLM_MAX_TOKENS
    tiempo_limite: float = config.LLM_TIEMPO_LIMITE_SEG
    esfuerzo_razonamiento: str = ""   # reasoning_effort; "none" desactiva el razonamiento en DeepSeek
    modo_json: bool = False           # response_format json_object, si el proveedor lo admite
    parametros_extra: dict = field(default_factory=dict)
    precio_entrada: float | None = None        # US$ por millón de tokens
    precio_salida: float | None = None
    precio_entrada_cache: float | None = None  # entrada que el proveedor ya tenía en caché

    @classmethod
    def desde_config(cls) -> "ConfiguracionLLM":
        """Lee la configuración del .env y, si algo falta o no es válido, lo informa todo junto."""
        errores = []
        base_url, modelo = config.LLM_BASE_URL.strip(), config.LLM_MODELO.strip()
        if not base_url:
            errores.append("falta LLM_BASE_URL (la dirección del proveedor)")
        elif not base_url.startswith(("https://", "http://")):
            errores.append("LLM_BASE_URL debe empezar con https:// (o http:// para Ollama)")
        if not modelo:
            errores.append("falta LLM_MODELO (el nombre del modelo)")

        precios = {}
        for nombre in ("LLM_PRECIO_ENTRADA_USD", "LLM_PRECIO_SALIDA_USD",
                       "LLM_PRECIO_ENTRADA_CACHE_USD"):
            texto = getattr(config, nombre)
            try:
                precios[nombre] = _numero(texto)
            except ValueError:
                errores.append(f"{nombre} no es un número válido: {texto.strip()!r}")
                precios[nombre] = None

        modo = config.LLM_MODO_JSON.strip().lower()
        if modo not in ("", "si", "sí", "no", "true", "false", "1", "0"):
            errores.append(f"LLM_MODO_JSON debe ser si o no: {modo!r}")

        extra = {}
        if config.LLM_PARAMETROS_EXTRA.strip():
            try:
                extra = json.loads(config.LLM_PARAMETROS_EXTRA)
            except ValueError:
                extra = None
            if not isinstance(extra, dict):
                errores.append('LLM_PARAMETROS_EXTRA debe ser un objeto JSON, por ejemplo {"top_p": 0.9}')
                extra = {}

        if errores:
            raise ErrorConfiguracionLLM("Revisa el archivo .env: " + "; ".join(errores) + ".")
        return cls(base_url=base_url, modelo=modelo, api_key=config.LLM_API_KEY.strip(),
                   esfuerzo_razonamiento=config.LLM_ESFUERZO_RAZONAMIENTO.strip(),
                   modo_json=modo in ("si", "sí", "true", "1"), parametros_extra=extra,
                   precio_entrada=precios["LLM_PRECIO_ENTRADA_USD"],
                   precio_salida=precios["LLM_PRECIO_SALIDA_USD"],
                   precio_entrada_cache=precios["LLM_PRECIO_ENTRADA_CACHE_USD"])

    def parametros(self) -> dict:
        """Parámetros que se envían junto con el modelo y los mensajes."""
        parametros = {}
        if self.temperatura is not None:
            parametros["temperature"] = self.temperatura
        if self.max_tokens:
            parametros["max_tokens"] = self.max_tokens
        if self.esfuerzo_razonamiento:
            parametros["reasoning_effort"] = self.esfuerzo_razonamiento
        if self.modo_json:
            parametros["response_format"] = {"type": "json_object"}
        parametros.update(self.parametros_extra)
        return parametros

    def descripcion(self) -> dict:
        """Lo que se registra de la configuración en cada resultado (nunca la clave)."""
        return {"base_url": self.base_url, "modelo": self.modelo,
                "parametros": self.parametros(),
                "precios_usd_por_millon_de_tokens": {
                    "entrada": self.precio_entrada, "salida": self.precio_salida,
                    "entrada_cache": self.precio_entrada_cache}}


# ---------------------------------------------------------------------- respuestas
@dataclass
class UsoLLM:
    """Tokens y costo de una o varias llamadas (RNF-06)."""

    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    tokens_entrada_cache: int = 0  # parte de la entrada que el proveedor cobró como caché
    costo_usd: float | None = 0.0  # None si no se configuraron los precios en el .env

    def sumar(self, otro: "UsoLLM") -> None:
        self.llamadas += otro.llamadas
        self.tokens_entrada += otro.tokens_entrada
        self.tokens_salida += otro.tokens_salida
        self.tokens_entrada_cache += otro.tokens_entrada_cache
        if self.costo_usd is None or otro.costo_usd is None:
            self.costo_usd = None
        else:
            self.costo_usd += otro.costo_usd

    def a_dict(self) -> dict:
        datos = asdict(self)
        if self.costo_usd is not None:
            datos["costo_usd"] = round(self.costo_usd, 6)
        return datos


@dataclass
class RespuestaLLM:
    texto: str
    modelo: str = ""       # modelo que informa el proveedor (a veces incluye la versión)
    huella: str = ""       # system_fingerprint: configuración del servidor, si se informa
    motivo_fin: str = ""   # finish_reason: "stop", o "length" si se cortó por el tope de tokens
    uso: UsoLLM = field(default_factory=UsoLLM)
    duracion_seg: float = 0.0


def extraer_json(texto: str) -> Any:
    """Interpreta el JSON de una respuesta, tolerando lo que algunos modelos agregan: el
    razonamiento entre <think> y </think>, un bloque ```json ... ``` o texto antes o
    después del objeto."""
    limpio = RAZONAMIENTO.sub("", texto or "")
    limpio = RAZONAMIENTO_SIN_CERRAR.sub("", limpio).strip()
    if not limpio:
        raise ErrorFormatoLLM("la respuesta llegó vacía")
    cerco = CERCO_CODIGO.search(limpio)
    if cerco:
        limpio = cerco.group(1).strip()
    try:
        return json.loads(limpio)
    except ValueError:
        pass
    decodificador = json.JSONDecoder()
    for posicion, caracter in enumerate(limpio):
        if caracter in "{[":
            try:
                return decodificador.raw_decode(limpio, posicion)[0]
            except ValueError:
                continue
    raise ErrorFormatoLLM("la respuesta no contiene un JSON válido")


# ---------------------------------------------------------------------- cliente
class ModeloLenguaje(Protocol):
    """Interfaz que usan los demás módulos (RNF-09). ClienteLLM la cumple con cualquier
    proveedor compatible con la API de OpenAI; las pruebas la cumplen con un LLM simulado."""

    def completar_json(self, mensajes: list[dict], validar: Callable[[Any], Any] | None = None,
                       etiqueta: dict | None = None) -> tuple[Any, "RespuestaLLM"]: ...

    def descripcion(self) -> dict: ...


class ClienteLLM:
    def __init__(self, configuracion: ConfiguracionLLM | None = None,
                 sesion: requests.Session | None = None,
                 ruta_registro: Path = config.RUTA_REGISTRO_LLM,
                 espera_inicial: float = config.ESPERA_INICIAL_SEG,
                 espera_429: float = config.ESPERA_429_SEG):
        self.config = configuracion or ConfiguracionLLM.desde_config()
        self.sesion = sesion or requests.Session()
        self.ruta_registro = ruta_registro
        self.espera_inicial = espera_inicial
        self.espera_429 = espera_429
        self.uso_total = UsoLLM()  # todas las llamadas hechas con este cliente

    @property
    def url(self) -> str:
        return self.config.base_url.rstrip("/") + "/chat/completions"

    def descripcion(self) -> dict:
        """Proveedor, modelo, parámetros y precios, para registrarlos en cada resultado."""
        return self.config.descripcion()

    # ------------------------------------------------------------------ #
    def completar(self, mensajes: list[dict], etiqueta: dict | None = None) -> RespuestaLLM:
        """Envía los mensajes y devuelve la respuesta del modelo.

        `etiqueta` se guarda en el registro para saber a qué etapa pertenece la llamada
        (por ejemplo, {"ejecucion": "...", "etapa": "juicio"}).
        Lanza ErrorLLM si el proveedor falla después de todos los reintentos.
        """
        cuerpo = {"model": self.config.modelo, "messages": mensajes, **self.config.parametros()}
        encabezados = {"Content-Type": "application/json"}
        if self.config.api_key:
            encabezados["Authorization"] = f"Bearer {self.config.api_key}"

        inicio = time.monotonic()
        errores: list[str] = []
        espera, espera_429 = self.espera_inicial, self.espera_429
        for intento in range(1, config.LLM_MAX_REINTENTOS + 1):
            pausa, reintentable = espera, True
            try:
                resp = self.sesion.post(self.url, json=cuerpo, headers=encabezados,
                                        timeout=self.config.tiempo_limite)
            except requests.RequestException as e:
                error = f"error de conexión: {e}"
            else:
                datos = _json_o_nada(resp)
                if resp.status_code == 200 and datos and datos.get("choices"):
                    respuesta = self._interpretar(datos, time.monotonic() - inicio)
                    self.uso_total.sumar(respuesta.uso)
                    self._registrar(mensajes, etiqueta, intento, errores, respuesta)
                    return respuesta
                detalle = _mensaje_del_proveedor(datos, resp)
                if resp.status_code == 200:
                    error = "respuesta sin contenido"  # p. ej., OpenRouter con un error del modelo
                elif resp.status_code == 429:
                    # Límite de tasa: se espera más y se respeta el Retry-After del proveedor.
                    error = "HTTP 429: demasiadas consultas"
                    indicada = segundos_retry_after(encabezado(resp, "Retry-After"))
                    pausa = max(espera_429, indicada or 0)
                    espera_429 *= 2
                elif resp.status_code in ESTADOS_REINTENTABLES:
                    error = f"HTTP {resp.status_code}: error temporal del proveedor"
                else:
                    reintentable = False
                    motivo = MENSAJES_ERROR.get(resp.status_code, "error del proveedor")
                    error = f"HTTP {resp.status_code}: {motivo}"
                if detalle:
                    error += f" ({detalle})"
            errores.append(self._ocultar_clave(error))
            if intento == config.LLM_MAX_REINTENTOS or not reintentable:
                break
            time.sleep(min(pausa, config.ESPERA_MAXIMA_SEG))
            espera *= 2

        self._registrar(mensajes, etiqueta, intento, errores)
        raise ErrorLLM(errores[-1])

    def completar_json(self, mensajes: list[dict],
                       validar: Callable[[Any], Any] | None = None,
                       etiqueta: dict | None = None) -> tuple[Any, RespuestaLLM]:
        """Pide una respuesta en JSON y la devuelve interpretada, junto con la respuesta.

        `validar` recibe el JSON y devuelve los datos revisados, o lanza ErrorFormatoLLM
        si no tienen la estructura pedida. Si la respuesta no sirve, se vuelve a pedir
        indicando el problema (LLM_REINTENTOS_FORMATO veces). El uso de la respuesta
        devuelta incluye los tokens de los intentos fallidos, porque también se cobran.
        """
        conversacion = list(mensajes)
        uso = UsoLLM()
        for intento in range(config.LLM_REINTENTOS_FORMATO + 1):
            etiqueta_intento = dict(etiqueta or {})
            if intento:
                etiqueta_intento["reintento_formato"] = intento
            respuesta = self.completar(conversacion, etiqueta_intento)
            uso.sumar(respuesta.uso)
            try:
                if respuesta.motivo_fin == "length":
                    raise ErrorFormatoLLM("la respuesta quedó cortada por el tope de tokens")
                datos = extraer_json(respuesta.texto)
                if validar:
                    datos = validar(datos)
            except ErrorFormatoLLM as e:
                problema = e
                if respuesta.texto.strip():
                    conversacion = list(mensajes) + [
                        {"role": "assistant", "content": respuesta.texto},
                        {"role": "user", "content": f"Tu respuesta anterior no se pudo usar: {e}. "
                                                    "Responde de nuevo solo con el objeto json "
                                                    "pedido, sin texto adicional."}]
                else:
                    conversacion = list(mensajes)  # respuesta vacía: se repite la misma solicitud
                continue
            respuesta.uso = uso
            return datos, respuesta
        raise ErrorFormatoLLM(f"el modelo no entregó un JSON válido en "
                              f"{config.LLM_REINTENTOS_FORMATO + 1} intentos ({problema})")

    # ------------------------------------------------------------------ #
    def _interpretar(self, datos: dict, duracion: float) -> RespuestaLLM:
        eleccion = datos["choices"][0]
        contenido = (eleccion.get("message") or {}).get("content") or ""
        if isinstance(contenido, list):  # algunos proveedores devuelven el texto en partes
            contenido = "".join(p.get("text", "") for p in contenido if isinstance(p, dict))
        uso_api = datos.get("usage") or {}
        entrada = int(uso_api.get("prompt_tokens") or 0)
        salida = int(uso_api.get("completion_tokens") or 0)
        cache = uso_api.get("prompt_cache_hit_tokens")  # DeepSeek
        if cache is None:
            cache = (uso_api.get("prompt_tokens_details") or {}).get("cached_tokens")  # OpenAI
        cache = min(int(cache or 0), entrada)
        uso = UsoLLM(llamadas=1, tokens_entrada=entrada, tokens_salida=salida,
                     tokens_entrada_cache=cache, costo_usd=self._costo(entrada, salida, cache))
        return RespuestaLLM(texto=contenido, modelo=datos.get("model") or "",
                            huella=datos.get("system_fingerprint") or "",
                            motivo_fin=eleccion.get("finish_reason") or "", uso=uso,
                            duracion_seg=round(duracion, 2))

    def _costo(self, entrada: int, salida: int, cache: int) -> float | None:
        c = self.config
        if c.precio_entrada is None or c.precio_salida is None:
            return None
        precio_cache = c.precio_entrada if c.precio_entrada_cache is None else c.precio_entrada_cache
        return ((entrada - cache) * c.precio_entrada + cache * precio_cache
                + salida * c.precio_salida) / 1_000_000

    def _ocultar_clave(self, texto: str) -> str:
        """Algunos proveedores repiten parte de la clave en sus mensajes de error."""
        if self.config.api_key and len(self.config.api_key) >= 8:
            texto = texto.replace(self.config.api_key, "***")
        return texto

    def _registrar(self, mensajes: list[dict], etiqueta: dict | None, intentos: int,
                   errores: list[str], respuesta: RespuestaLLM | None = None) -> None:
        entrada = {
            "fecha": datetime.now(timezone.utc).isoformat(),
            "base_url": self.config.base_url,
            "modelo_solicitado": self.config.modelo,
            "parametros": self.config.parametros(),
            "etiqueta": etiqueta or {},
            "intentos": intentos,
            "mensajes": mensajes,
        }
        if errores:
            entrada["errores"] = errores
        if respuesta:
            entrada.update({
                "modelo_respuesta": respuesta.modelo,
                "huella_sistema": respuesta.huella,
                "motivo_fin": respuesta.motivo_fin,
                "respuesta": respuesta.texto,
                "uso": respuesta.uso.a_dict(),
                "duracion_seg": respuesta.duracion_seg,
            })
        self.ruta_registro.parent.mkdir(parents=True, exist_ok=True)
        with open(self.ruta_registro, "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")


def _json_o_nada(resp) -> dict | None:
    try:
        datos = resp.json()
    except ValueError:
        return None
    return datos if isinstance(datos, dict) else None


def _mensaje_del_proveedor(datos: dict | None, resp) -> str:
    """El mensaje de error que envía el proveedor, recortado."""
    mensaje = ""
    if datos:
        error = datos.get("error")
        if isinstance(error, dict):
            mensaje = str(error.get("message") or "")
        elif error:
            mensaje = str(error)
        mensaje = mensaje or str(datos.get("message") or datos.get("detail") or "")
    elif resp.status_code != 200:
        mensaje = (getattr(resp, "text", "") or "").strip()
    return " ".join(mensaje.split())[:300]
