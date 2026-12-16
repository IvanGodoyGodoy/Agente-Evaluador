"""Evaluación completa de un trabajo, con su reporte (RF-01 a RF-07, RF-11 a RF-15).

Uso (con el entorno virtual activado):
    python -m evaluador.evaluar_cli trabajos/trabajo.docx [--completitud] [--fecha-limite AAAA-MM-DD]
                                    [--pregunta "…"] [--usar-llm] [--abrir]

Lee el trabajo, revisa su lista PRISMA-S, verifica sus referencias y calcula la fiabilidad
de la citación y la diversidad de las fuentes. Con --completitud, además, el agente busca
estudios con la pregunta del trabajo y se estima la completitud de su búsqueda (RF-11):
usa el LLM y tarda de 5 a 10 minutos más. Guarda el reporte en registros/reportes/:
  - <trabajo>_<fecha>.html: la versión legible, para abrir en el navegador o imprimir;
  - <trabajo>_<fecha>.json: todos los resultados, con su evidencia.
Con --abrir, abre el reporte en el navegador al terminar.

Qué se envía al LLM (RNF-07): con --completitud, solo la pregunta de investigación
(anonimizada) y los títulos y resúmenes de estudios publicados; con --usar-llm, y solo si
las reglas no encuentran la pregunta, los fragmentos anonimizados que la anuncian. Sin estas
opciones no se envía nada.
"""

import argparse
import sys
import time
import webbrowser
from datetime import date, datetime
from pathlib import Path

from evaluador import config
from evaluador.busqueda.agente import buscar_con_agente
from evaluador.busqueda.condiciones import CondicionesBusqueda
from evaluador.ingesta import ErrorLectura, ingresar_trabajo, resumen_estilos
from evaluador.ingesta.pregunta import anonimizar
from evaluador.metricas import citacion, completitud, diversidad, prisma_s
from evaluador.reporte import construir_reporte, guardar_reporte
from evaluador.reporte.contenido import NOTA_COMPLETITUD, NOTA_SIN_PREGUNTA
from evaluador.reporte.html import duracion
from evaluador.servicios.cliente_http import ClienteHTTP
from evaluador.servicios.llm import ClienteLLM, ErrorConfiguracionLLM
from evaluador.verificacion.verificador import Verificador

METODOS = {"reglas": "encontrada con reglas", "llm": "extraída con el LLM",
           "indicada": "indicada a mano", "no encontrada": "no encontrada"}


def _fecha(valor: str) -> str:
    try:
        return date.fromisoformat(valor).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError("use el formato AAAA-MM-DD, por ejemplo 2024-08-12")


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evalúa un trabajo y genera su reporte")
    parser.add_argument("archivo", help="trabajo en .docx, .pdf, .txt o .md")
    parser.add_argument("--pregunta", help="pregunta de investigación, si se conoce (por "
                                           "ejemplo, la que se le dio a una herramienta de IA)")
    parser.add_argument("--usar-llm", action="store_true",
                        help="si las reglas no encuentran la pregunta, pedirla al LLM con "
                             "fragmentos anonimizados del trabajo")
    parser.add_argument("--completitud", action="store_true",
                        help="estimar la completitud de la búsqueda con el agente (usa el LLM y "
                             "tarda de 5 a 10 minutos más)")
    parser.add_argument("--fecha-limite", type=_fecha,
                        help="fecha de la búsqueda del trabajo (AAAA-MM-DD), si no la informa o "
                             "se quiere usar otra; el agente no considera estudios posteriores")
    parser.add_argument("--abrir", action="store_true", help="abrir el reporte al terminar")
    args = parser.parse_args(argumentos)
    inicio = time.perf_counter()

    pedir_pregunta = args.usar_llm and not args.pregunta
    llm = None
    if pedir_pregunta or args.completitud:
        try:
            llm = ClienteLLM()
        except ErrorConfiguracionLLM as e:
            print(e)
            return 1
    try:
        # El LLM solo recibe fragmentos del trabajo si se pidió con --usar-llm.
        trabajo = ingresar_trabajo(args.archivo, llm=llm if pedir_pregunta else None,
                                   pregunta=args.pregunta)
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

    busqueda_agente = estimacion = None
    nota = NOTA_COMPLETITUD
    if args.completitud and not trabajo.pregunta:
        nota = NOTA_SIN_PREGUNTA
    elif args.completitud:
        limite = completitud.fecha_limite(trabajo.busqueda, args.fecha_limite)
        periodo = completitud.periodo_declarado(
            trabajo.busqueda, int(limite.fecha[:4]) if limite.fecha else None)
        condiciones = CondicionesBusqueda(k=config.COMPLETITUD_K, fecha_limite=limite.fecha)
        print(f"\nBuscando estudios con el agente para estimar la completitud (fecha límite: "
              f"{limite.fecha or 'ninguna'}). Tarda de 5 a 10 minutos…")
        busqueda_agente = buscar_con_agente(anonimizar(trabajo.pregunta), condiciones, cliente,
                                            llm=llm, progreso=print)
        estimacion = completitud.estimar_completitud(busqueda_agente, resultados, limite, periodo)

    segundos = time.perf_counter() - inicio  # RNF-05: hasta 10 minutos con 50 referencias
    reporte = construir_reporte(trabajo, resultados, fiabilidad, transparencia, fuentes,
                                llm.descripcion() if llm else None, segundos,
                                completitud=estimacion, busqueda_agente=busqueda_agente,
                                nota_completitud=nota)
    nombre = f"{Path(args.archivo).stem}_{datetime.now():%Y%m%d_%H%M%S}"
    ruta_json, ruta_html = guardar_reporte(reporte, config.CARPETA_REGISTROS / "reportes", nombre)

    print()
    for linea in citacion.describir(fiabilidad):
        print(linea)
    print(prisma_s.describir(transparencia)[0])
    for linea in diversidad.describir(fuentes):
        print(linea)
    if args.completitud and estimacion is None:
        print(f"Completitud de la búsqueda: {nota}")
    else:
        for linea in completitud.describir(estimacion):
            print(linea)
    print(f"Tiempo de procesamiento: {duracion(segundos)}.")
    print(f"\nReporte: {ruta_html}")
    print(f"Datos del reporte (JSON): {ruta_json}")
    if args.abrir:
        webbrowser.open(ruta_html.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
