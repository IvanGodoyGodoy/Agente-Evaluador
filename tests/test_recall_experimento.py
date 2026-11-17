"""Medición del recall@k sobre revisiones publicadas y el comando recall_cli."""

import csv
import json

from evaluador import config, recall_cli
from evaluador.experimentacion import recall
from evaluador.experimentacion.recall import mediana_recall, medir_revision
from evaluador.modelos import (EstudioIncluido, RegistroBibliografico, ResultadoBusqueda,
                               RevisionPublicada)

REVISION = RevisionPublicada(
    id="R01", pregunta="Mindfulness and anxiety in students", fecha_limite="2020-12-31",
    doi_revision="10.1000/rev1",
    incluidos=[EstudioIncluido("Mindfulness training reduces anxiety", "10.1000/a", 2019),
               EstudioIncluido("Yoga and test anxiety", "10.1000/b", 2018)])


def busqueda_falsa(registros, errores=()):
    usadas = []

    def buscar(pregunta, condiciones, cliente=None):
        usadas.append(condiciones)
        return ResultadoBusqueda(metodo="palabras_clave", pregunta=pregunta, consultas=["q"],
                                 registros=list(registros), k=condiciones.k,
                                 errores=list(errores))
    return buscar, usadas


def reg(titulo, doi=""):
    return RegistroBibliografico("openalex", titulo, ["Smith"], 2019, doi=doi)


def test_la_busqueda_usa_la_fecha_limite_k_y_excluye_la_propia_revision():
    buscar, usadas = busqueda_falsa([reg("Otro estudio"), reg("x", doi="10.1000/a")])
    m = medir_revision(REVISION, k=50, buscar=buscar)
    condiciones = usadas[0]
    assert condiciones.k == 50 and condiciones.fecha_limite == "2020-12-31"
    assert condiciones.excluir_dois == frozenset({"10.1000/rev1"})
    assert m.recall.recall == 0.5 and m.recall.encontrados[0].posicion == 2


def test_la_mediana_ignora_las_busquedas_incompletas():
    completa, _ = busqueda_falsa([reg("x", doi="10.1000/a"), reg("y", doi="10.1000/b")])
    vacia, _ = busqueda_falsa([])
    fallida, _ = busqueda_falsa([], errores=["semantic_scholar: HTTP 429"])
    mediciones = [medir_revision(REVISION, buscar=completa),   # recall 1.0
                  medir_revision(REVISION, buscar=vacia),      # recall 0.0
                  medir_revision(REVISION, buscar=fallida)]    # incompleta: no cuenta
    assert mediana_recall(mediciones) == 0.5
    assert mediana_recall([]) is None


def test_recall_cli_guarda_un_json_por_revision_y_un_resumen(tmp_path, monkeypatch, capsys):
    (tmp_path / "revisiones.csv").write_text(
        "id,pregunta,fecha_limite,doi_revision,titulo_revision\n"
        "R01,Mindfulness and anxiety in students,2020-12-31,10.1000/rev1,Revisión\n", "utf-8")
    (tmp_path / "incluidos.csv").write_text(
        "revision,titulo,doi,anio,primer_autor\n"
        "R01,Mindfulness training reduces anxiety,10.1000/a,2019,Smith\n"
        "R01,Yoga and test anxiety,10.1000/b,2018,Lee\n", "utf-8")
    buscar, _ = busqueda_falsa([reg("x", doi="10.1000/a")])
    monkeypatch.setitem(recall.METODOS, "palabras_clave", buscar)
    monkeypatch.setattr(config, "CARPETA_REGISTROS", tmp_path / "registros")
    monkeypatch.setattr(recall_cli, "ClienteHTTP", lambda: None)

    codigo = recall_cli.main([str(tmp_path / "revisiones.csv"), str(tmp_path / "incluidos.csv"),
                              "--k", "10", "--mostrar-faltantes"])

    assert codigo == 0
    salida = capsys.readouterr().out
    assert "Mediana del recall@10 (solo búsquedas completas): 0.50" in salida
    assert "no encontrado: Yoga and test anxiety" in salida
    carpeta = next((tmp_path / "registros" / "experimentos").iterdir())
    datos = json.loads((carpeta / "R01.json").read_text("utf-8"))
    assert datos["recall"]["recall"] == 0.5 and datos["busqueda"]["completa"] is True
    with open(carpeta / "resumen.csv", encoding="utf-8-sig") as f:
        filas = list(csv.reader(f, delimiter=";"))
    assert filas == [["revision", "incluidos", "encontrados", "recall_at_10", "busqueda_completa"],
                     ["R01", "2", "1", "0,5000", "si"]]


def test_recall_cli_muestra_los_errores_del_csv(tmp_path, capsys):
    (tmp_path / "revisiones.csv").write_text("id,pregunta,fecha_limite\nR01,P,mañana\n", "utf-8")
    (tmp_path / "incluidos.csv").write_text("revision,titulo,doi,anio,primer_autor\n", "utf-8")
    codigo = recall_cli.main([str(tmp_path / "revisiones.csv"), str(tmp_path / "incluidos.csv")])
    assert codigo == 1
    salida = capsys.readouterr().out
    assert "fecha_limite no válida" in salida and "R01 no tiene estudios" in salida
