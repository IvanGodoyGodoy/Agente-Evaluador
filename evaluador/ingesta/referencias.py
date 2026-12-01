"""Extracción de la lista de referencias y descomposición de cada una (RF-02, RF-03).

Todo se hace con reglas, sin LLM (RNF-01): un modelo de lenguaje podría «corregir» una
referencia inventada antes de verificarla, y entonces la verificación ya no detectaría
el problema. Se reconocen los estilos APA, ISO 690 y Vancouver; si ninguno calza, se usa
una descomposición genérica. Cada referencia conserva su texto original.
"""

import re
from dataclasses import dataclass
from datetime import date

from evaluador.ingesta.lectura import DOI_O_URL_AL_FINAL, Documento, Linea, unir_lineas
from evaluador.modelos import Referencia

ENCABEZADO_REFERENCIAS = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[.)]?\s*|[IVXLC]+[.)]\s*)?"
    r"(referencias(\s+bibliogr[aá]ficas)?|bibliograf[ií]a(\s+consultada)?|lista\s+de\s+referencias"
    r"|literatura\s+citada|obras\s+citadas|fuentes(\s+consultadas)?|references|bibliography"
    r"|works\s+cited|reference\s+list)\s*:?\s*$", re.IGNORECASE)
ENCABEZADO_FIN = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[.)]?\s*)?(anexos?|ap[eé]ndices?|annex(es)?|appendix|appendices"
    r"|glosario)\b", re.IGNORECASE)

# ---------------------------------------------------------------------- patrones
NUMERACION = re.compile(r"^\s*(\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}[.)](?=\s)|[-•*–·])\s*")
DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|\bdoi:?\s*)?(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
ANIO = re.compile(r"\b(1[89]\d{2}|20\d{2})[a-z]?\b")
MAYUS = "A-ZÁÉÍÓÚÑÜ"
# APA: «Apellido, N. (2020).» o «Organización. (s. f.).»
FECHA_APA = re.compile(r"\(\s*(\d{4})[a-z]?(?:,[^)]{0,40})?\s*\)\.?|\(\s*(s\.\s?f\.|n\.\s?d\.)\s*\)\.?",
                       re.IGNORECASE)
INICIO_VANCOUVER = re.compile(rf"^[{MAYUS}][\w'’\-]+(?:\s[{MAYUS}][\w'’\-]+)*\s[{MAYUS}]{{1,3}}(?:,|\.|\s)")
INICIO_ISO = re.compile(rf"^[{MAYUS}]{{2,}}[{MAYUS}'’\-]*(?:\s[{MAYUS}]{{2,}}[{MAYUS}'’\-]*)*,\s")
INICIO_APA = re.compile(rf"^[{MAYUS}][\w'’\-]+(?:\s[{MAYUS}][\w'’\-]+)*,\s*[{MAYUS}]\.")
INICIO_FECHA = re.compile(r"^[^()]{2,150}\(\s*(\d{4}[a-z]?|s\.\s?f\.|n\.\s?d\.)", re.IGNORECASE)
INICIAL = re.compile(rf"^[{MAYUS}]\.(?:-?[{MAYUS}]\.)*,?$")
CONECTORES = {"y", "e", "and", "&", "et", "et.", "al.", "al"}
# Partículas en minúscula al inicio de un apellido: «de-Marcos, L.», «van der Waal, M.».
PARTICULA = r"(?:(?:de|del|la|las|los|da|das|do|dos|di|van|von|der|den|le|ten|ter)[\s\-])"
FIN_FRASE = re.compile(r"(?<=[.?!])\s+(?=[\"“«(¿¡\[" + MAYUS + r"\d])")
SIN_TITULO = re.compile(r"^(recuperado|disponible|retrieved|available|consultado|accedido|"
                        r"\[en l[ií]nea\]|en:|in:)", re.IGNORECASE)


@dataclass
class SeccionReferencias:
    inicio: int    # índice del título «Referencias» en la lista de párrafos
    fin: int       # índice del primer párrafo que ya no es parte de la sección


# ---------------------------------------------------------------------- sección
def encontrar_seccion(documento: Documento) -> SeccionReferencias | None:
    """La última aparición del título «Referencias» (la primera suele estar en el índice),
    hasta los anexos o el final del documento."""
    parrafos = documento.parrafos
    candidatos = [i for i, p in enumerate(parrafos)
                  if not p.en_tabla and ENCABEZADO_REFERENCIAS.match(p.texto)]
    if not candidatos:
        return None
    inicio = candidatos[-1]
    fin = next((i for i in range(inicio + 1, len(parrafos))
                if ENCABEZADO_FIN.match(parrafos[i].texto) and len(parrafos[i].texto) < 80),
               len(parrafos))
    return SeccionReferencias(inicio, fin)


def extraer_referencias(documento: Documento,
                        seccion: SeccionReferencias | None) -> list[tuple[Referencia, str]]:
    """Devuelve cada referencia con el estilo que se reconoció. Sin sección de referencias
    (por ejemplo, en la respuesta de una herramienta de IA sin título), se toman los
    párrafos que parecen referencias: tienen un año y un DOI, o un año y un autor."""
    if seccion is None:
        textos = [p.texto for p in documento.parrafos if not p.titulo and parece_referencia(p.texto)]
    elif documento.formato == "pdf" and documento.lineas:
        textos = separar_lineas_pdf(lineas_de_la_seccion(documento, seccion))
    else:
        textos = agrupar_por_inicio([p.texto for p in documento.parrafos[seccion.inicio + 1:seccion.fin]
                                     if not p.titulo and not p.en_tabla])
    resultado = []
    for texto in textos:
        texto = NUMERACION.sub("", texto, count=1).strip()
        if len(texto) >= 15:
            resultado.append(descomponer(texto))
    return resultado


def parece_referencia(texto: str) -> bool:
    texto = NUMERACION.sub("", texto, count=1)
    if not ANIO.search(texto) or len(texto) < 30:
        return False
    return bool(DOI.search(texto) or FECHA_APA.search(texto[:160]) or es_inicio(texto))


def es_inicio(texto: str) -> bool:
    """¿La línea empieza una referencia nueva?"""
    if NUMERACION.match(texto):
        return True
    texto = texto.strip()
    return bool(INICIO_APA.match(texto) or INICIO_ISO.match(texto) or INICIO_VANCOUVER.match(texto)
                or INICIO_FECHA.match(texto))


def agrupar_por_inicio(lineas: list[str]) -> list[str]:
    """En Word cada párrafo suele ser una referencia. Un párrafo se une al anterior solo si
    el anterior no terminó como termina una referencia y este no parece un inicio: por
    ejemplo, una línea cortada en un texto copiado. Así, una referencia que empieza con
    minúscula («van der Waal, M.») no se pierde dentro de la anterior."""
    grupos: list[list[str]] = []
    for linea in lineas:
        if grupos and not es_inicio(linea) and not termina_referencia(grupos[-1][-1]):
            grupos[-1].append(linea)
        else:
            grupos.append([linea])
    return [unir_lineas(g) for g in grupos]


# ---------------------------------------------------------------------- PDF
def lineas_de_la_seccion(documento: Documento, seccion: SeccionReferencias) -> list[Linea]:
    """Ubica en las líneas del PDF el título de la sección y el de los anexos, si hay."""
    lineas = documento.lineas
    inicios = [i for i, l in enumerate(lineas) if ENCABEZADO_REFERENCIAS.match(l.texto)]
    if not inicios:
        return []
    inicio = inicios[-1] + 1
    fin = next((i for i in range(inicio, len(lineas))
                if ENCABEZADO_FIN.match(lineas[i].texto) and len(lineas[i].texto) < 80), len(lineas))
    return lineas[inicio:fin]


def separar_lineas_pdf(lineas: list[Linea]) -> list[str]:
    """Con sangría francesa (APA), cada referencia empieza en el margen y sus líneas
    siguientes van más adentro. Sin esa sangría, una línea empieza una referencia nueva si
    tiene la forma de un inicio y la anterior terminó como termina una referencia: así una
    lista de autores cortada («PAGE, M. J., MCKENZIE, J. E.,» / «BOSSUYT, P. M., et al.»)
    no se separa en dos."""
    if not lineas:
        return []
    margen = min(l.x0 for l in lineas)
    en_margen = [abs(l.x0 - margen) <= 3 for l in lineas]
    con_sangria = 0 < en_margen.count(False) and en_margen.count(True) >= 2
    grupos: list[list[str]] = []
    for linea, al_margen in zip(lineas, en_margen):
        if con_sangria:
            # La primera línea de la sección es el inicio de una referencia: con sangría
            # francesa está en el margen; con sangría de primera línea, más adentro.
            nueva = al_margen == en_margen[0]
        else:
            nueva = es_inicio(linea.texto) and (
                not grupos or NUMERACION.match(linea.texto) or termina_referencia(grupos[-1][-1]))
        if grupos and not nueva:
            grupos[-1].append(linea.texto)
        else:
            grupos.append([linea.texto])
    return [unir_lineas(g) for g in grupos]


def termina_referencia(texto: str) -> bool:
    """Una referencia suele terminar en punto, en paréntesis o en su DOI o dirección web."""
    texto = texto.rstrip()
    return texto.endswith((".", ")")) or bool(DOI_O_URL_AL_FINAL.search(texto))


# ---------------------------------------------------------------------- descomposición
def descomponer(texto: str) -> tuple[Referencia, str]:
    """Separa título, autores, año y DOI. Devuelve la referencia y el estilo reconocido:
    "apa", "iso690", "vancouver" o "generico"."""
    original = " ".join(texto.split())
    doi_encontrado = DOI.search(original)
    doi = doi_encontrado.group(1).rstrip(".,;)]") if doi_encontrado else ""
    # Para buscar el título se quitan el DOI, las direcciones web y las marcas de cursiva o
    # negrita de Markdown (*Revista*), frecuentes en las respuestas de herramientas de IA.
    sin_enlaces = URL.sub(" ", DOI.sub(" ", original)).replace("*", "")
    sin_enlaces = re.sub(r"\b(DOI|doi)\s*:?\s*$", "", " ".join(sin_enlaces.split())).strip()

    for estilo, funcion in (("apa", _apa), ("vancouver", _vancouver), ("iso690", _iso690)):
        partes = funcion(sin_enlaces)
        if partes:
            autores, titulo, anio = partes
            break
    else:
        estilo = "generico"
        autores, titulo, anio = _generico(sin_enlaces)
    return Referencia(texto_original=original, titulo=limpiar_titulo(titulo),
                      autores=autores, anio=anio, doi=doi), estilo


def limpiar_titulo(titulo: str) -> str:
    titulo = titulo.strip().strip("\"“”«»'’").strip()
    titulo = re.sub(r"\s*\[(en l[ií]nea|internet|online)\]\s*", " ", titulo, flags=re.IGNORECASE)
    return titulo.rstrip(" .").strip()


def _anio_valido(texto: str) -> int | None:
    for m in ANIO.finditer(texto):
        anio = int(m.group(1))
        if 1900 <= anio <= date.today().year + 1:
            return anio
    return None


def _primera_frase(texto: str) -> tuple[str, str]:
    """('Título del artículo', 'Revista, 12(3), 1-10.')"""
    partes = FIN_FRASE.split(texto.strip(), maxsplit=1)
    return (partes[0], partes[1] if len(partes) > 1 else "")


def _apa(texto: str):
    fecha = FECHA_APA.search(texto[:200])
    if not fecha or fecha.start() < 2:
        return None
    autores_texto = texto[:fecha.start()].strip()
    anio = int(fecha.group(1)) if fecha.group(1) else None
    titulo, _ = _primera_frase(texto[fecha.end():])
    return _autores_apa(autores_texto), titulo, anio


def _autores_apa(texto: str) -> list[str]:
    texto = re.sub(r",?\s+(&|y|and)\s+", ", ", texto.strip())
    autores = re.findall(rf"{PARTICULA}*[{MAYUS}][^,]*?,\s*(?:[{MAYUS}]\.\s?-?\s?)+", texto)
    return [a.strip() for a in autores] or ([texto.rstrip(".")] if texto else [])


def _vancouver(texto: str):
    if not INICIO_VANCOUVER.match(texto) or INICIO_APA.match(texto):
        return None
    autores_texto, resto = _hasta_punto_de_autores(texto)
    if not resto:
        return None
    titulo, despues = _primera_frase(resto)
    autores = [a.strip() for a in autores_texto.rstrip(".").split(",")
               if a.strip() and a.strip().lower() not in ("et al", "et al.")]
    return autores, titulo, _anio_valido(despues) or _anio_valido(resto)


def _iso690(texto: str):
    if not INICIO_ISO.match(texto):
        return None
    autores_texto, resto = _hasta_punto_de_autores(texto)
    if not resto:
        return None
    # Variante autor-fecha de ISO 690: «APELLIDO, N. 2020. Título…»
    anio_inicial = re.match(r"^((?:19|20)\d{2})[a-z]?\.\s+", resto)
    if anio_inicial:
        resto = resto[anio_inicial.end():]
    titulo, despues = _primera_frase(resto)
    autores = re.findall(rf"[{MAYUS}]{{2,}}[{MAYUS}\s'’\-]*,\s*[^,;]+?(?=,\s*[{MAYUS}]{{2,}}|\s+(?:y|and|&)\s+|;|,?\s*et al|$)",
                         autores_texto)
    anio = int(anio_inicial.group(1)) if anio_inicial else _anio_valido(despues)
    return [a.strip().rstrip(",") for a in autores] or [autores_texto], titulo, anio


def _hasta_punto_de_autores(texto: str) -> tuple[str, str]:
    """Los autores terminan en el primer punto seguido de algo que no es una inicial, un
    conector («y», «et al.») ni otro apellido en mayúsculas con coma."""
    for m in re.finditer(r"\.\s+", texto):
        siguiente = texto[m.end():].split(" ", 1)[0]
        if not siguiente:
            continue
        if INICIAL.match(siguiente) or siguiente.lower() in CONECTORES:
            continue
        if re.match(rf"^[{MAYUS}]{{2,}}[{MAYUS}'’\-]*,$", siguiente):
            continue
        return texto[:m.start() + 1], texto[m.end():]
    return texto, ""


def _generico(texto: str):
    frases = [f.strip() for f in FIN_FRASE.split(texto) if f.strip()]
    if not frases:
        return [], "", None
    primera = frases[0]
    parece_autores = bool(re.search(rf",\s*[{MAYUS}]\.|\bet al\b|\s[{MAYUS}]{{1,3}},", primera))
    autores = [primera.rstrip(".")] if parece_autores else []
    candidatas = frases[1:] if parece_autores else frases
    titulo = next((f for f in candidatas
                   if len(f.split()) >= 3 and not SIN_TITULO.match(f)
                   and not re.fullmatch(r"[\d\s()\-:;.,a-z]*", f)), "")
    return autores, titulo, _anio_valido(texto)
