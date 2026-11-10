"""Ejecuta la búsqueda por palabras clave (C) para una pregunta de investigación.

Uso (con el entorno virtual activado):
    python -m evaluador.buscar_cli "pregunta" [--fecha-limite AAAA-MM-DD] [--k 100]
                                              [--excluir-doi DOI] [--mostrar 20]

Guarda el resultado completo en registros/busquedas/.
"""

import argparse
import json
from datetime import datetime

from evaluador import config
from evaluador.busqueda.condiciones import CondicionesBusqueda
from evaluador.busqueda.por_palabras_clave import buscar_por_palabras_clave


def main() -> None:
    parser = argparse.ArgumentParser(description="Búsqueda por palabras clave (C)")
    parser.add_argument("pregunta", help="pregunta de investigación, entre comillas")
    parser.add_argument("--fecha-limite", help="solo estudios publicados hasta esta fecha (AAAA-MM-DD)")
    parser.add_argument("--k", type=int, default=100, help="cantidad máxima de estudios (por defecto 100)")
    parser.add_argument("--excluir-doi", action="append", default=[],
                        help="DOI que no debe aparecer en el resultado (se puede repetir)")
    parser.add_argument("--mostrar", type=int, default=20, help="estudios que se muestran en pantalla")
    args = parser.parse_args()

    condiciones = CondicionesBusqueda(k=args.k, fecha_limite=args.fecha_limite,
                                      excluir_dois=frozenset(args.excluir_doi))
    r = buscar_por_palabras_clave(args.pregunta, condiciones)

    print(f"Palabras clave: {', '.join(r.palabras_clave)}")
    print(f"Consulta enviada a ambas fuentes: {r.consultas[0]}")
    print("Resultados recibidos: " + ", ".join(f"{f}: {n}" for f, n in r.por_fuente.items()))
    print(f"Estudios distintos después de filtrar y unir (máximo {r.k}): {len(r.registros)}")
    if r.errores:
        print("ADVERTENCIA, la búsqueda está incompleta: " + "; ".join(r.errores))
    print()
    for i, reg in enumerate(r.registros[:args.mostrar], start=1):
        print(f"[{i:03d}] {reg.titulo[:85]} ({reg.anio}) [{reg.fuente}]")

    carpeta = config.CARPETA_REGISTROS / "busquedas"
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = carpeta / f"palabras_clave_{datetime.now():%Y%m%d_%H%M%S}.json"
    salida.write_text(json.dumps(r.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultado completo guardado en {salida}")


if __name__ == "__main__":
    main()
