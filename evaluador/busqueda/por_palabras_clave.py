"""Búsqueda de referencia (C) de la hipótesis (RF-08).

Una sola consulta, formada por las palabras clave de la pregunta de investigación,
se envía igual a OpenAlex y a Semantic Scholar. No hay reformulación ni juicio de
relevancia: el orden es el que entrega cada fuente.
"""

from datetime import datetime, timezone

from evaluador.busqueda.condiciones import (CondicionesBusqueda, aplicar_filtros,
                                            fusionar_por_turnos)
from evaluador.busqueda.palabras_clave import extraer_palabras_clave
from evaluador.modelos import ResultadoBusqueda
from evaluador.servicios import openalex, semantic_scholar
from evaluador.servicios.cliente_http import ClienteHTTP, ErrorServicio

FUENTES = (
    ("openalex", openalex.buscar_trabajos),
    ("semantic_scholar", semantic_scholar.buscar_trabajos),
)


def buscar_por_palabras_clave(pregunta: str, condiciones: CondicionesBusqueda,
                              cliente: ClienteHTTP | None = None) -> ResultadoBusqueda:
    cliente = cliente or ClienteHTTP()
    palabras = extraer_palabras_clave(pregunta)
    consulta = " ".join(palabras)
    resultado = ResultadoBusqueda(
        metodo="palabras_clave", pregunta=pregunta, consultas=[consulta], registros=[],
        k=condiciones.k, fecha_limite=condiciones.fecha_limite or "", palabras_clave=palabras,
        fecha_ejecucion=datetime.now(timezone.utc).isoformat(),
    )
    if not palabras:
        resultado.errores.append("La pregunta no tiene palabras clave para buscar.")
        return resultado

    listas = []
    for nombre, buscar in FUENTES:
        try:
            registros = buscar(cliente, consulta, condiciones.k, condiciones.fecha_limite)
        except ErrorServicio as e:
            resultado.errores.append(str(e))  # RNF-03: se continúa con la otra fuente
            registros = []
        resultado.por_fuente[nombre] = len(registros)
        listas.append(aplicar_filtros(registros, condiciones))

    resultado.registros = fusionar_por_turnos(listas, condiciones.k)
    return resultado
