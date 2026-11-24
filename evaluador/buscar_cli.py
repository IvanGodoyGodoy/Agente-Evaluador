"""Ejecuta la búsqueda por palabras clave (C) o la del agente (X) para una pregunta.

Uso (con el entorno virtual activado):
    python -m evaluador.buscar_cli "pregunta" [--metodo palabras_clave|agente]
                                              [--fecha-limite AAAA-MM-DD] [--k 100]
                                              [--excluir-doi DOI] [--mostrar 20] [--semilla 1]

Guarda el resultado completo en registros/busquedas/.
"""

import argparse
import json
import sys
from datetime import datetime

from evaluador import config
from evaluador.busqueda.agente import buscar_con_agente
from evaluador.busqueda.condiciones import CondicionesBusqueda
from evaluador.busqueda.por_palabras_clave import buscar_por_palabras_clave
from evaluador.servicios.llm import ClienteLLM, ErrorConfiguracionLLM


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Búsqueda por palabras clave (C) o del agente (X)")
    parser.add_argument("pregunta", help="pregunta de investigación, entre comillas")
    parser.add_argument("--metodo", choices=["palabras_clave", "agente"], default="palabras_clave",
                        help="palabras_clave (C, por defecto) o agente (X)")
    parser.add_argument("--fecha-limite", help="solo estudios publicados hasta esta fecha (AAAA-MM-DD)")
    parser.add_argument("--k", type=int, default=100, help="cantidad máxima de estudios (por defecto 100)")
    parser.add_argument("--excluir-doi", action="append", default=[],
                        help="DOI que no debe aparecer en el resultado (se puede repetir)")
    parser.add_argument("--mostrar", type=int, default=20, help="estudios que se muestran en pantalla")
    parser.add_argument("--semilla", type=int, default=1,
                        help="solo agente: semilla del orden en que se presentan los estudios al LLM")
    args = parser.parse_args(argumentos)

    condiciones = CondicionesBusqueda(k=args.k, fecha_limite=args.fecha_limite,
                                      excluir_dois=frozenset(args.excluir_doi))
    if args.metodo == "agente":
        try:
            llm = ClienteLLM()
        except ErrorConfiguracionLLM as e:
            print(e)
            print("Completa el LLM en el .env y prueba la conexión con: python -m evaluador.probar_llm")
            return 1
        print(f"Modelo: {llm.config.modelo} ({llm.config.base_url})")
        r = buscar_con_agente(args.pregunta, condiciones, llm=llm, semilla=args.semilla,
                              progreso=print)
        print()
        for ciclo in r.detalle["ciclos"]:
            print(f"Ciclo {ciclo['numero']}. Razonamiento: {ciclo['razonamiento']}")
            for c in ciclo["consultas"]:
                print(f'  "{c["consulta"]}": {c["encontrados"]} encontrados, {c["nuevos"]} nuevos, '
                      f'{c.get("pertinentes", 0)} pertinentes')
        print(f"\nEstudios distintos: {r.detalle['total_candidatos']}, pertinentes: "
              f"{r.detalle['total_pertinentes']}. Criterio de parada: {r.detalle['criterio_parada']}.")
    else:
        r = buscar_por_palabras_clave(args.pregunta, condiciones)
        print(f"Palabras clave: {', '.join(r.palabras_clave)}")
        print(f"Consulta enviada a ambas fuentes: {r.consultas[0]}")

    print("Resultados recibidos: " + ", ".join(f"{f}: {n}" for f, n in r.por_fuente.items()))
    print(f"Estudios en el resultado (máximo {r.k}): {len(r.registros)}")
    if r.errores:
        print("ADVERTENCIA, la búsqueda está incompleta: " + "; ".join(r.errores))
    print()
    puntajes = [c["puntaje"] for c in r.detalle.get("candidatos", [])]
    for i, reg in enumerate(r.registros[:args.mostrar], start=1):
        puntaje = f" [puntaje {puntajes[i - 1]}]" if puntajes and puntajes[i - 1] is not None else ""
        print(f"[{i:03d}] {reg.titulo[:85]} ({reg.anio}){puntaje}")

    carpeta = config.CARPETA_REGISTROS / "busquedas"
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = carpeta / f"{args.metodo}_{datetime.now():%Y%m%d_%H%M%S}.json"
    salida.write_text(json.dumps(r.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultado completo guardado en {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
