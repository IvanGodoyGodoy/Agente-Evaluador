"""Lectura de los documentos de entrada (RF-01): Word (.docx), PDF o texto (.txt, .md).

Cada formato se convierte en la misma estructura: la lista de párrafos del documento, en
orden, cada uno con su texto y una marca que indica si es un título de sección. El resto
de la ingesta trabaja solo con esa lista, sin importar el formato original. En los PDF se
conservan además las líneas con su posición horizontal, porque la sangría francesa es la
mejor pista para separar una referencia de la siguiente.
"""

import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path

FORMATOS = {".docx": "docx", ".pdf": "pdf", ".txt": "texto", ".md": "texto"}

# Un título suele ser corto y no termina en punto.
PALABRAS_MAXIMAS_TITULO = 12
NUMERACION_TITULO = re.compile(r"^\s*(\d+(\.\d+)*[.)]?|[IVXLC]+[.)])\s+")


class ErrorLectura(Exception):
    """El archivo no se pudo leer o no tiene texto (por ejemplo, un PDF escaneado)."""


@dataclass
class Parrafo:
    texto: str
    titulo: bool = False     # título de sección, según el estilo o la forma del texto
    en_tabla: bool = False   # párrafo dentro de una tabla (solo Word)


@dataclass
class Linea:
    """Una línea de un PDF, con la posición de su primer carácter."""

    texto: str
    x0: float
    pagina: int


@dataclass
class Documento:
    archivo: str
    formato: str                  # "docx", "pdf" o "texto"
    parrafos: list[Parrafo]
    lineas: list[Linea] = field(default_factory=list)  # solo PDF

    @property
    def texto(self) -> str:
        return "\n".join(p.texto for p in self.parrafos)


def parece_titulo(texto: str) -> bool:
    """Texto corto, sin punto final, como «Referencias» o «2. Metodología»."""
    limpio = texto.strip().strip("*#").strip()
    if not limpio or limpio.endswith((".", ";", ",")) or len(limpio) > 120:
        return False
    return len(limpio.split()) <= PALABRAS_MAXIMAS_TITULO


def leer_documento(ruta: str | Path) -> Documento:
    ruta = Path(ruta)
    formato = FORMATOS.get(ruta.suffix.lower())
    if formato is None:
        raise ErrorLectura(f"formato no admitido: {ruta.suffix or 'sin extensión'} "
                           "(se aceptan .docx, .pdf, .txt y .md)")
    if not ruta.exists():
        raise ErrorLectura(f"no existe el archivo {ruta}")
    lector = {"docx": leer_docx, "pdf": leer_pdf, "texto": leer_texto}[formato]
    documento = lector(ruta)
    if not any(p.texto.strip() for p in documento.parrafos):
        detalle = (" Si es un PDF escaneado, no tiene texto seleccionable: "
                   "hay que pasarlo antes por un programa de OCR." if formato == "pdf" else "")
        raise ErrorLectura(f"el archivo {ruta.name} no tiene texto.{detalle}")
    return documento


# ---------------------------------------------------------------------- Word
def leer_docx(ruta: Path) -> Documento:
    """Recorre el cuerpo del documento en orden, incluidas las tablas (donde suelen ir
    las ecuaciones de búsqueda). Omite encabezados y pies de página."""
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        documento = Document(str(ruta))
    except Exception as e:  # archivo dañado o que no es un .docx real
        raise ErrorLectura(f"no se pudo abrir {ruta.name}: {e}") from e

    parrafos = []
    for elemento in documento.element.body.iterchildren():
        etiqueta = elemento.tag.rsplit("}", 1)[-1]
        if etiqueta == "p":
            parrafo = Paragraph(elemento, documento)
            parrafos += _parrafos_docx(parrafo)
        elif etiqueta == "tbl":
            for fila in Table(elemento, documento).rows:
                for celda in fila.cells:
                    for parrafo in celda.paragraphs:
                        parrafos += [Parrafo(p.texto, en_tabla=True) for p in _parrafos_docx(parrafo)]
    return Documento(str(ruta), "docx", parrafos)


def _parrafos_docx(parrafo) -> list[Parrafo]:
    texto = parrafo.text.replace("\xa0", " ")
    if not texto.strip():
        return []
    estilo = (parrafo.style.name if parrafo.style is not None else "").lower()
    es_titulo_estilo = estilo.startswith(("heading", "título", "titulo", "title"))
    runs = [r for r in parrafo.runs if r.text.strip()]
    todo_negrita = bool(runs) and all(r.bold for r in runs)
    titulo = es_titulo_estilo or (todo_negrita and parece_titulo(texto))
    # Un salto de línea manual (Mayús + Enter) separa líneas dentro del mismo párrafo;
    # en una lista de referencias puede separar una referencia de otra.
    lineas = [l for l in texto.split("\n") if l.strip()]
    if len(lineas) > 1 and not titulo:
        return [Parrafo(l.strip()) for l in lineas]
    return [Parrafo(" ".join(texto.split()), titulo=titulo)]


# ---------------------------------------------------------------------- PDF
def leer_pdf(ruta: Path) -> Documento:
    import pdfplumber

    try:
        pdf = pdfplumber.open(str(ruta))
    except Exception as e:
        raise ErrorLectura(f"no se pudo abrir {ruta.name}: {e}") from e
    lineas: list[Linea] = []
    tamanos: list[float] = []
    datos_lineas = []
    with pdf:
        for numero, pagina in enumerate(pdf.pages, start=1):
            for linea in pagina.extract_text_lines(return_chars=True):
                texto = " ".join(linea["text"].split())
                if not texto or re.fullmatch(r"\d{1,4}", texto):  # números de página
                    continue
                chars = [c for c in linea["chars"] if c["text"].strip()]
                tamano = statistics.median(c["size"] for c in chars) if chars else 0
                negrita = bool(chars) and all("bold" in c["fontname"].lower() for c in chars)
                tamanos.append(tamano)
                datos_lineas.append((texto, linea["x0"], linea["top"], linea["bottom"],
                                     numero, tamano, negrita))
                lineas.append(Linea(texto, linea["x0"], numero))
    if not datos_lineas:
        return Documento(str(ruta), "pdf", [], [])
    tamano_texto = statistics.median(tamanos)
    return Documento(str(ruta), "pdf", _parrafos_pdf(datos_lineas, tamano_texto), lineas)


def _parrafos_pdf(lineas: list[tuple], tamano_texto: float) -> list[Parrafo]:
    """Une las líneas en párrafos: empieza uno nuevo cuando hay más espacio vertical que el
    habitual entre líneas, cuando cambia la página después de un punto final, o con cada
    título (línea en negrita o con letra más grande, y corta)."""
    saltos = [b[2] - a[3] for a, b in zip(lineas, lineas[1:]) if a[4] == b[4]]
    salto_normal = statistics.median(saltos) if saltos else 0
    parrafos: list[Parrafo] = []
    actual: list[str] = []

    def cerrar():
        if actual:
            parrafos.append(Parrafo(unir_lineas(actual)))
            actual.clear()

    anterior = None
    for linea in lineas:
        texto, _, top, _, pagina, tamano, negrita = linea
        es_titulo = (negrita or tamano > tamano_texto * 1.15) and parece_titulo(texto)
        if es_titulo:
            cerrar()
            parrafos.append(Parrafo(texto, titulo=True))
            anterior = linea
            continue
        if anterior is not None:
            otra_pagina = pagina != anterior[4]
            espacio = top - anterior[3]
            if ((not otra_pagina and espacio > salto_normal + max(2.0, tamano_texto * 0.5))
                    or (otra_pagina and anterior[0].endswith("."))):
                cerrar()
        actual.append(texto)
        anterior = linea
    cerrar()
    return parrafos


DOI_O_URL_AL_FINAL = re.compile(r"(10\.\d{4,9}/\S*|https?://\S*)$", re.IGNORECASE)


def unir_lineas(lineas: list[str]) -> str:
    """Une líneas cortadas por el ancho de la página. Un DOI o una dirección web cortada al
    final de una línea se une sin espacio; una palabra cortada con guion conserva el guion."""
    texto = ""
    for linea in lineas:
        if not texto:
            texto = linea
        elif texto.endswith("-") or DOI_O_URL_AL_FINAL.search(texto):
            texto += linea
        else:
            texto += " " + linea
    return texto


# ---------------------------------------------------------------------- texto
def leer_texto(ruta: Path) -> Documento:
    """Texto plano o Markdown, como la respuesta copiada de una herramienta de IA.
    Cada línea es un párrafo; los títulos de Markdown (#, **…**) se reconocen como tales."""
    contenido = None
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            contenido = ruta.read_text(encoding=codificacion)
            break
        except UnicodeDecodeError:
            continue
    if contenido is None:
        raise ErrorLectura(f"no se pudo leer {ruta.name}: codificación desconocida")
    parrafos = []
    for linea in contenido.splitlines():
        texto = " ".join(linea.split())
        if not texto:
            continue
        markdown = texto.startswith("#") or (texto.startswith("**") and texto.endswith("**"))
        limpio = texto.lstrip("#").strip().strip("*").strip()
        if markdown:
            parrafos.append(Parrafo(limpio, titulo=True))
        else:
            parrafos.append(Parrafo(texto.replace("**", ""),
                                    titulo=limpio.endswith(":") and parece_titulo(limpio[:-1])))
    return Documento(str(ruta), "texto", parrafos)
