"""Trabajo ficticio con errores sembrados, para la prueba de extremo a extremo.

tests/datos/trabajo_prueba_gamificacion.docx es una revisión sistemática inventada sobre
gamificación en educación superior, con 18 referencias en APA (en español: «y» entre los dos
últimos autores). Su PDF se generó con LibreOffice a partir del Word. Contiene:

  - 11 referencias reales y correctas, y una real citada sin su subtítulo (Hanus y Fox);
  - 3 reales con un error puesto a propósito: autores invertidos (Homner y Sailer), año
    equivocado (Subhash y Cudney) y el DOI de otro artículo (Huang et al.);
  - 2 inventadas (Muñoz y Castillo, con un DOI que no existe; Rojas Tapia y Fuentes Araya);
  - 1 incompleta, sin título (Werbach y Hunter).

La clave de lo que debe informar la verificación está en tests/test_extremo_a_extremo.py.

Para regenerar el Word: python tests/trabajo_gamificacion.py tests/datos/trabajo_prueba_gamificacion.docx
y luego convertirlo a PDF (por ejemplo, con LibreOffice o guardándolo como PDF en Word).
"""

import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

TITULO = ("Efecto de la gamificación en la motivación y el rendimiento académico de estudiantes "
          "de educación superior: una revisión sistemática")

REFERENCIAS = [
    "Buckley, P. y Doyle, E. (2016). Gamification and student motivation. Interactive Learning "
    "Environments, 24(6), 1162–1175. https://doi.org/10.1080/10494820.2014.964263",
    "Deterding, S., Dixon, D., Khaled, R. y Nacke, L. (2011). From game design elements to "
    "gamefulness: Defining “gamification”. En Proceedings of the 15th International Academic "
    "MindTrek Conference: Envisioning Future Media Environments (pp. 9–15). ACM. "
    "https://doi.org/10.1145/2181037.2181040",
    "Domínguez, A., Saenz-de-Navarrete, J., de-Marcos, L., Fernández-Sanz, L., Pagés, C. y "
    "Martínez-Herráiz, J. J. (2013). Gamifying learning experiences: Practical implications and "
    "outcomes. Computers & Education, 63, 380–392. https://doi.org/10.1016/j.compedu.2012.12.020",
    "Hanus, M. D. y Fox, J. (2015). Assessing the effects of gamification in the classroom. "
    "Computers & Education, 80, 152–161. https://doi.org/10.1016/j.compedu.2014.08.019",
    "Homner, L. y Sailer, M. (2020). The gamification of learning: A meta-analysis. Educational "
    "Psychology Review, 32(1), 77–112. https://doi.org/10.1007/s10648-019-09498-w",
    "Huang, R., Ritzhaupt, A. D., Sommer, M., Zhu, J., Stephen, A., Valle, N., Hampton, J. y "
    "Li, J. (2020). The impact of gamification in educational settings on student learning "
    "outcomes: A meta-analysis. Educational Technology Research and Development, 68(4), "
    "1875–1901. https://doi.org/10.1016/j.ijhcs.2014.09.006",
    "Kapp, K. M. (2012). The gamification of learning and instruction: Game-based methods and "
    "strategies for training and education. Pfeiffer.",
    "Mekler, E. D., Brühlmann, F., Tuch, A. N. y Opwis, K. (2017). Towards understanding the "
    "effects of individual gamification elements on intrinsic motivation and performance. "
    "Computers in Human Behavior, 71, 525–534. https://doi.org/10.1016/j.chb.2015.08.048",
    "Muñoz, F. y Castillo, R. (2021). Digital badges and leaderboards as predictors of first-year "
    "engineering student persistence: A quasi-experimental study in northern Chile. Computers & "
    "Education, 172, 109263. https://doi.org/10.1016/j.compedu.2021.109263",
    "Ortiz-Colón, A. M., Jordán, J. y Agredal, M. (2018). Gamificación en educación: una "
    "panorámica sobre el estado de la cuestión. Educação e Pesquisa, 44, e173773. "
    "https://doi.org/10.1590/s1678-4634201844173773",
    "Ouzzani, M., Hammady, H., Fedorowicz, Z. y Elmagarmid, A. (2016). Rayyan—A web and mobile "
    "app for systematic reviews. Systematic Reviews, 5(1), 210. "
    "https://doi.org/10.1186/s13643-016-0384-4",
    "Page, M. J., McKenzie, J. E., Bossuyt, P. M., Boutron, I., Hoffmann, T. C., Mulrow, C. D., "
    "… Moher, D. (2021). The PRISMA 2020 statement: An updated guideline for reporting "
    "systematic reviews. BMJ, 372, n71. https://doi.org/10.1136/bmj.n71",
    "Rojas Tapia, M. y Fuentes Araya, C. (2022). Gamificación con Kahoot! y motivación intrínseca "
    "en estudiantes de pedagogía de una universidad regional chilena. Revista Electrónica de "
    "Investigación Educativa, 24, e14.",
    "Ryan, R. M. y Deci, E. L. (2000). Self-determination theory and the facilitation of "
    "intrinsic motivation, social development, and well-being. American Psychologist, 55(1), "
    "68–78. https://doi.org/10.1037/0003-066X.55.1.68",
    "Sailer, M., Hense, J. U., Mayr, S. K. y Mandl, H. (2017). How gamification motivates: An "
    "experimental study of the effects of specific game design elements on psychological need "
    "satisfaction. Computers in Human Behavior, 69, 371–380. "
    "https://doi.org/10.1016/j.chb.2016.12.033",
    "Sterne, J. A. C., Savović, J., Page, M. J., Elbers, R. G., Blencowe, N. S., Boutron, I., "
    "… Higgins, J. P. T. (2019). RoB 2: A revised tool for assessing risk of bias in randomised "
    "trials. BMJ, 366, l4898. https://doi.org/10.1136/bmj.l4898",
    "Subhash, S. y Cudney, E. A. (2016). Gamified learning in higher education: A systematic "
    "review of the literature. Computers in Human Behavior, 87, 192–206. "
    "https://doi.org/10.1016/j.chb.2018.05.028",
    "Werbach, K. y Hunter, D. (2012).",
]

ESTUDIOS = [
    ("Estudio", "País", "Diseño", "Elementos de juego", "Resultado principal"),
    ("Domínguez et al. (2013)", "España", "Cuasiexperimental",
     "Insignias, desafíos y tabla de clasificación",
     "Mejores calificaciones en actividades prácticas, pero peor desempeño en tareas escritas"),
    ("Hanus y Fox (2015)", "Estados Unidos", "Longitudinal con grupo de comparación",
     "Insignias y tabla de clasificación",
     "Menor motivación intrínseca, satisfacción y puntaje en el examen final"),
    ("Buckley y Doyle (2016)", "Irlanda", "Cuasiexperimental", "Puntos y competencia entre pares",
     "Efecto en la participación que depende del tipo de motivación"),
    ("Sailer et al. (2017)", "Alemania", "Experimental",
     "Insignias, tablas de clasificación, gráficos de desempeño y avatares",
     "Mayor satisfacción de la necesidad de competencia"),
    ("Mekler et al. (2017)", "Suiza", "Experimental en línea", "Puntos, niveles y tabla de clasificación",
     "Mayor desempeño, sin cambios en la motivación intrínseca"),
    ("Muñoz y Castillo (2021)", "Chile", "Cuasiexperimental", "Insignias digitales y tabla de clasificación",
     "Mayor persistencia al término del primer año"),
    ("Rojas Tapia y Fuentes Araya (2022)", "Chile", "Pre-post de un grupo", "Cuestionarios con Kahoot!",
     "Aumento de la motivación intrínseca tras ocho semanas"),
]


def numero_de_pagina(seccion) -> None:
    parrafo = seccion.footer.paragraphs[0]
    parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    campo = OxmlElement("w:fldSimple")
    campo.set(qn("w:instr"), "PAGE")
    texto = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "1"
    texto.append(t)
    campo.append(texto)
    parrafo._p.append(campo)


def estilos(doc) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(6)
    for nombre, tamano in (("Heading 1", 14), ("Heading 2", 12)):
        estilo = doc.styles[nombre]
        estilo.font.name = "Times New Roman"
        estilo.font.size = Pt(tamano)
        estilo.font.bold = True
        estilo.font.color.rgb = RGBColor(0, 0, 0)
        estilo.element.rPr.rFonts.set(qn("w:asciiTheme"), "")
        estilo.element.rPr.rFonts.set(qn("w:hAnsiTheme"), "")
        estilo.paragraph_format.space_before = Pt(12)
        estilo.paragraph_format.space_after = Pt(6)


def centrado(doc, texto, negrita=False, tamano=12, antes=0):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(antes)
    r = p.add_run(texto)
    r.bold, r.font.size = negrita, Pt(tamano)
    return p


def salto_de_pagina(doc) -> None:
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def tabla(doc, filas, anchos):
    t = doc.add_table(rows=len(filas), cols=len(filas[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, fila in enumerate(filas):
        for j, texto in enumerate(fila):
            celda = t.cell(i, j)
            celda.width = Cm(anchos[j])
            celda.text = texto
            for p in celda.paragraphs:
                p.paragraph_format.line_spacing = 1.0
                p.paragraph_format.space_after = Pt(0)
                for r in p.runs:
                    r.font.size = Pt(10)
                    r.bold = i == 0
    return t


def titulo_tabla(doc, texto):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    r = p.add_run(texto)
    r.italic = True
    return p


def crear(ruta) -> None:
    doc = Document()
    estilos(doc)
    seccion = doc.sections[0]
    seccion.left_margin = seccion.right_margin = Cm(2.5)
    seccion.top_margin = seccion.bottom_margin = Cm(2.5)
    numero_de_pagina(seccion)

    # Portada
    centrado(doc, "Universidad de Ejemplo", negrita=True, antes=24)
    centrado(doc, "Facultad de Ciencias de la Educación")
    centrado(doc, "Seminario de Investigación Educativa")
    centrado(doc, TITULO, negrita=True, tamano=16, antes=96)
    centrado(doc, "Autores: Valentina Soto Pérez y Matías Herrera Lagos", antes=96)
    centrado(doc, "Correo de contacto: valentina.soto@ejemplo.cl")
    centrado(doc, "Profesora guía: Dra. Carolina Méndez Ruiz")
    centrado(doc, "Noviembre de 2024", antes=48)
    salto_de_pagina(doc)

    # Índice
    doc.add_heading("Índice", level=1)
    for linea in ("Resumen .......... 3", "1. Introducción .......... 3",
                  "2. Metodología .......... 4", "3. Resultados .......... 5",
                  "4. Discusión .......... 6", "5. Conclusiones .......... 7",
                  "Referencias .......... 8", "Anexos .......... 10"):
        doc.add_paragraph(linea)
    salto_de_pagina(doc)

    doc.add_heading("Resumen", level=1)
    doc.add_paragraph(
        "La gamificación se ha propuesto como una estrategia para aumentar la motivación y el "
        "rendimiento del estudiantado universitario, pero la evidencia es heterogénea. El objetivo "
        "de esta revisión fue sintetizar la evidencia empírica sobre su efecto en estudiantes de "
        "educación superior. Se realizó una revisión sistemática en cuatro bases de datos y se "
        "incluyeron siete estudios. Los resultados muestran efectos positivos, aunque variables, "
        "que dependen de los elementos de juego utilizados.")
    doc.add_paragraph("Palabras clave: gamificación, educación superior, motivación, rendimiento "
                      "académico, revisión sistemática.")

    doc.add_heading("1. Introducción", level=1)
    doc.add_paragraph(
        "En la última década, la gamificación se ha consolidado como una de las estrategias más "
        "estudiadas para promover la participación del estudiantado en la educación superior. "
        "Deterding et al. (2011) la definen como el uso de elementos de diseño de juegos en "
        "contextos que no son de juego, una definición adoptada ampliamente en el ámbito "
        "educativo (Kapp, 2012; Werbach y Hunter, 2012).")
    doc.add_paragraph(
        "Desde la teoría de la autodeterminación, los elementos de juego podrían favorecer la "
        "motivación intrínseca en la medida en que satisfacen las necesidades psicológicas "
        "básicas de autonomía, competencia y relación (Ryan y Deci, 2000). Sin embargo, la "
        "evidencia empírica es heterogénea: mientras algunos estudios informan mejoras en la "
        "participación y el desempeño, otros describen efectos nulos o incluso negativos "
        "(Ortiz-Colón et al., 2018; Subhash y Cudney, 2016).")
    doc.add_paragraph(
        "En Chile, el uso de plataformas gamificadas en la docencia universitaria aumentó durante "
        "y después de la pandemia, pero existen pocas síntesis que orienten las decisiones de los "
        "docentes. Por ello, esta revisión busca sintetizar la evidencia empírica sobre el efecto "
        "de la gamificación en estudiantes de educación superior.")
    doc.add_heading("1.1 Pregunta de investigación y objetivos", level=2)
    doc.add_paragraph(
        "La pregunta de investigación que guía esta revisión es la siguiente: ¿Cuál es el efecto "
        "de las intervenciones de gamificación sobre la motivación y el rendimiento académico de "
        "estudiantes de educación superior?")
    doc.add_paragraph(
        "El objetivo general es sintetizar la evidencia empírica publicada entre 2013 y 2024 sobre "
        "dicho efecto. Los objetivos específicos son: (a) identificar los elementos de juego "
        "utilizados con mayor frecuencia; (b) describir sus efectos sobre la motivación, y "
        "(c) describir sus efectos sobre el rendimiento académico.")

    doc.add_heading("2. Metodología", level=1)
    doc.add_paragraph("La revisión se realizó siguiendo las recomendaciones de la declaración "
                      "PRISMA 2020 (Page et al., 2021).")
    doc.add_heading("2.1 Fuentes de información y estrategia de búsqueda", level=2)
    doc.add_paragraph(
        "La búsqueda se realizó el 12 de agosto de 2024 en las bases de datos Scopus, Web of "
        "Science, ERIC y Dialnet, y se complementó con una búsqueda manual en Google Académico. "
        "Se consideraron estudios publicados entre 2013 y 2024, en inglés o español. La Tabla 1 "
        "presenta las ecuaciones de búsqueda utilizadas en Scopus y Dialnet; las de las demás "
        "bases se encuentran en el Anexo 1.")
    titulo_tabla(doc, "Tabla 1. Ecuaciones de búsqueda")
    tabla(doc, [("Base de datos", "Ecuación de búsqueda"),
                ("Scopus", 'TITLE-ABS-KEY ( ( "gamification" OR "gamified" ) AND ( "higher '
                           'education" OR "university students" OR "undergraduate" ) AND '
                           '( "motivation" OR "academic performance" OR "achievement" ) )'),
                ("Dialnet", '( gamificación OR gamificado ) AND ( "educación superior" OR '
                            'universitarios ) AND ( motivación OR "rendimiento académico" )')],
          anchos=(3, 13))
    doc.add_heading("2.2 Criterios de elegibilidad", level=2)
    doc.add_paragraph(
        "Los criterios de inclusión fueron: (a) estudios empíricos con diseño experimental, "
        "cuasiexperimental o pre-post; (b) participantes de educación superior; (c) intervenciones "
        "que incorporaran al menos un elemento de juego, y (d) medición de la motivación o del "
        "rendimiento académico.")
    doc.add_paragraph(
        "Los criterios de exclusión fueron: (a) revisiones, ensayos teóricos y actas sin "
        "resultados; (b) estudios centrados en juegos serios completos en lugar de elementos de "
        "juego, y (c) textos completos no disponibles.")
    doc.add_heading("2.3 Selección de los estudios y extracción de datos", level=2)
    doc.add_paragraph(
        "Los registros se importaron a Rayyan (Ouzzani et al., 2016), donde se eliminaron los "
        "duplicados. Dos revisores examinaron de forma independiente los títulos y resúmenes y, "
        "luego, los textos completos; los desacuerdos se resolvieron por consenso. De cada estudio "
        "se extrajeron el país, el diseño, los participantes, los elementos de juego y los "
        "resultados principales.")
    doc.add_heading("2.4 Evaluación del riesgo de sesgo", level=2)
    doc.add_paragraph("El riesgo de sesgo de los estudios experimentales se evaluó con la "
                      "herramienta RoB 2 (Sterne et al., 2019).")

    doc.add_heading("3. Resultados", level=1)
    doc.add_heading("3.1 Selección de los estudios", level=2)
    doc.add_paragraph(
        "La búsqueda arrojó 624 registros (Scopus = 241; Web of Science = 198; ERIC = 112; "
        "Dialnet = 73). Tras eliminar 158 duplicados, se examinaron 466 títulos y resúmenes, de "
        "los cuales se excluyeron 421. Se evaluaron 45 textos completos y se excluyeron 38 por no "
        "cumplir los criterios de elegibilidad, por lo que se incluyeron 7 estudios. El diagrama "
        "de flujo se presenta en el Anexo 2.")
    doc.add_heading("3.2 Características de los estudios incluidos", level=2)
    doc.add_paragraph(
        "La Tabla 2 resume las características de los estudios incluidos. Cuatro se realizaron en "
        "Europa, uno en Estados Unidos y dos en Chile. Los elementos de juego más frecuentes "
        "fueron las insignias y las tablas de clasificación.")
    titulo_tabla(doc, "Tabla 2. Características de los estudios incluidos")
    tabla(doc, ESTUDIOS, anchos=(3.2, 2.2, 3, 3.6, 4))
    doc.add_heading("3.3 Efectos sobre la motivación", level=2)
    doc.add_paragraph(
        "Los resultados sobre la motivación fueron mixtos. Sailer et al. (2017) observaron que las "
        "insignias, las tablas de clasificación y los gráficos de desempeño aumentaron la "
        "satisfacción de la necesidad de competencia, y Rojas Tapia y Fuentes Araya (2022) "
        "informaron un aumento de la motivación intrínseca. En cambio, Hanus y Fox (2015) "
        "encontraron una disminución de la motivación intrínseca a lo largo del semestre, y "
        "Mekler et al. (2017) no observaron cambios. Buckley y Doyle (2016) señalaron que el "
        "efecto depende del tipo de motivación de cada estudiante.")
    doc.add_heading("3.4 Efectos sobre el rendimiento académico", level=2)
    doc.add_paragraph(
        "En cuanto al rendimiento, Domínguez et al. (2013) informaron mejores calificaciones en "
        "las actividades prácticas, pero un peor desempeño en las tareas escritas, mientras que "
        "Hanus y Fox (2015) observaron puntajes más bajos en el examen final. Muñoz y Castillo "
        "(2021) reportaron una mayor persistencia de los estudiantes de primer año que recibieron "
        "insignias digitales.")

    doc.add_heading("4. Discusión", level=1)
    doc.add_paragraph(
        "Los resultados coinciden con los metaanálisis previos, que informan efectos pequeños a "
        "moderados de la gamificación sobre el aprendizaje, con una gran heterogeneidad entre "
        "estudios (Homner y Sailer, 2020; Huang et al., 2020). Esta heterogeneidad podría "
        "explicarse porque el efecto depende de qué elementos de juego se utilicen y de cómo se "
        "integren en la actividad de aprendizaje (Sailer et al., 2017; Subhash y Cudney, 2016).")
    doc.add_paragraph(
        "Desde la teoría de la autodeterminación (Ryan y Deci, 2000), los elementos que refuerzan "
        "la competencia, como las insignias o los gráficos de desempeño, podrían favorecer la "
        "motivación intrínseca, mientras que una competencia excesiva podría reducirla, como "
        "sugieren los hallazgos de Hanus y Fox (2015).")
    doc.add_paragraph(
        "Entre las limitaciones de esta revisión se encuentran el número reducido de estudios "
        "incluidos, la diversidad de instrumentos para medir la motivación y la restricción a "
        "publicaciones en inglés y español.")

    doc.add_heading("5. Conclusiones", level=1)
    doc.add_paragraph(
        "La gamificación muestra efectos positivos, aunque heterogéneos, sobre la motivación y el "
        "rendimiento académico de estudiantes de educación superior. Se recomienda que los "
        "docentes seleccionen los elementos de juego según los objetivos de aprendizaje y que "
        "futuras investigaciones utilicen diseños experimentales con grupos de control y "
        "seguimientos más largos.")

    salto_de_pagina(doc)
    doc.add_heading("Referencias", level=1)
    for texto in REFERENCIAS:
        p = doc.add_paragraph(texto)
        p.paragraph_format.left_indent = Cm(1.27)       # sangría francesa (APA)
        p.paragraph_format.first_line_indent = Cm(-1.27)

    salto_de_pagina(doc)
    doc.add_heading("Anexos", level=1)
    doc.add_heading("Anexo 1. Ecuaciones de búsqueda en Web of Science y ERIC", level=2)
    tabla(doc, [("Base de datos", "Ecuación de búsqueda"),
                ("Web of Science", 'TS=(("gamification" OR "gamified") AND ("higher education" OR '
                                   '"university students") AND ("motivation" OR "academic '
                                   'performance"))'),
                ("ERIC", '(gamification OR gamified) AND ("higher education" OR "college '
                         'students") AND (motivation OR achievement)')],
          anchos=(3, 13))
    doc.add_heading("Anexo 2. Diagrama de flujo PRISMA", level=2)
    doc.add_paragraph(
        "Registros identificados (n = 624) → duplicados eliminados (n = 158) → registros "
        "examinados (n = 466) → textos completos evaluados (n = 45) → estudios incluidos (n = 7).")
    doc.save(str(ruta))


if __name__ == "__main__":
    crear(sys.argv[1])
