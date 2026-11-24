"""Diagnóstico de un experimento del agente ya ejecutado, sin volver a consultar nada.

Uso (con el entorno virtual activado):
    python -m evaluador.diagnostico_cli registros/experimentos/agente_k100_20261124_195622

Para cada ejecución guardada (R01_rep1.json, R01_rep2.json…) muestra el recall@k, la
proporción de incluidos que el agente encontró en alguna consulta y, para cada incluido
que no llegó a los k primeros, si ninguna consulta lo trajo (hay que mejorar las
consultas) o si lo encontró pero quedó más abajo (hay que mejorar el juicio o el orden).
También muestra el error completo de las búsquedas incompletas. No usa internet ni el LLM.
"""

import argparse
import json
import sys
from pathlib import Path

from evaluador.experimentacion.recall import ubicar_faltantes
from evaluador.modelos import EstudioIncluido


def diagnosticar(archivo: Path) -> list[str]:
    datos = json.loads(archivo.read_text(encoding="utf-8-sig"))
    busqueda, recall = datos["busqueda"], datos["recall"]
    candidatos = (busqueda.get("detalle") or {}).get("candidatos")
    if candidatos is None:
        return [f"{archivo.stem}: no es una búsqueda del agente; no hay nada que diagnosticar."]
    total = recall["total_referencia"]
    encontrados = len(recall["encontrados"])
    faltantes = ubicar_faltantes(candidatos, [EstudioIncluido(**e) for e in recall["no_encontrados"]])
    en_candidatos = encontrados + sum(1 for f in faltantes if f.posicion is not None)
    estado = ("completa" if busqueda["completa"]
              else "INCOMPLETA (" + "; ".join(busqueda["errores"]) + ")")
    lineas = [f"{archivo.stem}: recall@{recall['k']} = {recall['recall']:.2f} ({encontrados} de "
              f"{total}); en alguna consulta: {en_candidatos} de {total}; "
              f"{len(candidatos)} estudios juzgados; búsqueda {estado}"]
    for f in faltantes:
        e = f.estudio
        lineas.append(f"    {e.primer_autor or (e.titulo or e.doi)[:40]} ({e.anio or 's/a'}): "
                      f"{f.descripcion()}")
    return lineas


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnóstico de un experimento del agente")
    parser.add_argument("carpeta", help="carpeta de registros/experimentos/ con los JSON")
    args = parser.parse_args(argumentos)
    archivos = sorted(Path(args.carpeta).glob("*_rep*.json"))
    if not archivos:
        print(f"No hay resultados (R01_rep1.json…) en {args.carpeta}")
        return 1
    for archivo in archivos:
        print("\n".join(diagnosticar(archivo)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
