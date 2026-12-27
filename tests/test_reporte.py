"""Reporte de un trabajo (RF-15) y comando evaluar_cli, con el trabajo de gamificación,
incluida la completitud de su búsqueda (RF-11) con el agente y el LLM simulados."""

import dataclasses
import json
from pathlib import Path

import pytest
from llm_simulado import LLMSimulado, plan
from test_agente import FuentesSimuladas
from test_extremo_a_extremo import CROSSREF, SOLO_OPENALEX

from evaluador import config, evaluar_cli
from evaluador.busqueda import agente
from evaluador.ingesta import ingresar_trabajo
from evaluador.metricas import citacion, diversidad, prisma_s
from evaluador.modelos import RegistroBibliografico
from evaluador.reporte import a_html, construir_reporte
from evaluador.reporte.contenido import NOTA_SIN_PREGUNTA
from evaluador.servicios import crossref, datacite, openalex, semantic_scholar
from evaluador.servicios.llm import ErrorConfiguracionLLM
from evaluador.verificacion.verificador import Verificador

DOCX = Path(__file__).parent / "datos" / "trabajo_prueba_gamificacion.docx"


def obra(idioma, abierta, pais):
    return {"id": "https://openalex.org/W1", "language": idioma,
            "open_access": {"is_oa": abierta, "oa_status": "gold" if abierta else "closed"},
            "authorships": [{"author_position": "first", "countries": [pais]}]}


@pytest.fixture
def fuentes_simuladas(monkeypatch):
    """Las fuentes de la verificación, con los metadatos reales de cada obra, y un OpenAlex
    simulado para la diversidad (en esta prueba todas las obras dicen lo mismo)."""
    por_doi = {r.doi: r for r in CROSSREF}
    en_openalex = [dataclasses.replace(r, fuente="openalex", anios_validos=[]) for r in CROSSREF]
    en_openalex += SOLO_OPENALEX
    monkeypatch.setattr(crossref, "buscar_por_doi", lambda cliente, doi: por_doi.get(doi))
    monkeypatch.setattr(datacite, "buscar_por_doi", lambda cliente, doi: None)
    monkeypatch.setattr(openalex, "buscar_por_doi", lambda cliente, doi: None)
    monkeypatch.setattr(openalex, "buscar_por_titulo", lambda cliente, titulo, *a, **k: en_openalex)
    monkeypatch.setattr(semantic_scholar, "buscar_por_titulo", lambda cliente, titulo: [])
    monkeypatch.setattr(openalex, "obtener_obra",
                        lambda cliente, doi="", identificador="": obra("en", True, "US"))


@pytest.fixture
def reporte(fuentes_simuladas):
    trabajo = ingresar_trabajo(DOCX)
    resultados = [Verificador(cliente=object()).verificar(ref) for ref in trabajo.referencias]
    return construir_reporte(trabajo, resultados, citacion.calcular_fiabilidad(resultados),
                             prisma_s.evaluar_prisma_s(trabajo.busqueda),
                             diversidad.calcular_diversidad(resultados, cliente=None))


def test_el_reporte_reune_las_dimensiones_y_la_evidencia(reporte):
    assert reporte["trabajo"]["archivo"] == "trabajo_prueba_gamificacion.docx"  # sin la ruta
    assert reporte["referencias_senaladas"] == [5, 6, 9, 13, 17, 18]
    etica = reporte["etica"]
    assert etica["fiabilidad_citacion"]["tasa_no_encontradas"] == pytest.approx(2 / 17)
    assert etica["transparencia_prisma_s"]["informados"] == 7
    assert etica["transparencia_prisma_s"]["aplicables"] == 10
    assert etica["diversidad_fuentes"]["encontradas"] == 15
    assert reporte["desempeno"]["completitud"] is None
    ficha = reporte["referencias"][5]  # la [06], con el DOI de otra obra
    assert ficha["difiere"] == ["doi"] and ficha["alertas"] == ["doi_de_otra_obra"]
    assert ficha["encontrada"]["doi"] == "10.1007/s11423-020-09807-z"
    assert reporte["trazabilidad"]["llm"] is None
    json.dumps(reporte)  # se puede guardar como JSON


def test_la_pagina_resume_cada_dimension(reporte):
    pagina = a_html(reporte)
    assert pagina.startswith("<!DOCTYPE html>")
    assert "Este reporte no emite un juicio final sobre el trabajo" in pagina
    assert "Referencias que revisar (6)" in pagina
    assert "11,8 %" in pagina and "17,6 %" in pagina
    assert ("7 de 10 ítems aplicables informados (70,0 %); 6 condicionales sin mención, "
            "fuera del cálculo") in pagina
    assert "7 de 10 ítems aplicables</" in pagina  # la tarjeta del resumen
    assert "Los ítems condicionales (2, 3, 4, 7, 11, 12, 14 y 16)" in pagina
    assert "2. Búsqueda simultánea en varias bases <em>(condicional)</em>" in pagina
    assert pagina.count("No aplica o no determinable") == 6
    assert pagina.count('<tr class="grupo">') == 4  # los cuatro grupos de PRISMA-S
    assert "13. Fechas de las búsquedas" in pagina
    assert 'href="https://doi.org/10.1016/j.chb.2018.05.028"' in pagina  # evidencia de la [17]
    assert "Completitud de la búsqueda" in pagina and "No evaluada" in pagina
    assert "No se usó un LLM" in pagina
    assert "Tiempo de procesamiento" not in pagina  # no se midió
    reporte["trazabilidad"]["duracion_segundos"] = 135.2
    assert "Tiempo de procesamiento: 2 min 15 s." in a_html(reporte)
    reporte["trazabilidad"]["duracion_segundos"] = 42.0
    assert "Tiempo de procesamiento: 42 s." in a_html(reporte)


def test_la_pagina_escapa_el_texto_del_trabajo(reporte):
    reporte["trabajo"]["pregunta"] = "<script>alert('x')</script>"
    reporte["referencias"][4]["texto"] = "<img src=x onerror=alert(1)>"
    pagina = a_html(reporte)
    assert "<script>alert" not in pagina and "<img src=x" not in pagina
    assert "&lt;script&gt;" in pagina and "&lt;img src=x" in pagina


def test_evaluar_cli_genera_el_reporte(tmp_path, monkeypatch, capsys, fuentes_simuladas):
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(evaluar_cli, "ClienteHTTP", lambda: object())
    abiertos = []
    monkeypatch.setattr(evaluar_cli.webbrowser, "open", abiertos.append)
    assert evaluar_cli.main([str(DOCX), "--abrir"]) == 0
    salida = capsys.readouterr().out
    assert "  [17] con metadatos incorrectos (difiere: anio)" in salida
    assert "Transparencia de la búsqueda (PRISMA-S): 7 de 10 ítems aplicables informados (70,0 %); 6 condicionales sin mención, fuera del cálculo." in salida
    [html] = (tmp_path / "registros" / "reportes").glob("*.html")
    [datos] = (tmp_path / "registros" / "reportes").glob("*.json")
    assert html.stem == datos.stem and html.stem.startswith("trabajo_prueba_gamificacion_")
    guardado = json.loads(datos.read_text("utf-8"))
    assert guardado["referencias_senaladas"] == [5, 6, 9, 13, 17, 18]
    assert guardado["trazabilidad"]["duracion_segundos"] >= 0
    assert "Tiempo de procesamiento: " in salida
    assert abiertos == [html.resolve().as_uri()]


def test_evaluar_cli_avisa_si_no_puede_leer_el_trabajo(tmp_path, capsys):
    assert evaluar_cli.main([str(tmp_path / "trabajo.odt")]) == 1
    assert "formato no admitido" in capsys.readouterr().out


# ---------------------------------------------------------------------- completitud (RF-11)
def estudio(titulo, doi="", anio=2019, autor="Autor"):
    return RegistroBibliografico("openalex", titulo, [autor], anio, doi=doi, tipo="article")


HANUS = estudio("Assessing the effects of gamification in the classroom: A longitudinal study on "
                "intrinsic motivation, social comparison, satisfaction, effort, and academic "
                "performance", "10.1016/j.compedu.2014.08.019", 2015, "Michael D. Hanus")
HUANG = estudio("The impact of gamification in educational settings on student learning "
                "outcomes: a meta-analysis", "10.1007/s11423-020-09807-z", 2020, "Rui Huang")
SEABORN = estudio("Gamification in theory and action: A survey", "10.1016/j.ijhcs.2014.09.006",
                  2015, "Katie Seaborn")
MEKLER = estudio("Towards understanding the effects of individual gamification elements on "
                 "intrinsic motivation and performance", "", 2017, "Elisa D. Mekler")  # sin DOI
QUIZZES = estudio("Gamified quizzes and exam performance in a university statistics course",
                  "10.5555/gamif.2019.1", 2019)
PLATAFORMA = estudio("Effects of a gamified learning platform on engagement of engineering "
                     "students", "10.5555/gamif.2021.2", 2021)
ANTIGUO = estudio("Gamification of an undergraduate course: a pilot study",
                  "10.5555/gamif.2011.3", 2011)
EJERCICIO = estudio("Physical exercise and stress among older adults", "10.5555/otro.1", 2018)

SIN_PREGUNTA = """Gamificación en la universidad

Introducción
Este trabajo resume algunos estudios sobre gamificación en la educación superior.

Referencias
Hanus, M. D., & Fox, J. (2015). Assessing the effects of gamification in the classroom: A \
longitudinal study on intrinsic motivation, social comparison, satisfaction, effort, and academic \
performance. Computers & Education, 80, 152–161. https://doi.org/10.1016/j.compedu.2014.08.019
"""


def juez(titulo):
    """El LLM simulado: lo que trata de gamificación es pertinente; la plataforma, solo
    probablemente (puntaje 2)."""
    titulo = titulo.lower()
    if "platform" in titulo:
        return 2
    return 3 if "gamif" in titulo else 0


@pytest.fixture
def agente_simulado(monkeypatch):
    """El agente con fuentes y LLM simulados."""
    fuentes = FuentesSimuladas(
        openalex={"gamification higher education": [HANUS, SEABORN, QUIZZES, EJERCICIO, ANTIGUO]},
        semantic_scholar={"gamification higher education": [HUANG],
                          "gamified learning university": [MEKLER, PLATAFORMA]})
    monkeypatch.setattr(agente, "FUENTES", fuentes.fuentes())
    llm = LLMSimulado([plan("gamification higher education"), plan("gamified learning university"),
                       plan(terminar=True)], juez=juez)
    monkeypatch.setattr(evaluar_cli, "ClienteLLM", lambda: llm)
    return fuentes, llm


def evaluar(tmp_path, monkeypatch, *opciones, archivo=DOCX):
    """Ejecuta evaluar_cli y devuelve el reporte (JSON) y la página HTML."""
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(evaluar_cli, "ClienteHTTP", lambda: object())
    assert evaluar_cli.main([str(archivo), *opciones]) == 0
    [datos] = (tmp_path / "registros" / "reportes").glob("*.json")
    [pagina] = (tmp_path / "registros" / "reportes").glob("*.html")
    return json.loads(datos.read_text("utf-8")), pagina.read_text("utf-8")


def test_evaluar_cli_estima_la_completitud(tmp_path, monkeypatch, capsys, fuentes_simuladas,
                                          agente_simulado):
    fuentes, llm = agente_simulado
    reporte, pagina = evaluar(tmp_path, monkeypatch, "--completitud")
    salida = capsys.readouterr().out

    # El agente busca solo hasta la fecha de búsqueda que informa el trabajo.
    assert {limite for *_, limite in fuentes.llamadas} == {"2024-08-12"}
    c = reporte["desempeno"]["completitud"]
    assert (c["fecha_limite"]["fecha"], c["fecha_limite"]["origen"]) == ("2024-08-12", "informada")
    assert (c["periodo"]["desde"], c["periodo"]["hasta"]) == (2013, 2024)  # «entre 2013 y 2024»
    assert {(s["referencia"], s["criterio"]) for s in c["estudios_citados"]} == {
        (4, "doi"), (6, "doi"), (8, "titulo")}
    # La [06] cita por error el DOI de Seaborn y Fels: esa obra no cuenta como citada.
    assert {s["titulo"] for s in c["estudios_omitidos"]} == {SEABORN.titulo, QUIZZES.titulo,
                                                             PLATAFORMA.titulo}
    assert [s["titulo"] for s in c["estudios_fuera_de_periodo"]] == [ANTIGUO.titulo]  # 2011
    assert c["cobertura"] == pytest.approx(3 / 6)
    assert c["pertinentes_por_puntaje"] == {"3": 6, "2": 1}
    assert c["omitidos_por_puntaje"] == {"3": 2, "2": 1}
    assert reporte["desempeno"]["busqueda_agente"]["detalle"]["total_pertinentes"] == 7
    assert reporte["desempeno"]["nota"] is None
    assert reporte["trazabilidad"]["usos_llm"] == ["busqueda_agente"]
    # Del trabajo, al LLM solo llega la pregunta: nunca sus referencias.
    enviado = " ".join(m["content"] for _, mensajes, _ in llm.llamadas for m in mensajes)
    assert "gamificación sobre la motivación" in enviado
    assert "Homner" not in enviado and "Ouzzani" not in enviado

    assert ("Completitud de la búsqueda: el trabajo cita 3 de 6 estudios pertinentes que "
            "encontró el agente (50,0 %).") in salida
    assert "  Pertinentes según el LLM: 6 con puntaje 3 y 1 con puntaje 2." in salida
    assert "  ciclo 1:" in salida  # el progreso del agente
    assert "cita 3 de 6 estudios pertinentes del agente" in pagina  # tarjeta del resumen
    assert "Estudios potencialmente omitidos (3)" in pagina
    # Agrupados por puntaje: también aparecen los probablemente pertinentes.
    assert "Puntaje 3: claramente pertinentes (2)" in pagina
    assert "Puntaje 2: probablemente pertinentes (1)" in pagina
    assert pagina.index("Puntaje 3: claramente") < pagina.index(PLATAFORMA.titulo)
    assert "de los pertinentes hay 6 con puntaje 3 y 1 con puntaje 2" in pagina
    assert "Estudios pertinentes que el trabajo cita (3)" in pagina
    assert "Fuera del período del trabajo (1)" in pagina
    assert "12 de agosto de 2024, la fecha de búsqueda que informa el trabajo" in pagina
    assert 'href="https://doi.org/10.1016/j.ijhcs.2014.09.006"' in pagina
    assert "Se usó el LLM simulado para la búsqueda del agente" in pagina

    # Lo que viene de las fuentes o del LLM se escapa.
    omitido = reporte["desempeno"]["completitud"]["estudios_omitidos"][0]
    omitido["titulo"], omitido["motivo"] = "<script>alert(1)</script>", "<img src=x>"
    pagina = a_html(reporte)
    assert "<script>alert" not in pagina and "<img src=x>" not in pagina
    assert "&lt;script&gt;" in pagina and "&lt;img src=x&gt;" in pagina


def test_la_fecha_limite_se_puede_indicar_al_evaluar(tmp_path, monkeypatch, fuentes_simuladas,
                                                    agente_simulado):
    fuentes, _ = agente_simulado
    reporte, pagina = evaluar(tmp_path, monkeypatch, "--completitud", "--fecha-limite", "2019-12-31")
    assert {limite for *_, limite in fuentes.llamadas} == {"2019-12-31"}
    c = reporte["desempeno"]["completitud"]
    assert c["fecha_limite"] == {"fecha": "2019-12-31", "origen": "indicada", "evidencia": ""}
    # Los estudios de 2020 y 2021 quedan fuera de la búsqueda.
    encontrados = {s["titulo"] for s in c["estudios_omitidos"] + c["estudios_citados"]}
    assert HUANG.titulo not in encontrados and PLATAFORMA.titulo not in encontrados
    assert "31 de diciembre de 2019, indicada al evaluar el trabajo" in pagina


def test_sin_pregunta_no_se_estima_la_completitud(tmp_path, monkeypatch, capsys,
                                                 fuentes_simuladas, agente_simulado):
    fuentes, llm = agente_simulado
    trabajo = tmp_path / "sin_pregunta.txt"
    trabajo.write_text(SIN_PREGUNTA, encoding="utf-8")
    reporte, pagina = evaluar(tmp_path, monkeypatch, "--completitud", archivo=trabajo)
    assert fuentes.llamadas == [] and llm.llamadas == []
    assert reporte["desempeno"]["completitud"] is None
    assert reporte["desempeno"]["nota"] == NOTA_SIN_PREGUNTA
    assert reporte["trazabilidad"]["llm"] is None  # configurado, pero no se usó
    assert f"Completitud de la búsqueda: {NOTA_SIN_PREGUNTA}" in capsys.readouterr().out
    assert "no tiene una pregunta de investigación identificada" in pagina


def test_la_completitud_requiere_el_llm_configurado(tmp_path, monkeypatch, capsys):
    def sin_configurar():
        raise ErrorConfiguracionLLM("Falta configurar el LLM en el archivo .env.")
    monkeypatch.setattr(evaluar_cli, "ClienteLLM", sin_configurar)
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    assert evaluar_cli.main([str(DOCX), "--completitud"]) == 1
    assert capsys.readouterr().out.strip() == "Falta configurar el LLM en el archivo .env."
    assert not (tmp_path / "registros").exists()  # no alcanzó a evaluar nada


def test_la_fecha_limite_debe_tener_el_formato_aaaa_mm_dd(capsys):
    with pytest.raises(SystemExit):
        evaluar_cli.main([str(DOCX), "--fecha-limite", "12-08-2024"])
    assert "use el formato AAAA-MM-DD" in capsys.readouterr().err
