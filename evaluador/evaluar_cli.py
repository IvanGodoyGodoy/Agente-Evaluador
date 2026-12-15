"""Evaluación completa de un trabajo, con su reporte (RF-01 a RF-06, RF-12 a RF-15).

Uso (con el entorno virtual activado):
    python -m evaluador.evaluar_cli trabajos/trabajo.docx [--pregunta "…"] [--usar-llm] [--abrir]

Lee el trabajo, revisa su lista PRISMA-S, verifica sus referencias y calcula la fiabilidad
de la citación y la diversidad de las fuentes. Guarda el reporte en registros/reportes/:
  - <trabajo>_<fecha>.html: la versión legible, para abrir en el navegador o imprimir;
  - <trabajo>_<fecha>.json: todos los resultados, con su evidencia.
Con --abrir, abre el reporte en el navegador al terminar.

La completitud de la búsqueda (RF-11) todavía no se incluye. Sin --usar-llm no se envía
nada al LLM; con --usar-llm, y solo si las reglas no encuentran la pregunta, se envían los
fragmentos anonimizados que la anuncian (RNF-07).
"""

import argparse
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

from evaluador import config
from evaluador.ingesta import ErrorLectura, ingresar_trabajo, resumen_estilos
from evaluador.metricas import citacion, diversidad, prisma_s
from evaluador.reporte import construir_reporte, guardar_reporte
from evaluador.reporte.html import duracion
from evaluador.servicios.cliente_http import ClienteHTTP
from evaluador.servicios.llm import ClienteLLM, ErrorConfiguracionLLM
from evaluador.verificacion.verificador import Verificador

METODOS = {"reglas": "encontrada con reglas", "llm": "extraída con el LLM",
           "indicada": "indicada a mano", "no encontrada": "no encontrada"}


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa un trabajo y genera su reporte")
    parser.add_argument("archivo", help="trabajo en .docx, .pdf, .txt o .md")
    parser.add_argument("--pregunta", help="pregunta de investigación, si se conoce (por "
                                           "ejemplo, la que se le dio a una herramienta de IA)")
    parser.add_argument("--usar-llm", action="store_true",
                        help="si las reglas no encuentran la pregunta, pedirla al LLM con "
                             "fragmentos anonimizados del trabajo")
    parser.add_argument("--abrir", action="store_true", help="abrir el reporte al terminar")
    args = parser.parse_args(argumentos)
    inicio = time.perf_counter()

    llm = None
    if args.usar_llm and not args.pregunta:
        try:
            llm = ClienteLLM()
        except ErrorConfiguracionLLM as e:
            print(e)
            return 1
    try:
        trabajo = ingresar_trabajo(args.archivo, llm=llm, pregunta=args.pregunta)
    except ErrorLectura as e:
        print(f"No se pudo leer el trabajo: {e}")
        return 1
    print(f"Trabajo: {Path(trabajo.archivo).name}")
    print(f"Pregunta de investigación ({METODOS.get(trabajo.pregunta_metodo, '')}): "
          f"{trabajo.pregunta or '-'}")
    print(f"Referencias: {len(trabajo.referencias)}"
          + (f" ({resumen_estilos(trabajo)})" if trabajo.referencias else ""))
    for aviso in trabajo.advertencias:
        print(f"Aviso: {aviso}")

    transparencia = prisma_s.evaluar_prisma_s(trabajo.busqueda)

    cliente = ClienteHTTP()
    verificador = Verificador(cliente)
    print(f"\nVerificando {len(trabajo.referencias)} referencias…")
    resultados = []
    for i, ref in enumerate(trabajo.referencias, start=1):
        r = verificador.verificar(ref)
        resultados.append(r)
        extra = f" (difiere: {', '.join(r.campos_distintos)})" if r.campos_distintos else ""
        print(f"  [{i:02d}] {r.estado.value}{extra}")
    fiabilidad = citacion.calcular_fiabilidad(resultados)
    print("Consultando OpenAlex para la diversidad de las fuentes…")
    fuentes = diversidad.calcular_diversidad(resultados, cliente)

    modelo = llm.descripcion() if llm and trabajo.pregunta_metodo == "llm" else None
    segundos = time.perf_counter() - inicio  # RNF-05: hasta 10 minutos con 50 referencias
    reporte = construir_reporte(trabajo, resultados, fiabilidad, transparencia, fuentes, modelo,
                                segundos)
    nombre = f"{Path(args.archivo).stem}_{datetime.now():%Y%m%d_%H%M%S}"
    ruta_json, ruta_html = guardar_reporte(reporte, config.CARPETA_REGISTROS / "reportes", nombre)

    print()
    for linea in citacion.describir(fiabilidad):
        print(linea)
    print(prisma_s.describir(transparencia)[0])
    for linea in diversidad.describir(fuentes):
        print(linea)
    print("Completitud de la búsqueda: no evaluada en esta versión (RF-11).")
    print(f"Tiempo de procesamiento: {duracion(segundos)}.")
    print(f"\nReporte: {ruta_html}")
    print(f"Datos del reporte (JSON): {ruta_json}")
    if args.abrir:
        webbrowser.open(ruta_html.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
