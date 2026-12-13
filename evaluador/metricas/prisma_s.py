"""Módulo 5, segunda parte: transparencia de la búsqueda según PRISMA-S (RF-13).

Lista de verificación con los 16 ítems de PRISMA-S (Rethlefsen et al., 2021). Cada ítem se
marca como informado o no informado mediante reglas aplicadas al texto del trabajo desde
la sección de método hasta el final (resultados y anexos incluidos, sin la lista de
referencias), y se guarda la frase que lo respalda. El indicador de transparencia es la
proporción de ítems informados.

Criterios:
- Un ítem cuenta como informado si el trabajo lo menciona, aunque sea para decir que no se
  hizo (por ejemplo, «no se contactó a los autores»): PRISMA-S pide indicar si se hizo.
- Si se informa de forma incompleta, cuenta como informado y la nota lo explica; por
  ejemplo, el total de registros sin el de cada base (ítem 15).
- Los ítems 2, 3, 11 y 12 solo corresponden a algunas revisiones. Como con reglas no se
  puede saber si a un trabajo no le corresponden o si no los informó, cuentan como no
  informados en todos los trabajos por igual.

Son reglas, no comprensión del texto: el resultado se contrasta con el de un revisor
humano en una muestra de trabajos. No se usa el LLM.
"""

import re
from dataclasses import asdict, dataclass, field

from evaluador.ingesta.busqueda_reportada import BASES, MESES, OPERADOR
from evaluador.metricas.citacion import porcentaje
from evaluador.modelos import InformacionBusqueda

NOMBRES = {
    1: "Bases de datos", 2: "Búsqueda simultánea en varias bases", 3: "Registros de estudios",
    4: "Recursos en línea y búsqueda manual", 5: "Búsqueda de citas",
    6: "Contacto con autores o expertos", 7: "Otros métodos",
    8: "Estrategias de búsqueda completas", 9: "Límites y restricciones",
    10: "Filtros de búsqueda", 11: "Trabajo previo", 12: "Actualizaciones",
    13: "Fechas de las búsquedas", 14: "Revisión por pares de la búsqueda",
    15: "Total de registros", 16: "Eliminación de duplicados",
}
# Grupos de PRISMA-S: el número es el primer ítem de cada uno.
SECCIONES = {1: "Fuentes de información y métodos", 8: "Estrategias de búsqueda",
             14: "Revisión por pares", 15: "Gestión de registros"}


def _r(patron: str, flags: int = re.IGNORECASE) -> re.Pattern:
    return re.compile(patron, flags)


# Ítems que se reconocen con una sola expresión.
PATRONES = {
    2: _r(r"\b(EBSCO\s?host|EBSCO|Ovid|ProQuest|BVS|Biblioteca\s+Virtual\s+en\s+Salud"
          r"|Virtual\s+Health\s+Library)\b"),
    3: _r(r"ClinicalTrials\.gov|\bICTRP\b|International\s+Clinical\s+Trials\s+Registry|\bISRCTN\b"
          r"|EU\s+Clinical\s+Trials\s+Register|registros?\s+de\s+(ensayos|estudios)(\s+cl[ií]nicos)?"
          r"|(clinical\s+)?trials?\s+registr(y|ies)|study\s+registr(y|ies)"),
    4: _r(r"google\s+(acad[eé]mico|scholar)|literatura\s+gris|gr[ae]y\s+literature"
          r"|b[uú]squeda\s+manual|hand[- ]?search\w*|sitios\s+web|p[aá]ginas\s+web|\bwebsites?\b"
          r"|actas\s+de\s+(congresos?|conferencias?)|conference\s+proceedings"
          r"|tablas?\s+de\s+contenido|tables?\s+of\s+contents"
          r"|repositorios?\s+(institucional(es)?|de\s+tesis)|OpenGrey|tesis\s+doctorales"),
    5: _r(r"listas?\s+de\s+(las\s+)?referencias|referencias\s+(bibliogr[aá]ficas\s+)?de\s+los\s+"
          r"(estudios|art[ií]culos|trabajos)\s+incluidos|bola\s+de\s+nieve|snowball\w*"
          r"|b[uú]squeda\s+de\s+citas|citation\s+(search\w*|chasing|tracking)|reference\s+lists?"
          r"|(backward|forward)\s+(search\w*|citation\w*)|art[ií]culos\s+que\s+(los\s+)?citan"
          r"|\bcited\s+by\b|citing\s+(articles|references|studies)"),
    6: _r(r"contact\w*\s+(a\s+|con\s+)?(los\s+|las\s+)?(autores|autoras|expertos|expertas"
          r"|investigador\w*|fabricantes|authors|experts|investigators|manufacturers)"
          r"|se\s+escribi\w*\s+a\s+los\s+autores|correspondencia\s+con\s+(los\s+)?autores"
          r"|solicit\w*\s+(informaci[oó]n|datos)(\s+adicional\w*)?\s+a\s+(los\s+)?autores"),
    7: _r(r"otr[oa]s\s+(m[eé]todos|estrategias)\s+de\s+b[uú]squeda|otras\s+fuentes\s+de\s+"
          r"informaci[oó]n|fuentes\s+(de\s+informaci[oó]n\s+)?adicionales|b[uú]squeda\s+"
          r"complementaria|additional\s+(sources|search\s+methods|information\s+sources)"
          r"|other\s+(information\s+sources|search\s+methods)"),
    9: _r(r"\bidiomas?\b|\ben\s+(ingl[eé]s|espa[nñ]ol|portugu[eé]s)\b|\b(english|spanish|portuguese)"
          r"\b|\blanguages?\b|publicad[oa]s?\s+(entre|desde|a\s+partir|en\s+los\s+[uú]ltimos|durante)"
          r"|\bentre\s+(19|20)\d\d\s+y\s+(19|20)\d\d\b|\bdesde\s+(el\s+(año\s+)?)?(19|20)\d\d\b"
          r"|[uú]ltimos\s+\d+\s+a[nñ]os|sin\s+(l[ií]mites|restricciones|filtros)"
          r"|no\s+se\s+(aplic|utiliz|us)\w+\s+(l[ií]mites|restricciones|filtros)"
          r"|filtr\w*\s+(por|de)\s+(a[nñ]o|fecha|idioma|tipo)|\blimit(s|ed|ing)?\s+(to|by)\b"
          r"|\brestrict(ed|ions?)?\s+(to|by|on)\b|\bno\s+(limits|restrictions)\b"),
    # Un filtro publicado (por ejemplo, para ensayos aleatorizados), no un límite de año o idioma.
    10: _r(r"filtros?\s+(de\s+b[uú]squeda\s+)?(validad|publicad|metodol[oó]gic)\w*|search\s+filters?"
           r"|highly\s+sensitive\s+search\s+strateg\w*|clinical\s+queries|\bhedges?\b"
           r"|filtro\s+(de\s+(la\s+)?)?Cochrane|SIGN\s+filters?"),
    11: _r(r"estrategias?\s+(de\s+b[uú]squeda\s+)?(adaptad|tomad|reutilizad)\w*\s+de\b"
           r"|(adaptad|tomad)[oa]s?\s+de\s+(la\s+|una\s+)?(revisi[oó]n|estrategia)\b"
           r"|search\s+strateg\w*\s+(was\s+|were\s+)?(adapted|reused|based\s+on)"
           r"|adapted\s+from\s+(a\s+|the\s+)?(previous|prior|earlier|published)\s+(review|search)"),
    12: _r(r"actualiz\w*\s+(de\s+)?la\s+b[uú]squeda|b[uú]squedas?\s+(fue\s+|fueron\s+)?actualizad"
           r"|b[uú]squedas?\s+se\s+(actualiz|repiti)\w*"
           r"|se\s+(repiti|volvi)\w*\s+(la\s+b[uú]squeda|a\s+buscar|a\s+ejecutar)"
           r"|alertas?\s+(de|por)\s+correo|alertas?\s+de\s+b[uú]squeda"
           r"|search(es)?\s+(was|were)\s+(updated|re-?run)|updat\w*\s+(the\s+)?search"
           r"|re-?r[au]n\s+(the\s+)?search|e-?mail\s+alerts?|auto-?alerts?"),
    14: _r(r"peer\s+review\s+of\s+electronic\s+search\s+strateg|revisi[oó]n\s+por\s+pares\s+de\s+la"
           r"\s+(estrategia|b[uú]squeda)|(estrategia|b[uú]squeda)\s+(de\s+b[uú]squeda\s+)?(fue\s+"
           r"|fueron\s+)?revisad[oa]s?\s+por|peer[- ]review\w*\s+(of\s+)?(the\s+)?search"
           r"|search\s+strateg\w*\s+(was|were)\s+(peer[- ])?reviewed"),
}
PRESS = re.compile(r"\bPRESS\b")  # la guía de revisión por pares de búsquedas, en mayúsculas

# Ítem 13: una fecha concreta en una frase que habla de la búsqueda.
FECHA_CONCRETA = _r(rf"\b\d{{1,2}}\s+de\s+{MESES}\s+(de\s+|del\s+)?(19|20)\d\d\b"
                    rf"|\b{MESES}\s+(de\s+|del\s+)?(19|20)\d\d\b|\b{MESES}\s+\d{{1,2}},?\s+(19|20)\d\d\b"
                    rf"|\b\d{{1,2}}\s+{MESES}\s+(19|20)\d\d\b"
                    r"|\b\d{1,2}[/-]\d{1,2}[/-](19|20)\d\d\b|\b(19|20)\d\d-\d\d-\d\d\b")
CONTEXTO_BUSQUEDA = _r(r"busc|b[uú]squed|consult|search|ejecut|realiz|efectu|actualiz|\blast\b"
                       r"|[uú]ltima")

# Ítem 15: cantidad de registros, total o por base.
TOTAL_REGISTROS = _r(r"\b\d{1,3}(?:[.,\s]\d{3})+\s+|\b\d+\s+(?=(registros|resultados|art[ií]culos|"
                     r"documentos|referencias|citas|publicaciones|records|citations|hits|articles|"
                     r"references|results)\b)"
                     r"|\b(registros|records)\s+(identificad|encontrad|recuperad|obtenid|identified|"
                     r"retrieved)\w*\s*\(?\s*n\s*=\s*\d+")
CONTEXTO_REGISTROS = _r(r"identific|arroj|obtuv|obtien|recuper|encontr|busc|b[uú]squed|identified"
                        r"|retrieved|yielded|found|search")
SUSTANTIVO_REGISTROS = _r(r"registros|resultados|art[ií]culos|documentos|referencias|citas|"
                          r"publicaciones|records|citations|hits|articles|references|results")

# Ítem 16.
DUPLICADOS = _r(r"duplicad|deduplic|duplicat")
PROGRAMAS = re.compile(r"\b(Rayyan|Zotero|Mendeley|EndNote|Covidence|RefWorks|EPPI-?Reviewer"
                       r"|DistillerSR|Excel|Parsifal)\b", re.IGNORECASE)


@dataclass
class ItemPrismaS:
    numero: int
    nombre: str
    informado: bool = False
    evidencia: str = ""     # frase del trabajo que lo respalda
    coincidencia: str = ""  # parte de la frase que reconoció la regla
    nota: str = ""          # por qué se considera incompleto, si es el caso


@dataclass
class TransparenciaPrismaS:
    items: list[ItemPrismaS] = field(default_factory=list)

    @property
    def informados(self) -> int:
        return sum(i.informado for i in self.items)

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def indicador(self) -> float:
        """Proporción de ítems de PRISMA-S que el trabajo informa (indicador de transparencia)."""
        return self.informados / self.total if self.total else 0.0

    def a_dict(self) -> dict:
        return {"informados": self.informados, "total": self.total, "indicador": self.indicador,
                "items": [asdict(i) for i in self.items]}


def frase(texto: str, inicio: int, fin: int, maximo: int = 220) -> str:
    """La frase que contiene texto[inicio:fin], recortada alrededor de ella si es larga."""
    desde = max([0] + [p + len(s) for s in (". ", "\n", "? ", "! ")
                       if (p := texto.rfind(s, 0, inicio)) != -1])
    hasta = min([len(texto)] + [p + (1 if s == ". " else 0) for s in (". ", "\n")
                                if (p := texto.find(s, fin)) != -1])
    resultado = texto[desde:hasta].strip()
    if len(resultado) <= maximo:
        return resultado
    centro = (inicio + fin) // 2 - desde
    a = max(0, min(centro - maximo // 2, len(resultado) - maximo))
    return (("…" if a else "") + resultado[a:a + maximo].strip()
            + ("…" if a + maximo < len(resultado) else ""))


def _bases(texto: str) -> list[str]:
    return [nombre for nombre, patron in BASES.items() if re.search(patron, texto)]


def _ecuaciones(texto: str) -> list[str]:
    frases = []
    for parrafo in texto.split("\n"):
        for m in OPERADOR.finditer(parrafo):
            f = frase(parrafo, m.start(), m.end(), maximo=300)
            if f not in frases:
                frases.append(f)
    return frases


def _fecha_de_busqueda(texto: str) -> tuple[str, str, str]:
    """(frase, nota, coincidencia) de la primera fecha concreta dicha al hablar de la búsqueda."""
    for m in FECHA_CONCRETA.finditer(texto):
        f = frase(texto, m.start(), m.end())
        if CONTEXTO_BUSQUEDA.search(f):
            return f, "", m.group(0)
    return "", "", ""


def _registros(texto: str) -> tuple[str, str, bool]:
    """(frase, coincidencia, por_base): la cantidad de registros y si se da por base."""
    for nombre, patron in BASES.items():
        por_base = re.search(rf"(?:{patron})\s*(?:\(\s*n\s*=\s*|=\s*|:\s*|\(\s*)\d+(?![\d\-–])"
                             rf"|\b\d+\s+(?:{SUSTANTIVO_REGISTROS.pattern}\s+)?(?:en|de|from|in)\s+"
                             rf"(?:{patron})", texto, re.IGNORECASE)
        if por_base:
            return frase(texto, por_base.start(), por_base.end()), por_base.group(0), True
    for m in TOTAL_REGISTROS.finditer(texto):
        f = frase(texto, m.start(), m.end())
        if CONTEXTO_REGISTROS.search(f) and SUSTANTIVO_REGISTROS.search(f):
            return f, m.group(0).strip(), False
    return "", "", False


def evaluar_prisma_s(busqueda: InformacionBusqueda) -> TransparenciaPrismaS:
    """Lista PRISMA-S de un trabajo, a partir de la información de búsqueda de la ingesta."""
    texto = busqueda.texto_proceso or busqueda.texto
    items = {n: ItemPrismaS(n, nombre) for n, nombre in NOMBRES.items()}

    def marcar(numero: int, evidencia: str, nota: str = "", coincidencia: str = "") -> None:
        if evidencia:
            item = items[numero]
            item.informado, item.evidencia, item.nota = True, evidencia, nota
            item.coincidencia = coincidencia

    bases = _bases(texto)
    marcar(1, ", ".join(bases))
    for numero, patron in PATRONES.items():
        if m := patron.search(texto):
            marcar(numero, frase(texto, m.start(), m.end()), coincidencia=m.group(0))
    if not items[14].informado and (m := PRESS.search(texto)):
        marcar(14, frase(texto, m.start(), m.end()), coincidencia=m.group(0))

    ecuaciones = _ecuaciones(texto)
    if ecuaciones:
        nota = (f"se informa{'n' if len(ecuaciones) > 1 else ''} {len(ecuaciones)} ecuaci{'ones' if len(ecuaciones) > 1 else 'ón'} para {len(bases)} fuentes"
                if len(ecuaciones) < len(bases) else "")
        marcar(8, ecuaciones[0], nota)
    marcar(13, *_fecha_de_busqueda(texto))
    evidencia, coincidencia, por_base = _registros(texto)
    marcar(15, evidencia, "" if por_base else "se informa el total de registros, no el de cada base",
           coincidencia)
    if m := DUPLICADOS.search(texto):
        marcar(16, frase(texto, m.start(), m.end()),
               "" if PROGRAMAS.search(texto) else "no se indica el programa usado", m.group(0))
    return TransparenciaPrismaS([items[n] for n in sorted(items)])


def _recortar(texto: str, ancho: int, centro: str = "") -> str:
    """El texto en una línea de `ancho` caracteres, centrada en `centro` si se indica."""
    texto = " ".join(texto.split())
    if len(texto) <= ancho:
        return texto
    posicion = texto.find(" ".join(centro.split())) if centro else -1
    if posicion <= 0:
        return texto[:ancho - 1].rstrip() + "…"
    a = max(0, min(posicion + len(centro) // 2 - ancho // 2, len(texto) - ancho + 2))
    b = a + ancho - 2
    recorte = texto[a:b]
    if a and " " in recorte:            # sin palabras cortadas en los bordes
        recorte = recorte[recorte.index(" ") + 1:]
    if b < len(texto) and " " in recorte:
        recorte = recorte[:recorte.rindex(" ")]
    return ("…" if a else "") + recorte.strip() + ("…" if b < len(texto) else "")


def describir(t: TransparenciaPrismaS, ancho: int = 80) -> list[str]:
    """Lista legible, para la consola y el reporte."""
    lineas = [f"Transparencia de la búsqueda (PRISMA-S): {t.informados} de {t.total} ítems "
              f"informados ({porcentaje(t.indicador)})."]
    for item in t.items:
        linea = f"  [{'x' if item.informado else ' '}] {item.numero:>2}. {item.nombre}"
        if item.informado:
            linea += f": {_recortar(item.evidencia, ancho, item.coincidencia)}"
        if item.nota:
            linea += f" ({item.nota})"
        lineas.append(linea)
    return lineas
