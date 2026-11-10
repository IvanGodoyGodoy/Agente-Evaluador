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


def _anio(m: dict, campo: str) -> int | None:
    """Año de una fecha de CrossRef, por ejemplo {"date-parts": [[2021, 3, 29]]} -> 2021."""
    partes = (m.get(campo) or {}).get("date-parts") or [[None]]
    return int(partes[0][0]) if partes[0] and partes[0][0] else None


def _a_registro(m: dict) -> RegistroBibliografico:
    titulo = (m.get("title") or [""])[0]
    # Algunas editoriales registran el subtítulo en un campo aparte.
    subtitulo = (m.get("subtitle") or [""])[0]
    if subtitulo and subtitulo.lower() not in titulo.lower():
        titulo = f"{titulo}: {subtitulo}"

    autores = [a.get("family") or a.get("name", "") for a in m.get("author", [])]

    emitido, impreso, en_linea = _anio(m, "issued"), _anio(m, "published-print"), _anio(m, "published-online")
    anio = emitido or impreso or en_linea
    # Si CrossRef informa la fecha en línea y la impresa, se aceptan exactamente esos años.
    anios_validos = sorted({a for a in (emitido, impreso, en_linea) if a}) if impreso and en_linea else []

    return RegistroBibliografico(
        fuente="crossref", titulo=titulo, autores=autores, anio=anio,
        doi=m.get("DOI", "").lower(), identificador=m.get("DOI", ""),
        anios_validos=anios_validos,
    )
