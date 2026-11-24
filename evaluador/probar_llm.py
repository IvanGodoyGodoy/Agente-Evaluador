"""Prueba la conexión con el LLM configurado en el .env, con una consulta mínima.

Uso (con el entorno virtual activado):
    python -m evaluador.probar_llm

Muestra el proveedor, el modelo que respondió, los tokens, el costo estimado y el tiempo.
No muestra la clave. Conviene ejecutarlo cada vez que se cambia de proveedor.
"""

import sys

from evaluador.servicios.llm import ClienteLLM, ErrorConfiguracionLLM, ErrorLLM

MENSAJES = [
    {"role": "system", "content": "Responde solo con un objeto json."},
    {"role": "user", "content": 'Responde exactamente con este json: {"ok": true}'},
]


def main(argumentos: list[str] | None = None) -> int:
    try:
        llm = ClienteLLM()
    except ErrorConfiguracionLLM as e:
        print(e)
        return 1
    c = llm.config
    print(f"Proveedor: {c.base_url}")
    print(f"Modelo: {c.modelo}")
    print(f"Clave: {'configurada (no se muestra)' if c.api_key else 'vacía (válido solo para Ollama)'}")
    print(f"Parámetros: {c.parametros()}")
    print("Enviando una consulta de prueba...")
    try:
        datos, respuesta = llm.completar_json(MENSAJES, etiqueta={"etapa": "prueba_conexion"})
    except ErrorLLM as e:
        print(f"No funcionó: {e}")
        return 1
    print(f"Respuesta: {respuesta.texto.strip()[:200]}")
    version = f" (huella del servidor: {respuesta.huella})" if respuesta.huella else ""
    print(f"Modelo que respondió: {respuesta.modelo or 'no informado'}{version}")
    uso = respuesta.uso
    costo = ("sin precios en el .env" if uso.costo_usd is None
             else f"US$ {uso.costo_usd:.6f}")
    print(f"Tokens: {uso.tokens_entrada} de entrada y {uso.tokens_salida} de salida. "
          f"Costo estimado: {costo}. Tiempo: {respuesta.duracion_seg} s.")
    if not (isinstance(datos, dict) and datos.get("ok") is True):
        print("El modelo respondió, pero no con el JSON pedido. Prueba otro modelo o activa "
              "LLM_MODO_JSON si el proveedor lo admite.")
        return 1
    print("La conexión funciona. Cada llamada queda registrada en registros/llm.jsonl.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
