"""Consultas a la API de Semantic Scholar: verificación por título."""

from evaluador import config
from evaluador.modelos import RegistroBibliografico
from evaluador.servicios.cliente_http import ClienteHTTP

URL_MATCH = "https://api.semanticscholar.org/graph/v1/paper/search/match"
CAMPOS = "title,year,authors,externalIds"


def buscar_por_titulo(cliente: ClienteHTTP, titulo: str) -> list[RegistroBibliografico]:
    """Devuelve el artículo que mejor coincide con el título (0 o 1 resultados)."""
    headers = {"x-api-key": config.SEMANTIC_SCHOLAR_API_KEY} if config.SEMANTIC_SCHOLAR_API_KEY else None
    datos = cliente.get_json("semantic_scholar", URL_MATCH,
                             {"query": titulo, "fields": CAMPOS}, headers=headers)
    if not datos:
        return []
    return [_a_registro(p) for p in datos.get("data", [])]


def _a_registro(p: dict) -> RegistroBibliografico:
    ids = p.get("externalIds") or {}
    return RegistroBibliografico(
        fuente="semantic_scholar", titulo=p.get("title") or "",
        autores=[a.get("name", "") for a in p.get("authors", [])],
        anio=p.get("year"), doi=(ids.get("DOI") or "").lower(),
        identificador=p.get("paperId", ""),
    )
