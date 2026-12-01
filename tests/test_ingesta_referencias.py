"""Ingesta: sección de referencias y descomposición de cada referencia (RF-02, RF-03)."""

import pytest

from evaluador.ingesta.lectura import Documento, Linea, Parrafo
from evaluador.ingesta.referencias import (agrupar_por_inicio, descomponer, encontrar_seccion,
                                           extraer_referencias, separar_lineas_pdf)


# ------------------------------------------------------------- descomposición
@pytest.mark.parametrize("texto, estilo, titulo, anio, doi, primer_autor", [
    # APA 7
    ("Huberty, J., Green, J., Puzia, M., & Lee, C. (2019). Efficacy of the mindfulness meditation "
     "mobile app \"Calm\" to reduce stress among college students: Randomized controlled trial. "
     "JMIR mHealth and uHealth, 7(6), e14273. https://doi.org/10.2196/14273",
     "apa", "Efficacy of the mindfulness meditation mobile app \"Calm\" to reduce stress among "
     "college students: Randomized controlled trial", 2019, "10.2196/14273", "Huberty, J."),
    ("World Health Organization. (2022). World mental health report: Transforming mental health "
     "for all. WHO.", "apa", "World mental health report: Transforming mental health for all",
     2022, "", "World Health Organization"),
    ("Ministerio de Salud. (s. f.). Guía clínica de depresión. https://www.minsal.cl/guia",
     "apa", "Guía clínica de depresión", None, "", "Ministerio de Salud"),
    ("Smith, J. (2021). Does mindfulness reduce anxiety? A meta-analysis. Journal of Anxiety, "
     "3(2), 10-20. doi:10.1000/xyz123", "apa", "Does mindfulness reduce anxiety?", 2021,
     "10.1000/xyz123", "Smith, J."),
    # ISO 690
    ("PAGE, M. J., et al. The PRISMA 2020 statement: an updated guideline for reporting systematic "
     "reviews. BMJ, 2021, 372, n71. DOI: 10.1136/bmj.n71", "iso690",
     "The PRISMA 2020 statement: an updated guideline for reporting systematic reviews", 2021,
     "10.1136/bmj.n71", "PAGE, M. J."),
    ("PÉREZ GONZÁLEZ, J. y GÓMEZ, M. Mindfulness en estudiantes universitarios chilenos. Revista "
     "Médica de Chile, 2019, vol. 147, no 3, p. 300-310.", "iso690",
     "Mindfulness en estudiantes universitarios chilenos", 2019, "", "PÉREZ GONZÁLEZ, J."),
    # Vancouver
    ("Page MJ, McKenzie JE, Bossuyt PM, Boutron I, Hoffmann TC, Mulrow CD, et al. The PRISMA 2020 "
     "statement: an updated guideline for reporting systematic reviews. BMJ. 2021;372:n71. "
     "doi:10.1136/bmj.n71", "vancouver",
     "The PRISMA 2020 statement: an updated guideline for reporting systematic reviews", 2021,
     "10.1136/bmj.n71", "Page MJ"),
    ("Raevuori A, Vahlberg T, Korhonen T, Hilgert O, Aittakumpu-Hyden R, Forman-Hoffman V. A "
     "therapist-guided smartphone app for major depression in young adults: a randomized clinical "
     "trial. J Affect Disord. 2021 Apr 15;286:228-38.", "vancouver",
     "A therapist-guided smartphone app for major depression in young adults: a randomized "
     "clinical trial", 2021, "", "Raevuori A"),
    # Markdown de una herramienta de IA
    ("Smith, A. B., & Johnson, C. (2021). Mindfulness apps and academic performance. *Journal of "
     "Digital Wellbeing*, 12(3), 45-67.", "apa", "Mindfulness apps and academic performance", 2021,
     "", "Smith, A. B."),
])
def test_descompone_los_estilos_mas_usados(texto, estilo, titulo, anio, doi, primer_autor):
    referencia, reconocido = descomponer(texto)
    assert reconocido == estilo
    assert referencia.titulo == titulo
    assert referencia.anio == anio and referencia.doi == doi
    assert referencia.autores[0] == primer_autor
    assert referencia.texto_original == " ".join(texto.split())  # RF-03: se conserva el original


def test_conserva_todos_los_autores_apa_incluido_el_ultimo():
    referencia, _ = descomponer("Lee, R. A., & Jung, M. E. (2018). Evaluation of an mHealth app. "
                                "JMIR Mental Health, 5(1), e2.")
    assert referencia.autores == ["Lee, R. A.", "Jung, M. E."]


def test_conserva_las_particulas_en_minuscula_de_los_apellidos():
    referencia, _ = descomponer("Domínguez, A., Saenz-de-Navarrete, J., de-Marcos, L., & van der "
                                "Waal, M. (2013). Gamifying learning experiences. Computers & "
                                "Education, 63, 380-392.")
    assert referencia.autores == ["Domínguez, A.", "Saenz-de-Navarrete, J.", "de-Marcos, L.",
                                  "van der Waal, M."]
    referencia, _ = descomponer("van der Waal, M. (2019). Otro estudio sobre ansiedad. Revista, 3, 4.")
    assert referencia.autores == ["van der Waal, M."]


def test_una_referencia_sin_estilo_reconocible_conserva_lo_que_se_pueda():
    referencia, estilo = descomponer("Estudio sobre ansiedad en universitarios, informe 2020")
    assert estilo == "generico" and referencia.anio == 2020
    assert referencia.titulo == "Estudio sobre ansiedad en universitarios, informe 2020"


# ------------------------------------------------------------- sección y separación
def documento(*textos, formato="docx"):
    parrafos = [Parrafo(t[1:], titulo=True) if t.startswith("#") else Parrafo(t) for t in textos]
    return Documento("prueba", formato, parrafos)


def test_la_seccion_es_la_ultima_referencias_y_termina_en_los_anexos():
    doc = documento("#Índice", "Referencias .......... 12", "#Introducción", "Texto.",
                    "#Referencias", "Smith, J. (2020). Un título largo aquí. Revista, 1(2), 3-4.",
                    "#Anexos", "Lee, K. (2019). Esto es un anexo, no una referencia. Rev, 1.")
    seccion = encontrar_seccion(doc)
    assert (seccion.inicio, seccion.fin) == (4, 6)
    referencias = extraer_referencias(doc, seccion)
    assert [r.titulo for r, _ in referencias] == ["Un título largo aquí"]


def test_reconoce_titulos_en_otros_idiomas_y_numerados():
    for titulo in ("References", "6. Referencias bibliográficas", "BIBLIOGRAFÍA", "Bibliography:"):
        assert encontrar_seccion(documento("Texto", "#" + titulo, "Smith, J. (2020). T. R.")) is not None
    assert encontrar_seccion(documento("Fuentes de información para esta revisión")) is None


def test_une_las_lineas_que_no_inician_una_referencia():
    lineas = ["1. Smith, J. (2020). Un título que sigue", "en la línea siguiente. Revista, 1, 2.",
              "2. Lee MJ, Kim A. Otro estudio distinto. BMJ. 2019;3:4."]
    assert agrupar_por_inicio(lineas) == [
        "1. Smith, J. (2020). Un título que sigue en la línea siguiente. Revista, 1, 2.",
        "2. Lee MJ, Kim A. Otro estudio distinto. BMJ. 2019;3:4."]


def test_en_pdf_separa_por_la_sangria_francesa_y_une_el_doi_cortado():
    lineas = [Linea("Smith, J. (2020). A long title about mindfulness in", 90, 1),
              Linea("students. Journal, 1(2), 3-4. https://doi.org/10.1000/", 126, 1),
              Linea("abc.2020.01", 126, 1),
              Linea("Lee, K. (2019). Another study. Rev, 1.", 90, 2)]
    textos = separar_lineas_pdf(lineas)
    assert len(textos) == 2
    referencia, _ = descomponer(textos[0])
    assert referencia.titulo == "A long title about mindfulness in students"
    assert referencia.doi == "10.1000/abc.2020.01"


def test_sin_titulo_de_referencias_toma_los_parrafos_que_parecen_referencias():
    doc = documento("Estos son algunos estudios relevantes:",
                    "- Lee, R. A., & Jung, M. E. (2018). Evaluation of an mHealth app. JMIR, 5(1), e2.",
                    "- Noone C, Hogan MJ. A randomised trial of online mindfulness. BMC Psychol. 2018;6:13.",
                    "Espero que te sirvan para tu revisión de 2024.", formato="texto")
    referencias = extraer_referencias(doc, encontrar_seccion(doc))
    assert [estilo for _, estilo in referencias] == ["apa", "vancouver"]


def test_en_pdf_sin_sangria_no_separa_una_lista_de_autores_cortada():
    lineas = [Linea("PAGE, M. J., MCKENZIE, J. E.,", 90, 1),
              Linea("BOSSUYT, P. M., et al. The PRISMA 2020 statement. BMJ, 2021, 372.", 90, 1),
              Linea("PÉREZ, J. y GÓMEZ, M. Mindfulness en estudiantes. Rev, 2019, 147.", 90, 1)]
    textos = separar_lineas_pdf(lineas)
    assert len(textos) == 2
    referencia, estilo = descomponer(textos[0])
    assert estilo == "iso690" and referencia.titulo == "The PRISMA 2020 statement"
    assert referencia.autores[:2] == ["PAGE, M. J.", "MCKENZIE, J. E."]


def test_en_word_una_referencia_que_empieza_con_minuscula_no_se_une_a_la_anterior():
    parrafos = ["Smith, J. (2020). Un estudio. Revista, 1, 2.",
                "van der Waal, M. (2019). Otro estudio sobre ansiedad. Revista, 3, 4."]
    assert agrupar_por_inicio(parrafos) == parrafos


def test_en_pdf_reconoce_la_sangria_de_primera_linea():
    lineas = [Linea("Smith, J. (2020). A long title about mindfulness in", 126, 1),
              Linea("students. Journal, 1(2), 3-4.", 90, 1),
              Linea("Lee, K. (2019). Another study about anxiety. Rev, 1.", 126, 1),
              Linea("Final page numbers 10-20.", 90, 1)]
    assert [descomponer(t)[0].titulo for t in separar_lineas_pdf(lineas)] == [
        "A long title about mindfulness in students", "Another study about anxiety"]
