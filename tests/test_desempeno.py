"""Módulo 4: recall@k y estudios no incluidos (RF-10 y RF-11)."""

import json

import pytest

from evaluador.metricas.desempeno import (POR_DOI, POR_TITULO, POR_TITULO_PARCIAL,
                                          calcular_recall, coincidencia, estudios_no_incluidos)
from evaluador.modelos import EstudioIncluido, RegistroBibliografico


def reg(titulo, doi="", anio=2019, autores=("Smith",), tipo=""):
    return RegistroBibliografico("openalex", titulo, list(autores), anio, doi=doi, tipo=tipo)


def est(titulo="", doi="", anio=None, autor=""):
    return EstudioIncluido(titulo=titulo, doi=doi, anio=anio, primer_autor=autor)


A = est("Mindfulness training reduces anxiety in nursing students", "10.1000/a", 2019, "Smith")
B = est("Yoga and test anxiety: a pilot study", "10.1000/b", 2018, "Lee")
C = est("Effects of breathing exercises on academic stress", anio=2017, autor="Rossi")


# ------------------------------------------------------------- coincidencia de un estudio
def test_coincide_por_doi_aunque_cambie_el_formato_y_el_titulo():
    r = reg("Otro título cualquiera", doi="https://doi.org/10.1000/A")
    assert coincidencia(A, r) == POR_DOI


def test_coincide_por_titulo_sin_importar_mayusculas_ni_signos():
    r = reg("MINDFULNESS TRAINING REDUCES ANXIETY IN NURSING STUDENTS.", anio=2020)
    assert coincidencia(A, r) == POR_TITULO


def test_mismo_titulo_con_anio_claramente_distinto_no_coincide():
    # Por ejemplo, el protocolo de un ensayo (2016) y el artículo de resultados (2019).
    r = reg("Mindfulness training reduces anxiety in nursing students", anio=2016)
    assert coincidencia(A, r) == ""


def test_preprint_con_el_mismo_titulo_coincide_aunque_sea_de_otro_anio():
    r = reg("Mindfulness training reduces anxiety in nursing students", anio=2016,
            doi="10.1101/2016.05.01.123456")
    assert coincidencia(A, r) == POR_TITULO


def test_titulo_sin_subtitulo_exige_primer_autor_y_anio():
    citado = est("Yoga and test anxiety", anio=2018, autor="Lee")
    registro = reg("Yoga and test anxiety: a pilot study", anio=2018, autores=("Min-Ji Lee",))
    assert coincidencia(citado, registro) == POR_TITULO_PARCIAL
    otro_autor = reg("Yoga and test anxiety: a pilot study", anio=2018, autores=("Brown",))
    assert coincidencia(citado, otro_autor) == ""


def test_titulos_distintos_no_coinciden():
    assert coincidencia(A, reg("Exercise and depression in older adults")) == ""


# ------------------------------------------------------------- recall@k
def test_recall_considera_solo_los_k_primeros_resultados():
    resultados = [reg("Mindfulness training reduces anxiety in nursing students"),
                  reg("Irrelevante uno"), reg("Irrelevante dos"), reg("Irrelevante tres"),
                  reg("Yoga and test anxiety: a pilot study", anio=2018, autores=("Lee",))]
    assert calcular_recall(resultados, [A, B, C], k=3).recall == pytest.approx(1 / 3)
    r5 = calcular_recall(resultados, [A, B, C], k=5)
    assert r5.recall == pytest.approx(2 / 3)
    assert [c.posicion for c in r5.encontrados] == [1, 5]
    assert r5.no_encontrados == [C]


def test_un_estudio_que_aparece_dos_veces_se_cuenta_una_sola_vez():
    resultados = [reg("Mindfulness training reduces anxiety in nursing students", doi="10.1000/a"),
                  reg("Mindfulness training reduces anxiety in nursing students", anio=2019)]
    r = calcular_recall(resultados, [A, B], k=10)
    assert len(r.encontrados) == 1 and r.recall == 0.5


def test_se_prefiere_la_coincidencia_por_doi():
    # Dos estudios con el mismo título: el resultado se asigna al que comparte su DOI.
    gemelo = est("Mindfulness training reduces anxiety in nursing students", "10.1000/z", 2019)
    r = calcular_recall([reg("Mindfulness training reduces anxiety in nursing students",
                             doi="10.1000/z")], [A, gemelo], k=10)
    assert r.encontrados[0].estudio is gemelo and r.encontrados[0].criterio == POR_DOI


def test_recall_sin_estudios_de_referencia_no_esta_definido():
    assert calcular_recall([reg("Algo")], [], k=10).recall is None


def test_k_debe_ser_positivo():
    with pytest.raises(ValueError):
        calcular_recall([], [A], k=0)


def test_estudios_no_incluidos_con_su_posicion():
    resultados = [reg("Estudio nuevo uno"),
                  reg("Mindfulness training reduces anxiety in nursing students"),
                  reg("Estudio nuevo dos")]
    faltantes = estudios_no_incluidos(resultados, [A, B], k=10)
    assert [(p, r.titulo) for p, r in faltantes] == [(1, "Estudio nuevo uno"),
                                                    (3, "Estudio nuevo dos")]


def test_el_resultado_se_puede_guardar_en_json():
    r = calcular_recall([reg("Mindfulness training reduces anxiety in nursing students")],
                        [A, B], k=10)
    datos = json.loads(json.dumps(r.a_dict(), ensure_ascii=False))
    assert datos["recall"] == 0.5
    assert datos["encontrados"][0]["criterio"] == POR_TITULO
    assert datos["no_encontrados"][0]["titulo"] == B.titulo
