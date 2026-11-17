"""Medición del recall@k de una búsqueda sobre las revisiones publicadas (parte de RF-16).

Para cada revisión se ejecuta la búsqueda con su pregunta, su fecha de búsqueda como
fecha límite y su propio DOI excluido, y se compara el resultado con sus estudios
incluidos. Por ahora el único método es la búsqueda por palabras clave (C); el agente
(X) se agregará a METODOS para medirse exactamente con el mismo procedimiento.
"""

import statistics
from dataclasses import asdict, dataclass
from typing import Callable

from evaluador.busqueda.condiciones import CondicionesBusqueda
from evaluador.busqueda.por_palabras_clave import buscar_por_palabras_clave
from evaluador.metricas.desempeno import ResultadoRecall, calcular_recall
from evaluador.modelos import ResultadoBusqueda, RevisionPublicada
from evaluador.servicios.cliente_http import ClienteHTTP

FuncionBusqueda = Callable[[str, CondicionesBusqueda, ClienteHTTP | None], ResultadoBusqueda]

METODOS: dict[str, FuncionBusqueda] = {
    "palabras_clave": buscar_por_palabras_clave,
}


@dataclass
class MedicionRevision:
    revision: RevisionPublicada
    busqueda: ResultadoBusqueda
    recall: ResultadoRecall

    def a_dict(self) -> dict:
        return {"revision": asdict(self.revision), "busqueda": self.busqueda.a_dict(),
                "recall": self.recall.a_dict()}


def condiciones_para(revision: RevisionPublicada, k: int) -> CondicionesBusqueda:
    """Mismas condiciones para cualquier método: fecha límite, k y la revisión excluida (RF-09)."""
    excluir = frozenset({revision.doi_revision}) if revision.doi_revision else frozenset()
    return CondicionesBusqueda(k=k, fecha_limite=revision.fecha_limite or None,
                               excluir_dois=excluir)


def medir_revision(revision: RevisionPublicada, k: int = 100, metodo: str = "palabras_clave",
                   cliente: ClienteHTTP | None = None,
                   buscar: FuncionBusqueda | None = None) -> MedicionRevision:
    buscar = buscar or METODOS[metodo]
    busqueda = buscar(revision.pregunta, condiciones_para(revision, k), cliente)
    return MedicionRevision(revision, busqueda,
                            calcular_recall(busqueda.registros, revision.incluidos, k))


def mediana_recall(mediciones: list[MedicionRevision]) -> float | None:
    """Mediana del recall@k, considerando solo las búsquedas completas (sin fallas de fuentes)."""
    valores = [m.recall.recall for m in mediciones
               if m.busqueda.completa and m.recall.recall is not None]
    return statistics.median(valores) if valores else None
