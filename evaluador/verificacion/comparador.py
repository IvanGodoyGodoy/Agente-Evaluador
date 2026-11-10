"""Comparación determinista de metadatos entre una referencia y un registro.

Aquí no interviene ningún LLM (RNF-01): todo son reglas programadas.
"""

import re
import unicodedata

from rapidfuzz import fuzz

from evaluador import config
from evaluador.modelos import Referencia, RegistroBibliografico

# Observaciones: diferencias que no son errores, pero que el reporte informa.
TITULO_PARCIAL = "titulo_parcial"    # coincide solo el título principal (sin subtítulo)
ANIO_APROXIMADO = "anio_aproximado"  # el año difiere en 1 y la fuente no informa fechas precisas

# Iniciales del formato Vancouver ("MJ", "M.J.", "B"): mayúsculas, sin minúsculas.
INICIALES = re.compile(r"^(?:[A-Z]\.?-?){1,3}$")

# Partículas que se ignoran al comparar apellidos ("de la Fuente" -> "fuente").
PARTICULAS = {"de", "del", "la", "las", "los", "y", "e", "da", "das", "do", "dos",
              "di", "van", "von", "der", "den", "le"}

# Separadores de subtítulo: dos puntos, signo de interrogación o guion entre espacios.
SEPARADOR_SUBTITULO = re.compile(r"\s*:\s*|\?\s*|\s+[-–—]\s+")


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni signos, espacios simples."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9 ]", " ", texto.lower())
    return re.sub(r"\s+", " ", texto).strip()


def normalizar_doi(doi: str) -> str:
    doi = doi.strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi)


# ---------------------------------------------------------------------- títulos
def similitud_titulo(a: str, b: str) -> float:
    """Similitud de 0 a 100, tolerante a cambios de orden y mayúsculas."""
    return fuzz.token_sort_ratio(normalizar(a), normalizar(b))


def titulo_principal(titulo: str) -> str:
    """Título sin subtítulo: 'The PRISMA 2020 statement: an updated...' -> 'The PRISMA 2020 statement'."""
    return SEPARADOR_SUBTITULO.split(titulo.strip(), maxsplit=1)[0]


def coincidencia_titulo(citado: str, registrado: str) -> str:
    """Compara dos títulos y devuelve:

    'completa' -> los títulos completos coinciden (similitud >= umbral)
    'parcial'  -> solo coincide el título principal, por ejemplo porque se omitió el subtítulo
    ''         -> no coinciden
    """
    if similitud_titulo(citado, registrado) >= config.UMBRAL_TITULO:
        return "completa"
    principal_citado = titulo_principal(citado)
    if len(normalizar(principal_citado).split()) < config.PALABRAS_MINIMAS_TITULO_PRINCIPAL:
        return ""  # un título principal muy corto ("AMSTAR 2") no basta para identificar la obra
    if similitud_titulo(principal_citado, titulo_principal(registrado)) >= config.UMBRAL_TITULO:
        return "parcial"
    return ""


# ---------------------------------------------------------------------- autores
def apellido(nombre: str) -> str:
    """Extrae el apellido en los formatos más comunes:

    'PAGE, M. J.' (APA, ISO 690) -> 'page'
    'Page MJ'     (Vancouver)    -> 'page'
    'Matthew J. Page'            -> 'page'
    """
    nombre = nombre.strip()
    if "," in nombre:
        return normalizar(nombre.split(",")[0])
    partes = nombre.split()
    if len(partes) > 1 and INICIALES.match(partes[-1]):
        # Vancouver: el apellido (simple o compuesto) va antes de las iniciales.
        return normalizar(" ".join(partes[:-1]))
    return normalizar(partes[-1]) if partes else ""


def palabras_apellido(nombre: str) -> list[str]:
    """Palabras del apellido, sin partículas: 'DE LA FUENTE, J.' -> ['fuente']."""
    return [p for p in apellido(nombre).split() if p not in PARTICULAS]


def primer_autor_coincide(ref: Referencia, reg: RegistroBibliografico) -> bool:
    """True si todas las palabras del apellido citado aparecen en el primer autor registrado.

    Así se aceptan apellidos compuestos ('GONZÁLEZ PÉREZ, M.' frente a
    'María González Pérez') y apellidos con partículas ('DE LA FUENTE, J.').
    """
    if not ref.autores or not reg.autores:
        return True  # sin datos para comparar: no se marca como error
    citadas = palabras_apellido(ref.autores[0])
    if not citadas:
        return True
    registradas = set(normalizar(reg.autores[0]).split())
    return all(p in registradas for p in citadas)


# ---------------------------------------------------------------------- año
def comparar_anio(anio: int, reg: RegistroBibliografico) -> str:
    """Devuelve 'exacto', 'aproximado' (difiere en 1 año) o 'distinto'.

    Si la fuente informa las fechas en línea e impresa (CrossRef), solo se aceptan
    esos años. Si informa un solo año, se tolera una diferencia de un año.
    """
    if reg.anios_validos:
        return "exacto" if anio in reg.anios_validos else "distinto"
    if reg.anio is None:
        return "exacto"  # sin datos para comparar: no se marca como error
    diferencia = abs(anio - reg.anio)
    if diferencia == 0:
        return "exacto"
    return "aproximado" if diferencia <= config.TOLERANCIA_ANIO else "distinto"


# ---------------------------------------------------------------------- comparación
def comparar(ref: Referencia, reg: RegistroBibliografico) -> tuple[list[str], list[str]]:
    """Compara campo por campo. Devuelve (campos distintos, observaciones)."""
    distintos: list[str] = []
    observaciones: list[str] = []
    if ref.titulo:
        coincidencia = coincidencia_titulo(ref.titulo, reg.titulo)
        if not coincidencia:
            distintos.append("titulo")
        elif coincidencia == "parcial":
            observaciones.append(TITULO_PARCIAL)
    if not primer_autor_coincide(ref, reg):
        distintos.append("autores")
    if ref.anio:
        estado_anio = comparar_anio(ref.anio, reg)
        if estado_anio == "distinto":
            distintos.append("anio")
        elif estado_anio == "aproximado":
            observaciones.append(ANIO_APROXIMADO)
    if ref.doi and reg.doi and normalizar_doi(ref.doi) != normalizar_doi(reg.doi):
        distintos.append("doi")
    return distintos, observaciones


def campos_distintos(ref: Referencia, reg: RegistroBibliografico) -> list[str]:
    """Lista de campos de la referencia que no coinciden con el registro."""
    return comparar(ref, reg)[0]


def corroboran_autor_y_anio(ref: Referencia, reg: RegistroBibliografico) -> bool:
    """True si el primer autor y el año coinciden, con datos en ambos lados.

    Se exige para aceptar una coincidencia solo parcial del título al buscar por título.
    """
    if not ref.autores or not reg.autores or not ref.anio:
        return False
    if reg.anio is None and not reg.anios_validos:
        return False
    return primer_autor_coincide(ref, reg) and comparar_anio(ref.anio, reg) != "distinto"


def parece_otra_obra(ref: Referencia, reg: RegistroBibliografico) -> bool:
    """True si el registro parece ser otra obra: no coinciden ni el título ni el primer autor.

    Se exige que fallen ambos para no acusar sin evidencia: un título abreviado
    con el autor correcto sigue considerándose la misma obra.
    """
    if not ref.titulo or not ref.autores or not reg.autores:
        return False
    return (not coincidencia_titulo(ref.titulo, reg.titulo)
            and not primer_autor_coincide(ref, reg))
