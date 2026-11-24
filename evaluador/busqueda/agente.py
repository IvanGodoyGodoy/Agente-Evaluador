"""Búsqueda del agente (X): ciclo ReAct con juicio de pertinencia mediante un LLM (RF-07).

En cada ciclo el agente:
  1. Piensa: analiza la pregunta y lo observado, y propone consultas nuevas o decide terminar.
  2. Actúa: ejecuta cada consulta en OpenAlex y Semantic Scholar.
  3. Observa: el LLM juzga la pertinencia de los estudios nuevos (escala de 0 a 3). Los
     estudios se presentan en orden aleatorio, con una semilla registrada, para reducir
     el sesgo de posición del LLM.
y repite hasta cumplir un criterio de parada. Al final ordena todos los estudios
encontrados (primero los de mayor puntaje) y entrega los k primeros.

Igualdad de condiciones con la búsqueda C (RF-09): mismas fuentes, filtros, fecha límite,
exclusiones y k, mediante busqueda/condiciones.py. El LLM no decide si un estudio
existe: todos los estudios provienen de las APIs (RNF-01). Al LLM se envían solo la
pregunta de investigación y los títulos y resúmenes de estudios publicados (RNF-07).
"""

import random
import re
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable

from rapidfuzz import fuzz, process

from evaluador import config
from evaluador.busqueda import instrucciones_agente as instrucciones
from evaluador.busqueda.condiciones import (FUENTES, PALABRAS_MINIMAS_DUPLICADO,
                                            SIMILITUD_DUPLICADO, CondicionesBusqueda,
                                            aplicar_filtros, combinar, fusionar_por_turnos,
                                            preferencia)
from evaluador.modelos import RegistroBibliografico, ResultadoBusqueda
from evaluador.servicios.cliente_http import ClienteHTTP, ErrorServicio
from evaluador.servicios.llm import ClienteLLM, ErrorFormatoLLM, ErrorLLM, ModeloLenguaje, UsoLLM
from evaluador.verificacion.comparador import normalizar, normalizar_doi

# Criterios de parada (RF-07), tal como quedan registrados en cada ejecución.
PARADA_DECISION = "el agente decidió terminar"
PARADA_MAXIMO = "máximo de ciclos"
PARADA_SATURACION = "un ciclo sin estudios pertinentes nuevos"
PARADA_CANDIDATOS = "tope de candidatos"
PARADA_SIN_CONSULTAS = "sin consultas nuevas"
PARADA_ERROR = "error del LLM"

# Las fuentes no admiten la misma sintaxis de búsqueda: se quitan operadores y comillas
# para que ambas reciban exactamente las mismas palabras.
SINTAXIS = re.compile(r"\b(?:AND|OR|NOT)\b|[\"“”()\[\]{}*~]")


@dataclass(frozen=True)
class ParametrosAgente:
    max_ciclos: int = config.AGENTE_MAX_CICLOS
    min_ciclos: int = config.AGENTE_MIN_CICLOS  # antes no se acepta la decisión de terminar
    consultas_por_ciclo: int = config.AGENTE_CONSULTAS_POR_CICLO
    max_palabras_consulta: int = config.AGENTE_MAX_PALABRAS_CONSULTA
    resultados_por_consulta: int = config.AGENTE_RESULTADOS_POR_CONSULTA  # por fuente
    max_candidatos: int = config.AGENTE_MAX_CANDIDATOS
    lote_juicio: int = config.AGENTE_LOTE_JUICIO
    umbral_pertinencia: int = config.AGENTE_UMBRAL_PERTINENCIA
    max_caracteres_resumen: int = config.AGENTE_MAX_CARACTERES_RESUMEN


@dataclass
class Candidato:
    registro: RegistroBibliografico
    orden: int               # orden de aparición: desempata el ranking final
    ciclo: int               # ciclo en que apareció
    consultas: list[str]     # consultas que lo encontraron; la primera es la que lo trajo
    puntaje: int | None = None  # juicio de pertinencia del LLM (0 a 3); None si no se juzgó
    motivo: str = ""


# ---------------------------------------------------------------------- utilidades
def limpiar_consulta(consulta: str) -> str:
    """'mindfulness AND "students"' -> 'mindfulness students'."""
    return " ".join(SINTAXIS.sub(" ", consulta).split()).strip(" ,;.")


class IndiceEstudios:
    """Encuentra si un estudio ya está entre los candidatos, con el mismo criterio de
    condiciones.mismo_estudio (mismo DOI o título casi idéntico), pero sin comparar
    cada estudio nuevo con todos los anteriores uno por uno."""

    def __init__(self):
        self._por_doi: dict[str, int] = {}
        self._por_titulo: dict[str, int] = {}
        self._titulos_largos: list[str] = []   # títulos normalizados con 4 palabras o más
        self._posiciones: list[int] = []

    def buscar(self, registro: RegistroBibliografico) -> int | None:
        doi = normalizar_doi(registro.doi) if registro.doi else ""
        if doi in self._por_doi:
            return self._por_doi[doi]
        titulo = normalizar(registro.titulo)
        if titulo in self._por_titulo:
            return self._por_titulo[titulo]
        if len(titulo.split()) < PALABRAS_MINIMAS_DUPLICADO or not self._titulos_largos:
            return None
        mejor = process.extractOne(titulo, self._titulos_largos, scorer=fuzz.token_sort_ratio,
                                   processor=None, score_cutoff=SIMILITUD_DUPLICADO)
        return self._posiciones[mejor[2]] if mejor else None

    def agregar(self, registro: RegistroBibliografico, posicion: int) -> None:
        if registro.doi:
            self._por_doi[normalizar_doi(registro.doi)] = posicion
        titulo = normalizar(registro.titulo)
        if titulo not in self._por_titulo:
            self._por_titulo[titulo] = posicion
            if len(titulo.split()) >= PALABRAS_MINIMAS_DUPLICADO:
                self._titulos_largos.append(titulo)
                self._posiciones.append(posicion)


def validar_plan(datos, exigir_consultas: bool,
                 max_palabras: int = config.AGENTE_MAX_PALABRAS_CONSULTA) -> dict:
    """Revisa la respuesta de la etapa de pensar: razonamiento, consultas y terminar.

    Las consultas con más palabras que el máximo se descartan, porque las fuentes exigen
    todas las palabras. Si se descartan todas y el agente no decidió terminar, se le
    vuelve a pedir indicando el motivo.
    """
    if not isinstance(datos, dict):
        raise ErrorFormatoLLM("se esperaba un objeto con razonamiento, consultas y terminar")
    consultas = datos.get("consultas") or []
    if isinstance(consultas, str):
        consultas = [consultas]
    if not isinstance(consultas, list):
        raise ErrorFormatoLLM("consultas debe ser una lista de textos")
    limpias = [c for c in (limpiar_consulta(x) for x in consultas if isinstance(x, str)) if c]
    validas = [c for c in limpias if len(c.split()) <= max_palabras]
    largas = [c for c in limpias if len(c.split()) > max_palabras]
    terminar = datos.get("terminar", False)
    if isinstance(terminar, str):
        terminar = terminar.strip().lower() in ("true", "si", "sí", "yes", "1")
    if not validas and (exigir_consultas or (largas and not terminar)):
        if largas:
            raise ErrorFormatoLLM(f"todas las consultas tienen más de {max_palabras} palabras; "
                                  f"usa de 2 a {max_palabras}")
        raise ErrorFormatoLLM("faltan las consultas: en este ciclo todavía no se puede terminar")
    return {"razonamiento": " ".join(str(datos.get("razonamiento") or "").split()),
            "consultas": validas, "descartadas": largas, "terminar": bool(terminar)}


def validar_juicios(datos, ids: frozenset[int]) -> dict[int, tuple[int, str]]:
    """Revisa la respuesta de la etapa de juzgar: {id: (puntaje, motivo)}.

    Descarta los juicios con un id que no se pidió o con un puntaje fuera de la escala;
    los estudios que queden sin juicio se vuelven a pedir.
    """
    lista = datos.get("juicios") if isinstance(datos, dict) else datos
    if not isinstance(lista, list):
        raise ErrorFormatoLLM('se esperaba {"juicios": [...]}')
    juicios = {}
    for item in lista:
        if not isinstance(item, dict):
            continue
        try:
            numero, puntaje = int(item.get("id")), float(item.get("puntaje"))
        except (TypeError, ValueError):
            continue
        if numero in ids and numero not in juicios and puntaje in (0, 1, 2, 3):
            juicios[numero] = (int(puntaje), " ".join(str(item.get("motivo") or "").split())[:200])
    if not juicios:
        raise ErrorFormatoLLM("ningún juicio tiene un id pedido y un puntaje de 0 a 3")
    return juicios


# ---------------------------------------------------------------------- agente
def buscar_con_agente(pregunta: str, condiciones: CondicionesBusqueda,
                      cliente: ClienteHTTP | None = None, *, llm: ModeloLenguaje | None = None,
                      semilla: int = 1, parametros: ParametrosAgente | None = None,
                      progreso: Callable[[str], None] | None = None) -> ResultadoBusqueda:
    """Ejecuta la búsqueda del agente. `semilla` fija el orden aleatorio en que se presentan
    los estudios al LLM; cada repetición del experimento usa una semilla distinta."""
    agente = _Agente(pregunta, condiciones, cliente or ClienteHTTP(), llm or ClienteLLM(),
                     parametros or ParametrosAgente(), semilla, progreso)
    return agente.ejecutar()


class _Agente:
    def __init__(self, pregunta, condiciones, cliente, llm, parametros, semilla, progreso):
        self.pregunta, self.condiciones = pregunta, condiciones
        self.cliente, self.llm, self.p = cliente, llm, parametros
        self.semilla, self.azar = semilla, random.Random(semilla)
        self.progreso = progreso or (lambda mensaje: None)
        self.id_ejecucion = uuid.uuid4().hex[:12]  # agrupa sus llamadas en registros/llm.jsonl
        self.candidatos: list[Candidato] = []
        self.indice = IndiceEstudios()
        self.consultas_vistas: set[frozenset[str]] = set()
        self.ciclos: list[dict] = []
        self.por_fuente = {nombre: 0 for nombre, _ in FUENTES}
        self.errores: list[str] = []
        self.uso = UsoLLM()
        self.modelos: set[str] = set()
        self.huellas: set[str] = set()
        self.tope_alcanzado = False
        # Consultas a una fuente que fallaron: se reintentan al final del ciclo.
        self.pendientes: list[tuple] = []

    # ------------------------------------------------------------------ #
    def ejecutar(self) -> ResultadoBusqueda:
        inicio = time.monotonic()
        fecha = datetime.now(timezone.utc).isoformat()
        parada = PARADA_MAXIMO
        for numero in range(1, self.p.max_ciclos + 1):
            try:
                plan = self._pensar(numero)
            except ErrorLLM as e:
                self.errores.append(f"llm: {e}")
                parada = PARADA_ERROR
                break
            ciclo = {"numero": numero, "razonamiento": plan["razonamiento"],
                     "consultas_propuestas": plan["consultas"],
                     "consultas_descartadas": plan["descartadas"],  # más palabras que el máximo
                     "terminar": plan["terminar"], "consultas": []}
            self.ciclos.append(ciclo)
            if plan["terminar"] and numero > self.p.min_ciclos:
                parada = PARADA_DECISION
                break
            nuevas = self._consultas_nuevas(plan["consultas"])
            if not nuevas:
                parada = PARADA_SIN_CONSULTAS
                break
            for consulta in nuevas:
                ciclo["consultas"].append(self._actuar(consulta, numero))
            try:
                self._observar(numero)
                if self.pendientes and self._reintentar_pendientes(numero):
                    self._observar(numero)  # juzga lo que trajeron las consultas reintentadas
            except ErrorLLM as e:
                self.errores.append(f"llm: {e}")
                parada = PARADA_ERROR
                break
            finally:
                self._resumir_ciclo(ciclo)
            self.progreso(f"  ciclo {numero}: {len(nuevas)} consultas, {ciclo['candidatos_nuevos']} "
                          f"estudios nuevos, {ciclo['pertinentes_nuevos']} pertinentes "
                          f"({len(self.candidatos)} estudios en total)")
            if self.tope_alcanzado:
                parada = PARADA_CANDIDATOS
                break
            if numero >= max(2, self.p.min_ciclos) and ciclo["pertinentes_nuevos"] == 0:
                parada = PARADA_SATURACION
                break
        # Si el agente se detuvo antes de reintentarlas, las fallas quedan registradas.
        self.errores += [f"{error} (consulta: {consulta})"
                         for _, _, consulta, _, error in self.pendientes]
        costo = self.uso.costo_usd
        self.progreso(f"  parada: {parada}; {self.uso.llamadas} llamadas al LLM"
                      + (f", costo estimado US$ {costo:.4f}" if costo is not None else ""))
        return self._resultado(parada, fecha, time.monotonic() - inicio)

    # ------------------------------------------------------------------ pensar
    def _pensar(self, numero: int) -> dict:
        # Durante los primeros ciclos el agente debe proponer consultas: la búsqueda X se
        # define por reformular al menos una vez (RF-07). Después puede decidir terminar.
        puede_terminar = numero > self.p.min_ciclos
        if numero == 1:
            usuario = instrucciones.mensaje_primeras_consultas(
                self.pregunta, self.condiciones.fecha_limite, self.p.consultas_por_ciclo)
        else:
            juzgados = [c for c in self.candidatos if c.puntaje is not None]
            pertinentes = sorted((c for c in juzgados if self._es_pertinente(c)),
                                 key=self._clave_ranking)
            no_pertinentes = [c for c in juzgados
                              if c.ciclo == numero - 1 and not self._es_pertinente(c)]
            usuario = instrucciones.mensaje_nuevas_consultas(
                self.pregunta, self.condiciones.fecha_limite, self.p.consultas_por_ciclo,
                ciclo=numero - 1, max_ciclos=self.p.max_ciclos,
                historial=[c for ciclo in self.ciclos for c in ciclo["consultas"]],
                total=len(self.candidatos), pertinentes=len(pertinentes),
                ejemplos_pertinentes=[self._titulo_corto(c) for c in pertinentes[:10]],
                ejemplos_no_pertinentes=[self._titulo_corto(c) for c in no_pertinentes[:5]],
                puede_terminar=puede_terminar)
        maximo = self.p.max_palabras_consulta
        mensajes = [{"role": "system", "content": instrucciones.sistema_consultas(maximo)},
                    {"role": "user", "content": usuario}]
        plan, respuesta = self.llm.completar_json(
            mensajes, validar=lambda datos: validar_plan(datos, not puede_terminar, maximo),
            etiqueta=self._etiqueta("consultas", numero))
        self._contabilizar(respuesta)
        return plan

    def _consultas_nuevas(self, propuestas: list[str]) -> list[str]:
        """Descarta las consultas ya ejecutadas: con las mismas palabras, aunque en otro orden,
        las fuentes devuelven lo mismo."""
        nuevas = []
        for consulta in propuestas:
            palabras = frozenset(normalizar(consulta).split())
            if palabras and palabras not in self.consultas_vistas:
                self.consultas_vistas.add(palabras)
                nuevas.append(consulta)
            if len(nuevas) == self.p.consultas_por_ciclo:
                break
        return nuevas

    # ------------------------------------------------------------------ actuar
    def _actuar(self, consulta: str, numero: int) -> dict:
        resumen = {"consulta": consulta, "por_fuente": {}, "encontrados": 0, "nuevos": 0}
        listas = []
        for nombre, buscar in FUENTES:
            try:
                registros = buscar(self.cliente, consulta, self.p.resultados_por_consulta,
                                   self.condiciones.fecha_limite)
            except ErrorServicio as e:
                # RNF-03: se continúa y la consulta se reintenta al final del ciclo.
                self.pendientes.append((nombre, buscar, consulta, resumen, str(e)))
                registros = []
            resumen["por_fuente"][nombre] = len(registros)
            self.por_fuente[nombre] = self.por_fuente.get(nombre, 0) + len(registros)
            listas.append(aplicar_filtros(registros, self.condiciones))
        encontrados = fusionar_por_turnos(listas, max(1, sum(len(lista) for lista in listas)))
        resumen["encontrados"] = len(encontrados)
        resumen["nuevos"] = self._agregar(encontrados, consulta, numero)
        return resumen

    def _reintentar_pendientes(self, numero: int) -> int:
        """Vuelve a consultar las fuentes que fallaron en este ciclo. Entretanto pasaron unos
        minutos (el juicio de pertinencia), que suelen bastar para que se levante un bloqueo
        pasajero (429). Si vuelve a fallar, la búsqueda queda incompleta. Devuelve cuántos
        estudios nuevos se agregaron."""
        pendientes, self.pendientes = self.pendientes, []
        agregados = 0
        for nombre, buscar, consulta, resumen, _ in pendientes:
            try:
                registros = buscar(self.cliente, consulta, self.p.resultados_por_consulta,
                                   self.condiciones.fecha_limite)
            except ErrorServicio as e:
                self.errores.append(f"{e} (consulta: {consulta})")
                self.progreso(f"  {nombre} volvió a fallar en «{consulta}»: búsqueda incompleta")
                continue
            self.progreso(f"  {nombre} respondió al reintentar «{consulta}»")
            resumen["por_fuente"][nombre] = len(registros)
            resumen.setdefault("fuentes_reintentadas", []).append(nombre)
            self.por_fuente[nombre] = self.por_fuente.get(nombre, 0) + len(registros)
            filtrados = aplicar_filtros(registros, self.condiciones)
            nuevos = self._agregar(fusionar_por_turnos([filtrados], max(1, len(filtrados))),
                                   consulta, numero)
            resumen["nuevos"] += nuevos
            resumen["encontrados"] = sum(1 for c in self.candidatos if consulta in c.consultas)
            agregados += nuevos
        return agregados

    def _agregar(self, encontrados: list[RegistroBibliografico], consulta: str, numero: int) -> int:
        """Suma a los candidatos los estudios que aún no estaban. Devuelve cuántos agregó."""
        nuevos = 0
        for registro in encontrados:
            posicion = self.indice.buscar(registro)
            if posicion is not None:
                candidato = self.candidatos[posicion]
                if consulta not in candidato.consultas:
                    candidato.consultas.append(consulta)
                if preferencia(registro) > preferencia(candidato.registro):
                    # Mejor versión del mismo estudio: se conserva el juicio que ya tenía.
                    candidato.registro = combinar(registro, candidato.registro)
                    self.indice.agregar(registro, posicion)
                else:
                    candidato.registro = combinar(candidato.registro, registro)
                continue
            if len(self.candidatos) >= self.p.max_candidatos:
                self.tope_alcanzado = True
                continue
            self.indice.agregar(registro, len(self.candidatos))
            self.candidatos.append(Candidato(registro, orden=len(self.candidatos), ciclo=numero,
                                             consultas=[consulta]))
            nuevos += 1
        return nuevos

    # ------------------------------------------------------------------ observar
    def _observar(self, numero: int) -> None:
        """Juzga los estudios aún sin juicio, en orden aleatorio y por lotes."""
        pendientes = [c for c in self.candidatos if c.puntaje is None]
        self.azar.shuffle(pendientes)
        for inicio in range(0, len(pendientes), self.p.lote_juicio):
            self._juzgar(pendientes[inicio:inicio + self.p.lote_juicio], numero,
                         lote=inicio // self.p.lote_juicio + 1)

    def _juzgar(self, estudios: list[Candidato], numero: int, lote: int) -> None:
        """Pide al LLM el puntaje de un lote. Si deja estudios sin juzgar, los pide una vez más."""
        faltan = dict(enumerate(estudios, start=1))
        for intento in (1, 2):
            mensajes = [{"role": "system", "content": instrucciones.SISTEMA_JUICIO},
                        {"role": "user", "content": instrucciones.mensaje_juicio(
                            self.pregunta, [(i, c.registro) for i, c in faltan.items()],
                            self.p.max_caracteres_resumen)}]
            juicios, respuesta = self.llm.completar_json(
                mensajes, validar=lambda datos, ids=frozenset(faltan): validar_juicios(datos, ids),
                etiqueta=self._etiqueta("juicio", numero, lote=lote, intento=intento))
            self._contabilizar(respuesta)
            for i, (puntaje, motivo) in juicios.items():
                candidato = faltan.pop(i)
                candidato.puntaje, candidato.motivo = puntaje, motivo
            if not faltan:
                return
        raise ErrorFormatoLLM(f"el modelo no juzgó {len(faltan)} de los {len(estudios)} "
                              "estudios de un lote")

    def _resumir_ciclo(self, ciclo: dict) -> None:
        """Agrega al ciclo cuántos estudios nuevos y pertinentes trajo cada consulta."""
        numero = ciclo["numero"]
        del_ciclo = [c for c in self.candidatos if c.ciclo == numero]
        for registro in ciclo["consultas"]:
            registro["pertinentes"] = sum(1 for c in del_ciclo if c.consultas[0] == registro["consulta"]
                                          and self._es_pertinente(c))
        ciclo["candidatos_nuevos"] = len(del_ciclo)
        ciclo["pertinentes_nuevos"] = sum(1 for c in del_ciclo if self._es_pertinente(c))

    # ------------------------------------------------------------------ resultado
    def _es_pertinente(self, candidato: Candidato) -> bool:
        return candidato.puntaje is not None and candidato.puntaje >= self.p.umbral_pertinencia

    @staticmethod
    def _clave_ranking(candidato: Candidato) -> tuple:
        """Primero el mayor puntaje; a igual puntaje, el estudio que encontraron más
        consultas distintas y, luego, el que apareció antes. Los no juzgados van al final."""
        puntaje = candidato.puntaje if candidato.puntaje is not None else -1
        return (-puntaje, -len(candidato.consultas), candidato.orden)

    @staticmethod
    def _titulo_corto(candidato: Candidato) -> str:
        titulo = instrucciones.recortar(candidato.registro.titulo, 150)
        return f"{titulo} ({candidato.registro.anio})" if candidato.registro.anio else titulo

    def _contabilizar(self, respuesta) -> None:
        self.uso.sumar(respuesta.uso)
        if respuesta.modelo:
            self.modelos.add(respuesta.modelo)
        if respuesta.huella:
            self.huellas.add(respuesta.huella)

    def _etiqueta(self, etapa: str, ciclo: int, **otros) -> dict:
        return {"ejecucion": self.id_ejecucion, "metodo": "agente", "etapa": etapa,
                "ciclo": ciclo, **otros}

    def _resultado(self, parada: str, fecha: str, duracion: float) -> ResultadoBusqueda:
        ranking = sorted(self.candidatos, key=self._clave_ranking)
        k = self.condiciones.k
        candidatos = [{
            "posicion": posicion, "titulo": c.registro.titulo, "doi": c.registro.doi,
            "anio": c.registro.anio, "primer_autor": (c.registro.autores or [""])[0],
            "fuente": c.registro.fuente, "puntaje": c.puntaje,
            "pertinente": self._es_pertinente(c), "motivo": c.motivo, "ciclo": c.ciclo,
            "consultas": c.consultas,
        } for posicion, c in enumerate(ranking, start=1)]
        detalle = {
            "llm": self.llm.descripcion(),
            "modelos_respuesta": sorted(self.modelos),  # versión informada por el proveedor
            "huellas_sistema": sorted(self.huellas),
            "parametros": asdict(self.p),
            "semilla": self.semilla,
            "id_ejecucion": self.id_ejecucion,
            "criterio_parada": parada,
            "ciclos": self.ciclos,
            "total_candidatos": len(self.candidatos),
            "total_juzgados": sum(1 for c in self.candidatos if c.puntaje is not None),
            "total_pertinentes": sum(1 for c in self.candidatos if self._es_pertinente(c)),
            "uso_llm": self.uso.a_dict(),
            "duracion_seg": round(duracion, 1),
            "candidatos": candidatos,  # todos, en el orden final; los k primeros son el resultado
        }
        return ResultadoBusqueda(
            metodo="agente", pregunta=self.pregunta,
            consultas=[c["consulta"] for ciclo in self.ciclos for c in ciclo["consultas"]],
            registros=[c.registro for c in ranking[:k]], k=k,
            fecha_limite=self.condiciones.fecha_limite or "", por_fuente=self.por_fuente,
            errores=self.errores, fecha_ejecucion=fecha, detalle=detalle)
