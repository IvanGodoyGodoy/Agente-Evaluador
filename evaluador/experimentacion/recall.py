"""Medición del recall@k de una búsqueda sobre las revisiones publicadas (parte de RF-16).

Para cada revisión se ejecuta la búsqueda con su pregunta, su fecha de búsqueda como
fecha límite y su propio DOI excluido, y se compara el resultado con sus estudios
incluidos. Los dos métodos de la hipótesis, la búsqueda por palabras clave (C) y el
agente (X), se miden exactamente con el mismo procedimiento (RF-09).
"""

import statistics
from dataclasses import asdict, dataclass, field
from typing import Callable

from evaluador.busqueda.agente import buscar_con_agente
from evaluador.busqueda.condiciones import CondicionesBusqueda
from evaluador.busqueda.por_palabras_clave import buscar_por_palabras_clave
from evaluador.metricas.desempeno import ResultadoRecall, calcular_recall, coincidencia
from evaluador.modelos import (EstudioIncluido, RegistroBibliografico, ResultadoBusqueda,
                               RevisionPublicada)
from evaluador.servicios.cliente_http import ClienteHTTP

FuncionBusqueda = Callable[..., ResultadoBusqueda]

METODOS: dict[str, FuncionBusqueda] = {
    "palabras_clave": buscar_por_palabras_clave,  # C: búsqueda de referencia (RF-08)
    "agente": buscar_con_agente,                  # X: búsqueda iterativa ReAct (RF-07)
}


@dataclass
class UbicacionFaltante:
    """Dónde quedó un estudio incluido que no llegó a los k primeros resultados del agente."""

    estudio: EstudioIncluido
    posicion: int | None = None  # posición en el orden completo; None si ninguna consulta lo trajo
    puntaje: int | None = None   # juicio de pertinencia del LLM (0 a 3)

    def descripcion(self) -> str:
        if self.posicion is None:
            return "no lo trajo ninguna consulta"
        juicio = "sin juicio" if self.puntaje is None else f"puntaje {self.puntaje}"
        return f"lo encontró, pero quedó en la posición {self.posicion} ({juicio})"


def ubicar_faltantes(candidatos: list[dict],
                     no_encontrados: list[EstudioIncluido]) -> list[UbicacionFaltante]:
    """Busca cada estudio no encontrado entre todos los que juzgó el agente, no solo los k
    primeros. Así se distingue una falla de las consultas (ninguna lo trajo) de una falla
    del juicio o del orden (lo encontró, pero quedó después del puesto k)."""
    registros = [RegistroBibliografico(c.get("fuente", ""), c.get("titulo", ""),
                                       [c["primer_autor"]] if c.get("primer_autor") else [],
                                       c.get("anio"), doi=c.get("doi") or "")
                 for c in candidatos]
    ubicaciones = []
    for estudio in no_encontrados:
        hallado = next((c for c, r in zip(candidatos, registros) if coincidencia(estudio, r)), None)
        ubicaciones.append(UbicacionFaltante(estudio, hallado and hallado.get("posicion"),
                                             hallado and hallado.get("puntaje")))
    return ubicaciones


@dataclass
class MedicionRevision:
    revision: RevisionPublicada
    busqueda: ResultadoBusqueda
    recall: ResultadoRecall
    repeticion: int = 1
    faltantes: list[UbicacionFaltante] = field(default_factory=list)  # solo con el agente

    @property
    def recall_candidatos(self) -> float | None:
        """Proporción de los incluidos que el agente encontró en alguna consulta, aunque hayan
        quedado después del puesto k. None en la búsqueda C, que no juzga ni ordena."""
        if "candidatos" not in self.busqueda.detalle or not self.recall.total_referencia:
            return None
        ubicados = sum(1 for f in self.faltantes if f.posicion is not None)
        return (len(self.recall.encontrados) + ubicados) / self.recall.total_referencia

    def a_dict(self) -> dict:
        return {"revision": asdict(self.revision), "repeticion": self.repeticion,
                "busqueda": self.busqueda.a_dict(), "recall": self.recall.a_dict(),
                "recall_candidatos": self.recall_candidatos,
                "faltantes": [asdict(f) for f in self.faltantes]}


def condiciones_para(revision: RevisionPublicada, k: int) -> CondicionesBusqueda:
    """Mismas condiciones para cualquier método: fecha límite, k y la revisión excluida (RF-09)."""
    excluir = frozenset({revision.doi_revision}) if revision.doi_revision else frozenset()
    return CondicionesBusqueda(k=k, fecha_limite=revision.fecha_limite or None,
                               excluir_dois=excluir)


def medir_revision(revision: RevisionPublicada, k: int = 100, metodo: str = "palabras_clave",
                   cliente: ClienteHTTP | None = None, buscar: FuncionBusqueda | None = None,
                   repeticion: int = 1, **opciones) -> MedicionRevision:
    """Ejecuta la búsqueda y calcula su recall@k. `opciones` se entregan a la búsqueda
    (en el agente: el LLM, la semilla y la función que informa el avance)."""
    buscar = buscar or METODOS[metodo]
    busqueda = buscar(revision.pregunta, condiciones_para(revision, k), cliente, **opciones)
    recall = calcular_recall(busqueda.registros, revision.incluidos, k)
    faltantes = (ubicar_faltantes(busqueda.detalle["candidatos"], recall.no_encontrados)
                 if "candidatos" in busqueda.detalle else [])
    return MedicionRevision(revision, busqueda, recall, repeticion, faltantes)


def recall_por_revision(mediciones: list[MedicionRevision]) -> dict[str, float | None]:
    """Valor de cada revisión para el análisis: la mediana del recall@k de sus ejecuciones
    completas (con el agente hay una por repetición; con C, una sola). None si ninguna
    ejecución de la revisión se completó."""
    valores: dict[str, list[float]] = {}
    for m in mediciones:
        lista = valores.setdefault(m.revision.id, [])
        if m.busqueda.completa and m.recall.recall is not None:
            lista.append(m.recall.recall)
    return {revision: statistics.median(lista) if lista else None
            for revision, lista in valores.items()}


def mediana_recall(mediciones: list[MedicionRevision]) -> float | None:
    """Mediana, entre revisiones, del valor de cada revisión (solo ejecuciones completas)."""
    valores = [v for v in recall_por_revision(mediciones).values() if v is not None]
    return statistics.median(valores) if valores else None
