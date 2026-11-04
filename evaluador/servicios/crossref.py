"""Consultas a la API de CrossRef: verificación de referencias por DOI."""

from urllib.parse import quote

from evaluador import config
from evaluador.modelos import RegistroBibliografico
from evaluador.servicios.cliente_http import ClienteHTTP

URL_BASE = "https://api.crossref.org/works/"


def buscar_por_doi(cliente: ClienteHTTP, doi: str) -> RegistroBibliografico | None:
    params = {"mailto": config.CORREO_CONTACTO} if config.CORREO_CONTACTO else {}
    datos = cliente.get_json("crossref", URL_BASE + quote(doi, safe="/"), params)
    if not datos:
        return None
    return _a_registro(datos["message"])


def _a_registro(m: dict) -> RegistroBibliografico:
    titulo = (m.get("title") or [""])[0]
    autores = [a.get("family") or a.get("name", "") for a in m.get("author", [])]
    anio = None
    for campo in ("issued", "published-print", "published-online"):
        partes = (m.get(campo) or {}).get("date-parts") or [[None]]
        if partes[0] and partes[0][0]:
            anio = int(partes[0][0])
            break
    return RegistroBibliografico(
        fuente="crossref", titulo=titulo, autores=autores, anio=anio,
        doi=m.get("DOI", "").lower(), identificador=m.get("DOI", ""),
    )
