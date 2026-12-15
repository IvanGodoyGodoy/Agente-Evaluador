"""Verifica una lista de referencias y calcula la fiabilidad de la citación y la diversidad
de las fuentes (RF-04 a RF-06, RF-12, RF-14).

Uso (con el entorno virtual activado):
    python -m evaluador.verificar_cli ejemplos/referencias_ejemplo.json

Acepta el archivo de referencias que guarda ingesta_cli. Guarda en
registros/resultados_verificacion.json el resultado de cada referencia, la fiabilidad de
la citación del trabajo (las tasas de referencias no encontradas y con metadatos
incorrectos) y la diversidad de sus fuentes según OpenAlex (idioma, acceso abierto y país
de la institución del primer autor).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from evaluador import config
from evaluador.metricas import citacion, diversidad
from evaluador.modelos import Referencia
from evaluador.servicios.cliente_http import ClienteHTTP
from evaluador.verificacion.verificador import Verificador


def leer_referencias(ruta: Path) -> list[Referencia]:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    # Los campos que empiezan con "_" son notas y no se usan.
    return [Referencia(**{k: v for k, v in r.items() if not k.startswith("_")}) for r in datos]


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica las referencias de un trabajo y "
                                                 "calcula la fiabilidad de su citación y la "
                                                 "diversidad de sus fuentes")
    parser.add_argument("archivo", help="JSON con las referencias, como el que guarda ingesta_cli")
    args = parser.parse_args(argumentos)
    ruta = Path(args.archivo)
    try:
        referencias = leer_referencias(ruta)
    except FileNotFoundError:
        print(f"No existe el archivo {ruta}")
        return 1
    except (json.JSONDecodeError, TypeError, AttributeError) as e:
        print(f"El archivo {ruta} no tiene el formato de una lista de referencias: {e}")
        return 1

    cliente = ClienteHTTP()
    verificador = Verificador(cliente)
    resultados = []
    for i, ref in enumerate(referencias, start=1):
        r = verificador.verificar(ref)
        resultados.append(r)
        extra = f" (difiere: {', '.join(r.campos_distintos)})" if r.campos_distintos else ""
        print(f"[{i:02d}] {r.estado.value.upper():28s}{extra}")
        print(f"     {ref.texto_original[:90]}")
        if r.registro:
            print(f"     -> {r.registro.fuente}: {r.registro.titulo[:80]} ({r.registro.anio})")
        if r.alertas:
            print(f"     alertas: {', '.join(r.alertas)}")
        if r.detalle:
            print(f"     {r.detalle}")

    fiabilidad = citacion.calcular_fiabilidad(resultados)
    print()
    for linea in citacion.describir(fiabilidad):
        print(linea)
    fuentes = diversidad.calcular_diversidad(resultados, cliente)
    print()
    for linea in diversidad.describir(fuentes):
        print(linea)

    salida = config.CARPETA_REGISTROS / "resultados_verificacion.json"
    salida.parent.mkdir(parents=True, exist_ok=True)
    datos = {"archivo": str(ruta), "fecha": datetime.now().isoformat(timespec="seconds"),
             "fiabilidad_citacion": fiabilidad.a_dict(), "diversidad_fuentes": fuentes.a_dict(),
             "resultados": [r.a_dict() for r in resultados]}
    salida.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultados guardados en {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
