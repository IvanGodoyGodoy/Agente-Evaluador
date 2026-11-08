"""Comparación determinista de metadatos entre una referencia y un registro.

Aquí no interviene ningún LLM (RNF-01): todo son reglas programadas.
"""

import re
import unicodedata

from rapidfuzz import fuzz

from evaluador import config
from evaluador.modelos import Referencia, RegistroBibliografico

# Iniciales del formato Vancouver ("MJ", "M.J.", "B"): mayúsculas, sin minúsculas.
INICIALES = re.compile(r"^(?:[A-Z]\.?-?){1,3}$")

# Partículas que se ignoran al comparar apellidos ("de la Fuente" -> "fuente").
PARTICULAS = {"de", "del", "la", "las", "los", "y", "e", "da", "das", "do", "dos",
              "di", "van", "von", "der", "den", "le"}


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni signos, espacios simples."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9 ]", " ", texto.lower())
    return re.sub(r"\s+", " ", texto).strip()


def normalizar_doi(doi: str) -> str:
    doi = doi.strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi)


def similitud_titulo(a: str, b: str) -> float:
    """Similitud de 0 a 100, tolerante a cambios de orden y mayúsculas."""
    return fuzz.token_sort_ratio(normalizar(a), normalizar(b))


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


def parece_otra_obra(ref: Referencia, reg: RegistroBibliografico) -> bool:
    """True si el registro parece ser otra obra: no coinciden ni el título ni el primer autor.

    Se exige que fallen ambos para no acusar sin evidencia: un título abreviado
    con el autor correcto sigue considerándose la misma obra.
    """
    if not ref.titulo or not ref.autores or not reg.autores:
        return False
    return (similitud_titulo(ref.titulo, reg.titulo) < config.UMBRAL_TITULO
            and not primer_autor_coincide(ref, reg))


def campos_distintos(ref: Referencia, reg: RegistroBibliografico) -> list[str]:
    """Lista de campos de la referencia que no coinciden con el registro."""
    distintos = []
    if ref.titulo and similitud_titulo(ref.titulo, reg.titulo) < config.UMBRAL_TITULO:
        distintos.append("titulo")
    if not primer_autor_coincide(ref, reg):
        distintos.append("autores")
    if ref.anio and reg.anio and abs(ref.anio - reg.anio) > config.TOLERANCIA_ANIO:
        distintos.append("anio")
    if ref.doi and reg.doi and normalizar_doi(ref.doi) != normalizar_doi(reg.doi):
        distintos.append("doi")
    return distintos
