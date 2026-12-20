"""Calcula la precisión, el recall y el F1-score de la detección de referencias (RF-17, PI2).

Compara el resultado de cada referencia en los reportes de evaluar_cli con una anotación
manual, hecha verificando las referencias a mano.

Uso (con el entorno virtual activado):
    python -m evaluador.deteccion_cli trabajos/anotacion.csv registros/reportes
           [--inconclusas excluir|negativas]

Se pueden indicar varios reportes JSON o carpetas que los contengan; de cada trabajo
anotado se usa su reporte más reciente. Crea una carpeta en registros/deteccion/ con:
  - resumen.json: las medidas en total, por tipo y por trabajo, la matriz de confusión,
    cada referencia comparada y los avisos;
  - por_referencia.csv: cada referencia anotada con su clase (VP, FP, FN, VN o fuera);
  - por_trabajo.csv: las medidas de cada trabajo.
Los CSV usan punto y coma y coma decimal, para abrirlos directo en Excel.
"""

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

from evaluador import config
from evaluador.metricas.deteccion import (MODOS_INCONCLUSAS, DesempenoDeteccion, ErrorDeteccion,
                                          comparar, decimal, describir, leer_anotacion,
                                          leer_reportes)


def guardar(resultado: DesempenoDeteccion, carpeta: Path, anotacion: str) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    datos = {"fecha": datetime.now().isoformat(timespec="seconds"),
             "anotacion": anotacion, **resultado.a_dict()}
    (carpeta / "resumen.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    with open(carpeta / "por_referencia.csv", "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["trabajo", "numero", "anotacion", "resultado_evaluador", "clase",
                           "motivo", "campos_anotados", "campos_evaluador", "campo_identificado"])
        for c in resultado.casos:
            identificado = {True: "sí", False: "no", None: ""}[c.campo_identificado]
            escritor.writerow([c.trabajo, c.numero, c.anotacion, c.resultado, c.clase, c.motivo,
                               ", ".join(c.campos_anotados), ", ".join(c.campos_evaluador),
                               identificado])
    with open(carpeta / "por_trabajo.csv", "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["trabajo", "anotadas", "en_calculo", "vp", "fp", "fn", "vn",
                           "precision", "recall", "f1"])
        for trabajo, m in resultado.por_trabajo.items():
            casos = [c for c in resultado.casos if c.trabajo == trabajo]
            escritor.writerow([trabajo, len(casos), sum(c.en_calculo for c in casos), m.vp, m.fp,
                               m.fn, m.vn, decimal(m.precision, 4), decimal(m.recall, 4),
                               decimal(m.f1, 4)])


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calcula la precisión, el recall y el F1 de "
                                                 "la detección de referencias, comparando los "
                                                 "reportes con una anotación manual")
    parser.add_argument("anotacion", help="CSV con la anotación manual "
                                          "(ver ejemplos/anotacion_plantilla.csv)")
    parser.add_argument("reportes", nargs="+", help="reportes JSON de evaluar_cli, o carpetas "
                                                    "que los contengan (registros/reportes)")
    parser.add_argument("--inconclusas", choices=MODOS_INCONCLUSAS, default="excluir",
                        help="referencias con datos insuficientes o no verificadas por error: "
                             "dejarlas fuera del cálculo (por defecto) o contarlas como no "
                             "señaladas")
    args = parser.parse_args(argumentos)
    try:
        anotaciones, avisos = leer_anotacion(args.anotacion)
        reportes, avisos_reportes = leer_reportes(args.reportes)
    except FileNotFoundError:
        print(f"No existe el archivo {args.anotacion}")
        return 1
    except ErrorDeteccion as e:
        print(e)
        return 1
    if not reportes:
        for aviso in avisos_reportes:
            print(f"Aviso: {aviso}")
        print("No se encontró ningún reporte de evaluar_cli en las rutas indicadas.")
        return 1

    resultado = comparar(anotaciones, reportes, args.inconclusas)
    resultado.avisos[:0] = avisos + avisos_reportes
    for aviso in resultado.avisos:
        print(f"Aviso: {aviso}")
    if not resultado.casos:
        print("Ninguna referencia anotada corresponde a los reportes: no hay nada que calcular.")
        return 1
    print()
    for linea in describir(resultado):
        print(linea)

    carpeta = (config.CARPETA_REGISTROS / "deteccion"
               / f"deteccion_{datetime.now():%Y%m%d_%H%M%S}")
    guardar(resultado, carpeta, Path(args.anotacion).name)
    print(f"\nResultados guardados en {carpeta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
