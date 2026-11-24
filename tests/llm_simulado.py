"""LLM simulado para las pruebas: cumple la interfaz ModeloLenguaje sin usar internet.

Reemplazar el proveedor real por este es, además, la prueba de RNF-09: el agente
funciona con cualquier objeto que cumpla la interfaz, sin cambiar su código.
"""

import json
import re

from evaluador.servicios.llm import ErrorLLM, RespuestaLLM, UsoLLM

ESTUDIO = re.compile(r"^\[(\d+)\] (.+)$", re.MULTILINE)


def por_palabra(palabra: str, puntaje: int = 3):
    """Juez simple: puntaje alto si el título contiene la palabra, 0 si no."""
    return lambda titulo: puntaje if palabra in titulo.lower() else 0


class LLMSimulado:
    def __init__(self, planes, juez=por_palabra("mindfulness"), omitir_en_primer_juicio=()):
        self.planes = list(planes)  # respuestas de la etapa de pensar, en orden (o excepciones)
        self.juez = juez            # título -> puntaje, o una excepción para simular una falla
        self.omitir = set(omitir_en_primer_juicio)  # ids que el primer juicio "olvida"
        self.llamadas: list[tuple[str, list[dict], dict]] = []

    def descripcion(self) -> dict:
        return {"base_url": "simulado", "modelo": "simulado", "parametros": {}}

    def completar_json(self, mensajes, validar=None, etiqueta=None):
        etiqueta = etiqueta or {}
        self.llamadas.append((etiqueta.get("etapa", ""), mensajes, etiqueta))
        if etiqueta.get("etapa") == "consultas":
            datos = self.planes.pop(0)
            if isinstance(datos, Exception):
                raise datos
        else:
            if isinstance(self.juez, Exception):
                raise self.juez
            estudios = ESTUDIO.findall(mensajes[-1]["content"])
            primera = sum(1 for etapa, _, _ in self.llamadas if etapa == "juicio") == 1
            datos = {"juicios": [{"id": int(i), "puntaje": self.juez(t), "motivo": "simulado"}
                                 for i, t in estudios
                                 if not (primera and int(i) in self.omitir)]}
        if validar:
            datos = validar(datos)
        return datos, RespuestaLLM(texto=json.dumps(datos, default=str), modelo="simulado-1",
                                   huella="fp_1", uso=UsoLLM(llamadas=1, tokens_entrada=100,
                                                             tokens_salida=10, costo_usd=0.001))

    def juicios(self):
        """Mensajes de usuario enviados en la etapa de juzgar."""
        return [m[-1]["content"] for etapa, m, _ in self.llamadas if etapa == "juicio"]


def plan(*consultas, terminar=False, razonamiento="análisis simulado"):
    return {"razonamiento": razonamiento, "consultas": list(consultas), "terminar": terminar}


def falla(mensaje="HTTP 503: error temporal del proveedor"):
    return ErrorLLM(mensaje)
