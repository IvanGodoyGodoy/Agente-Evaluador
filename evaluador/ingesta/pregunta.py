"""Extracción de la pregunta de investigación del trabajo (RF-02).

Primero se busca con reglas: un párrafo que anuncia la pregunta de investigación y
contiene una pregunta formulada («¿…?»). Solo si las reglas no la encuentran, y si el
usuario lo autoriza, se recurre al LLM, que es una de las dos tareas en que la tesis lo
utiliza. Al LLM se envían solo los fragmentos candidatos (a lo más cinco párrafos),
anonimizados: sin correos, RUT, teléfonos ni nombres que sigan a «Autor:» o «Estudiante:»
(RNF-07). Nunca se envía el documento completo.
"""

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from evaluador.ingesta.lectura import Parrafo
from evaluador.servicios.llm import ErrorFormatoLLM, ErrorLLM, ModeloLenguaje

ANUNCIA_PREGUNTA = re.compile(
    r"pregunta\s+(de\s+(la\s+)?investigaci[oó]n|cl[ií]nica|pico|orientadora|de\s+(la\s+)?revisi[oó]n)"
    r"|research\s+question|review\s+question", re.IGNORECASE)
ANUNCIA_OBJETIVO = re.compile(
    r"objetivo\s+(general|de\s+(esta|la|este)\s+(revisi[oó]n|investigaci[oó]n|estudio|trabajo))"
    r"|el\s+objetivo\s+(es|fue|de)|prop[oó]sito\s+de\s+(esta|la|este)"
    r"|\b(this|the)\s+(review|study)\s+aims?|the\s+aim\s+of\s+this|objective\s+of\s+this",
    re.IGNORECASE)
PREGUNTA_FORMULADA = re.compile(r"¿[^¿?]{10,500}\?|(?<![¿\w])[A-Z][^?.!¿]{15,400}\?")
MAXIMO_FRAGMENTOS = 5

SISTEMA = """\
Eres un asistente que analiza trabajos académicos de revisión sistemática. Recibirás \
algunos fragmentos de un trabajo y tu tarea es identificar su pregunta de investigación.

Reglas:
- Si un fragmento contiene la pregunta de investigación formulada como pregunta, cópiala \
textualmente y marca "explicita": true.
- Si no hay una pregunta formulada, pero sí el objetivo de la revisión, redacta la pregunta \
que corresponde a ese objetivo usando solo los elementos que menciona (población, \
intervención o exposición y resultado), sin agregar otros, y marca "explicita": false.
- Si los fragmentos no permiten identificarla, responde con "pregunta": "".

Responde solo con un objeto json con esta estructura:
{"pregunta": "...", "explicita": true, "fragmento": 1}"""


@dataclass
class ResultadoPregunta:
    pregunta: str = ""
    metodo: str = "no encontrada"   # "reglas", "llm", "indicada" o "no encontrada"
    explicita: bool | None = None    # True si aparece formulada en el trabajo
    fragmento: str = ""              # párrafo del que se obtuvo
    advertencia: str = ""


# ---------------------------------------------------------------------- anonimización
def anonimizar(texto: str) -> str:
    """Quita los datos personales que pueden aparecer en un fragmento (RNF-07)."""
    texto = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[CORREO]", texto)
    texto = re.sub(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b", "[RUT]", texto)
    texto = re.sub(r"(\+?56\s?)?\b9\s?\d{4}\s?\d{4}\b", "[TELÉFONO]", texto)
    texto = re.sub(r"\b\d{7,}\b", "[NÚMERO]", texto)
    texto = re.sub(r"(?i)\b(autor(es|a|as)?|estudiantes?|alumn[oa]s?|nombres?|integrantes?|"
                   r"profesor(es|a)?|docentes?)\s*:\s*[^\n.;]+", r"\1: [NOMBRE]", texto)
    return texto


# ---------------------------------------------------------------------- reglas
def candidatos(parrafos: list[Parrafo]) -> list[str]:
    """Párrafos que anuncian la pregunta o el objetivo, o que contienen una pregunta; también
    el párrafo que sigue a un título como «Pregunta de investigación»."""
    puntuados = []
    for i, p in enumerate(parrafos):
        if p.titulo:
            if ANUNCIA_PREGUNTA.search(p.texto) and i + 1 < len(parrafos):
                puntuados.append((4, i + 1))
            continue
        puntaje = (3 * bool(ANUNCIA_PREGUNTA.search(p.texto))
                   + 2 * bool(PREGUNTA_FORMULADA.search(p.texto))
                   + bool(ANUNCIA_OBJETIVO.search(p.texto)))
        if puntaje:
            puntuados.append((puntaje, i))
    mejores = {}
    for puntaje, i in puntuados:
        mejores[i] = max(puntaje, mejores.get(i, 0))
    elegidos = sorted(mejores, key=lambda i: (-mejores[i], i))[:MAXIMO_FRAGMENTOS]
    return [parrafos[i].texto for i in sorted(elegidos)]


def por_reglas(parrafos: list[Parrafo]) -> ResultadoPregunta | None:
    for i, p in enumerate(parrafos):
        anuncia = ANUNCIA_PREGUNTA.search(p.texto)
        if anuncia and not p.titulo:
            pregunta = PREGUNTA_FORMULADA.search(p.texto[anuncia.start():])
            if pregunta:
                return ResultadoPregunta(pregunta.group(0).strip(), "reglas", True, p.texto)
        if anuncia and p.titulo and i + 1 < len(parrafos):
            pregunta = PREGUNTA_FORMULADA.search(parrafos[i + 1].texto)
            if pregunta:
                return ResultadoPregunta(pregunta.group(0).strip(), "reglas", True,
                                         parrafos[i + 1].texto)
    return None


# ---------------------------------------------------------------------- LLM
def validar(datos, cantidad: int) -> dict:
    if not isinstance(datos, dict) or not isinstance(datos.get("pregunta", ""), str):
        raise ErrorFormatoLLM('se esperaba {"pregunta": "...", "explicita": ..., "fragmento": ...}')
    fragmento = datos.get("fragmento")
    try:
        fragmento = int(fragmento) if fragmento not in (None, "") else None
    except (TypeError, ValueError):
        fragmento = None
    if fragmento is not None and not 1 <= fragmento <= cantidad:
        fragmento = None
    return {"pregunta": " ".join(datos["pregunta"].split()),
            "explicita": bool(datos.get("explicita")), "fragmento": fragmento}


def con_llm(fragmentos: list[str], llm: ModeloLenguaje) -> ResultadoPregunta:
    anonimos = [anonimizar(f) for f in fragmentos]
    usuario = "Fragmentos del trabajo:\n\n" + "\n\n".join(
        f"[{i}] {f}" for i, f in enumerate(anonimos, start=1))
    mensajes = [{"role": "system", "content": SISTEMA}, {"role": "user", "content": usuario}]
    datos, _ = llm.completar_json(mensajes, validar=lambda d: validar(d, len(anonimos)),
                                  etiqueta={"etapa": "ingesta_pregunta"})
    if not datos["pregunta"]:
        return ResultadoPregunta(advertencia="el LLM no identificó la pregunta en los fragmentos")
    fragmento = fragmentos[datos["fragmento"] - 1] if datos["fragmento"] else ""
    resultado = ResultadoPregunta(datos["pregunta"], "llm", datos["explicita"], fragmento)
    # Si el LLM dice que la copió del texto, se comprueba que de verdad esté ahí.
    if resultado.explicita and max(
            (fuzz.partial_ratio(datos["pregunta"].lower(), f.lower()) for f in anonimos),
            default=0) < 90:
        resultado.explicita = False
        resultado.advertencia = ("el LLM indicó que la pregunta aparece en el trabajo, pero no "
                                 "se encontró textual: se marca como redactada a partir del objetivo")
    elif not resultado.explicita:
        resultado.advertencia = ("el trabajo no formula su pregunta: la redactó el LLM a partir "
                                 "del objetivo; conviene revisarla")
    return resultado


def extraer_pregunta(parrafos: list[Parrafo], llm: ModeloLenguaje | None = None) -> ResultadoPregunta:
    """`parrafos` son los anteriores a la sección de referencias. Con `llm=None` solo se
    usan reglas."""
    encontrada = por_reglas(parrafos)
    if encontrada:
        return encontrada
    fragmentos = candidatos(parrafos)
    if llm is None:
        return ResultadoPregunta(advertencia="no se encontró una pregunta formulada; se puede "
                                             "indicar a mano o autorizar el uso del LLM")
    if not fragmentos:
        return ResultadoPregunta(advertencia="no hay párrafos que anuncien la pregunta o el objetivo")
    try:
        return con_llm(fragmentos, llm)
    except ErrorLLM as e:
        return ResultadoPregunta(advertencia=f"el LLM no respondió: {e}")
