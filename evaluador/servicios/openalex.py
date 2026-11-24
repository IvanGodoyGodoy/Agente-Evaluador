"""Consultas a la API de OpenAlex: verificación por DOI o título y búsqueda de estudios.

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


def buscar_por_titulo(cliente: ClienteHTTP, titulo: str,
                      max_resultados: int = config.CANDIDATOS_POR_TITULO
                      ) -> list[RegistroBibliografico]:
    params = _params_base() | {"search": titulo, "per_page": max_resultados}
    datos = cliente.get_json("openalex", URL_BASE, params)
    if not datos:
        return []
    return [_a_registro(w) for w in datos.get("results", [])]


def buscar_trabajos(cliente: ClienteHTTP, consulta: str, cantidad: int,
                    fecha_limite: str | None = None) -> list[RegistroBibliografico]:
    """Búsqueda de estudios ordenada por relevancia (RF-07, RF-08).

    OpenAlex combina las palabras de la consulta con AND y busca en título, resumen,
    texto completo y palabras clave. La fecha límite se aplica como filtro.
    """
    params = _params_base() | {"search": consulta, "per_page": cantidad}
    if fecha_limite:
        params["filter"] = f"to_publication_date:{fecha_limite}"
    datos = cliente.get_json("openalex", URL_BASE, params)
    return [_a_registro(w) for w in (datos or {}).get("results", [])]


def reconstruir_resumen(indice_invertido: dict | None) -> str:
    """OpenAlex entrega el resumen como índice invertido ({"palabra": [posiciones]}).

    {"Mindfulness": [0], "reduces": [1], "stress": [2]} -> "Mindfulness reduces stress"
    """
    if not indice_invertido:
        return ""
    posiciones = {}
    for palabra, lugares in indice_invertido.items():
        for lugar in lugares or []:
            posiciones[lugar] = palabra
    return " ".join(posiciones[i] for i in sorted(posiciones))


def _a_registro(w: dict) -> RegistroBibliografico:
    doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
    autores = [a["author"]["display_name"] for a in w.get("authorships", [])
               if a.get("author", {}).get("display_name")]
    return RegistroBibliografico(
        fuente="openalex", titulo=w.get("display_name") or w.get("title") or "",
        autores=autores, anio=w.get("publication_year"), doi=doi,
        identificador=w.get("id", ""), fecha_publicacion=w.get("publication_date") or "",
        tipo=w.get("type") or "", resumen=reconstruir_resumen(w.get("abstract_inverted_index")),
    )
