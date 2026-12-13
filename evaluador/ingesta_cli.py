"""Ingesta de un trabajo y su lista PRISMA-S desde la línea de comandos (RF-01 a RF-03, RF-13).

Uso (con el entorno virtual activado):
    python -m evaluador.ingesta_cli trabajo.docx [--pregunta "…"] [--usar-llm]

Acepta Word (.docx), PDF y texto (.txt, .md). Guarda en registros/ingesta/:
  - <trabajo>_<fecha>.json: la pregunta, las referencias, la información de búsqueda y
    la lista PRISMA-S, con la frase que respalda cada ítem informado;
  - <trabajo>_<fecha>_referencias.json: las referencias en el formato que lee
    verificar_cli, para verificarlas a continuación.

Sin --usar-llm no se envía nada al LLM: la pregunta se busca solo con reglas. Con
--usar-llm, y solo si las reglas no la encuentran, se envían al LLM los fragmentos
anonimizados que anuncian la pregunta o el objetivo (RNF-07).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from evaluador import config
from evaluador.ingesta import ErrorLectura, ingresar_trabajo, resumen_estilos
from evaluador.metricas.prisma_s import describir, evaluar_prisma_s
from evaluador.servicios.llm import ClienteLLM, ErrorConfiguracionLLM

NOMBRE_FORMATO = {"docx": "Word", "pdf": "PDF", "texto": "texto"}
NOMBRE_METODO = {"reglas": "encontrada con reglas", "llm": "extraída con el LLM",
                 "indicada": "indicada a mano", "no encontrada": "no encontrada"}


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingesta de un trabajo (Word, PDF o texto)")
    parser.add_argument("archivo", help="trabajo en .docx, .pdf, .txt o .md")
    parser.add_argument("--pregunta", help="pregunta de investigación, si se conoce (por "
                                           "ejemplo, la que se le dio a una herramienta de IA)")
    parser.add_argument("--usar-llm", action="store_true",
                        help="si las reglas no encuentran la pregunta, pedirla al LLM con "
                             "fragmentos anonimizados del trabajo")
    args = parser.parse_args(argumentos)

    llm = None
    if args.usar_llm and not args.pregunta:
        try:
            llm = ClienteLLM()
        except ErrorConfiguracionLLM as e:
            print(e)
            return 1
        print(f"Si las reglas no encuentran la pregunta, se enviarán a {llm.config.modelo} solo "
              "los fragmentos anonimizados que la anuncian.")
    try:
        trabajo = ingresar_trabajo(args.archivo, llm=llm, pregunta=args.pregunta)
    except ErrorLectura as e:
        print(f"No se pudo leer el trabajo: {e}")
        return 1

    refs = trabajo.referencias
    print(f"\nTrabajo: {trabajo.archivo} ({NOMBRE_FORMATO[trabajo.formato]})")
    print(f"Pregunta de investigación ({NOMBRE_METODO[trabajo.pregunta_metodo]}): "
          f"{trabajo.pregunta or '-'}")
    print(f"Referencias: {len(refs)} (con DOI: {sum(bool(r.doi) for r in refs)}, "
          f"con título: {sum(bool(r.titulo) for r in refs)}, "
          f"con año: {sum(r.anio is not None for r in refs)})"
          + (f". Estilos: {resumen_estilos(trabajo)}" if refs else ""))
    for i, (r, estilo) in enumerate(zip(refs, trabajo.estilos), start=1):
        if (not r.titulo and not r.doi) or estilo == "generico":
            print(f"  revisar [{i:02d}]: {r.texto_original[:90]}")
    b = trabajo.busqueda
    print("Búsqueda informada: "
          f"bases {', '.join(b.bases_de_datos) or '-'}; fechas {', '.join(b.fechas) or '-'}; "
          f"ecuaciones {len(b.ecuaciones)}; criterios de inclusión {'sí' if b.criterios_inclusion else 'no'}, "
          f"de exclusión {'sí' if b.criterios_exclusion else 'no'}; "
          f"PRISMA {'sí' if b.menciona_prisma else 'no'}")
    for aviso in trabajo.advertencias:
        print(f"Aviso: {aviso}")
    prisma_s = evaluar_prisma_s(b)
    print()
    for linea in describir(prisma_s):
        print(linea)

    carpeta = config.CARPETA_REGISTROS / "ingesta"
    carpeta.mkdir(parents=True, exist_ok=True)
    base = f"{Path(args.archivo).stem}_{datetime.now():%Y%m%d_%H%M%S}"
    datos = {**trabajo.a_dict(), "transparencia_prisma_s": prisma_s.a_dict()}
    (carpeta / f"{base}.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    # Mismo formato que ejemplos/referencias_ejemplo.json; los campos con "_" son notas.
    para_verificar = [{"_numero": i, "_estilo": estilo, **vars(r)}
                      for i, (r, estilo) in enumerate(zip(refs, trabajo.estilos), start=1)]
    salida_refs = carpeta / f"{base}_referencias.json"
    salida_refs.write_text(json.dumps(para_verificar, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultado guardado en {carpeta / (base + '.json')}")
    print("Para verificar las referencias:")
    print(f"  python -m evaluador.verificar_cli {salida_refs}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
