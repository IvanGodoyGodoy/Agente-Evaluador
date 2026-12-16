"""Módulo 4: métricas de desempeño de la búsqueda (RF-10).

- recall@k: proporción de los estudios de referencia que aparecen entre los k primeros
  resultados de una búsqueda. En el experimento, los estudios de referencia son los
  incluidos en una revisión publicada.
- Estudios no incluidos: resultados que no están entre los de referencia, por ejemplo para
  revisar a mano los estudios pertinentes que una revisión publicada pudo omitir.

La completitud de un trabajo (RF-11) está en completitud.py y usa esta misma regla de
coincidencia.

Un resultado corresponde a un estudio de referencia si tienen el mismo DOI o si sus
títulos coinciden, con las mismas reglas de la verificación (sin LLM).
"""

from dataclasses import asdict, dataclass, field

from evaluador.busqueda.condiciones import es_preprint
from evaluador.modelos import EstudioIncluido, Referencia, RegistroBibliografico
from evaluador.verificacion.comparador import (coincidencia_titulo, comparar_anio,
                                               corroboran_autor_y_anio, normalizar_doi)

POR_DOI = "doi"
POR_TITULO = "titulo"
POR_TITULO_PARCIAL = "titulo_parcial"  # título sin subtítulo, con primer autor y año iguales


def _como_referencia(estudio: EstudioIncluido) -> Referencia:
    return Referencia(texto_original=estudio.titulo or estudio.doi, titulo=estudio.titulo,
                      autores=[estudio.primer_autor] if estudio.primer_autor else [],
                      anio=estudio.anio, doi=estudio.doi)


def coincidencia(estudio: EstudioIncluido, registro: RegistroBibliografico) -> str:
    """Devuelve el criterio con que el registro corresponde al estudio, o '' si no corresponde."""
    if estudio.doi and registro.doi and normalizar_doi(estudio.doi) == normalizar_doi(registro.doi):
        return POR_DOI
    if not estudio.titulo or not registro.titulo:
        return ""
    tipo = coincidencia_titulo(estudio.titulo, registro.titulo)
    if tipo == "completa":
        # Con el mismo título se descarta solo un año claramente distinto, como el protocolo
        # de un ensayo y su artículo de resultados. Un preprint puede ser anterior al
        # artículo publicado, así que en ese caso no se exige el año.
        if (estudio.anio is None or es_preprint(registro)
                or comparar_anio(estudio.anio, registro) != "distinto"):
            return POR_TITULO
        return ""
    if tipo == "parcial" and corroboran_autor_y_anio(_como_referencia(estudio), registro):
        return POR_TITULO_PARCIAL
    return ""


@dataclass
class Coincidencia:
    estudio: EstudioIncluido
    posicion: int                    # 1 = primer resultado de la búsqueda
    registro: RegistroBibliografico
    criterio: str                    # "doi", "titulo" o "titulo_parcial"


@dataclass
class ResultadoRecall:
    k: int
    total_referencia: int
    encontrados: list[Coincidencia] = field(default_factory=list)
    no_encontrados: list[EstudioIncluido] = field(default_factory=list)

    @property
    def recall(self) -> float | None:
        """None si no hay estudios de referencia (el recall no está definido)."""
        if not self.total_referencia:
            return None
        return len(self.encontrados) / self.total_referencia

    def a_dict(self) -> dict:
        datos = asdict(self)
        datos["recall"] = self.recall
        return datos


def emparejar(registros: list[RegistroBibliografico], estudios: list[EstudioIncluido],
              k: int) -> list[Coincidencia]:
    """Empareja los k primeros resultados con los estudios de referencia, uno a uno.

    Se recorren los resultados en orden; cada uno se asigna a lo más a un estudio aún no
    encontrado, prefiriendo la coincidencia por DOI. Así un estudio que aparece dos
    veces (por ejemplo, como preprint y como artículo) se cuenta una sola vez.
    """
    if k < 1:
        raise ValueError("k debe ser al menos 1")
    pendientes = list(estudios)
    coincidencias: list[Coincidencia] = []
    for posicion, registro in enumerate(registros[:k], start=1):
        elegido = None
        for estudio in pendientes:
            criterio = coincidencia(estudio, registro)
            if criterio == POR_DOI:
                elegido = (estudio, criterio)
                break
            if criterio and elegido is None:
                elegido = (estudio, criterio)
        if elegido:
            estudio, criterio = elegido
            pendientes = [e for e in pendientes if e is not estudio]
            coincidencias.append(Coincidencia(estudio, posicion, registro, criterio))
    return coincidencias


def calcular_recall(registros: list[RegistroBibliografico], estudios: list[EstudioIncluido],
                    k: int) -> ResultadoRecall:
    """recall@k de una búsqueda respecto de un conjunto de estudios de referencia (RF-10)."""
    coincidencias = emparejar(registros, estudios, k)
    no_encontrados = [e for e in estudios if not any(e is c.estudio for c in coincidencias)]
    return ResultadoRecall(k=k, total_referencia=len(estudios),
                           encontrados=coincidencias, no_encontrados=no_encontrados)


def estudios_no_incluidos(registros: list[RegistroBibliografico],
                          estudios: list[EstudioIncluido],
                          k: int) -> list[tuple[int, RegistroBibliografico]]:
    """Resultados (posición, registro) que no corresponden a ningún estudio de referencia."""
    usadas = {c.posicion for c in emparejar(registros, estudios, k)}
    return [(posicion, registro) for posicion, registro in enumerate(registros[:k], start=1)
            if posicion not in usadas]
