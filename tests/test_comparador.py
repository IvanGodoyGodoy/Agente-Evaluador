from evaluador.modelos import Referencia, RegistroBibliografico
from evaluador.verificacion.comparador import (apellido, campos_distintos, coincidencia_titulo,
                                               comparar, normalizar, normalizar_doi,
                                               parece_otra_obra, primer_autor_coincide,
                                               similitud_titulo, titulo_principal)


def test_normalizar_quita_tildes_y_signos():
    assert normalizar("Evaluación: ¿Ética?") == "evaluacion etica"


def test_normalizar_doi():
    assert normalizar_doi("https://doi.org/10.1136/BMJ.N71") == "10.1136/bmj.n71"
    assert normalizar_doi("doi: 10.1136/bmj.n71") == "10.1136/bmj.n71"


def test_apellido_en_ambos_formatos():
    assert apellido("PAGE, M. J.") == "page"
    assert apellido("Matthew J. Page") == "page"


def test_titulos_con_diferencias_menores_son_similares():
    a = "The PRISMA 2020 statement: an updated guideline for reporting systematic reviews"
    b = "The PRISMA 2020 Statement - An Updated Guideline for Reporting Systematic Reviews."
    assert similitud_titulo(a, b) >= 95


def test_detecta_anio_incorrecto():
    ref = Referencia("...", titulo="Titulo X", autores=["SHEA, B."], anio=2015)
    reg = RegistroBibliografico("crossref", "Titulo X", ["Shea"], 2017)
    assert campos_distintos(ref, reg) == ["anio"]


def test_tolera_un_anio_de_diferencia():
    ref = Referencia("...", titulo="Titulo X", autores=["SHEA, B."], anio=2016)
    reg = RegistroBibliografico("crossref", "Titulo X", ["Shea"], 2017)
    assert campos_distintos(ref, reg) == []


def test_apellido_en_formato_vancouver():
    assert apellido("Page MJ") == "page"
    assert apellido("Shea B.J.") == "shea"
    assert apellido("Gonzalez Perez M") == "gonzalez perez"


def test_apellidos_compuestos_y_con_particulas_coinciden():
    gonzalez = RegistroBibliografico("crossref", "T", ["María González Pérez"], 2020)
    assert primer_autor_coincide(Referencia("...", autores=["GONZÁLEZ PÉREZ, M."]), gonzalez)
    assert primer_autor_coincide(Referencia("...", autores=["González-Pérez M"]), gonzalez)
    fuente = RegistroBibliografico("crossref", "T", ["Juan de la Fuente"], 2020)
    assert primer_autor_coincide(Referencia("...", autores=["DE LA FUENTE, J."]), fuente)


def test_apellido_distinto_no_coincide():
    page = RegistroBibliografico("crossref", "T", ["Matthew J. Page"], 2021)
    assert not primer_autor_coincide(Referencia("...", autores=["MARTINEZ, L."]), page)


def test_otra_obra_solo_si_no_coinciden_titulo_ni_autor():
    prisma = RegistroBibliografico("crossref", "The PRISMA 2020 statement: an updated guideline "
                                   "for reporting systematic reviews", ["Page"], 2021)
    inventada = Referencia("...", titulo="Agentes autonomos para evaluar tesis",
                           autores=["MARTINEZ, L."])
    abreviada = Referencia("...", titulo="The PRISMA 2020 statement", autores=["PAGE, M. J."])
    assert parece_otra_obra(inventada, prisma)
    assert not parece_otra_obra(abreviada, prisma)  # mismo autor: no se acusa


PRISMA_COMPLETO = ("The PRISMA 2020 statement: an updated guideline for reporting "
                   "systematic reviews")


def test_titulo_principal_quita_el_subtitulo():
    assert titulo_principal(PRISMA_COMPLETO) == "The PRISMA 2020 statement"
    assert titulo_principal("Is AI reliable? A systematic review") == "Is AI reliable"
    assert titulo_principal("Deep learning - a review") == "Deep learning"
    assert titulo_principal("COVID-19 and mental health") == "COVID-19 and mental health"


def test_coincidencia_de_titulo_completa_parcial_o_ninguna():
    assert coincidencia_titulo(PRISMA_COMPLETO, PRISMA_COMPLETO) == "completa"
    assert coincidencia_titulo("The PRISMA 2020 statement", PRISMA_COMPLETO) == "parcial"
    assert coincidencia_titulo("Agentes autonomos para evaluar tesis", PRISMA_COMPLETO) == ""


def test_titulo_principal_muy_corto_no_basta():
    amstar = ("AMSTAR 2: a critical appraisal tool for systematic reviews that include "
              "randomised or non-randomised studies of healthcare interventions, or both")
    assert coincidencia_titulo("AMSTAR 2", amstar) == ""


def test_titulo_sin_subtitulo_es_observacion_y_no_error():
    reg = RegistroBibliografico("openalex", PRISMA_COMPLETO, ["Matthew J. Page"], 2021)
    ref = Referencia("...", titulo="The PRISMA 2020 statement", autores=["PAGE, M. J."], anio=2021)
    assert comparar(ref, reg) == ([], ["titulo_parcial"])


def test_anio_estricto_si_crossref_informa_fechas_en_linea_e_impresa():
    reg = RegistroBibliografico("crossref", "Titulo X", ["Shea"], 2020, anios_validos=[2020, 2021])
    assert campos_distintos(Referencia("...", titulo="Titulo X", anio=2021), reg) == []
    assert campos_distintos(Referencia("...", titulo="Titulo X", anio=2019), reg) == ["anio"]


def test_anio_con_un_anio_de_diferencia_es_observacion():
    reg = RegistroBibliografico("openalex", "Titulo X", ["Shea"], 2017)
    ref = Referencia("...", titulo="Titulo X", autores=["SHEA, B."], anio=2016)
    assert comparar(ref, reg) == ([], ["anio_aproximado"])
