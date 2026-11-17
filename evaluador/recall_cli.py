"""Mide el recall@k de la búsqueda por palabras clave (C) en las revisiones publicadas.

Uso (con el entorno virtual activado):
    python -m evaluador.recall_cli revisiones.csv incluidos.csv [--k 100]
                                   [--revision R01] [--mostrar-faltantes]

Crea una carpeta en registros/experimentos/ con:
  - un JSON por revisión: la búsqueda completa y el detalle del recall;
  - resumen.csv: una fila por revisión, para abrir en Excel.
"""

import argparse
import csv
import json
import sys
from datetime import datetime

from evaluador import config
from evaluador.experimentacion.conjunto_referencia import ErrorConjunto, cargar_conjunto
from evaluador.experimentacion.recall import mediana_recall, medir_revision
from evaluador.servicios.cliente_http import ClienteHTTP


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="recall@k de la búsqueda por palabras clave (C)")
    parser.add_argument("revisiones", help="CSV de revisiones publicadas")
    parser.add_argument("incluidos", help="CSV de estudios incluidos")
    parser.add_argument("--k", type=int, default=100, help="resultados considerados (por defecto 100)")
    parser.add_argument("--revision", action="append", default=[],
                        help="medir solo esta revisión (se puede repetir)")
    parser.add_argument("--mostrar-faltantes", action="store_true",
                        help="lista los estudios incluidos que la búsqueda no encontró")
    args = parser.parse_args(argumentos)

    try:
        revisiones, advertencias = cargar_conjunto(args.revisiones, args.incluidos)
    except ErrorConjunto as e:
        print(e)
        return 1
    for aviso in advertencias:
        print(f"Aviso: {aviso}")
    if args.revision:
        desconocidas = sorted(set(args.revision) - {r.id for r in revisiones})
        if desconocidas:
            print(f"No están en el conjunto: {', '.join(desconocidas)}")
            return 1
        revisiones = [r for r in revisiones if r.id in args.revision]

    carpeta = (config.CARPETA_REGISTROS / "experimentos"
               / f"palabras_clave_k{args.k}_{datetime.now():%Y%m%d_%H%M%S}")
    carpeta.mkdir(parents=True, exist_ok=True)
    cliente = ClienteHTTP()

    print(f"\n{'Revisión':<10}{'Incluidos':>10}{'Encontrados':>13}{'Recall@' + str(args.k):>12}  Búsqueda")
    mediciones = []
    for revision in revisiones:
        m = medir_revision(revision, k=args.k, cliente=cliente)
        mediciones.append(m)
        (carpeta / f"{revision.id}.json").write_text(
            json.dumps(m.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        # En pantalla solo la fuente que falló; el mensaje completo queda en el JSON.
        estado = ("completa" if m.busqueda.completa else
                  "INCOMPLETA, falló " + ", ".join(e.split(":")[0] for e in m.busqueda.errores)
                  + f" (detalle en {revision.id}.json)")
        print(f"{revision.id:<10}{m.recall.total_referencia:>10}{len(m.recall.encontrados):>13}"
              f"{m.recall.recall:>12.2f}  {estado}")
        if args.mostrar_faltantes:
            for e in m.recall.no_encontrados:
                print(f"{'':10}  no encontrado: {(e.titulo or e.doi)[:75]} ({e.anio or 's/a'})")

    # Punto y coma y coma decimal: Excel en español lo abre directamente en columnas.
    with open(carpeta / "resumen.csv", "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["revision", "incluidos", "encontrados", f"recall_at_{args.k}",
                           "busqueda_completa"])
        for m in mediciones:
            escritor.writerow([m.revision.id, m.recall.total_referencia, len(m.recall.encontrados),
                               f"{m.recall.recall:.4f}".replace(".", ","),
                               "si" if m.busqueda.completa else "no"])

    mediana = mediana_recall(mediciones)
    incompletas = sum(not m.busqueda.completa for m in mediciones)
    print()
    if mediana is not None:
        print(f"Mediana del recall@{args.k} (solo búsquedas completas): {mediana:.2f}")
    if incompletas:
        print(f"{incompletas} búsqueda(s) incompleta(s): vuelve a ejecutarlas antes de usarlas. "
              "La caché evita repetir las consultas que sí respondieron.")
    print(f"Resultados guardados en {carpeta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
