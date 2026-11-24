"""Capa de acceso a servicios externos (Figura 4.1).

Todos los módulos consultan las APIs a través de esta clase, que se encarga de:
  - Caché: no repetir consultas ya hechas (RNF-04).
  - Reintentos con espera progresiva ante errores de red o límites de tasa (RNF-03).
    Ante un error 429 la espera es más larga y respeta el encabezado Retry-After.
  - Registro de cada consulta en registros/consultas.jsonl (RNF-02).
  - Respeto del límite de tasa de cada servicio (por ejemplo, 1 consulta por
    segundo en Semantic Scholar).
"""

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

from evaluador import config

# Parámetros que no deben guardarse en el registro ni formar parte de la clave de caché.
PARAMETROS_SENSIBLES = {"api_key", "mailto"}


class ErrorServicio(Exception):
    """El servicio no respondió correctamente después de todos los reintentos."""


def encabezado(respuesta, nombre: str) -> str | None:
    """Valor de un encabezado HTTP de la respuesta, o None si no viene."""
    encabezados = getattr(respuesta, "headers", None) or {}
    return encabezados.get(nombre)


def segundos_retry_after(valor: str | None) -> float | None:
    """Interpreta el encabezado Retry-After: segundos ('30') o una fecha HTTP.

    Devuelve None si no viene o no se entiende.
    """
    if not valor:
        return None
    valor = valor.strip()
    if valor.isdigit():
        return float(valor)
    try:
        fecha = parsedate_to_datetime(valor)
    except (TypeError, ValueError):
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return max(0.0, (fecha - datetime.now(timezone.utc)).total_seconds())


class ClienteHTTP:
    def __init__(
        self,
        ruta_cache: Path = config.RUTA_CACHE,
        ruta_registro: Path = config.RUTA_REGISTRO_CONSULTAS,
        sesion: requests.Session | None = None,
        espera_inicial: float = config.ESPERA_INICIAL_SEG,
        espera_429: float = config.ESPERA_429_SEG,
    ):
        ruta_cache.parent.mkdir(parents=True, exist_ok=True)
        self.ruta_registro = ruta_registro
        self.sesion = sesion or requests.Session()
        self.espera_inicial = espera_inicial
        self.espera_429 = espera_429
        self._ultima_consulta: dict[str, float] = {}  # servicio -> momento de la última consulta
        self.cache = sqlite3.connect(ruta_cache)
        self.cache.execute(
            "CREATE TABLE IF NOT EXISTS respuestas "
            "(clave TEXT PRIMARY KEY, estado INTEGER, cuerpo TEXT, fecha TEXT)"
        )

    # ------------------------------------------------------------------ #
    def get_json(self, servicio: str, url: str, params: dict | None = None,
                 headers: dict | None = None) -> dict | None:
        """Devuelve el JSON de la respuesta, o None si el recurso no existe (404).

        Lanza ErrorServicio si el servicio falla después de todos los reintentos.
        """
        params = params or {}
        clave = self._clave(url, params)

        guardado = self.cache.execute(
            "SELECT estado, cuerpo FROM respuestas WHERE clave = ?", (clave,)
        ).fetchone()
        if guardado:
            estado, cuerpo = guardado
            self._registrar(servicio, url, params, estado, desde_cache=True)
            return json.loads(cuerpo) if estado == 200 else None

        espera = self.espera_inicial
        espera_429 = self.espera_429
        ultimo_error = ""
        cuerpo_error = ""
        intentos_maximos = config.MAX_REINTENTOS
        intento = 0
        while True:
            intento += 1
            self._respetar_limite(servicio)
            pausa = espera
            reintentable = True
            try:
                resp = self.sesion.get(url, params=params, headers=headers,
                                       timeout=config.TIEMPO_LIMITE_SEG)
            except requests.RequestException as e:
                ultimo_error = f"error de conexión: {e}"
                cuerpo_error = ""
            else:
                if resp.status_code == 200:
                    self._guardar(clave, 200, resp.text)
                    self._registrar(servicio, url, params, 200, intento=intento)
                    return resp.json()
                if resp.status_code == 404:
                    self._guardar(clave, 404, "")
                    self._registrar(servicio, url, params, 404, intento=intento)
                    return None
                ultimo_error = f"HTTP {resp.status_code}"
                # El mensaje del servicio ayuda a entender el rechazo (por ejemplo, un 429).
                cuerpo_error = " ".join((getattr(resp, "text", "") or "").split())[:300]
                if resp.status_code == 429:
                    # Límite de tasa: se espera más que ante otros errores y, si el
                    # servicio indica cuánto esperar (Retry-After), se respeta ese tiempo.
                    # Como el bloqueo suele ser pasajero, se intenta más veces.
                    indicada = segundos_retry_after(encabezado(resp, "Retry-After"))
                    pausa = max(espera_429, indicada or 0)
                    espera_429 *= 2
                    intentos_maximos = max(intentos_maximos, config.MAX_REINTENTOS_429)
                elif resp.status_code not in (500, 502, 503, 504):
                    reintentable = False  # error que no se arregla reintentando (por ejemplo, 400)
            pausa = min(pausa, config.ESPERA_MAXIMA_SEG)
            ultimo = intento >= intentos_maximos or not reintentable
            self._registrar(servicio, url, params, None, intento=intento, error=ultimo_error,
                            espera=0 if ultimo else pausa, respuesta=cuerpo_error)
            if ultimo:
                break
            time.sleep(pausa)
            espera *= 2

        raise ErrorServicio(f"{servicio}: {ultimo_error}")

    # ------------------------------------------------------------------ #
    def _respetar_limite(self, servicio: str) -> None:
        """Espera lo necesario para no superar el límite de tasa del servicio."""
        intervalo = config.INTERVALO_MINIMO_SEG.get(servicio, 0)
        anterior = self._ultima_consulta.get(servicio)
        if intervalo and anterior is not None:
            faltante = intervalo - (time.monotonic() - anterior)
            if faltante > 0:
                time.sleep(faltante)
        self._ultima_consulta[servicio] = time.monotonic()

    @staticmethod
    def _clave(url: str, params: dict) -> str:
        visibles = {k: v for k, v in sorted(params.items()) if k not in PARAMETROS_SENSIBLES}
        return hashlib.sha256(f"{url}|{json.dumps(visibles)}".encode()).hexdigest()

    def _guardar(self, clave: str, estado: int, cuerpo: str) -> None:
        self.cache.execute(
            "INSERT OR REPLACE INTO respuestas VALUES (?, ?, ?, ?)",
            (clave, estado, cuerpo, datetime.now(timezone.utc).isoformat()),
        )
        self.cache.commit()

    def _registrar(self, servicio, url, params, estado, intento=1,
                   desde_cache=False, error="", espera=0, respuesta="") -> None:
        entrada = {
            "fecha": datetime.now(timezone.utc).isoformat(),
            "servicio": servicio,
            "url": url,
            "params": {k: v for k, v in params.items() if k not in PARAMETROS_SENSIBLES},
            "estado_http": estado,
            "intento": intento,
            "desde_cache": desde_cache,
        }
        if error:
            entrada["error"] = error
        if espera:
            entrada["espera_seg"] = round(espera, 1)  # pausa antes del siguiente intento
        if respuesta:
            for clave in (config.OPENALEX_API_KEY, config.SEMANTIC_SCHOLAR_API_KEY):
                if clave:
                    respuesta = respuesta.replace(clave, "***")
            entrada["respuesta"] = respuesta
        self.ruta_registro.parent.mkdir(parents=True, exist_ok=True)
        with open(self.ruta_registro, "a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
