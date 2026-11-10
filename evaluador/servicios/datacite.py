"""Consultas a la API de DataCite: DOI de repositorios y preprints.

CrossRef no registra los DOI de arXiv, Zenodo, figshare o de muchos repositorios
institucionales: esos los registra DataCite. Su API es pública y no necesita clave.
"""

from urllib.parse import quote

from evaluador.modelos import RegistroBibliografico
from evaluador.servicios.cliente_http import ClienteHTTP

URL_BASE = "https://api.datacite.org/dois/"


def buscar_por_doi(cliente: ClienteHTTP, doi: str) -> RegistroBibliografico | None:
    datos = cliente.get_json("datacite", URL_BASE + quote(doi, safe="/"))
    atributos = ((datos or {}).get("data") or {}).get("attributes")
    return _a_registro(atributos) if atributos else None


def _a_registro(a: dict) -> RegistroBibliografico:
    titulos = a.get("titles") or []
    principal = next((t.get("title", "") for t in titulos if not t.get("titleType")),
                     titulos[0].get("title", "") if titulos else "")
    subtitulo = next((t.get("title", "") for t in titulos if t.get("titleType") == "Subtitle"), "")
    titulo = f"{principal}: {subtitulo}" if subtitulo else principal

    autores = [c.get("familyName") or c.get("name", "") for c in a.get("creators") or []]
    anio = a.get("publicationYear")

    return RegistroBibliografico(
        fuente="datacite", titulo=titulo, autores=autores,
        anio=int(anio) if anio else None,
        doi=(a.get("doi") or "").lower(), identificador=a.get("doi", ""),
    )
