"""Comparación determinista de metadatos entre una referencia y un registro.

Aquí no interviene ningún LLM (RNF-01): todo son reglas programadas.
"""

import re
import unicodedata

from rapidfuzz import fuzz

from evaluador import config
from evaluador.modelos import Referencia, RegistroBibliografico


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
    """'PAGE, M. J.' -> 'page'; 'Matthew J. Page' -> 'page'."""
    nombre = nombre.strip()
    if "," in nombre:
        nombre = nombre.split(",")[0]
    else:
        partes = nombre.split()
        nombre = partes[-1] if partes else ""
    return normalizar(nombre)


def primer_autor_coincide(ref: Referencia, reg: RegistroBibliografico) -> bool:
    if not ref.autores or not reg.autores:
        return True  # sin datos para comparar: no se marca como error
    buscado = apellido(ref.autores[0])
    # El apellido puede ser compuesto o venir en otro orden: se busca entre las palabras.
    palabras_registro = set(normalizar(reg.autores[0]).split())
    return buscado in palabras_registro or buscado == apellido(reg.autores[0])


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
