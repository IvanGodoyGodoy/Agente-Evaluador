"""Condiciones comunes a la búsqueda del agente (X) y a la búsqueda de referencia (C).

Ambas búsquedas usan estas mismas funciones para filtrar y ordenar sus resultados.
Así el código garantiza que la comparación de la hipótesis se hace en igualdad de
condiciones: mismas fuentes, misma fecha límite, mismo k y mismas exclusiones (RF-09).
"""

import re
from dataclasses import dataclass, field, replace
from datetime import date

from evaluador.modelos import RegistroBibliografico
from evaluador.servicios import openalex, semantic_scholar
from evaluador.verificacion.comparador import normalizar, normalizar_doi, similitud_titulo

# Mismas fuentes para ambas búsquedas, en el orden en que se intercalan sus resultados.
FUENTES = (
    ("openalex", openalex.buscar_trabajos),
    ("semantic_scholar", semantic_scholar.buscar_trabajos),
)

# Avisos editoriales que no son estudios: correcciones, fe de erratas y retractaciones.
# Se reconocen por el tipo de documento (OpenAlex) o por el inicio del título.
TIPOS_EXCLUIDOS = {"erratum", "retraction", "paratext"}
AVISO_EDITORIAL = re.compile(
    r"^\W*(correction|corrigendum|erratum|errata|retraction(\s+note)?|expression\s+of\s+concern"
    r"|retracted(\s+article)?)\s*(:|-|to\b|for\b)",
    re.IGNORECASE,
)

# DOI de servidores de preprints: si hay dos versiones de un estudio, se prefiere la publicada.
PREPRINT_DOI = re.compile(
    r"^(10\.2196/preprints\.|10\.1101/(\d{4}\.\d{2}\.\d{2}\.)?\d+$|10\.21203/rs\.|10\.48550/arxiv\."
    r"|10\.\d+/osf\.io/|10\.20944/preprints|10\.2139/ssrn\.|10\.22541/au\.)"
)

SIMILITUD_DUPLICADO = 95        # títulos casi idénticos = mismo estudio
PALABRAS_MINIMAS_DUPLICADO = 4  # con menos palabras se exige el título exacto


@dataclass(frozen=True)
class CondicionesBusqueda:
    k: int = 100                       # cantidad máxima de estudios del resultado
    fecha_limite: str | None = None    # "AAAA-MM-DD": solo estudios publicados hasta esa fecha
    excluir_dois: frozenset[str] = field(default_factory=frozenset)  # p. ej., la propia revisión

    def __post_init__(self):
        if self.k < 1:
            raise ValueError("k debe ser al menos 1")
        if self.fecha_limite:
            date.fromisoformat(self.fecha_limite)  # error si el formato no es AAAA-MM-DD


# ---------------------------------------------------------------------- filtros
def es_aviso_editorial(registro: RegistroBibliografico) -> bool:
    """True para correcciones, fe de erratas y retractaciones: no son estudios.

    'Correction: Effectiveness of...' es un aviso; 'Correction of refractive errors
    in children' es un estudio y no se excluye.
    """
    return registro.tipo in TIPOS_EXCLUIDOS or bool(AVISO_EDITORIAL.match(registro.titulo))


def _posterior_a(registro: RegistroBibliografico, limite: date) -> bool:
    """True si el estudio se publicó después de la fecha límite."""
    if registro.fecha_publicacion:
        try:
            return date.fromisoformat(registro.fecha_publicacion[:10]) > limite
        except ValueError:
            pass
    # Sin fecha exacta: solo se descarta si el año es posterior al año límite.
    return registro.anio is not None and registro.anio > limite.year


def aplicar_filtros(registros: list[RegistroBibliografico],
                    condiciones: CondicionesBusqueda) -> list[RegistroBibliografico]:
    """Quita los estudios sin título, los avisos editoriales, los DOI excluidos y los
    publicados después de la fecha límite."""
    excluidos = {normalizar_doi(d) for d in condiciones.excluir_dois}
    limite = date.fromisoformat(condiciones.fecha_limite) if condiciones.fecha_limite else None
    resultado = []
    for registro in registros:
        if not registro.titulo or es_aviso_editorial(registro):
            continue
        if registro.doi and normalizar_doi(registro.doi) in excluidos:
            continue
        if limite and _posterior_a(registro, limite):
            continue
        resultado.append(registro)
    return resultado


# ---------------------------------------------------------------------- duplicados
def es_preprint(registro: RegistroBibliografico) -> bool:
    return registro.tipo == "preprint" or bool(
        registro.doi and PREPRINT_DOI.match(normalizar_doi(registro.doi)))


def mismo_estudio(a: RegistroBibliografico, b: RegistroBibliografico) -> bool:
    """True si dos registros son el mismo estudio: mismo DOI o título casi idéntico.

    El título casi idéntico une las versiones de un mismo estudio con DOI distinto,
    como un preprint y su artículo publicado.
    """
    if a.doi and b.doi and normalizar_doi(a.doi) == normalizar_doi(b.doi):
        return True
    titulo_a, titulo_b = normalizar(a.titulo), normalizar(b.titulo)
    if titulo_a == titulo_b:
        return True
    if min(len(titulo_a.split()), len(titulo_b.split())) < PALABRAS_MINIMAS_DUPLICADO:
        return False
    return similitud_titulo(titulo_a, titulo_b) >= SIMILITUD_DUPLICADO


def preferencia(registro: RegistroBibliografico) -> tuple[bool, bool]:
    """Entre dos versiones del mismo estudio se prefiere la publicada y, luego, la que tiene DOI."""
    return (not es_preprint(registro), bool(registro.doi))


def combinar(conservado: RegistroBibliografico,
             descartado: RegistroBibliografico) -> RegistroBibliografico:
    """Versión que se conserva de un estudio repetido, con el resumen de la otra si le falta.

    Semantic Scholar no entrega el resumen de algunas editoriales y OpenAlex no siempre
    lo tiene: así el juicio de pertinencia del agente cuenta con él si alguna fuente lo trae.
    """
    if not conservado.resumen and descartado.resumen:
        return replace(conservado, resumen=descartado.resumen)
    return conservado


def fusionar_por_turnos(listas: list[list[RegistroBibliografico]],
                        k: int) -> list[RegistroBibliografico]:
    """Une listas ordenadas tomando un estudio de cada una por turno, sin duplicados.

    Con OpenAlex y Semantic Scholar: 1.º de OpenAlex, 1.º de Semantic Scholar, 2.º de
    OpenAlex, y así sucesivamente, hasta reunir k estudios. Si un estudio aparece dos
    veces, ocupa la posición de su primera aparición, pero se conserva la mejor versión
    (la publicada antes que el preprint, y la que tiene DOI antes que la que no lo tiene).
    """
    resultado: list[RegistroBibliografico] = []
    for posicion in range(max((len(lista) for lista in listas), default=0)):
        for lista in listas:
            if posicion >= len(lista):
                continue
            registro = lista[posicion]
            repetido = next((i for i, previo in enumerate(resultado)
                             if mismo_estudio(previo, registro)), None)
            if repetido is not None:
                previo = resultado[repetido]
                if preferencia(registro) > preferencia(previo):
                    resultado[repetido] = combinar(registro, previo)
                else:
                    resultado[repetido] = combinar(previo, registro)
                continue
            resultado.append(registro)
            if len(resultado) == k:
                return resultado
    return resultado
