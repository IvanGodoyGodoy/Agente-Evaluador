"""Consultas a la API de Semantic Scholar: verificación por título y búsqueda de estudios."""

from evaluador import config
from evaluador.modelos import RegistroBibliografico
from evaluador.servicios.cliente_http import ClienteHTTP

URL_MATCH = "https://api.semanticscholar.org/graph/v1/paper/search/match"
URL_BUSQUEDA = "https://api.semanticscholar.org/graph/v1/paper/search"
CAMPOS = "title,year,authors,externalIds"
CAMPOS_BUSQUEDA = "title,year,authors,externalIds,publicationDate,abstract"
MAXIMO_POR_CONSULTA = 100  # límite de la API de búsqueda por relevancia


def _headers() -> dict | None:
    if config.SEMANTIC_SCHOLAR_API_KEY:
        return {"x-api-key": config.SEMANTIC_SCHOLAR_API_KEY}
    return None


def buscar_por_titulo(cliente: ClienteHTTP, titulo: str) -> list[RegistroBibliografico]:
    """Devuelve el artículo que mejor coincide con el título (0 o 1 resultados)."""
    datos = cliente.get_json("semantic_scholar", URL_MATCH,
                             {"query": titulo, "fields": CAMPOS}, headers=_headers())
    if not datos:
        return []
    return [_a_registro(p) for p in datos.get("data", [])]


def buscar_trabajos(cliente: ClienteHTTP, consulta: str, cantidad: int,
                    fecha_limite: str | None = None) -> list[RegistroBibliografico]:
    """Búsqueda de estudios ordenada por relevancia (RF-07, RF-08).

    La API no admite operadores y no encuentra términos con guion, por eso los guiones
    se reemplazan por espacios. La fecha límite se aplica por año ("-AAAA" = hasta ese
    año inclusive); el filtro por fecha exacta se completa en el módulo de búsqueda.
    """
    params = {"query": consulta.replace("-", " "), "fields": CAMPOS_BUSQUEDA,
              "limit": min(cantidad, MAXIMO_POR_CONSULTA)}
    if fecha_limite:
        params["year"] = f"-{fecha_limite[:4]}"
    datos = cliente.get_json("semantic_scholar", URL_BUSQUEDA, params, headers=_headers())
    return [_a_registro(p) for p in (datos or {}).get("data", [])]


def _a_registro(p: dict) -> RegistroBibliografico:
    ids = p.get("externalIds") or {}
    return RegistroBibliografico(
        fuente="semantic_scholar", titulo=p.get("title") or "",
        autores=[a.get("name", "") for a in p.get("authors") or []],
        anio=p.get("year"), doi=(ids.get("DOI") or "").lower(),
        identificador=p.get("paperId", ""), fecha_publicacion=p.get("publicationDate") or "",
        resumen=p.get("abstract") or "",  # algunas editoriales no permiten entregarlo
    )
