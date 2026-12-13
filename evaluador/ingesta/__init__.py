"""Módulo 1. Ingesta (RF-01 a RF-03): lee un trabajo en Word, PDF o texto y extrae su
pregunta de investigación, su lista de referencias, descompuestas en título, autores,
año y DOI, y la información que reporta sobre su proceso de búsqueda.

Solo la pregunta de investigación puede extraerse con el LLM, y solo si se autoriza;
las referencias y la información de búsqueda se extraen con reglas (RNF-01, RNF-07).
"""

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from evaluador.ingesta.busqueda_reportada import extraer_busqueda
from evaluador.ingesta.lectura import ErrorLectura, leer_documento
from evaluador.ingesta.pregunta import ResultadoPregunta, extraer_pregunta
from evaluador.ingesta.referencias import encontrar_seccion, extraer_referencias
from evaluador.modelos import TrabajoIngresado
from evaluador.servicios.llm import ModeloLenguaje

__all__ = ["ErrorLectura", "ingresar_trabajo"]


def ingresar_trabajo(ruta: str | Path, llm: ModeloLenguaje | None = None,
                     pregunta: str | None = None) -> TrabajoIngresado:
    """Ingesta completa de un trabajo. `pregunta` permite indicarla a mano (por ejemplo,
    la que se le dio a una herramienta de IA). Con `llm=None` no se envía nada al LLM.
    Lanza ErrorLectura si el archivo no se puede leer o no tiene texto."""
    documento = leer_documento(ruta)
    seccion = encontrar_seccion(documento)
    antes = documento.parrafos[:seccion.inicio] if seccion else documento.parrafos
    anexos = documento.parrafos[seccion.fin:] if seccion else []
    referencias = extraer_referencias(documento, seccion)

    if pregunta:
        resultado = ResultadoPregunta(" ".join(pregunta.split()), "indicada", None)
    else:
        resultado = extraer_pregunta(antes, llm)

    trabajo = TrabajoIngresado(
        archivo=Path(ruta).name, formato=documento.formato, pregunta=resultado.pregunta,
        pregunta_metodo=resultado.metodo, pregunta_explicita=resultado.explicita,
        pregunta_fragmento=resultado.fragmento,
        referencias=[r for r, _ in referencias], estilos=[e for _, e in referencias],
        seccion_referencias=seccion is not None, busqueda=extraer_busqueda(antes, anexos),
        fecha_ingesta=datetime.now(timezone.utc).isoformat())

    if seccion is None:
        trabajo.advertencias.append(
            "no se encontró un título de referencias: se tomaron los párrafos que parecen "
            "referencias, revisa que estén todas")
    if not trabajo.referencias:
        trabajo.advertencias.append("no se encontraron referencias")
    sin_datos = sum(1 for r in trabajo.referencias if not r.titulo and not r.doi)
    if sin_datos:
        trabajo.advertencias.append(f"{sin_datos} referencia(s) sin título ni DOI: la "
                                    "verificación las informará como datos insuficientes")
    if resultado.advertencia:
        trabajo.advertencias.append(f"pregunta: {resultado.advertencia}")
    if not trabajo.busqueda.texto:
        trabajo.advertencias.append("no se encontró información sobre el proceso de búsqueda")
    return trabajo


def resumen_estilos(trabajo: TrabajoIngresado) -> str:
    nombres = {"apa": "APA", "iso690": "ISO 690", "vancouver": "Vancouver", "generico": "sin estilo reconocido"}
    return ", ".join(f"{nombres.get(e, e)} {n}" for e, n in Counter(trabajo.estilos).most_common())
