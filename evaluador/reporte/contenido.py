"""Contenido del reporte de un trabajo (RF-15): todo lo que se calculó, con su evidencia.

El reporte no emite un juicio final sobre el trabajo: entrega los indicadores de cada
dimensión y la evidencia que los respalda, para que el docente revise los casos señalados
y tome la decisión (RNF-08). Es un diccionario que se guarda como JSON; la versión legible
(html.py) se genera a partir de él.
"""

from collections import Counter
from datetime import datetime
from pathlib import Path

from evaluador import config
from evaluador.metricas.citacion import FiabilidadCitacion
from evaluador.metricas.diversidad import DiversidadFuentes
from evaluador.metricas.prisma_s import TransparenciaPrismaS
from evaluador.modelos import Estado, ResultadoVerificacion, TrabajoIngresado

ESQUEMA = "reporte-evaluador/1"  # cambia si cambia la estructura del JSON
NOTA_COMPLETITUD = ("No evaluada en esta ejecución: requiere la búsqueda del agente con la "
                    "pregunta del trabajo (RF-11).")


def _ficha(numero: int, r: ResultadoVerificacion, estilo: str) -> dict:
    """Una referencia del trabajo con el resultado de su verificación."""
    registro = r.registro
    return {
        "numero": numero, "texto": r.referencia.texto_original, "estilo": estilo,
        "estado": r.estado.value, "difiere": r.campos_distintos, "alertas": r.alertas,
        "detalle": r.detalle, "fuentes_consultadas": r.fuentes_consultadas,
        "encontrada": None if registro is None else {
            "fuente": registro.fuente, "titulo": registro.titulo, "autores": registro.autores[:3],
            "anio": registro.anio, "anios_validos": registro.anios_validos, "doi": registro.doi,
            "identificador": registro.identificador},
    }


def construir_reporte(trabajo: TrabajoIngresado, resultados: list[ResultadoVerificacion],
                      fiabilidad: FiabilidadCitacion, transparencia: TransparenciaPrismaS,
                      diversidad: DiversidadFuentes, llm: dict | None = None,
                      duracion: float | None = None) -> dict:
    """Reporte de un trabajo. `resultados` va en el orden de trabajo.referencias; `llm` es la
    descripción del modelo usado para la pregunta, si se usó (RNF-02), y `duracion`, los
    segundos que tomó la evaluación (RNF-05)."""
    estilos = trabajo.estilos or [""] * len(resultados)
    referencias = [_ficha(n, r, e) for n, (r, e) in enumerate(zip(resultados, estilos), start=1)]
    b = trabajo.busqueda
    return {
        "esquema": ESQUEMA,
        "generado": datetime.now().isoformat(timespec="seconds"),
        "trabajo": {
            # Solo el nombre del archivo: la ruta puede revelar datos del computador.
            "archivo": Path(trabajo.archivo).name, "formato": trabajo.formato,
            "pregunta": trabajo.pregunta, "pregunta_metodo": trabajo.pregunta_metodo,
            "referencias": len(trabajo.referencias), "estilos": dict(Counter(trabajo.estilos)),
            "avisos": trabajo.advertencias,
            "busqueda_informada": {"bases_de_datos": b.bases_de_datos, "fechas": b.fechas,
                                   "ecuaciones": len(b.ecuaciones),
                                   "criterios_inclusion": bool(b.criterios_inclusion),
                                   "criterios_exclusion": bool(b.criterios_exclusion),
                                   "menciona_prisma": b.menciona_prisma},
        },
        "desempeno": {"completitud": None, "nota": NOTA_COMPLETITUD},
        "etica": {"fiabilidad_citacion": fiabilidad.a_dict(),
                  "transparencia_prisma_s": transparencia.a_dict(),
                  "diversidad_fuentes": diversidad.a_dict()},
        "referencias_senaladas": [f["numero"] for f in referencias
                                  if f["estado"] != Estado.CORRECTA.value],
        "referencias": referencias,
        "trazabilidad": {
            "umbral_titulo": config.UMBRAL_TITULO, "tolerancia_anio": config.TOLERANCIA_ANIO,
            "palabras_minimas_titulo_principal": config.PALABRAS_MINIMAS_TITULO_PRINCIPAL,
            "fuentes_consultadas": sorted({f for r in resultados for f in r.fuentes_consultadas}),
            "llm": llm,
            "duracion_segundos": round(duracion, 1) if duracion is not None else None,
        },
    }
