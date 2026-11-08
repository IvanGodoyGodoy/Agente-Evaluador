from evaluador.modelos import Referencia, RegistroBibliografico
from evaluador.verificacion.comparador import (apellido, campos_distintos, normalizar,
                                               normalizar_doi, parece_otra_obra,
                                               primer_autor_coincide, similitud_titulo)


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
