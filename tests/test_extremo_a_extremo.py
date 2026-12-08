"""Prueba de extremo a extremo con errores sembrados: ingesta, verificación y fiabilidad de la citación.

Usa el trabajo ficticio de tests/trabajo_gamificacion.py (Word y PDF). Las fuentes se simulan
con los metadatos reales de cada obra, comprobados en sus páginas (editorial, PubMed,
OpenAlex o repositorios), así que la prueba no usa internet. Con las APIs reales
(verificar_cli), el resultado coincidió con CLAVE en las 18 referencias (30 de noviembre de 2026).
"""

import dataclasses
from pathlib import Path

import pytest

from evaluador.ingesta import ingresar_trabajo
from evaluador.metricas.citacion import calcular_fiabilidad
from evaluador.modelos import RegistroBibliografico
from evaluador.servicios import crossref, datacite, openalex, semantic_scholar
from evaluador.verificacion.verificador import Verificador

DATOS = Path(__file__).parent / "datos"


def crossref_(titulo, primer_autor, anio, doi, anios):
    """CrossRef informa como año principal el de la publicación en línea, y también el impreso."""
    return RegistroBibliografico("crossref", titulo, [primer_autor], anio, doi, anios_validos=anios)


# Obras con DOI registrado en CrossRef.
CROSSREF = [
    crossref_("Gamification and student motivation", "Patrick Buckley", 2014,
              "10.1080/10494820.2014.964263", [2014, 2016]),
    crossref_('From game design elements to gamefulness: defining "gamification"',
              "Sebastian Deterding", 2011, "10.1145/2181037.2181040", [2011]),
    crossref_("Gamifying learning experiences: Practical implications and outcomes",
              "Adrián Domínguez", 2013, "10.1016/j.compedu.2012.12.020", [2013]),
    crossref_("Assessing the effects of gamification in the classroom: A longitudinal study on "
              "intrinsic motivation, social comparison, satisfaction, effort, and academic "
              "performance", "Michael D. Hanus", 2015, "10.1016/j.compedu.2014.08.019", [2014, 2015]),
    crossref_("The Gamification of Learning: a Meta-analysis", "Michael Sailer", 2019,
              "10.1007/s10648-019-09498-w", [2019, 2020]),
    crossref_("Gamification in theory and action: A survey", "Katie Seaborn", 2015,
              "10.1016/j.ijhcs.2014.09.006", [2014, 2015]),
    crossref_("Towards understanding the effects of individual gamification elements on intrinsic "
              "motivation and performance", "Elisa D. Mekler", 2017, "10.1016/j.chb.2015.08.048",
              [2015, 2017]),
    crossref_("Gamificación en educación: una panorámica sobre el estado de la cuestión",
              "Ana-María Ortiz-Colón", 2018, "10.1590/s1678-4634201844173773", [2018]),
    crossref_("Rayyan—a web and mobile app for systematic reviews", "Mourad Ouzzani", 2016,
              "10.1186/s13643-016-0384-4", [2016]),
    crossref_("The PRISMA 2020 statement: an updated guideline for reporting systematic reviews",
              "Matthew J Page", 2021, "10.1136/bmj.n71", [2021]),
    crossref_("Self-determination theory and the facilitation of intrinsic motivation, social "
              "development, and well-being.", "Richard M. Ryan", 2000, "10.1037/0003-066x.55.1.68",
              [2000]),
    crossref_("How gamification motivates: An experimental study of the effects of specific game "
              "design elements on psychological need satisfaction", "Michael Sailer", 2017,
              "10.1016/j.chb.2016.12.033", [2016, 2017]),
    crossref_("RoB 2: a revised tool for assessing risk of bias in randomised trials",
              "Jonathan A C Sterne", 2019, "10.1136/bmj.l4898", [2019]),
    crossref_("Gamified learning in higher education: A systematic review of the literature",
              "Sujit Subhash", 2018, "10.1016/j.chb.2018.05.028", [2018]),
]
# Obras que en el trabajo no traen su DOI correcto: solo se encuentran por título.
SOLO_OPENALEX = [
    RegistroBibliografico("openalex", "The impact of gamification in educational settings on "
                          "student learning outcomes: a meta-analysis", ["Rui Huang"], 2020,
                          "10.1007/s11423-020-09807-z"),
    RegistroBibliografico("openalex", "The Gamification of Learning and Instruction: Game-based "
                          "Methods and Strategies for Training and Education", ["Karl M. Kapp"], 2012),
]

CORRECTA = ("correcta", [], [])
CLAVE = [
    CORRECTA,                                                          # 01 Buckley y Doyle
    CORRECTA,                                                          # 02 Deterding et al.
    CORRECTA,                                                          # 03 Domínguez et al.
    ("correcta", [], ["titulo_parcial"]),                              # 04 Hanus y Fox, sin subtítulo
    ("con metadatos incorrectos", ["autores"], []),                    # 05 autores invertidos
    ("con metadatos incorrectos", ["doi"], ["doi_de_otra_obra"]),      # 06 DOI de Seaborn y Fels
    CORRECTA,                                                          # 07 Kapp (libro, sin DOI)
    CORRECTA,                                                          # 08 Mekler et al.
    ("no encontrada", [], []),                                         # 09 inventada, DOI inexistente
    CORRECTA,                                                          # 10 Ortiz-Colón et al.
    CORRECTA,                                                          # 11 Ouzzani et al.
    CORRECTA,                                                          # 12 Page et al.
    ("no encontrada", [], []),                                         # 13 inventada, sin DOI
    CORRECTA,                                                          # 14 Ryan y Deci
    CORRECTA,                                                          # 15 Sailer et al.
    CORRECTA,                                                          # 16 Sterne et al.
    ("con metadatos incorrectos", ["anio"], []),                       # 17 citada como 2016 (es 2018)
    ("datos insuficientes", [], []),                                   # 18 sin título
]


@pytest.fixture
def fuentes_simuladas(monkeypatch):
    por_doi = {r.doi: r for r in CROSSREF}
    # OpenAlex entrega sus propios registros, con un solo año.
    en_openalex = [dataclasses.replace(r, fuente="openalex", anios_validos=[]) for r in CROSSREF]
    en_openalex += SOLO_OPENALEX
    monkeypatch.setattr(crossref, "buscar_por_doi", lambda cliente, doi: por_doi.get(doi))
    monkeypatch.setattr(datacite, "buscar_por_doi", lambda cliente, doi: None)
    monkeypatch.setattr(openalex, "buscar_por_doi", lambda cliente, doi: None)
    monkeypatch.setattr(openalex, "buscar_por_titulo", lambda cliente, titulo, *a, **k: en_openalex)
    monkeypatch.setattr(semantic_scholar, "buscar_por_titulo", lambda cliente, titulo: [])


@pytest.mark.parametrize("formato", ["docx", "pdf"])
def test_la_ingesta_extrae_las_18_referencias(formato):
    trabajo = ingresar_trabajo(DATOS / f"trabajo_prueba_gamificacion.{formato}")
    assert trabajo.pregunta_metodo == "reglas"
    assert trabajo.pregunta.startswith("¿Cuál es el efecto de las intervenciones de gamificación")
    refs = trabajo.referencias
    assert len(refs) == 18 and set(trabajo.estilos) == {"apa"}
    assert sum(bool(r.doi) for r in refs) == 15 and sum(bool(r.titulo) for r in refs) == 17
    assert refs[2].autores[2] == "de-Marcos, L."
    b = trabajo.busqueda
    assert b.bases_de_datos == ["Scopus", "Web of Science", "Google Académico", "ERIC", "Dialnet"]
    assert b.ecuaciones and b.criterios_inclusion and b.criterios_exclusion and b.menciona_prisma


@pytest.mark.parametrize("formato", ["docx", "pdf"])
def test_la_verificacion_detecta_los_errores_sembrados(formato, fuentes_simuladas):
    trabajo = ingresar_trabajo(DATOS / f"trabajo_prueba_gamificacion.{formato}")
    verificador = Verificador(cliente=object())
    obtenido = []
    for ref in trabajo.referencias:
        r = verificador.verificar(ref)
        obtenido.append((r.estado.value, r.campos_distintos, r.alertas))
    assert obtenido == CLAVE


def test_fiabilidad_de_la_citacion_del_trabajo(fuentes_simuladas):
    trabajo = ingresar_trabajo(DATOS / "trabajo_prueba_gamificacion.docx")
    verificador = Verificador(cliente=object())
    m = calcular_fiabilidad([verificador.verificar(ref) for ref in trabajo.referencias])
    # 18 referencias: la incompleta no entra en las tasas.
    assert (m.total, m.verificadas, m.datos_insuficientes) == (18, 17, 1)
    assert (m.correctas, m.metadatos_incorrectos, m.no_encontradas) == (12, 3, 2)
    assert m.tasa_no_encontradas == pytest.approx(2 / 17)
    assert m.tasa_metadatos_incorrectos == pytest.approx(3 / 17)
    assert m.campos_distintos == {"autores": 1, "anio": 1, "doi": 1}
    assert m.alertas == {"doi_de_otra_obra": 1, "titulo_parcial": 1}
    assert m.por_revisar == [5, 6, 9, 13, 17, 18]
