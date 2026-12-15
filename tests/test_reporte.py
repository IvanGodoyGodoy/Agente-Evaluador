"""Reporte de un trabajo (RF-15) y comando evaluar_cli, con el trabajo de gamificación."""

import dataclasses
import json
from pathlib import Path

import pytest
from test_extremo_a_extremo import CROSSREF, SOLO_OPENALEX

from evaluador import config, evaluar_cli
from evaluador.ingesta import ingresar_trabajo
from evaluador.metricas import citacion, diversidad, prisma_s
from evaluador.reporte import a_html, construir_reporte
from evaluador.servicios import crossref, datacite, openalex, semantic_scholar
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
    assert "7 de 16 ítems informados (43,8 %)" in pagina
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
    assert "Transparencia de la búsqueda (PRISMA-S): 7 de 16 ítems informados (43,8 %)." in salida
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
