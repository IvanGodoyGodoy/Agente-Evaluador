"""Carga del conjunto de evaluación de la hipótesis (D): revisiones publicadas y sus estudios incluidos.

Se leen dos archivos CSV:

  revisiones.csv  ->  id, pregunta, fecha_limite, doi_revision, titulo_revision
  incluidos.csv   ->  revision, titulo, doi, anio, primer_autor

La columna `revision` de incluidos.csv corresponde al `id` de revisiones.csv.
Los archivos pueden guardarse desde Excel: se aceptan la coma o el punto y coma
como separador, la codificación UTF-8 (con o sin BOM) o la de Windows, y fechas
escritas como 2020-12-31, 31-12-2020, 31/12/2020, 2020-12 o 12/2020.
"""

import calendar
import csv
import io
import re
import unicodedata
from datetime import date
from pathlib import Path

from evaluador.modelos import EstudioIncluido, RevisionPublicada
from evaluador.verificacion.comparador import normalizar, normalizar_doi

COLUMNAS_REVISIONES = ("id", "pregunta", "fecha_limite", "doi_revision", "titulo_revision")
OBLIGATORIAS_REVISIONES = ("id", "pregunta", "fecha_limite")
COLUMNAS_INCLUIDOS = ("revision", "titulo", "doi", "anio", "primer_autor")
OBLIGATORIAS_INCLUIDOS = ("revision",)
ALIAS = {"ano": "anio", "year": "anio", "autor": "primer_autor", "id_revision": "revision"}


class ErrorConjunto(Exception):
    """Los CSV tienen errores; el mensaje los lista todos para corregirlos de una vez."""

    def __init__(self, errores: list[str]):
        self.errores = errores
        super().__init__("Se encontraron errores en el conjunto de referencia:\n  - "
                         + "\n  - ".join(errores))


# ---------------------------------------------------------------------- lectura de CSV
def _nombre_columna(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.strip().lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[\s\-]+", "_", texto)
    return ALIAS.get(texto, texto)


def _leer_texto(ruta: Path) -> str:
    datos = ruta.read_bytes()
    try:
        return datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        return datos.decode("cp1252")  # CSV guardado por Excel en Windows ("CSV delimitado")


def leer_csv(ruta: Path, columnas: tuple[str, ...], obligatorias: tuple[str, ...],
             errores: list[str]) -> list[tuple[int, dict[str, str]]]:
    """Devuelve las filas no vacías como (número de línea, {columna: valor})."""
    texto = _leer_texto(ruta)
    encabezado = texto.splitlines()[0] if texto.strip() else ""
    separador = max([",", ";", "\t"], key=encabezado.count)
    lector = csv.reader(io.StringIO(texto), delimiter=separador)
    try:
        nombres = [_nombre_columna(c) for c in next(lector)]
    except StopIteration:
        errores.append(f"{ruta.name}: el archivo está vacío")
        return []
    faltantes = [c for c in obligatorias if c not in nombres]
    if faltantes:
        errores.append(f"{ruta.name}: faltan las columnas {', '.join(faltantes)} "
                       f"(columnas esperadas: {', '.join(columnas)})")
        return []

    filas = []
    for valores in lector:
        if not any(v.strip() for v in valores):
            continue  # fila vacía (Excel suele dejar algunas al final)
        fila = {nombre: (valores[i].strip() if i < len(valores) else "")
                for i, nombre in enumerate(nombres)}
        filas.append((lector.line_num, fila))
    return filas


# ---------------------------------------------------------------------- valores
def normalizar_fecha(texto: str) -> tuple[str, str]:
    """Convierte la fecha a AAAA-MM-DD. Devuelve (fecha, advertencia).

    Si la revisión informa solo el mes, se usa el último día de ese mes;
    si informa solo el año, el 31 de diciembre. Lanza ValueError si no se reconoce.
    """
    t = texto.strip()
    formatos = [
        (r"(\d{4})-(\d{1,2})-(\d{1,2})", lambda m: (m[1], m[2], m[3])),
        (r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", lambda m: (m[3], m[2], m[1])),
    ]
    for patron, partes in formatos:
        m = re.fullmatch(patron, t)
        if m:
            anio, mes, dia = (int(x) for x in partes(m))
            return date(anio, mes, dia).isoformat(), ""
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", t) or re.fullmatch(r"(\d{1,2})[-/](\d{4})", t)
    if m:
        anio, mes = (int(m[1]), int(m[2])) if len(m[1]) == 4 else (int(m[2]), int(m[1]))
        ultimo = calendar.monthrange(anio, mes)[1]
        return date(anio, mes, ultimo).isoformat(), "solo mes y año: se usa el último día del mes"
    m = re.fullmatch(r"(\d{4})", t)
    if m:
        return date(int(m[1]), 12, 31).isoformat(), "solo el año: se usa el 31 de diciembre"
    raise ValueError(texto)


def _anio(texto: str) -> int | None:
    t = texto.strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{4})(\.0+)?", t)  # Excel a veces guarda 2018 como 2018.0
    if not m:
        raise ValueError(texto)
    return int(m[1])


# ---------------------------------------------------------------------- carga
def cargar_conjunto(ruta_revisiones: str | Path,
                    ruta_incluidos: str | Path) -> tuple[list[RevisionPublicada], list[str]]:
    """Lee y valida los dos CSV. Devuelve (revisiones, advertencias).

    Lanza ErrorConjunto con todos los errores encontrados, si los hay.
    """
    ruta_revisiones, ruta_incluidos = Path(ruta_revisiones), Path(ruta_incluidos)
    errores: list[str] = []
    advertencias: list[str] = []

    revisiones: dict[str, RevisionPublicada] = {}
    for linea, fila in leer_csv(ruta_revisiones, COLUMNAS_REVISIONES, OBLIGATORIAS_REVISIONES,
                                errores):
        donde = f"{ruta_revisiones.name}, fila {linea}"
        id_ = fila.get("id", "")
        if not id_:
            errores.append(f"{donde}: falta el id")
            continue
        if id_ in revisiones:
            errores.append(f"{donde}: el id {id_} está repetido")
            continue
        if not fila.get("pregunta"):
            errores.append(f"{donde}: falta la pregunta de investigación")
        try:
            fecha, aviso = normalizar_fecha(fila.get("fecha_limite", ""))
            if aviso:
                advertencias.append(f"{donde} ({id_}): {aviso} ({fecha})")
        except ValueError:
            errores.append(f"{donde}: fecha_limite no válida: «{fila.get('fecha_limite', '')}» "
                           "(usa, por ejemplo, 2020-12-31)")
            fecha = ""
        revisiones[id_] = RevisionPublicada(
            id=id_, pregunta=fila.get("pregunta", ""), fecha_limite=fecha,
            doi_revision=normalizar_doi(fila.get("doi_revision", "")),
            titulo_revision=fila.get("titulo_revision", ""))

    for linea, fila in leer_csv(ruta_incluidos, COLUMNAS_INCLUIDOS, OBLIGATORIAS_INCLUIDOS,
                                errores):
        donde = f"{ruta_incluidos.name}, fila {linea}"
        revision = revisiones.get(fila.get("revision", ""))
        if revision is None:
            errores.append(f"{donde}: la revisión «{fila.get('revision', '')}» "
                           f"no está en {ruta_revisiones.name}")
            continue
        titulo, doi = fila.get("titulo", ""), normalizar_doi(fila.get("doi", ""))
        if not titulo and not doi:
            errores.append(f"{donde}: el estudio no tiene título ni DOI")
            continue
        try:
            anio = _anio(fila.get("anio", ""))
        except ValueError:
            errores.append(f"{donde}: año no válido: «{fila.get('anio', '')}»")
            anio = None
        estudio = EstudioIncluido(titulo=titulo, doi=doi, anio=anio,
                                  primer_autor=fila.get("primer_autor", ""), fila=linea)
        repetido = next((e for e in revision.incluidos
                         if (doi and e.doi == doi)
                         or (titulo and normalizar(e.titulo) == normalizar(titulo))), None)
        if repetido:
            errores.append(f"{donde}: repite el estudio de la fila {repetido.fila} "
                           f"en la revisión {revision.id}")
            continue
        if anio and revision.fecha_limite and anio > int(revision.fecha_limite[:4]):
            advertencias.append(f"{donde}: el estudio es de {anio}, posterior a la fecha "
                                f"de búsqueda de {revision.id} ({revision.fecha_limite}). "
                                "Las búsquedas descartan lo publicado después de esa fecha, "
                                "así que este estudio no podrá encontrarse: revisa el año o la fecha")
        revision.incluidos.append(estudio)

    for revision in revisiones.values():
        if not revision.incluidos:
            errores.append(f"La revisión {revision.id} no tiene estudios en {ruta_incluidos.name}")
    if not revisiones and not errores:
        errores.append(f"{ruta_revisiones.name} no tiene revisiones")
    if errores:
        raise ErrorConjunto(errores)
    return list(revisiones.values()), advertencias
