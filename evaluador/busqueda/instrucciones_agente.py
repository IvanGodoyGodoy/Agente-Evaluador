"""Instrucciones (prompts) que el agente de búsqueda envía al LLM.

Están separadas de la lógica del agente para poder revisarlas, citarlas en la tesis y
ajustarlas con la prueba piloto sin tocar el resto del código. Los mensajes completos
de cada ejecución quedan en registros/llm.jsonl (RNF-02).
"""

def sistema_consultas(max_palabras: int) -> str:
    """Instrucciones de la etapa de pensar. `max_palabras` viene de config.py."""
    return f"""\
Eres un especialista en búsqueda bibliográfica para revisiones sistemáticas. Tu tarea es \
encontrar, en OpenAlex y Semantic Scholar, los estudios primarios que una revisión \
sistemática incluiría para responder una pregunta de investigación.

Trabajas en ciclos: propones consultas, el sistema las ejecuta en ambas fuentes, juzga la \
pertinencia de los estudios encontrados y te informa el resultado. Con esa información \
decides cómo seguir.

Reglas para escribir las consultas:
- Escríbelas en inglés, aunque la pregunta esté en otro idioma.
- Usa de 2 a {max_palabras} palabras clave, sin operadores booleanos, comillas ni \
paréntesis. Las fuentes devuelven solo los estudios que contienen todas las palabras: cada \
palabra adicional deja fuera estudios pertinentes que usan otros términos. Las consultas \
de más de {max_palabras} palabras se descartan.
- Combina como máximo dos conceptos de la pregunta en cada consulta (por ejemplo, la \
intervención y la población, o la intervención y el resultado). No hace falta que cada \
consulta incluya todos los conceptos, porque después se juzga la pertinencia de cada estudio.
- Varía la terminología entre consultas: sinónimos, siglas, términos más amplios o más \
específicos y, sobre todo, otras formas de nombrar a la población (subgrupos, edades, \
profesiones o contextos) y a la intervención.
- No repitas una consulta ya ejecutada.

Responde solo con un objeto json con esta estructura:
{{"razonamiento": "análisis breve de la pregunta y de lo observado", \
"consultas": ["consulta 1", "consulta 2"], "terminar": false}}"""

SISTEMA_JUICIO = """\
Eres un revisor experto que hace el cribado por título y resumen de una revisión \
sistemática. Para cada estudio de la lista, juzga si podría incluirse en una revisión \
sistemática que responde la pregunta de investigación.

Escala de puntaje:
3 = claramente pertinente: estudia la población, la intervención o exposición y el \
resultado de la pregunta.
2 = probablemente pertinente: coincide en lo principal, aunque falte información o algún \
elemento sea más amplio o algo distinto.
1 = poco pertinente: el tema está relacionado, pero el estudio no responde la pregunta.
0 = no pertinente.

Las revisiones, los metaanálisis, los protocolos, los editoriales y los comentarios \
reciben como máximo 1, porque una revisión sistemática incluye estudios primarios.
Juzga cada estudio por sí mismo, sin considerar su lugar en la lista ni los demás \
estudios. Si un estudio no tiene resumen, júzgalo por su título.

Responde solo con un objeto json con esta estructura, con un juicio por cada estudio:
{"juicios": [{"id": 1, "puntaje": 3, "motivo": "explicación de máximo 12 palabras"}]}"""

# Tipos de documento de OpenAlex que conviene mostrar al juzgar (el resto no se muestra).
TIPOS = {"review": "revisión", "preprint": "preprint", "letter": "carta",
         "editorial": "editorial", "book-chapter": "capítulo de libro",
         "book": "libro", "dissertation": "tesis"}


def _fecha(fecha_limite: str | None) -> str:
    return f"Solo se consideran estudios publicados hasta el {fecha_limite}.\n" if fecha_limite else ""


def mensaje_primeras_consultas(pregunta: str, fecha_limite: str | None, maximo: int) -> str:
    return (f"Pregunta de investigación: {pregunta}\n{_fecha(fecha_limite)}\n"
            f"Analiza los conceptos de la pregunta y propón hasta {maximo} consultas para "
            "comenzar la búsqueda.")


def mensaje_nuevas_consultas(pregunta: str, fecha_limite: str | None, maximo: int,
                             ciclo: int, max_ciclos: int, historial: list[dict],
                             total: int, pertinentes: int,
                             ejemplos_pertinentes: list[str],
                             ejemplos_no_pertinentes: list[str],
                             puede_terminar: bool = True) -> str:
    """historial: una entrada por consulta ejecutada, con encontrados, nuevos y pertinentes.
    Mientras no se cumpla el mínimo de ciclos, no se ofrece la opción de terminar."""
    lineas = [f"Pregunta de investigación: {pregunta}"]
    if fecha_limite:
        lineas.append(_fecha(fecha_limite).rstrip())
    lineas += ["", f"Ciclos completados: {ciclo} de un máximo de {max_ciclos}.", "",
               "Consultas ejecutadas (estudios encontrados, nuevos y nuevos pertinentes):"]
    lineas += [f'- "{h["consulta"]}": {h["encontrados"]} encontrados, {h["nuevos"]} nuevos, '
               f'{h["pertinentes"]} pertinentes' for h in historial]
    lineas += ["", f"En total hay {total} estudios distintos y {pertinentes} fueron juzgados "
               "pertinentes.", ""]
    if ejemplos_pertinentes:
        lineas.append("Estudios juzgados pertinentes (los de mayor puntaje):")
        lineas += [f"- {t}" for t in ejemplos_pertinentes]
    else:
        lineas.append("Todavía no hay estudios juzgados pertinentes.")
    if ejemplos_no_pertinentes:
        lineas += ["", "Estudios del último ciclo juzgados no pertinentes:"]
        lineas += [f"- {t}" for t in ejemplos_no_pertinentes]
    nuevas = (f"{maximo} consultas nuevas que puedan encontrar estudios pertinentes que las "
              "anteriores no encontraron, por ejemplo con otra terminología o con otras formas "
              "de nombrar a la población o a la intervención.")
    if puede_terminar:
        lineas += ["", "Decide si conviene seguir buscando. Si las consultas ya cubren bien la "
                   "pregunta y es poco probable encontrar más estudios pertinentes, responde con "
                   '"terminar": true y una lista de consultas vacía. Si no, propón hasta ' + nuevas]
    else:
        lineas += ["", "En este ciclo todavía no se puede terminar la búsqueda. Propón hasta "
                   + nuevas]
    return "\n".join(lineas)


def recortar(texto: str, maximo: int) -> str:
    """Recorta un texto largo en el último espacio antes del máximo."""
    texto = " ".join(texto.split())
    if len(texto) <= maximo:
        return texto
    return texto[:maximo].rsplit(" ", 1)[0] + " […]"


def mensaje_juicio(pregunta: str, estudios: list[tuple[int, object]], max_resumen: int) -> str:
    """estudios: pares (id, RegistroBibliografico), en el orden en que se presentan."""
    cuantos = "el estudio siguiente" if len(estudios) == 1 else f"los {len(estudios)} estudios siguientes"
    lineas = [f"Pregunta de investigación: {pregunta}", "",
              f"Juzga {cuantos}. Usa como id el número entre corchetes.", ""]
    for numero, registro in estudios:
        datos = []
        if registro.anio:
            datos.append(f"Año: {registro.anio}.")
        if registro.tipo in TIPOS:
            datos.append(f"Tipo: {TIPOS[registro.tipo]}.")
        resumen = recortar(registro.resumen, max_resumen) if registro.resumen else "(no disponible)"
        lineas.append(f"[{numero}] {registro.titulo}")
        if datos:
            lineas.append(" ".join(datos))
        lineas += [f"Resumen: {resumen}", ""]
    return "\n".join(lineas).rstrip()
