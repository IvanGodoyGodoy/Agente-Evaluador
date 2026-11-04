from evaluador.modelos import Referencia, RegistroBibliografico
from evaluador.verificacion.comparador import (apellido, campos_distintos, normalizar,
                                               normalizar_doi, similitud_titulo)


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
