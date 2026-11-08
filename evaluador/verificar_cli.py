"""Verifica una lista de referencias desde la línea de comandos.

Uso (con el entorno virtual activado):
    python -m evaluador.verificar_cli ejemplos/referencias_ejemplo.json

Guarda los resultados en registros/resultados_verificacion.json.
"""

import json
import sys
from pathlib import Path

from evaluador import config
from evaluador.modelos import Referencia
from evaluador.verificacion.verificador import Verificador


def main() -> None:
    if len(sys.argv) != 2:
        print("Uso: python -m evaluador.verificar_cli <archivo_referencias.json>")
        sys.exit(1)

    datos = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    # Los campos que empiezan con "_" son notas y no se usan.
    referencias = [Referencia(**{k: v for k, v in r.items() if not k.startswith("_")})
                   for r in datos]
    verificador = Verificador()

    resultados = []
    for i, ref in enumerate(referencias, start=1):
        r = verificador.verificar(ref)
        resultados.append(r.a_dict())
        extra = f" (difiere: {', '.join(r.campos_distintos)})" if r.campos_distintos else ""
        print(f"[{i:02d}] {r.estado.value.upper():28s}{extra}")
        print(f"     {ref.texto_original[:90]}")
        if r.registro:
            print(f"     -> {r.registro.fuente}: {r.registro.titulo[:80]} ({r.registro.anio})")
        if r.alertas:
            print(f"     alertas: {', '.join(r.alertas)}")
        if r.detalle:
            print(f"     {r.detalle}")

    salida = config.CARPETA_REGISTROS / "resultados_verificacion.json"
    salida.write_text(json.dumps(resultados, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultados guardados en {salida}")


if __name__ == "__main__":
    main()
