"""Mide el recall@k de la búsqueda por palabras clave (C) o del agente (X) en las
revisiones publicadas del conjunto de referencia.

Uso (con el entorno virtual activado):
    python -m evaluador.recall_cli revisiones.csv incluidos.csv
           [--metodo palabras_clave|agente] [--repeticiones 3] [--semilla 1]
           [--k 100] [--revision R01] [--mostrar-faltantes]

Crea una carpeta en registros/experimentos/ con:
  - un JSON por ejecución (R01_rep1.json, R01_rep2.json…): la búsqueda completa y el
    detalle del recall;
  - resumen.csv: una fila por ejecución, para abrir en Excel;
  - por_revision.csv: el valor de cada revisión para el análisis estadístico, es decir,
    la mediana del recall@k de sus ejecuciones completas.
"""

import argparse
import csv
import json
import sys
from datetime import datetime

from evaluador import config
from evaluador.experimentacion.conjunto_referencia import ErrorConjunto, cargar_conjunto
from evaluador.experimentacion.recall import (METODOS, mediana_recall, medir_revision,
                                              recall_por_revision)
from evaluador.servicios.cliente_http import ClienteHTTP
from evaluador.servicios.llm import ClienteLLM, ErrorConfiguracionLLM

# recall_candidatos: incluidos encontrados en alguna consulta, aunque quedaran después del puesto k.
COLUMNAS_AGENTE = ["recall_candidatos", "semilla", "consultas", "candidatos", "pertinentes",
                   "criterio_parada", "llamadas_llm", "tokens_entrada", "tokens_salida",
                   "costo_usd", "duracion_seg"]


def decimal(valor: float | None, cifras: int = 4) -> str:
    """Coma decimal, para que Excel en español lea el número."""
    return "" if valor is None else f"{valor:.{cifras}f}".replace(".", ",")


def estado_busqueda(medicion) -> str:
    if medicion.busqueda.completa:
        return "completa"
    return "INCOMPLETA (" + "; ".join(e[:120] for e in medicion.busqueda.errores) + ")"


def columnas_agente(medicion) -> list:
    d = medicion.busqueda.detalle
    uso = d.get("uso_llm", {})
    return [decimal(medicion.recall_candidatos), d.get("semilla"),
            len(medicion.busqueda.consultas), d.get("total_candidatos"),
            d.get("total_pertinentes"), d.get("criterio_parada"), uso.get("llamadas"),
            uso.get("tokens_entrada"), uso.get("tokens_salida"),
            decimal(uso.get("costo_usd"), 6), decimal(d.get("duracion_seg"), 1)]


def imprimir_faltantes(medicion, agente: bool) -> None:
    """Lista los incluidos que no llegaron a los k primeros. Con el agente indica además si
    alguna consulta los trajo (y en qué posición quedaron) o si ninguna los encontró."""
    if not agente:
        for e in medicion.recall.no_encontrados:
            print(f"{'':12}no encontrado: {(e.titulo or e.doi)[:75]} ({e.anio or 's/a'})")
        return
    for f in medicion.faltantes:
        e = f.estudio
        print(f"    no encontrado: {(e.titulo or e.doi)[:60]} ({e.anio or 's/a'}): {f.descripcion()}")


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="recall@k de la búsqueda por palabras clave "
                                                 "(C) o del agente (X)")
    parser.add_argument("revisiones", help="CSV de revisiones publicadas")
    parser.add_argument("incluidos", help="CSV de estudios incluidos")
    parser.add_argument("--metodo", choices=list(METODOS), default="palabras_clave",
                        help="palabras_clave (C, por defecto) o agente (X)")
    parser.add_argument("--repeticiones", type=int, default=1,
                        help="ejecuciones del agente por revisión (la hipótesis usa 3)")
    parser.add_argument("--semilla", type=int, default=1,
                        help="semilla de la 1.ª repetición; la repetición r usa semilla + r - 1")
    parser.add_argument("--k", type=int, default=100, help="resultados considerados (por defecto 100)")
    parser.add_argument("--revision", action="append", default=[],
                        help="medir solo esta revisión (se puede repetir)")
    parser.add_argument("--mostrar-faltantes", action="store_true",
                        help="lista los estudios incluidos que la búsqueda no encontró")
    args = parser.parse_args(argumentos)

    if args.repeticiones < 1:
        print("--repeticiones debe ser al menos 1")
        return 1
    agente = args.metodo == "agente"
    if not agente and args.repeticiones > 1:
        print("La búsqueda por palabras clave no usa LLM y siempre da el mismo resultado: "
              "se ejecuta una vez por revisión.")
        args.repeticiones = 1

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

    llm = None
    if agente:
        try:
            llm = ClienteLLM()
        except ErrorConfiguracionLLM as e:
            print(e)
            print("Completa el LLM en el .env y prueba la conexión con: python -m evaluador.probar_llm")
            return 1
        descripcion = llm.descripcion()
        print(f"Modelo: {descripcion['modelo']} ({descripcion['base_url']}), "
              f"{args.repeticiones} repetición(es) por revisión")

    carpeta = (config.CARPETA_REGISTROS / "experimentos"
               / f"{args.metodo}_k{args.k}_{datetime.now():%Y%m%d_%H%M%S}")
    carpeta.mkdir(parents=True, exist_ok=True)
    cliente = ClienteHTTP()

    if not agente:
        print(f"\n{'Revisión':<10}{'Incluidos':>10}{'Encontrados':>13}"
              f"{'Recall@' + str(args.k):>12}  Búsqueda")
    mediciones = []
    # resumen.csv se escribe fila a fila: si un experimento largo se interrumpe, lo avanzado
    # queda guardado. Punto y coma y coma decimal: Excel en español lo abre en columnas.
    with open(carpeta / "resumen.csv", "w", newline="", encoding="utf-8-sig") as resumen:
        escritor = csv.writer(resumen, delimiter=";")
        escritor.writerow(["revision", "repeticion", "incluidos", "encontrados",
                           f"recall_at_{args.k}", "busqueda_completa"]
                          + (COLUMNAS_AGENTE if agente else []))
        for revision in revisiones:
            for repeticion in range(1, args.repeticiones + 1):
                opciones = {}
                if agente:
                    semilla = args.semilla + repeticion - 1
                    opciones = {"llm": llm, "semilla": semilla, "progreso": print}
                    print(f"\n{revision.id}, repetición {repeticion} de {args.repeticiones} "
                          f"(semilla {semilla})")
                m = medir_revision(revision, k=args.k, metodo=args.metodo, cliente=cliente,
                                   repeticion=repeticion, **opciones)
                mediciones.append(m)
                (carpeta / f"{revision.id}_rep{repeticion}.json").write_text(
                    json.dumps(m.a_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
                escritor.writerow([m.revision.id, m.repeticion, m.recall.total_referencia,
                                   len(m.recall.encontrados), decimal(m.recall.recall),
                                   "si" if m.busqueda.completa else "no"]
                                  + (columnas_agente(m) if agente else []))
                resumen.flush()
                if agente:
                    ubicados = sum(1 for f in m.faltantes if f.posicion is not None)
                    print(f"  recall@{args.k} = {m.recall.recall:.2f} ({len(m.recall.encontrados)} "
                          f"de {m.recall.total_referencia} incluidos"
                          + (f"; {ubicados} más {'quedó' if ubicados == 1 else 'quedaron'} después "
                             f"del puesto {args.k}" if ubicados else "")
                          + f"); búsqueda {estado_busqueda(m)}")
                else:
                    print(f"{revision.id:<10}{m.recall.total_referencia:>10}"
                          f"{len(m.recall.encontrados):>13}{m.recall.recall:>12.2f}  "
                          f"{estado_busqueda(m)}")
                if args.mostrar_faltantes:
                    imprimir_faltantes(m, agente)

    por_revision = recall_por_revision(mediciones)
    with open(carpeta / "por_revision.csv", "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["revision", "ejecuciones", "completas", f"recall_at_{args.k}"])
        for revision in revisiones:
            propias = [m for m in mediciones if m.revision.id == revision.id]
            escritor.writerow([revision.id, len(propias), sum(m.busqueda.completa for m in propias),
                               decimal(por_revision.get(revision.id))])

    print()
    if args.repeticiones > 1:
        print(f"{'Revisión':<10}{'Completas':>10}{'Recall@' + str(args.k) + ' (mediana)':>24}")
        for revision in revisiones:
            completas = sum(m.busqueda.completa for m in mediciones if m.revision.id == revision.id)
            valor = por_revision.get(revision.id)
            print(f"{revision.id:<10}{completas:>10}{'-' if valor is None else f'{valor:.2f}':>24}")
        print()
    mediana = mediana_recall(mediciones)
    if mediana is not None:
        print(f"Mediana del recall@{args.k} (solo búsquedas completas): {mediana:.2f}")
    incompletas = sum(not m.busqueda.completa for m in mediciones)
    if incompletas:
        print(f"{incompletas} búsqueda(s) incompleta(s): vuelve a ejecutarlas antes de usarlas. "
              "La caché evita repetir las consultas a las fuentes que sí respondieron.")
    if llm is not None:
        uso = llm.uso_total
        costo = "sin precios en el .env" if uso.costo_usd is None else f"US$ {uso.costo_usd:.4f}"
        print(f"Uso del LLM: {uso.llamadas} llamadas, {uso.tokens_entrada} tokens de entrada y "
              f"{uso.tokens_salida} de salida; costo estimado: {costo}")
        modelos = sorted({mod for m in mediciones for mod in m.busqueda.detalle.get("modelos_respuesta", [])})
        if len(modelos) > 1:
            print(f"ATENCIÓN: respondieron modelos distintos ({', '.join(modelos)}). "
                  "Revisa si el proveedor cambió la versión durante el experimento (RNF-02).")
    print(f"Resultados guardados en {carpeta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
