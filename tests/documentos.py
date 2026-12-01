"""Documentos de prueba para la ingesta: un trabajo de estudiante ficticio en Word.

El PDF tests/datos/trabajo_ejemplo.pdf es este mismo documento convertido a PDF con un
procesador de texto, para probar la lectura de un PDF real con sangría francesa.
Para regenerarlo: python tests/documentos.py tests/datos/trabajo_ejemplo.docx y luego
convertirlo a PDF (por ejemplo, abriéndolo en Word y guardándolo como PDF).

Al verificar sus referencias con verificar_cli:
  - Borjalilu et al. (2019) tiene un título y coautores que no son los del artículo de su DOI
    (10.5812/ijpbs.84726): debe salir «con metadatos incorrectos» (título).
  - Martínez (2022) es inventada: debe salir «no encontrada».
  - Las demás son reales; el informe de la OMS no tiene DOI y depende de la cobertura.
"""

import sys

PREGUNTA = ("¿Cuál es la efectividad de las intervenciones de mindfulness mediante aplicaciones "
            "móviles en la salud mental de estudiantes universitarios?")

REFERENCIAS = [
    "Borjalilu, S., Mohammadi, A., & Mojtahedzadeh, R. (2019). A mobile-based mindfulness "
    "intervention for reducing academic stress in medical students. Iranian Journal of Psychiatry "
    "and Behavioral Sciences, 13(2), e84726. https://doi.org/10.5812/ijpbs.84726",
    "Champion, L., Economides, M., & Chandler, C. (2018). The efficacy of a brief app-based "
    "mindfulness intervention on psychosocial outcomes in healthy adults: A pilot randomised "
    "controlled trial. PLoS ONE, 13(12), e0209482. https://doi.org/10.1371/journal.pone.0209482",
    "Huberty, J., Green, J., Glissmann, C., Larkey, L., Puzia, M., & Lee, C. (2019). Efficacy of "
    "the mindfulness meditation mobile app \"Calm\" to reduce stress among college students: "
    "Randomized controlled trial. JMIR mHealth and uHealth, 7(6), e14273. "
    "https://doi.org/10.2196/14273",
    "Lee, R. A., & Jung, M. E. (2018). Evaluation of an mHealth app (DeStressify) on university "
    "students' mental health: Pilot trial. JMIR Mental Health, 5(1), e2. "
    "https://doi.org/10.2196/mental.8324",
    "Martínez, P. (2022). Inteligencia artificial y bienestar estudiantil en Chile: una revisión "
    "inventada. Revista Chilena de Psicología Digital, 4(1), 10-25.",
    "World Health Organization. (2022). World mental health report: Transforming mental health "
    "for all. World Health Organization.",
]


def crear_trabajo_docx(ruta, referencias=REFERENCIAS, con_pregunta=True) -> None:
    from docx import Document
    from docx.shared import Cm

    doc = Document()
    doc.add_paragraph("Universidad de Ejemplo - Metodología de la Investigación")
    doc.add_paragraph("Autores: Juan Pérez Soto, María González")
    doc.add_paragraph("Correo: juan.perez@ejemplo.cl  RUT: 12.345.678-9")
    doc.add_heading("Índice", level=1)
    doc.add_paragraph("Introducción .......... 3")
    doc.add_paragraph("Referencias .......... 12")
    doc.add_heading("1. Introducción", level=1)
    doc.add_paragraph("El estrés académico afecta a los estudiantes universitarios. Las "
                      "aplicaciones móviles de mindfulness se han propuesto como una alternativa.")
    if con_pregunta:
        doc.add_heading("1.1 Pregunta de investigación", level=2)
        doc.add_paragraph(PREGUNTA)
    doc.add_paragraph("El objetivo general de esta revisión es sintetizar la evidencia sobre el "
                      "efecto del mindfulness móvil en estudiantes universitarios.")
    doc.add_heading("2. Metodología", level=1)
    doc.add_paragraph("Se realizó una revisión sistemática siguiendo la declaración PRISMA 2020. "
                      "La búsqueda se efectuó en PubMed, Scopus, Web of Science y SciELO el 15 de "
                      "marzo de 2024, considerando estudios publicados entre 2015 y 2023.")
    tabla = doc.add_table(rows=2, cols=2)
    tabla.cell(0, 0).text = "Base de datos"
    tabla.cell(0, 1).text = "Ecuación de búsqueda"
    tabla.cell(1, 0).text = "PubMed"
    tabla.cell(1, 1).text = ('("mindfulness" OR "meditation") AND ("mobile app" OR smartphone) '
                             'AND "students"')
    doc.add_paragraph("Los criterios de inclusión fueron ensayos controlados en estudiantes "
                      "universitarios. Los criterios de exclusión fueron estudios sin grupo control.")
    doc.add_heading("3. Resultados", level=1)
    doc.add_paragraph("Se identificaron 345 registros y se incluyeron 10 estudios.")
    doc.add_heading("Referencias", level=1)
    for texto in referencias:
        parrafo = doc.add_paragraph(texto)
        parrafo.paragraph_format.left_indent = Cm(1.27)       # sangría francesa (APA)
        parrafo.paragraph_format.first_line_indent = Cm(-1.27)
    doc.add_heading("Anexos", level=1)
    doc.add_paragraph("Anexo 1. Diagrama de flujo PRISMA.")
    doc.save(str(ruta))


if __name__ == "__main__":
    crear_trabajo_docx(sys.argv[1])
