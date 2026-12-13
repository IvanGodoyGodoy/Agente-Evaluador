"""Información que el trabajo reporta sobre su proceso de búsqueda (RF-02).

Se extrae con reglas, sin LLM: la sección de método o de estrategia de búsqueda, las bases
de datos que se nombran, las fechas o períodos, las ecuaciones de búsqueda y si menciona
criterios de inclusión y exclusión y la declaración PRISMA. Es la base de la lista de
verificación PRISMA-S (RF-13), que decidirá qué elementos se consideran informados.
"""

import re

from evaluador.ingesta.lectura import Parrafo
from evaluador.modelos import InformacionBusqueda

TITULO_METODO = re.compile(
    r"metodolog[ií]a|\bm[eé]todos?\b|materiales?\s+y\s+m[eé]todos|estrategia\s+de\s+b[uú]squeda"
    r"|b[uú]squeda\s+(bibliogr[aá]fica|de\s+(la\s+)?(informaci[oó]n|literatura)|sistem[aá]tica)"
    r"|fuentes\s+de\s+(informaci[oó]n|datos)|bases?\s+de\s+datos|selecci[oó]n\s+de\s+(los\s+)?(estudios|art[ií]culos)"
    r"|criterios\s+de\s+(inclusi[oó]n|exclusi[oó]n|elegibilidad)|search\s+strategy|\bmethods?\b"
    r"|methodology|eligibility\s+criteria|information\s+sources", re.IGNORECASE)
# Títulos que cierran la sección de método aunque no lleven número.
OTRA_SECCION = re.compile(
    r"^\s*(introducci[oó]n|marco\s+(te[oó]rico|conceptual)|antecedentes|resultados?|hallazgos"
    r"|discusi[oó]n|conclusi[oó]n(es)?|limitaciones|referencias|bibliograf[ií]a|anexos?"
    r"|ap[eé]ndices?|agradecimientos|resumen|abstract|introduction|results|findings|discussion"
    r"|conclusions?|references)\b", re.IGNORECASE)
NUMERADO = re.compile(r"^\s*(\d+(\.\d+)*|[IVX]+)[.)]?\s+\S")
PALABRAS_BUSQUEDA = re.compile(r"b[uú]squeda|se\s+busc[oó]|bases?\s+de\s+datos|search(ed)?\b",
                               re.IGNORECASE)

# Nombre que se informa: patrón. Los que pueden confundirse con palabras comunes
# («ERIC», «BVS») exigen mayúsculas.
BASES = {
    "PubMed": r"(?i:pub\s?med)", "MEDLINE": r"(?i:medline)", "Scopus": r"(?i:scopus)",
    "Web of Science": r"(?i:web\s+of\s+science)|\bWoS\b", "SciELO": r"(?i:scielo)",
    "LILACS": r"(?i:lilacs)", "Google Académico": r"(?i:google\s+(acad[eé]mico|scholar))",
    "ERIC": r"\bERIC\b", "PsycINFO": r"(?i:psyc\s?info)", "CINAHL": r"(?i:cinahl)",
    "Embase": r"(?i:embase)", "Cochrane": r"(?i:cochrane)", "IEEE Xplore": r"(?i:ieee\s+xplore)",
    "ACM Digital Library": r"(?i:acm\s+digital)", "Dialnet": r"(?i:dialnet)",
    "Redalyc": r"(?i:redalyc)", "ScienceDirect": r"(?i:science\s?direct)",
    "SpringerLink": r"(?i:springer\s?link)", "Taylor & Francis": r"(?i:taylor\s*(&|and|y)\s*francis)",
    "Wiley": r"(?i:wiley\s+online)", "DOAJ": r"\bDOAJ\b", "EBSCO": r"(?i:ebsco)",
    "ProQuest": r"(?i:proquest)", "BVS": r"\bBVS\b|(?i:biblioteca\s+virtual\s+(en|de)\s+salud)",
    "Latindex": r"(?i:latindex)", "Semantic Scholar": r"(?i:semantic\s+scholar)",
    "OpenAlex": r"(?i:openalex)", "Epistemonikos": r"(?i:epistemonikos)",
}
MESES = r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre|january|february|march|april|may|june|july|august|september|october|november|december)"
FECHAS = re.compile(
    rf"\b\d{{1,2}}\s+de\s+{MESES}\s+(de\s+|del\s+)?\d{{4}}\b|\b{MESES}\s+(de\s+|del\s+)?\d{{4}}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{4}\b"
    r"|\b((entre|desde)\s+(el\s+(año\s+)?)?)?(19|20)\d{2}\s*(-|–|a|al|y|hasta)\s*(19|20)\d{2}\b"
    r"|\b(entre|desde|hasta|a\s+partir\s+de)\s+(el\s+(año\s+)?)?(19|20)\d{2}\b"
    r"|[úu]ltimos\s+\d{1,2}\s+años|\blast\s+\d{1,2}\s+years", re.IGNORECASE)
OPERADOR = re.compile(r"(\"[^\"]{2,60}\"|“[^”]{2,60}”|\(|\b[\w*-]{2,})\s+(AND|OR|NOT|Y|O)\s+"
                      r"(\"|“|\(|\b[\w*-]{2,})")
INCLUSION = re.compile(r"criterios?\s+de\s+inclusi[oó]n|inclusion\s+criteria|se\s+incluyeron", re.IGNORECASE)
EXCLUSION = re.compile(r"criterios?\s+de\s+exclusi[oó]n|exclusion\s+criteria|se\s+excluyeron", re.IGNORECASE)
PRISMA = re.compile(r"\bPRISMA\b")


def seccion_de_metodo(parrafos: list[Parrafo]) -> list[str]:
    """Párrafos bajo títulos de método o búsqueda, hasta el siguiente título de otro tipo.

    Dentro del método, un título sin número que no es el de otra sección no la cierra: puede
    ser el encabezado en negrita de una tabla en un PDF o un subtítulo como «Participantes»."""
    textos, dentro = [], False
    for p in parrafos:
        if p.titulo:
            if TITULO_METODO.search(p.texto):
                dentro = True
            elif not dentro or NUMERADO.match(p.texto) or OTRA_SECCION.match(p.texto):
                dentro = False
            continue
        if dentro:
            textos.append(p.texto)
    return textos


def texto_del_proceso(parrafos: list[Parrafo], anexos: list[Parrafo] = ()) -> str:
    """Texto desde el primer título de método hasta el final, con los anexos y sin la lista
    de referencias. Si no hay un título de método, se usa todo el trabajo."""
    inicio = next((i for i, p in enumerate(parrafos)
                   if p.titulo and TITULO_METODO.search(p.texto)), 0)
    return "\n".join(p.texto for p in [*parrafos[inicio:], *anexos])


def extraer_busqueda(parrafos: list[Parrafo], anexos: list[Parrafo] = ()) -> InformacionBusqueda:
    """`parrafos` son los anteriores a la sección de referencias, y `anexos`, los posteriores."""
    textos = seccion_de_metodo(parrafos)
    encontrada = bool(textos)
    if not textos:
        textos = [p.texto for p in parrafos
                  if not p.titulo and (PALABRAS_BUSQUEDA.search(p.texto)
                                       or any(re.search(r, p.texto) for r in BASES.values()))]
    texto = "\n".join(textos)
    bases = [nombre for nombre, patron in BASES.items() if re.search(patron, texto)]
    fechas = list(dict.fromkeys(m.group(0) for m in FECHAS.finditer(texto)))
    ecuaciones = list(dict.fromkeys(_frase(t, m.start()) for t in textos
                                    for m in OPERADOR.finditer(t)))
    return InformacionBusqueda(
        texto=texto, texto_proceso=texto_del_proceso(parrafos, anexos),
        seccion_encontrada=encontrada, bases_de_datos=bases, fechas=fechas,
        ecuaciones=ecuaciones, criterios_inclusion=bool(INCLUSION.search(texto)),
        criterios_exclusion=bool(EXCLUSION.search(texto)), menciona_prisma=bool(PRISMA.search(texto)))


def _frase(texto: str, posicion: int, maximo: int = 300) -> str:
    """La frase del texto que contiene la posición indicada, recortada."""
    corte = max(texto.rfind(". ", 0, posicion), texto.rfind(": ", 0, posicion))
    inicio = corte + 2 if corte != -1 else 0
    fin = texto.find(". ", posicion)
    frase = texto[inicio:fin if fin != -1 else len(texto)].strip()
    return frase[:maximo]
