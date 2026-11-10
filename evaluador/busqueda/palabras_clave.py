"""Extracción determinista de palabras clave desde la pregunta de investigación.

La usa la búsqueda de referencia (C): no interviene ningún LLM. Se eliminan las
palabras vacías y los términos genéricos de investigación con una regla fija, igual
para todas las preguntas, en español e inglés. Así la consulta no queda tan
restringida que devuelva muy pocos resultados (OpenAlex combina las palabras con AND).
"""

import re

from evaluador.verificacion.comparador import normalizar

# Palabras vacías (artículos, preposiciones, pronombres, verbos auxiliares, interrogativos).
PALABRAS_VACIAS_EN = set("""
a about above after again against all am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further
had has have having he her here hers him his how i if in into is it its itself just may me
might more most must my no nor not of off on once only or other our ours out over own same
she should so some such than that the their them then there these they this those through to
too under until up very was we were what when where which while who whom why will with would
you your among across within without versus vs whether
""".split())

PALABRAS_VACIAS_ES = set("""
a al algo algun alguna algunas alguno algunos ante antes como con contra cual cuales cuando
cuanto de del desde donde durante e el ella ellas ellos en entre era es esa esas ese eso esos
esta estan estas este esto estos existe existen fue fueron ha han hay la las le les lo los
mas me mi mis muy ni no nos o otra otras otro otros para pero por puede pueden que quien
quienes se sea segun ser si sido sin sobre son su sus tambien tiene tienen u un una unas uno
unos y ya cuya cuyo
""".split())

# Términos genéricos de investigación: aparecen en casi cualquier pregunta y, combinados
# con AND, restringen la búsqueda sin aportar al tema.
TERMINOS_GENERICOS = set("""
effect effects effectiveness impact impacts influence association associations associated
relationship relationships relation role use using evidence study studies research
literature review reviews systematic current existing available
efecto efectos efectividad impacto impactos influencia relacion relaciones asociacion
asociaciones asociado asociados rol papel uso utilizacion evidencia estudio estudios
investigacion investigaciones revision revisiones sistematica sistematicas literatura actual
""".split())

DESCARTADAS = PALABRAS_VACIAS_EN | PALABRAS_VACIAS_ES | TERMINOS_GENERICOS

# Separa en palabras: todo lo que no sea letra (con tildes) o número corta la palabra.
# Los guiones también separan: "mindfulness-based" -> "mindfulness", "based".
SEPARADOR = re.compile(r"[^\wáéíóúüñÁÉÍÓÚÜÑ]+|_")


def extraer_palabras_clave(pregunta: str) -> list[str]:
    """'¿Cuál es el efecto de la gamificación en la motivación?' -> ['gamificación', 'motivación'].

    Conserva las tildes y el orden de aparición, y no repite palabras.
    """
    palabras: list[str] = []
    vistas: set[str] = set()
    for palabra in SEPARADOR.split(pregunta):
        normalizada = normalizar(palabra)
        if not normalizada or normalizada in DESCARTADAS or normalizada in vistas:
            continue
        vistas.add(normalizada)
        palabras.append(palabra.lower())
    return palabras
