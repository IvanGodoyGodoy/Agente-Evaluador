"""Consultas a la API de OpenAlex: verificación por DOI o título y, más adelante,
búsqueda de estudios para el agente.

Desde febrero de 2026 OpenAlex pide una clave de API (gratuita). Las consultas
por DOI o por ID no consumen la cuota diaria; las búsquedas sí (RNF-04).
"""

from evaluador import config
from evaluador.modelos import RegistroBibliografico
from evaluador.servicios.cliente_http import ClienteHTTP

URL_BASE = "https://api.openalex.org/works"


def _params_base() -> dict:
    params = {}
    if config.OPENALEX_API_KEY:
        params["api_key"] = config.OPENALEX_API_KEY
    if config.CORREO_CONTACTO:
        params["mailto"] = config.CORREO_CONTACTO
    return params


def buscar_por_doi(cliente: ClienteHTTP, doi: str) -> RegistroBibliografico | None:
    datos = cliente.get_json("openalex", f"{URL_BASE}/https://doi.org/{doi}", _params_base())
    return _a_registro(datos) if datos else None


def buscar_por_titulo(cliente: ClienteHTTP, titulo: str, max_resultados: int = 5
                      ) -> list[RegistroBibliografico]:
    params = _params_base() | {"search": titulo, "per_page": max_resultados}
    datos = cliente.get_json("openalex", URL_BASE, params)
    if not datos:
        return []
    return [_a_registro(w) for w in datos.get("results", [])]


def _a_registro(w: dict) -> RegistroBibliografico:
    doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
    autores = [a["author"]["display_name"] for a in w.get("authorships", [])
               if a.get("author", {}).get("display_name")]
    return RegistroBibliografico(
        fuente="openalex", titulo=w.get("display_name") or w.get("title") or "",
        autores=autores, anio=w.get("publication_year"), doi=doi,
        identificador=w.get("id", ""),
    )
