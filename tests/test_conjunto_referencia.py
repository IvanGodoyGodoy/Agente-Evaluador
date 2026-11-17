"""Carga del conjunto de referencia (revisiones publicadas y estudios incluidos) desde CSV."""

import pytest

from evaluador.experimentacion.conjunto_referencia import (ErrorConjunto, cargar_conjunto,
                                                           normalizar_fecha)

REVISIONES = (
    "id,pregunta,fecha_limite,doi_revision,titulo_revision\n"
    'R01,"Effectiveness of mindfulness on anxiety, in university students?",2020-12-31,'
    "https://doi.org/10.1000/REV1,Mindfulness review\n"
    "R02,Gamification and motivation,2019-06-30,,\n"
)
INCLUIDOS = (
    "revision,titulo,doi,anio,primer_autor\n"
    "R01,Mindfulness training reduces anxiety,10.1000/A,2019,Smith\n"
    "R01,Yoga and test anxiety,,2018,Lee\n"
    "R02,,10.1000/C,2017,\n"
)


def escribir(tmp_path, revisiones, incluidos, codificacion="utf-8"):
    r, i = tmp_path / "revisiones.csv", tmp_path / "incluidos.csv"
    r.write_bytes(revisiones.encode(codificacion))
    i.write_bytes(incluidos.encode(codificacion))
    return r, i


def test_carga_un_csv_con_comas(tmp_path):
    revisiones, avisos = cargar_conjunto(*escribir(tmp_path, REVISIONES, INCLUIDOS))
    assert [r.id for r in revisiones] == ["R01", "R02"]
    r01 = revisiones[0]
    assert r01.pregunta == "Effectiveness of mindfulness on anxiety, in university students?"
    assert r01.doi_revision == "10.1000/rev1"
    assert [e.titulo for e in r01.incluidos] == ["Mindfulness training reduces anxiety",
                                                 "Yoga and test anxiety"]
    assert r01.incluidos[0].doi == "10.1000/a" and r01.incluidos[0].anio == 2019
    assert revisiones[1].incluidos[0].titulo == "" and revisiones[1].incluidos[0].doi == "10.1000/c"
    assert avisos == []


def test_carga_un_csv_guardado_por_excel_en_espanol(tmp_path):
    # Excel en español: punto y coma, BOM, fechas día-mes-año y años como 2019.0.
    revisiones = ("id;pregunta;fecha_limite;doi_revision;titulo_revision\n"
                  "R01;¿Efecto de la gamificación?;31-12-2020;;\n")
    incluidos = ("revision;titulo;doi;año;primer_autor\n"
                 "R01;Gamificación en el aula;;2019.0;Pérez\n")
    resultado, _ = cargar_conjunto(*escribir(tmp_path, revisiones, incluidos, "utf-8-sig"))
    assert resultado[0].fecha_limite == "2020-12-31"
    assert resultado[0].incluidos[0].anio == 2019
    assert resultado[0].incluidos[0].primer_autor == "Pérez"


def test_carga_un_csv_con_la_codificacion_de_windows(tmp_path):
    revisiones = "id;pregunta;fecha_limite\nR01;¿Qué efecto tiene la gamificación?;31/12/2020\n"
    incluidos = "revision;titulo;doi;anio;primer_autor\nR01;Motivación y juego;;2019;Núñez\n"
    resultado, _ = cargar_conjunto(*escribir(tmp_path, revisiones, incluidos, "cp1252"))
    assert resultado[0].pregunta == "¿Qué efecto tiene la gamificación?"
    assert resultado[0].incluidos[0].primer_autor == "Núñez"


@pytest.mark.parametrize("texto, esperado", [
    ("2020-12-31", "2020-12-31"), ("31-12-2020", "2020-12-31"), ("31/12/2020", "2020-12-31"),
    ("2020-02", "2020-02-29"), ("03/2021", "2021-03-31"), ("2019", "2019-12-31"),
])
def test_fechas_aceptadas(texto, esperado):
    assert normalizar_fecha(texto)[0] == esperado


def test_fecha_con_solo_el_mes_genera_un_aviso(tmp_path):
    revisiones = "id,pregunta,fecha_limite\nR01,Pregunta,2020-03\n"
    incluidos = "revision,titulo,doi,anio,primer_autor\nR01,Estudio,,2019,\n"
    resultado, avisos = cargar_conjunto(*escribir(tmp_path, revisiones, incluidos))
    assert resultado[0].fecha_limite == "2020-03-31"
    assert len(avisos) == 1 and "último día del mes" in avisos[0]


def test_avisa_si_un_estudio_es_posterior_a_la_fecha_de_busqueda(tmp_path):
    revisiones = "id,pregunta,fecha_limite\nR01,Pregunta,2018-12-31\n"
    incluidos = "revision,titulo,doi,anio,primer_autor\nR01,Estudio tardío,,2020,\n"
    _, avisos = cargar_conjunto(*escribir(tmp_path, revisiones, incluidos))
    assert len(avisos) == 1 and "no podrá encontrarse" in avisos[0]


def test_informa_todos_los_errores_juntos(tmp_path):
    revisiones = ("id,pregunta,fecha_limite\n"
                  "R01,Pregunta uno,2020-12-31\n"
                  "R01,Pregunta repetida,2020-12-31\n"
                  "R02,Pregunta dos,31 de diciembre\n"
                  "R03,Pregunta sin estudios,2020-12-31\n")
    incluidos = ("revision,titulo,doi,anio,primer_autor\n"
                 "R01,Estudio uno,10.1000/x,2019,\n"
                 "R01,Estudio uno repetido con otro título,10.1000/X,2019,\n"
                 "R01,,,2019,\n"
                 "R01,Estudio con año raro,,dos mil,\n"
                 "R09,Estudio de una revisión que no existe,,2019,\n"
                 "R02,Estudio dos,,2019,\n")
    with pytest.raises(ErrorConjunto) as error:
        cargar_conjunto(*escribir(tmp_path, revisiones, incluidos))
    mensajes = "\n".join(error.value.errores)
    assert "el id R01 está repetido" in mensajes
    assert "fecha_limite no válida" in mensajes
    assert "repite el estudio de la fila 2" in mensajes
    assert "no tiene título ni DOI" in mensajes
    assert "año no válido" in mensajes
    assert "R09" in mensajes
    assert "La revisión R03 no tiene estudios" in mensajes


def test_falta_una_columna_obligatoria(tmp_path):
    revisiones = "id,pregunta\nR01,Pregunta\n"
    with pytest.raises(ErrorConjunto, match="faltan las columnas fecha_limite"):
        cargar_conjunto(*escribir(tmp_path, revisiones, INCLUIDOS))


def test_ignora_las_filas_vacias_que_deja_excel(tmp_path):
    revisiones = "id;pregunta;fecha_limite\nR01;Pregunta;2020-12-31\n;;\n;;\n"
    incluidos = "revision;titulo;doi;anio;primer_autor\nR01;Estudio;;2019;\n;;;;\n"
    resultado, _ = cargar_conjunto(*escribir(tmp_path, revisiones, incluidos))
    assert len(resultado) == 1 and len(resultado[0].incluidos) == 1
