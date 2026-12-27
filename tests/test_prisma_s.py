"""Transparencia de la búsqueda según PRISMA-S (RF-13)."""

from pathlib import Path

import pytest

from evaluador.ingesta import ingresar_trabajo
from evaluador.ingesta.busqueda_reportada import texto_del_proceso
from evaluador.ingesta.lectura import Parrafo
from evaluador.metricas import prisma_s
from evaluador.metricas.prisma_s import _recortar, describir, evaluar_prisma_s
from evaluador.modelos import InformacionBusqueda

DATOS = Path(__file__).parent / "datos"


def informados(texto: str) -> set[int]:
    lista = evaluar_prisma_s(InformacionBusqueda(texto_proceso=texto))
    return {i.numero for i in lista.items if i.informado}


@pytest.mark.parametrize("texto, esperados", [
    ("Se buscó en MEDLINE y CINAHL a través de EBSCOhost.", {1, 2}),
    ("Se consultaron ClinicalTrials.gov y el ICTRP.", {3}),
    ("Se revisó literatura gris en sitios web de ministerios.", {4}),
    ("Se revisaron las listas de referencias de los estudios incluidos.", {5}),
    ("No se contactó a los autores de los estudios.", {6}),  # decir que no se hizo también informa
    ("No se usaron otros métodos de búsqueda.", {7}),
    ('Ecuación: ("mindfulness" OR "meditation") AND students', {8}),
    ("Se aplicó un filtro por año de publicación.", {9}),  # un límite, no un filtro publicado
    ("Se usó un filtro metodológico validado para ensayos aleatorizados.", {10}),
    ("La estrategia de búsqueda fue adaptada de la revisión de Smith et al. (2020).", {11}),
    ("La búsqueda se actualizó con alertas por correo.", {12}),
    ("The search was last run on March 3, 2024.", {13}),
    ("La estrategia fue revisada por una bibliotecaria según la guía PRESS.", {14}),
    ("Se identificaron 1.245 registros en total.", {15}),
    ("Los duplicados se eliminaron con Zotero.", {16}),
])
def test_reconoce_cada_item(texto, esperados):
    assert informados(texto) == esperados


@pytest.mark.parametrize("texto", [
    "El protocolo se registró en PROSPERO (CRD42024000001).",  # registro de revisiones, no de estudios
    "Hanus y Fox publicaron su estudio en enero de 2015.",      # una fecha que no es de la búsqueda
    "Se incluyeron 12 estudios.",                               # estudios incluidos, no registros
    "Publicado por Oxford University Press.",                   # «Press» no es la guía PRESS
])
def test_no_confunde_menciones_parecidas(texto):
    assert informados(texto) == set()


def test_las_notas_explican_lo_incompleto():
    lista = evaluar_prisma_s(InformacionBusqueda(texto_proceso=(
        "Se buscó en Scopus y PubMed. Se identificaron 345 registros. "
        "Los duplicados se eliminaron manualmente.")))
    items = {i.numero: i for i in lista.items}
    assert items[15].nota == "se informa el total de registros, no el de cada base"
    assert items[16].nota == "no se indica el programa usado"
    por_base = evaluar_prisma_s(InformacionBusqueda(
        texto_proceso="La búsqueda arrojó 205 registros: Scopus (n = 120) y PubMed (n = 85)."))
    assert por_base.items[14].informado and por_base.items[14].nota == ""


def test_el_texto_del_proceso_va_del_metodo_al_final_con_los_anexos():
    parrafos = [Parrafo("Introducción", titulo=True), Parrafo("Scopus indexa revistas."),
                Parrafo("2. Metodología", titulo=True), Parrafo("Se buscó en ERIC.")]
    anexos = [Parrafo("Anexo 1", titulo=True), Parrafo('("a" OR "b") AND c')]
    texto = texto_del_proceso(parrafos, anexos)
    assert "ERIC" in texto and '"a" OR "b"' in texto and "Scopus" not in texto
    # Sin un título de método se usa todo el trabajo.
    assert "Scopus" in texto_del_proceso(parrafos[:2])


@pytest.mark.parametrize("formato", ["docx", "pdf"])
def test_trabajo_de_gamificacion(formato):
    lista = evaluar_prisma_s(ingresar_trabajo(DATOS / f"trabajo_prueba_gamificacion.{formato}").busqueda)
    assert {i.numero for i in lista.items if i.informado} == {1, 4, 8, 9, 13, 15, 16}
    assert lista.indicador == pytest.approx(7 / 10)
    assert (lista.aplicables, lista.condicionales_sin_mencion) == (10, 6)
    assert {i.numero for i in lista.items if not i.aplica} == {2, 3, 7, 11, 12, 14}
    items = {i.numero: i for i in lista.items}
    assert items[1].evidencia == "Scopus, Web of Science, Google Académico, ERIC, Dialnet"
    assert items[13].coincidencia == "12 de agosto de 2024"
    assert items[15].nota == "" and "Scopus = 241" in items[15].evidencia  # por base
    assert items[16].nota == "" and "Rayyan" in items[16].evidencia


def test_trabajo_de_ejemplo_informa_solo_el_total_de_registros():
    lista = evaluar_prisma_s(ingresar_trabajo(DATOS / "trabajo_ejemplo.pdf").busqueda)
    items = {i.numero: i for i in lista.items}
    assert {n for n, i in items.items() if i.informado} == {1, 8, 9, 13, 15}
    assert items[8].nota == "se informa 1 ecuación para 4 fuentes"
    assert items[15].nota == "se informa el total de registros, no el de cada base"


def test_lista_legible():
    lista = evaluar_prisma_s(ingresar_trabajo(DATOS / "trabajo_ejemplo.pdf").busqueda)
    lineas = describir(lista)
    assert lineas[0] == "Transparencia de la búsqueda (PRISMA-S): 5 de 9 ítems aplicables informados (55,6 %); 7 condicionales sin mención, fuera del cálculo."
    assert lineas[1] == "  [x]  1. Bases de datos: PubMed, Scopus, Web of Science, SciELO"
    assert lineas[2] == "  [-]  2. Búsqueda simultánea en varias bases (no aplica o no determinable)"
    assert lineas[5] == "  [ ]  5. Búsqueda de citas"  # no es condicional: cuenta en contra
    assert lineas[16] == ("  [ ] 16. Eliminación de duplicados "
                          "(corresponde, porque el trabajo nombra más de una base)")
    assert lineas[15].endswith("(se informa el total de registros, no el de cada base)")


def test_recorta_la_evidencia_alrededor_de_lo_reconocido_sin_cortar_palabras():
    texto = ("La búsqueda se realizó en Scopus, Web of Science, ERIC y Dialnet, y se complementó "
             "con una búsqueda manual en Google Académico.")
    recorte = _recortar(texto, 50, "búsqueda manual")
    assert recorte.startswith("…") and "búsqueda manual" in recorte and len(recorte) <= 50
    assert recorte[1:].split()[0] in texto.split()  # la primera palabra está completa


# ------------------------------------------------------- ítems condicionales
def lista_de(texto: str):
    return evaluar_prisma_s(InformacionBusqueda(texto_proceso=texto))


def test_un_condicional_mencionado_cuenta_y_uno_sin_mencion_queda_fuera_de_la_base():
    lista = lista_de("Se buscó en Scopus y se revisó literatura gris en sitios web.")
    items = {i.numero: i for i in lista.items}
    assert items[4].informado and items[4].condicional and items[4].aplica
    assert not items[3].informado and items[3].condicional and not items[3].aplica
    assert not items[5].informado and not items[5].condicional and items[5].aplica
    # Base: los 8 ítems no condicionales más el 4, que el trabajo menciona.
    assert (lista.informados, lista.aplicables, lista.condicionales_sin_mencion) == (2, 9, 7)
    assert lista.indicador == pytest.approx(2 / 9)


def test_la_eliminacion_de_duplicados_corresponde_si_el_trabajo_nombra_varias_bases():
    una = {i.numero: i for i in lista_de("Se buscó en Scopus.").items}
    assert not una[16].aplica and una[16].nota == ""
    varias = {i.numero: i for i in lista_de("Se buscó en Scopus y Web of Science.").items}
    assert varias[16].aplica and not varias[16].informado
    assert varias[16].nota == "corresponde, porque el trabajo nombra más de una base"


def test_el_json_informa_la_base_y_los_condicionales():
    datos = lista_de("Se buscó en Scopus.").a_dict()
    assert (datos["informados"], datos["aplicables"], datos["total"]) == (1, 8, 16)
    assert datos["condicionales_sin_mencion"] == 8
    assert datos["condicionales"] == [2, 3, 4, 7, 11, 12, 14, 16]
    assert datos["items"][1]["condicional"] is True and datos["items"][1]["aplica"] is False
    assert datos["items"][0]["condicional"] is False and datos["items"][0]["aplica"] is True


def test_la_lista_de_condicionales_se_puede_cambiar(monkeypatch):
    monkeypatch.setattr(prisma_s, "CONDICIONALES", frozenset({2, 3, 11, 12}))
    lista = evaluar_prisma_s(ingresar_trabajo(DATOS / "trabajo_prueba_gamificacion.docx").busqueda)
    assert (lista.informados, lista.aplicables) == (7, 12)
    assert lista.a_dict()["condicionales"] == [2, 3, 11, 12]
    monkeypatch.setattr(prisma_s, "CONDICIONALES", frozenset({2}))
    assert describir(lista_de("Se buscó en Scopus."))[0] == (
        "Transparencia de la búsqueda (PRISMA-S): 1 de 15 ítems aplicables informados (6,7 %); "
        "1 condicional sin mención, fuera del cálculo.")
